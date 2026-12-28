"""لایه‌ی دیتابیس (SQLite) + قوانین بازی که باید اتمیک باشند.

آپدیت ساختار دیتابیس: یک آیتم جدید به آخر MIGRATIONS اضافه کنید. نسخه با
PRAGMA user_version نگه داشته می‌شود و هنگام اجرای ربات مایگریشن‌های جدید
خودکار اعمال می‌شوند؛ داده‌های قبلی حفظ می‌شوند.
"""
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import date
from typing import Optional

import config
import game
from errors import GameError
from utils import fmt_num

MIGRATIONS: list[list[str]] = [
    # v1: نسخه‌ی اول ربات (کوین جدا برای هر گروه)
    [
        """CREATE TABLE users (
            chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            username TEXT, full_name TEXT,
            coins INTEGER NOT NULL DEFAULT 0,
            privet_count INTEGER NOT NULL DEFAULT 0,
            last_privet_at INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (chat_id, user_id))""",
        "CREATE INDEX idx_users_chat_coins ON users (chat_id, coins DESC)",
    ],
    # v2: حساب جهانی برای هر کاربر + عضویت در گروه‌ها (داده‌های قبلی منتقل می‌شوند)
    [
        """CREATE TABLE players (
            user_id INTEGER PRIMARY KEY,
            username TEXT, full_name TEXT,
            coins INTEGER NOT NULL DEFAULT 0,
            privet_count INTEGER NOT NULL DEFAULT 0,
            last_privet_at INTEGER NOT NULL DEFAULT 0,
            bank_open INTEGER NOT NULL DEFAULT 0,
            bank_balance INTEGER NOT NULL DEFAULT 0,
            invested INTEGER NOT NULL DEFAULT 0,
            debt INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL DEFAULT 0)""",
        """INSERT INTO players (user_id, username, full_name, coins, privet_count, last_privet_at)
           SELECT user_id, MAX(username), MAX(full_name), SUM(coins), SUM(privet_count), MAX(last_privet_at)
           FROM users GROUP BY user_id""",
        """CREATE TABLE group_members (
            chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            PRIMARY KEY (chat_id, user_id))""",
        "INSERT INTO group_members (chat_id, user_id) SELECT chat_id, user_id FROM users",
        "DROP TABLE users",
        "CREATE INDEX idx_players_username ON players (username COLLATE NOCASE)",
    ],
    # v3: ودکا ساز + جدول تنظیمات داخلی
    [
        """CREATE TABLE machines (
            user_id INTEGER PRIMARY KEY,
            level INTEGER NOT NULL DEFAULT 1,
            last_collect_at INTEGER NOT NULL)""",
        "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    ],
    # v4: مسیر سیاسی گروه؛ داده‌های اقتصادی بازیکنان دست‌نخورده می‌مانند
    [
        """CREATE TABLE political_state (
            chat_id INTEGER PRIMARY KEY,
            country TEXT NOT NULL DEFAULT 'russia',
            movement_points INTEGER NOT NULL DEFAULT 0,
            referendum_opened_at INTEGER NOT NULL DEFAULT 0,
            referendum_closes_at INTEGER NOT NULL DEFAULT 0,
            last_result TEXT NOT NULL DEFAULT ''
        )""",
        """CREATE TABLE political_campaigns (
            chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            last_contributed_at INTEGER NOT NULL DEFAULT 0,
            contributions INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (chat_id, user_id)
        )""",
        """CREATE TABLE political_votes (
            chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            vote TEXT NOT NULL CHECK(vote IN ('change', 'stay')),
            voted_at INTEGER NOT NULL,
            PRIMARY KEY (chat_id, user_id)
        )""",
        "CREATE INDEX idx_political_votes_chat ON political_votes (chat_id, vote)"
    ],
    # v5: وضعیت سیاسی واحد برای کل جامعه‌ی بازیکنان؛ داده‌های اقتصادی تغییر نمی‌کنند
    [
        """CREATE TABLE world_political_state (
            state_id INTEGER PRIMARY KEY CHECK(state_id = 1),
            country TEXT NOT NULL DEFAULT 'russia',
            movement_points INTEGER NOT NULL DEFAULT 0,
            referendum_opened_at INTEGER NOT NULL DEFAULT 0,
            referendum_closes_at INTEGER NOT NULL DEFAULT 0,
            last_result TEXT NOT NULL DEFAULT ''
        )""",
        "INSERT OR IGNORE INTO world_political_state (state_id, country) VALUES (1, 'russia')",
        """CREATE TABLE world_political_campaigns (
            user_id INTEGER PRIMARY KEY,
            last_contributed_at INTEGER NOT NULL DEFAULT 0,
            contributions INTEGER NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE world_political_votes (
            user_id INTEGER PRIMARY KEY,
            vote TEXT NOT NULL CHECK(vote IN ('change', 'stay')),
            voted_at INTEGER NOT NULL
        )""",
        """CREATE TABLE world_political_electorate (
            user_id INTEGER PRIMARY KEY
        )"""
    ],
    # v6: national dashboard and daily civic participation
    [
        """CREATE TABLE world_national_state (
            state_id INTEGER PRIMARY KEY CHECK(state_id = 1),
            development INTEGER NOT NULL DEFAULT 0,
            science INTEGER NOT NULL DEFAULT 0,
            infrastructure INTEGER NOT NULL DEFAULT 0,
            public_trust INTEGER NOT NULL DEFAULT 0,
            total_contributions INTEGER NOT NULL DEFAULT 0,
            updated_at INTEGER NOT NULL DEFAULT 0
        )""",
        "INSERT OR IGNORE INTO world_national_state (state_id) VALUES (1)",
        """CREATE TABLE world_national_contributions (
            user_id INTEGER PRIMARY KEY,
            last_contributed_at INTEGER NOT NULL DEFAULT 0,
            contributions INTEGER NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE world_national_positions (
            position_key TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            appointed_at INTEGER NOT NULL,
            appointed_by INTEGER NOT NULL
        )""",
        "CREATE INDEX idx_national_positions_user ON world_national_positions (user_id)"
    ],
    # v7: national council nominations and public elections
    [
        """CREATE TABLE world_national_nominations (
            role_key TEXT NOT NULL CHECK(role_key IN ('leader', 'science', 'infrastructure')),
            user_id INTEGER NOT NULL,
            nominated_at INTEGER NOT NULL,
            PRIMARY KEY (role_key, user_id)
        )""",
        """CREATE TABLE world_national_votes (
            role_key TEXT NOT NULL CHECK(role_key IN ('leader', 'science', 'infrastructure')),
            voter_id INTEGER NOT NULL,
            candidate_id INTEGER NOT NULL,
            voted_at INTEGER NOT NULL,
            PRIMARY KEY (role_key, voter_id)
        )""",
        "CREATE INDEX idx_national_votes_candidate ON world_national_votes (role_key, candidate_id)"
    ],
    # v8: national laws, ministry reports, and shared development projects
    [
        """CREATE TABLE world_national_laws (
            law_id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            proposed_by INTEGER NOT NULL,
            proposed_at INTEGER NOT NULL,
            closes_at INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK(status IN ('open', 'passed', 'rejected')),
            yes_votes INTEGER NOT NULL DEFAULT 0,
            no_votes INTEGER NOT NULL DEFAULT 0
        )""",
        "CREATE UNIQUE INDEX idx_one_open_national_law ON world_national_laws(status) WHERE status='open'",
        """CREATE TABLE world_national_law_votes (
            law_id INTEGER NOT NULL,
            voter_id INTEGER NOT NULL,
            vote TEXT NOT NULL CHECK(vote IN ('yes', 'no')),
            voted_at INTEGER NOT NULL,
            PRIMARY KEY (law_id, voter_id),
            FOREIGN KEY (law_id) REFERENCES world_national_laws(law_id)
        )""",
        """CREATE TABLE world_ministry_reports (
            report_id INTEGER PRIMARY KEY AUTOINCREMENT,
            role_key TEXT NOT NULL,
            user_id INTEGER NOT NULL,
            body TEXT NOT NULL,
            created_at INTEGER NOT NULL
        )""",
        """CREATE TABLE world_national_projects (
            project_id INTEGER PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            target INTEGER NOT NULL,
            progress INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK(status IN ('active', 'completed'))
        )""",
        """CREATE TABLE world_project_contributions (
            project_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            last_contributed_at INTEGER NOT NULL,
            contributions INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (project_id, user_id),
            FOREIGN KEY (project_id) REFERENCES world_national_projects(project_id)
        )""",
        """INSERT INTO world_national_projects
           (project_id, title, description, target) VALUES
           (1, 'دانشگاه ملی', 'گسترش آموزش و پژوهش در سراسر کشور', 30),
           (2, 'شبکه راه‌آهن', 'توسعه اتصال شهرها و زیرساخت حمل‌ونقل', 40),
           (3, 'مرکز فناوری', 'پشتیبانی از نوآوری و پروژه‌های علمی', 35)"""
    ],
    # v9: country-specific technology trees and peaceful space research
    [
        """CREATE TABLE world_technology_progress (
            country TEXT NOT NULL CHECK(country IN ('russia', 'ussr')),
            technology_key TEXT NOT NULL,
            progress INTEGER NOT NULL DEFAULT 0,
            completed_at INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (country, technology_key)
        )""",
        """CREATE TABLE world_technology_contributions (
            country TEXT NOT NULL,
            technology_key TEXT NOT NULL,
            user_id INTEGER NOT NULL,
            last_contributed_at INTEGER NOT NULL,
            contributions INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (country, technology_key, user_id)
        )""",
        """CREATE TABLE world_space_program (
            country TEXT PRIMARY KEY CHECK(country IN ('russia', 'ussr')),
            stage INTEGER NOT NULL DEFAULT 0,
            progress INTEGER NOT NULL DEFAULT 0,
            updated_at INTEGER NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE world_space_contributions (
            country TEXT NOT NULL,
            user_id INTEGER NOT NULL,
            last_contributed_at INTEGER NOT NULL,
            contributions INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (country, user_id)
        )""",
        "INSERT OR IGNORE INTO world_space_program (country) VALUES ('russia'), ('ussr')"
    ],
    # v10: national media, citizen reputation and daily missions
    [
        "ALTER TABLE players ADD COLUMN reputation INTEGER NOT NULL DEFAULT 0",
        """CREATE TABLE world_media_posts (
            post_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            country TEXT NOT NULL CHECK(country IN ('russia', 'ussr')),
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            applause INTEGER NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE world_media_reactions (
            post_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            created_at INTEGER NOT NULL,
            PRIMARY KEY (post_id, user_id),
            FOREIGN KEY (post_id) REFERENCES world_media_posts(post_id)
        )""",
        "CREATE INDEX idx_world_media_created ON world_media_posts(created_at DESC)",
        """CREATE TABLE world_daily_activity (
            user_id INTEGER NOT NULL,
            day_key INTEGER NOT NULL,
            activity_key TEXT NOT NULL,
            amount INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, day_key, activity_key)
        )""",
        """CREATE TABLE world_daily_mission_claims (
            user_id INTEGER NOT NULL,
            day_key INTEGER NOT NULL,
            mission_key TEXT NOT NULL,
            claimed_at INTEGER NOT NULL,
            PRIMARY KEY (user_id, day_key, mission_key)
        )"""
    ],
]


# v11: player goods, peer-to-peer market and public treasury
MIGRATIONS.append([
    """CREATE TABLE world_player_inventory (
        user_id INTEGER NOT NULL,
        good_key TEXT NOT NULL CHECK(good_key IN ('grain','steel','energy','electronics')),
        quantity INTEGER NOT NULL DEFAULT 0 CHECK(quantity >= 0),
        PRIMARY KEY (user_id, good_key),
        FOREIGN KEY (user_id) REFERENCES players(user_id)
    )""",
    """CREATE TABLE world_market_listings (
        listing_id INTEGER PRIMARY KEY AUTOINCREMENT,
        seller_id INTEGER NOT NULL,
        good_key TEXT NOT NULL CHECK(good_key IN ('grain','steel','energy','electronics')),
        quantity INTEGER NOT NULL CHECK(quantity > 0),
        remaining INTEGER NOT NULL CHECK(remaining >= 0),
        unit_price INTEGER NOT NULL CHECK(unit_price > 0),
        created_at INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','filled','cancelled'))
    )""",
    """CREATE TABLE world_market_trades (
        trade_id INTEGER PRIMARY KEY AUTOINCREMENT,
        listing_id INTEGER NOT NULL,
        buyer_id INTEGER NOT NULL,
        seller_id INTEGER NOT NULL,
        good_key TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        unit_price INTEGER NOT NULL,
        tax INTEGER NOT NULL,
        total INTEGER NOT NULL,
        created_at INTEGER NOT NULL
    )""",
    """CREATE TABLE world_economy_state (
        state_id INTEGER PRIMARY KEY CHECK(state_id=1),
        treasury INTEGER NOT NULL DEFAULT 0,
        tax_percent INTEGER NOT NULL DEFAULT 3 CHECK(tax_percent BETWEEN 0 AND 15)
    )""",
    "INSERT OR IGNORE INTO world_economy_state(state_id) VALUES (1)",
    "CREATE INDEX idx_market_active ON world_market_listings(status, good_key, created_at DESC)",
    "CREATE INDEX idx_market_seller ON world_market_listings(seller_id, status)"
])


# v12: executable policy proposals
MIGRATIONS.append([
    "ALTER TABLE world_national_laws ADD COLUMN effect_key TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE world_national_laws ADD COLUMN effect_value INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE world_national_laws ADD COLUMN applied_at INTEGER NOT NULL DEFAULT 0"
])
# v13: shared government, parties, cabinet, fixed terms and recall votes
MIGRATIONS.append([
    """CREATE TABLE world_parties (
        party_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL COLLATE NOCASE UNIQUE,
        founder_id INTEGER NOT NULL,
        platform TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        is_system INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','dissolved'))
    )""",
    """CREATE TABLE world_party_members (
        user_id INTEGER PRIMARY KEY,
        party_id INTEGER NOT NULL,
        joined_at INTEGER NOT NULL,
        FOREIGN KEY(party_id) REFERENCES world_parties(party_id)
    )""",
    """INSERT INTO world_parties(name, founder_id, platform, created_at, is_system)
       VALUES ('حزب کمونیست', 0, 'برنامه‌ریزی ملی، مالکیت عمومی صنایع راهبردی و توسعه علمی', 0, 1)""",
    """CREATE TABLE world_government_state (
        state_id INTEGER PRIMARY KEY CHECK(state_id=1),
        election_opened_at INTEGER NOT NULL DEFAULT 0,
        election_closes_at INTEGER NOT NULL DEFAULT 0,
        election_office TEXT NOT NULL DEFAULT '',
        leader_id INTEGER,
        term_started_at INTEGER NOT NULL DEFAULT 0,
        term_ends_at INTEGER NOT NULL DEFAULT 0,
        recall_target_id INTEGER,
        recall_opened_at INTEGER NOT NULL DEFAULT 0,
        recall_closes_at INTEGER NOT NULL DEFAULT 0,
        recall_used INTEGER NOT NULL DEFAULT 0
    )""",
    "INSERT INTO world_government_state(state_id) VALUES (1)",
    """CREATE TABLE world_leadership_candidates (
        office_key TEXT NOT NULL CHECK(office_key IN ('president','secretary_general')),
        user_id INTEGER NOT NULL,
        party_id INTEGER,
        manifesto TEXT NOT NULL,
        nominated_at INTEGER NOT NULL,
        PRIMARY KEY(office_key,user_id)
    )""",
    """CREATE TABLE world_leadership_votes (
        office_key TEXT NOT NULL CHECK(office_key IN ('president','secretary_general')),
        voter_id INTEGER NOT NULL,
        candidate_id INTEGER NOT NULL,
        voted_at INTEGER NOT NULL,
        PRIMARY KEY(office_key,voter_id)
    )""",
    """CREATE TABLE world_cabinet (
        portfolio TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        appointed_by INTEGER NOT NULL,
        appointed_at INTEGER NOT NULL
    )""",
    """CREATE TABLE world_government_history (
        term_id INTEGER PRIMARY KEY AUTOINCREMENT,
        country TEXT NOT NULL,
        leader_id INTEGER NOT NULL,
        started_at INTEGER NOT NULL,
        ends_at INTEGER NOT NULL,
        ended_at INTEGER NOT NULL DEFAULT 0,
        end_reason TEXT NOT NULL DEFAULT ''
    )""",
    """CREATE TABLE world_recall_votes (
        voter_id INTEGER PRIMARY KEY,
        target_id INTEGER NOT NULL,
        vote TEXT NOT NULL CHECK(vote IN ('yes','no')),
        voted_at INTEGER NOT NULL
    )"""
])




# v14: freeze election and recall electorates at opening time
MIGRATIONS.append([
    """CREATE TABLE world_government_electorate (
        office_key TEXT NOT NULL CHECK(office_key IN ('president','secretary_general')),
        user_id INTEGER NOT NULL,
        PRIMARY KEY(office_key,user_id)
    )""",
    """CREATE TABLE world_recall_electorate (
        user_id INTEGER PRIMARY KEY
    )"""
])



# v15: elected Soviet Central Committee and anti-fraud voter lists
MIGRATIONS.append([
    """CREATE TABLE world_central_committee_candidates (
        user_id INTEGER PRIMARY KEY, manifesto TEXT NOT NULL, nominated_at INTEGER NOT NULL
    )""",
    """CREATE TABLE world_central_committee_electorate (user_id INTEGER PRIMARY KEY)""",
    """CREATE TABLE world_central_committee_votes (
        voter_id INTEGER PRIMARY KEY, candidate_id INTEGER NOT NULL, voted_at INTEGER NOT NULL
    )""",
    """CREATE TABLE world_central_committee_members (
        user_id INTEGER PRIMARY KEY, elected_at INTEGER NOT NULL, votes INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE world_central_committee_state (
        state_id INTEGER PRIMARY KEY CHECK(state_id=1), opened_at INTEGER NOT NULL DEFAULT 0,
        closes_at INTEGER NOT NULL DEFAULT 0
    )""",
    "INSERT INTO world_central_committee_state(state_id) VALUES (1)"
])

_NET = "(p.coins + p.bank_balance + p.invested - p.debt)"


# ---------------- توابع کمکی داخلی ----------------
def _player(c, user_id: int):
    row = c.execute("SELECT * FROM players WHERE user_id=?", (user_id,)).fetchone()
    if row is None:
        raise GameError("کاربر پیدا نشد. یه بار «پریویت» بنویس تا ثبت‌نام شی.")
    return row


def _bank_player(c, user_id: int):
    row = _player(c, user_id)
    if not row["bank_open"]:
        raise GameError("🏦 اول باید بانک تاسیس کنی! بنویس: بانک روسی")
    return row


def _machine(c, user_id: int):
    row = c.execute("SELECT * FROM machines WHERE user_id=?", (user_id,)).fetchone()
    if row is None:
        raise GameError("🍶 ودکا ساز نداری! بنویس: ودکا ساز")
    return row


def _amount(amount: Optional[int], available: int, label: str) -> int:
    """amount=None یعنی «همه»"""
    if amount is None:
        if available <= 0:
            raise GameError(f"{label} خالیه!")
        return available
    if amount <= 0:
        raise GameError("مبلغ باید بیشتر از صفر باشه.")
    if amount > available:
        raise GameError(f"موجودی {label} کافی نیست. داری: {fmt_num(available)} 🪙")
    return amount


class Database:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.conn.execute("PRAGMA journal_mode=WAL")
        self._migrate()

    def _migrate(self) -> None:
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        for i in range(version, len(MIGRATIONS)):
            self.conn.execute("BEGIN")
            try:
                for stmt in MIGRATIONS[i]:
                    self.conn.execute(stmt)
                self.conn.execute(f"PRAGMA user_version = {i + 1}")
                self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise

    @contextmanager
    def tx(self):
        """تراکنش اتمیک؛ هر خطا (از جمله GameError) باعث برگشت کامل تغییرات می‌شود."""
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            else:
                self.conn.execute("COMMIT")

    # ---------------- بازیکنان ----------------
    def touch(self, user_id: int, username: Optional[str], full_name: str, chat_id: Optional[int] = None) -> None:
        """ثبت/به‌روزرسانی بازیکن و (اگر در گروه است) عضویتش در آن گروه"""
        with self.tx() as c:
            c.execute(
                "INSERT INTO players (user_id, username, full_name, created_at) VALUES (?,?,?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, full_name=excluded.full_name",
                (user_id, username, full_name, int(time.time())),
            )
            if chat_id is not None:
                c.execute("INSERT OR IGNORE INTO group_members (chat_id, user_id) VALUES (?,?)", (chat_id, user_id))

    def get_player(self, user_id: int):
        with self.lock:
            return self.conn.execute("SELECT * FROM players WHERE user_id=?", (user_id,)).fetchone()

    def get_player_by_username(self, username: str):
        with self.lock:
            return self.conn.execute(
                "SELECT * FROM players WHERE username = ? COLLATE NOCASE", (username,)
            ).fetchone()

    def leaderboard(self, chat_id: Optional[int] = None, limit: int = 10):
        """رتبه‌بندی بر اساس دارایی کل (کیف پول + بانک + سرمایه‌گذاری − بدهی)"""
        with self.lock:
            if chat_id is None:
                return self.conn.execute(
                    f"SELECT p.user_id, p.username, p.full_name, {_NET} AS net FROM players p "
                    f"WHERE {_NET} > 0 ORDER BY net DESC, p.user_id LIMIT ?", (limit,)
                ).fetchall()
            return self.conn.execute(
                f"SELECT p.user_id, p.username, p.full_name, {_NET} AS net FROM players p "
                f"JOIN group_members g ON g.user_id = p.user_id "
                f"WHERE g.chat_id = ? AND {_NET} > 0 ORDER BY net DESC, p.user_id LIMIT ?", (chat_id, limit)
            ).fetchall()

    # ---------------- پریویت ----------------
    def claim_privet(self, user_id: int, now: int, cooldown: int, reward: int):
        """خروجی: (موفق؟، کیف پول، ثانیه‌ی باقی‌مانده)"""
        with self.tx() as c:
            p = _player(c, user_id)
            remaining = p["last_privet_at"] + cooldown - now
            if remaining > 0:
                return False, p["coins"], remaining
            coins = p["coins"] + reward
            c.execute(
                "UPDATE players SET coins=?, privet_count=privet_count+1, last_privet_at=? WHERE user_id=?",
                (coins, now, user_id),
            )
            return True, coins, 0

    # ---------------- بانک ----------------
    def open_bank(self, user_id: int, cost: int) -> None:
        with self.tx() as c:
            p = _player(c, user_id)
            if p["bank_open"]:
                raise GameError("🏦 تو که بانک داری!")
            if p["coins"] < cost:
                raise GameError(
                    f"برای تاسیس بانک {fmt_num(cost)} 🪙 لازمه؛ کیف پولت {fmt_num(p['coins'])} 🪙 داره."
                )
            c.execute("UPDATE players SET coins=coins-?, bank_open=1 WHERE user_id=?", (cost, user_id))

    def deposit(self, user_id: int, amount: Optional[int]):
        """کیف پول ← بانک. خروجی: (مبلغ، موجودی جدید بانک)"""
        with self.tx() as c:
            p = _bank_player(c, user_id)
            amt = _amount(amount, p["coins"], "کیف پول")
            c.execute("UPDATE players SET coins=coins-?, bank_balance=bank_balance+? WHERE user_id=?",
                      (amt, amt, user_id))
            return amt, p["bank_balance"] + amt

    def withdraw(self, user_id: int, amount: Optional[int]):
        """بانک ← کیف پول. خروجی: (مبلغ، کیف پول جدید)"""
        with self.tx() as c:
            p = _bank_player(c, user_id)
            amt = _amount(amount, p["bank_balance"], "حساب بانکی")
            c.execute("UPDATE players SET coins=coins+?, bank_balance=bank_balance-? WHERE user_id=?",
                      (amt, amt, user_id))
            return amt, p["coins"] + amt

    def transfer(self, from_id: int, to_id: int, amount: Optional[int]):
        """حساب بانکی فرستنده ← کیف پول گیرنده. خروجی: (مبلغ، موجودی جدید بانک فرستنده)"""
        if from_id == to_id:
            raise GameError("نمی‌تونی به خودت انتقال بدی 😄")
        with self.tx() as c:
            p = _bank_player(c, from_id)
            amt = _amount(amount, p["bank_balance"], "حساب بانکی")
            if c.execute("SELECT 1 FROM players WHERE user_id=?", (to_id,)).fetchone() is None:
                raise GameError("این کاربر هنوز توی ربات ثبت نشده.")
            c.execute("UPDATE players SET bank_balance=bank_balance-? WHERE user_id=?", (amt, from_id))
            c.execute("UPDATE players SET coins=coins+? WHERE user_id=?", (amt, to_id))
            return amt, p["bank_balance"] - amt

    def invest(self, user_id: int, amount: Optional[int]):
        """بانک ← سرمایه‌گذاری. خروجی: (مبلغ، کل سرمایه)"""
        with self.tx() as c:
            p = _bank_player(c, user_id)
            amt = _amount(amount, p["bank_balance"], "حساب بانکی")
            if amt < config.MIN_INVEST:
                raise GameError(f"حداقل مبلغ سرمایه‌گذاری {fmt_num(config.MIN_INVEST)} 🪙 هست.")
            c.execute("UPDATE players SET bank_balance=bank_balance-?, invested=invested+? WHERE user_id=?",
                      (amt, amt, user_id))
            return amt, p["invested"] + amt

    def divest(self, user_id: int, amount: Optional[int]):
        """سرمایه‌گذاری ← بانک. خروجی: (مبلغ، کل سرمایه‌ی باقی‌مانده)"""
        with self.tx() as c:
            p = _bank_player(c, user_id)
            amt = _amount(amount, p["invested"], "سرمایه‌گذاری")
            c.execute("UPDATE players SET bank_balance=bank_balance+?, invested=invested-? WHERE user_id=?",
                      (amt, amt, user_id))
            return amt, p["invested"] - amt

    def borrow(self, user_id: int, amount: Optional[int]):
        """وام به حساب بانکی. خروجی: (مبلغ، بدهی جدید، موجودی جدید بانک)"""
        if amount is None or amount <= 0:
            raise GameError("مبلغ وام رو مشخص کن. مثال: وام 500")
        with self.tx() as c:
            p = _bank_player(c, user_id)
            add = game.loan_debt_for(amount)
            if p["debt"] + add > config.MAX_DEBT:
                raise GameError(
                    f"سقف بدهی {fmt_num(config.MAX_DEBT)} 🪙 هست. "
                    f"الان حداکثر می‌تونی {fmt_num(game.max_borrowable(p['debt']))} 🪙 وام بگیری."
                )
            c.execute("UPDATE players SET bank_balance=bank_balance+?, debt=debt+? WHERE user_id=?",
                      (amount, add, user_id))
            return amount, p["debt"] + add, p["bank_balance"] + amount

    def repay(self, user_id: int, amount: Optional[int]):
        """پرداخت بدهی از حساب بانکی. خروجی: (مبلغ پرداختی، بدهی باقی‌مانده)"""
        with self.tx() as c:
            p = _bank_player(c, user_id)
            if p["debt"] <= 0:
                raise GameError("✅ بدهی نداری!")
            if amount is None:
                amt = min(p["debt"], p["bank_balance"])
                if amt <= 0:
                    raise GameError("حساب بانکی‌ت خالیه؛ اول پول واریز کن.")
            else:
                amt = _amount(min(amount, p["debt"]), p["bank_balance"], "حساب بانکی")
            c.execute("UPDATE players SET bank_balance=bank_balance-?, debt=debt-? WHERE user_id=?",
                      (amt, amt, user_id))
            return amt, p["debt"] - amt

    def run_nightly(self, today: date) -> int:
        """سود سرمایه‌گذاری و بهره‌ی وام. اگر ربات چند شب خاموش بوده، جبران می‌شود.
        خروجی: تعداد شب‌هایی که اعمال شد."""
        with self.tx() as c:
            row = c.execute("SELECT value FROM meta WHERE key='nightly_last'").fetchone()
            upsert = ("INSERT INTO meta (key, value) VALUES ('nightly_last', ?) "
                      "ON CONFLICT(key) DO UPDATE SET value=excluded.value")
            if row is None:
                c.execute(upsert, (today.isoformat(),))
                return 0
            elapsed = (today - date.fromisoformat(row["value"])).days
            if elapsed <= 0:
                return 0
            days = min(elapsed, config.MAX_CATCHUP_DAYS)
            c.execute(
                "UPDATE players SET "
                "bank_balance = bank_balance + invested * ? / 100, "
                "debt = debt + debt * ? / 100 "
                "WHERE bank_open = 1",
                (config.INVEST_DAILY_PERCENT * days, config.LOAN_DAILY_PERCENT * days),
            )
            c.execute(upsert, (today.isoformat(),))
            return days

    # ---------------- ودکا ساز ----------------
    def get_machine(self, user_id: int):
        with self.lock:
            return self.conn.execute("SELECT * FROM machines WHERE user_id=?", (user_id,)).fetchone()

    def buy_machine(self, user_id: int, price: int, now: Optional[int] = None) -> None:
        now = int(time.time()) if now is None else now
        with self.tx() as c:
            p = _player(c, user_id)
            if c.execute("SELECT 1 FROM machines WHERE user_id=?", (user_id,)).fetchone():
                raise GameError("🍶 تو که ودکا ساز داری!")
            if p["coins"] < price:
                raise GameError(f"قیمت ودکا ساز {fmt_num(price)} 🪙 هست؛ کیف پولت {fmt_num(p['coins'])} 🪙 داره.")
            c.execute("UPDATE players SET coins=coins-? WHERE user_id=?", (price, user_id))
            c.execute("INSERT INTO machines (user_id, level, last_collect_at) VALUES (?,1,?)", (user_id, now))

    def collect_machine(self, user_id: int, now: Optional[int] = None) -> int:
        now = int(time.time()) if now is None else now
        with self.tx() as c:
            m = _machine(c, user_id)
            got = game.machine_pending(m["level"], now - m["last_collect_at"])
            if got < 1:
                raise GameError("هنوز چیزی تولید نشده، کمی صبر کن ⏳")
            c.execute("UPDATE players SET coins=coins+? WHERE user_id=?", (got, user_id))
            c.execute("UPDATE machines SET last_collect_at=? WHERE user_id=?", (now, user_id))
            return got

    def upgrade_machine(self, user_id: int, now: Optional[int] = None):
        """خروجی: (سطح جدید، هزینه، مقدار برداشت‌شده‌ی خودکار). تولید معوقه پیش از ارتقا به کیف پول می‌رود."""
        now = int(time.time()) if now is None else now
        with self.tx() as c:
            m = _machine(c, user_id)
            p = _player(c, user_id)
            if m["level"] >= config.VODKA_MAX_LEVEL:
                raise GameError("🔝 ودکا ساز به بالاترین سطح رسیده.")
            pending = game.machine_pending(m["level"], now - m["last_collect_at"])
            cost = game.machine_upgrade_cost(m["level"])
            if p["coins"] + pending < cost:
                raise GameError(f"ارتقا {fmt_num(cost)} 🪙 هزینه داره؛ کیف پولت {fmt_num(p['coins'])} 🪙 داره.")
            c.execute("UPDATE players SET coins=coins+?-? WHERE user_id=?", (pending, cost, user_id))
            c.execute("UPDATE machines SET level=level+1, last_collect_at=? WHERE user_id=?", (now, user_id))
            return m["level"] + 1, cost, pending


    # ---------------- سیاست سراسری جهان بازی ----------------
    def global_political_status(self):
        with self.tx() as c:
            c.execute("INSERT OR IGNORE INTO world_political_state (state_id, country) VALUES (1, 'russia')")
            state = c.execute("SELECT * FROM world_political_state WHERE state_id=1").fetchone()
            rows = c.execute("SELECT vote, COUNT(*) AS n FROM world_political_votes GROUP BY vote").fetchall()
            tally = {row["vote"]: row["n"] for row in rows}
            players = c.execute("SELECT COUNT(*) FROM players").fetchone()[0]
            return dict(state), tally.get("change", 0), tally.get("stay", 0), players

    def contribute_global_movement(self, user_id: int, now: int, cooldown: int = 86400):
        with self.tx() as c:
            c.execute("INSERT OR IGNORE INTO world_political_state (state_id, country) VALUES (1, 'russia')")
            state = c.execute("SELECT * FROM world_political_state WHERE state_id=1").fetchone()
            if state["referendum_closes_at"] != 0:
                if state["referendum_closes_at"] > now:
                    raise GameError("همه‌پرسی سراسری در جریانه؛ فعلاً امکان مشارکت در جنبش نیست.")
                raise GameError("مهلت همه‌پرسی تمام شده؛ ابتدا «نتیجه همه‌پرسی» را اعلام کنید.")
            if c.execute("SELECT 1 FROM players WHERE user_id=?", (user_id,)).fetchone() is None:
                raise GameError("ابتدا با نوشتن «پریویت» در یکی از گروه‌های ربات ثبت‌نام کن.")
            previous = c.execute(
                "SELECT last_contributed_at FROM world_political_campaigns WHERE user_id=?", (user_id,)
            ).fetchone()
            if previous and previous["last_contributed_at"] + cooldown > now:
                remaining = previous["last_contributed_at"] + cooldown - now
                raise GameError(f"مشارکت بعدی‌ات تا {remaining // 3600} ساعت و {(remaining % 3600) // 60} دقیقه دیگه ممکنه.")
            c.execute(
                """INSERT INTO world_political_campaigns (user_id, last_contributed_at, contributions)
                   VALUES (?, ?, 1)
                   ON CONFLICT(user_id) DO UPDATE SET
                   last_contributed_at=excluded.last_contributed_at,
                   contributions=world_political_campaigns.contributions+1""",
                (user_id, now)
            )
            c.execute("UPDATE world_political_state SET movement_points=movement_points+1 WHERE state_id=1")
            return c.execute("SELECT movement_points FROM world_political_state WHERE state_id=1").fetchone()[0]

    def start_global_political_referendum(self, now: int, required_points: int = 5, duration: int = 86400):
        with self.tx() as c:
            c.execute("INSERT OR IGNORE INTO world_political_state (state_id, country) VALUES (1, 'russia')")
            state = c.execute("SELECT * FROM world_political_state WHERE state_id=1").fetchone()
            if state["referendum_closes_at"] != 0:
                if state["referendum_closes_at"] > now:
                    raise GameError("همه‌پرسی سراسری از قبل شروع شده است.")
                raise GameError("همه‌پرسی قبلی پایان یافته؛ ابتدا «نتیجه همه‌پرسی» را اعلام کنید.")
            if state["movement_points"] < required_points:
                raise GameError(f"برای شروع همه‌پرسی هنوز {required_points - state['movement_points']} مشارکت دیگه لازمه.")
            country = state["country"]
            c.execute("DELETE FROM world_political_votes")
            c.execute("DELETE FROM world_political_electorate")
            citizens = c.execute("SELECT user_id FROM players").fetchall()
            for citizen in citizens:
                # Constitutional referendums are open to all qualified citizens,
                # regardless of party membership in the current USSR regime.
                eligible, _ = self._voter_eligibility(c, citizen["user_id"], now, "russia")
                if eligible:
                    c.execute("INSERT INTO world_political_electorate(user_id) VALUES(?)", (citizen["user_id"],))
            members = c.execute("SELECT COUNT(*) FROM world_political_electorate").fetchone()[0]
            if members < 2:
                raise GameError("برای همه‌پرسی حداقل دو شهروند واجد شرایط رأی‌دهی لازم است.")
            c.execute(
                "UPDATE world_political_state SET referendum_opened_at=?, referendum_closes_at=? WHERE state_id=1",
                (now, now + duration)
            )
            return now + duration, state["country"], members

    def cast_global_political_vote(self, user_id: int, vote: str, now: int):
        if vote not in ("change", "stay"):
            raise GameError("نوع رأی معتبر نیست.")
        with self.tx() as c:
            state = c.execute("SELECT * FROM world_political_state WHERE state_id=1").fetchone()
            if state is None or state["referendum_closes_at"] <= now:
                raise GameError("همه‌پرسی سراسری فعالی وجود نداره یا زمانش تموم شده.")
            if c.execute("SELECT 1 FROM world_political_electorate WHERE user_id=?", (user_id,)).fetchone() is None:
                raise GameError("فقط شهروندان واجد شرایطی که هنگام آغاز همه‌پرسی در فهرست رأی‌دهندگان بودند می‌توانند رأی بدهند.")
            # Constitutional referendum voting has no party-membership restriction.
            ok, reason = self._voter_eligibility(c, user_id, now, "russia")
            if not ok:
                raise GameError(reason)
            c.execute(
                """INSERT INTO world_political_votes (user_id, vote, voted_at) VALUES (?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET vote=excluded.vote, voted_at=excluded.voted_at""",
                (user_id, vote, now)
            )
            rows = c.execute("SELECT vote, COUNT(*) AS n FROM world_political_votes GROUP BY vote").fetchall()
            tally = {row["vote"]: row["n"] for row in rows}
            return tally.get("change", 0), tally.get("stay", 0), state["country"]

    def finalize_global_political_referendum(self, now: int):
        with self.tx() as c:
            state = c.execute("SELECT * FROM world_political_state WHERE state_id=1").fetchone()
            if state is None or state["referendum_closes_at"] == 0:
                raise GameError("هنوز همه‌پرسی سراسری‌ای برگزار نشده.")
            if now < state["referendum_closes_at"]:
                remaining = state["referendum_closes_at"] - now
                raise GameError(f"مهلت رأی‌گیری هنوز تموم نشده؛ {remaining // 3600} ساعت و {(remaining % 3600) // 60} دقیقه باقی مونده.")
            rows = c.execute("SELECT vote, COUNT(*) AS n FROM world_political_votes GROUP BY vote").fetchall()
            tally = {row["vote"]: row["n"] for row in rows}
            change, stay = tally.get("change", 0), tally.get("stay", 0)
            eligible = c.execute("SELECT COUNT(*) FROM world_political_electorate").fetchone()[0]
            quorum = max(1, (eligible + 1) // 2)
            passed = change > stay and change + stay >= quorum
            old_country = state["country"]
            new_country = ("ussr" if old_country == "russia" else "russia") if passed else old_country
            c.execute(
                """UPDATE world_political_state SET country=?, movement_points=0,
                   referendum_closes_at=0, last_result=? WHERE state_id=1""",
                (new_country, "passed" if passed else "failed")
            )
            c.execute("DELETE FROM world_political_campaigns")
            c.execute("DELETE FROM world_political_votes")
            c.execute("DELETE FROM world_political_electorate")
            if passed and new_country != old_country:
                government = c.execute(
                    "SELECT leader_id FROM world_government_state WHERE state_id=1"
                ).fetchone()
                if government and government["leader_id"] is not None:
                    c.execute(
                        """UPDATE world_government_history SET ended_at=?,
                           end_reason='تغییر نظام حکومتی' WHERE ended_at=0""", (now,)
                    )
                c.execute(
                    """UPDATE world_government_state SET election_opened_at=0,
                       election_closes_at=0,election_office='',leader_id=NULL,
                       term_started_at=0,term_ends_at=0,recall_target_id=NULL,
                       recall_opened_at=0,recall_closes_at=0,recall_used=0
                       WHERE state_id=1"""
                )
                c.execute("DELETE FROM world_cabinet")
                c.execute("DELETE FROM world_leadership_candidates")
                c.execute("DELETE FROM world_leadership_votes")
                c.execute("DELETE FROM world_government_electorate")
                c.execute("DELETE FROM world_recall_votes")
                c.execute("DELETE FROM world_recall_electorate")
                c.execute("DELETE FROM world_central_committee_votes")
                c.execute("DELETE FROM world_central_committee_electorate")
                c.execute("DELETE FROM world_central_committee_candidates")
                c.execute("DELETE FROM world_central_committee_members")
                c.execute("UPDATE world_central_committee_state SET opened_at=0,closes_at=0 WHERE state_id=1")
                if new_country == "russia":
                    c.execute("DELETE FROM world_party_members WHERE party_id IN (SELECT party_id FROM world_parties WHERE is_system=1)")
                c.execute("DELETE FROM world_national_positions WHERE position_key='leader'")
            return old_country, new_country, change, stay, quorum, passed, eligible


    # ---------------- داشبورد و مشارکت ملی ----------------
    def national_dashboard(self):
        with self.lock:
            self.conn.execute(
                "INSERT OR IGNORE INTO world_national_state (state_id) VALUES (1)"
            )
            state = self.conn.execute(
                "SELECT * FROM world_national_state WHERE state_id=1"
            ).fetchone()
            positions = self.conn.execute(
                """SELECT n.position_key, n.user_id, p.username, p.full_name,
                          (SELECT COUNT(*) FROM world_national_votes v
                           WHERE v.role_key=n.position_key AND v.candidate_id=n.user_id) AS votes
                   FROM world_national_positions n
                   LEFT JOIN players p ON p.user_id=n.user_id
                   ORDER BY n.position_key"""
            ).fetchall()
            active_players = self.conn.execute(
                "SELECT COUNT(*) FROM players"
            ).fetchone()[0]
            return dict(state), [dict(row) for row in positions], active_players

    def contribute_nationally(self, user_id: int, now: int, cooldown: int = 86400):
        with self.tx() as c:
            if c.execute("SELECT 1 FROM players WHERE user_id=?", (user_id,)).fetchone() is None:
                raise GameError("ابتدا با نوشتن «پریویت» ثبت‌نام کن.")
            political = c.execute(
                "SELECT country FROM world_political_state WHERE state_id=1"
            ).fetchone()
            country = political["country"] if political else "russia"
            previous = c.execute(
                "SELECT last_contributed_at FROM world_national_contributions WHERE user_id=?",
                (user_id,)
            ).fetchone()
            if previous and previous["last_contributed_at"] + cooldown > now:
                remaining = previous["last_contributed_at"] + cooldown - now
                raise GameError(
                    f"مشارکت ملی بعدی‌ات تا {remaining // 3600} ساعت و "
                    f"{(remaining % 3600) // 60} دقیقه دیگه ممکنه."
                )
            c.execute(
                """INSERT INTO world_national_contributions
                   (user_id, last_contributed_at, contributions) VALUES (?, ?, 1)
                   ON CONFLICT(user_id) DO UPDATE SET
                   last_contributed_at=excluded.last_contributed_at,
                   contributions=world_national_contributions.contributions+1""",
                (user_id, now)
            )
            if country == "ussr":
                c.execute(
                    """UPDATE world_national_state SET development=development+1,
                       science=science+2, infrastructure=infrastructure+1,
                       public_trust=public_trust+1,
                       total_contributions=total_contributions+1, updated_at=?
                       WHERE state_id=1""", (now,)
                )
            else:
                c.execute(
                    """UPDATE world_national_state SET development=development+2,
                       science=science+1, infrastructure=infrastructure+1,
                       public_trust=public_trust+1,
                       total_contributions=total_contributions+1, updated_at=?
                       WHERE state_id=1""", (now,)
                )
            state = dict(c.execute(
                "SELECT * FROM world_national_state WHERE state_id=1"
            ).fetchone())
            return country, state


    def nominate_national(self, user_id: int, role_key: str, now: int) -> int:
        if role_key not in {"leader", "science", "infrastructure"}:
            raise GameError("این مسئولیت ملی معتبر نیست.")
        with self.tx() as c:
            _player(c, user_id)
            c.execute(
                """INSERT INTO world_national_nominations (role_key, user_id, nominated_at)
                   VALUES (?, ?, ?) ON CONFLICT(role_key, user_id) DO NOTHING""",
                (role_key, user_id, now)
            )
            return c.execute(
                "SELECT COUNT(*) FROM world_national_nominations WHERE role_key=?",
                (role_key,)
            ).fetchone()[0]

    def national_candidates(self, role_key: str):
        if role_key not in {"leader", "science", "infrastructure"}:
            raise GameError("این مسئولیت ملی معتبر نیست.")
        with self.lock:
            rows = self.conn.execute(
                """SELECT n.user_id, p.username, p.full_name,
                          COUNT(v.voter_id) AS votes
                   FROM world_national_nominations n
                   JOIN players p ON p.user_id=n.user_id
                   LEFT JOIN world_national_votes v
                     ON v.role_key=n.role_key AND v.candidate_id=n.user_id
                   WHERE n.role_key=?
                   GROUP BY n.user_id, p.username, p.full_name
                   ORDER BY votes DESC, n.nominated_at ASC, n.user_id ASC""",
                (role_key,)
            ).fetchall()
            return [dict(row) for row in rows]

    def vote_national(self, voter_id: int, role_key: str, candidate_id: int, now: Optional[int] = None):
        if role_key not in {"leader", "science", "infrastructure"}:
            raise GameError("این مسئولیت ملی معتبر نیست.")
        with self.tx() as c:
            _player(c, voter_id)
            candidate = c.execute(
                """SELECT 1 FROM world_national_nominations
                   WHERE role_key=? AND user_id=?""", (role_key, candidate_id)
            ).fetchone()
            if candidate is None:
                raise GameError("این بازیکن برای آن مسئولیت نامزد نشده است.")
            if voter_id == candidate_id:
                raise GameError("نمی‌توانی به خودت رأی بدهی.")
            c.execute(
                """INSERT INTO world_national_votes (role_key, voter_id, candidate_id, voted_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(role_key, voter_id) DO UPDATE SET
                   candidate_id=excluded.candidate_id, voted_at=excluded.voted_at""",
                (role_key, voter_id, candidate_id, now or int(time.time()))
            )
            winner = c.execute(
                """SELECT candidate_id, COUNT(*) AS votes
                   FROM world_national_votes WHERE role_key=?
                   GROUP BY candidate_id
                   ORDER BY votes DESC, candidate_id ASC LIMIT 1""",
                (role_key,)
            ).fetchone()
            if winner:
                c.execute(
                    """INSERT INTO world_national_positions
                       (position_key, user_id, appointed_at, appointed_by)
                       VALUES (?, ?, ?, 0)
                       ON CONFLICT(position_key) DO UPDATE SET
                       user_id=excluded.user_id, appointed_at=excluded.appointed_at,
                       appointed_by=0""",
                    (role_key, winner["candidate_id"], now or int(time.time()))
                )
                profile = c.execute(
                    "SELECT full_name, username FROM players WHERE user_id=?",
                    (winner["candidate_id"],)
                ).fetchone()
                holder = profile["full_name"] or (f"@{profile['username']}" if profile["username"] else str(winner["candidate_id"]))
                return holder, winner["votes"]
            return None, 0


    # ---------------- قوانین و اداره ملی ----------------
    def propose_national_law(self, user_id: int, title: str, now: int, duration: int = 86400):
        title = " ".join(title.split()).strip()
        if len(title) < 8 or len(title) > 180:
            raise GameError("متن قانون باید بین ۸ تا ۱۸۰ نویسه باشد.")
        with self.tx() as c:
            _player(c, user_id)
            active = c.execute(
                "SELECT law_id FROM world_national_laws WHERE status='open'"
            ).fetchone()
            if active:
                raise GameError(f"یک قانون در حال رأی‌گیری است؛ شناسه آن {active['law_id']} است.")
            cur = c.execute(
                """INSERT INTO world_national_laws
                   (title, proposed_by, proposed_at, closes_at)
                   VALUES (?, ?, ?, ?)""",
                (title, user_id, now, now + duration)
            )
            return cur.lastrowid

    def _resolve_expired_laws(self, c, now: int):
        rows = c.execute(
            """SELECT law_id, yes_votes, no_votes, effect_key, effect_value
               FROM world_national_laws WHERE status='open' AND closes_at<=?""",
            (now,)
        ).fetchall()
        for row in rows:
            status = "passed" if row["yes_votes"] > row["no_votes"] else "rejected"
            c.execute(
                "UPDATE world_national_laws SET status=? WHERE law_id=?",
                (status, row["law_id"])
            )
            if status == "passed" and row["effect_key"] == "market_tax":
                c.execute(
                    "UPDATE world_economy_state SET tax_percent=? WHERE state_id=1",
                    (row["effect_value"],)
                )
                c.execute(
                    "UPDATE world_national_laws SET applied_at=? WHERE law_id=?",
                    (now, row["law_id"])
                )

    def vote_national_law(self, user_id: int, law_id: int, vote: str, now: int):
        if vote not in {"yes", "no"}:
            raise GameError("نوع رأی معتبر نیست.")
        with self.tx() as c:
            _player(c, user_id)
            self._resolve_expired_laws(c, now)
            law = c.execute(
                "SELECT * FROM world_national_laws WHERE law_id=?", (law_id,)
            ).fetchone()
            if law is None:
                raise GameError("قانونی با این شناسه پیدا نشد.")
            if law["status"] != "open":
                raise GameError("مهلت رأی‌گیری این قانون تمام شده است.")
            c.execute(
                """INSERT INTO world_national_law_votes (law_id, voter_id, vote, voted_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(law_id, voter_id) DO UPDATE SET
                   vote=excluded.vote, voted_at=excluded.voted_at""",
                (law_id, user_id, vote, now)
            )
            counts = c.execute(
                """SELECT SUM(vote='yes') AS yes_count, SUM(vote='no') AS no_count
                   FROM world_national_law_votes WHERE law_id=?""", (law_id,)
            ).fetchone()
            c.execute(
                "UPDATE world_national_laws SET yes_votes=?, no_votes=? WHERE law_id=?",
                (counts["yes_count"] or 0, counts["no_count"] or 0, law_id)
            )
            return counts["yes_count"] or 0, counts["no_count"] or 0

    def national_laws(self, now: int):
        with self.tx() as c:
            self._resolve_expired_laws(c, now)
            rows = c.execute(
                """SELECT l.*, p.full_name, p.username
                   FROM world_national_laws l
                   LEFT JOIN players p ON p.user_id=l.proposed_by
                   ORDER BY l.law_id DESC LIMIT 10"""
            ).fetchall()
            return [dict(row) for row in rows]

    def submit_ministry_report(self, user_id: int, body: str, now: int):
        body = " ".join(body.split()).strip()
        if len(body) < 10 or len(body) > 500:
            raise GameError("گزارش باید بین ۱۰ تا ۵۰۰ نویسه باشد.")
        with self.tx() as c:
            _player(c, user_id)
            cabinet = c.execute(
                """SELECT portfolio FROM world_cabinet WHERE user_id=?
                   ORDER BY appointed_at DESC LIMIT 1""", (user_id,)
            ).fetchone()
            position = c.execute(
                "SELECT position_key FROM world_national_positions WHERE user_id=?",
                (user_id,)
            ).fetchone()
            role_key = cabinet["portfolio"] if cabinet else (position["position_key"] if position else None)
            if role_key is None:
                raise GameError("فقط وزیر یا مسئول منتخب کشور می‌تواند گزارش وزارتخانه ثبت کند.")
            c.execute(
                """INSERT INTO world_ministry_reports (role_key, user_id, body, created_at)
                   VALUES (?, ?, ?, ?)""",
                (role_key, user_id, body, now)
            )
            return c.execute("SELECT last_insert_rowid()").fetchone()[0]

    def latest_ministry_reports(self, limit: int = 5):
        with self.lock:
            rows = self.conn.execute(
                """SELECT r.*, p.full_name, p.username
                   FROM world_ministry_reports r
                   LEFT JOIN players p ON p.user_id=r.user_id
                   ORDER BY r.report_id DESC LIMIT ?""", (limit,)
            ).fetchall()
            return [dict(row) for row in rows]

    # ---------------- پروژه‌های ملی ----------------
    def national_projects(self):
        with self.lock:
            return [dict(row) for row in self.conn.execute(
                "SELECT * FROM world_national_projects ORDER BY project_id"
            ).fetchall()]

    def contribute_to_project(self, user_id: int, project_id: int, now: int, cooldown: int = 86400):
        with self.tx() as c:
            _player(c, user_id)
            project = c.execute(
                "SELECT * FROM world_national_projects WHERE project_id=?", (project_id,)
            ).fetchone()
            if project is None:
                raise GameError("پروژه‌ای با این شناسه وجود ندارد.")
            if project["status"] != "active":
                raise GameError("این پروژه تکمیل شده است؛ از پروژه دیگری حمایت کن.")
            previous = c.execute(
                """SELECT last_contributed_at FROM world_project_contributions
                   WHERE project_id=? AND user_id=?""", (project_id, user_id)
            ).fetchone()
            if previous and previous["last_contributed_at"] + cooldown > now:
                remaining = previous["last_contributed_at"] + cooldown - now
                raise GameError(
                    f"مشارکت بعدی تو در این پروژه تا {remaining // 3600} ساعت و "
                    f"{(remaining % 3600) // 60} دقیقه دیگر ممکن است."
                )
            c.execute(
                """INSERT INTO world_project_contributions
                   (project_id, user_id, last_contributed_at, contributions)
                   VALUES (?, ?, ?, 1)
                   ON CONFLICT(project_id, user_id) DO UPDATE SET
                   last_contributed_at=excluded.last_contributed_at,
                   contributions=world_project_contributions.contributions+1""",
                (project_id, user_id, now)
            )
            new_progress = project["progress"] + 1
            completed = new_progress >= project["target"]
            c.execute(
                """UPDATE world_national_projects SET progress=?,
                   status=? WHERE project_id=?""",
                (min(new_progress, project["target"]),
                 "completed" if completed else "active", project_id)
            )
            if completed:
                metric = {1: "science", 2: "infrastructure", 3: "development"}[project_id]
                c.execute(
                    f"UPDATE world_national_state SET {metric}={metric}+10, updated_at=? WHERE state_id=1",
                    (now,)
                )
            self._record_daily_activity(c, user_id, now, "project")
            updated = c.execute(
                "SELECT * FROM world_national_projects WHERE project_id=?", (project_id,)
            ).fetchone()
            return dict(updated), completed


    # ---------------- علم، فناوری و برنامه فضایی ----------------
    def technology_catalog(self, country: str):
        if country not in {"russia", "ussr"}:
            raise GameError("مسیر فناوری کشور معتبر نیست.")
        if country == "ussr":
            catalog = [
                ("collective_science", "شبکه پژوهشگاه‌های سراسری", 10, None,
                 "ایجاد همکاری میان مراکز علمی کشور"),
                ("industrial_engineering", "مهندسی و صنعت پیشرفته", 20, "collective_science",
                 "ارتقای توان مهندسی و تولید صنعتی"),
                ("space_science", "علوم فضایی شوروی", 30, "industrial_engineering",
                 "فراهم‌کردن پیش‌نیاز برنامه فضایی ملی"),
            ]
        else:
            catalog = [
                ("private_innovation", "شبکه نوآوری فدرال", 10, None,
                 "پشتیبانی از پژوهشگران و شرکت‌های نوآور"),
                ("advanced_engineering", "مهندسی پیشرفته", 20, "private_innovation",
                 "توسعه فناوری‌های مهندسی و زیرساختی"),
                ("orbital_research", "پژوهش مداری", 30, "advanced_engineering",
                 "فراهم‌کردن پیش‌نیاز برنامه فضایی رقابتی"),
            ]
        with self.lock:
            rows = self.conn.execute(
                "SELECT technology_key, progress, completed_at FROM world_technology_progress WHERE country=?",
                (country,)
            ).fetchall()
        progress = {row["technology_key"]: dict(row) for row in rows}
        return [
            {"key": key, "name": name, "target": target, "requires": requires,
             "description": description, "progress": progress.get(key, {}).get("progress", 0),
             "completed": bool(progress.get(key, {}).get("completed_at", 0))}
            for key, name, target, requires, description in catalog
        ]

    def contribute_research(self, user_id: int, technology_key: str, now: int,
                            cooldown: int = 86400):
        with self.tx() as c:
            _player(c, user_id)
            country = c.execute(
                "SELECT country FROM world_political_state WHERE state_id=1"
            ).fetchone()["country"]
            catalog = {item["key"]: item for item in self.technology_catalog(country)}
            tech = catalog.get(technology_key)
            if tech is None:
                raise GameError("این فناوری در مسیر علمی کشور فعلی وجود ندارد.")
            if tech["completed"]:
                raise GameError("این فناوری قبلاً تکمیل شده است.")
            if tech["requires"]:
                prereq = c.execute(
                    """SELECT completed_at FROM world_technology_progress
                       WHERE country=? AND technology_key=?""",
                    (country, tech["requires"])
                ).fetchone()
                if prereq is None or not prereq["completed_at"]:
                    raise GameError("ابتدا باید فناوری پیش‌نیاز را تکمیل کنید.")
            previous = c.execute(
                """SELECT last_contributed_at FROM world_technology_contributions
                   WHERE country=? AND technology_key=? AND user_id=?""",
                (country, technology_key, user_id)
            ).fetchone()
            if previous and previous["last_contributed_at"] + cooldown > now:
                remaining = previous["last_contributed_at"] + cooldown - now
                raise GameError(f"پژوهش بعدی تو تا {remaining // 3600} ساعت و {(remaining % 3600) // 60} دقیقه دیگر ممکن است.")
            c.execute(
                """INSERT INTO world_technology_contributions
                   (country, technology_key, user_id, last_contributed_at, contributions)
                   VALUES (?, ?, ?, ?, 1)
                   ON CONFLICT(country, technology_key, user_id) DO UPDATE SET
                   last_contributed_at=excluded.last_contributed_at,
                   contributions=world_technology_contributions.contributions+1""",
                (country, technology_key, user_id, now)
            )
            c.execute(
                """INSERT INTO world_technology_progress
                   (country, technology_key, progress, completed_at)
                   VALUES (?, ?, 1, 0)
                   ON CONFLICT(country, technology_key) DO UPDATE SET
                   progress=world_technology_progress.progress+1""",
                (country, technology_key)
            )
            current = c.execute(
                """SELECT progress FROM world_technology_progress
                   WHERE country=? AND technology_key=?""", (country, technology_key)
            ).fetchone()["progress"]
            completed = current >= tech["target"]
            if completed:
                c.execute(
                    """UPDATE world_technology_progress SET progress=?, completed_at=?
                       WHERE country=? AND technology_key=?""",
                    (tech["target"], now, country, technology_key)
                )
                c.execute(
                    "UPDATE world_national_state SET science=science+10, updated_at=? WHERE state_id=1",
                    (now,)
                )
            return country, tech["name"], min(current, tech["target"]), tech["target"], completed

    def space_program_status(self):
        with self.lock:
            country = self.conn.execute(
                "SELECT country FROM world_political_state WHERE state_id=1"
            ).fetchone()["country"]
            row = self.conn.execute(
                "SELECT * FROM world_space_program WHERE country=?", (country,)
            ).fetchone()
            return country, dict(row)

    def contribute_space_program(self, user_id: int, now: int, cooldown: int = 86400):
        with self.tx() as c:
            _player(c, user_id)
            country = c.execute(
                "SELECT country FROM world_political_state WHERE state_id=1"
            ).fetchone()["country"]
            final_tech = "space_science" if country == "ussr" else "orbital_research"
            unlocked = c.execute(
                """SELECT completed_at FROM world_technology_progress
                   WHERE country=? AND technology_key=?""", (country, final_tech)
            ).fetchone()
            if unlocked is None or not unlocked["completed_at"]:
                raise GameError("ابتدا باید آخرین فناوری درخت علمی کشور را تکمیل کنید.")
            program = c.execute(
                "SELECT * FROM world_space_program WHERE country=?", (country,)
            ).fetchone()
            if program["stage"] >= 3:
                raise GameError("برنامه فضایی کشور با موفقیت به پایان رسیده است.")
            previous = c.execute(
                """SELECT last_contributed_at FROM world_space_contributions
                   WHERE country=? AND user_id=?""", (country, user_id)
            ).fetchone()
            if previous and previous["last_contributed_at"] + cooldown > now:
                remaining = previous["last_contributed_at"] + cooldown - now
                raise GameError(f"مشارکت بعدی تا {remaining // 3600} ساعت و {(remaining % 3600) // 60} دقیقه دیگر ممکن است.")
            c.execute(
                """INSERT INTO world_space_contributions
                   (country, user_id, last_contributed_at, contributions)
                   VALUES (?, ?, ?, 1)
                   ON CONFLICT(country, user_id) DO UPDATE SET
                   last_contributed_at=excluded.last_contributed_at,
                   contributions=world_space_contributions.contributions+1""",
                (country, user_id, now)
            )
            progress = program["progress"] + 1
            stage = program["stage"]
            if progress >= 10:
                stage += 1
                progress = 0
            c.execute(
                """UPDATE world_space_program SET stage=?, progress=?, updated_at=?
                   WHERE country=?""", (stage, progress, now, country)
            )
            return country, stage, progress, stage >= 3

    # ---------------- رسانه ملی، شهرت و مأموریت‌های روزانه ----------------
    @staticmethod
    def _record_daily_activity(c, user_id: int, now: int, activity_key: str, amount: int = 1):
        day_key = now // 86400
        c.execute(
            """INSERT INTO world_daily_activity (user_id, day_key, activity_key, amount)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(user_id, day_key, activity_key) DO UPDATE SET
               amount=world_daily_activity.amount+excluded.amount""",
            (user_id, day_key, activity_key, amount)
        )

    def publish_media(self, user_id: int, title: str, body: str, now: int):
        title = " ".join(title.split()).strip()
        body = " ".join(body.split()).strip()
        if not 5 <= len(title) <= 80:
            raise GameError("عنوان مطلب باید بین ۵ تا ۸۰ نویسه باشد.")
        if not 20 <= len(body) <= 700:
            raise GameError("متن مطلب باید بین ۲۰ تا ۷۰۰ نویسه باشد.")
        with self.tx() as c:
            _player(c, user_id)
            country = c.execute(
                "SELECT country FROM world_political_state WHERE state_id=1"
            ).fetchone()["country"]
            day_key = now // 86400
            exists = c.execute(
                "SELECT 1 FROM world_media_posts WHERE user_id=? AND created_at/86400=?",
                (user_id, day_key)
            ).fetchone()
            if exists:
                raise GameError("هر شهروند روزانه فقط یک مطلب در روزنامه ملی منتشر می‌کند.")
            cur = c.execute(
                """INSERT INTO world_media_posts
                   (user_id, country, title, body, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (user_id, country, title, body, now)
            )
            c.execute("UPDATE players SET reputation=reputation+2 WHERE user_id=?", (user_id,))
            self._record_daily_activity(c, user_id, now, "publish")
            return cur.lastrowid

    def latest_media_posts(self, limit: int = 10):
        with self.lock:
            rows = self.conn.execute(
                """SELECT m.*, p.username, p.full_name
                   FROM world_media_posts m JOIN players p ON p.user_id=m.user_id
                   ORDER BY m.post_id DESC LIMIT ?""", (limit,)
            ).fetchall()
            return [dict(row) for row in rows]

    def react_to_media(self, user_id: int, post_id: int, now: int):
        with self.tx() as c:
            _player(c, user_id)
            post = c.execute(
                "SELECT user_id FROM world_media_posts WHERE post_id=?", (post_id,)
            ).fetchone()
            if post is None:
                raise GameError("مطلبی با این شناسه پیدا نشد.")
            if post["user_id"] == user_id:
                raise GameError("نمی‌توانی مطلب خودت را تأیید کنی.")
            try:
                c.execute(
                    "INSERT INTO world_media_reactions (post_id, user_id, created_at) VALUES (?, ?, ?)",
                    (post_id, user_id, now)
                )
            except sqlite3.IntegrityError:
                raise GameError("قبلاً این مطلب را تأیید کرده‌ای.")
            c.execute("UPDATE world_media_posts SET applause=applause+1 WHERE post_id=?", (post_id,))
            c.execute("UPDATE players SET reputation=reputation+1 WHERE user_id=?", (post["user_id"],))
            self._record_daily_activity(c, user_id, now, "react")
            return c.execute(
                "SELECT applause FROM world_media_posts WHERE post_id=?", (post_id,)
            ).fetchone()["applause"]

    def citizen_profile(self, user_id: int):
        with self.lock:
            row = self.conn.execute(
                """SELECT user_id, username, full_name, reputation,
                          (SELECT COUNT(*) FROM world_media_posts m WHERE m.user_id=p.user_id) AS posts
                   FROM players p WHERE user_id=?""", (user_id,)
            ).fetchone()
            if row is None:
                raise GameError("کاربر پیدا نشد.")
            return dict(row)

    def daily_missions(self, user_id: int, now: int):
        with self.lock:
            _player(self.conn, user_id)
            day_key = now // 86400
            activity = {
                row["activity_key"]: row["amount"]
                for row in self.conn.execute(
                    "SELECT activity_key, amount FROM world_daily_activity WHERE user_id=? AND day_key=?",
                    (user_id, day_key)
                ).fetchall()
            }
            claimed = {
                row["mission_key"] for row in self.conn.execute(
                    "SELECT mission_key FROM world_daily_mission_claims WHERE user_id=? AND day_key=?",
                    (user_id, day_key)
                ).fetchall()
            }
            catalog = [
                ("publish", "انتشار یک مطلب در روزنامه ملی", 1, 10),
                ("react", "تأیید دو مطلب شهروندان دیگر", 2, 8),
                ("project", "مشارکت در یک پروژه ملی", 1, 10),
            ]
            return [
                {"key": key, "title": title, "progress": min(activity.get(key, 0), target),
                 "target": target, "reward": reward, "claimed": key in claimed}
                for key, title, target, reward in catalog
            ]

    def claim_daily_mission(self, user_id: int, mission_key: str, now: int):
        catalog = {
            "publish": (1, 10),
            "react": (2, 8),
            "project": (1, 10),
        }
        if mission_key not in catalog:
            raise GameError("این مأموریت روزانه معتبر نیست.")
        target, reward = catalog[mission_key]
        with self.tx() as c:
            p = _player(c, user_id)
            day_key = now // 86400
            row = c.execute(
                """SELECT amount FROM world_daily_activity
                   WHERE user_id=? AND day_key=? AND activity_key=?""",
                (user_id, day_key, mission_key)
            ).fetchone()
            if row is None or row["amount"] < target:
                raise GameError("هنوز شرط این مأموریت کامل نشده است.")
            try:
                c.execute(
                    """INSERT INTO world_daily_mission_claims
                       (user_id, day_key, mission_key, claimed_at)
                       VALUES (?, ?, ?, ?)""",
                    (user_id, day_key, mission_key, now)
                )
            except sqlite3.IntegrityError:
                raise GameError("پاداش این مأموریت را امروز قبلاً گرفته‌ای.")
            c.execute(
                "UPDATE players SET coins=coins+?, reputation=reputation+2 WHERE user_id=?",
                (reward, user_id)
            )
            return reward, p["coins"] + reward


    # ---------------- بازار کالا و خزانه عمومی ----------------
    MARKET_GOODS = {
        "grain": {"name": "غلات", "cost": 5},
        "steel": {"name": "فولاد", "cost": 15},
        "energy": {"name": "انرژی", "cost": 20},
        "electronics": {"name": "تجهیزات الکترونیکی", "cost": 50},
    }

    def market_catalog(self):
        return {key: dict(value) for key, value in self.MARKET_GOODS.items()}

    def market_inventory(self, user_id: int):
        with self.lock:
            _player(self.conn, user_id)
            rows = self.conn.execute(
                "SELECT good_key, quantity FROM world_player_inventory WHERE user_id=? ORDER BY good_key",
                (user_id,)
            ).fetchall()
            return {row["good_key"]: row["quantity"] for row in rows}

    def produce_goods(self, user_id: int, good_key: str, quantity: int):
        if good_key not in self.MARKET_GOODS:
            raise GameError("نوع کالا معتبر نیست.")
        if not 1 <= quantity <= 1000:
            raise GameError("مقدار تولید باید بین ۱ تا ۱۰۰۰ واحد باشد.")
        cost = self.MARKET_GOODS[good_key]["cost"] * quantity
        with self.tx() as c:
            p = _player(c, user_id)
            if p["coins"] < cost:
                raise GameError(f"برای تولید به {fmt_num(cost)} راشا کوین نیاز داری.")
            c.execute("UPDATE players SET coins=coins-? WHERE user_id=?", (cost, user_id))
            c.execute(
                """INSERT INTO world_player_inventory(user_id, good_key, quantity)
                   VALUES (?, ?, ?) ON CONFLICT(user_id, good_key) DO UPDATE SET
                   quantity=world_player_inventory.quantity+excluded.quantity""",
                (user_id, good_key, quantity)
            )
            new_quantity = c.execute(
                "SELECT quantity FROM world_player_inventory WHERE user_id=? AND good_key=?",
                (user_id, good_key)
            ).fetchone()["quantity"]
            return cost, new_quantity

    def create_market_listing(self, user_id: int, good_key: str, quantity: int, unit_price: int, now: int):
        if good_key not in self.MARKET_GOODS:
            raise GameError("نوع کالا معتبر نیست.")
        if not 1 <= quantity <= 1000:
            raise GameError("مقدار عرضه باید بین ۱ تا ۱۰۰۰ واحد باشد.")
        if not 1 <= unit_price <= 1_000_000:
            raise GameError("قیمت هر واحد باید بین ۱ تا ۱٬۰۰۰٬۰۰۰ راشا کوین باشد.")
        with self.tx() as c:
            _player(c, user_id)
            stock = c.execute(
                "SELECT quantity FROM world_player_inventory WHERE user_id=? AND good_key=?",
                (user_id, good_key)
            ).fetchone()
            if stock is None or stock["quantity"] < quantity:
                available = stock["quantity"] if stock else 0
                raise GameError(f"موجودی کافی نیست؛ فقط {available} واحد داری.")
            c.execute(
                "UPDATE world_player_inventory SET quantity=quantity-? WHERE user_id=? AND good_key=?",
                (quantity, user_id, good_key)
            )
            cur = c.execute(
                """INSERT INTO world_market_listings
                   (seller_id, good_key, quantity, remaining, unit_price, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (user_id, good_key, quantity, quantity, unit_price, now)
            )
            return cur.lastrowid

    def market_listings(self, good_key: Optional[str] = None, limit: int = 20):
        if good_key is not None and good_key not in self.MARKET_GOODS:
            raise GameError("نوع کالا معتبر نیست.")
        with self.lock:
            sql = """SELECT l.*, p.full_name, p.username
                     FROM world_market_listings l LEFT JOIN players p ON p.user_id=l.seller_id
                     WHERE l.status='active' AND l.remaining>0"""
            args = []
            if good_key:
                sql += " AND l.good_key=?"
                args.append(good_key)
            sql += " ORDER BY l.unit_price ASC, l.created_at ASC LIMIT ?"
            args.append(limit)
            return [dict(row) for row in self.conn.execute(sql, args).fetchall()]

    def buy_market_listing(self, buyer_id: int, listing_id: int, quantity: int, now: int):
        if not 1 <= quantity <= 1000:
            raise GameError("مقدار خرید باید بین ۱ تا ۱۰۰۰ واحد باشد.")
        with self.tx() as c:
            buyer = _player(c, buyer_id)
            listing = c.execute(
                "SELECT * FROM world_market_listings WHERE listing_id=?", (listing_id,)
            ).fetchone()
            if listing is None or listing["status"] != "active" or listing["remaining"] <= 0:
                raise GameError("این آگهی دیگر فعال نیست.")
            if listing["seller_id"] == buyer_id:
                raise GameError("نمی‌توانی از آگهی خودت خرید کنی.")
            if quantity > listing["remaining"]:
                raise GameError(f"فقط {listing['remaining']} واحد از این آگهی باقی مانده.")
            total = listing["unit_price"] * quantity
            if total > buyer["coins"]:
                raise GameError(f"برای این خرید به {fmt_num(total)} راشا کوین نیاز داری.")
            economy = c.execute(
                "SELECT tax_percent FROM world_economy_state WHERE state_id=1"
            ).fetchone()
            tax = (total * economy["tax_percent"]) // 100
            seller_receives = total - tax
            c.execute("UPDATE players SET coins=coins-? WHERE user_id=?", (total, buyer_id))
            c.execute("UPDATE players SET coins=coins+? WHERE user_id=?", (seller_receives, listing["seller_id"]))
            c.execute("UPDATE world_economy_state SET treasury=treasury+? WHERE state_id=1", (tax,))
            c.execute(
                """INSERT INTO world_player_inventory(user_id, good_key, quantity)
                   VALUES (?, ?, ?) ON CONFLICT(user_id, good_key) DO UPDATE SET
                   quantity=world_player_inventory.quantity+excluded.quantity""",
                (buyer_id, listing["good_key"], quantity)
            )
            remaining = listing["remaining"] - quantity
            c.execute(
                "UPDATE world_market_listings SET remaining=?, status=? WHERE listing_id=?",
                (remaining, "filled" if remaining == 0 else "active", listing_id)
            )
            c.execute(
                """INSERT INTO world_market_trades
                   (listing_id, buyer_id, seller_id, good_key, quantity, unit_price, tax, total, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (listing_id, buyer_id, listing["seller_id"], listing["good_key"],
                 quantity, listing["unit_price"], tax, total, now)
            )
            return listing["good_key"], quantity, total, tax, seller_receives, remaining

    def cancel_market_listing(self, user_id: int, listing_id: int):
        with self.tx() as c:
            listing = c.execute(
                "SELECT * FROM world_market_listings WHERE listing_id=?", (listing_id,)
            ).fetchone()
            if listing is None or listing["status"] != "active":
                raise GameError("آگهی فعال پیدا نشد.")
            if listing["seller_id"] != user_id:
                raise GameError("فقط فروشنده می‌تواند آگهی را لغو کند.")
            remaining = listing["remaining"]
            c.execute(
                """INSERT INTO world_player_inventory(user_id, good_key, quantity)
                   VALUES (?, ?, ?) ON CONFLICT(user_id, good_key) DO UPDATE SET
                   quantity=world_player_inventory.quantity+excluded.quantity""",
                (user_id, listing["good_key"], remaining)
            )
            c.execute(
                "UPDATE world_market_listings SET remaining=0, status='cancelled' WHERE listing_id=?",
                (listing_id,)
            )
            return listing["good_key"], remaining

    def market_economy_status(self):
        with self.lock:
            row = self.conn.execute(
                "SELECT treasury, tax_percent FROM world_economy_state WHERE state_id=1"
            ).fetchone()
            trades = self.conn.execute("SELECT COUNT(*) FROM world_market_trades").fetchone()[0]
            active = self.conn.execute(
                "SELECT COUNT(*) FROM world_market_listings WHERE status='active' AND remaining>0"
            ).fetchone()[0]
            return dict(row), trades, active


    def propose_national_policy(self, user_id: int, policy_key: str, value: int, now: int, duration: int = 86400):
        if policy_key != "market_tax" or not 0 <= value <= 15:
            raise GameError("سیاست معتبر نیست؛ مالیات بازار باید بین صفر تا ۱۵ درصد باشد.")
        title = f"تعیین مالیات معاملات بازار روی {value} درصد"
        with self.tx() as c:
            _player(c, user_id)
            active = c.execute("SELECT law_id FROM world_national_laws WHERE status='open'").fetchone()
            if active:
                raise GameError(f"یک قانون در حال رأی‌گیری است؛ شناسه آن {active['law_id']} است.")
            cur = c.execute(
                """INSERT INTO world_national_laws
                   (title, proposed_by, proposed_at, closes_at, effect_key, effect_value)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (title, user_id, now, now + duration, policy_key, value)
            )
            return cur.lastrowid

    def current_market_tax(self):
        with self.lock:
            row = self.conn.execute(
                "SELECT tax_percent FROM world_economy_state WHERE state_id=1"
            ).fetchone()
            return row["tax_percent"]


    # ---------------- حکومت مشترک فدراسیون / شوروی ----------------
    GOVERNMENT_PORTFOLIOS = {
        "economy": "وزیر اقتصاد", "industry": "وزیر صنعت",
        "science": "وزیر علوم", "infrastructure": "وزیر زیرساخت",
        "foreign": "وزیر امور خارجه", "interior": "وزیر کشور",
        "agriculture": "وزیر کشاورزی",
    }

    def government_country(self, c=None):
        row = (c or self.conn).execute(
            "SELECT country FROM world_political_state WHERE state_id=1"
        ).fetchone()
        return row["country"] if row else "russia"

    def create_national_party(self, user_id: int, name: str, platform: str, now: int):
        name = " ".join(name.split()).strip()
        platform = " ".join(platform.split()).strip()
        if not 3 <= len(name) <= 32 or not 8 <= len(platform) <= 240:
            raise GameError("نام حزب باید ۳ تا ۳۲ و برنامه آن ۸ تا ۲۴۰ نویسه باشد.")
        with self.tx() as c:
            _player(c, user_id)
            if self.government_country(c) != "russia":
                raise GameError("در نظام شوروی امکان تأسیس حزب مستقل وجود ندارد.")
            count = c.execute(
                "SELECT COUNT(*) FROM world_parties WHERE is_system=0 AND status='active'"
            ).fetchone()[0]
            if count >= 5:
                raise GameError("ظرفیت پنج حزب فعال فدراسیون تکمیل شده است.")
            if c.execute("SELECT 1 FROM world_party_members WHERE user_id=?", (user_id,)).fetchone():
                raise GameError("برای تأسیس یا پیوستن به حزب دیگر، ابتدا عضویت فعلی‌ات را ترک کن.")
            try:
                cur = c.execute(
                    "INSERT INTO world_parties(name,founder_id,platform,created_at) VALUES(?,?,?,?)",
                    (name, user_id, platform, now)
                )
            except sqlite3.IntegrityError:
                raise GameError("حزبی با این نام از قبل وجود دارد.")
            c.execute(
                "INSERT INTO world_party_members(user_id,party_id,joined_at) VALUES(?,?,?)",
                (user_id, cur.lastrowid, now)
            )
            return cur.lastrowid

    def join_national_party(self, user_id: int, party_id: int, now: int):
        with self.tx() as c:
            _player(c, user_id)
            country = self.government_country(c)
            party = c.execute(
                "SELECT * FROM world_parties WHERE party_id=? AND status='active'", (party_id,)
            ).fetchone()
            if party is None:
                raise GameError("حزب فعالی با این شناسه پیدا نشد.")
            if country == "ussr" and not party["is_system"]:
                raise GameError("در شوروی فقط عضویت در حزب کمونیست امکان‌پذیر است.")
            if country == "russia" and party["is_system"]:
                raise GameError("حزب کمونیستِ نظام شوروی در فدراسیون قابل عضویت نیست.")
            c.execute(
                """INSERT INTO world_party_members(user_id,party_id,joined_at)
                   VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                   party_id=excluded.party_id, joined_at=excluded.joined_at""",
                (user_id, party_id, now)
            )
            return party["name"]

    def leave_national_party(self, user_id: int):
        with self.tx() as c:
            if self.government_country(c) == "ussr":
                raise GameError("عضویت حزب کمونیست در ساختار شوروی برای نامزدی و رأی‌گیری لازم است.")
            c.execute("DELETE FROM world_party_members WHERE user_id=?", (user_id,))

    def national_parties(self):
        with self.lock:
            return [dict(row) for row in self.conn.execute(
                """SELECT p.party_id,p.name,p.platform,p.is_system,p.founder_id,
                          COUNT(m.user_id) AS members
                   FROM world_parties p LEFT JOIN world_party_members m ON m.party_id=p.party_id
                   WHERE p.status='active' AND p.is_system=0
                   GROUP BY p.party_id ORDER BY p.party_id"""
            ).fetchall()]

    def _expire_government(self, c, now: int):
        state = c.execute("SELECT * FROM world_government_state WHERE state_id=1").fetchone()
        if state["leader_id"] is not None and state["term_ends_at"] <= now:
            c.execute(
                """UPDATE world_government_history SET ended_at=?,end_reason='پایان دوره'
                   WHERE leader_id=? AND ended_at=0""", (now, state["leader_id"])
            )
            c.execute(
                """UPDATE world_government_state SET leader_id=NULL,term_started_at=0,
                   term_ends_at=0,recall_target_id=NULL,recall_opened_at=0,
                   recall_closes_at=0,recall_used=0 WHERE state_id=1"""
            )
            c.execute("DELETE FROM world_cabinet")
            state = c.execute("SELECT * FROM world_government_state WHERE state_id=1").fetchone()
        return state


    def _voter_eligibility(self, c, user_id: int, now: int, country: str):
        player = c.execute("SELECT created_at,reputation FROM players WHERE user_id=?", (user_id,)).fetchone()
        if player is None:
            return False, "حساب شهروندی ثبت نشده است."
        age_days = max(0, now - player["created_at"]) // 86400
        activity = c.execute(
            """SELECT
              COALESCE((SELECT SUM(contributions) FROM world_national_contributions WHERE user_id=?),0)
            + COALESCE((SELECT SUM(contributions) FROM world_project_contributions WHERE user_id=?),0)
            + COALESCE((SELECT SUM(contributions) FROM world_technology_contributions WHERE user_id=?),0)
            + COALESCE((SELECT SUM(contributions) FROM world_space_contributions WHERE user_id=?),0)
            + COALESCE((SELECT COUNT(*) FROM world_media_posts WHERE user_id=?),0)
            + COALESCE((SELECT COUNT(*) FROM world_media_reactions WHERE user_id=?),0)""",
            (user_id,user_id,user_id,user_id,user_id,user_id)
        ).fetchone()[0]
        if age_days < 3:
            return False, "حداقل سابقه شهروندی برای رأی‌دادن ۳ روز است."
        if int(player["reputation"]) < 5:
            return False, "برای رأی‌دادن حداقل ۵ امتیاز شهرت لازم است."
        if activity < 2:
            return False, "برای رأی‌دادن حداقل ۲ مشارکت ملی لازم است."
        if country == "ussr":
            member = c.execute(
                """SELECT 1 FROM world_party_members m JOIN world_parties p ON p.party_id=m.party_id
                   WHERE m.user_id=? AND p.is_system=1 AND p.status='active'""", (user_id,)
            ).fetchone()
            if member is None:
                return False, "در شوروی فقط اعضای واجد شرایط حزب کمونیست رأی می‌دهند."
        return True, ""

    def voter_eligibility_status(self, user_id: int, now: int):
        with self.lock:
            return self._voter_eligibility(self.conn,user_id,now,self.government_country())

    def nominate_central_committee(self, user_id: int, manifesto: str, now: int):
        manifesto = " ".join(manifesto.split()).strip()
        if not 8 <= len(manifesto) <= 240:
            raise GameError("برنامه نامزدی باید ۸ تا ۲۴۰ نویسه باشد.")
        with self.tx() as c:
            if self.government_country(c) != "ussr":
                raise GameError("کمیته مرکزی فقط در ساختار شوروی فعال است.")
            election = c.execute("SELECT closes_at FROM world_central_committee_state WHERE state_id=1").fetchone()
            if election and election["closes_at"] > now:
                raise GameError("در زمان برگزاری انتخابات، نامزدی کمیته مرکزی بسته است.")
            status = self._government_candidacy_requirements(c,user_id,now,"ussr")
            if not status["eligible"]:
                raise GameError("شرایط نامزدی کمیته مرکزی کامل نیست: " + "؛ ".join(status["reasons"]))
            c.execute("""INSERT INTO world_central_committee_candidates(user_id,manifesto,nominated_at)
                VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET manifesto=excluded.manifesto,
                nominated_at=excluded.nominated_at""",(user_id,manifesto,now))

    def start_central_committee_election(self, requester_id: int, now: int, duration: int = 172800):
        with self.tx() as c:
            _player(c, requester_id)
            if self.government_country(c) != "ussr":
                raise GameError("این انتخابات فقط در شوروی برگزار می‌شود.")
            government = c.execute("SELECT leader_id FROM world_government_state WHERE state_id=1").fetchone()
            if government and government["leader_id"] is not None:
                raise GameError("کمیته مرکزی جدید پس از پایان دوره دولت فعلی انتخاب می‌شود.")
            state = c.execute("SELECT * FROM world_central_committee_state WHERE state_id=1").fetchone()
            if state["closes_at"] > now:
                raise GameError("انتخابات کمیته مرکزی در جریان است.")
            if state["opened_at"]:
                raise GameError("ابتدا نتیجه انتخابات قبلی را نهایی کن.")
            if c.execute("SELECT COUNT(*) FROM world_central_committee_candidates").fetchone()[0] < 3:
                raise GameError("برای تشکیل کمیته مرکزی، دست‌کم ۳ نامزد واجد شرایط لازم است.")
            c.execute("DELETE FROM world_central_committee_votes")
            c.execute("DELETE FROM world_central_committee_electorate")
            members = c.execute("""SELECT m.user_id FROM world_party_members m JOIN world_parties p ON p.party_id=m.party_id WHERE p.is_system=1 AND p.status='active'""").fetchall()
            for row in members:
                ok,_ = self._voter_eligibility(c,row["user_id"],now,"ussr")
                if ok:
                    c.execute("INSERT INTO world_central_committee_electorate(user_id) VALUES(?)",(row["user_id"],))
            size = c.execute("SELECT COUNT(*) FROM world_central_committee_electorate").fetchone()[0]
            if size < 2:
                raise GameError("حداقل دو عضو واجد شرایط برای تشکیل مجمع انتخاباتی لازم است.")
            c.execute("UPDATE world_central_committee_state SET opened_at=?,closes_at=? WHERE state_id=1",(now,now+duration))
            return now+duration,size

    def vote_central_committee(self, voter_id: int, candidate_id: int, now: int):
        with self.tx() as c:
            state=c.execute("SELECT * FROM world_central_committee_state WHERE state_id=1").fetchone()
            if not state["opened_at"] or state["closes_at"]<=now:
                raise GameError("انتخابات کمیته مرکزی فعال نیست.")
            if not c.execute("SELECT 1 FROM world_central_committee_electorate WHERE user_id=?",(voter_id,)).fetchone():
                raise GameError("در فهرست رأی‌دهندگان واجد شرایط کمیته مرکزی نیستی.")
            ok, reason = self._voter_eligibility(c,voter_id,now,"ussr")
            if not ok:
                raise GameError(reason)
            if voter_id==candidate_id:
                raise GameError("رأی به خود مجاز نیست.")
            if not c.execute("SELECT 1 FROM world_central_committee_candidates WHERE user_id=?",(candidate_id,)).fetchone():
                raise GameError("این فرد نامزد کمیته مرکزی نیست.")
            c.execute("""INSERT INTO world_central_committee_votes(voter_id,candidate_id,voted_at)
                VALUES(?,?,?) ON CONFLICT(voter_id) DO UPDATE SET candidate_id=excluded.candidate_id,
                voted_at=excluded.voted_at""",(voter_id,candidate_id,now))
            return [dict(x) for x in c.execute("""SELECT v.candidate_id,COUNT(*) votes,p.full_name,p.username
                FROM world_central_committee_votes v JOIN players p ON p.user_id=v.candidate_id
                GROUP BY v.candidate_id ORDER BY votes DESC,v.candidate_id""").fetchall()]

    def resolve_central_committee_election(self, now: int):
        with self.tx() as c:
            state=c.execute("SELECT * FROM world_central_committee_state WHERE state_id=1").fetchone()
            if not state["opened_at"]:
                return None
            if state["closes_at"]>now:
                return {"open":True,"closes_at":state["closes_at"]}
            electorate=c.execute("SELECT COUNT(*) FROM world_central_committee_electorate").fetchone()[0]
            votes=[dict(x) for x in c.execute("""SELECT v.candidate_id,COUNT(*) votes,p.full_name,p.username
                FROM world_central_committee_votes v JOIN players p ON p.user_id=v.candidate_id
                GROUP BY v.candidate_id ORDER BY votes DESC,v.candidate_id""").fetchall()]
            total=sum(x["votes"] for x in votes)
            quorum=max(2,(electorate+4)//5)
            c.execute("DELETE FROM world_central_committee_members")
            if total>=quorum and len(votes)>=3:
                for row in votes[:5]:
                    c.execute("INSERT INTO world_central_committee_members(user_id,elected_at,votes) VALUES(?,?,?)",
                        (row["candidate_id"],now,row["votes"]))
            c.execute("UPDATE world_central_committee_state SET opened_at=0,closes_at=0 WHERE state_id=1")
            c.execute("DELETE FROM world_central_committee_candidates")
            c.execute("DELETE FROM world_central_committee_votes")
            c.execute("DELETE FROM world_central_committee_electorate")
            passed = total>=quorum and len(votes)>=3
            return {"open":False,"elected":min(5,len(votes)) if passed else 0,
                "votes":total,"quorum":quorum,"members":votes[:5] if passed else []}

    def central_committee_status(self):
        with self.lock:
            state=dict(self.conn.execute("SELECT * FROM world_central_committee_state WHERE state_id=1").fetchone())
            members=[dict(x) for x in self.conn.execute("""SELECT m.user_id,m.elected_at,m.votes,p.full_name,p.username
                FROM world_central_committee_members m JOIN players p ON p.user_id=m.user_id
                ORDER BY m.votes DESC,m.user_id""").fetchall()]
            candidates=[dict(x) for x in self.conn.execute("""SELECT c.user_id,c.manifesto,p.full_name,p.username
                FROM world_central_committee_candidates c JOIN players p ON p.user_id=c.user_id
                ORDER BY c.nominated_at""").fetchall()]
            return state,members,candidates

    def _government_candidacy_requirements(self, c, user_id: int, now: int, country: str):
        player = _player(c, user_id)
        account_days = max(0, now - player["created_at"]) // 86400
        reputation = int(player["reputation"])
        activity_count = c.execute(
            """SELECT
                 COALESCE((SELECT SUM(contributions) FROM world_national_contributions WHERE user_id=?),0)
               + COALESCE((SELECT SUM(contributions) FROM world_project_contributions WHERE user_id=?),0)
               + COALESCE((SELECT SUM(contributions) FROM world_technology_contributions WHERE user_id=?),0)
               + COALESCE((SELECT SUM(contributions) FROM world_space_contributions WHERE user_id=?),0)
               + COALESCE((SELECT COUNT(*) FROM world_media_posts WHERE user_id=?),0)
               + COALESCE((SELECT COUNT(*) FROM world_media_reactions WHERE user_id=?),0)""",
            (user_id, user_id, user_id, user_id, user_id, user_id)
        ).fetchone()[0]
        party = c.execute(
            """SELECT p.party_id,p.name,p.is_system FROM world_party_members m
               JOIN world_parties p ON p.party_id=m.party_id
               WHERE m.user_id=? AND p.status='active'""", (user_id,)
        ).fetchone()
        reasons = []
        if account_days < 7:
            reasons.append(f"سابقه شهروندی: {account_days}/7 روز")
        if reputation < 30:
            reasons.append(f"شهرت: {reputation}/30")
        if activity_count < 5:
            reasons.append(f"فعالیت ملی: {activity_count}/5")
        if party is None:
            reasons.append("عضویت در حزب مجاز")
        elif country == "ussr" and not party["is_system"]:
            reasons.append("عضویت در حزب کمونیست")
        elif country == "russia" and party["is_system"]:
            reasons.append("عضویت در یکی از احزاب فدرال")
        return {
            "eligible": not reasons, "reasons": reasons,
            "account_days": account_days, "reputation": reputation,
            "activity_count": activity_count,
            "party_name": party["name"] if party else None,
            "party_id": party["party_id"] if party else None,
        }

    def government_candidacy_status(self, user_id: int, now: int):
        with self.lock:
            country = self.government_country()
            return self._government_candidacy_requirements(self.conn, user_id, now, country)

    def nominate_government_leader(self, user_id: int, manifesto: str, now: int):
        manifesto = " ".join(manifesto.split()).strip()
        if not 12 <= len(manifesto) <= 400:
            raise GameError("برنامه نامزد باید بین ۱۲ تا ۴۰۰ نویسه باشد.")
        with self.tx() as c:
            _player(c, user_id)
            state = self._expire_government(c, now)
            if state["election_opened_at"]:
                if state["election_closes_at"] > now:
                    raise GameError("در حال حاضر انتخابات در جریان است؛ نامزدی جدید پس از پایان آن ممکن می‌شود.")
                raise GameError("مهلت انتخابات قبلی تمام شده؛ ابتدا «وضعیت انتخابات» را اجرا کن تا نتیجه نهایی شود.")
            country = self.government_country(c)
            office = "secretary_general" if country == "ussr" else "president"
            eligibility = self._government_candidacy_requirements(c, user_id, now, country)
            if not eligibility["eligible"]:
                raise GameError(
                    "شرایط نامزدی کامل نیست: " + "؛ ".join(eligibility["reasons"])
                    + ". برای بررسی جزئیات بنویس «شرایط نامزدی»."
                )
            member = {"party_id": eligibility["party_id"]}
            if country == "ussr":
                if not c.execute("SELECT 1 FROM world_central_committee_members WHERE user_id=?", (user_id,)).fetchone():
                    raise GameError("در شوروی فقط اعضای منتخب کمیته مرکزی می‌توانند نامزد دبیرکلی شوند.")
            c.execute(
                """INSERT INTO world_leadership_candidates
                   (office_key,user_id,party_id,manifesto,nominated_at) VALUES(?,?,?,?,?)
                   ON CONFLICT(office_key,user_id) DO UPDATE SET
                   party_id=excluded.party_id,manifesto=excluded.manifesto,
                   nominated_at=excluded.nominated_at""",
                (office, user_id, member["party_id"], manifesto, now)
            )
            return office

    def start_government_election(self, now: int, duration: int = 172800):
        with self.tx() as c:
            state = self._expire_government(c, now)
            if state["election_closes_at"] > now:
                raise GameError("انتخابات در حال برگزاری است.")
            if state["election_opened_at"]:
                raise GameError("مهلت انتخابات قبلی تمام شده؛ ابتدا «وضعیت انتخابات» را برای نهایی‌سازی اجرا کن.")
            if state["leader_id"] is not None:
                raise GameError("تا پایان دوره رهبر فعلی، انتخابات عادی برگزار نمی‌شود.")
            office = "secretary_general" if self.government_country(c) == "ussr" else "president"
            count = c.execute(
                "SELECT COUNT(*) FROM world_leadership_candidates WHERE office_key=?", (office,)
            ).fetchone()[0]
            if count < 1:
                raise GameError("هنوز نامزدی ثبت نشده است.")
            c.execute("DELETE FROM world_leadership_votes WHERE office_key=?", (office,))
            c.execute("DELETE FROM world_government_electorate WHERE office_key=?", (office,))
            if office == "secretary_general":
                committee = c.execute("SELECT COUNT(*) FROM world_central_committee_members").fetchone()[0]
                if committee < 1:
                    raise GameError("ابتدا باید کمیته مرکزی انتخاب شود؛ نامزدهای کمیته مرکزی را ثبت و انتخابات آن را برگزار کن.")
                members = c.execute("SELECT user_id FROM world_central_committee_members").fetchall()
                for row in members:
                    ok,_ = self._voter_eligibility(c,row["user_id"],now,"ussr")
                    if ok:
                        c.execute("INSERT INTO world_government_electorate(office_key,user_id) VALUES(?,?)",(office,row["user_id"]))
            else:
                citizens = c.execute("SELECT user_id FROM players").fetchall()
                for row in citizens:
                    ok,_ = self._voter_eligibility(c,row["user_id"],now,"russia")
                    if ok:
                        c.execute("INSERT INTO world_government_electorate(office_key,user_id) VALUES(?,?)",(office,row["user_id"]))
            c.execute(
                """UPDATE world_government_state SET election_opened_at=?,
                   election_closes_at=?,election_office=? WHERE state_id=1""",
                (now, now + duration, office)
            )
            return office, now + duration

    def vote_government_leader(self, voter_id: int, candidate_id: int, now: int):
        with self.tx() as c:
            _player(c, voter_id)
            state = self._expire_government(c, now)
            if not state["election_opened_at"] or state["election_closes_at"] <= now:
                raise GameError("اکنون انتخابات رهبری فعالی وجود ندارد.")
            office = state["election_office"]
            eligible = c.execute(
                "SELECT 1 FROM world_government_electorate WHERE office_key=? AND user_id=?",
                (office, voter_id)
            ).fetchone()
            if eligible is None:
                raise GameError("نام تو در فهرست رأی‌دهندگان این انتخابات ثبت نشده است.")
            ok, reason = self._voter_eligibility(c,voter_id,now,self.government_country(c))
            if not ok:
                raise GameError(reason)
            candidate = c.execute(
                "SELECT 1 FROM world_leadership_candidates WHERE office_key=? AND user_id=?",
                (office, candidate_id)
            ).fetchone()
            if candidate is None:
                raise GameError("این فرد نامزد انتخابات جاری نیست.")
            if voter_id == candidate_id:
                raise GameError("رأی به خود مجاز نیست.")
            c.execute(
                """INSERT INTO world_leadership_votes(office_key,voter_id,candidate_id,voted_at)
                   VALUES(?,?,?,?) ON CONFLICT(office_key,voter_id) DO UPDATE SET
                   candidate_id=excluded.candidate_id,voted_at=excluded.voted_at""",
                (office, voter_id, candidate_id, now)
            )
            return self._government_vote_counts(c, office)

    def _government_vote_counts(self, c, office):
        return [dict(row) for row in c.execute(
            """SELECT v.candidate_id,COUNT(*) AS votes,p.full_name,p.username
               FROM world_leadership_votes v JOIN players p ON p.user_id=v.candidate_id
               WHERE v.office_key=? GROUP BY v.candidate_id
               ORDER BY votes DESC,v.candidate_id ASC""", (office,)
        ).fetchall()]

    def government_election_results(self, now: int):
        with self.tx() as c:
            state = self._expire_government(c, now)
            if not state["election_opened_at"]:
                return None, []
            office = state["election_office"]
            counts = self._government_vote_counts(c, office)
            if state["election_closes_at"] > now:
                return {"open": True, "closes_at": state["election_closes_at"], "office": office}, counts
            total_votes = sum(item["votes"] for item in counts)
            country = self.government_country(c)
            electorate = c.execute(
                "SELECT COUNT(*) FROM world_government_electorate WHERE office_key=?",
                (office,)
            ).fetchone()[0]
            quorum = max(2, (electorate + 4) // 5) if electorate >= 4 else 1
            if counts and total_votes >= quorum:
                winner = counts[0]
                term_end = now + 14 * 86400
                c.execute(
                    """UPDATE world_government_history SET ended_at=?,end_reason='انتخاب رهبر جدید'
                       WHERE ended_at=0""", (now,)
                )
                c.execute(
                    """INSERT INTO world_government_history(country,leader_id,started_at,ends_at)
                       VALUES(?,?,?,?)""",
                    (country, winner["candidate_id"], now, term_end)
                )
                c.execute(
                    """UPDATE world_government_state SET leader_id=?,term_started_at=?,
                       term_ends_at=?,election_opened_at=0,election_closes_at=0,
                       election_office='',recall_target_id=NULL,recall_opened_at=0,
                       recall_closes_at=0,recall_used=0 WHERE state_id=1""",
                    (winner["candidate_id"], now, term_end)
                )
                c.execute("DELETE FROM world_cabinet")
            else:
                c.execute(
                    """UPDATE world_government_state SET election_opened_at=0,
                       election_closes_at=0,election_office='' WHERE state_id=1"""
                )
            c.execute("DELETE FROM world_leadership_candidates WHERE office_key=?", (office,))
            c.execute("DELETE FROM world_leadership_votes WHERE office_key=?", (office,))
            c.execute("DELETE FROM world_government_electorate WHERE office_key=?", (office,))
            return {"open": False, "winner_id": counts[0]["candidate_id"] if counts and total_votes >= quorum else None,
                    "office": office, "votes": total_votes, "quorum": quorum}, counts

    def appoint_cabinet_member(self, leader_id: int, portfolio: str, member_id: int, now: int):
        if portfolio not in self.GOVERNMENT_PORTFOLIOS:
            raise GameError("سمت وزارتخانه معتبر نیست.")
        with self.tx() as c:
            state = self._expire_government(c, now)
            if state["leader_id"] != leader_id:
                raise GameError("فقط رهبر فعلی کشور می‌تواند کابینه را تشکیل دهد.")
            _player(c, member_id)
            c.execute(
                """INSERT INTO world_cabinet(portfolio,user_id,appointed_by,appointed_at)
                   VALUES(?,?,?,?) ON CONFLICT(portfolio) DO UPDATE SET
                   user_id=excluded.user_id,appointed_by=excluded.appointed_by,
                   appointed_at=excluded.appointed_at""",
                (portfolio, member_id, leader_id, now)
            )
            return self.GOVERNMENT_PORTFOLIOS[portfolio]

    def government_status(self, now: int):
        with self.tx() as c:
            state = self._expire_government(c, now)
            leader = None
            if state["leader_id"] is not None:
                leader = c.execute(
                    "SELECT user_id,full_name,username FROM players WHERE user_id=?",
                    (state["leader_id"],)
                ).fetchone()
                leader = dict(leader) if leader else None
            cabinet = [dict(row) for row in c.execute(
                """SELECT b.portfolio,b.user_id,p.full_name,p.username
                   FROM world_cabinet b LEFT JOIN players p ON p.user_id=b.user_id
                   ORDER BY b.portfolio"""
            ).fetchall()]
            return dict(state), leader, cabinet, self.government_country(c)

    def start_leader_recall(self, requester_id: int, now: int, duration: int = 86400):
        with self.tx() as c:
            _player(c, requester_id)
            state = self._expire_government(c, now)
            if state["leader_id"] is None:
                raise GameError("در حال حاضر رهبر فعالی برای استیضاح وجود ندارد.")
            if state["recall_used"]:
                raise GameError("در این دوره قبلاً یک رأی استیضاح برگزار شده است.")
            if state["recall_closes_at"] > now:
                raise GameError("رأی استیضاح هم‌اکنون در جریان است.")
            c.execute("DELETE FROM world_recall_votes")
            c.execute("DELETE FROM world_recall_electorate")
            country = self.government_country(c)
            if country == "ussr":
                citizens = c.execute("""SELECT m.user_id FROM world_party_members m
                    JOIN world_parties p ON p.party_id=m.party_id
                    WHERE p.is_system=1 AND p.status='active'""").fetchall()
            else:
                citizens = c.execute("SELECT user_id FROM players").fetchall()
            for row in citizens:
                ok,_ = self._voter_eligibility(c,row["user_id"],now,country)
                if ok:
                    c.execute("INSERT INTO world_recall_electorate(user_id) VALUES(?)",(row["user_id"],))
            c.execute(
                """UPDATE world_government_state SET recall_target_id=?,recall_opened_at=?,
                   recall_closes_at=? WHERE state_id=1""",
                (state["leader_id"], now, now + duration)
            )
            return state["leader_id"], now + duration

    def vote_leader_recall(self, voter_id: int, vote: str, now: int):
        if vote not in {"yes","no"}:
            raise GameError("رأی باید موافق یا مخالف باشد.")
        with self.tx() as c:
            _player(c, voter_id)
            state = self._expire_government(c, now)
            if not state["recall_target_id"] or state["recall_closes_at"] <= now:
                raise GameError("رأی استیضاح فعالی وجود ندارد.")
            eligible = c.execute(
                "SELECT 1 FROM world_recall_electorate WHERE user_id=?", (voter_id,)
            ).fetchone()
            if eligible is None:
                raise GameError("نام تو در فهرست رأی‌دهندگان استیضاح ثبت نشده است.")
            ok, reason = self._voter_eligibility(c,voter_id,now,self.government_country(c))
            if not ok:
                raise GameError(reason)
            c.execute(
                """INSERT INTO world_recall_votes(voter_id,target_id,vote,voted_at)
                   VALUES(?,?,?,?) ON CONFLICT(voter_id) DO UPDATE SET
                   target_id=excluded.target_id,vote=excluded.vote,voted_at=excluded.voted_at""",
                (voter_id, state["recall_target_id"], vote, now)
            )
            row = c.execute(
                "SELECT SUM(vote='yes') AS yes_count,SUM(vote='no') AS no_count FROM world_recall_votes WHERE target_id=?",
                (state["recall_target_id"],)
            ).fetchone()
            return row["yes_count"] or 0, row["no_count"] or 0

    def resolve_leader_recall(self, now: int):
        with self.tx() as c:
            state = self._expire_government(c, now)
            if not state["recall_target_id"]:
                return None
            if state["recall_closes_at"] > now:
                return {"open": True}
            electorate = c.execute("SELECT COUNT(*) FROM world_recall_electorate").fetchone()[0]
            votes = c.execute(
                """SELECT SUM(vote='yes') AS yes_count,SUM(vote='no') AS no_count,
                   COUNT(*) AS total FROM world_recall_votes WHERE target_id=?""",
                (state["recall_target_id"],)
            ).fetchone()
            yes, no, total = votes["yes_count"] or 0, votes["no_count"] or 0, votes["total"] or 0
            quorum = max(2, (electorate + 4) // 5) if electorate >= 4 else 1
            passed = total >= quorum and yes > no
            if passed:
                c.execute(
                    """UPDATE world_government_history SET ended_at=?,end_reason='استیضاح موفق'
                       WHERE leader_id=? AND ended_at=0""", (now, state["recall_target_id"])
                )
                c.execute("DELETE FROM world_cabinet")
                c.execute(
                    """UPDATE world_government_state SET leader_id=NULL,term_started_at=0,
                       term_ends_at=0,election_opened_at=0,election_closes_at=0,
                       election_office='',recall_used=1,recall_target_id=NULL,
                       recall_opened_at=0,recall_closes_at=0 WHERE state_id=1"""
                )
            else:
                c.execute(
                    """UPDATE world_government_state SET recall_used=1,recall_target_id=NULL,
                       recall_opened_at=0,recall_closes_at=0 WHERE state_id=1"""
                )
            c.execute("DELETE FROM world_recall_electorate")
            return {"open":False,"passed":passed,"yes":yes,"no":no,"total":total,"quorum":quorum}

    def government_history(self, limit: int = 10):
        with self.lock:
            return [dict(row) for row in self.conn.execute(
                """SELECT h.*,p.full_name,p.username FROM world_government_history h
                   LEFT JOIN players p ON p.user_id=h.leader_id
                   ORDER BY h.term_id DESC LIMIT ?""", (limit,)
            ).fetchall()]
