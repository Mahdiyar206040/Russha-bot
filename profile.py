"""Keep the Telegram bot identity in sync with the global in-game country."""
import logging
from io import BytesIO

import httpx
from PIL import Image, ImageDraw
from telegram import InputProfilePhotoStatic

log = logging.getLogger(__name__)

IDENTITIES = {
    "russia": {
        "name": "Russia Bot",
        "description": "Russia Bot | ربات اقتصادی و اجتماعی فدراسیون روسیه.",
        "short_description": "Russia Bot 🇷🇺 | جهان اقتصادی و اجتماعی روسیه",
        "flag_url": "https://thumb.wikimedia.org/wikipedia/commons/thumb/f/f3/Flag_of_Russia.svg/960px-Flag_of_Russia.svg.png",
        "background": "#eeeeee",
    },
    "ussr": {
        "name": "USSR Bot",
        "description": "USSR Bot | ربات اقتصادی و اجتماعی اتحاد جماهیر شوروی.",
        "short_description": "USSR Bot 🚩 | جهان اقتصادی و اجتماعی اتحاد جماهیر شوروی",
        "flag_url": "https://thumb.wikimedia.org/wikipedia/commons/thumb/a/a9/Flag_of_the_Soviet_Union.svg/960px-Flag_of_the_Soviet_Union.svg.png",
        "background": "#8f0000",
    },
}


async def _flag_jpeg(country: str) -> bytes:
    identity = IDENTITIES[country]
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        response = await client.get(identity["flag_url"], headers={"User-Agent": "RusshaBot/1.0"})
        response.raise_for_status()
    with Image.open(BytesIO(response.content)) as source:
        flag = source.convert("RGB")
        flag.thumbnail((580, 380), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (640, 640), identity["background"])
        x, y = (640 - flag.width) // 2, (640 - flag.height) // 2
        canvas.paste(flag, (x, y))
        ImageDraw.Draw(canvas).rectangle((x, y, x + flag.width - 1, y + flag.height - 1), outline="#777777", width=2)
        output = BytesIO()
        canvas.save(output, format="JPEG", quality=92, optimize=True)
        return output.getvalue()


async def apply_bot_identity(bot, country: str) -> None:
    if country not in IDENTITIES:
        raise ValueError(f"Unsupported country: {country}")
    identity = IDENTITIES[country]
    await bot.set_my_name(name=identity["name"])
    await bot.set_my_description(description=identity["description"])
    await bot.set_my_short_description(short_description=identity["short_description"])
    photo = await _flag_jpeg(country)
    await bot.set_my_profile_photo(photo=InputProfilePhotoStatic(photo=photo))
    log.info("Telegram bot identity synchronized for country=%s", country)
