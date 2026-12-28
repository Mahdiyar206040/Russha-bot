"""National dashboard and civic participation shared by all players."""
import time

from router import Ctx, text_command
from ui import head

COUNTRY_NAMES = {
    "russia": "فدراسیون روسیه 🇷🇺",
    "ussr": "اتحاد جماهیر شوروی 🚩",
}
ROLE_NAMES = {
    "russia": {
        "leader": "رئیس دولت فدرال",
        "science": "وزیر علم و نوآوری",
        "infrastructure": "وزیر زیرساخت",
    },
    "ussr": {
        "leader": "دبیرکل شورای عالی",
        "science": "رئیس کمیته علوم",
        "infrastructure": "رئیس کمیته صنعت و زیرساخت",
    },
}
ROLE_KEYS = {"رئیس": "leader", "علم": "science", "زیرساخت": "infrastructure"}


def _metric(label: str, value: int) -> str:
    return f"▫️ {label}: <b>{value:,}</b>"


@text_command(r"(?:داشبورد ملی|وضعیت ملی|کشور)")
async def national_dashboard(c: Ctx) -> None:
    state, positions, players = c.db.national_dashboard()
    political, _, _, _ = c.db.global_political_status()
    country = political["country"]
    is_ussr = country == "ussr"
    identity = "ساختار شورایی و برنامه‌ریزی سراسری" if is_ussr else "ساختار فدرال و توسعه رقابتی"
    labels = (
        ("توسعه صنعتی", "پیشرفت علمی", "زیرساخت ملی", "همبستگی اجتماعی")
        if is_ussr else
        ("توسعه اقتصادی", "نوآوری و علم", "زیرساخت فدرال", "اعتماد عمومی")
    )
    values = (state["development"], state["science"], state["infrastructure"], state["public_trust"])
    metrics = "\n".join(_metric(label, value) for label, value in zip(labels, values))
    message = (
        f"{head('🏛️', 'داشبورد ملی')}\n"
        f"🌍 کشور: <b>{COUNTRY_NAMES.get(country, COUNTRY_NAMES['russia'])}</b>\n"
        f"🧭 الگوی اداره: {identity}\n\n"
        f"{'🏗️ شاخص‌های برنامه ملی' if is_ussr else '📈 شاخص‌های ملی'}\n{metrics}"
        f"\n\n👥 شهروندان ثبت‌نام‌شده: <b>{players:,}</b>"
        f"\n🤝 مجموع مشارکت‌های ملی: <b>{state['total_contributions']:,}</b>"
    )
    names = ROLE_NAMES["ussr" if is_ussr else "russia"]
    message += "\n\n🎖️ <b>شورای اداره کشور</b>"
    for item in positions:
        role_name = names.get(item["position_key"], item["position_key"])
        holder = item["full_name"] or (f"@{item['username']}" if item["username"] else str(item["user_id"]))
        message += f"\n▫️ {role_name}: <b>{holder}</b> ({item['votes']} رأی)"
    for key, role_name in names.items():
        if not any(item["position_key"] == key for item in positions):
            message += f"\n▫️ {role_name}: <i>هنوز انتخاب نشده</i>"
    message += (
        "\n\n🗳️ برای نامزدی: <b>نامزدی ملی رئیس</b>، <b>نامزدی ملی علم</b> یا <b>نامزدی ملی زیرساخت</b>"
        "\nبرای رأی دادن: <b>رأی ملی علم 123456</b> (شناسه نامزد)"
        "\nبرای دیدن نامزدها: <b>نامزدهای ملی علم</b>"
        "\n\n🤝 برای مشارکت روزانه در توسعه کشور: <b>مشارکت ملی</b>"
    )
    await c.reply(message)


@text_command(r"(?:مشارکت ملی|کمک به توسعه کشور)")
async def national_contribution(c: Ctx) -> None:
    country, state = c.db.contribute_nationally(c.user.id, int(time.time()))
    detail = (
        "سهم تو در برنامه توسعه سراسری ثبت شد 🏭"
        if country == "ussr" else
        "سرمایه اجتماعی و توسعه فدرال یک گام جلو رفت 📈"
    )
    await c.reply(
        f"{head('🤝', 'مشارکت ملی ثبت شد')}\n{detail}\n"
        f"📊 مجموع مشارکت‌های ملی: <b>{state['total_contributions']:,}</b>\n"
        "⏳ مشارکت بعدی هر ۲۴ ساعت یک‌بار در دسترس است."
    )


@text_command(r"نامزدی ملی (رئیس|علم|زیرساخت)")
async def nominate_national(c: Ctx) -> None:
    role = ROLE_KEYS[c.match.group(1)]
    count = c.db.nominate_national(c.user.id, role, int(time.time()))
    await c.reply(
        f"{head('🎖️', 'نامزدی ثبت شد')}\n"
        f"نامزدی تو برای این مسئولیت ثبت شد. تعداد نامزدها: <b>{count}</b>\n"
        "شهروندان می‌توانند با دستور «نامزدهای ملی» و سپس «رأی ملی» از نامزد موردنظر حمایت کنند."
    )


@text_command(r"نامزدهای ملی (رئیس|علم|زیرساخت)")
async def list_national_candidates(c: Ctx) -> None:
    role = ROLE_KEYS[c.match.group(1)]
    political, _, _, _ = c.db.global_political_status()
    names = ROLE_NAMES["ussr" if political["country"] == "ussr" else "russia"]
    candidates = c.db.national_candidates(role)
    if not candidates:
        await c.reply("📭 هنوز نامزدی برای این مسئولیت ثبت نشده است.")
        return
    lines = []
    for item in candidates:
        display = item["full_name"] or (f"@{item['username']}" if item["username"] else str(item["user_id"]))
        lines.append(f"▫️ <b>{display}</b> — شناسه: <code>{item['user_id']}</code> — {item['votes']} رأی")
    await c.reply(
        f"{head('🗳️', 'نامزدهای ' + names[role])}\n"
        + "\n".join(lines)
        + "\nبرای رأی دادن بنویس: <b>رأی ملی "
        + c.match.group(1) + " شناسه‌نامزد</b>"
    )


@text_command(r"رأی ملی (رئیس|علم|زیرساخت) (\d+)")
async def vote_national(c: Ctx) -> None:
    role = ROLE_KEYS[c.match.group(1)]
    candidate_id = int(c.match.group(2))
    leader, votes = c.db.vote_national(c.user.id, role, candidate_id)
    await c.reply(
        f"{head('🗳️', 'رأی ملی ثبت شد')}\n"
        f"رأی تو برای نامزد موردنظر ثبت شد.\n"
        f"🏛️ مسئول فعلی این جایگاه: <b>{leader or 'هنوز تعیین نشده'}</b>\n"
        f"📊 تعداد رأی نامزد منتخب: <b>{votes}</b>"
    )


@text_command(r"پیشنهاد قانون (.+)")
async def propose_law(c: Ctx) -> None:
    law_id = c.db.propose_national_law(c.user.id, c.match.group(1), int(time.time()))
    await c.reply(
        f"{head('📜', 'پیشنهاد قانون ثبت شد')}\\n"
        f"شناسه قانون: <code>{law_id}</code>\\n"
        "مهلت رأی‌گیری ۲۴ ساعت است.\\n"
        f"برای حمایت: <b>رأی قانون موافق {law_id}</b>\\n"
        f"برای مخالفت: <b>رأی قانون مخالف {law_id}</b>"
    )


@text_command(r"رأی قانون (موافق|مخالف) (\\d+)")
async def vote_law(c: Ctx) -> None:
    vote = "yes" if c.match.group(1) == "موافق" else "no"
    yes, no = c.db.vote_national_law(c.user.id, int(c.match.group(2)), vote, int(time.time()))
    await c.reply(
        f"{head('🗳️', 'رأی قانون ثبت شد')}\\n"
        f"✅ موافق: <b>{yes}</b>\\n❌ مخالف: <b>{no}</b>\\n"
        "برای تغییر رأی، دوباره یکی از دو دستور را بفرست."
    )


@text_command(r"(?:قوانین ملی|وضعیت قوانین)")
async def list_laws(c: Ctx) -> None:
    laws = c.db.national_laws(int(time.time()))
    if not laws:
        await c.reply("📜 هنوز پیشنهادی برای قانون ثبت نشده است.")
        return
    status_names = {"open": "در حال رأی‌گیری", "passed": "تصویب‌شده", "rejected": "ردشده"}
    lines = []
    for law in laws:
        remaining = max(0, law["closes_at"] - int(time.time())) if law["status"] == "open" else 0
        author = law["full_name"] or (f"@{law['username']}" if law["username"] else str(law["proposed_by"]))
        lines.append(
            f"📜 <b>#{law['law_id']}</b> — {law['title']}\\n"
            f"وضعیت: {status_names[law['status']]} | موافق {law['yes_votes']} - مخالف {law['no_votes']}\\n"
            f"پیشنهاددهنده: {author}"
            + (f" | زمان باقی‌مانده: {remaining // 3600} ساعت" if law["status"] == "open" else "")
        )
    await c.reply(f"{head('📚', 'قوانین ملی')}\\n" + "\\n\\n".join(lines))


@text_command(r"گزارش وزارتخانه (.+)")
async def ministry_report(c: Ctx) -> None:
    report_id = c.db.submit_ministry_report(c.user.id, c.match.group(1), int(time.time()))
    await c.reply(f"📝 گزارش مسئولیت ملی ثبت شد. شناسه گزارش: <code>{report_id}</code>")


@text_command(r"(?:گزارش‌های ملی|گزارش وزارتخانه)")
async def list_ministry_reports(c: Ctx) -> None:
    reports = c.db.latest_ministry_reports()
    if not reports:
        await c.reply("📭 هنوز گزارشی از وزارتخانه‌ها ثبت نشده است.")
        return
    lines = []
    for report in reports:
        author = report["full_name"] or (f"@{report['username']}" if report["username"] else str(report["user_id"]))
        lines.append(
            f"📝 <b>#{report['report_id']}</b> — {author} ({report['role_key']})\\n"
            f"{report['body']}"
        )
    await c.reply(f"{head('🏛️', 'گزارش‌های وزارتخانه')}\\n" + "\\n\\n".join(lines))


@text_command(r"(?:پروژه‌های ملی|پروژه های ملی)")
async def list_national_projects(c: Ctx) -> None:
    projects = c.db.national_projects()
    lines = []
    for project in projects:
        status = "تکمیل‌شده ✅" if project["status"] == "completed" else "در حال اجرا 🏗️"
        lines.append(
            f"<b>#{project['project_id']} {project['title']}</b>\\n"
            f"{project['description']}\\n"
            f"پیشرفت: <b>{project['progress']}/{project['target']}</b> — {status}"
        )
    await c.reply(
        f"{head('🏗️', 'پروژه‌های ملی')}\\n"
        + "\\n\\n".join(lines)
        + "\\n\\nبرای مشارکت روزانه بنویس: <b>مشارکت پروژه 1</b>"
    )


@text_command(r"مشارکت پروژه (\\d+)")
async def contribute_project(c: Ctx) -> None:
    project, completed = c.db.contribute_to_project(
        c.user.id, int(c.match.group(1)), int(time.time())
    )
    result = "🎉 پروژه تکمیل شد و شاخص ملی آن ۱۰ واحد افزایش یافت!" if completed else "مشارکتت ثبت شد؛ یک گام به تکمیل پروژه نزدیک‌تر شدیم."
    await c.reply(
        f"{head('🤝', 'مشارکت در پروژه')}\\n"
        f"🏗️ {project['title']}\\n"
        f"📊 پیشرفت: <b>{project['progress']}/{project['target']}</b>\\n"
        f"{result}\\n⏳ برای هر پروژه، هر ۲۴ ساعت یک مشارکت."
    )
