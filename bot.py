import asyncio
import logging
import os
import re
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
    FSInputFile,
)
import yt_dlp

BOT_TOKEN = "8610372867:AAFdwXr3v-e0zL_4ExjYNtK6eSUpW4ebKfM"

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

DOWNLOAD_DIR = "downloads"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

user_cache: dict[int, dict] = {}


def format_duration(seconds) -> str:
    if not seconds:
        return "0:00"
    seconds = int(seconds)
    m, s = divmod(seconds, 60)
    return f"{m}:{s:02d}"


def search_tracks(query: str, limit: int = 5) -> list[dict]:
    """Qo'shiq nomi bo'yicha 5 ta natija qaytaradi."""
    target = f"ytsearch{limit}:{query.strip()}"
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "extract_flat": True,
        "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(target, download=False)

    entries = []
    if isinstance(info, dict) and "entries" in info and info["entries"]:
        for item in info["entries"]:
            if not item:
                continue
            vid = item.get("id")
            url = item.get("url") or (f"https://youtu.be/{vid}" if vid else None)
            if not url:
                continue
            if not url.startswith("http"):
                url = f"https://youtu.be/{url}"
            entries.append({
                "title": item.get("title") or f"Musiqa {len(entries) + 1}",
                "uploader": item.get("uploader") or item.get("channel") or "Noma'lum",
                "duration": format_duration(item.get("duration")),
                "url": url,
                "thumbnail": item.get("thumbnail"),
            })
            if len(entries) >= limit:
                break
    return entries


def download_media(url: str, mode: str) -> tuple[str, str]:
    """Berilgan havoladan video yoki audio yuklaydi."""
    ydl_opts = {
        "format": "bestaudio/best" if mode == "audio" else "best/bestvideo+bestaudio/best",
        "noplaylist": True,
        "outtmpl": f"{DOWNLOAD_DIR}/%(id)s_%(autonumber)s.%(ext)s",
        "quiet": True,
        "no_warnings": True,
        "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        if isinstance(info, dict) and "entries" in info and info["entries"]:
            info = info["entries"][0]

        title = info.get("title", "Media")
        filename = ydl.prepare_filename(info)

        if not os.path.exists(filename):
            base = os.path.splitext(filename)[0]
            for f in os.listdir(DOWNLOAD_DIR):
                full = os.path.join(DOWNLOAD_DIR, f)
                if full.startswith(base):
                    filename = full
                    break

        return filename, title


def build_music_keyboard(count: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=str(i), callback_data=f"pick_audio_{i - 1}")
            for i in range(1, count + 1)
        ]
    ])


def build_music_caption(query: str, items: list[dict]) -> str:
    lines = [f"<b>🎵 {query}</b>\n"]
    for idx, item in enumerate(items, start=1):
        lines.append(f"<b>{idx}.</b> {item['title']} <code>{item['duration']}</code>")
    return "\n".join(lines)


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    await message.answer(
        "🎬 Havola tashlang — darrov videosini yuboraman.\n🎵 Qo‘shiq nomini yozing — musiqalarni chiqaraman."
    )


@dp.message(F.text)
async def handle_text(message: types.Message):
    text = message.text.strip()
    if text.startswith("/"):
        return

    if re.match(r"^https?://", text):
        file_path = None
        try:
            file_path, title = await asyncio.to_thread(download_media, text, "video")
            if not file_path or not os.path.exists(file_path):
                raise FileNotFoundError("Video fayl topilmadi")

            ext = os.path.splitext(file_path)[1].lstrip(".") or "mp4"
            tg_video = FSInputFile(file_path, filename=f"{title}.{ext}")

            search_kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🎵 Musiqani izlash", callback_data="find_music_from_video")]
            ])

            await message.answer_video(
                video=tg_video,
                caption=f"🎬 {title}",
                reply_markup=search_kb,
            )
        except Exception as e:
            logging.error(f"Video yuklash xatosi: {e}")
            await message.answer("❌ Videoni yuklab bo‘lmadi. Boshqa havola yuborib ko‘ring.")
        finally:
            if file_path and os.path.exists(file_path):
                os.remove(file_path)
        return

    try:
        items = await asyncio.to_thread(search_tracks, text, 5)
        if not items:
            await message.answer("❌ Hech narsa topilmadi.")
            return

        user_cache[message.from_user.id] = {
            "query": text,
            "items": items,
            "last_title": items[0]["title"],
        }

        caption = build_music_caption(text, items)
        kb = build_music_keyboard(len(items))
        thumb = items[0].get("thumbnail")

        if thumb:
            try:
                await message.answer_photo(photo=thumb, caption=caption, reply_markup=kb, parse_mode="HTML")
                return
            except Exception:
                pass

        await message.answer(caption, reply_markup=kb, parse_mode="HTML")

    except Exception as e:
        logging.error(f"Qidiruv xatosi: {e}")
        await message.answer("⚠️ Qidirishda xatolik yuz berdi.")


@dp.callback_query(F.data == "find_music_from_video")
async def find_music_from_video(callback: CallbackQuery):
    await callback.answer()
    caption_text = callback.message.caption or ""
    query = caption_text.replace("🎬", "").strip() or "music"

    try:
        items = await asyncio.to_thread(search_tracks, query, 5)
        if not items:
            await callback.message.answer("❌ Ushbu video bo‘yicha musiqa topilmadi.")
            return

        user_cache[callback.from_user.id] = {
            "query": query,
            "items": items,
        }

        await callback.message.answer(
            build_music_caption(query, items),
            reply_markup=build_music_keyboard(len(items)),
            parse_mode="HTML",
        )
    except Exception as e:
        logging.error(f"Videodan musiqa izlash xatosi: {e}")
        await callback.message.answer("⚠️ Musiqani izlashda xatolik yuz berdi.")


@dp.callback_query(F.data.startswith("pick_audio_"))
async def pick_audio(callback: CallbackQuery):
    data = user_cache.get(callback.from_user.id)
    if not data:
        await callback.answer("Qaytadan nom yozing.", show_alert=True)
        return

    idx = int(callback.data.split("_")[-1])
    items = data["items"]
    if idx < 0 or idx >= len(items):
        await callback.answer("Noto‘g‘ri tanlov.", show_alert=True)
        return

    chosen = items[idx]
    await callback.answer("🎵")

    file_path = None
    try:
        file_path, real_title = await asyncio.to_thread(download_media, chosen["url"], "audio")
        if not file_path or not os.path.exists(file_path):
            raise FileNotFoundError("Audio fayl topilmadi")

        ext = os.path.splitext(file_path)[1].lstrip(".") or "m4a"
        tg_audio = FSInputFile(file_path, filename=f"{real_title}.{ext}")
        await callback.message.answer_audio(
            audio=tg_audio,
            title=real_title,
            performer=chosen["uploader"],
        )
    except Exception as e:
        logging.error(f"Audio yuborish xatosi: {e}")
        await callback.message.answer("❌ Audioni yuborib bo‘lmadi, boshqa raqamni bosing.")
    finally:
        if file_path and os.path.exists(file_path):
            os.remove(file_path)


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

