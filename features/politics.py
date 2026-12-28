"""مسیر سیاسی گروه: گذار روسیه به اتحاد شوروی و امکان بازگشت در همه‌پرسی بعدی."""
import time

from router import Ctx, text_command
from ui import head

MOVEMENT_REQUIRED = 5
REFERENDUM_SECONDS = 24 * 60 * 60


def _country(country: str) -> str:
    return "اتحاد جماهیر شوروی 🚩" if country == "ussr" else "فدراسیون روسیه 🇷🇺"


def _target(country: str) -> str:
    return "بازگشت به فدراسیون روسیه" if country == "ussr" else "تشکیل دوباره‌ی اتحاد شوروی"


@text_command(r"(?:وضعیت سیاسی|مسیر سیاسی|کشور ما)")
async def political_status(c: Ctx) -> None:
    state, change, stay, members = c.db.political_status(c.chat.id)
    country = state["country"]
    text = (
        f"{head('🏛️', 'وضعیت سیاسی گروه')}\n"
        f"کشور فعلی: <b>{_country(country)}</b>\n"
        f"مشارکت‌های جنبش: <b>{state['movement_points']}/{MOVEMENT_REQUIRED}</b>\n"
        f"اعضای ثبت‌شده: <b>{members}</b>\n"
    )
    if state["referendum_closes_at"] > int(time.time()):
        remaining = state["referendum_closes_at"] - int(time.time())
        text += (
            "\n🗳️ <b>همه‌پرسی فعال است</b>\n"
            f"تغییر وضعیت: <b>{change}</b> رأی\n"
            f"حفظ وضعیت فعلی: <b>{stay}</b> رأی\n"
            f"زمان باقی‌مانده: <b>{remaining // 3600} ساعت</b>\n"
            f"برای تغییر: <b>رأی تغییر</b> | برای حفظ: <b>رأی حفظ</b>"
        )
    elif state["referendum_closes_at"] != 0:
        text += "\n⏳ مهلت رأی‌گیری تمام شده است. برای اعلام نتیجه بنویس: <b>نتیجه همه‌پرسی</b>"
    else:
        text += f"\nهدف مسیر بعدی: <b>{_target(country)}</b>\n"
        text += "برای مشارکت بنویس: <b>جنبش سیاسی</b>"
    await c.reply(text)


@text_command(r"(?:جنبش سیاسی|مشارکت سیاسی)")
async def contribute(c: Ctx) -> None:
    points = c.db.contribute_political_movement(c.chat.id, c.user.id, int(time.time()))
    remaining = max(0, MOVEMENT_REQUIRED - points)
    message = (
        f"✊ مشارکتت ثبت شد!\n"
        f"پیشرفت جنبش: <b>{points}/{MOVEMENT_REQUIRED}</b>"
    )
    if remaining:
        message += f"\nبرای آغاز همه‌پرسی هنوز <b>{remaining}</b> مشارکت دیگه لازمه."
    else:
        message += "\nحالا یکی از اعضا می‌تونه بنویسه: <b>آغاز همه‌پرسی</b>"
    await c.reply(message)


@text_command(r"(?:آغاز همه‌پرسی|شروع همه‌پرسی)")
async def start_referendum(c: Ctx) -> None:
    closes_at, country = c.db.start_political_referendum(c.chat.id, int(time.time()), MOVEMENT_REQUIRED, REFERENDUM_SECONDS)
    target = _target(country)
    await c.reply(
        f"{head('🗳️', 'همه‌پرسی سراسری گروه آغاز شد')}\n"
        f"موضوع: <b>{target}</b>\n"
        "برای موافقت بنویس: <b>رأی تغییر</b>\n"
        "برای مخالفت بنویس: <b>رأی حفظ</b>\n"
        "هر عضو فقط یک رأی دارد و می‌تواند تا پایان مهلت رأی خود را تغییر دهد.\n"
        "مهلت رأی‌گیری: <b>۲۴ ساعت</b>"
    )


@text_command(r"(?:رأی تغییر|رای تغییر)")
async def vote_change(c: Ctx) -> None:
    change, stay, country = c.db.cast_political_vote(c.chat.id, c.user.id, "change", int(time.time()))
    await c.reply(f"✅ رأی موافق تغییر ثبت شد.\nتغییر: <b>{change}</b> | حفظ: <b>{stay}</b>")


@text_command(r"(?:رأی حفظ|رای حفظ)")
async def vote_stay(c: Ctx) -> None:
    change, stay, country = c.db.cast_political_vote(c.chat.id, c.user.id, "stay", int(time.time()))
    await c.reply(f"✅ رأی به حفظ وضعیت فعلی ثبت شد.\nتغییر: <b>{change}</b> | حفظ: <b>{stay}</b>")


@text_command(r"(?:نتیجه همه‌پرسی|نتیجه همه پرسی)")
async def referendum_result(c: Ctx) -> None:
    country, change, stay, quorum, passed = c.db.finalize_political_referendum(c.chat.id, int(time.time()))
    if passed:
        await c.reply(
            f"{head('🎉', 'نتیجه همه‌پرسی اعلام شد')}\n"
            f"با رأی {change} در برابر {stay} و عبور از حدنصاب {quorum} نفر، تغییر تصویب شد.\n"
            f"کشور گروه اکنون: <b>{_country(country)}</b>"
        )
    else:
        await c.reply(
            f"{head('📜', 'نتیجه همه‌پرسی اعلام شد')}\n"
            f"تغییر تصویب نشد (تغییر: {change}، حفظ: {stay}، حدنصاب: {quorum}).\n"
            f"کشور گروه همچنان: <b>{_country(country)}</b>"
        )
