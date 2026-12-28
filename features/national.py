"""National dashboard and civic participation shared by all players."""
import time

from router import Ctx, text_command
from ui import head

COUNTRY_NAMES = {
    "russia": "فدراسیون روسیه 🇷🇺",
    "ussr": "اتحاد جماهیر شوروی 🚩",
}


def _metric(label: str, value: int) -> str:
    return f"▫️ {label}: <b>{value:,}</b>"


@text_command(r"(?:داشبورد ملی|وضعیت ملی|کشور)")
async def national_dashboard(c: Ctx) -> None:
    state, positions, players = c.db.national_dashboard()
    political, _, _, _ = c.db.global_political_status()
    country = political["country"]
    if country == "ussr":
        identity = "ساختار شورایی و برنامه‌ریزی سراسری"
        metrics = (
            _metric("توسعه صنعتی", state["development"]),
            _metric("پیشرفت علمی", state["science"]),
            _metric("زیرساخت ملی", state["infrastructure"]),
            _metric("همبستگی اجتماعی", state["public_trust"]),
        )
    else:
        identity = "ساختار فدرال و توسعه رقابتی"
        metrics = (
            _metric("توسعه اقتصادی", state["development"]),
            _metric("نوآوری و علم", state["science"]),
            _metric("زیرساخت فدرال", state["infrastructure"]),
            _metric("اعتماد عمومی", state["public_trust"]),
        )
    message = (
        f"{head('🏛️', 'داشبورد ملی')}
"
        f"🌍 کشور: <b>{COUNTRY_NAMES.get(country, COUNTRY_NAMES['russia'])}</b>
"
        f"🧭 الگوی اداره: {identity}

"
        f"{'📈 شاخص‌های ملی' if country == 'russia' else '🏗️ شاخص‌های برنامه ملی'}
"
        + "\n".join(metrics)
        + f"\n\n👥 شهروندان ثبت‌نام‌شده: <b>{players:,}</b>"
        + f"\n🤝 مجموع مشارکت‌های ملی: <b>{state['total_contributions']:,}</b>"
    )
    if positions:
        message += "\n\n🎖️ <b>مسئولیت‌های ملی</b>"
        for item in positions:
            holder = item["full_name"] or item["username"] or str(item["user_id"])
            message += f"\n▫️ {item['position_key']}: <b>{holder}</b>"
    else:
        message += "\n\n🎖️ مسئولیت‌های ملی هنوز تعیین نشده‌اند."
    message += "\n\nبرای کمک به پیشرفت کشور بنویس: <b>مشارکت ملی</b>"
    await c.reply(message)


@text_command(r"(?:مشارکت ملی|کمک به توسعه کشور)")
async def national_contribution(c: Ctx) -> None:
    country, state = c.db.contribute_nationally(c.user.id, int(time.time()))
    if country == "ussr":
        detail = "سهم تو در برنامه توسعه سراسری ثبت شد 🏭"
    else:
        detail = "سرمایه اجتماعی و توسعه فدرال یک گام جلو رفت 📈"
    await c.reply(
        f"{head('🤝', 'مشارکت ملی ثبت شد')}
"
        f"{detail}
"
        f"📊 مجموع مشارکت‌های ملی: <b>{state['total_contributions']:,}</b>
"
        "⏳ مشارکت بعدی هر ۲۴ ساعت یک‌بار در دسترس است."
    )
