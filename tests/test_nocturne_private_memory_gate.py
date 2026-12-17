import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nocturne.expert.private_memory_gate import may_access_private_memory


class PrivateMemoryGateTests(unittest.TestCase):
    def test_configured_owner_private_dm_allowed(self):
        self.assertTrue(may_access_private_memory(enabled=True, chat_type="private", user_id=123, owner_user_ids=[123]))

    def test_disabled_or_empty_allowlist_denied(self):
        self.assertFalse(may_access_private_memory(enabled=False, chat_type="private", user_id=123, owner_user_ids=[123]))
        self.assertFalse(may_access_private_memory(enabled=True, chat_type="private", user_id=123, owner_user_ids=[]))

    def test_owner_group_denied(self):
        for chat_type in ("group", "supergroup", "channel"):
            self.assertFalse(may_access_private_memory(enabled=True, chat_type=chat_type, user_id=123, owner_user_ids=[123]))

    def test_stranger_private_dm_denied(self):
        self.assertFalse(may_access_private_memory(enabled=True, chat_type="private", user_id=456, owner_user_ids=[123]))

    def test_missing_or_boolean_id_denied(self):
        self.assertFalse(may_access_private_memory(enabled=True, chat_type="private", user_id=None, owner_user_ids=[123]))
        self.assertFalse(may_access_private_memory(enabled=True, chat_type="private", user_id=True, owner_user_ids=[123]))

    def test_username_or_mention_cannot_grant_access(self):
        self.assertFalse(may_access_private_memory(enabled=True, chat_type="private", user_id=456, owner_user_ids=[123]))


if __name__ == "__main__":
    unittest.main()
