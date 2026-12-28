"""Player-to-player goods market backed by transactional inventory escrow."""
import time

from router import Ctx, text_command
from ui import esc, head
from utils import fmt_num

GOODS = {"غلات": "grain", "فولاد": "steel", "انرژی": "energy", "الکترونیک": "electronics", "تجهیزات": "electronics"}
NAMES = {"grain": "غلات", "steel": "فولاد", "energy": "انرژی", "electronics": "تجهیزات الکترونیکی"}


@text_command(r"(?:بازار|بازار کالا)")
async def market(c: Ctx) -> None:
    listings = c.db.market_listings()
    inventory = c.db.market_inventory(c.user.id)
    economy, trades, active = c.db.market_economy_status()
    lines = [
        head("🏪", "بازار ملی کالا"),
        f"📦 آگهی فعال: {active} | معاملات انجام‌شده: {trades}",
        f"🏛 خزانه عمومی: {fmt_num(economy['treasury'])} 🪙 | مالیات معامله: {economy['tax_percent']}٪",
        "", "<b>موجودی تو</b>",
    ]
    lines.extend(f"▫️ {NAMES[key]}: {inventory.get(key, 0)}" for key in NAMES)
    lines.append("\n<b>آگهی‌های فعال</b>")
    if not listings:
        lines.append("هنوز آگهی فعالی وجود ندارد.")
    for item in listings:
        seller = item["full_name"] or (f"@{item['username']}" if item["username"] else str(item["seller_id"]))
        lines.append(f"#{item['listing_id']} — {NAMES[item['good_key']]} | {item['remaining']} واحد | هر واحد {fmt_num(item['unit_price'])} 🪙 | فروشنده: {esc(seller)}")
    lines.extend(["\nبرای تولید: <b>تولید کالا غلات 10</b>", "برای عرضه: <b>عرضه کالا غلات 5 قیمت 12</b>", "برای خرید: <b>خرید کالا 3 تعداد 2</b> | لغو: <b>لغو آگهی 3</b>"])
    await c.reply("\n".join(lines))


@text_command(r"تولید کالا (غلات|فولاد|انرژی|الکترونیک|تجهیزات) (\d+)")
async def produce(c: Ctx) -> None:
    key = GOODS[c.match.group(1)]
    quantity = int(c.match.group(2))
    cost, stock = c.db.produce_goods(c.user.id, key, quantity)
    await c.reply(f"{head('🏭', 'تولید کالا انجام شد')}\n📦 {NAMES[key]}: {quantity} واحد\n💵 هزینه تولید: {fmt_num(cost)} 🪙\n📊 موجودی جدید: {stock} واحد")


@text_command(r"عرضه کالا (غلات|فولاد|انرژی|الکترونیک|تجهیزات) (\d+) قیمت (\d+)")
async def list_good(c: Ctx) -> None:
    key = GOODS[c.match.group(1)]
    listing_id = c.db.create_market_listing(c.user.id, key, int(c.match.group(2)), int(c.match.group(3)), int(time.time()))
    await c.reply(f"📣 آگهی فروش #{listing_id} ثبت شد؛ کالا تا زمان خرید در امانت بازار می‌ماند.")


@text_command(r"خرید کالا (\d+) تعداد (\d+)")
async def buy_good(c: Ctx) -> None:
    key, quantity, total, tax, received, remaining = c.db.buy_market_listing(c.user.id, int(c.match.group(1)), int(c.match.group(2)), int(time.time()))
    await c.reply(f"{head('🛒', 'خرید موفق')}\n📦 {NAMES[key]}: {quantity} واحد\n💰 پرداخت: {fmt_num(total)} 🪙 (مالیات {fmt_num(tax)})\n📊 موجودی آگهی: {remaining} واحد")


@text_command(r"لغو آگهی (\d+)")
async def cancel(c: Ctx) -> None:
    key, quantity = c.db.cancel_market_listing(c.user.id, int(c.match.group(1)))
    await c.reply(f"↩️ آگهی لغو شد؛ {quantity} واحد {NAMES[key]} به انبارت برگشت.")
