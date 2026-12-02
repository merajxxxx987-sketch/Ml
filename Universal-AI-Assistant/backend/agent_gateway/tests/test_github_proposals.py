import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

import github_proposals


class GitHubProposalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            "UAA_GITHUB_PROPOSALS_DB_PATH": self.directory.name + "/proposals.sqlite3",
            "UAA_GITHUB_TOKEN": "github-token-that-is-long-enough",
            "UAA_GITHUB_REPOSITORY": "merajxxxx987-sketch/Ml",
            "UAA_GITHUB_BRANCH": "work/universal-ai-assistant-foundation",
        }, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.directory.cleanup()

    async def test_create_and_owner_approve_proposal(self):
        with patch.object(github_proposals.github_bridge, "read_file",
                          new=AsyncMock(return_value={"sha": "base-blob"})), \
             patch.object(github_proposals.github_bridge, "write_file",
                          new=AsyncMock(return_value={"commitSha": "new-commit", "branch": "work/universal-ai-assistant-foundation"})) as write:
            proposal = await github_proposals.create(
                "Universal-AI-Assistant/apps/mobile/example.ts",
                "export const safe = true;",
                "test: add safe example",
            )
            self.assertEqual(proposal["status"], "pending")
            detail = github_proposals.get(proposal["proposalId"])
            self.assertEqual(detail["baseSha"], "base-blob")
            result = await github_proposals.approve(proposal["proposalId"])
        self.assertEqual(result["status"], "approved")
        self.assertEqual(result["commitSha"], "new-commit")
        self.assertEqual(github_proposals.get(proposal["proposalId"])["status"], "approved")
        self.assertEqual(write.await_args.kwargs["expected_sha"], "base-blob")
        self.assertTrue(write.await_args.kwargs["enforce_expected"])

    async def test_reject_proposal_does_not_write_to_github(self):
        with patch.object(github_proposals.github_bridge, "read_file",
                          new=AsyncMock(side_effect=HTTPException(404, "missing"))):
            proposal = await github_proposals.create(
                "Universal-AI-Assistant/apps/mobile/new.ts", "export default 1;", "test: new file"
            )
        result = github_proposals.reject(proposal["proposalId"])
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(github_proposals.get(proposal["proposalId"])["status"], "rejected")

    async def test_approval_fails_if_file_changed_after_proposal(self):
        read = AsyncMock(side_effect=[{"sha": "original"}, {"sha": "changed"}])
        with patch.object(github_proposals.github_bridge, "read_file", new=read), \
             patch.object(github_proposals.github_bridge, "write_file", new=AsyncMock()) as write:
            proposal = await github_proposals.create(
                "Universal-AI-Assistant/apps/mobile/example.ts", "export const safe = true;", "test: edit"
            )
            github_proposals.get(proposal["proposalId"])
            with self.assertRaises(HTTPException) as raised:
                await github_proposals.approve(proposal["proposalId"])
        self.assertEqual(raised.exception.status_code, 409)
        self.assertEqual(github_proposals.get(proposal["proposalId"])["status"], "conflict")
        write.assert_not_awaited()

    async def test_approval_rejects_tampered_proposal_content(self):
        with patch.object(github_proposals.github_bridge, "read_file",
                          new=AsyncMock(return_value={"sha": "base-blob"})), \
             patch.object(github_proposals.github_bridge, "write_file", new=AsyncMock()) as write:
            proposal = await github_proposals.create(
                "Universal-AI-Assistant/apps/mobile/example.ts", "export const safe = true;", "test: integrity"
            )
            github_proposals.get(proposal["proposalId"])
            db = github_proposals._database()
            try:
                db.execute(
                    "UPDATE github_change_proposals SET content=? WHERE proposal_id=?",
                    ("export const compromised = true;", proposal["proposalId"]),
                )
            finally:
                db.close()
            with self.assertRaises(HTTPException) as raised:
                await github_proposals.approve(proposal["proposalId"])
        self.assertEqual(raised.exception.status_code, 409)
        write.assert_not_awaited()

    async def test_owner_must_open_full_preview_before_approval(self):
        with patch.object(github_proposals.github_bridge, "read_file",
                          new=AsyncMock(return_value={"sha": "base-blob"})), \\
             patch.object(github_proposals.github_bridge, "write_file",
                          new=AsyncMock(return_value={"commitSha": "approved-commit", "branch": "work/universal-ai-assistant-foundation"})) as write:
            proposal = await github_proposals.create(
                "Universal-AI-Assistant/apps/mobile/example.ts",
                "export const previewRequired = true;",
                "test: preview gate",
            )
            with self.assertRaises(HTTPException) as raised:
                await github_proposals.approve(proposal["proposalId"])
            self.assertEqual(raised.exception.status_code, 409)
            self.assertEqual(github_proposals.get(proposal["proposalId"])["previewedAt"] is not None, True)
            result = await github_proposals.approve(proposal["proposalId"])
        self.assertEqual(result["status"], "approved")
        write.assert_awaited_once()

    async def test_proposal_rejects_secret_material(self):
        with self.assertRaises(HTTPException) as raised:
            await github_proposals.create(
                "Universal-AI-Assistant/apps/mobile/config.ts",
                'const api_key = "this-is-a-long-secret-value";',
                "test: config",
            )
        self.assertEqual(raised.exception.status_code, 400)

    async def test_proposal_rejects_empty_or_nul_content(self):
        for content in ("", "   ", "export const value = 1;" + chr(0)):
            with self.subTest(content=repr(content)), self.assertRaises(HTTPException) as raised:
                await github_proposals.create(
                    "Universal-AI-Assistant/apps/mobile/a.ts", content, "test: invalid content"
                )
            self.assertEqual(raised.exception.status_code, 400)

    async def test_proposal_size_uses_utf8_bytes_not_character_count(self):
        with self.assertRaises(HTTPException) as raised:
            await github_proposals.create(
                "Universal-AI-Assistant/apps/mobile/large.ts",
                "ব" * 22000,
                "test: multibyte content",
            )
        self.assertEqual(raised.exception.status_code, 413)

    async def test_proposal_size_is_limited_to_complete_mobile_preview(self):
        with self.assertRaises(HTTPException) as raised:
            await github_proposals.create(
                "Universal-AI-Assistant/apps/mobile/large.ts",
                "x" * 64001,
                "test: large proposal",
            )
        self.assertEqual(raised.exception.status_code, 413)

    async def test_proposal_path_cannot_escape_project_root(self):
        with self.assertRaises(HTTPException) as raised:
            await github_proposals.create("../../README.md", "safe", "test: escape")
        self.assertEqual(raised.exception.status_code, 400)


    async def test_proposal_rejects_non_text_and_invalid_unicode_inputs(self):
        invalid_inputs = (
            (None, "safe", "test: invalid"),
            ("Universal-AI-Assistant/apps/mobile/a.ts", None, "test: invalid"),
            ("Universal-AI-Assistant/apps/mobile/a.ts", "safe", None),
            ("Universal-AI-Assistant/apps/mobile/a.ts", "safe", chr(0xD800)),
            ("Universal-AI-Assistant/apps/mobile/a.ts", chr(0xD800), "test: invalid"),
        )
        for path, content, message in invalid_inputs:
            with self.subTest(path=path, content_type=type(content).__name__):
                with self.assertRaises(HTTPException):
                    await github_proposals.create(path, content, message)

    async def test_proposal_rejects_control_characters_in_commit_message(self):
        with self.assertRaises(HTTPException) as raised:
            await github_proposals.create(
                "Universal-AI-Assistant/apps/mobile/a.ts",
                "export const safe = true;",
                "test: invalid" + chr(10) + "message",
            )
        self.assertEqual(raised.exception.status_code, 400)

if __name__ == "__main__":
    unittest.main()
