import os
import tempfile
import unittest
from unittest.mock import patch

import chat_store


class ChatStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"UAA_CHAT_DB_PATH": self.temp.name + "/chat.sqlite3"}, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_create_update_list_delete_and_owner_scope(self):
        first = chat_store.save_conversation("owner", "personal", {
            "title": "  Hello   world ", "agentId": "mira",
            "messages": [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello", "agentId": "mira"}],
        })
        cid = first["conversationId"]
        self.assertEqual(first["title"], "Hello world")
        self.assertEqual(len(chat_store.list_conversations("owner", "personal")), 1)
        updated = chat_store.save_conversation("owner", "personal", {
            "title": "Updated", "agentId": "echo",
            "messages": [{"role": "user", "content": "Translate"}, {"role": "assistant", "content": "অনুবাদ", "agentId": "echo"}],
        }, cid)
        self.assertEqual(updated["agentId"], "echo")
        with self.assertRaises(KeyError):
            chat_store.get_conversation(cid, "other", "personal")
        with self.assertRaises(KeyError):
            chat_store.delete_conversation(cid, "other", "personal")
        self.assertTrue(chat_store.delete_conversation(cid, "owner", "personal"))
        self.assertEqual(chat_store.list_conversations("owner", "personal"), [])

    def test_rejects_invalid_agent_roles_and_oversized_messages(self):
        base = {"title": "Bad", "agentId": "mira", "messages": [{"role": "system", "content": "No"}]}
        with self.assertRaises(ValueError):
            chat_store.save_conversation("owner", "personal", base)
        base["messages"] = [{"role": "user", "content": "x" * 12001}]
        with self.assertRaises(ValueError):
            chat_store.save_conversation("owner", "personal", base)
        base["messages"] = [{"role": "user", "content": "valid"}]
        base["agentId"] = "root"
        with self.assertRaises(ValueError):
            chat_store.save_conversation("owner", "personal", base)

    def test_conversation_ids_are_not_guessed_or_cross_workspace_accessible(self):
        item = chat_store.save_conversation("owner", "personal", {
            "title": "Private", "agentId": "atlas", "messages": [{"role": "user", "content": "Secret"}]
        })
        with self.assertRaises(KeyError):
            chat_store.get_conversation(item["conversationId"], "owner", "work")
        with self.assertRaises(ValueError):
            chat_store.get_conversation("../bad", "owner", "personal")


if __name__ == "__main__":
    unittest.main()
