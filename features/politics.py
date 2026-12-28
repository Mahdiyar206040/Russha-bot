"""Global political transition: every registered player shares one country and referendum."""
import logging
import time

from router import Ctx, text_command
from ui import head
from profile import apply_bot_identity

log = logging.getLogger(__name__)
MOVEMENT_REQUIRED = 5
REFERENDUM_SECONDS = 24 * 60 * 60


def _country(country: str) -> str:
    return "اتحاد جماهیر شوروی 🚩" if country == "ussr" else "فدراسیون روسیه 🇷🇺"


def _target(country: str) -> str:
    return "بازگشت به فدراسیون روسیه" if country == "ussr" else "تشکیل اتحاد جماهیر شوروی"


@text_command(r"(?:وضعیت سیاسی|مسیر سیاسی|کشور ما)")
async def political_status(c: Ctx) -> None:
    state, change, stay, players = c.db.global_political_status()
    country = state["country"]
    message = (
        f"{head('🌍', 'وضعیت سیاسی سراسری')}\n"
        f"کشور فعلی همه بازیکنان: <b>{_country(country)}</b>\n"
        f"✊ مشارکت‌های جنبش: <b>{state['movement_points']}/{MOVEMENT_REQUIRED}</b>\n"
        f"👥 بازیکنان ثبت‌نام‌شده: <b>{players}</b>\n"
    )
    if state["referendum_closes_at"] > int(time.time()):
        remaining = state["referendum_closes_at"] - int(time.time())
        message += (
            "\n🗳️ <b>همه‌پرسی سراسری فعال است</b>\n"
            f"🔄 تغییر وضعیت: <b>{change}</b> رأی\n"
            f"🛡️ حفظ وضعیت فعلی: <b>{stay}</b> رأی\n"
            f"⏱ زمان باقی‌مانده: <b>{remaining // 3600} ساعت</b>\n"
            "برای تغییر: <b>رأی تغییر</b> | برای حفظ: <b>رأی حفظ</b>"
        )
    elif state["referendum_closes_at"] != 0:
        message += "\n⏳ مهلت رأی‌گیری تمام شده است. بنویس: <b>نتیجه همه‌پرسی</b>"
    else:
        message += f"\nهدف مسیر بعدی: <b>{_target(country)}</b>\nبرای مشارکت بنویس: <b>جنبش سیاسی</b>"
    await c.reply(message)


@text_command(r"(?:جنبش سیاسی|مشارکت سیاسی)")
async def contribute(c: Ctx) -> None:
    points = c.db.contribute_global_movement(c.user.id, int(time.time()))
    remaining = max(0, MOVEMENT_REQUIRED - points)
    message = f"🎉 مشارکت سراسری ثبت شد!\n📊 پیشرفت جنبش: <b>{points}/{MOVEMENT_REQUIRED}</b>"
    if remaining:
        message += f"\n⏳ برای آغاز همه‌پرسی هنوز <b>{remaining}</b> مشارکت دیگه لازمه."
    else:
        message += "\n🚀 اکنون هر بازیکنی می‌تونه بنویسه: <b>آغاز همه‌پرسی</b>"
    await c.reply(message)


@text_command(r"(?:آغاز همه‌پرسی|شروع همه‌پرسی)")
async def start_referendum(c: Ctx) -> None:
    _, country, electorate = c.db.start_global_political_referendum(
        int(time.time()), MOVEMENT_REQUIRED, REFERENDUM_SECONDS
    )
    await c.reply(
        f"{head('🗳️', 'همه‌پرسی سراسری آغاز شد')}\n"
        f"موضوع: <b>{_target(country)}</b>\n"
        f"فهرست رأی‌دهندگان هنگام شروع ثابت شد: <b>{electorate}</b> بازیکن\n"
        "✅ برای موافقت بنویس: <b>رأی تغییر</b>\n"
        "🛡️ برای مخالفت بنویس: <b>رأی حفظ</b>\n"
        "📌 هر بازیکن فقط یک رأی دارد و تا پایان مهلت می‌تواند رأی خود را تغییر دهد.\n"
        "⏱ مهلت رأی‌گیری: <b>۲۴ ساعت</b>"
    )


@text_command(r"(?:رأی تغییر|رای تغییر)")
async def vote_change(c: Ctx) -> None:
    change, stay, _ = c.db.cast_global_political_vote(c.user.id, "change", int(time.time()))
    await c.reply(f"🗳️ رأی موافق تغییر سراسری ثبت شد.\nتغییر: <b>{change}</b> | حفظ: <b>{stay}</b>")


@text_command(r"(?:رأی حفظ|رای حفظ)")
async def vote_stay(c: Ctx) -> None:
    change, stay, _ = c.db.cast_global_political_vote(c.user.id, "stay", int(time.time()))
    await c.reply(f"🗳️ رأی به حفظ وضعیت سراسری ثبت شد.\nتغییر: <b>{change}</b> | حفظ: <b>{stay}</b>")


@text_command(r"(?:نتیجه همه‌پرسی|نتیجه همه پرسی)")
async def referendum_result(c: Ctx) -> None:
    _, country, change, stay, quorum, passed, eligible = c.db.finalize_global_political_referendum(int(time.time()))
    if passed:
        try:
            await apply_bot_identity(c.context.bot, country)
            profile_note = "\n<em>نام و پرچم پروفایل ربات نیز به‌روزرسانی شد.</em>"
        except Exception:
            log.exception("Political state changed, but Telegram bot identity sync failed")
            profile_note = "\n⚠️ وضعیت بازی تغییر کرد، اما همگام‌سازی پروفایل تلگرام ناموفق بود و در راه‌اندازی بعدی دوباره تلاش می‌شود."
        await c.reply(
            f"{head('🌍', 'نتیجه همه‌پرسی سراسری')}\n"
            f"با رأی {change} در برابر {stay} و حدنصاب {quorum} از {eligible} بازیکن، تغییر تصویب شد.\n"
            f"وضعیت مشترک همه بازیکنان اکنون: <b>{_country(country)}</b>{profile_note}"
        )
    else:
        await c.reply(
            f"{head('📜', 'نتیجه همه‌پرسی سراسری')}\n"
            f"تغییر تصویب نشد (تغییر: {change}، حفظ: {stay}، حدنصاب: {quorum} از {eligible}).\n"
            f"وضعیت همه بازیکنان همچنان: <b>{_country(country)}</b>"
        )
