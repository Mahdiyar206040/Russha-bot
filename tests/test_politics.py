"""Regression tests for the global political transition and preserved player assets."""
import os
import tempfile
import unittest

os.environ.setdefault("BOT_TOKEN", "test-token")

from db import Database


class GlobalPoliticalTransitionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(os.path.join(self.temp.name, "test.sqlite3"))
        self.users = [101, 102, 103, 104, 105]
        for index, user_id in enumerate(self.users):
            self.db.touch(user_id, None, f"Player {user_id}", -1000 - index)
        self.db.conn.execute("UPDATE players SET created_at=1700000000, reputation=5")
        self.db.conn.executemany(
            """INSERT INTO world_national_contributions
               (user_id,last_contributed_at,contributions) VALUES(?,?,?)""",
            [(user_id, 1700000000, 2) for user_id in self.users]
        )

    def tearDown(self):
        self.db.conn.close()
        self.temp.cleanup()

    def _run_referendum(self, start, expected_country):
        for user_id in self.users:
            self.db.contribute_global_movement(user_id, start)
        self.db.start_global_political_referendum(start + 1)
        for user_id in self.users[:3]:
            self.db.cast_global_political_vote(user_id, "change", start + 2)
        for user_id in self.users[3:]:
            self.db.cast_global_political_vote(user_id, "stay", start + 2)
        _, country, change, stay, quorum, passed, eligible = self.db.finalize_global_political_referendum(start + 86402)
        self.assertTrue(passed)
        self.assertEqual((change, stay, quorum, eligible), (3, 2, 3, 5))
        self.assertEqual(country, expected_country)

    def test_global_transition_round_trip_preserves_wallets(self):
        for user_id in self.users:
            self.db.conn.execute("UPDATE players SET coins=777 WHERE user_id=?", (user_id,))
        self._run_referendum(1_800_000_000, "ussr")
        self._run_referendum(1_800_100_000, "russia")
        for user_id in self.users:
            self.assertEqual(self.db.get_player(user_id)["coins"], 777)

    def test_referendum_excludes_unqualified_citizens_and_rechecks_eligibility(self):
        start = 1_800_000_000
        for user_id in self.users:
            self.db.contribute_global_movement(user_id, start)
        self.db.conn.execute(
            "UPDATE players SET created_at=?, reputation=0 WHERE user_id=?",
            (start - 86400, self.users[4])
        )
        closes, country, eligible_count = self.db.start_global_political_referendum(start + 1)
        self.assertEqual(eligible_count, 4)
        with self.assertRaises(Exception):
            self.db.cast_global_political_vote(self.users[4], "change", start + 2)
        self.db.cast_global_political_vote(self.users[0], "change", start + 2)
        self.db.cast_global_political_vote(self.users[1], "change", start + 2)
        self.db.cast_global_political_vote(self.users[2], "stay", start + 2)
        self.db.cast_global_political_vote(self.users[3], "stay", start + 2)
        result = self.db.finalize_global_political_referendum(closes)
        self.assertEqual(result[-1], 4)

    def test_electorate_is_frozen_when_referendum_starts(self):
        for user_id in self.users:
            self.db.contribute_global_movement(user_id, 1_800_000_000)
        self.db.start_global_political_referendum(1_800_000_001)
        self.db.touch(999, None, "Late Player", -9999)
        with self.assertRaises(Exception):
            self.db.cast_global_political_vote(999, "change", 1_800_000_002)
        state, change, stay, players = self.db.global_political_status()
        self.assertEqual(players, 6)
        self.assertEqual((change, stay), (0, 0))


if __name__ == "__main__":
    unittest.main()
