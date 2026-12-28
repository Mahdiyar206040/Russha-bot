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
        holder, votes = self.db.vote_national(22, "science", 11, 1_800_000_002)
        self.assertEqual(holder, "Alpha")
        self.assertEqual(votes, 1)
        state, positions, players = self.db.national_dashboard()
        self.assertEqual(positions[0]["user_id"], 11)
        self.assertEqual(positions[0]["votes"], 1)

    def test_non_candidate_cannot_receive_vote(self):
        with self.assertRaises(GameError):
            self.db.vote_national(11, "leader", 22, 1_800_000_000)


    def test_national_law_vote_can_change_and_pass(self):
        law_id = self.db.propose_national_law(11, "افزایش بودجه دانشگاه‌ها", 1_800_000_000)
        self.assertEqual(law_id, 1)
        self.db.vote_national_law(11, law_id, "yes", 1_800_000_001)
        yes, no = self.db.vote_national_law(22, law_id, "no", 1_800_000_002)
        self.assertEqual((yes, no), (1, 1))
        yes, no = self.db.vote_national_law(22, law_id, "yes", 1_800_000_003)
        self.assertEqual((yes, no), (2, 0))
        laws = self.db.national_laws(1_800_000_004)
        self.assertEqual(laws[0]["status"], "open")
        self.assertEqual((laws[0]["yes_votes"], laws[0]["no_votes"]), (2, 0))

    def test_law_closes_after_deadline_and_only_one_open(self):
        self.db.propose_national_law(11, "توسعه مراکز آموزشی", 100, duration=60)
        with self.assertRaises(GameError):
            self.db.propose_national_law(22, "ساخت مسیرهای تازه", 110)
        laws = self.db.national_laws(161)
        self.assertEqual(laws[0]["status"], "rejected")
        self.assertEqual(self.db.propose_national_law(22, "ساخت مسیرهای تازه", 162), 2)

    def test_only_elected_official_can_submit_ministry_report(self):
        with self.assertRaises(GameError):
            self.db.submit_ministry_report(11, "گزارش پیشرفت برنامه علمی", 100)
        self.db.nominate_national(11, "science", 100)
        self.db.nominate_national(22, "science", 100)
        self.db.vote_national(22, "science", 11, 101)
        report_id = self.db.submit_ministry_report(11, "گزارش پیشرفت برنامه علمی", 102)
        self.assertEqual(report_id, 1)
        self.assertEqual(len(self.db.latest_ministry_reports()), 1)

    def test_national_project_daily_limit_and_completion_reward(self):
        self.db.conn.execute(
            "UPDATE world_national_projects SET progress=target-1 WHERE project_id=1"
        )
        before = self.db.national_dashboard()[0]["science"]
        project, completed = self.db.contribute_to_project(11, 1, 1_800_000_000)
        self.assertTrue(completed)
        self.assertEqual(project["status"], "completed")
        self.assertEqual(self.db.national_dashboard()[0]["science"], before + 10)
        with self.assertRaises(GameError):
            self.db.contribute_to_project(22, 1, 1_800_000_001)


    def test_country_specific_technology_trees(self):
        russia = self.db.technology_catalog("russia")
        ussr = self.db.technology_catalog("ussr")
        self.assertEqual(russia[0]["key"], "private_innovation")
        self.assertEqual(ussr[0]["key"], "collective_science")
        self.assertEqual(russia[-1]["key"], "orbital_research")
        self.assertEqual(ussr[-1]["key"], "space_science")

    def test_research_requires_prerequisite_and_has_daily_cooldown(self):
        with self.assertRaises(GameError):
            self.db.contribute_research(11, "advanced_engineering", 1_800_000_000)
        result = self.db.contribute_research(11, "private_innovation", 1_800_000_000)
        self.assertEqual(result[2:4], (1, 10))
        with self.assertRaises(GameError):
            self.db.contribute_research(11, "private_innovation", 1_800_000_001)
        for day in range(1, 10):
            self.db.contribute_research(11, "private_innovation", 1_800_000_000 + day * 86400)
        catalog = self.db.technology_catalog("russia")
        self.assertTrue(catalog[0]["completed"])
        self.assertFalse(catalog[1]["completed"])
        self.db.contribute_research(11, "advanced_engineering", 1_801_000_000)

    def test_space_program_requires_final_technology_and_advances_stages(self):
        with self.assertRaises(GameError):
            self.db.contribute_space_program(11, 1_800_000_000)
        self.db.conn.execute(
            """INSERT INTO world_technology_progress
               (country, technology_key, progress, completed_at)
               VALUES ('russia', 'orbital_research', 30, 1)"""
        )
        stage = 0
        for day in range(30):
            _, stage, progress, completed = self.db.contribute_space_program(
                11, 1_800_000_000 + day * 86400
            )
        self.assertEqual(stage, 3)
        self.assertEqual(progress, 0)
        self.assertTrue(completed)
        self.assertEqual(self.db.space_program_status()[1]["stage"], 3)

    def test_dashboard_returns_shared_state_and_positions(self):
        state, positions, players = self.db.national_dashboard()
        self.assertEqual(state["total_contributions"], 0)
        self.assertEqual(positions, [])
        self.assertEqual(players, 2)


    def test_media_post_reaction_and_reputation(self):
        post_id = self.db.publish_media(
            11, "گزارش توسعه علمی", "این گزارش درباره پیشرفت مراکز پژوهشی کشور است.", 1_800_000_000
        )
        self.assertEqual(post_id, 1)
        self.assertEqual(self.db.citizen_profile(11)["reputation"], 2)
        with self.assertRaises(GameError):
            self.db.publish_media(
                11, "گزارش دوم", "این متن برای آزمایش محدودیت روزانه انتشار است.", 1_800_000_001
            )
        applause = self.db.react_to_media(22, post_id, 1_800_000_002)
        self.assertEqual(applause, 1)
        self.assertEqual(self.db.citizen_profile(11)["reputation"], 3)
        with self.assertRaises(GameError):
            self.db.react_to_media(22, post_id, 1_800_000_003)
        with self.assertRaises(GameError):
            self.db.react_to_media(11, post_id, 1_800_000_004)

    def test_daily_mission_claim_is_atomic_and_once_per_day(self):
        self.db.publish_media(
            11, "یادداشت روزانه", "این یک متن آزمایشی برای تکمیل مأموریت انتشار است.", 1_800_000_000
        )
        missions = self.db.daily_missions(11, 1_800_000_000)
        publish = next(item for item in missions if item["key"] == "publish")
        self.assertEqual(publish["progress"], 1)
        reward, balance = self.db.claim_daily_mission(11, "publish", 1_800_000_001)
        self.assertEqual(reward, 10)
        self.assertEqual(balance, 10)
        with self.assertRaises(GameError):
            self.db.claim_daily_mission(11, "publish", 1_800_000_002)

    def test_project_contribution_counts_for_daily_mission(self):
        self.db.contribute_to_project(11, 1, 1_800_000_000)
        missions = self.db.daily_missions(11, 1_800_000_000)
        project = next(item for item in missions if item["key"] == "project")
        self.assertEqual(project["progress"], 1)
        reward, balance = self.db.claim_daily_mission(11, "project", 1_800_000_001)
        self.assertEqual((reward, balance), (10, 10))


    def test_goods_market_escrow_tax_and_partial_fill(self):
        self.db.conn.execute("UPDATE players SET coins=1000 WHERE user_id IN (11,22)")
        cost, stock = self.db.produce_goods(11, "steel", 10)
        self.assertEqual((cost, stock), (150, 10))
        listing = self.db.create_market_listing(11, "steel", 8, 30, 1_800_000_000)
        self.assertEqual(self.db.market_inventory(11)["steel"], 2)
        key, qty, total, tax, received, remaining = self.db.buy_market_listing(22, listing, 3, 1_800_000_001)
        self.assertEqual((key, qty, total, tax, received, remaining), ("steel", 3, 90, 2, 88, 5))
        self.assertEqual(self.db.market_inventory(22)["steel"], 3)
        self.assertEqual(self.db.get_player(11)["coins"], 1000 - 150 + 88)
        economy, trades, active = self.db.market_economy_status()
        self.assertEqual(economy["treasury"], 2)
        self.assertEqual((trades, active), (1, 1))

    def test_market_rejects_self_purchase_and_restores_cancelled_stock(self):
        self.db.conn.execute("UPDATE players SET coins=1000 WHERE user_id=11")
        self.db.produce_goods(11, "grain", 5)
        listing = self.db.create_market_listing(11, "grain", 4, 10, 1_800_000_000)
        with self.assertRaises(GameError):
            self.db.buy_market_listing(11, listing, 1, 1_800_000_001)
        key, returned = self.db.cancel_market_listing(11, listing)
        self.assertEqual((key, returned), ("grain", 4))
        self.assertEqual(self.db.market_inventory(11)["grain"], 5)

    def test_passed_market_tax_policy_is_applied_only_after_deadline(self):
        law_id = self.db.propose_national_policy(11, "market_tax", 7, 1_800_000_000, duration=60)
        self.db.vote_national_law(11, law_id, "yes", 1_800_000_001)
        self.assertEqual(self.db.current_market_tax(), 3)
        laws = self.db.national_laws(1_800_000_061)
        self.assertEqual(laws[0]["status"], "passed")
        self.assertEqual(self.db.current_market_tax(), 7)
        self.assertEqual(laws[0]["applied_at"], 1_800_000_061)

    def test_rejected_market_tax_policy_does_not_change_rate(self):
        law_id = self.db.propose_national_policy(11, "market_tax", 12, 1_800_000_000, duration=60)
        self.db.vote_national_law(22, law_id, "no", 1_800_000_001)
        self.db.national_laws(1_800_000_061)
        self.assertEqual(self.db.current_market_tax(), 3)

if __name__ == "__main__":
    unittest.main()
