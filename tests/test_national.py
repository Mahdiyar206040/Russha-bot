"""Tests for national dashboard data and daily participation."""
import os
import tempfile
import unittest

os.environ.setdefault("BOT_TOKEN", "test-token")

from db import Database
from errors import GameError


class NationalDashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(os.path.join(self.temp.name, "national.sqlite3"))
        self.db.touch(11, "alpha", "Alpha", -100)
        self.db.touch(22, "beta", "Beta", -100)

    def tearDown(self):
        self.db.conn.close()
        self.temp.cleanup()

    def test_federation_contribution_and_cooldown(self):
        self.db.conn.execute("UPDATE players SET coins=321 WHERE user_id=11")
        country, state = self.db.contribute_nationally(11, 1_800_000_000)
        self.assertEqual(country, "russia")
        self.assertEqual(state["development"], 2)
        self.assertEqual(state["science"], 1)
        self.assertEqual(state["total_contributions"], 1)
        self.assertEqual(self.db.get_player(11)["coins"], 321)
        with self.assertRaises(GameError):
            self.db.contribute_nationally(11, 1_800_000_001)

    def test_ussr_contribution_uses_science_priority(self):
        self.db.conn.execute(
            "UPDATE world_political_state SET country='ussr' WHERE state_id=1"
        )
        country, state = self.db.contribute_nationally(22, 1_800_000_000)
        self.assertEqual(country, "ussr")
        self.assertEqual(state["development"], 1)
        self.assertEqual(state["science"], 2)
        self.assertEqual(state["infrastructure"], 1)


    def test_national_council_election_and_vote_switch(self):
        self.db.nominate_national(11, "science", 1_800_000_000)
        self.db.nominate_national(22, "science", 1_800_000_000)
        candidates = self.db.national_candidates("science")
        self.assertEqual(len(candidates), 2)
        holder, votes = self.db.vote_national(11, "science", 22, 1_800_000_001)
        self.assertEqual(holder, "Beta")
        self.assertEqual(votes, 1)
        holder, votes = self.db.vote_national(11, "science", 11, 1_800_000_002)
        self.assertEqual(holder, "Alpha")
        self.assertEqual(votes, 1)
        state, positions, players = self.db.national_dashboard()
        self.assertEqual(positions[0]["user_id"], 11)
        self.assertEqual(positions[0]["votes"], 1)

    def test_non_candidate_cannot_receive_vote(self):
        with self.assertRaises(GameError):
            self.db.vote_national(11, "leader", 22, 1_800_000_000)

    def test_dashboard_returns_shared_state_and_positions(self):
        state, positions, players = self.db.national_dashboard()
        self.assertEqual(state["total_contributions"], 0)
        self.assertEqual(positions, [])
        self.assertEqual(players, 2)


if __name__ == "__main__":
    unittest.main()
