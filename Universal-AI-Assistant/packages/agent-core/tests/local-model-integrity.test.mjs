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

import { formatLocalKnowledgeContext } from "../../../apps/mobile/src/local-knowledge-context.ts";

test("local knowledge context ignores non-string entries and bounds each note", () => {
  const result = formatLocalKnowledgeContext(["first", null, "x".repeat(2000)]);
  assert.ok(result.startsWith("first"));
  assert.ok(result.length <= 5000);
  assert.ok(!result.includes("null"));
});

test("local knowledge context is bounded to the latest twelve notes", () => {
  const notes = Array.from({length: 15}, (_, index) => "note-" + index);
  const result = formatLocalKnowledgeContext(notes);
  assert.ok(result.includes("note-14"));
  assert.ok(!result.includes("note-2"));
});

test("local knowledge context strips control characters and rejects non-arrays", () => {
  assert.equal(formatLocalKnowledgeContext("not a note list"), "");
  assert.equal(formatLocalKnowledgeContext(["safe" + String.fromCharCode(0) + "note", null]), "safe note");
});
