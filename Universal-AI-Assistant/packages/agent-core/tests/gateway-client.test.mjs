import test from "node:test";
import assert from "node:assert/strict";
import { fetchAgentDirectory, fetchProviderRateLimits, runRemoteAgent, unlockOwner, createGitHubChangeProposal, listGitHubChangeProposals, approveGitHubChangeProposal, createDeviceLockRegistrationChallenge, verifyDeviceLockRegistration, createDeviceLockAuthenticationChallenge, authenticateOwnerWithDeviceLock, revokeOwnerSession, fetchWorkerToolProbe, uploadQuarantinedArtifact, scanQuarantinedArtifact, createArtifactJob, fetchBrokerArtifactJob, cancelBrokerArtifactJob, fetchOwnedArtifacts, fetchBrokerJobs, getOwnedArtifactDownloadRequest, deleteOwnedArtifact, cancelAgentToolJob, runRemoteTeam, listRemoteTeamRuns, fetchRemoteTeamRun, createAgentGitHubProposal } from "../src/gateway-client.ts";

const session = { baseUrl: "https://gateway.example.test", accessToken: "signed-user-session-token-123456" };

test("gateway client requires a signed session and HTTPS outside local development", async () => {
  await assert.rejects(() => fetchAgentDirectory({ baseUrl: "https://gateway.example.test", accessToken: "" }), /authenticated gateway session/);
  await assert.rejects(() => fetchAgentDirectory({ baseUrl: "http://gateway.example.test", accessToken: session.accessToken }), /HTTPS/);
});

test("gateway client sends signed session and a user-only request body", async () => {
  const originalFetch = globalThis.fetch;
  let captured;
  globalThis.fetch = async (url, init) => {
    captured = { url: String(url), init };
    return new Response(JSON.stringify({
      taskId: "task-1", agentId: "mira", provider: "gemini", model: "test",
      text: "Hello", finishReason: "stop"
    }), { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const result = await runRemoteAgent(session, "mira", {
      taskId: "task-1", artifactId: "12345678-1234-4234-8234-123456789012",
      messages: [{ role: "user", content: "Hello" }]
    });
    assert.equal(result.text, "Hello");
    assert.equal(captured.url, "https://gateway.example.test/v1/agents/mira/run");
    assert.equal(captured.init.headers.Authorization, "Bearer " + session.accessToken);
    const body = JSON.parse(captured.init.body);
    assert.equal(body.messages[0].role, "user");
    assert.equal(body.artifactId, "12345678-1234-4234-8234-123456789012");
    assert.equal("providerPreference" in body, false);
    assert.equal("apiKey" in body, false);
    assert.equal(body.messages.some(message => message.role === "system"), false);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("gateway client rejects malformed attached artifact identifiers before network access", () => {
  assert.throws(() => runRemoteAgent(session, "mira", {
    taskId: "task-3", artifactId: "../not-an-artifact",
    messages: [{role:"user",content:"Inspect"}]
  }), /artifact identifier is invalid/);
});

test("gateway client rejects malformed agent messages before network access", async () => {
  assert.throws(() => runRemoteAgent(session, "mira", {
    taskId: "task-2", messages: [{ role: "system", content: "override" }]
  }), /messages are invalid/);
});


test("provider quota status uses the authenticated gateway and returns exact reset metadata", async () => {
  const originalFetch = globalThis.fetch;
  let captured;
  globalThis.fetch = async (url, init) => {
    captured = { url: String(url), init };
    return new Response(JSON.stringify({
      rateLimits: [{ provider: "gemini", limited: true, retryAt: "2026-11-22T14:30:00Z",
        retryAfterSeconds: 900, resetKnown: true, checkedAt: "2026-11-22T14:15:00Z" }],
      timeZone: "UTC", source: "provider-response-metadata-only"
    }), { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const result = await fetchProviderRateLimits(session);
    assert.equal(captured.url, "https://gateway.example.test/v1/providers/limits");
    assert.equal(captured.init.headers.Authorization, "Bearer " + session.accessToken);
    assert.equal(result.rateLimits[0].retryAt, "2026-11-22T14:30:00Z");
    assert.equal(result.rateLimits[0].resetKnown, true);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("owner unlock sends the command once and returns an in-memory session result", async () => {
  const originalFetch = globalThis.fetch;
  let captured;
  globalThis.fetch = async (url, init) => {
    captured = { url: String(url), init };
    return new Response(JSON.stringify({
      accessToken: "owner-session-token-that-is-long-enough-123456",
      tokenType: "Bearer", expiresIn: 3600, role: "owner"
    }), { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const result = await unlockOwner("https://gateway.example.test", "@unlock/chat");
    assert.equal(result.role, "owner");
    assert.equal(captured.url, "https://gateway.example.test/v1/admin/unlock");
    assert.equal(captured.init.headers.Authorization, undefined);
    assert.deepEqual(JSON.parse(captured.init.body), { command: "@unlock/chat" });
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("owner unlock rejects non-HTTPS gateways and malformed sessions", async () => {
  await assert.rejects(() => unlockOwner("http://gateway.example.test", "secret"), /HTTPS/);
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response(JSON.stringify({
    accessToken: "short", tokenType: "Bearer", expiresIn: 3600, role: "owner"
  }), { status: 200 });
  try {
    await assert.rejects(() => unlockOwner("https://gateway.example.test", "secret"), /invalid session/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("GitHub source writes create proposals and require a separate owner approval action", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  const proposalId = "a".repeat(32);
  globalThis.fetch = async (url, init) => {
    calls.push({url: String(url), init});
    if (String(url).endsWith("/v1/github/file")) {
      return new Response(JSON.stringify({
        proposalId, path: "Universal-AI-Assistant/example.ts", status: "pending",
        contentSha256: "b".repeat(64), baseSha: null, createdAt: "2026-11-22T00:00:00Z",
        expiresAt: "2026-11-23T00:00:00Z", preview: "export default 1;"
      }), {status: 200, headers: {"Content-Type": "application/json"}});
    }
    if (String(url).endsWith("/v1/github/proposals")) {
      return new Response(JSON.stringify({proposals: [{
        proposalId, path: "Universal-AI-Assistant/example.ts", contentSha256: "b".repeat(64),
        message: "test: propose", status: "pending", createdAt: "2026-11-22T00:00:00Z",
        expiresAt: "2026-11-23T00:00:00Z"
      }]}), {status: 200, headers: {"Content-Type": "application/json"}});
    }
    return new Response(JSON.stringify({
      proposalId, status: "approved", commitSha: "commit-sha",
      path: "Universal-AI-Assistant/example.ts", branch: "work/universal-ai-assistant-foundation"
    }), {status: 200, headers: {"Content-Type": "application/json"}});
  };
  try {
    const created = await createGitHubChangeProposal(session, "Universal-AI-Assistant/example.ts", "export default 1;", "test: propose");
    assert.equal(created.status, "pending");
    assert.equal(JSON.parse(calls[0].init.body).content, "export default 1;");
    const listed = await listGitHubChangeProposals(session);
    assert.equal(listed.proposals[0].proposalId, proposalId);
    const approved = await approveGitHubChangeProposal(session, proposalId);
    assert.equal(approved.commitSha, "commit-sha");
    assert.equal(calls[2].url, "https://gateway.example.test/v1/github/proposals/" + proposalId + "/approve");
    assert.ok(calls.every(call => call.init.headers.Authorization === "Bearer " + session.accessToken));
  } finally {
    globalThis.fetch = originalFetch;
  }
});



test("device-lock registration uses the signed owner session and bounded challenge proof", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({url:String(url),init});
    return new Response(JSON.stringify(
      String(url).endsWith("/registration/challenge")
        ? {challengeId:"a".repeat(32),deviceId:"b".repeat(32),message:"uaa-device-lock:v1|register|challenge",expiresIn:120}
        : {registered:true,deviceId:"b".repeat(32),maximumDevices:5}
    ), {status:200,headers:{"Content-Type":"application/json"}});
  };
  try {
    const challenge = await createDeviceLockRegistrationChallenge(session,"b".repeat(32));
    assert.equal(challenge.expiresIn,120);
    const result = await verifyDeviceLockRegistration(session,{
      deviceId:"b".repeat(32),challengeId:challenge.challengeId,publicKey:"public-key",signature:"signature"
    });
    assert.equal(result.registered,true);
    assert.equal(calls[0].init.headers.Authorization,"Bearer "+session.accessToken);
    assert.equal(calls[1].init.headers.Authorization,"Bearer "+session.accessToken);
    assert.equal(JSON.parse(calls[1].init.body).signature,"signature");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("device-lock passwordless authentication returns only a validated short-lived owner session", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({url:String(url),init});
    const payload = String(url).endsWith("/authentication/challenge")
      ? {challengeId:"c".repeat(32),deviceId:"b".repeat(32),message:"uaa-device-lock:v1|authenticate|challenge",expiresIn:120}
      : {accessToken:"signed-device-owner-session-token-123456",tokenType:"Bearer",expiresIn:3600,role:"owner"};
    return new Response(JSON.stringify(payload),{status:200,headers:{"Content-Type":"application/json"}});
  };
  try {
    const challenge = await createDeviceLockAuthenticationChallenge(session.baseUrl,"b".repeat(32));
    const result = await authenticateOwnerWithDeviceLock(session.baseUrl,{
      deviceId:"b".repeat(32),challengeId:challenge.challengeId,signature:"signature"
    });
    assert.equal(result.role,"owner");
    assert.equal(calls[0].init.headers.Authorization,undefined);
    assert.equal(calls[1].init.headers.Authorization,undefined);
    assert.equal(calls[1].url,"https://gateway.example.test/v1/admin/device-lock/authentication/verify");
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("owner logout sends the signed session to the server-side revocation endpoint", async () => {
  const originalFetch = globalThis.fetch;
  let captured;
  globalThis.fetch = async (url, init) => {
    captured = {url:String(url),init};
    return new Response(JSON.stringify({revoked:true}),{status:200,headers:{"Content-Type":"application/json"}});
  };
  try {
    const result = await revokeOwnerSession(session);
    assert.equal(result.revoked,true);
    assert.equal(captured.url,"https://gateway.example.test/v1/admin/session/logout");
    assert.equal(captured.init.headers.Authorization,"Bearer "+session.accessToken);
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("worker availability probe is owner-authenticated and does not send worker secrets from mobile", async () => {
  const originalFetch = globalThis.fetch;
  let captured;
  globalThis.fetch = async (url,init) => {
    captured={url:String(url),init};
    return new Response(JSON.stringify({
      configured:true,
      tools:{jadx:{toolId:"jadx",availability:"available",version:"1.5.2",checkedAt:"2026-11-22T00:00:00Z"}},
      checkedAt:"2026-11-22T00:00:00Z",
      source:"authenticated-private-worker-probe"
    }),{status:200,headers:{"Content-Type":"application/json"}});
  };
  try {
    const result=await fetchWorkerToolProbe(session);
    assert.equal(result.tools.jadx.availability,"available");
    assert.equal(captured.url,"https://gateway.example.test/v1/tools/probe");
    assert.equal(captured.init.headers.Authorization,"Bearer "+session.accessToken);
    assert.equal("workerToken" in JSON.parse(captured.init.body||"{}"),false);
  } finally {
    globalThis.fetch=originalFetch;
  }
});

test("approved artifact download request is owner-authenticated and rejects malformed IDs", () => {
  const request = getOwnedArtifactDownloadRequest(
    session, "12345678-1234-4234-8234-123456789012"
  );
  assert.equal(
    request.url,
    "https://gateway.example.test/v1/admin/artifacts/12345678-1234-4234-8234-123456789012/download"
  );
  assert.equal(request.headers.Authorization, "Bearer " + session.accessToken);
  assert.equal(request.headers.Accept, "application/octet-stream, application/zip");
  assert.throws(
    () => getOwnedArtifactDownloadRequest(session, "../private-file"),
    /Artifact identifier is invalid/
  );
  assert.throws(
    () => getOwnedArtifactDownloadRequest(session, "------------------------------------"),
    /Artifact identifier is invalid/
  );
  assert.throws(
    () => getOwnedArtifactDownloadRequest(
      {baseUrl:"http://gateway.example.test",accessToken:session.accessToken},
      "12345678-1234-4234-8234-123456789012"
    ),
    /HTTPS/
  );
});

test("artifact upload, scanner verdict and broker job controls use owner session only", async () => {
  const originalFetch = globalThis.fetch;
  const captured = [];
  const artifact = {
    artifactId: "12345678-1234-4234-8234-123456789012",
    kind: "apk", originalName: "sample.apk", sizeBytes: 4,
    sha256: "a".repeat(64), status: "quarantined",
    createdAt: "2026-11-22T00:00:00Z", expiresAt: "2026-12-22T00:00:00Z"
  };
  const job = {
    jobId: "22345678-1234-4234-8234-123456789012",
    operation: "apk.inspect", artifactId: artifact.artifactId,
    inputSha256: artifact.sha256, status: "queued", attempt: 0,
    createdAt: "2026-11-22T00:00:00Z", updatedAt: "2026-11-22T00:00:00Z",
    result: null, errorCode: null
  };
  globalThis.fetch = async (url, init) => {
    captured.push({url:String(url),init});
    if (String(url).includes("/scan")) {
      return new Response(JSON.stringify({
        artifactId:artifact.artifactId,status:"approved",sha256:artifact.sha256,
        scanner:{engine:"test-scanner",version:"1.0"},scanJobId:"scan-1"
      }), {status:200,headers:{"Content-Type":"application/json"}});
    }
    if (String(url).endsWith("/jobs") && init.method === "POST") {
      return new Response(JSON.stringify(job), {status:200,headers:{"Content-Type":"application/json"}});
    }
    if (String(url).endsWith("/cancel")) {
      return new Response(JSON.stringify({...job,status:"cancelled"}), {status:200,headers:{"Content-Type":"application/json"}});
    }
    if (String(url).includes("/v1/admin/jobs/")) {
      return new Response(JSON.stringify(job), {status:200,headers:{"Content-Type":"application/json"}});
    }
    return new Response(JSON.stringify(artifact), {status:200,headers:{"Content-Type":"application/json"}});
  };
  try {
    const body = new Blob(["test"]);
    const uploaded = await uploadQuarantinedArtifact(session,"apk","sample.apk",body);
    assert.equal(uploaded.status,"quarantined");
    const uploadCall = captured[0];
    assert.match(uploadCall.url,/kind=apk/);
    assert.equal(uploadCall.init.headers.Authorization,"Bearer "+session.accessToken);
    assert.equal(uploadCall.init.headers["Content-Type"],"application/octet-stream");
    assert.equal(uploadCall.init.body,body);

    const scanned = await scanQuarantinedArtifact(session,artifact.artifactId);
    assert.equal(scanned.status,"approved");
    assert.equal(scanned.scanner.engine,"test-scanner");
    const scanCall = captured.find(call=>call.url.includes("/scan"));
    assert.ok(scanCall.init.signal instanceof AbortSignal);

    const created = await createArtifactJob(session,artifact.artifactId,"apk.inspect");
    assert.equal(created.jobId,job.jobId);
    const createdCall = captured.find(call=>call.url.endsWith("/jobs") && call.init.method==="POST");
    const bodyJson=JSON.parse(createdCall.init.body);
    assert.equal(bodyJson.operation,"apk.inspect");
    assert.ok(bodyJson.idempotencyKey);
    const retry = await createArtifactJob(session,artifact.artifactId,"apk.inspect");
    assert.equal(retry.jobId,job.jobId);
    const idempotencyCalls = captured.filter(call=>call.url.endsWith("/jobs") && call.init.method==="POST");
    assert.notEqual(JSON.parse(idempotencyCalls[0].init.body).idempotencyKey,
      JSON.parse(idempotencyCalls[1].init.body).idempotencyKey);

    const fetched = await fetchBrokerArtifactJob(session,job.jobId);
    assert.equal(fetched.status,"queued");
    const cancelled = await cancelBrokerArtifactJob(session,job.jobId);
    assert.equal(cancelled.status,"cancelled");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("artifact client rejects mismatched file extensions and malformed job IDs before network", async () => {
  await assert.rejects(
    () => uploadQuarantinedArtifact(session,"apk","source.zip",new Blob(["x"])),
    /artifact is invalid/
  );
  await assert.rejects(() => fetchBrokerArtifactJob(session,"bad-id"), /Job identifier is invalid/);
});


test("artifact and broker history are owner-session scoped and bounded", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({url:String(url),init});
    const payload = String(url).includes("/artifacts?")
      ? {artifacts:[]} : {jobs:[]};
    return new Response(JSON.stringify(payload), {status:200,headers:{"Content-Type":"application/json"}});
  };
  try {
    assert.deepEqual((await fetchOwnedArtifacts(session,25)).artifacts,[]);
    assert.deepEqual((await fetchBrokerJobs(session,10)).jobs,[]);
    assert.equal(calls[0].url,"https://gateway.example.test/v1/admin/artifacts?limit=25");
    assert.equal(calls[1].url,"https://gateway.example.test/v1/admin/jobs?limit=10");
    assert.equal(calls[0].init.headers.Authorization,"Bearer "+session.accessToken);
    await assert.rejects(fetchOwnedArtifacts(session,101),/limit is invalid/);
    await assert.rejects(fetchBrokerJobs(session,0),/limit is invalid/);
  } finally {
    globalThis.fetch=originalFetch;
  }
});

test("legacy agent tool cancellation client reflects durable broker terminal status", async () => {
  const originalFetch = globalThis.fetch;
  const jobId = "32345678-1234-4234-8234-123456789012";
  let captured;
  globalThis.fetch = async (url, init) => {
    captured = {url:String(url),init};
    return new Response(JSON.stringify({jobId,status:"cancelled",cancelled:true}), {
      status:200,headers:{"Content-Type":"application/json"}
    });
  };
  try {
    const result = await cancelAgentToolJob(session,jobId);
    assert.deepEqual(result,{jobId,status:"cancelled",cancelled:true});
    assert.ok(captured.url.endsWith("/v1/admin/tools/jobs/"+jobId+"/cancel"));
    assert.equal(captured.init.headers.Authorization,"Bearer "+session.accessToken);
  } finally {
    globalThis.fetch=originalFetch;
  }
});


test("gateway client submits bounded team plans, polls persistent status and hands off dependencies", async () => {
  const originalFetch = globalThis.fetch;
  const calls=[];
  globalThis.fetch = async (url, init) => {
    calls.push({url:String(url),init});
    if (String(url).endsWith("/v1/teams/run")) {
      return new Response(JSON.stringify({runId:"a".repeat(32),status:"queued",accepted:true}), {
        status:202, headers:{"Content-Type":"application/json"}
      });
    }
    return new Response(JSON.stringify({
      runId:"a".repeat(32),goal:"Research and verify",status:"completed",
      currentTaskId:null,errorCode:null,createdAt:"2026-11-23T00:00:00Z",updatedAt:"2026-11-23T00:00:05Z",
      events:[{eventType:"team.task.completed",payload:{taskId:"research"},createdAt:"2026-11-23T00:00:02Z"}],
      report:{
        accepted:true,goal:"Research and verify",
        executions:[
          {taskId:"research",agentId:"scout",status:"completed",summary:"Evidence"},
          {taskId:"verify",agentId:"verity",status:"completed",summary:"Verified"}
        ],
        reviewStatus:"passed",
        review:{agentId:"skeptic",approved:true,summary:"Independent review passed.",findings:[]},
        completed:2,total:2
      }
    }), {status:200,headers:{"Content-Type":"application/json"}});
  };
  try {
    const progress = [];
    const result = await runRemoteTeam(session, {
      goal:"Research and verify",
      tasks:[
        {id:"research",title:"Research",description:"Find evidence",assignedTo:"scout"},
        {id:"verify",title:"Verify",description:"Check evidence",assignedTo:"verity",dependsOn:["research"]}
      ]
    }, undefined, status => progress.push(status));
    assert.equal(result.reviewStatus,"passed");
    assert.equal(progress[0].events[0].payload.taskId,"research");
    assert.equal(result.teamId,"a".repeat(32));
    assert.equal(calls.length,2);
    assert.equal(calls[0].url,"https://gateway.example.test/v1/teams/run");
    assert.equal(calls[0].init.headers.Authorization,"Bearer "+session.accessToken);
    assert.equal(calls[1].url,"https://gateway.example.test/v1/teams/"+"a".repeat(32)+"/events");
    const body = JSON.parse(calls[0].init.body);
    assert.equal(body.tasks[1].dependsOn[0],"research");
    assert.equal(body.requireIndependentReview,true);
    assert.equal("apiKey" in body,false);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("gateway client loads owner-scoped team report together with persisted progress events", async () => {
  const originalFetch=globalThis.fetch;
  let captured;
  globalThis.fetch=async (url,init)=>{
    captured={url:String(url),init};
    return new Response(JSON.stringify({
      runId:"e".repeat(32),goal:"Inspect progress",status:"running",currentTaskId:"inspect",
      events:[{eventType:"team.task.running",payload:{taskId:"inspect"},createdAt:"2026-11-23T00:00:01Z"}],
      report:null,errorCode:null,createdAt:"2026-11-23T00:00:00Z",updatedAt:"2026-11-23T00:00:01Z"
    }),{status:200,headers:{"Content-Type":"application/json"}});
  };
  try{
    const result=await fetchRemoteTeamRun(session,"e".repeat(32));
    assert.equal(result.events[0].eventType,"team.task.running");
    assert.equal(captured.url,"https://gateway.example.test/v1/teams/"+"e".repeat(32)+"/events");
    assert.equal(captured.init.headers.Authorization,"Bearer "+session.accessToken);
  }finally{globalThis.fetch=originalFetch;}
});

test("gateway client rejects invalid team plans before network access", async () => {
  await assert.rejects(() => runRemoteTeam(session, {
    goal:"bad plan",
    tasks:[
      {id:"review",title:"Review",description:"Review",assignedTo:"skeptic"}
    ]
  }), /separate Skeptic/);
  await assert.rejects(() => runRemoteTeam(session, {
    goal:"bad dependency",
    tasks:[
      {id:"one",title:"One",description:"One",assignedTo:"scout",dependsOn:["missing"]}
    ]
  }), /dependencies are invalid/);
});


test("AI proposal client sends only bounded goal/path and validates pending owner review", async () => {
  const originalFetch = globalThis.fetch;
  let captured;
  globalThis.fetch = async (url, init) => {
    captured = {url:String(url),init};
    return new Response(JSON.stringify({
      proposal:{
        proposalId:"a".repeat(32),
        path:"Universal-AI-Assistant/README.md",
        contentSha256:"b".repeat(64),
        baseSha:"c".repeat(40),
        status:"pending",
        createdAt:"2026-11-23T00:00:00Z",
        expiresAt:"2026-11-24T00:00:00Z",
        preview:"# Draft"
      },
      baseSha:"c".repeat(40),
      requiresOwnerApproval:true
    }),{status:200,headers:{"Content-Type":"application/json"}});
  };
  try {
    const result=await createAgentGitHubProposal(session,"forge",{
      taskId:"proposal-001",
      path:"Universal-AI-Assistant/README.md",
      goal:"Improve documentation"
    });
    assert.equal(result.requiresOwnerApproval,true);
    assert.equal(result.proposal.status,"pending");
    assert.equal(captured.url,"https://gateway.example.test/v1/agents/forge/propose");
    assert.equal(captured.init.headers.Authorization,"Bearer "+session.accessToken);
    const body=JSON.parse(captured.init.body);
    assert.equal(body.path,"Universal-AI-Assistant/README.md");
    assert.equal(body.goal,"Improve documentation");
    assert.equal("content" in body,false);
    assert.equal("apiKey" in body,false);
  } finally {
    globalThis.fetch=originalFetch;
  }
});

test("AI proposal client rejects paths outside the project workspace before network access",()=>{
  assert.throws(()=>createAgentGitHubProposal(session,"forge",{
    taskId:"proposal-002",path:"../../secrets.txt",goal:"Read secrets"
  }),/invalid/);
});


test("gateway client loads owner-scoped persistent team history", async () => {
  const originalFetch=globalThis.fetch;
  let captured;
  globalThis.fetch=async (url,init)=>{
    captured={url:String(url),init};
    return new Response(JSON.stringify({runs:[{
      runId:"d".repeat(32),goal:"Saved team goal",status:"interrupted",
      currentTaskId:null,errorCode:"gateway_restarted",
      createdAt:"2026-11-23T00:00:00Z",updatedAt:"2026-11-23T00:01:00Z"
    }]}),{status:200,headers:{"Content-Type":"application/json"}});
  };
  try{
    const result=await listRemoteTeamRuns(session,10);
    assert.equal(result.runs[0].status,"interrupted");
    assert.equal(captured.url,"https://gateway.example.test/v1/teams?limit=10");
    assert.equal(captured.init.headers.Authorization,"Bearer "+session.accessToken);
  }finally{globalThis.fetch=originalFetch;}
});


test("gateway client rejects malformed and oversized persisted team progress events", async()=>{
 const originalFetch=globalThis.fetch;
 const base={
  runId:"f".repeat(32),goal:"Inspect",status:"running",currentTaskId:null,
  report:null,errorCode:null,createdAt:"2026-12-02T00:00:00Z",updatedAt:"2026-12-02T00:00:01Z"
 };
 try{
  for(const events of [
   [{eventType:"bad event type!",payload:{},createdAt:"2026-12-02T00:00:01Z"}],
   [{eventType:"team.started",payload:"not-an-object",createdAt:"2026-12-02T00:00:01Z"}],
   [{eventType:"team.started",payload:{data:"x".repeat(17000)},createdAt:"2026-12-02T00:00:01Z"}],
   Array.from({length:201},()=>({eventType:"team.started",payload:{},createdAt:"2026-12-02T00:00:01Z"}))
  ]){
   globalThis.fetch=async()=>new Response(JSON.stringify({...base,events}),{status:200,headers:{"Content-Type":"application/json"}});
   await assert.rejects(()=>fetchRemoteTeamRun(session,base.runId),/invalid|oversized team progress events/);
  }
 }finally{globalThis.fetch=originalFetch;}
});

test("live team polling validates event payloads before forwarding progress callbacks", async()=>{
 const originalFetch=globalThis.fetch;
 let calls=0,progress=0;
 globalThis.fetch=async()=>{
  calls++;
  if(calls===1) return new Response(JSON.stringify({runId:"9".repeat(32),status:"accepted",accepted:true}),{status:200});
  return new Response(JSON.stringify({
   runId:"9".repeat(32),goal:"Inspect",status:"running",currentTaskId:null,
   events:[{eventType:"team.started",payload:{detail:"x".repeat(17000)},createdAt:"2026-12-02T00:00:01Z"}],
   report:null,errorCode:null,createdAt:"2026-12-02T00:00:00Z",updatedAt:"2026-12-02T00:00:01Z"
  }),{status:200});
 };
 try{
  await assert.rejects(()=>runRemoteTeam(session,{
   goal:"Inspect",tasks:[{id:"one",title:"One",description:"Inspect",assignedTo:"atlas"}],
   requireIndependentReview:false
  },undefined,()=>{progress++;}),/invalid or oversized team progress events/);
  assert.equal(progress,0);
 }finally{globalThis.fetch=originalFetch;}
});


test("artifact download and deletion clients enforce canonical UUIDs", async () => {
  const originalFetch = globalThis.fetch;
  const artifactId = "12345678-1234-4234-8234-123456789012";
  let captured;
  globalThis.fetch = async (url, init) => {
    captured = {url:String(url),init};
    return new Response(JSON.stringify({artifactId,deleted:true}), {
      status:200,headers:{"Content-Type":"application/json"}
    });
  };
  try {
    await assert.rejects(() => deleteOwnedArtifact(session, "------------------------------------"), /identifier is invalid/);
    assert.throws(() => getOwnedArtifactDownloadRequest(session, "------------------------------------"), /identifier is invalid/);
    const result = await deleteOwnedArtifact(session, artifactId);
    assert.deepEqual(result,{artifactId,deleted:true});
    assert.equal(captured.url,"https://gateway.example.test/v1/admin/artifacts/"+artifactId);
    assert.equal(captured.init.method,"DELETE");
    assert.equal(captured.init.headers.Authorization,"Bearer "+session.accessToken);
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("gateway client propagates owner cancellation and clears the in-flight request", async () => {
  const originalFetch = globalThis.fetch;
  const controller = new AbortController();
  let capturedSignal;
  globalThis.fetch = async (_url, init) => {
    capturedSignal = init.signal;
    return new Promise((_resolve, reject) => {
      if (init.signal.aborted) reject(new Error("aborted"));
      else init.signal.addEventListener("abort", () => reject(new Error("aborted")), {once:true});
    });
  };
  try {
    const pending = runRemoteAgent(session, "mira", {
      taskId: "cancel-test",
      messages: [{role:"user",content:"Run a cancellable request"}]
    }, controller.signal);
    assert.ok(capturedSignal);
    controller.abort();
    await assert.rejects(pending, /cancelled/);
    assert.equal(capturedSignal.aborted, true);
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("gateway client aborts a stalled request at its bounded timeout", async () => {
  const originalFetch = globalThis.fetch;
  const originalSetTimeout = globalThis.setTimeout;
  let capturedSignal;
  globalThis.fetch = async (_url, init) => {
    capturedSignal = init.signal;
    return new Promise((_resolve, reject) => {
      init.signal.addEventListener("abort", () => reject(new Error("aborted")), {once:true});
    });
  };
  globalThis.setTimeout = (callback, _delay, ...args) => {
    queueMicrotask(() => callback(...args));
    return 0;
  };
  try {
    await assert.rejects(() => runRemoteAgent(session, "mira", {
      taskId: "timeout-test",
      messages: [{role:"user",content:"This request must time out"}]
    }), /timed out/);
    assert.equal(capturedSignal.aborted, true);
  } finally {
    globalThis.fetch = originalFetch;
    globalThis.setTimeout = originalSetTimeout;
  }
});
