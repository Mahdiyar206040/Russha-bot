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
        # Fixture citizens meet the candidacy baseline; focused tests verify blocks.
        self.db.conn.execute("UPDATE players SET created_at=-604800, reputation=30")
        self.db.conn.executemany(
            """INSERT INTO world_national_contributions
               (user_id,last_contributed_at,contributions) VALUES(?,?,?)""",
            [(uid, 0, 5) for uid in (11, 22, 33, 44, 55, 66)]
        )

    def tearDown(self):
        self.db.conn.close()
        self.temp.cleanup()

    def test_leadership_candidacy_requires_age_reputation_and_civic_activity(self):
        self.db.conn.execute("UPDATE players SET created_at=150, reputation=10 WHERE user_id=66")
        self.db.conn.execute(
            "UPDATE world_national_contributions SET contributions=1 WHERE user_id=66"
        )
        self.db.create_national_party(66, "حزب شهروند", "برنامه توسعه علمی و صنعتی کشور", 200)
        status = self.db.government_candidacy_status(66, 200 + 86400)
        self.assertFalse(status["eligible"])
        self.assertEqual(status["account_days"], 1)
        self.assertEqual(status["reputation"], 10)
        self.assertEqual(status["activity_count"], 1)
        with self.assertRaises(GameError):
            self.db.nominate_government_leader(66, "برنامه توسعه علمی و صنعتی کشور", 200 + 86400)

    def test_candidacy_status_accepts_qualified_federation_citizen(self):
        self.db.create_national_party(11, "حزب شهروندان", "برنامه توسعه علمی و صنعتی کشور", 100)
        status = self.db.government_candidacy_status(11, 8 * 86400)
        self.assertTrue(status["eligible"])
        self.assertEqual(status["party_name"], "حزب شهروندان")

    def test_voter_eligibility_rejects_new_low_reputation_or_inactive_citizens(self):
        self.db.conn.execute("UPDATE players SET created_at=100, reputation=0 WHERE user_id=66")
        ok, reason = self.db.voter_eligibility_status(66, 100 + 86400)
        self.assertFalse(ok)
        self.assertTrue(reason)
        self.db.conn.execute("UPDATE players SET created_at=-604800, reputation=5 WHERE user_id=66")
        self.db.conn.execute("UPDATE world_national_contributions SET contributions=1 WHERE user_id=66")
        ok, reason = self.db.voter_eligibility_status(66, 100)
        self.assertFalse(ok)
        self.assertIn("۲ مشارکت", reason)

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
        for uid in (11, 22, 33):
            self.db.nominate_central_committee(uid, "برنامه تقویت شوراها و توسعه علمی کشور", 102)
        committee_closes, electorate = self.db.start_central_committee_election(11, 103, duration=60)
        self.assertEqual(electorate, 3)
        self.db.vote_central_committee(11, 22, 104)
        self.db.vote_central_committee(22, 33, 105)
        self.db.vote_central_committee(33, 11, 106)
        committee_result = self.db.resolve_central_committee_election(committee_closes)
        self.assertEqual(committee_result["elected"], 3)
        self.db.nominate_government_leader(11, "برنامه توسعه علمی و صنعتی کشور", 163)
        office, closes = self.db.start_government_election(164, duration=60)
        self.assertEqual(office, "secretary_general")
        with self.assertRaises(GameError):
            self.db.vote_government_leader(44, 11, 165)
        self.db.vote_government_leader(22, 11, 166)
        self.db.vote_government_leader(33, 11, 167)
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


    def test_regime_change_resets_leader_and_cabinet_but_preserves_personal_assets(self):
        self.db.conn.execute("UPDATE players SET coins=777 WHERE user_id=11")
        self.db.create_national_party(11, "حزب پایدار", "برنامه توسعه علمی و صنعتی کشور", 100)
        self.db.nominate_government_leader(11, "برنامه توسعه علمی و صنعتی کشور", 101)
        self.db.start_government_election(102, duration=60)
        self.db.vote_government_leader(22, 11, 103)
        self.db.vote_government_leader(33, 11, 104)
        self.db.government_election_results(162)
        self.db.appoint_cabinet_member(11, "economy", 22, 163)
        self.db.conn.execute(
            "UPDATE world_political_state SET referendum_closes_at=200 WHERE state_id=1"
        )
        self.db.conn.executemany(
            "INSERT INTO world_political_electorate(user_id) VALUES(?)",
            [(11,), (22,), (33,), (44,)]
        )
        self.db.conn.executemany(
            "INSERT INTO world_political_votes(user_id,vote,voted_at) VALUES(?,?,?)",
            [(11, "change", 150), (22, "change", 151), (33, "stay", 152)]
        )
        old_country, new_country, *_ = self.db.finalize_global_political_referendum(200)
        self.assertEqual((old_country, new_country), ("russia", "ussr"))
        state, leader, cabinet, country = self.db.government_status(201)
        self.assertEqual(country, "ussr")
        self.assertIsNone(state["leader_id"])
        self.assertIsNone(leader)
        self.assertEqual(cabinet, [])
        self.assertEqual(self.db.get_player(11)["coins"], 777)

    def test_cabinet_minister_can_submit_report(self):
        self.db.create_national_party(11, "حزب گزارش", "برنامه توسعه علمی و صنعتی کشور", 100)
        self.db.nominate_government_leader(11, "برنامه توسعه علمی و صنعتی کشور", 101)
        self.db.start_government_election(102, duration=60)
        self.db.vote_government_leader(22, 11, 103)
        self.db.vote_government_leader(33, 11, 104)
        self.db.government_election_results(162)
        self.db.appoint_cabinet_member(11, "economy", 22, 163)
        report_id = self.db.submit_ministry_report(22, "گزارش عملکرد وزارت اقتصاد در این دوره", 164)
        self.assertEqual(report_id, 1)
        with self.assertRaises(GameError):
            self.db.submit_ministry_report(44, "گزارش عملکرد وزارت اقتصاد در این دوره", 165)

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
