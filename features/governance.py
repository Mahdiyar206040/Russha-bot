"""Government and shared-citizenship systems for the federation and USSR."""
import time

from errors import GameError
from router import Ctx, text_command
from ui import head

OFFICE_NAMES = {"president": "رئیس‌جمهور", "secretary_general": "دبیرکل حزب کمونیست"}
PORTFOLIOS = {
    "اقتصاد": "economy", "صنعت": "industry", "علوم": "science",
    "زیرساخت": "infrastructure", "خارجه": "foreign",
    "کشور": "interior", "کشاورزی": "agriculture",
}


def _person(row):
    return row["full_name"] or (f"@{row['username']}" if row["username"] else str(row["user_id"]))


@text_command(r"حزب جدید (.{3,32}) \| (.{8,240})")
async def create_party(c: Ctx):
    party_id = c.db.create_national_party(c.user.id, c.match.group(1), c.match.group(2), int(time.time()))
    await c.reply(f"{head('🏛️','حزب فدرال تأسیس شد')}\nشناسه حزب: <code>{party_id}</code>\nبنیان‌گذار به‌طور خودکار عضو حزب شد.")


@text_command(r"(?:احزاب|فهرست احزاب)")
async def list_parties(c: Ctx):
    political, _, _, _ = c.db.global_political_status()
    parties = c.db.national_parties()
    if political["country"] == "ussr":
        await c.reply(f"{head('🚩','ساختار حزبی شوروی')}\nتنها حزب مجاز: حزب کمونیست. برای عضویت بنویس: <b>عضویت حزب کمونیست</b>")
        return
    if not parties:
        await c.reply("هنوز حزبی تأسیس نشده است. قالب: حزب جدید نام حزب | برنامه حزب")
        return
    lines = [f"▫️ <b>#{p['party_id']} {p['name']}</b> — {p['members']} عضو\n{p['platform']}" for p in parties]
    await c.reply(f"{head('🏛️','احزاب فدراسیون')}\n" + "\n\n".join(lines))


@text_command(r"عضویت حزب (\d+)")
async def join_party(c: Ctx):
    name = c.db.join_national_party(c.user.id, int(c.match.group(1)), int(time.time()))
    await c.reply(f"عضویتت در «{name}» ثبت شد.")


@text_command(r"عضویت حزب کمونیست")
async def join_communist_party(c: Ctx):
    political, _, _, _ = c.db.global_political_status()
    if political["country"] != "ussr":
        raise GameError("عضویت حزب کمونیست فقط در نظام شوروی فعال است.")
    name = c.db.join_national_party(c.user.id, 1, int(time.time()))
    await c.reply(f"عضویتت در {name} ثبت شد. اکنون می‌توانی در انتخابات حزبی شرکت کنی.")


@text_command(r"ترک حزب")
async def leave_party(c: Ctx):
    c.db.leave_national_party(c.user.id)
    await c.reply("از حزب خارج شدی.")


@text_command(r"(?:شرایط نامزدی|شرایط کاندیداتوری)")
async def candidacy_requirements(c: Ctx):
    status = c.db.government_candidacy_status(c.user.id, int(time.time()))
    political, _, _, _ = c.db.global_political_status()
    office = "دبیرکل حزب کمونیست" if political["country"] == "ussr" else "رئیس‌جمهور"
    checks = [
        ("سابقه شهروندی", f"{status['account_days']}/7 روز", status["account_days"] >= 7),
        ("شهرت", f"{status['reputation']}/30", status["reputation"] >= 30),
        ("فعالیت ملی", f"{status['activity_count']}/5", status["activity_count"] >= 5),
        ("عضویت حزبی", status["party_name"] or "نداری", status["party_name"] is not None),
    ]
    lines = [f"{'✅' if ok else '❌'} {label}: <b>{value}</b>" for label, value, ok in checks]
    message = f"{head('📋','شرایط نامزدی '+office)}\n" + "\n".join(lines)
    if status["eligible"]:
        message += "\n\n✅ شرایط اولیه نامزدی را داری."
    else:
        message += "\n\nبرای ثبت نامزدی باید موارد ناقص را تکمیل کنی."
        if political["country"] == "ussr" and status["party_name"] != "حزب کمونیست":
            message += "\nدر شوروی عضویت حزب کمونیست الزامی است."
        elif political["country"] == "russia" and status["party_name"] is None:
            message += "\nدر فدراسیون باید عضو یکی از احزاب فدرال باشی."
    await c.reply(message)


@text_command(r"نامزدی کمیته مرکزی (.+)")
async def nominate_committee(c: Ctx):
    c.db.nominate_central_committee(c.user.id,c.match.group(1),int(time.time()))
    await c.reply("نامزدی تو برای عضویت در کمیته مرکزی حزب کمونیست ثبت شد.")


@text_command(r"آغاز انتخابات کمیته مرکزی")
async def start_committee_election(c: Ctx):
    closes,size=c.db.start_central_committee_election(c.user.id,int(time.time()))
    await c.reply(f"{head('🏛️','انتخابات کمیته مرکزی آغاز شد')}\nرأی‌دهندگان واجد شرایط: {size}\nمهلت: ۴۸ ساعت\nبرای رأی: «رأی کمیته شناسه»")


@text_command(r"رأی کمیته (\d+)")
async def vote_committee(c: Ctx):
    rows=c.db.vote_central_committee(c.user.id,int(c.match.group(1)),int(time.time()))
    lines=[f"▫️ {_person(row)}: {row['votes']} رأی" for row in rows]
    await c.reply(f"{head('🗳️','رأی کمیته مرکزی ثبت شد')}\n" + ("\n".join(lines) if lines else "هنوز رأیی ثبت نشده است."))


@text_command(r"نتیجه انتخابات کمیته مرکزی")
async def committee_result(c: Ctx):
    result=c.db.resolve_central_committee_election(int(time.time()))
    if result is None:
        await c.reply("انتخابات کمیته مرکزی فعالی وجود ندارد.")
    elif result["open"]:
        remaining=max(0,result["closes_at"]-int(time.time()))
        await c.reply(f"انتخابات کمیته مرکزی در جریان است؛ {remaining//3600} ساعت باقی مانده.")
    else:
        await c.reply(f"نتیجه نهایی: {result['elected']} عضو انتخاب شدند. مشارکت: {result['votes']}؛ حدنصاب: {result['quorum']}. اکنون کمیته مرکزی می‌تواند در انتخابات دبیرکل رأی دهد.")


@text_command(r"(?:کمیته مرکزی|وضعیت کمیته مرکزی)")
async def committee_status(c: Ctx):
    state,members,candidates=c.db.central_committee_status()
    lines=[f"▫️ {_person(row)} — {row['votes']} رأی" for row in members]
    text=f"{head('🏛️','کمیته مرکزی حزب کمونیست')}\nاعضای منتخب:\n" + ("\n".join(lines) if lines else "هنوز کمیته‌ای انتخاب نشده است.")
    if state["closes_at"]>int(time.time()):
        text+=f"\n\nانتخابات در جریان است؛ پایان: {state['closes_at']}"
    if candidates:
        text+="\n\nنامزدهای در انتظار: "+ "، ".join(str(x["user_id"]) for x in candidates)
    await c.reply(text)


@text_command(r"شرایط رأی(?:دهی| دادن)")
async def voting_requirements(c: Ctx):
    ok,reason=c.db.voter_eligibility_status(c.user.id,int(time.time()))
    lines=["• حداقل ۳ روز سابقه شهروندی","• حداقل ۵ امتیاز شهرت","• حداقل ۲ مشارکت ملی"]
    political,_,_,_=c.db.global_political_status()
    if political["country"]=="ussr":
        lines.append("• عضویت فعال در حزب کمونیست")
    await c.reply(f"{head('🗳️','شرایط رأی‌دهی')}\n" + "\n".join(lines) + ("\n\n✅ واجد شرایط رأی دادن هستی." if ok else "\n\n❌ "+reason))


@text_command(r"(?:نامزدی ریاست جمهوری|نامزدی دبیرکل) (.+)")
async def nominate_leader(c: Ctx):
    office = c.db.nominate_government_leader(c.user.id, c.match.group(1), int(time.time()))
    await c.reply(f"{head('🗳️','نامزدی ثبت شد')}\nنامزدی تو برای سمت {OFFICE_NAMES[office]} ثبت شد.\nبرنامه انتخاباتی: {c.match.group(1)}")


@text_command(r"(?:نامزدهای رهبری|نامزدهای انتخابات)")
async def leadership_candidates(c: Ctx):
    political, _, _, _ = c.db.global_political_status()
    office = "secretary_general" if political["country"] == "ussr" else "president"
    with c.db.lock:
        rows = c.db.conn.execute(
            """SELECT c.user_id,c.manifesto,p.full_name,p.username,COUNT(v.voter_id) AS votes
               FROM world_leadership_candidates c JOIN players p ON p.user_id=c.user_id
               LEFT JOIN world_leadership_votes v ON v.office_key=c.office_key AND v.candidate_id=c.user_id
               WHERE c.office_key=? GROUP BY c.user_id,c.manifesto,p.full_name,p.username
               ORDER BY votes DESC,c.nominated_at""", (office,)
        ).fetchall()
    if not rows:
        await c.reply("هنوز نامزدی ثبت نشده است.")
        return
    lines = [f"▫️ <b>{_person(r)}</b> — شناسه <code>{r['user_id']}</code> — {r['votes']} رأی\n{r['manifesto']}" for r in rows]
    await c.reply(f"{head('🗳️','نامزدهای '+OFFICE_NAMES[office])}\n" + "\n\n".join(lines))


@text_command(r"آغاز انتخابات")
async def start_election(c: Ctx):
    office, closes = c.db.start_government_election(int(time.time()))
    await c.reply(f"{head('🗳️','انتخابات آغاز شد')}\nسمت: {OFFICE_NAMES[office]}\nمهلت رأی‌گیری: ۴۸ ساعت\nبرای رأی: <b>رأی رهبر شناسه</b>")


@text_command(r"رأی رهبر (\d+)")
async def vote_leader(c: Ctx):
    counts = c.db.vote_government_leader(c.user.id, int(c.match.group(1)), int(time.time()))
    lines = [f"▫️ {r['full_name'] or r['username'] or r['candidate_id']}: {r['votes']} رأی" for r in counts]
    await c.reply(f"{head('🗳️','رأی ثبت شد')}\n" + ("\n".join(lines) if lines else "هنوز رأیی ثبت نشده است.") + "\nرأی تو تا پایان انتخابات قابل تغییر است.")


@text_command(r"وضعیت انتخابات")
async def election_status(c: Ctx):
    result, counts = c.db.government_election_results(int(time.time()))
    if result is None:
        await c.reply("اکنون انتخابات رهبری فعالی وجود ندارد.")
    elif result["open"]:
        remaining = max(0, result["closes_at"] - int(time.time()))
        await c.reply(f"انتخابات {OFFICE_NAMES[result['office']]} در جریان است؛ زمان باقی‌مانده: {remaining // 3600} ساعت و {(remaining % 3600) // 60} دقیقه.")
    else:
        await c.reply(
            (f"انتخابات پایان یافت؛ برنده با {result['votes']} رأی انتخاب شد." if result["winner_id"]
             else f"انتخابات به حدنصاب نرسید یا رأی معتبری نداشت. آرای ثبت‌شده: {result['votes']}؛ حدنصاب: {result['quorum']}. نامزدی دوباره لازم است.")
        )


@text_command(r"انتصاب وزیر (اقتصاد|صنعت|علوم|زیرساخت|خارجه|کشور|کشاورزی) (\d+)")
async def appoint_minister(c: Ctx):
    title = c.db.appoint_cabinet_member(c.user.id, PORTFOLIOS[c.match.group(1)], int(c.match.group(2)), int(time.time()))
    await c.reply(f"انتصاب انجام شد: {title}.")


@text_command(r"وضعیت حکومت")
async def government_status(c: Ctx):
    state, leader, cabinet, country = c.db.government_status(int(time.time()))
    office = "دبیرکل" if country == "ussr" else "رئیس‌جمهور"
    leader_text = _person(leader) if leader else "هنوز انتخاب نشده"
    msg = f"{head('🏛️','دولت مشترک کشور')}\nرهبر: <b>{office} — {leader_text}</b>"
    if state["leader_id"]:
        remaining = max(0, state["term_ends_at"] - int(time.time()))
        msg += f"\nزمان باقی‌مانده از دوره: {remaining // 86400} روز و {(remaining % 86400) // 3600} ساعت"
    msg += "\n\n<b>کابینه</b>"
    for item in cabinet:
        msg += f"\n▫️ {c.db.GOVERNMENT_PORTFOLIOS[item['portfolio']]}: {_person(item)}"
    if not cabinet:
        msg += "\nهنوز کابینه تشکیل نشده است."
    msg += "\n\nهمه بازیکنان شهروند یک کشور مشترک‌اند؛ دارایی شخصی از خزانه ملی جداست."
    await c.reply(msg)


@text_command(r"استیضاح رهبر")
async def start_recall(c: Ctx):
    target, closes = c.db.start_leader_recall(c.user.id, int(time.time()))
    await c.reply(f"{head('⚖️','رأی استیضاح آغاز شد')}\nرهبر مورد استیضاح: <code>{target}</code>\nمهلت رأی‌گیری ۲۴ ساعت است.\nرأی: <b>رأی استیضاح موافق</b> یا <b>رأی استیضاح مخالف</b>")


@text_command(r"رأی استیضاح (موافق|مخالف)")
async def vote_recall(c: Ctx):
    vote = "yes" if c.match.group(1) == "موافق" else "no"
    yes, no = c.db.vote_leader_recall(c.user.id, vote, int(time.time()))
    await c.reply(f"رأی ثبت شد. موافق: <b>{yes}</b> | مخالف: <b>{no}</b>")


@text_command(r"نتیجه استیضاح")
async def recall_result(c: Ctx):
    result = c.db.resolve_leader_recall(int(time.time()))
    if result is None:
        await c.reply("رأی استیضاحی برای بررسی وجود ندارد.")
    elif result["open"]:
        await c.reply("رأی استیضاح هنوز باز است.")
    else:
        await c.reply(f"نتیجه: {'استیضاح تصویب شد و دولت پایان یافت.' if result['passed'] else 'استیضاح تصویب نشد.'}\nموافق {result['yes']}، مخالف {result['no']}، حدنصاب {result['quorum']}.")


@text_command(r"تاریخچه حکومت")
async def government_history(c: Ctx):
    history = c.db.government_history()
    if not history:
        await c.reply("هنوز دوره حکومتی ثبت نشده است.")
        return
    lines = [f"▫️ {_person(row)} — {row['country']} — شروع: {row['started_at']} — پایان: {row['ended_at'] or 'در حال خدمت'} — {row['end_reason'] or 'فعال'}" for row in history]
    await c.reply(f"{head('📚','تاریخچه حکومت‌ها')}\n" + "\n".join(lines))
