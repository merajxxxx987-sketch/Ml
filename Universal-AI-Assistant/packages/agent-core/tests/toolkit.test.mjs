import test from "node:test";
import assert from "node:assert/strict";
import { TOOL_CATALOG, TOOL_CATEGORIES, getToolDefinition, validateToolProbe } from "../src/toolkit.ts";

test("tool catalog contains the core Android and reverse-engineering tools",()=>{
  for(const id of ["jadx","apktool","android-sdk","gradle","adb","logcat","mobsf","git","python","node","java"])
    assert.ok(getToolDefinition(id), "missing "+id);
});
test("every tool is marked for isolated backend execution",()=>{
  assert.ok(TOOL_CATALOG.length >= 10);
  for(const tool of TOOL_CATALOG) assert.equal(tool.requiresSandbox,true);
});
test("tool identifiers are unique and categories are represented",()=>{
  const ids=TOOL_CATALOG.map(t=>t.id);
  assert.equal(new Set(ids).size,ids.length);
  for(const category of TOOL_CATEGORIES) assert.ok(TOOL_CATALOG.some(t=>t.category===category.id));
});
test("probe validation accepts known tools and rejects unknown tools",()=>{
  const checkedAt=new Date().toISOString();
  assert.equal(validateToolProbe({toolId:"jadx",availability:"available",version:"1.5",checkedAt}),true);
  assert.equal(validateToolProbe({toolId:"unknown-shell",availability:"available",checkedAt}),false);
  assert.equal(validateToolProbe({toolId:"jadx",availability:"installed",checkedAt}),false);
});
