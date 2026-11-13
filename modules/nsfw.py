"""Anti-NSFW filter for groups. Works fully offline, no API key needed.

Two layers:
  1. Text layer: keywords in messages / captions. A built-in list of high-signal terms plus your own words per
     chat (/addnsfw, /rmnsfw).
  2. Image layer: photos, stickers, GIFs, videos, round videos and image files are checked LOCALLY with the
     NudeNet model (runs on the bot's own CPU, nothing is sent anywhere). For videos / GIFs / animated stickers
     the preview frame is checked. If the `nudenet` package is missing the image layer is simply off.
     (Optional: if you set SIGHTENGINE_USER / SIGHTENGINE_SECRET and NudeNet is not installed, Sightengine is used.)

Admin text is never touched (so admin commands keep working), but NSFW pictures / stickers of admins are deleted too (no warn / mute / ban for admins). The bot needs the "delete messages" right (and "restrict members" for mute / ban).
"""
import asyncio
import importlib.util
import io
import os
import re
import tempfile
import threading
import time
from functools import lru_cache

import httpx
from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup
from telegram.constants import ChatType

import db
from config import NSFW_THRESHOLD, SIGHTENGINE_SECRET, SIGHTENGINE_USER, SUPPORT_URL, UPDATES_URL
from core import (command, cooldown_ok, esc, is_admin, log, mention, register_help, reply, resolve_user, split_quoted,
                  args_text, target, temp_notice, watcher)
from modules.guard import nsfw_card, protect_card, send_cards
from modules.warns import ACTIONS, apply_action

register_help("nsfw", [
    ("nsfw", "ꜱʜᴏᴡ ᴏʀ ᴛᴏɢɢʟᴇ ᴛʜᴇ ɴꜱꜰᴡ ꜰɪʟᴛᴇʀ: /nsfw on|off. ʀᴇᴍᴏᴠᴇꜱ ᴀᴅᴜʟᴛ ᴋᴇʏᴡᴏʀᴅꜱ ᴀɴᴅ (ɪꜰ ᴄᴏɴꜰɪɢᴜʀᴇᴅ) ᴀᴅᴜʟᴛ ɪᴍᴀɢᴇꜱ"),
    ("nsfwaction", "ᴄʜᴏᴏꜱᴇ ᴡʜᴀᴛ ʜᴀᴘᴘᴇɴꜱ ᴛᴏ ᴛʜᴇ ꜱᴇɴᴅᴇʀ: /nsfwaction delete|warn|mute|ban"),
    ("nsfwlevel", "ʜᴏᴡ ꜱᴛʀɪᴄᴛ ᴛʜᴇ ɪᴍᴀɢᴇ ᴄʜᴇᴄᴋ ɪꜱ: /nsfwlevel strict|normal. ꜱᴛʀɪᴄᴛ ᴀʟꜱᴏ ʀᴇᴍᴏᴠᴇꜱ ᴘᴀʀᴛʟʏ ɴᴜᴅᴇ / ꜱᴡɪᴍᴡᴇᴀʀ / ʟɪɴɢᴇʀɪᴇ ᴘɪᴄᴛᴜʀᴇꜱ"),
    ("nsfwdp", "ᴅᴇʟᴇᴛᴇ ᴍᴇꜱꜱᴀɢᴇꜱ ᴏꜰ ᴜꜱᴇʀꜱ ᴡʜᴏꜱᴇ ᴘʀᴏꜰɪʟᴇ ᴘʜᴏᴛᴏ ɪꜱ ᴀᴅᴜʟᴛ: /nsfwdp on|off"),
    ("nsfwtest", "ᴀᴅᴍɪɴꜱ: ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴘʜᴏᴛᴏ / ꜱᴛɪᴄᴋᴇʀ ᴡɪᴛʜ /nsfwtest ᴛᴏ ꜱᴇᴇ ᴡʜᴀᴛ ᴛʜᴇ ꜱᴄᴀɴɴᴇʀ ꜰɪɴᴅꜱ ɪɴ ɪᴛ"),
    ("nsfwallow", "ᴇxᴇᴍᴘᴛ ᴀ ᴜꜱᴇʀ ꜰʀᴏᴍ ᴛʜᴇ ɴꜱꜰᴡ ꜰɪʟᴛᴇʀ (ʀᴇᴘʟʏ ᴏʀ ᴜꜱᴇʀ ɪᴅ / @username). ᴛʜᴇ ᴄᴀʀᴅ'ꜱ ᴡʜɪᴛᴇʟɪꜱᴛ ʙᴜᴛᴛᴏɴ ᴅᴏᴇꜱ ᴛʜᴇ ꜱᴀᴍᴇ"),
    ("nsfwunallow", "ʀᴇᴍᴏᴠᴇ ᴀ ᴜꜱᴇʀ'ꜱ ɴꜱꜰᴡ ᴇxᴇᴍᴘᴛɪᴏɴ"),
    ("nsfwlist", "ꜱʜᴏᴡ ᴛʜᴇ ᴄᴜꜱᴛᴏᴍ ᴡᴏʀᴅꜱ ʙʟᴏᴄᴋᴇᴅ ɪɴ ᴛʜɪꜱ ᴄʜᴀᴛ"),
    ("addnsfw", "ʙʟᴏᴄᴋ ᴀɴ ᴇxᴛʀᴀ ᴡᴏʀᴅ ᴏʀ ᴘʜʀᴀꜱᴇ: /addnsfw &lt;ᴡᴏʀᴅ&gt;"),
    ("rmnsfw", "ꜱᴛᴏᴘ ʙʟᴏᴄᴋɪɴɢ ᴀ ᴄᴜꜱᴛᴏᴍ ᴡᴏʀᴅ: /rmnsfw &lt;ᴡᴏʀᴅ&gt;"),
])

LOCAL_SCAN = importlib.util.find_spec("nudenet") is not None and importlib.util.find_spec("PIL") is not None
API_SCAN = bool(SIGHTENGINE_USER and SIGHTENGINE_SECRET)
MEDIA_SCAN = LOCAL_SCAN or API_SCAN

# Built-in, deliberately short list of high-signal terms. Admins can extend it per chat.
DEFAULT_WORDS = (
    "porn", "porno", "pornhub", "xvideos", "xnxx", "xxx", "nsfw", "hentai", "onlyfans", "nudes",
    "sex video", "sex videos", "blowjob", "camgirl", "adult video", "adult videos",
    "xhamster", "redtube", "brazzers", "chudai", "sexchat", "sex chat", "nude", "naked pics", "nude pics",
)


def get_cfg(chat_id):
    return {"on": False, "action": "delete", "words": [], "level": "strict", "allow": [], "dp": True, **db.get(f"c:{chat_id}", "nsfw", {})}


def save_cfg(chat_id, cfg):
    db.put(f"c:{chat_id}", "nsfw", cfg)


# ───────────────────────── text layer ─────────────────────────
@lru_cache(maxsize=256)
def _word_re(words):
    return re.compile(r"(?<!\w)(" + "|".join(re.escape(w) for w in words) + r")(?!\w)", re.I)


def text_match(text, custom_words):
    """The blocked word found in `text`, or None."""
    text = text.replace("\u200b", "").replace("\u200c", "").replace("\u200d", "")
    m = _word_re(tuple(DEFAULT_WORDS) + tuple(custom_words)).search(text)
    return m.group(1).lower() if m else None


def text_hit(text, custom_words):
    return text_match(text, custom_words) is not None


# ───────────────────────── image layer ─────────────────────────
_SCANNED = {}  # file_unique_id -> score (avoids paying twice for the same file)


def media_ref(msg):
    """The part of a message that can be checked as an image (a downloadable file object), or None."""
    if msg.photo:
        sizes = sorted(msg.photo, key=lambda p: p.width * p.height)
        return next((p for p in sizes if max(p.width, p.height) >= 640), sizes[-1])
    if msg.sticker:
        s = msg.sticker
        return s.thumbnail if (s.is_animated or s.is_video) else s
    if msg.animation:
        return msg.animation.thumbnail
    if msg.video:
        return msg.video.thumbnail
    if msg.video_note:
        return msg.video_note.thumbnail
    d = msg.document                      # a picture sent "as file"
    if d and (d.mime_type or "").startswith("image/") and (d.file_size or 0) < 8_000_000:
        return d
    return None


# --- local model (NudeNet) ---
_DET = None
_DET_ERR = None
_DET_LOCK = threading.Lock()


def _load_detector():
    global _DET, _DET_ERR
    if _DET is not None or _DET_ERR:
        return _DET
    with _DET_LOCK:
        if _DET is None and not _DET_ERR:
            try:
                from nudenet import NudeDetector
                _DET = NudeDetector()
                log.info("NSFW: local NudeNet model loaded")
            except Exception as e:
                _DET_ERR = f"{type(e).__name__}: {e}"
                log.error("NSFW: could not load NudeNet (%s): image scanning is OFF", _DET_ERR)
    return _DET


def _label_is_adult(label):
    """Exposed genitalia / buttocks / anus / female breast. Covered parts, belly, feet, male chest are ignored."""
    l = str(label).upper()
    if "EXPOSED" not in l or not any(k in l for k in ("GENITALIA", "BUTTOCKS", "ANUS", "BREAST")):
        return False
    if "BREAST" in l and (l.startswith("MALE") or l.endswith("_M")):
        return False
    return True


def adult_score(detections):
    return max((float(d.get("score", 0) or 0) for d in detections if _label_is_adult(d.get("class", ""))), default=0.0)


# Parts that are covered but suggest swimwear / lingerie: a picture showing 3 of these 4 together is "revealing".
REVEALING = ("FEMALE_BREAST_COVERED", "FEMALE_GENITALIA_COVERED", "BUTTOCKS_COVERED", "BELLY_EXPOSED")
STRICT_EXPOSED = min(0.3, NSFW_THRESHOLD)


def make_info(detections):
    exposed = adult_score(detections)
    best = {}
    for d in detections:
        c = str(d.get("class", "")).upper()
        best[c] = max(best.get(c, 0.0), float(d.get("score", 0) or 0))
    revealing = sum(1 for k in REVEALING if best.get(k, 0) >= 0.4) >= 3
    seen = sorted(((round(v, 2), k) for k, v in best.items() if v >= 0.2), reverse=True)
    return {"exposed": exposed, "revealing": revealing, "seen": seen}


def is_adult(info, level="strict"):
    if level == "strict":
        return info["exposed"] >= STRICT_EXPOSED or info["revealing"]
    return info["exposed"] >= NSFW_THRESHOLD


def _scan_local_sync(data):
    det = _load_detector()
    if det is None:
        return None
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    if img.mode in ("RGBA", "LA", "P"):                       # transparent stickers: put them on white
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        img = bg
    else:
        img = img.convert("RGB")
    fd, path = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    try:
        img.save(path, "JPEG", quality=92)
        return make_info(det.detect(path))
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


async def _scan_sightengine(data):
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(
                "https://api.sightengine.com/1.0/check.json",
                data={"models": "nudity-2.1", "api_user": SIGHTENGINE_USER, "api_secret": SIGHTENGINE_SECRET},
                files={"media": ("image.jpg", data)},
            )
        j = r.json()
    except Exception:
        log.exception("nsfw scan request failed")
        return None
    if j.get("status") != "success":
        log.warning("nsfw scan error: %s", j.get("error") or j)
        return None
    n = j.get("nudity", {})
    return {"exposed": max(float(n.get(k, 0) or 0) for k in ("sexual_activity", "sexual_display", "erotica")),
            "revealing": False, "seen": []}


async def scan_image(data):
    """{"exposed": 0..1, "revealing": bool, "seen": [...]} for image bytes, or None if the scan was not possible."""
    if LOCAL_SCAN:
        try:
            score = await asyncio.to_thread(_scan_local_sync, data)
        except Exception:
            log.exception("nsfw local scan failed")
            score = None
        if score is not None or not API_SCAN:
            return score
    if API_SCAN:
        return await _scan_sightengine(data)
    return None


async def media_info(ref):
    if ref.file_unique_id in _SCANNED:
        return _SCANNED[ref.file_unique_id]
    f = await ref.get_file()
    info = await scan_image(bytes(await f.download_as_bytearray()))
    if info is not None:
        if len(_SCANNED) > 2000:
            _SCANNED.clear()
        _SCANNED[ref.file_unique_id] = info
    return info


async def preload():
    """Load the model at startup so a problem shows up in the start message instead of failing silently."""
    if LOCAL_SCAN:
        det = await asyncio.to_thread(_load_detector)
        return "✅ ʟᴏᴄᴀʟ ɴᴜᴅᴇɴᴇᴛ ʟᴏᴀᴅᴇᴅ" if det else f"❌ ɴᴜᴅᴇɴᴇᴛ ꜰᴀɪʟᴇᴅ: {_DET_ERR}"
    return "✅ ꜱɪɢʜᴛᴇɴɢɪɴᴇ ᴀᴘɪ" if API_SCAN else "❌ ᴏꜰꜰ (ɴᴜᴅᴇɴᴇᴛ ɴᴏᴛ ɪɴꜱᴛᴀʟʟᴇᴅ)"


def model_state():
    if LOCAL_SCAN:
        return "ᴏɴ (ʟᴏᴄᴀʟ, ɴᴏ ᴀᴘɪ)" if _DET_ERR is None else f"ʙʀᴏᴋᴇɴ: {_DET_ERR}"
    return "ᴏɴ (ꜱɪɢʜᴛᴇɴɢɪɴᴇ)" if API_SCAN else "ᴏꜰꜰ (ɴᴜᴅᴇɴᴇᴛ ɪꜱ ɴᴏᴛ ɪɴꜱᴛᴀʟʟᴇᴅ)"


# ───────────────────────── sticker packs ─────────────────────────
_PACKS = {}
_PACK_RE = re.compile(r"(?<![a-z0-9])(nsfw|porn|porno|hentai|sex|nude|nudes|naked|xxx|lewd|ecchi|boobs|adult)(?![a-z0-9])", re.I)


async def sticker_pack_hit(ctx, st, custom_words):
    """A sticker from a pack whose name / title says it is adult is removed without even looking at the picture."""
    name = st.set_name
    if not name:
        return False
    if name not in _PACKS:
        title = ""
        try:
            title = (await ctx.bot.get_sticker_set(name)).title or ""
        except Exception:
            pass
        if len(_PACKS) > 2000:
            _PACKS.clear()
        _PACKS[name] = f"{name} {title}".replace("_", " ")
    t = _PACKS[name]
    return bool(_PACK_RE.search(t)) or text_hit(t, custom_words)


# ───────────────────────── profile photo ─────────────────────────
_DP = {}          # (user_id, level) -> (checked_at, is_adult)
DP_TTL = 6 * 3600  # a profile photo is re-checked every 6 hours


async def profile_photo_hit(ctx, user_id, level):
    """True if the user's current profile photo is adult. Cached, so the photo is scanned once per few hours."""
    key = (user_id, level)
    now = time.time()
    cached = _DP.get(key)
    if cached and now - cached[0] < DP_TTL:
        return cached[1]
    try:
        photos = await ctx.bot.get_user_profile_photos(user_id, limit=1)
        verdict = False
        if photos.total_count and photos.photos:
            sizes = sorted(photos.photos[0], key=lambda p: p.width * p.height)
            ref = next((p for p in sizes if max(p.width, p.height) >= 640), sizes[-1])
            info = await media_info(ref)
            if info is None:                       # scan not possible right now: do not cache, do not punish
                return False
            verdict = is_adult(info, level)
            log.info("nsfw profile photo of %s: exposed=%.2f revealing=%s -> %s", user_id, info["exposed"],
                     info["revealing"], "REMOVE" if verdict else "ok")
    except Exception:
        log.exception("nsfw profile photo check failed")
        return False
    if len(_DP) > 5000:
        _DP.clear()
    _DP[key] = (now, verdict)
    return verdict


# ───────────────────────── commands ─────────────────────────
@command("nsfw", "antinsfw")
async def cmd_nsfw(update, ctx):
    chat = await target(update, ctx, admin=False)
    if not chat:
        return
    cfg = get_cfg(chat.id)
    if ctx.args and ctx.args[0].lower() in ("on", "off", "yes", "no"):
        if not await is_admin(chat, update.effective_user.id, ctx):
            return await reply(update, "ᴀᴅᴍɪɴꜱ ᴏɴʟʏ.")
        cfg["on"] = ctx.args[0].lower() in ("on", "yes")
        save_cfg(chat.id, cfg)
        return await reply(update, f"ɴꜱꜰᴡ ꜰɪʟᴛᴇʀ ᴛᴜʀɴᴇᴅ {'ᴏɴ' if cfg['on'] else 'ᴏꜰꜰ'}.")
    await reply(update, f"<b>ɴꜱꜰᴡ ꜰɪʟᴛᴇʀ</b> ɪɴ {esc(chat.title)}: <b>{'ᴏɴ' if cfg['on'] else 'ᴏꜰꜰ'}</b>\n"
                        f"ᴀᴄᴛɪᴏɴ: {cfg['action']}\nᴄᴜꜱᴛᴏᴍ ᴡᴏʀᴅꜱ: {len(cfg['words'])}\nᴇxᴇᴍᴘᴛᴇᴅ ᴜꜱᴇʀꜱ: {len(cfg['allow'])}\n"
                        f"ɪᴍᴀɢᴇ ꜱᴄᴀɴɴɪɴɢ: {model_state()}\nꜱᴛʀɪᴄᴛɴᴇꜱꜱ: {cfg['level']}\n"
                        f"ᴘʀᴏꜰɪʟᴇ ᴘʜᴏᴛᴏ ᴄʜᴇᴄᴋ: {'ᴏɴ' if cfg['dp'] else 'ᴏꜰꜰ'}\n\n"
                        "ᴄʜᴀɴɢᴇ ᴡɪᴛʜ /nsfw on|off, /nsfwaction delete|warn|mute|ban, /nsfwlevel strict|normal "
                        "ᴀɴᴅ /nsfwdp on|off.")


@command("nsfwdp")
async def cmd_nsfwdp(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    if not ctx.args or ctx.args[0].lower() not in ("on", "off"):
        return await reply(update, "ᴜꜱᴀɢᴇ: /nsfwdp on|off\nᴡʜᴇɴ ᴏɴ, ᴍᴇꜱꜱᴀɢᴇꜱ ᴏꜰ ᴜꜱᴇʀꜱ ᴡʜᴏꜱᴇ ᴘʀᴏꜰɪʟᴇ ᴘʜᴏᴛᴏ ɪꜱ ᴀᴅᴜʟᴛ "
                                   "ᴀʀᴇ ᴅᴇʟᴇᴛᴇᴅ.")
    cfg = get_cfg(chat.id)
    cfg["dp"] = ctx.args[0].lower() == "on"
    save_cfg(chat.id, cfg)
    await reply(update, f"ᴘʀᴏꜰɪʟᴇ ᴘʜᴏᴛᴏ ᴄʜᴇᴄᴋ ᴛᴜʀɴᴇᴅ {'ᴏɴ' if cfg['dp'] else 'ᴏꜰꜰ'}.")


@command("nsfwaction")
async def cmd_nsfwaction(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    if not ctx.args or ctx.args[0].lower() not in ACTIONS:
        return await reply(update, "ᴜꜱᴀɢᴇ: /nsfwaction " + "|".join(ACTIONS))
    cfg = get_cfg(chat.id)
    cfg["action"] = ctx.args[0].lower()
    save_cfg(chat.id, cfg)
    await reply(update, f"ɴꜱꜰᴡ ᴀᴄᴛɪᴏɴ ꜱᴇᴛ ᴛᴏ {cfg['action']}.")


@command("nsfwlevel")
async def cmd_nsfwlevel(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    if not ctx.args or ctx.args[0].lower() not in ("strict", "normal"):
        return await reply(update, "ᴜꜱᴀɢᴇ: /nsfwlevel strict|normal\n<b>ꜱᴛʀɪᴄᴛ</b>: ᴀʟꜱᴏ ʀᴇᴍᴏᴠᴇꜱ ᴘᴀʀᴛʟʏ ɴᴜᴅᴇ, ꜱᴡɪᴍᴡᴇᴀʀ ᴀɴᴅ "
                                   "ʟɪɴɢᴇʀɪᴇ ᴘɪᴄᴛᴜʀᴇꜱ. <b>ɴᴏʀᴍᴀʟ</b>: ᴏɴʟʏ ᴄʟᴇᴀʀʟʏ ɴᴜᴅᴇ ᴏɴᴇꜱ.")
    cfg = get_cfg(chat.id)
    cfg["level"] = ctx.args[0].lower()
    save_cfg(chat.id, cfg)
    await reply(update, f"ɴꜱꜰᴡ ꜱᴛʀɪᴄᴛɴᴇꜱꜱ ꜱᴇᴛ ᴛᴏ {cfg['level']}.")


@command("nsfwtest")
async def cmd_nsfwtest(update, ctx):
    chat, msg = update.effective_chat, update.effective_message
    if not await is_admin(chat, update.effective_user.id, ctx):
        return await reply(update, "ᴀᴅᴍɪɴꜱ ᴏɴʟʏ.")
    rep_msg = msg.reply_to_message
    ref = media_ref(rep_msg) if rep_msg else None
    if ref is None:
        return await reply(update, "ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴘʜᴏᴛᴏ / ꜱᴛɪᴄᴋᴇʀ / ɢɪꜰ / ᴠɪᴅᴇᴏ ᴡɪᴛʜ /nsfwtest.")
    if not MEDIA_SCAN:
        return await reply(update, f"ɪᴍᴀɢᴇ ꜱᴄᴀɴɴɪɴɢ: {model_state()}")
    info = await media_info(ref)
    if info is None:
        return await reply(update, f"❌ ᴛʜᴇ ꜱᴄᴀɴ ꜰᴀɪʟᴇᴅ. ɪᴍᴀɢᴇ ꜱᴄᴀɴɴɪɴɢ: {model_state()}\nᴄʜᴇᴄᴋ ᴛʜᴇ ʙᴏᴛ ʟᴏɢꜱ.")
    level = get_cfg(chat.id)["level"]
    seen = "\n".join(f"• {k}: {v}" for v, k in info["seen"][:10]) or "ɴᴏᴛʜɪɴɢ ꜰᴏᴜɴᴅ"
    await reply(update, f"<b>ꜱᴄᴀɴ ʀᴇꜱᴜʟᴛ</b> (ꜱᴛʀɪᴄᴛɴᴇꜱꜱ: {level})\nᴇxᴘᴏꜱᴇᴅ ꜱᴄᴏʀᴇ: {info['exposed']:.2f}\n"
                        f"ʀᴇᴠᴇᴀʟɪɴɢ (ꜱᴡɪᴍᴡᴇᴀʀ/ʟɪɴɢᴇʀɪᴇ): {'ʏᴇꜱ' if info['revealing'] else 'ɴᴏ'}\n"
                        f"ᴡᴏᴜʟᴅ ʙᴇ ʀᴇᴍᴏᴠᴇᴅ: <b>{'ʏᴇꜱ' if is_adult(info, level) else 'ɴᴏ'}</b>\n\n{seen}")


@command("nsfwallow")
async def cmd_nsfwallow(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    r = await resolve_user(update, ctx, ctx.args)
    if r:
        cfg = get_cfg(chat.id)
        if r[0] not in cfg["allow"]:
            cfg["allow"].append(r[0])
        save_cfg(chat.id, cfg)
        await reply(update, f"{mention(r[0], r[1])} ɪꜱ ᴇxᴇᴍᴘᴛ ꜰʀᴏᴍ ᴛʜᴇ ɴꜱꜰᴡ ꜰɪʟᴛᴇʀ.")


@command("nsfwunallow")
async def cmd_nsfwunallow(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    r = await resolve_user(update, ctx, ctx.args)
    if r:
        cfg = get_cfg(chat.id)
        cfg["allow"] = [u for u in cfg["allow"] if u != r[0]]
        save_cfg(chat.id, cfg)
        await reply(update, f"{mention(r[0], r[1])} ɪꜱ ɴᴏ ʟᴏɴɢᴇʀ ᴇxᴇᴍᴘᴛ.")


@command("nsfwlist")
async def cmd_nsfwlist(update, ctx):
    chat = await target(update, ctx, admin=False)
    if not chat:
        return
    words = get_cfg(chat.id)["words"]
    await reply(update, "<b>ᴄᴜꜱᴛᴏᴍ ɴꜱꜰᴡ ᴡᴏʀᴅꜱ</b>\n\n" + "\n".join(f"• <code>{esc(w)}</code>" for w in words)
                if words else "ɴᴏ ᴄᴜꜱᴛᴏᴍ ᴡᴏʀᴅꜱ. ᴛʜᴇ ʙᴜɪʟᴛ-ɪɴ ʟɪꜱᴛ ɪꜱ ᴀʟᴡᴀʏꜱ ᴀᴄᴛɪᴠᴇ ᴡʜɪʟᴇ ᴛʜᴇ ꜰɪʟᴛᴇʀ ɪꜱ ᴏɴ.")


@command("addnsfw")
async def cmd_addnsfw(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    word, _ = split_quoted(args_text(update.effective_message))
    word = word.lower().strip()
    if not word:
        return await reply(update, 'ᴜꜱᴀɢᴇ: /addnsfw &lt;ᴡᴏʀᴅ&gt;  (ᴏʀ  /addnsfw "ᴛᴡᴏ ᴡᴏʀᴅꜱ")')
    cfg = get_cfg(chat.id)
    if word not in cfg["words"]:
        cfg["words"].append(word)
    save_cfg(chat.id, cfg)
    await reply(update, f"ʙʟᴏᴄᴋᴇᴅ: <code>{esc(word)}</code>")


@command("rmnsfw")
async def cmd_rmnsfw(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    word, _ = split_quoted(args_text(update.effective_message))
    cfg = get_cfg(chat.id)
    if word.lower().strip() in cfg["words"]:
        cfg["words"].remove(word.lower().strip())
        save_cfg(chat.id, cfg)
        return await reply(update, f"ɴᴏ ʟᴏɴɢᴇʀ ʙʟᴏᴄᴋᴇᴅ: <code>{esc(word)}</code>")
    await reply(update, "ᴛʜᴀᴛ ᴡᴏʀᴅ ɪꜱɴ'ᴛ ɪɴ ᴛʜᴇ ᴄᴜꜱᴛᴏᴍ ʟɪꜱᴛ.")


# ───────────────────────── watcher ─────────────────────────
def _buttons():
    return Markup([[Btn("📢 ᴜᴘᴅᴀᴛᴇꜱ", url=UPDATES_URL), Btn("💬 ꜱᴜᴘᴘᴏʀᴛ", url=SUPPORT_URL)]])


@watcher(50)
async def nsfw_watcher(update, ctx):
    chat, user, msg = update.effective_chat, update.effective_user, update.effective_message
    if chat.type == ChatType.PRIVATE:
        return
    cfg = db.get(f"c:{chat.id}", "nsfw")
    if not cfg or not cfg.get("on") or user.id in cfg.get("allow", []):
        return
    words, level = cfg.get("words", []), cfg.get("level", "strict")
    text = msg.text or msg.caption or ""
    word = text_match(text, words) if text else None
    ref = media_ref(msg) if MEDIA_SCAN else None
    pack = bool(msg.sticker) and await sticker_pack_hit(ctx, msg.sticker, words)
    dp = bool(MEDIA_SCAN and cfg.get("dp", True)) and await profile_photo_hit(ctx, user.id, level)
    if not (word or pack or dp) and ref is None:
        return
    admin = await is_admin(chat, user.id, ctx)
    if admin:
        word = None                      # admin text / commands are left alone; their pictures and stickers are not
        dp = False                       # an admin's profile photo never blocks their messages
        if not pack and ref is None:
            return
    if word:
        what = f"ᴋᴇʏᴡᴏʀᴅ: {word}"
    elif pack:
        what = f"ᴀᴅᴜʟᴛ ꜱᴛɪᴄᴋᴇʀ ᴘᴀᴄᴋ ({msg.sticker.set_name})"
    elif dp:
        what = "ᴀᴅᴜʟᴛ ᴘʀᴏꜰɪʟᴇ ᴘʜᴏᴛᴏ"
    else:
        try:
            info = await media_info(ref)
        except Exception:
            log.exception("nsfw media check failed")
            return
        if info is None:
            return
        verdict = is_adult(info, level)
        log.info("nsfw scan in %s: exposed=%.2f revealing=%s level=%s -> %s", chat.id, info["exposed"],
                 info["revealing"], level, "REMOVE" if verdict else "ok")
        if not verdict:
            return
        kind = "ꜱᴛɪᴄᴋᴇʀ" if msg.sticker else "ɪᴍᴀɢᴇ"
        what = (f"ᴇxᴘʟɪᴄɪᴛ {kind} ({info['exposed']:.0%})" if info["exposed"] >= min(NSFW_THRESHOLD, 0.3)
                else f"ʀᴇᴠᴇᴀʟɪɴɢ {kind} (ꜱᴡɪᴍᴡᴇᴀʀ / ʟɪɴɢᴇʀɪᴇ)")
    try:
        await msg.delete()
    except Exception:
        pass
    if admin:                            # deleted, but an admin is never warned / muted / banned
        if cooldown_ok((chat.id, user.id, "nsfw")):
            await temp_notice(
                ctx, chat.id,
                "🚨🔞 <b>ɴꜱꜰᴡ ᴄᴏɴᴛᴇɴᴛ ʀᴇᴍᴏᴠᴇᴅ</b> 🔞🚨\n\n"
                f"<blockquote>👤 <b>ᴜꜱᴇʀ:</b> {mention(user.id, user.first_name)}\n"
                f"📛 <b>ʀᴇᴀꜱᴏɴ:</b> {esc(what)}\n"
                "⚠️ <b>ᴀᴅᴍɪɴ ʜᴏɴᴇ ᴋɪ ᴡᴀᴊᴀʜ ꜱᴇ ᴋᴏɪ ᴀᴄᴛɪᴏɴ ɴᴀʜɪ ʟɪʏᴀ ɢᴀʏᴀ</b></blockquote>",
                10, reply_markup=_buttons())
        return True
    if not cooldown_ok((chat.id, user.id, "nsfw")):
        return True
    n = (db.get(f"nw:{chat.id}", user.id) or 0) + 1
    db.put(f"nw:{chat.id}", user.id, n)
    action, result, muted = cfg.get("action", "delete"), "", False
    try:
        out = await apply_action(ctx, chat, user, action, "NSFW content")
        if action == "mute":
            result, muted = "🔇 <b>ᴜꜱᴇʀ ʜᴀꜱ ʙᴇᴇɴ ᴍᴜᴛᴇᴅ!</b>", True
        elif action == "ban":
            result = "🚫 <b>ᴜꜱᴇʀ ʜᴀꜱ ʙᴇᴇɴ ʙᴀɴɴᴇᴅ!</b>"
        elif action == "warn" and out:
            result = out
    except Exception:
        log.exception("nsfw action %s failed in %s", action, chat.id)
        result = "⚠️ ɪ ɴᴇᴇᴅ ᴛʜᴇ ʀɪɢʜᴛ ᴛᴏ ᴅᴇʟᴇᴛᴇ ᴍᴇꜱꜱᴀɢᴇꜱ ᴀɴᴅ ʀᴇꜱᴛʀɪᴄᴛ / ʙᴀɴ ᴍᴇᴍʙᴇʀꜱ."
    await send_cards(ctx, chat, user, "nsfw", nsfw_card(user, what, n, result), protect_card(user, "nsfw", what, n),
                     muted=muted)
    return True
