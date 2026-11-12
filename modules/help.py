"""/help menu and /start. Each module adds its own section with register_help()."""
from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup
from telegram.constants import ChatType

import db
from config import START_IMAGE, SUPPORT_URL
try:
    from config import UPDATE_URL                         # link of the updates channel (add it in config.py)
except ImportError:
    UPDATE_URL = ""
from core import (HELP, build_message, callback, command, emo, emo_icon, emoji_ids, esc, log, mention, reply, sbtn,
                  send_log, smallcaps, user_photo)

_SC = dict(zip("abcdefghijklmnopqrstuvwxyz", "ᴀʙᴄᴅєꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ"))


def _sc(text):
    """Turn plain text into the small-caps style used everywhere in the bot (for dynamic labels)."""
    return "".join(_SC.get(c.lower(), c) for c in text)


# Order of the buttons in /help; sections that are not listed here are appended at the end.
HELP_ORDER = ["federation", "filters", "locks", "notes", "reports", "user", "welcome", "moderation",
              "biolink", "nsfw"]
HIDDEN = {"owner"}                                        # sections never shown in /help
LABELS = {"nsfw": "ɴꜱꜰᴡ", "biolink": "ʙɪᴏʟɪɴᴋ"}
HELP_HEADER = "<b>ʜєʟᴘ</b>\n\nᴀʟʟ ᴄᴏᴍᴍᴀɴᴅꜱ ᴄᴀɴ ʙє ᴜꜱєᴅ ᴡɪᴛʜ ᴛʜє ꜰᴏʟʟᴏᴡɪɴɢ: / !"


def help_sections():
    names = [s for s in HELP_ORDER if s in HELP and s not in HIDDEN] + \
            [s for s in HELP if s not in HELP_ORDER and s not in HIDDEN]
    return names


def help_text(section):
    lines = [f"<b>{_sc(section)}</b>", ""]
    for name, desc in HELP[section]:
        lines.append(f"/{name} — {desc}" if " " not in name else f"{name} — {desc}")
    return "\n".join(lines)


def help_markup():
    names = help_sections()
    rows = [[sbtn(LABELS.get(s, _sc(s)), "primary", callback_data=f"help:{s}") for s in names[i:i + 2]]
            for i in range(0, len(names), 2)]
    rows.append([sbtn("ᴄʟᴏꜱє", "danger", callback_data="help:close")])
    return Markup(rows)


async def _show(q, ctx, text, kb):
    """Edit the help message. The /start message has a picture, which cannot be turned into text: replace it."""
    if q.message.photo:
        await q.message.delete()
        await ctx.bot.send_message(q.message.chat.id, text, reply_markup=kb)
    else:
        await q.message.edit_text(text, reply_markup=kb)


@callback(r"^help:")
async def help_cb(update, ctx):
    q = update.callback_query
    arg = q.data.split(":", 1)[1]
    await q.answer()
    if arg == "close":
        await q.message.delete()
    elif arg == "back":
        await _show(q, ctx, HELP_HEADER, help_markup())
    elif arg in HELP and arg not in HIDDEN:
        await _show(q, ctx, help_text(arg), Markup([[sbtn("ʙᴀᴄᴋ", "primary", callback_data="help:back")]]))


@command("help")
async def cmd_help(update, ctx):
    if update.effective_chat.type != ChatType.PRIVATE:
        kb = Markup([[sbtn("ʜєʟᴘ", "primary", url=f"https://t.me/{ctx.bot.username}?start=help")]])
        return await reply(update, "ᴄᴏɴᴛᴀᴄᴛ ᴍє ɪɴ ᴘʀɪᴠᴀᴛє ꜰᴏʀ ᴛʜє ꜰᴜʟʟ ᴄᴏᴍᴍᴀɴᴅ ʟɪꜱᴛ.", reply_markup=kb)
    await reply(update, HELP_HEADER, reply_markup=help_markup())


def start_content(ctx, user, custom):
    sc = smallcaps
    e = lambda s: emo(s, custom)
    bot = esc(ctx.bot.first_name or "Lisa")
    text = (f"👋 <b>ʜєʏ ~ {mention(user.id, user.first_name)} / ‹3, ɪ'ᴍ</b>\n"
            f"<b>{bot}</b>\n\n"
            f"{e('reports')} <b>ʙᴀɴ • ᴍᴜᴛє • ᴡᴀʀɴ • ʟᴏᴄᴋ • ꜰɪʟᴛєʀ</b>\n"
            "<b>ᴋєєᴘ ʏᴏᴜʀ ɢʀᴏᴜᴘ ᴄʟєᴀɴ &amp; ꜱᴀꜰє 24/7.</b>\n\n"
            "<blockquote>"
            f"{e('moderation')} <b>ᴍᴏᴅєʀᴀᴛɪᴏɴ</b>: ʙᴀɴ, ᴍᴜᴛє, ᴋɪᴄᴋ, ᴡᴀʀɴ\n"
            f"{e('locks')} <b>ʟᴏᴄᴋꜱ &amp; ꜰɪʟᴛєʀꜱ</b>: 24 ʟᴏᴄᴋ ᴛʏᴘєꜱ, ᴋєʏᴡᴏʀᴅ ꜰɪʟᴛєʀꜱ\n"
            f"{e('biolink')} <b>ʙɪᴏʟɪɴᴋ</b>: ʙʟᴏᴄᴋꜱ ᴜꜱєʀꜱ ᴡɪᴛʜ ᴀ ʟɪɴᴋ ɪɴ ᴛʜєɪʀ ʙɪᴏ\n"
            f"{e('nsfw')} <b>ɴꜱꜰᴡ</b>: ʀємᴏᴠєꜱ ᴀᴅᴜʟᴛ ᴛєxᴛ, ɪᴍᴀɢєꜱ ᴀɴᴅ ꜱᴛɪᴄᴋєʀꜱ\n"
            f"{e('welcome')} <b>ᴡєʟᴄᴏᴍє</b>: ᴛєxᴛ ᴏʀ ᴍєᴅɪᴀ ᴡɪᴛʜ ʙᴜᴛᴛᴏɴꜱ\n"
            f"{e('notes')} <b>ɴᴏᴛєꜱ &amp; ʀᴜʟєꜱ</b>: ꜱᴀᴠє ᴏɴᴄє, ꜱʜᴀʀє ᴀɴʏᴛɪᴍє\n"
            f"{e('federation')} <b>ꜰєᴅєʀᴀᴛɪᴏɴꜱ</b>: ʙᴀɴ ᴀ ᴜꜱєʀ ɪɴ ᴍᴀɴʏ ɢʀᴏᴜᴘꜱ\n"
            f"{e('reports')} <b>ʀєᴘᴏʀᴛꜱ</b>: ᴄᴀʟʟ ᴛʜє ᴀᴅᴍɪɴꜱ ᴡɪᴛʜ @admin"
            "</blockquote>\n\n"
            f"{e('spark')} <b>ᴀᴅᴅ ᴍє ᴛᴏ ʏᴏᴜʀ ɢʀᴏᴜᴘ &amp; ɢɪᴠє ᴍє ᴅєʟєᴛє ᴍєꜱꜱᴀɢєꜱ &amp; ʀєꜱᴛʀɪᴄᴛ ᴍєᴍʙєʀꜱ ʀɪɢʜᴛꜱ.</b>")
    add = f"https://t.me/{ctx.bot.username}?startgroup=true&admin=delete_messages+restrict_members+pin_messages+invite_users"
    ic = lambda s: emo_icon(s, custom)
    rows = [[sbtn("➕ ᴀᴅᴅ ᴍє ɪɴ ʏᴏᴜʀ ɢʀᴏᴜᴘ ➕", "success", url=add)]]
    row2 = []
    if UPDATE_URL:
        row2.append(sbtn("📢 ᴜᴘᴅᴀᴛє", "primary", url=UPDATE_URL))
    row2.append(sbtn("💁 ꜱᴜᴘᴘᴏʀᴛ", "primary", url=SUPPORT_URL))
    rows.append(row2)
    rows.append([sbtn("📚 ʜєʟᴘ ᴀɴᴅ ᴄᴏᴍᴍᴀɴᴅꜱ", "success", callback_data="help:back")])
    return text, Markup(rows)


@command("start")
async def cmd_start(update, ctx):
    user, chat = update.effective_user, update.effective_chat
    if chat.type != ChatType.PRIVATE:
        return await reply(update, "ɪ'ᴍ ᴀʟɪᴠє! ᴜꜱє /help ɪɴ ᴘʀɪᴠᴀᴛє ᴛᴏ ꜱєє ᴡʜᴀᴛ ɪ ᴄᴀɴ ᴅᴏ.")
    payload = ctx.args[0] if ctx.args else ""
    # Logger: every /start in private is reported, as many times as the user presses it
    uname = f"@{esc(user.username)}" if user.username else "—"
    await send_log(ctx.bot, f"👤 <b>User started the bot</b>\n"
                            f"Name: {mention(user.id, user.full_name)}\n"
                            f"Username: {uname}\n"
                            f"ID: <code>{user.id}</code>" + (f"\nPayload: <code>{esc(payload)}</code>" if payload else ""),
                   photo=await user_photo(ctx.bot, user.id))
    if payload == "help":
        return await reply(update, HELP_HEADER, reply_markup=help_markup())
    if payload.startswith("rules_"):
        cid = payload[6:]
        rules = db.get(f"c:{cid}", "rules")
        if not rules:
            return await reply(update, "ᴛʜɪꜱ ᴄʜᴀᴛ ʜᴀꜱ ɴᴏ ʀᴜʟєꜱ ꜱєᴛ ʏєᴛ.")
        txt, kb = build_message(rules)
        return await reply(update, "<b>ʀᴜʟєꜱ</b>\n\n" + txt, reply_markup=kb)
    custom = bool(emoji_ids())                           # premium emojis are set: try them first
    text, kb = start_content(ctx, user, custom)
    img = START_IMAGE
    if not img:                                           # the bot's own profile picture, looked up once
        if "start_photo" not in ctx.bot_data:
            ctx.bot_data["start_photo"] = await user_photo(ctx.bot, ctx.bot.id) or ""
        img = ctx.bot_data["start_photo"]
    for use_custom in ((True, False) if custom else (False,)):    # premium emojis first, then plain emojis
        text, kb = start_content(ctx, user, use_custom)
        for pic in ((img, "") if img else ("",)):                  # then the picture, then plain text
            try:
                if pic:
                    return await update.effective_message.reply_photo(pic, caption=text, reply_markup=kb)
                return await reply(update, text, reply_markup=kb)
            except Exception:
                log.warning("start message failed (premium emojis: %s, picture: %s)", use_custom, bool(pic), exc_info=True)
                if pic and not use_custom:
                    ctx.bot_data["start_photo"] = ""               # do not try this picture again
