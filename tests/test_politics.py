"""Regression tests for the group political transition system."""
import os
import tempfile
import unittest

os.environ.setdefault("BOT_TOKEN", "test-token")

from db import Database


class PoliticalTransitionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(os.path.join(self.temp.name, "test.sqlite3"))
        self.chat_id = -1001234567890
        self.users = [101, 102, 103, 104, 105]
        for user_id in self.users:
            self.db.touch(user_id, None, f"Player {user_id}", self.chat_id)

    def tearDown(self):
        self.db.conn.close()
        self.temp.cleanup()

    def _run_referendum(self, start, expected_country):
        for user_id in self.users:
            self.db.contribute_political_movement(self.chat_id, user_id, start)
        self.db.start_political_referendum(self.chat_id, start + 1)
        for user_id in self.users[:3]:
            self.db.cast_political_vote(self.chat_id, user_id, "change", start + 2)
        for user_id in self.users[3:]:
            self.db.cast_political_vote(self.chat_id, user_id, "stay", start + 2)
        country, change, stay, quorum, passed = self.db.finalize_political_referendum(
            self.chat_id, start + 86402
        )
        self.assertTrue(passed)
        self.assertEqual((change, stay, quorum), (3, 2, 3))
        self.assertEqual(country, expected_country)

    def test_group_can_switch_to_ussr_and_back_without_changing_wallets(self):
        for user_id in self.users:
            self.db.conn.execute("UPDATE players SET coins=777 WHERE user_id=?", (user_id,))
        self._run_referendum(1_800_000_000, "ussr")
        self._run_referendum(1_800_100_000, "russia")
        for user_id in self.users:
            self.assertEqual(self.db.get_player(user_id)["coins"], 777)


if __name__ == "__main__":
    unittest.main()
