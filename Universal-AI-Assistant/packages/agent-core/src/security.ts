/** Shared policy helpers. The trusted backend must enforce these checks again. */
export type ActionKind = "read" | "write" | "delete" | "deploy" | "manage-agents" | "manage-secrets";
export type ActorRole = "guest" | "member" | "owner";
export interface ActionRequest { actorRole: ActorRole; kind: ActionKind; ownerApproved?: boolean; targetPath?: string; }
export interface AuthorizationDecision { allowed: boolean; reason: string; requiresOwnerApproval: boolean; }
const VALID_ROLES = new Set(["guest","member","owner"]);
const VALID_ACTIONS = new Set(["read","write","delete","deploy","manage-agents","manage-secrets"]);
const BLOCKED_NAMES = new Set([".env",".npmrc",".pypirc",".netrc",".ssh",".aws",".azure",".gnupg",".kube","user_profile.md","id_rsa","id_ed25519","id_ecdsa","credentials.json","secrets.json"]);

/** Accepts repository-relative POSIX paths only. Server must also resolve symlinks after canonicalization. */
export function validateRepositoryPath(input: string): { valid: boolean; normalized?: string; reason?: string } {
 if(typeof input!=="string" || !input.trim()) return {valid:false,reason:"Path is empty."};
 const raw=input.trim();
 if(raw.includes("\\") || raw.startsWith("/") || /^[a-zA-Z]:/.test(raw) || raw.includes("%") || /[\u0000-\u001f]/.test(raw))
  return {valid:false,reason:"Only safe repository-relative POSIX paths are allowed."};
 const parts=raw.split("/");
 if(parts.some(part=>!part || part==="." || part==="..")) return {valid:false,reason:"Path traversal or ambiguous path segment rejected."};
 if(parts.some(part=>{const name=part.toLowerCase();return name===".git" || BLOCKED_NAMES.has(name) || (name.startsWith(".env.") && name!==".env.example") || /^service[-_]?account.*\.json$/i.test(name) || /\.(pem|key|p12|pfx|jks|keystore)$/i.test(name);}))
  return {valid:false,reason:"Sensitive repository path is blocked."};
 return {valid:true,normalized:parts.join("/")};
}

/** UI policy only: the server must authenticate the owner and verify approval independently. */
export function authorizeAction(request: ActionRequest): AuthorizationDecision {
 if(!request || !VALID_ROLES.has(request.actorRole) || !VALID_ACTIONS.has(request.kind)) return {allowed:false,reason:"Invalid action request.",requiresOwnerApproval:true};
 const privileged=request.kind==="delete" || request.kind==="deploy" || request.kind==="manage-agents" || request.kind==="manage-secrets";
 const requiresOwnerApproval=privileged || request.kind==="write";
 if(request.targetPath){const path=validateRepositoryPath(request.targetPath);if(!path.valid)return {allowed:false,reason:path.reason??"Unsafe path.",requiresOwnerApproval};}
 if(request.actorRole==="guest" && request.kind!=="read") return {allowed:false,reason:"Guests may only read.",requiresOwnerApproval};
 if(privileged && request.actorRole!=="owner") return {allowed:false,reason:"Owner role required for this action.",requiresOwnerApproval:true};
 if(requiresOwnerApproval && request.ownerApproved !== true) return {allowed:false,reason:"Explicit owner approval is required.",requiresOwnerApproval:true};
 return {allowed:true,reason:"Policy checks passed; backend authorization is still required.",requiresOwnerApproval};
}
