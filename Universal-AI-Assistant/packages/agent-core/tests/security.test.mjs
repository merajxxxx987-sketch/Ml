import test from "node:test";
import assert from "node:assert/strict";
import { authorizeAction, validateRepositoryPath } from "../src/security.ts";

test("repository paths reject traversal and absolute paths", () => {
  assert.equal(validateRepositoryPath("../secret").valid, false);
  assert.equal(validateRepositoryPath("/etc/passwd").valid, false);
  assert.equal(validateRepositoryPath("C:/secret").valid, false);
  assert.equal(validateRepositoryPath("%2e%2e/secret").valid, false);
  assert.equal(validateRepositoryPath("src/app.ts").normalized, "src/app.ts");\n  assert.equal(validateRepositoryPath(".env.example").valid, true);
});

test("repository paths block credentials and private profiles", () => {
  for (const path of [".env", "config/.env.local", "UNIVERSAL_AGENT/USER_PROFILE.md", ".git/config", "keys/id_rsa", ".env.development", "keys/private.pem", ".npmrc", "service-account-prod.json"]) {
    assert.equal(validateRepositoryPath(path).valid, false, path);
  }
});

test("guest cannot write and member cannot deploy", () => {
  assert.equal(authorizeAction({ actorRole: "guest", kind: "write", ownerApproved: true }).allowed, false);
  assert.equal(authorizeAction({ actorRole: "member", kind: "deploy", ownerApproved: true }).allowed, false);
});

test("owner write requires explicit approval; approved owner write passes policy", () => {
  assert.equal(authorizeAction({ actorRole: "owner", kind: "write" }).allowed, false);
  assert.equal(authorizeAction({ actorRole: "owner", kind: "write", ownerApproved: true, targetPath: "src/app.ts" }).allowed, true);
});

test("even owner cannot access blocked paths", () => {
  assert.equal(authorizeAction({ actorRole: "owner", kind: "read", targetPath: ".env" }).allowed, false);
});

test("encoded paths and malformed approval values are rejected",()=>{
 assert.equal(validateRepositoryPath("%252e%252e/secret").valid,false);
 assert.equal(authorizeAction({actorRole:"owner",kind:"write",ownerApproved:"yes"}).allowed,false);
 assert.equal(authorizeAction({actorRole:"unknown",kind:"read"}).allowed,false);
});
