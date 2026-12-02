import test from "node:test";
import assert from "node:assert/strict";
import {
  LOCAL_MODEL_SHA256,
  matchesPinnedLocalModelSha256
} from "../../../apps/mobile/src/local-model-integrity.ts";

test("pinned Local AI model hashes are valid SHA-256 values", () => {
  assert.match(LOCAL_MODEL_SHA256["qwen3-0.6b-q4"], /^[a-f0-9]{64}$/);
  assert.match(LOCAL_MODEL_SHA256["qwen3-1.7b-q4"], /^[a-f0-9]{64}$/);
  assert.notEqual(LOCAL_MODEL_SHA256["qwen3-0.6b-q4"], LOCAL_MODEL_SHA256["qwen3-1.7b-q4"]);
});

test("model integrity accepts only the exact pinned digest for each model", () => {
  assert.equal(matchesPinnedLocalModelSha256("qwen3-0.6b-q4", LOCAL_MODEL_SHA256["qwen3-0.6b-q4"]), true);
  assert.equal(matchesPinnedLocalModelSha256("qwen3-1.7b-q4", LOCAL_MODEL_SHA256["qwen3-1.7b-q4"]), true);
  assert.equal(matchesPinnedLocalModelSha256("qwen3-0.6b-q4", LOCAL_MODEL_SHA256["qwen3-1.7b-q4"]), false);
  assert.equal(matchesPinnedLocalModelSha256("qwen3-0.6b-q4", "not-a-digest"), false);
  assert.equal(matchesPinnedLocalModelSha256("qwen3-0.6b-q4", "a".repeat(64)), false);
});
