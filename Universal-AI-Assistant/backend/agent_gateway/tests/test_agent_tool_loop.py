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
        async def execute(operation, call_index, arguments=None):
            self.assertEqual((operation, call_index), ("apk.inspect", 1))
            return {"job_id":"12345678-1234-1234-1234-123456789012","status":"completed","summary":"Manifest inspected"}
        result = asyncio.run(run_tool_loop([{"role":"user","content":"Inspect"}], model, execute))
        self.assertEqual(result["text"], "Inspection finished.")
        self.assertEqual(len(result["toolCalls"]), 1)
        self.assertEqual(result["toolCalls"][0]["status"], "completed")

    def test_non_completed_tool_results_stop_before_model_can_claim_success(self):
        for status, expected in (
            ("failed", "tool_failed"),
            ("cancelled", "tool_failed"),
            ("rejected", "tool_failed"),
            ("unknown", "tool_failed"),
            ("queued", "tool_pending"),
            ("leased", "tool_pending"),
            ("running", "tool_pending"),
            ("pending", "tool_pending"),
            (None, "tool_failed"),
            (["completed"], "tool_failed"),
        ):
            with self.subTest(status=status):
                model_calls = {"count": 0}
                async def model(messages):
                    model_calls["count"] += 1
                    if model_calls["count"] == 1:
                        return {"text": json.dumps({"type":"tool_call","operation":"apk.inspect"})}
                    return {"text": json.dumps({"type":"final","text":"The operation succeeded."})}
                async def execute(operation, call_index, arguments=None):
                    return {"job_id":"12345678-1234-1234-1234-123456789012","status":status}
                result = asyncio.run(run_tool_loop([], model, execute))
                self.assertEqual(model_calls["count"], 1)
                self.assertEqual(result["finishReason"], expected)
                self.assertNotIn("succeeded", result["text"].lower())
                self.assertEqual(result["toolCalls"][0]["status"], status[:32] if isinstance(status, str) else "invalid")

    def test_hard_tool_call_budget_stops_execution(self):
        count = {"tools":0}
        async def model(messages):
            return {"text": json.dumps({"type":"tool_call","operation":"apk.inspect"})}
        async def execute(operation, call_index, arguments=None):
            self.assertEqual(call_index, count["tools"] + 1)
            count["tools"] += 1
            return {"status":"completed"}
        result = asyncio.run(run_tool_loop([], model, execute, max_tool_calls=1))
        self.assertEqual(count["tools"], 1)
        self.assertEqual(result["finishReason"], "tool_limit")


    def test_rejects_invalid_model_adapter_shape(self):
        async def model(messages):
            return {"unexpected": "payload"}
        async def execute(operation, call_index, arguments=None):
            raise AssertionError("tool must not run")
        with self.assertRaises(ToolLoopProtocolError):
            asyncio.run(run_tool_loop([], model, execute))

    def test_rejects_invalid_tool_adapter_shape(self):
        async def model(messages):
            return {"text": json.dumps({"type":"tool_call","operation":"apk.inspect"})}
        async def execute(operation, call_index, arguments=None):
            return ["not", "an", "object"]
        with self.assertRaises(ToolLoopProtocolError):
            asyncio.run(run_tool_loop([], model, execute))

    def test_only_bounded_tool_metadata_is_returned_to_model(self):
        seen = []
        async def model(messages):
            seen.append(messages[-1]["content"] if messages else "")
            if len(seen) == 1:
                return {"text": json.dumps({"type":"tool_call","operation":"apk.inspect"})}
            return {"text": json.dumps({"type":"final","text":"Done"})}
        async def execute(operation, call_index, arguments=None):
            return {
                "job_id":"12345678-1234-1234-1234-123456789012",
                "status":"completed",
                "summary":"Manifest inspected",
                "rawLog":"private raw log",
                "apiKey":"must never be forwarded"
            }
        result = asyncio.run(run_tool_loop([], model, execute))
        self.assertEqual(result["text"], "Done")
        self.assertEqual(len(seen), 2)
        self.assertNotIn("private raw log", seen[1])
        self.assertNotIn("must never be forwarded", seen[1])
        self.assertIn("Manifest inspected", seen[1])

    def test_tool_budget_rejects_boolean_and_values_above_hard_limit(self):
        async def model(messages):
            return {"text": json.dumps({"type":"final","text":"Done"})}
        async def execute(operation, call_index, arguments=None):
            raise AssertionError("tool must not run")
        for value in (True, -1, 4):
            with self.subTest(value=value), self.assertRaises(ValueError):
                asyncio.run(run_tool_loop([], model, execute, max_tool_calls=value))


    def test_tool_call_arguments_are_parsed_and_forwarded(self):
        raw = json.dumps({"type":"tool_call","operation":"github.propose","arguments":{
            "path":"Universal-AI-Assistant/README.md","content":"# safe","message":"docs: update"
        }})
        parsed = parse_agent_envelope(raw)
        self.assertEqual(parsed["arguments"]["path"], "Universal-AI-Assistant/README.md")
        seen = []
        async def model(messages):
            if not seen:
                return {"text": raw}
            return {"text": json.dumps({"type":"final","text":"Proposal queued for owner review."})}
        async def execute(operation, call_index, arguments=None):
            seen.append((operation, call_index, dict(arguments or {})))
            return {"status":"completed","job_id":"proposal-123","summary":"Pending owner approval"}
        result = asyncio.run(run_tool_loop([], model, execute))
        self.assertEqual(result["finishReason"], "stop")
        self.assertEqual(seen[0][0:2], ("github.propose", 1))
        self.assertEqual(seen[0][2]["message"], "docs: update")

    def test_rejects_oversized_or_non_object_tool_arguments(self):
        cases = (
            ("non-object arguments", '{"type":"tool_call","operation":"github.propose","arguments":[]}'),
            ("oversized arguments", '{"type":"tool_call","operation":"github.propose","arguments":{"x":"' + ("a" * 65000) + '"}}'),
            ("unpaired surrogate", '{"type":"tool_call","operation":"github.propose","arguments":{"message":"\\ud800"}}'),
            ("excessive nesting", '{"type":"tool_call","operation":"github.propose","arguments":{"x":' + "[" * 1100 + "0" + "]" * 1100 + "}}"),
        )
        for label, raw in cases:
            with self.subTest(case=label), self.assertRaises(ToolLoopProtocolError):
                parse_agent_envelope(raw)

    def test_zero_tool_budget_rejects_a_tool_call_without_claiming_limit_success(self):
        async def model(messages):
            return {"text": json.dumps({"type":"tool_call","operation":"github.propose"})}
        async def execute(operation, call_index, arguments=None):
            raise AssertionError("zero-budget tools must not execute")
        result = asyncio.run(run_tool_loop([], model, execute, max_tool_calls=0))
        self.assertEqual(result["finishReason"], "tool_failed")
        self.assertEqual(result["toolCalls"], [])

if __name__ == "__main__":
    unittest.main()
