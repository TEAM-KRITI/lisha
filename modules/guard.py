"""Shared look of the bio-link and NSFW protection messages: a detection card, a 'Protect' log card and the
Unmute / Add Me / Whitelist This User buttons (admin only). Imported by biolink.py and nsfw.py."""
from telegram import ChatPermissions, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

import db
from config import FOOTER_TEXT, UPDATES_URL
from core import callback, esc, fmt_time, is_admin, log, mention, now, temp_notice

FULL = dict(can_send_messages=True, can_send_polls=True, can_send_other_messages=True, can_add_web_page_previews=True,
            can_invite_users=True, can_send_audios=True, can_send_documents=True, can_send_photos=True,
            can_send_videos=True, can_send_video_notes=True, can_send_voice_notes=True)

# kind -> (settings scope, counter scope, icon, label)
KINDS = {"bio": ("biolink", "bw", "🪪", "ʙɪᴏ"), "nsfw": ("nsfw", "nw", "🔞", "ɴꜱꜰᴡ")}
TEMP_SECONDS = 60          # every card is deleted again after this many seconds

# Button labels. guard_buttons() reads them back from the message, so they live in one place.
BTN_UNMUTE = "🔊 ᴜɴᴍᴜᴛє"
BTN_UNMUTED = "✅ ᴜɴᴍᴜᴛєᴅ"
BTN_WHITELISTED = "✅ ᴡʜɪᴛєʟɪꜱᴛєᴅ"
BTN_WHITELIST = "✅ ᴡʜɪᴛєʟɪꜱᴛ ᴛʜɪꜱ ᴜꜱєʀ"
BTN_ADD = "➕ ᴀᴅᴅ ᴍє"


def _btn(text, style=None, **kw):
    if style:                                           # button colours: Bot API 9.4+, newer Telegram clients
        kw["api_kwargs"] = {"style": style}
    return Btn(text, **kw)


def footer():
    return f'✦ <a href="{esc(UPDATES_URL)}">{esc(FOOTER_TEXT)}</a> ✦'


def buttons(bot, kind, uid, muted=False, unmuted=False, whitelisted=False):
    add = (f"https://t.me/{bot.username}?startgroup=true"
           "&admin=delete_messages+restrict_members+pin_messages+invite_users")
    top = []
    if muted:
        top.append(_btn(BTN_UNMUTE, "danger", callback_data=f"gu:um:{kind}:{uid}"))
    elif unmuted:
        top.append(_btn(BTN_UNMUTED, callback_data="gu:noop"))
    top.append(_btn(BTN_ADD, "success", url=add))
    last = (_btn(BTN_WHITELISTED, callback_data="gu:noop") if whitelisted
            else _btn(BTN_WHITELIST, "primary", callback_data=f"gu:wl:{kind}:{uid}"))
    return Markup([top, [last]])


def bio_card(user, link, n, result):
    return ("<blockquote>🪪 <b>ʙɪᴏ ʟɪɴᴋ ᴅєᴛєᴄᴛєᴅ!</b>\n"
            "🗑 <b>ᴍєꜱꜱᴀɢє ᴅєʟєᴛєᴅ</b> — ʟɪɴᴋ ꜰᴏᴜɴᴅ ɪɴ ʙɪᴏ.\n"
            "🛡 <b>ʀємᴏᴠє ᴛʜє ʙɪᴏ ʟɪɴᴋ ᴏʀ ɢєᴛ ᴡʜɪᴛєʟɪꜱᴛєᴅ!</b>\n\n"
            f"👤 <b>ᴜꜱєʀ:</b> {mention(user.id, user.first_name)}\n"
            f"🪪 <b>ʙɪᴏ ʟɪɴᴋ:</b> {esc(link)}\n"
            f"💀 <b>ᴡᴀʀɴɪɴɢꜱ:</b> {n}\n"
            f"{result}\n\n{footer()}</blockquote>")


def nsfw_card(user, what, n, result=""):
    return ("<blockquote>🔞 <b>ɴꜱꜰᴡ ᴅєᴛєᴄᴛєᴅ!</b>\n"
            "🗑 <b>ᴍєꜱꜱᴀɢє ᴅєʟєᴛєᴅ</b> — ᴀᴅᴜʟᴛ ᴄᴏɴᴛєɴᴛ ꜰᴏᴜɴᴅ.\n"
            "🛡 <b>ᴋєєᴘ ᴛʜє ɢʀᴏᴜᴘ ᴄʟєᴀɴ ᴏʀ ɢєᴛ ᴡʜɪᴛєʟɪꜱᴛєᴅ!</b>\n\n"
            f"👤 <b>ᴜꜱєʀ:</b> {mention(user.id, user.first_name)}\n"
            f"🔞 <b>ᴅєᴛєᴄᴛєᴅ:</b> {esc(what)}\n"
            f"💀 <b>ᴡᴀʀɴɪɴɢꜱ:</b> {n}\n"
            + (f"{result}\n" if result else "") + f"\n{footer()}</blockquote>")


def protect_card(user, kind, match, strike):
    _, _, icon, label = KINDS[kind]
    return ("<blockquote>🛡 <b>ᴘʀᴏᴛєᴄᴛ</b>\n"
            f"<b>ᴜꜱєʀ:</b> {mention(user.id, user.first_name)} (<code>{user.id}</code>)\n"
            f"<b>ᴛʏᴘє:</b> {icon} {label}\n"
            f"<b>ᴍᴀᴛᴄʜ:</b> {esc(match)}\n"
            f"<b>ꜱᴛʀɪᴋє:</b> {strike}\n"
            "<b>ꜱᴛᴀᴛᴜꜱ:</b> ✅ ᴘʀᴏᴛєᴄᴛɪᴏɴ ᴀᴄᴛɪᴠє\n"
            f"<b>ᴛɪᴍє:</b> {fmt_time(now())}</blockquote>")


async def send_cards(ctx, chat, user, kind, card, protect, muted=False):
    """Detection card (with buttons) followed by the Protect card. Both are deleted after TEMP_SECONDS (1 minute)."""
    kb = buttons(ctx.bot, kind, user.id, muted=muted)
    try:
        await temp_notice(ctx, chat.id, card, TEMP_SECONDS, reply_markup=kb)
        await temp_notice(ctx, chat.id, protect, TEMP_SECONDS)
    except Exception:
        log.exception("could not send the protection card in %s", chat.id)


async def _restore(ctx, chat_id, uid):
    """Give a muted user the group's normal permissions back."""
    try:
        perms = (await ctx.bot.get_chat(chat_id)).permissions
    except Exception:
        perms = None
    await ctx.bot.restrict_chat_member(chat_id, uid, perms or ChatPermissions(**FULL))


@callback(r"^gu:")
async def guard_buttons(update, ctx):
    q = update.callback_query
    parts = q.data.split(":")
    if parts[1] == "noop":
        return await q.answer()
    chat = q.message.chat
    if not await is_admin(chat, q.from_user.id, ctx):
        return await q.answer("ᴏɴʟʏ ᴀᴅᴍɪɴꜱ ᴄᴀɴ ᴜꜱє ᴛʜɪꜱ ʙᴜᴛᴛᴏɴ.", show_alert=True)
    kind, uid = parts[2], int(parts[3])
    if kind not in KINDS:
        return await q.answer()
    scope, counter = KINDS[kind][0], KINDS[kind][1]
    labels = [b.text for row in q.message.reply_markup.inline_keyboard for b in row]
    was_muted, was_whitelisted = BTN_UNMUTE in labels, BTN_WHITELISTED in labels
    if parts[1] == "um":
        try:
            await _restore(ctx, chat.id, uid)
        except Exception:
            return await q.answer("ɪ ᴄᴏᴜʟᴅɴ'ᴛ ᴜɴᴍᴜᴛє. ᴄʜєᴄᴋ ᴍʏ ʀєꜱᴛʀɪᴄᴛ-ᴍєᴍʙєʀꜱ ʀɪɢʜᴛ.", show_alert=True)
        await q.answer("ᴜɴᴍᴜᴛєᴅ!")
        kb = buttons(ctx.bot, kind, uid, unmuted=True, whitelisted=was_whitelisted)
    else:                                                # wl = whitelist
        cfg = db.get(f"c:{chat.id}", scope, {})
        allow = cfg.setdefault("allow", [])
        if uid not in allow:
            allow.append(uid)
        db.put(f"c:{chat.id}", scope, cfg)
        db.delete(f"{counter}:{chat.id}", uid)
        if was_muted:
            try:
                await _restore(ctx, chat.id, uid)
            except Exception:
                log.warning("whitelist: could not unmute %s in %s", uid, chat.id)
        await q.answer("ᴡʜɪᴛєʟɪꜱᴛєᴅ!")
        kb = buttons(ctx.bot, kind, uid, unmuted=was_muted or BTN_UNMUTED in labels, whitelisted=True)
    try:
        await q.edit_message_reply_markup(kb)
    except Exception:
        pass
