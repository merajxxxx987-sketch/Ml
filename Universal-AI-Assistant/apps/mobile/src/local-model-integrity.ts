/** Immutable digests for the exact model revisions shipped by the Local AI downloader. */
export const LOCAL_MODEL_SHA256 = {
  "qwen3-1.7b-q4": "d2387ca2dbfee2ffabce7120d3770dadca0b293052bc2f0e138fdc940d9bc7b5",
  "qwen3-0.6b-q4": "ac2d97712095a558e31573f62f466a3f9d93990898b0ec79d7c974c1780d524a",
} as const;

export type LocalModelId = keyof typeof LOCAL_MODEL_SHA256;

export function matchesPinnedLocalModelSha256(modelId: LocalModelId, digest: string): boolean {
  return /^[a-f0-9]{64}$/.test(digest) && digest === LOCAL_MODEL_SHA256[modelId];
}
