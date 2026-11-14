"""Premium-user captcha: Telegram Premium members must boost the group N times before they can chat.

Flow: a Premium user joins -> muted + captcha message with [Boost] and [Verify] buttons ->
the user boosts the group -> presses Verify -> the bot checks getUserChatBoosts -> unmutes.

Needs: the bot is an admin of the group (can restrict members) -> required by getUserChatBoosts too.
Commands (admins): /premiumcaptcha on|off, /premiumboosts <1-10>
"""
import db
from telegram import ChatPermissions, InlineKeyboardMarkup as Markup
from telegram.constants import ParseMode

from core import callback, command, esc, log, mention, register_help, reply, sbtn, smallcaps, target, watcher

DEFAULT_BOOSTS = 4

register_help('captcha', [
    ('premiumcaptcha', 'Premium users must boost the group to chat: /premiumcaptcha on|off'),
    ('premiumboosts', 'How many boosts a Premium user must give: /premiumboosts &lt;1-10&gt; (default 4)'),
])


# ---------- settings ----------
def _cfg(chat_id):
    return {"on": db.get(f"pcap_cfg:{chat_id}", "on"), "n": db.get(f"pcap_cfg:{chat_id}", "n")}


def enabled(chat_id):
    v = db.get(f"pcap_cfg:{chat_id}", "on")
    return True if v is None else bool(int(v))          # ON by default


def needed(chat_id):
    v = db.get(f"pcap_cfg:{chat_id}", "n")
    try:
        return min(10, max(1, int(v)))
    except (TypeError, ValueError):
        return DEFAULT_BOOSTS


@command("premiumcaptcha")
async def cmd_premiumcaptcha(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    arg = (ctx.args[0].lower() if ctx.args else "")
    if arg not in ("on", "off", "yes", "no"):
        state = "ᴏɴ" if enabled(chat.id) else "ᴏꜰꜰ"
        return await reply(update, f"ᴘʀємɪᴜᴍ ᴄᴀᴘᴛᴄʜᴀ ɪꜱ <b>{state}</b> ({needed(chat.id)} boosts).\nUsage: /premiumcaptcha on|off")
    db.put(f"pcap_cfg:{chat.id}", "on", 1 if arg in ("on", "yes") else 0)
    await reply(update, f"ᴘʀємɪᴜᴍ ᴄᴀᴘᴛᴄʜᴀ ɪꜱ ɴᴏᴡ <b>{'ON' if arg in ('on', 'yes') else 'OFF'}</b>.")


@command("premiumboosts")
async def cmd_premiumboosts(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    if not ctx.args or not ctx.args[0].isdigit() or not 1 <= int(ctx.args[0]) <= 10:
        return await reply(update, f"Usage: /premiumboosts &lt;1-10&gt;  (now: {needed(chat.id)})")
    db.put(f"pcap_cfg:{chat.id}", "n", int(ctx.args[0]))
    await reply(update, f"Premium users must now give <b>{int(ctx.args[0])}</b> boost(s).")


# ---------- message ----------
def _boost_url(chat):
    if chat.username:
        return f"https://t.me/{chat.username}?boost"
    return f"https://t.me/boost?c={str(chat.id).replace('-100', '', 1)}"       # private supergroup


def _text(user, have, need):
    sc = smallcaps
    left = max(0, need - have)
    return (f"🛡 <b>#PremiumUser {sc('Captcha Verification!')}</b>\n\n"
            f"ⓘ <b>{sc('User')}</b> - {mention(user.id, user.first_name)}\n"
            f"ⓘ <b>{sc('UserID')}</b> - <code>{user.id}</code>\n"
            f"ⓘ <b>{sc('Status')}</b> - 🔒 Muted (Captcha Pending)\n\n"
            f"💡 <i>You are a Telegram Premium user! In this group, Premium members must give "
            f"<b>{need} boosts</b> to the group using the button below to solve the captcha and chat.</i>\n\n"
            f"📊 <b>Current Boosts:</b> {have}/{need}\n"
            f"🚀 <b>Remaining:</b> {left} more boost(s) needed\n\n"
            f"<i>Click the button below to boost, then click Verify Captcha!</i>")


def _markup(chat, user_id, need):
    return Markup([
        [sbtn(f"🚀 ʙᴏᴏꜱᴛ ᴛʜє ɢʀᴏᴜᴘ ({need} ʙᴏᴏꜱᴛꜱ)", "success", url=_boost_url(chat))],
        [sbtn("🔄 ᴠєʀɪꜰʏ ᴄᴀᴘᴛᴄʜᴀ", "primary", callback_data=f"pcap:{chat.id}:{user_id}")],
    ])


# ---------- join handling ----------
@watcher(5)
async def premium_join_watcher(update, ctx):
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not msg.new_chat_members or chat.type not in ("group", "supergroup"):
        return
    if not enabled(chat.id):
        return
    need = needed(chat.id)
    for user in msg.new_chat_members:
        if user.is_bot or not user.is_premium:
            continue                                   # normal users: handled by the normal captcha / welcome
        try:
            await ctx.bot.restrict_chat_member(chat.id, user.id, ChatPermissions(can_send_messages=False))
            sent = await ctx.bot.send_message(chat.id, _text(user, 0, need), parse_mode=ParseMode.HTML,
                                              reply_markup=_markup(chat, user.id, need))
            db.put(f"pcap:{chat.id}", str(user.id), sent.message_id)
        except Exception:
            log.warning("premium captcha failed in %s for %s (is the bot an admin?)", chat.id, user.id, exc_info=True)


# ---------- verify button ----------
@callback(r"^pcap:")
async def pcap_cb(update, ctx):
    q = update.callback_query
    try:
        _, cid, uid = q.data.split(":")
        cid, uid = int(cid), int(uid)
    except ValueError:
        return await q.answer()
    if q.from_user.id != uid:
        return await q.answer("This captcha is not for you.", show_alert=True)
    need = needed(cid)
    try:
        res = await ctx.bot.get_user_chat_boosts(cid, uid)
        have = len(res.boosts)
    except Exception:
        log.warning("get_user_chat_boosts failed in %s", cid, exc_info=True)
        return await q.answer("Could not check your boosts. Ask an admin to make sure the bot is an admin.", show_alert=True)

    if have < need:
        await q.answer(f"Boosts: {have}/{need}. {need - have} more needed - boost the group first!", show_alert=True)
        try:
            chat = await ctx.bot.get_chat(cid)
            await q.message.edit_text(_text(q.from_user, have, need), parse_mode=ParseMode.HTML,
                                      reply_markup=_markup(chat, uid, need))
        except Exception:
            pass                                       # "message is not modified" etc.
        return

    # enough boosts: give the group's normal permissions back
    try:
        chat = await ctx.bot.get_chat(cid)
        perms = chat.permissions or ChatPermissions(can_send_messages=True, can_send_other_messages=True,
                                                    can_send_polls=True, can_add_web_page_previews=True)
        await ctx.bot.restrict_chat_member(cid, uid, perms)
    except Exception:
        log.warning("unmute after premium captcha failed in %s", cid, exc_info=True)
        return await q.answer("Boosts OK, but I could not unmute you. Please contact an admin.", show_alert=True)
    db.delete(f"pcap:{cid}", str(uid))
    await q.answer("✅ Verified! You can chat now.", show_alert=True)
    try:
        await q.message.delete()
    except Exception:
        pass
