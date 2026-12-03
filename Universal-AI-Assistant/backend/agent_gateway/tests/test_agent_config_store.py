import os
import tempfile
import unittest
from unittest.mock import patch

import agent_config_store


class AgentConfigStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"UAA_AGENT_CONFIG_DB_PATH": self.temp.name + "/agents.sqlite3"}, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_owner_scoped_defaults_and_custom_configuration(self):
        defaults = ["gemini", "groq"]
        before = agent_config_store.get_config("owner", "personal", "mira", defaults)
        self.assertTrue(before["enabled"])
        saved = agent_config_store.save_config("owner", "personal", "mira", {
            "enabled": False, "customInstructions": "Answer briefly in Bangla.",
            "providerPreference": ["groq", "gemini"],
        }, defaults)
        self.assertFalse(saved["enabled"])
        self.assertEqual(saved["providerPreference"], ["groq", "gemini"])
        self.assertTrue(agent_config_store.get_config("another", "personal", "mira", defaults)["enabled"])
        self.assertEqual(len(agent_config_store.list_configs("owner", "personal", {"mira": defaults})), 9)

    def test_core_agents_cannot_be_disabled_and_bad_settings_are_rejected(self):
        for agent in ("atlas", "skeptic"):
            with self.assertRaisesRegex(ValueError, "required core agents"):
                agent_config_store.save_config("owner", "personal", agent, {
                    "enabled": False, "customInstructions": "", "providerPreference": ["gemini"]
                }, ["gemini"])
        with self.assertRaises(ValueError):
            agent_config_store.save_config("owner", "personal", "mira", {
                "enabled": True, "customInstructions": "x" * 2001, "providerPreference": ["gemini"]
            }, ["gemini"])
        with self.assertRaises(ValueError):
            agent_config_store.save_config("owner", "personal", "mira", {
                "enabled": True, "customInstructions": "", "providerPreference": ["unknown"]
            }, ["gemini"])


if __name__ == "__main__":
    unittest.main()
