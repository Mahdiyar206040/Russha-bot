import time

from router import Ctx, text_command
from ui import esc, head


MISSION_NAMES = {
    "publish": "انتشار مطلب",
    "react": "تأیید مطالب",
    "project": "مشارکت پروژه",
}


@text_command(r"(?:روزنامه ملی|روزنامه|مطالب ملی)")
async def newspaper(c: Ctx) -> None:
    posts = c.db.latest_media_posts(8)
    if not posts:
        await c.reply(f"{head('📰', 'روزنامه ملی')}\\n\\nهنوز مطلبی منتشر نشده است.\\nبرای انتشار: <b>انتشار مطلب عنوان | متن مطلب</b>")
        return
    lines = []
    for post in posts:
        author = post["full_name"] or (f"@{post['username']}" if post["username"] else str(post["user_id"]))
        lines.append(
            f"📰 <b>#{post['post_id']} — {esc(post['title'])}</b>\\n"
            f"{esc(post['body'])}\\n"
            f"✍️ {esc(author)} | 👏 {post['applause']} تأیید\\n"
            f"برای تأیید: <b>تأیید مطلب {post['post_id']}</b>"
        )
    await c.reply(f"{head('📰', 'روزنامه ملی')}\\n\\n" + "\\n\\n".join(lines))


@text_command(r"انتشار مطلب (.{5,80}) \\| (.{20,700})")
async def publish(c: Ctx) -> None:
    post_id = c.db.publish_media(c.user.id, c.match.group(1), c.match.group(2), int(time.time()))
    await c.reply(
        f"{head('📝', 'مطلب منتشر شد')}\\n"
        f"شناسه مطلب: <b>#{post_id}</b>\\n"
        "۲ امتیاز شهرت دریافت کردی. مطلبت در روزنامه ملی نمایش داده می‌شود."
    )


@text_command(r"تأیید مطلب (\\d+)")
async def react(c: Ctx) -> None:
    applause = c.db.react_to_media(c.user.id, int(c.match.group(1)), int(time.time()))
    await c.reply(f"👏 تأییدت ثبت شد. این مطلب اکنون <b>{applause}</b> تأیید دارد.")


@text_command(r"(?:شهرت من|پروفایل شهروندی)")
async def reputation(c: Ctx) -> None:
    profile = c.db.citizen_profile(c.user.id)
    name = profile["full_name"] or (f"@{profile['username']}" if profile["username"] else str(c.user.id))
    await c.reply(
        f"{head('🎖️', 'پروفایل شهروندی')}\\n"
        f"👤 {esc(name)}\\n"
        f"⭐ شهرت: <b>{profile['reputation']}</b>\\n"
        f"📰 مطالب منتشرشده: <b>{profile['posts']}</b>"
    )


@text_command(r"(?:مأموریت‌های روزانه|ماموریت‌های روزانه|ماموریت روزانه)")
async def missions(c: Ctx) -> None:
    items = c.db.daily_missions(c.user.id, int(time.time()))
    lines = []
    for item in items:
        status = "🎁 پاداش دریافت شده" if item["claimed"] else (
            "✅ آماده دریافت" if item["progress"] >= item["target"] else "⏳ در حال انجام"
        )
        lines.append(
            f"<b>{esc(item['title'])}</b>\\n"
            f"پیشرفت: {item['progress']}/{item['target']} | پاداش: {item['reward']} 🪙\\n"
            f"{status}"
        )
    lines.append("برای دریافت پاداش: <b>دریافت مأموریت انتشار</b>، <b>دریافت مأموریت تأیید</b> یا <b>دریافت مأموریت پروژه</b>")
    await c.reply(f"{head('🎯', 'مأموریت‌های روزانه')}\\n\\n" + "\\n\\n".join(lines))


@text_command(r"دریافت مأموریت (انتشار|تأیید|پروژه)")
async def claim_mission(c: Ctx) -> None:
    key = {"انتشار": "publish", "تأیید": "react", "پروژه": "project"}[c.match.group(1)]
    reward, balance = c.db.claim_daily_mission(c.user.id, key, int(time.time()))
    await c.reply(
        f"🎉 مأموریت «{MISSION_NAMES[key]}» تکمیل شد!\\n"
        f"پاداش: <b>{reward}</b> 🪙\\n"
        f"موجودی کیف پول: <b>{balance}</b> 🪙"
    )
