import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException

import github_bridge


class GitHubBridgeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "UAA_GITHUB_TOKEN": "github-token-that-is-long-enough",
            "UAA_GITHUB_REPOSITORY": "merajxxxx987-sketch/Ml",
            "UAA_GITHUB_BRANCH": "work/universal-ai-assistant-foundation",
        }, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_project_path_allowlist_rejects_secrets_and_traversal(self):
        self.assertEqual(
            github_bridge.validate_project_path("Universal-AI-Assistant/apps/mobile/App.tsx"),
            "Universal-AI-Assistant/apps/mobile/App.tsx",
        )
        for path in (
            "../../README.md",
            "README.md",
            "Universal-AI-Assistant/.env",
            "Universal-AI-Assistant/config/credentials.json",
            "Universal-AI-Assistant/private/notes.txt",
            "Universal-AI-Assistant/config/secret_config.py",
            "Universal-AI-Assistant/release/signing.keystore",
            "Universal-AI-Assistant/app.apk",
        ):
            with self.subTest(path=path):
                with self.assertRaises(HTTPException):
                    github_bridge.validate_project_path(path)

    def test_github_bridge_fails_closed_without_server_token(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(HTTPException) as raised:
                github_bridge.github_config()
        self.assertEqual(raised.exception.status_code, 503)

    def test_bridge_cannot_be_reconfigured_to_write_main_or_another_repo(self):
        with patch.dict(os.environ, {"UAA_GITHUB_BRANCH": "main"}):
            with self.assertRaises(HTTPException) as raised:
                github_bridge.github_config()
        self.assertEqual(raised.exception.status_code, 503)

    async def test_write_file_reads_existing_sha_and_commits_only_to_feature_branch(self):
        async def fake_request(method, endpoint, **kwargs):
            if method == "GET":
                return {"sha": "existing-content-sha"}
            self.assertEqual(method, "PUT")
            self.assertIn("/contents/Universal-AI-Assistant/", endpoint)
            self.assertEqual(kwargs["json"]["branch"], github_bridge.DEFAULT_BRANCH)
            self.assertEqual(kwargs["json"]["sha"], "existing-content-sha")
            return {"commit": {"sha": "new-commit"}, "content": {"sha": "new-content"}}

        with patch.object(github_bridge, "_request", new=AsyncMock(side_effect=fake_request)):
            result = await github_bridge.write_file(
                "Universal-AI-Assistant/apps/mobile/App.tsx", "export default 1;", "test: update app"
            )
        self.assertEqual(result["commitSha"], "new-commit")
        self.assertEqual(result["operation"], "updated")


    async def test_approved_write_rejects_a_stale_base_sha_before_commit(self):
        async def fake_request(method, endpoint, **kwargs):
            self.assertEqual(method, "GET")
            return {"sha": "newer-blob"}
        with patch.object(github_bridge, "_request", new=AsyncMock(side_effect=fake_request)) as request:
            with self.assertRaises(HTTPException) as raised:
                await github_bridge.write_file(
                    "Universal-AI-Assistant/apps/mobile/App.tsx",
                    "export default 2;",
                    "test: stale update",
                    expected_sha="older-blob",
                    enforce_expected=True,
                )
        self.assertEqual(raised.exception.status_code, 409)
        request.assert_awaited_once()

    async def test_write_file_blocks_obvious_credentials(self):
        with self.assertRaises(HTTPException) as raised:
            await github_bridge.write_file(
                "Universal-AI-Assistant/apps/mobile/config.ts",
                'const api_key = "this-is-a-long-secret-value";',
                "test: add config",
            )
        self.assertEqual(raised.exception.status_code, 400)

    async def test_dispatch_build_uses_only_the_fixed_project_workflow(self):
        async def fake_request(method, endpoint, **kwargs):
            self.assertEqual(method, "POST")
            self.assertEqual(
                endpoint,
                "/repos/merajxxxx987-sketch/Ml/actions/workflows/universal-ai-assistant.yml/dispatches",
            )
            self.assertEqual(kwargs["json"], {"ref": github_bridge.DEFAULT_BRANCH})
            return {}

        with patch.object(github_bridge, "_request", new=AsyncMock(side_effect=fake_request)):
            result = await github_bridge.dispatch_build()
        self.assertTrue(result["accepted"])
        self.assertEqual(result["branch"], github_bridge.DEFAULT_BRANCH)


    async def test_latest_build_status_returns_empty_when_no_runs_exist(self):
        async def fake_request(method, endpoint, **kwargs):
            self.assertEqual(method, "GET")
            self.assertIn("/actions/workflows/universal-ai-assistant.yml/runs", endpoint)
            self.assertEqual(kwargs["params"]["branch"], github_bridge.DEFAULT_BRANCH)
            return {"workflow_runs": []}
        with patch.object(github_bridge, "_request", new=AsyncMock(side_effect=fake_request)):
            result = await github_bridge.latest_build_status()
        self.assertIsNone(result["latest"])
        self.assertEqual(result["branch"], github_bridge.DEFAULT_BRANCH)

    async def test_build_status_rejects_runs_from_any_other_branch(self):
        async def fake_request(method, endpoint, **kwargs):
            return {"head_branch": "main"}
        with patch.object(github_bridge, "_request", new=AsyncMock(side_effect=fake_request)):
            with self.assertRaises(HTTPException) as raised:
                await github_bridge.build_status(123)
        self.assertEqual(raised.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
