"""Tests for the shared national government model."""
import os
import tempfile
import unittest

os.environ.setdefault("BOT_TOKEN", "test-token")

from db import Database
from errors import GameError
import features  # noqa: F401


class GovernmentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(os.path.join(self.temp.name, "government.sqlite3"))
        for uid in (11, 22, 33, 44, 55, 66):
            self.db.touch(uid, f"user{uid}", f"User {uid}", -100)

    def tearDown(self):
        self.db.conn.close()
        self.temp.cleanup()

    def test_federation_parties_and_presidential_election(self):
        party = self.db.create_national_party(11, "حزب توسعه", "برنامه توسعه اقتصادی و علمی کشور", 100)
        self.db.join_national_party(22, party, 101)
        self.db.nominate_government_leader(11, "افزایش سرمایه‌گذاری در زیرساخت و آموزش", 102)
        self.db.nominate_government_leader(22, "گسترش پژوهش و حمایت از تولید ملی", 103)
        office, closes = self.db.start_government_election(104, duration=60)
        self.assertEqual(office, "president")
        self.db.vote_government_leader(33, 11, 105)
        self.db.vote_government_leader(44, 11, 106)
        result, _ = self.db.government_election_results(closes)
        self.assertEqual(result["winner_id"], 11)
        state, leader, cabinet, country = self.db.government_status(closes)
        self.assertEqual((state["leader_id"], leader["user_id"], country), (11, 11, "russia"))

    def test_federation_has_max_five_parties(self):
        for i, uid in enumerate((11, 22, 33, 44, 55)):
            self.db.create_national_party(uid, f"حزب شماره {i}", "برنامه توسعه پایدار و علمی", 100 + i)
        with self.assertRaises(GameError):
            self.db.create_national_party(66, "حزب ششم", "برنامه توسعه پایدار و علمی", 200)

    def test_ussr_requires_communist_party_for_candidates_and_voters(self):
        self.db.conn.execute("UPDATE world_political_state SET country='ussr' WHERE state_id=1")
        with self.assertRaises(GameError):
            self.db.nominate_government_leader(11, "برنامه توسعه علمی و صنعتی کشور", 100)
        self.db.join_national_party(11, 1, 101)
        self.db.join_national_party(22, 1, 101)
        self.db.join_national_party(33, 1, 101)
        self.db.nominate_government_leader(11, "برنامه توسعه علمی و صنعتی کشور", 102)
        office, closes = self.db.start_government_election(103, duration=60)
        self.assertEqual(office, "secretary_general")
        with self.assertRaises(GameError):
            self.db.vote_government_leader(44, 11, 104)
        self.db.vote_government_leader(22, 11, 105)
        self.db.vote_government_leader(33, 11, 106)
        result, _ = self.db.government_election_results(closes)
        self.assertEqual(result["winner_id"], 11)



    def test_electorate_is_frozen_when_government_election_opens(self):
        self.db.create_national_party(11, "حزب ثبات", "برنامه توسعه علمی و صنعتی کشور", 100)
        self.db.nominate_government_leader(11, "برنامه توسعه علمی و صنعتی کشور", 101)
        self.db.start_government_election(102, duration=60)
        self.db.touch(77, "latecomer", "Late Citizen", -100)
        with self.assertRaises(GameError):
            self.db.vote_government_leader(77, 11, 103)

    def test_election_fails_when_turnout_does_not_reach_quorum(self):
        self.db.create_national_party(11, "حزب مشارکت", "برنامه توسعه علمی و صنعتی کشور", 100)
        self.db.nominate_government_leader(11, "برنامه توسعه علمی و صنعتی کشور", 101)
        _, closes = self.db.start_government_election(102, duration=60)
        self.db.vote_government_leader(22, 11, 103)
        result, _ = self.db.government_election_results(closes)
        self.assertIsNone(result["winner_id"])
        self.assertEqual(result["quorum"], 2)
        state, leader, _, _ = self.db.government_status(closes + 1)
        self.assertIsNone(state["leader_id"])

    def test_cabinet_is_only_appointed_by_current_leader(self):
        party = self.db.create_national_party(11, "حزب سازندگی", "برنامه گسترش صنایع و دانشگاه‌ها", 100)
        self.db.nominate_government_leader(11, "برنامه توسعه علمی و صنعتی کشور", 101)
        self.db.start_government_election(102, duration=60)
        self.db.vote_government_leader(22, 11, 103)
        self.db.vote_government_leader(33, 11, 104)
        self.db.government_election_results(162)
        self.db.appoint_cabinet_member(11, "economy", 22, 163)
        with self.assertRaises(GameError):
            self.db.appoint_cabinet_member(22, "science", 33, 164)
        state, leader, cabinet, country = self.db.government_status(165)
        self.assertEqual(cabinet[0]["user_id"], 22)

    def test_recall_requires_quorum_and_majority_and_ends_government(self):
        self.db.create_national_party(11, "حزب نو", "برنامه توسعه علمی و صنعتی کشور", 100)
        self.db.nominate_government_leader(11, "برنامه توسعه علمی و صنعتی کشور", 101)
        self.db.start_government_election(102, duration=60)
        self.db.vote_government_leader(22, 11, 103)
        self.db.vote_government_leader(33, 11, 104)
        self.db.government_election_results(162)
        self.db.start_leader_recall(22, 200, duration=60)
        self.db.vote_leader_recall(22, "yes", 201)
        self.db.vote_leader_recall(33, "yes", 202)
        result = self.db.resolve_leader_recall(260)
        self.assertTrue(result["passed"])
        state, leader, cabinet, _ = self.db.government_status(261)
        self.assertIsNone(state["leader_id"])
        self.assertEqual(cabinet, [])


if __name__ == "__main__":
    unittest.main()
