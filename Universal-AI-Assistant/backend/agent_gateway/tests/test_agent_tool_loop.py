from __future__ import annotations

import asyncio
import json
import unittest

from agent_tool_loop import ToolLoopProtocolError, parse_agent_envelope, run_tool_loop


class ToolLoopTests(unittest.TestCase):
    def test_parses_final_envelope(self):
        self.assertEqual(parse_agent_envelope('{"type":"final","text":"done"}')["text"], "done")

    def test_rejects_unknown_fields_and_path_traversal(self):
        for raw in (
            '{"type":"tool_call","operation":"apk.inspect","artifactId":"../secret"}',
            '{"type":"tool_call","operation":"shell.exec","extra":true}',
            '{"type":"tool_call","operation":"apk.inspect","inputPath":"workspace/a.apk"}',
            '{"type":"final","text":"ok","tool":"shell"}',
        ):
            with self.subTest(raw=raw), self.assertRaises(ToolLoopProtocolError):
                parse_agent_envelope(raw)

    def test_tool_loop_executes_then_returns_model_final(self):
        calls = []
        async def model(messages):
            calls.append(messages[-1]["content"] if messages else "")
            if len(calls) == 1:
                return {"text": json.dumps({"type":"tool_call","operation":"apk.inspect"})}
            return {"text": json.dumps({"type":"final","text":"Inspection finished."})}
        async def execute(operation, call_index):
            self.assertEqual((operation, call_index), ("apk.inspect", 1))
            return {"job_id":"12345678-1234-1234-1234-123456789012","status":"completed","summary":"Manifest inspected"}
        result = asyncio.run(run_tool_loop([{"role":"user","content":"Inspect"}], model, execute))
        self.assertEqual(result["text"], "Inspection finished.")
        self.assertEqual(len(result["toolCalls"]), 1)
        self.assertEqual(result["toolCalls"][0]["status"], "completed")

    def test_hard_tool_call_budget_stops_execution(self):
        count = {"tools":0}
        async def model(messages):
            return {"text": json.dumps({"type":"tool_call","operation":"apk.inspect","inputPath":"uploads/a.apk"})}
        async def execute(operation, call_index):
            self.assertEqual(call_index, count["tools"] + 1)
            count["tools"] += 1
            return {"status":"completed"}
        result = asyncio.run(run_tool_loop([], model, execute, max_tool_calls=1))
        self.assertEqual(count["tools"], 1)
        self.assertEqual(result["finishReason"], "tool_limit")


if __name__ == "__main__":
    unittest.main()
