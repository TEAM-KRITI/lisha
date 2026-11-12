"""Anti bio-link: act on users who have a link / @username in their Telegram bio.

How it works: when a non-admin writes in a group where the filter is on, the bot reads the user's
bio (cached for 10 minutes), and if it contains a link the message is deleted and the chosen action
(delete / warn / mute / ban) is applied. Admins and allow-listed users are never touched.
The bot needs the "delete messages" right (and "restrict members" for mute / ban).
"""
import re
import time

from telegram import ChatPermissions, InlineKeyboardMarkup as Markup
from telegram.constants import ChatType

import db
from config import SUPPORT_URL, UPDATES_URL
from core import (gbtn, callback, command, cooldown_ok, esc, is_admin, log, mention, register_help, reply, resolve_user,
                  target, temp_notice, watcher)
from modules.guard import bio_card, protect_card, send_cards

ACTIONS = ("mute", "ban", "delete")

register_help("biolink", [
    ("biolink", "ꜱʜᴏᴡ ᴏʀ ᴛᴏɢɢʟє ᴛʜє ʙɪᴏ-ʟɪɴᴋ ꜰɪʟᴛєʀ: /biolink on|off. ᴀ ᴜꜱєʀ ᴡɪᴛʜ ᴀ ʟɪɴᴋ ᴏʀ @ᴜꜱєʀɴᴀᴍє ɪɴ ᴛʜєɪʀ ʙɪᴏ ɪꜱ ᴡᴀʀɴєᴅ (3 ᴛɪᴍєꜱ ʙʏ ᴅєꜰᴀᴜʟᴛ), ᴛʜєɴ ᴍᴜᴛєᴅ"),
    ("biolinkaction", "ᴡʜᴀᴛ ʜᴀᴘᴘєɴꜱ ᴡʜєɴ ᴛʜє ᴡᴀʀɴɪɴɢꜱ ʀᴜɴ ᴏᴜᴛ: /biolinkaction mute|ban|delete (ᴅєʟєᴛє = ᴏɴʟʏ ʀємᴏᴠє ᴍєꜱꜱᴀɢєꜱ, ɴᴏ ᴡᴀʀɴɪɴɢꜱ)"),
    ("biolinklimit", "ɴᴜᴍʙєʀ ᴏꜰ ᴡᴀʀɴɪɴɢꜱ ʙєꜰᴏʀє ᴛʜє ᴀᴄᴛɪᴏɴ: /biolinklimit &lt;1-10&gt; (ᴅєꜰᴀᴜʟᴛ 3)"),
    ("biolinkallow", "єxєᴍᴘᴛ ᴀ ᴜꜱєʀ ꜰʀᴏᴍ ᴛʜє ꜰɪʟᴛєʀ (ʀєᴘʟʏ ᴏʀ ᴜꜱєʀ ɪᴅ / @ᴜꜱєʀɴᴀᴍє)"),
    ("biolinkunallow", "ʀємᴏᴠє ᴀ ᴜꜱєʀ'ꜱ єxєᴍᴘᴛɪᴏɴ"),
    ("biolinkallowed", "ʟɪꜱᴛ ᴛʜє єxєᴍᴘᴛєᴅ ᴜꜱєʀꜱ"),
])

BIO_TTL = 600   # seconds a clean bio is cached
LINK_TTL = 10   # a bio WITH a link is re-checked this often, so removing the link works almost at once
_BIO = {}      # user id -> (fetched_at, bio)

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
LINK_RE = re.compile(
    r"(https?://|www\.|t\.me/|telegram\.(?:me|dog)/|(?<![\w.@])@[A-Za-z]\w{4,31}"
    r"|\b[a-z0-9-]+\.(?:com|net|org|io|me|co|in|xyz|info|link|site|online|club|top|app|bio|ly|gg|cc|tv|vip|live|shop|store)\b)",
    re.I)


def has_link(bio):
    return bool(LINK_RE.search(EMAIL_RE.sub(" ", bio or "")))


def bio_match(bio):
    """The link / @username found in a bio, as the user wrote it (for the detection card)."""
    clean = EMAIL_RE.sub(" ", bio or "")
    m = LINK_RE.search(clean)
    if not m:
        return ""
    tok = re.match(r"\S+", clean[m.start():])
    return (tok.group(0) if tok else m.group(0)).rstrip(".,;:!?)")[:100]


async def get_bio(ctx, uid):
    hit = _BIO.get(uid)
    if hit and time.time() - hit[0] < (LINK_TTL if has_link(hit[1]) else BIO_TTL):
        return hit[1]
    try:
        bio = (await ctx.bot.get_chat(uid)).bio or ""
    except Exception:
        bio = ""
    if len(_BIO) > 5000:
        _BIO.clear()
    _BIO[uid] = (time.time(), bio)
    return bio


def get_cfg(chat_id):
    cfg = {"on": False, "action": "mute", "limit": 3, "allow": [], **db.get(f"c:{chat_id}", "biolink", {})}
    if cfg["action"] not in ACTIONS:   # older versions stored "warn"
        cfg["action"] = "mute"
    return cfg


def save_cfg(chat_id, cfg):
    db.put(f"c:{chat_id}", "biolink", cfg)


@command("biolink", "antibiolink")
async def cmd_biolink(update, ctx):
    chat = await target(update, ctx, admin=False)
    if not chat:
        return
    cfg = get_cfg(chat.id)
    if ctx.args and ctx.args[0].lower() in ("on", "off", "yes", "no"):
        if not await is_admin(chat, update.effective_user.id, ctx):
            return await reply(update, "ᴀᴅᴍɪɴꜱ ᴏɴʟʏ.")
        cfg["on"] = ctx.args[0].lower() in ("on", "yes")
        save_cfg(chat.id, cfg)
        return await reply(update, f"ʙɪᴏ-ʟɪɴᴋ ꜰɪʟᴛєʀ ᴛᴜʀɴєᴅ {'ᴏɴ' if cfg['on'] else 'ᴏꜰꜰ'}.")
    await reply(update, f"<b>ʙɪᴏ-ʟɪɴᴋ ꜰɪʟᴛєʀ</b> ɪɴ {esc(chat.title)}: <b>{'ᴏɴ' if cfg['on'] else 'ᴏꜰꜰ'}</b>\n"
                        f"ᴡᴀʀɴɪɴɢꜱ ʙєꜰᴏʀє ᴀᴄᴛɪᴏɴ: {cfg['limit']}\nᴛʜєɴ: {cfg['action']}\nєxєᴍᴘᴛєᴅ ᴜꜱєʀꜱ: {len(cfg['allow'])}\n\n"
                        "ᴄʜᴀɴɢє ᴡɪᴛʜ /biolink on|off, /biolinklimit ᴀɴᴅ /biolinkaction mute|ban|delete.")


@command("biolinkaction")
async def cmd_biolinkaction(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    if not ctx.args or ctx.args[0].lower() not in ACTIONS:
        return await reply(update, "ᴜꜱᴀɢє: /biolinkaction " + "|".join(ACTIONS))
    cfg = get_cfg(chat.id)
    cfg["action"] = ctx.args[0].lower()
    save_cfg(chat.id, cfg)
    await reply(update, f"ʙɪᴏ-ʟɪɴᴋ ᴀᴄᴛɪᴏɴ ꜱєᴛ ᴛᴏ {cfg['action']}.")


@command("biolinklimit")
async def cmd_biolinklimit(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    if not ctx.args or not ctx.args[0].isdigit() or not 1 <= int(ctx.args[0]) <= 10:
        return await reply(update, "ᴜꜱᴀɢє: /biolinklimit &lt;1-10&gt;")
    cfg = get_cfg(chat.id)
    cfg["limit"] = int(ctx.args[0])
    save_cfg(chat.id, cfg)
    await reply(update, f"ᴜꜱєʀꜱ ɢєᴛ {cfg['limit']} ᴡᴀʀɴɪɴɢꜱ ʙєꜰᴏʀє ᴛʜє ᴀᴄᴛɪᴏɴ.")


@command("biolinkallow")
async def cmd_biolinkallow(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    r = await resolve_user(update, ctx, ctx.args)
    if r:
        cfg = get_cfg(chat.id)
        if r[0] not in cfg["allow"]:
            cfg["allow"].append(r[0])
        save_cfg(chat.id, cfg)
        await reply(update, f"{mention(r[0], r[1])} ɪꜱ єxєᴍᴘᴛ ꜰʀᴏᴍ ᴛʜє ʙɪᴏ-ʟɪɴᴋ ꜰɪʟᴛєʀ.")


@command("biolinkunallow")
async def cmd_biolinkunallow(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    r = await resolve_user(update, ctx, ctx.args)
    if r:
        cfg = get_cfg(chat.id)
        cfg["allow"] = [u for u in cfg["allow"] if u != r[0]]
        save_cfg(chat.id, cfg)
        await reply(update, f"{mention(r[0], r[1])} ɪꜱ ɴᴏ ʟᴏɴɢєʀ єxєᴍᴘᴛ.")


@command("biolinkallowed")
async def cmd_biolinkallowed(update, ctx):
    chat = await target(update, ctx, admin=False)
    if not chat:
        return
    allow = get_cfg(chat.id)["allow"]
    await reply(update, "<b>єxєᴍᴘᴛ ꜰʀᴏᴍ ᴛʜє ʙɪᴏ-ʟɪɴᴋ ꜰɪʟᴛєʀ</b>\n\n" + "\n".join(f"• {mention(u, u)}" for u in allow)
                if allow else "ɴᴏʙᴏᴅʏ ɪꜱ єxєᴍᴘᴛ.")


def _buttons(extra=None):
    rows = [[gbtn("📢 ᴜᴘᴅᴀᴛєꜱ", url=UPDATES_URL), gbtn("💬 ꜱᴜᴘᴘᴏʀᴛ", url=SUPPORT_URL)]]
    if extra:
        rows.insert(0, [extra])
    return Markup(rows)


FULL = dict(can_send_messages=True, can_send_polls=True, can_send_other_messages=True, can_add_web_page_previews=True,
            can_invite_users=True, can_send_audios=True, can_send_documents=True, can_send_photos=True,
            can_send_videos=True, can_send_video_notes=True, can_send_voice_notes=True)


@watcher(40)
async def biolink_watcher(update, ctx):
    chat, user, msg = update.effective_chat, update.effective_user, update.effective_message
    if chat.type == ChatType.PRIVATE:
        return
    cfg = db.get(f"c:{chat.id}", "biolink")
    if not cfg or not cfg.get("on") or user.id in cfg.get("allow", []):
        return
    bio = await get_bio(ctx, user.id)                     # cached: cheap after the first message
    if not has_link(bio):
        if db.get(f"bw:{chat.id}", user.id) is not None:   # link was removed: start fresh (counter lives in the DB)
            db.delete(f"bw:{chat.id}", user.id)
        return
    if await is_admin(chat, user.id, ctx):
        return
    try:
        await msg.delete()
    except Exception:
        pass
    if not cooldown_ok((chat.id, user.id, "biolink"), 10):  # a burst of messages counts as one warning
        return True
    cfg = get_cfg(chat.id)
    action, limit = cfg["action"], cfg["limit"]
    n = (db.get(f"bw:{chat.id}", user.id) or 0) + 1
    reached = action != "delete" and n >= limit
    muted = False
    if action == "delete":
        db.put(f"bw:{chat.id}", user.id, n)
        result, strike = "✅ <b>ᴏɴʟʏ ᴛʜє ᴍєꜱꜱᴀɢє ᴡᴀꜱ ʀємᴏᴠєᴅ.</b>", str(n)
    elif not reached:
        db.put(f"bw:{chat.id}", user.id, n)
        result = (f"⚠️ <b>ᴡᴀʀɴɪɴɢ {n}/{limit}</b> — ʏᴏᴜ ᴡɪʟʟ ʙє "
                  f"{'ᴍᴜᴛєᴅ' if action == 'mute' else 'ʙᴀɴɴєᴅ'} ᴀᴛ {limit}/{limit}!")
        strike = f"{n}/{limit}"
    else:
        db.delete(f"bw:{chat.id}", user.id)
        strike = f"{n}/{limit}"
        try:
            if action == "ban":
                await ctx.bot.ban_chat_member(chat.id, user.id)
                result = "🚫 <b>ᴜꜱєʀ ʜᴀꜱ ʙєєɴ ʙᴀɴɴєᴅ!</b>"
            else:
                await ctx.bot.restrict_chat_member(chat.id, user.id, ChatPermissions(can_send_messages=False))
                result, muted = "🔇 <b>ᴜꜱєʀ ʜᴀꜱ ʙєєɴ ᴍᴜᴛєᴅ!</b>", True
        except Exception:
            log.exception("biolink action failed in %s", chat.id)
            result = "⚠️ ɪ ɴєєᴅ ᴛʜє ʀɪɢʜᴛ ᴛᴏ ᴅєʟєᴛє ᴍєꜱꜱᴀɢєꜱ ᴀɴᴅ ʀєꜱᴛʀɪᴄᴛ / ʙᴀɴ ᴍєᴍʙєʀꜱ."
    link = bio_match(bio)
    await send_cards(ctx, chat, user, "bio", bio_card(user, link, n, result), protect_card(user, "bio", link, strike),
                     muted=muted)
    return True


@callback(r"^bio:")
async def bio_unmute_cb(update, ctx):
    q = update.callback_query
    _, cid, uid = q.data.split(":")
    cid, uid = int(cid), int(uid)
    if q.from_user.id != uid:
        return await q.answer("ᴛʜɪꜱ ʙᴜᴛᴛᴏɴ ɪꜱ ᴏɴʟʏ ꜰᴏʀ ᴛʜє ᴍᴜᴛєᴅ ᴜꜱєʀ.", show_alert=True)
    _BIO.pop(uid, None)                                   # force a fresh bio lookup
    if has_link(await get_bio(ctx, uid)):
        return await q.answer("ʏᴏᴜʀ ʙɪᴏ ꜱᴛɪʟʟ ʜᴀꜱ ᴀ ʟɪɴᴋ ᴏʀ @ᴜꜱєʀɴᴀᴍє. ʀємᴏᴠє ɪᴛ ꜰɪʀꜱᴛ, ᴛʜєɴ ᴛᴀᴘ ᴀɢᴀɪɴ.", show_alert=True)
    try:
        await ctx.bot.restrict_chat_member(cid, uid, ChatPermissions(**FULL))
    except Exception:
        return await q.answer("ɪ ᴄᴏᴜʟᴅɴ'ᴛ ᴜɴᴍᴜᴛє ʏᴏᴜ. ᴀꜱᴋ ᴀɴ ᴀᴅᴍɪɴ.", show_alert=True)
    db.delete(f"bw:{cid}", uid)
    await q.answer("ᴜɴᴍᴜᴛєᴅ!")
    await q.message.edit_text(f"✅ {mention(uid, q.from_user.first_name)} ʀємᴏᴠєᴅ ᴛʜє ʙɪᴏ ʟɪɴᴋ ᴀɴᴅ ᴡᴀꜱ ᴜɴᴍᴜᴛєᴅ.",
                              reply_markup=_buttons())
