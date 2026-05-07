#!/usr/bin/env python3
"""
Safe Media Downloader Bot - Works WITHOUT FFmpeg
Auto-switches to "Safe Mode" to prevent errors.
"""

import os
import re
import asyncio
import shutil
import tempfile
from pathlib import Path
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters
from telegram.constants import ParseMode
import yt_dlp

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ────────────────────────────────────────────────────────────────────────────

BOT_TOKEN = "8378246671:AAE-F_0QncNPxkzKnkqgrd0xjy0Ud2TwiN0"
MAX_CONCURRENT = 8

# Check if FFmpeg is installed
HAS_FFMPEG = shutil.which("ffmpeg") is not None

if not HAS_FFMPEG:
    print("⚠️  FFmpeg not found! Bot will run in SAFE MODE.")
    print("   SAFE MODE: Downloads single-file formats (usually 480p/360p) to ensure audio works.")
    print("   To get 720p+ quality, install FFmpeg.")
else:
    print("✅ FFmpeg found! High quality (720p+) merging enabled.")

# ────────────────────────────────────────────────────────────────────────────
# MULTILINGUAL TEXTS
# ─────────────────────────────────────────────────────────────────────────────

TEXTS = {
    "uz": {
        "welcome": "👋 *Media Yuklovchi*\n\nLink yuboring:",
        "choose_quality": "🎬 *Qabul qilindi!*\n\nSifatni tanlang:",
        "downloading": "⏳ Yuklanmoqda...",
        "uploading": "📤 Yuborilmoqda...",
        "success": "✅ Tayyor!",
        "error": "❌ Xatolik: {}",
        "too_large": "️ Fayl katta (>50MB)",
        "invalid_link": "⚠️ To'g'ri link emas",
        "rated_love": "❤️ Rahmat!",
        "rated_break": "💔 Tushundim",
        "language_changed": "✅ Til: O'zbekcha",
        "btn_320p": "📱 320p", "btn_480p": " 480p", "btn_720p": "🖥 720p",
        "btn_mp3": "🎵 MP3", "btn_love": "❤️", "btn_break": "💔",
    },
    "ru": {
        "welcome": " *Media Downloader*\n\nОтправьте ссылку:",
        "choose_quality": " *Получено!*\n\nКачество:",
        "downloading": " Скачиваю...", "uploading": "📤 Отправляю...",
        "success": "✅ Готово!", "error": "❌ Ошибка: {}",
        "too_large": "️ Файл большой (>50MB)", "invalid_link": "⚠️ Некорректная ссылка",
        "rated_love": "❤️ Спасибо!", "rated_break": "💔 Понял",
        "language_changed": "✅ Язык: Русский",
        "btn_320p": "📱 320p", "btn_480p": " 480p", "btn_720p": "🖥 720p",
        "btn_mp3": "🎵 MP3", "btn_love": "❤️", "btn_break": "💔",
    },
    "en": {
        "welcome": " *Media Downloader*\n\nSend link:",
        "choose_quality": "🎬 *Received!*\n\nQuality:",
        "downloading": "⏳ Downloading...", "uploading": " Uploading...",
        "success": "✅ Done!", "error": "❌ Error: {}",
        "too_large": "⚠️ Too large (>50MB)", "invalid_link": "️ Invalid link",
        "rated_love": "❤️ Thanks!", "rated_break": " Understood",
        "language_changed": "✅ Language: English",
        "btn_320p": "📱 320p", "btn_480p": "💻 480p", "btn_720p": "🖥 720p",
        "btn_mp3": "🎵 MP3", "btn_love": "❤️", "btn_break": "💔",
    },
}

# ─────────────────────────────────────────────────────────────────────────────
# USER STATE & KEYBOARDS
# ─────────────────────────────────────────────────────────────────────────────

user_states = {}

def get_state(uid: int) -> dict:
    if uid not in user_states:
        user_states[uid] = {"lang": "uz", "link": None}
    return user_states[uid]

def get_text(uid: int, key: str) -> str:
    return TEXTS.get(get_state(uid)["lang"], TEXTS["uz"]).get(key, "")

def quality_keyboard(uid: int):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(get_text(uid, "btn_320p"), callback_data="q_320"),
         InlineKeyboardButton(get_text(uid, "btn_480p"), callback_data="q_480")],
        [InlineKeyboardButton(get_text(uid, "btn_720p"), callback_data="q_720"),
         InlineKeyboardButton(get_text(uid, "btn_mp3"), callback_data="q_mp3")]
    ])

def rating_keyboard(uid: int):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(get_text(uid, "btn_love"), callback_data="r_love"),
         InlineKeyboardButton(get_text(uid, "btn_break"), callback_data="r_break")]
    ])

def language_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇺 O'zbek", callback_data="lang_uz"),
         InlineKeyboardButton("🇺 Русский", callback_data="lang_ru"),
         InlineKeyboardButton("🇬 English", callback_data="lang_en")]
    ])

# ─────────────────────────────────────────────────────────────────────────────
# DOWNLOAD ENGINE (Safe Mode Logic)
# ─────────────────────────────────────────────────────────────────────────────

def get_ydl_opts(quality: str) -> dict:
    is_audio = (quality == "mp3")
    opts = {
        'noplaylist': True, 'quiet': True, 'no_warnings': True,
        'no_check_certificate': True, 'socket_timeout': 30, 'retries': 2,
        'outtmpl': '%(title).50s.%(ext)s',
    }

    if is_audio:
        opts['format'] = 'bestaudio/best'
        if HAS_FFMPEG:
            opts['postprocessors'] = [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192'
            }]
        else:
            # Without ffmpeg, we get best audio (m4a) and send as is
            pass
    else:
        # VIDEO LOGIC
        if HAS_FFMPEG:
            # High Quality: Merge separate video+audio streams
            opts['format'] = f'bestvideo[height<={quality}][ext=mp4]+bestaudio[ext=m4a]/best[height<={quality}]/best'
            opts['merge_output_format'] = 'mp4'
        else:
            # SAFE MODE: No merging. Force single file with audio.
            # YouTube single files are usually 360p/480p (MP4).
            # We cap at 480p to ensure we get a file with audio included.
            safe_quality = "480" if int(quality) > 480 else quality
            opts['format'] = f'best[height<={safe_quality}][ext=mp4]/best[height<={safe_quality}]/18/best'
            
    return opts

async def download_media(url: str, quality: str, tmpdir: str) -> tuple:
    opts = get_ydl_opts(quality)
    opts['outtmpl'] = os.path.join(tmpdir, opts['outtmpl'])

    try:
        loop = asyncio.get_event_loop()
        def _run():
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                title = info.get('title', 'media')
                files = list(Path(tmpdir).iterdir())
                # Return the first file found
                return str(files[0]) if files else None, title

        filepath, title = await asyncio.wait_for(
            loop.run_in_executor(None, _run),
            timeout=180
        )

        if filepath and os.path.exists(filepath):
            return filepath, title, ""
        return None, "", "File not created"

    except asyncio.TimeoutError:
        return None, "", "Timeout (180s)"
    except Exception as e:
        return None, "", str(e)

# ─────────────────────────────────────────────────────────────────────────────
# BOT HANDLERS
# ─────────────────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        get_text(update.effective_user.id, "welcome"),
        parse_mode=ParseMode.MARKDOWN
    )

async def cmd_language(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🌐 Select language:", reply_markup=language_keyboard())

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if not text: return
    url_match = re.search(r'https?://[^\s]+', text)
    if not url_match:
        await update.message.reply_text(get_text(update.effective_user.id, "invalid_link"))
        return

    uid = update.effective_user.id
    get_state(uid)["link"] = url_match.group(0)
    await update.message.reply_text(
        get_text(uid, "choose_quality"),
        reply_markup=quality_keyboard(uid),
        parse_mode=ParseMode.MARKDOWN
    )

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    uid = query.from_user.id
    data = query.data

    if data.startswith("lang_"):
        get_state(uid)["lang"] = data.split("_")[1]
        await query.edit_message_text(get_text(uid, "language_changed"))
        return

    if data.startswith("r_"):
        await query.edit_message_text(get_text(uid, "rated_love" if data == "r_love" else "rated_break"))
        return

    if data.startswith("q_"):
        quality = data.split("_")[1]
        url = get_state(uid)["link"]
        if not url:
            await query.edit_message_text(get_text(uid, "welcome"))
            return

        await query.edit_message_text(get_text(uid, "downloading"))
        with tempfile.TemporaryDirectory() as tmpdir:
            try:
                filepath, title, error = await download_media(url, quality, tmpdir)
                if error:
                    await query.message.reply_text(get_text(uid, "error").format(error[:80]))
                    await query.edit_message_text("❌")
                    return

                size_mb = os.path.getsize(filepath) / (1024 * 1024)
                if size_mb > 50:
                    await query.message.reply_text(get_text(uid, "too_large"))
                    await query.edit_message_text("❌")
                    return

                await query.edit_message_text(get_text(uid, "uploading"))
                caption = f"🎬 {title}\n\n{get_text(uid, 'success')}"
                ext = Path(filepath).suffix.lower()

                with open(filepath, 'rb') as f:
                    # Send as Audio if MP3 or audio-only format
                    if quality == "mp3" or ext in ['.m4a', '.mp3', '.opus', '.webm']:
                        await context.bot.send_audio(chat_id=uid, audio=f, caption=caption, parse_mode=ParseMode.MARKDOWN, reply_markup=rating_keyboard(uid))
                    elif ext in ['.jpg', '.jpeg', '.png', '.webp']:
                        await context.bot.send_photo(chat_id=uid, photo=f, caption=caption, parse_mode=ParseMode.MARKDOWN, reply_markup=rating_keyboard(uid))
                    else:
                        await context.bot.send_video(chat_id=uid, video=f, caption=caption, parse_mode=ParseMode.MARKDOWN, supports_streaming=True, reply_markup=rating_keyboard(uid))

                try: await query.message.delete()
                except: pass

            except Exception as e:
                await query.message.reply_text(get_text(uid, "error").format(str(e)[:80]))

# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

def main():
    print(" Bot Starting...")
    print(f"✓ Token: {BOT_TOKEN[:15]}...")
    print(f"✓ FFmpeg: {'Found' if HAS_FFMPEG else 'Not Found (Safe Mode Active)'}")
    print("✅ Ready. Send a link.")

    app = Application.builder().token(BOT_TOKEN).connection_pool_size(32).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("language", cmd_language))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.run_polling()

if __name__ == '__main__':
    main()