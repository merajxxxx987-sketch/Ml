import unittest
from unittest.mock import Mock

from mobsf_config import (
    MobSFConfigurationError,
    build_artifact_scanner,
    build_mobsf_scanner,
)


BASE = {
    "MOBSF_BASE_URL": "https://mobsf.internal",
    "MOBSF_API_KEY": "test-secret-not-for-client",
    "MOBSF_ALLOWED_HOSTS": "mobsf.internal",
    "MOBSF_ENGINE_VERSION": "mobsf-test-build",
}


class MobSFConfigurationTests(unittest.TestCase):
    def test_policy_loader_requires_explicit_trusted_module_callable(self):
        from mobsf_config import load_mobsf_verdict_policy
        with self.assertRaises(MobSFConfigurationError):
            load_mobsf_verdict_policy({})
        from types import ModuleType
        module = ModuleType("uaa_test_policy")
        module.decide = lambda report: "rejected"
        import sys
        sys.modules["uaa_test_policy"] = module
        try:
            policy = load_mobsf_verdict_policy({
                "MOBSF_VERDICT_POLICY": "uaa_test_policy:decide"
            })
            self.assertEqual(policy({"score": 99}), "rejected")
        finally:
            sys.modules.pop("uaa_test_policy", None)

    def test_builds_backend_from_server_environment(self):
        backend = build_mobsf_scanner(
            verdict_policy=lambda report: "rejected",
            environ=BASE,
        )
        self.assertEqual(backend.engine_version, "mobsf-test-build")
        self.assertEqual(backend.client.host, "mobsf.internal")
        self.assertEqual(backend.client.api_key, BASE["MOBSF_API_KEY"])

    def test_missing_settings_fail_closed_without_echoing_secret(self):
        for missing in BASE:
            values = dict(BASE)
            values.pop(missing)
            with self.subTest(missing=missing):
                with self.assertRaises(MobSFConfigurationError) as caught:
                    build_mobsf_scanner(
                        verdict_policy=lambda report: "rejected",
                        environ=values,
                    )
                self.assertNotIn(BASE["MOBSF_API_KEY"], str(caught.exception))

    def test_http_endpoint_and_wildcard_allowlist_fail_closed(self):
        for changes in (
            {"MOBSF_BASE_URL": "http://mobsf.internal"},
            {"MOBSF_ALLOWED_HOSTS": "*"},
            {"MOBSF_ALLOWED_HOSTS": "https://mobsf.internal"},
        ):
            values = dict(BASE)
            values.update(changes)
            with self.subTest(changes=changes):
                with self.assertRaises(MobSFConfigurationError):
                    build_mobsf_scanner(
                        verdict_policy=lambda report: "rejected",
                        environ=values,
                    )

    def test_invalid_limits_fail_closed(self):
        values = dict(BASE, MOBSF_MAX_UPLOAD_BYTES="not-a-number")
        with self.assertRaises(MobSFConfigurationError):
            build_mobsf_scanner(
                verdict_policy=lambda report: "rejected",
                environ=values,
            )

    def test_composes_existing_artifact_scanner_adapter(self):
        store = Mock()
        scanner = build_artifact_scanner(
            store, verdict_policy=lambda report: "rejected", environ=BASE
        )
        self.assertIs(scanner.store, store)
        self.assertEqual(scanner.backend.engine_version, "mobsf-test-build")


if __name__ == "__main__":
    unittest.main()
