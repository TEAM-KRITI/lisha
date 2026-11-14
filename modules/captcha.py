"""Premium captcha: a new member who is a Telegram Premium user is muted and must BOOST the group (default 4 boosts)
before they can chat. They press the boost button, boost the group, then press "Verify Captcha".
The bot counts the user's boosts with getUserChatBoosts, so it must be an admin of the group.
Optionally (/captchamode all) every other new member gets a simple "Verify" button captcha.

Commands: /captcha /captchaboosts /captchamode /captchatime /captchapass /captchahelp"""
import asyncio

from telegram import ChatPermissions, InlineKeyboardMarkup as Markup

import db
from core import (callback, command, gbtn, is_admin, join_hook, left_hook, log, mention, register_help,
                  reply, resolve_user, target, temp_notice, user_photo)
from modules.guard import _restore

register_help("captcha", [
    ("captcha", "ꜱʜᴏᴡ ᴛʜᴇ ᴄᴀᴘᴛᴄʜᴀ ꜱᴇᴛᴛɪɴɢꜱ, ᴏʀ ꜱᴡɪᴛᴄʜ ɪᴛ: /captcha on|off. ᴘʀᴇᴍɪᴜᴍ ᴜꜱᴇʀꜱ ᴍᴜꜱᴛ ʙᴏᴏꜱᴛ ᴛʜᴇ ɢʀᴏᴜᴘ ʙᴇꜰᴏʀᴇ ᴛʜᴇʏ ᴄᴀɴ ᴄʜᴀᴛ"),
    ("captchaboosts", "ʜᴏᴡ ᴍᴀɴʏ ʙᴏᴏꜱᴛꜱ ᴀ ᴘʀᴇᴍɪᴜᴍ ᴜꜱᴇʀ ᴍᴜꜱᴛ ɢɪᴠᴇ: /captchaboosts &lt;1-10&gt; (ᴅᴇꜰᴀᴜʟᴛ 4)"),
    ("captchamode", "/captchamode premium = ᴏɴʟʏ ᴘʀᴇᴍɪᴜᴍ ᴜꜱᴇʀꜱ ɢᴇᴛ ᴛʜᴇ ʙᴏᴏꜱᴛ ᴄᴀᴘᴛᴄʜᴀ (ᴅᴇꜰᴀᴜʟᴛ), /captchamode all = ᴇᴠᴇʀʏᴏɴᴇ ɢᴇᴛꜱ ᴀ ᴄᴀᴘᴛᴄʜᴀ (ᴏᴛʜᴇʀꜱ ᴊᴜꜱᴛ ᴘʀᴇꜱꜱ ᴠᴇʀɪꜰʏ)"),
    ("captchatime", "ᴋɪᴄᴋ ᴜꜱᴇʀꜱ ᴡʜᴏ ᴅᴏɴ'ᴛ ꜱᴏʟᴠᴇ ɪᴛ ɪɴ ᴛɪᴍᴇ: /captchatime &lt;minutes&gt; ᴏʀ /captchatime off (ᴅᴇꜰᴀᴜʟᴛ 10)"),
    ("captchapass", "ʟᴇᴛ ᴀ ᴍᴜᴛᴇᴅ ᴜꜱᴇʀ ɪɴ ᴡɪᴛʜᴏᴜᴛ ʙᴏᴏꜱᴛɪɴɢ (ʀᴇᴘʟʏ ᴏʀ ᴜꜱᴇʀ ɪᴅ / @username)"),
    ("captchahelp", "ʜᴏᴡ ᴛʜᴇ ᴘʀᴇᴍɪᴜᴍ ᴄᴀᴘᴛᴄʜᴀ ᴡᴏʀᴋꜱ ᴀɴᴅ ᴡʜᴀᴛ ᴛʜᴇ ʙᴏᴛ ɴᴇᴇᴅꜱ"),
])

DEFAULTS = {"on": False, "boosts": 4, "mode": "premium", "timeout": 10}
PENDING = {}                 # (chat_id, user_id) -> message id of the captcha card
_BG_TASKS = set()


def get_cfg(chat_id):
    cfg = dict(DEFAULTS)
    cfg.update(db.get(f"c:{chat_id}", "captcha", {}) or {})
    return cfg


def save_cfg(chat_id, cfg):
    db.put(f"c:{chat_id}", "captcha", cfg)


async def boosts_of(bot, chat_id, uid):
    """Number of boosts the user currently gives to the chat, or None when the bot cannot read it."""
    try:
        r = await bot.get_user_chat_boosts(chat_id, uid)
        return len(r.boosts)
    except Exception as e:
        log.warning("captcha: could not read boosts of %s in %s: %s", uid, chat_id, e)
        return None


def boost_url(chat):
    if chat.username:
        return f"https://t.me/boost/{chat.username}"
    return f"https://t.me/boost?c={str(chat.id).replace('-100', '', 1)}"


def card_text(user, need, have):
    head = (f"ⓘ <b>ᴜꜱᴇʀ</b> - {mention(user.id, user.first_name)}\n"
            f"ⓘ <b>ᴜꜱᴇʀɪᴅ</b> - <code>{user.id}</code>\n"
            "ⓘ <b>ꜱᴛᴀᴛᴜꜱ</b> - 🔒 ᴍᴜᴛᴇᴅ (ᴄᴀᴘᴛᴄʜᴀ ᴘᴇɴᴅɪɴɢ)\n\n")
    if need:
        left = max(need - have, 0)
        return ("<blockquote>🛡 <b>#ᴘʀᴇᴍɪᴜᴍᴜꜱᴇʀ ᴄᴀᴘᴛᴄʜᴀ ᴠᴇʀɪꜰɪᴄᴀᴛɪᴏɴ!</b>\n\n" + head +
                "💡 <i>ʏᴏᴜ ᴀʀᴇ ᴀ ᴛᴇʟᴇɢʀᴀᴍ ᴘʀᴇᴍɪᴜᴍ ᴜꜱᴇʀ! ɪɴ ᴛʜɪꜱ ɢʀᴏᴜᴘ, ᴘʀᴇᴍɪᴜᴍ ᴍᴇᴍʙᴇʀꜱ ᴍᴜꜱᴛ ɢɪᴠᴇ "
                f"{need} ʙᴏᴏꜱᴛ(ꜱ) ᴛᴏ ᴛʜᴇ ɢʀᴏᴜᴘ ᴜꜱɪɴɢ ᴛʜᴇ ʙᴜᴛᴛᴏɴ ʙᴇʟᴏᴡ ᴛᴏ ꜱᴏʟᴠᴇ ᴛʜᴇ ᴄᴀᴘᴛᴄʜᴀ ᴀɴᴅ ᴄʜᴀᴛ.</i>\n\n"
                f"📊 <b>ᴄᴜʀʀᴇɴᴛ ʙᴏᴏꜱᴛꜱ:</b> {have}/{need}\n"
                f"🚀 <b>ʀᴇᴍᴀɪɴɪɴɢ:</b> {left} ᴍᴏʀᴇ ʙᴏᴏꜱᴛ(ꜱ) ɴᴇᴇᴅᴇᴅ\n\n"
                "<i>ᴄʟɪᴄᴋ ᴛʜᴇ ʙᴜᴛᴛᴏɴ ʙᴇʟᴏᴡ ᴛᴏ ʙᴏᴏꜱᴛ, ᴛʜᴇɴ ᴄʟɪᴄᴋ ᴠᴇʀɪꜰʏ ᴄᴀᴘᴛᴄʜᴀ!</i></blockquote>")
    return ("<blockquote>🛡 <b>ᴄᴀᴘᴛᴄʜᴀ ᴠᴇʀɪꜰɪᴄᴀᴛɪᴏɴ!</b>\n\n" + head +
            "<i>ᴘʀᴇꜱꜱ ᴛʜᴇ ʙᴜᴛᴛᴏɴ ʙᴇʟᴏᴡ ᴛᴏ ᴘʀᴏᴠᴇ ʏᴏᴜ ᴀʀᴇ ɴᴏᴛ ᴀ ʙᴏᴛ ᴀɴᴅ ꜱᴛᴀʀᴛ ᴄʜᴀᴛᴛɪɴɢ.</i></blockquote>")


def card_markup(chat, uid, need):
    rows = []
    if need:
        rows.append([gbtn(f"🚀 ʙᴏᴏꜱᴛ ᴛʜᴇ ɢʀᴏᴜᴘ ({need} ʙᴏᴏꜱᴛꜱ)", "success", url=boost_url(chat))])
    rows.append([gbtn("🔄 ᴠᴇʀɪꜰʏ ᴄᴀᴘᴛᴄʜᴀ", "primary", callback_data=f"cap:v:{uid}:{need}")])
    return Markup(rows)


async def _delete(bot, chat_id, mid):
    try:
        await bot.delete_message(chat_id, mid)
    except Exception:
        pass


async def _expire(bot, chat_id, uid, seconds):
    """Kick (ban + unban) a user who did not solve the captcha in time."""
    await asyncio.sleep(seconds)
    mid = PENDING.pop((chat_id, uid), None)
    if mid is None:
        return
    try:
        await bot.ban_chat_member(chat_id, uid)
        await bot.unban_chat_member(chat_id, uid, only_if_banned=True)
    except Exception as e:
        log.warning("captcha: could not kick %s from %s: %s", uid, chat_id, e)
    await _delete(bot, chat_id, mid)


def _spawn(coro):
    task = asyncio.get_running_loop().create_task(coro)
    _BG_TASKS.add(task)
    task.add_done_callback(_BG_TASKS.discard)


@join_hook(10)
async def captcha_join(update, ctx, u, adder_admin):
    chat = update.effective_chat
    cfg = get_cfg(chat.id)
    if not cfg["on"] or u.is_bot or adder_admin or (chat.id, u.id) in PENDING:
        return
    premium = bool(getattr(u, "is_premium", None))
    if not premium and cfg["mode"] != "all":
        return
    if await is_admin(chat, u.id, ctx):
        return
    need, have = (cfg["boosts"] if premium else 0), 0
    if need:
        have = await boosts_of(ctx.bot, chat.id, u.id)
        if have is None:                      # can't read boosts (bot not admin?): never lock anybody out
            return
        if have >= need:                      # already boosted enough
            return
    try:
        await ctx.bot.restrict_chat_member(chat.id, u.id, ChatPermissions.no_permissions())
    except Exception as e:
        log.warning("captcha: could not mute %s in %s: %s", u.id, chat.id, e)
        return
    text, kb = card_text(u, need, have), card_markup(chat, u.id, need)
    photo, m = await user_photo(ctx.bot, u.id), None
    try:
        if photo:
            try:
                m = await ctx.bot.send_photo(chat.id, photo, caption=text, reply_markup=kb)
            except Exception as e:
                log.warning("captcha: photo failed, sending text only: %s", e)
        if m is None:
            m = await ctx.bot.send_message(chat.id, text, reply_markup=kb)
    except Exception:
        log.exception("captcha: could not send the card in %s", chat.id)
        try:
            await _restore(ctx, chat.id, u.id)           # no card = no way to verify: give the user their rights back
        except Exception:
            pass
        return
    PENDING[(chat.id, u.id)] = m.message_id
    if cfg["timeout"]:
        _spawn(_expire(ctx.bot, chat.id, u.id, int(cfg["timeout"]) * 60))


@left_hook
async def captcha_left(update, ctx, u):
    mid = PENDING.pop((update.effective_chat.id, u.id), None)
    if mid is not None:
        await _delete(ctx.bot, update.effective_chat.id, mid)


@callback(r"^cap:")
async def captcha_button(update, ctx):
    q = update.callback_query
    parts = q.data.split(":")
    chat, user = q.message.chat, q.from_user
    try:
        uid, need = int(parts[2]), int(parts[3])
    except (IndexError, ValueError):
        return await q.answer()
    if user.id != uid:
        return await q.answer("ᴛʜɪꜱ ᴄᴀᴘᴛᴄʜᴀ ɪꜱ ɴᴏᴛ ꜰᴏʀ ʏᴏᴜ.", show_alert=True)
    if need:
        have = await boosts_of(ctx.bot, chat.id, uid)
        if have is None:
            return await q.answer("ɪ ᴄᴀɴ'ᴛ ʀᴇᴀᴅ ʙᴏᴏꜱᴛꜱ ʀɪɢʜᴛ ɴᴏᴡ. ᴀꜱᴋ ᴀɴ ᴀᴅᴍɪɴ ᴛᴏ ᴍᴀᴋᴇ ᴍᴇ ᴀɴ ᴀᴅᴍɪɴ, ᴏʀ ᴛᴏ ᴜꜱᴇ /captchapass ꜰᴏʀ ʏᴏᴜ.",
                                  show_alert=True)
        if have < need:
            await q.answer(f"ʙᴏᴏꜱᴛꜱ: {have}/{need}. ʙᴏᴏꜱᴛ {need - have} ᴍᴏʀᴇ ᴛɪᴍᴇ(ꜱ), ᴛʜᴇɴ ᴘʀᴇꜱꜱ ᴠᴇʀɪꜰʏ ᴄᴀᴘᴛᴄʜᴀ ᴀɢᴀɪɴ.",
                           show_alert=True)
            try:                                              # refresh the counter on the card
                text, kb = card_text(user, need, have), card_markup(chat, uid, need)
                if q.message.photo:
                    await q.edit_message_caption(caption=text, reply_markup=kb)
                else:
                    await q.edit_message_text(text, reply_markup=kb)
            except Exception:
                pass                                          # "message is not modified" etc.
            return
    try:
        await _restore(ctx, chat.id, uid)
    except Exception:
        return await q.answer("ɪ ᴄᴏᴜʟᴅɴ'ᴛ ᴜɴᴍᴜᴛᴇ ʏᴏᴜ. ᴀꜱᴋ ᴀɴ ᴀᴅᴍɪɴ ꜰᴏʀ ʜᴇʟᴘ.", show_alert=True)
    PENDING.pop((chat.id, uid), None)
    await q.answer("✅ ᴄᴀᴘᴛᴄʜᴀ ꜱᴏʟᴠᴇᴅ!")
    await _delete(ctx.bot, chat.id, q.message.message_id)
    await temp_notice(ctx, chat.id, f"✅ {mention(user.id, user.first_name)} ꜱᴏʟᴠᴇᴅ ᴛʜᴇ ᴄᴀᴘᴛᴄʜᴀ"
                                    + (" ᴀɴᴅ ʙᴏᴏꜱᴛᴇᴅ ᴛʜᴇ ɢʀᴏᴜᴘ 🚀. ᴡᴇʟᴄᴏᴍᴇ!" if need else ". ᴡᴇʟᴄᴏᴍᴇ!"), 30)


def _status(cfg):
    return ("🛡 <b>ᴘʀᴇᴍɪᴜᴍ ᴄᴀᴘᴛᴄʜᴀ</b>\n\n"
            f"<b>ꜱᴛᴀᴛᴜꜱ:</b> {'✅ ᴏɴ' if cfg['on'] else '❌ ᴏꜰꜰ'}\n"
            f"<b>ᴍᴏᴅᴇ:</b> {'ᴇᴠᴇʀʏᴏɴᴇ (ᴘʀᴇᴍɪᴜᴍ ᴜꜱᴇʀꜱ ʙᴏᴏꜱᴛ, ᴏᴛʜᴇʀꜱ ᴘʀᴇꜱꜱ ᴠᴇʀɪꜰʏ)' if cfg['mode'] == 'all' else 'ᴘʀᴇᴍɪᴜᴍ ᴜꜱᴇʀꜱ ᴏɴʟʏ'}\n"
            f"<b>ʙᴏᴏꜱᴛꜱ ɴᴇᴇᴅᴇᴅ:</b> {cfg['boosts']}\n"
            f"<b>ᴛɪᴍᴇ ʟɪᴍɪᴛ:</b> {str(cfg['timeout']) + ' ᴍɪɴ' if cfg['timeout'] else 'ᴏꜰꜰ'}\n\n"
            "/captcha on|off · /captchaboosts &lt;1-10&gt; · /captchamode premium|all · /captchatime &lt;min|off&gt; · /captchahelp")


@command("captcha")
async def cmd_captcha(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    cfg = get_cfg(chat.id)
    arg = (ctx.args[0].lower() if ctx.args else "")
    if arg not in ("on", "off"):
        return await reply(update, _status(cfg))
    cfg["on"] = arg == "on"
    save_cfg(chat.id, cfg)
    msg = f"ᴘʀᴇᴍɪᴜᴍ ᴄᴀᴘᴛᴄʜᴀ ɪꜱ ɴᴏᴡ <b>{'ᴏɴ' if cfg['on'] else 'ᴏꜰꜰ'}</b>."
    if cfg["on"]:
        try:
            me = await ctx.bot.get_chat_member(chat.id, ctx.bot.id)
            ok = me.status == "administrator" and getattr(me, "can_restrict_members", False)
        except Exception:
            ok = False
        if not ok:
            msg += ("\n\n⚠️ ɪ ᴀᴍ ɴᴏᴛ ᴀɴ ᴀᴅᴍɪɴ ᴡɪᴛʜ ᴛʜᴇ <b>ʀᴇꜱᴛʀɪᴄᴛ ᴍᴇᴍʙᴇʀꜱ</b> ʀɪɢʜᴛ (ᴀʟꜱᴏ ɢɪᴠᴇ <b>ʙᴀɴ ᴜꜱᴇʀꜱ</b> ꜰᴏʀ ᴛʜᴇ ᴛɪᴍᴇ ʟɪᴍɪᴛ). "
                    "ᴡɪᴛʜᴏᴜᴛ ɪᴛ ɪ ᴄᴀɴ'ᴛ ᴍᴜᴛᴇ ɴᴇᴡ ᴍᴇᴍʙᴇʀꜱ ᴏʀ ᴄᴏᴜɴᴛ ʙᴏᴏꜱᴛꜱ.")
    await reply(update, msg)


@command("captchaboosts")
async def cmd_captchaboosts(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    cfg = get_cfg(chat.id)
    if not ctx.args or not ctx.args[0].isdigit() or not 1 <= int(ctx.args[0]) <= 10:
        return await reply(update, f"ᴜꜱᴀɢᴇ: /captchaboosts &lt;1-10&gt; (ɴᴏᴡ {cfg['boosts']})")
    cfg["boosts"] = int(ctx.args[0])
    save_cfg(chat.id, cfg)
    await reply(update, f"ᴘʀᴇᴍɪᴜᴍ ᴜꜱᴇʀꜱ ᴍᴜꜱᴛ ɴᴏᴡ ɢɪᴠᴇ <b>{cfg['boosts']}</b> ʙᴏᴏꜱᴛ(ꜱ).")


@command("captchamode")
async def cmd_captchamode(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    cfg = get_cfg(chat.id)
    arg = (ctx.args[0].lower() if ctx.args else "")
    if arg not in ("premium", "all"):
        return await reply(update, f"ᴜꜱᴀɢᴇ: /captchamode premium|all (ɴᴏᴡ {cfg['mode']})")
    cfg["mode"] = arg
    save_cfg(chat.id, cfg)
    await reply(update, "ᴏɴʟʏ ᴘʀᴇᴍɪᴜᴍ ᴜꜱᴇʀꜱ ɢᴇᴛ ᴛʜᴇ ᴄᴀᴘᴛᴄʜᴀ." if arg == "premium"
                else "ᴇᴠᴇʀʏᴏɴᴇ ɢᴇᴛꜱ ᴀ ᴄᴀᴘᴛᴄʜᴀ: ᴘʀᴇᴍɪᴜᴍ ᴜꜱᴇʀꜱ ᴍᴜꜱᴛ ʙᴏᴏꜱᴛ, ᴏᴛʜᴇʀ ᴜꜱᴇʀꜱ ᴊᴜꜱᴛ ᴘʀᴇꜱꜱ ᴠᴇʀɪꜰʏ.")


@command("captchatime")
async def cmd_captchatime(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    cfg = get_cfg(chat.id)
    arg = (ctx.args[0].lower() if ctx.args else "")
    if arg in ("off", "0"):
        cfg["timeout"] = 0
    elif arg.isdigit() and 1 <= int(arg) <= 1440:
        cfg["timeout"] = int(arg)
    else:
        return await reply(update, f"ᴜꜱᴀɢᴇ: /captchatime &lt;minutes 1-1440&gt; ᴏʀ off (ɴᴏᴡ {cfg['timeout'] or 'ᴏꜰꜰ'})")
    save_cfg(chat.id, cfg)
    await reply(update, f"ᴛɪᴍᴇ ʟɪᴍɪᴛ: <b>{str(cfg['timeout']) + ' ᴍɪɴ' if cfg['timeout'] else 'ᴏꜰꜰ'}</b>"
                        + ("" if not cfg["timeout"] else " (ᴜꜱᴇʀꜱ ᴡʜᴏ ᴅᴏɴ'ᴛ ꜱᴏʟᴠᴇ ɪᴛ ᴀʀᴇ ʀᴇᴍᴏᴠᴇᴅ, ᴛʜᴇʏ ᴄᴀɴ ᴊᴏɪɴ ᴀɢᴀɪɴ)."))


@command("captchapass")
async def cmd_captchapass(update, ctx):
    chat = await target(update, ctx)
    if not chat:
        return
    found = await resolve_user(update, ctx, ctx.args)
    if not found:
        return
    uid, name, _ = found
    try:
        await _restore(ctx, chat.id, uid)
    except Exception:
        return await reply(update, "ɪ ᴄᴏᴜʟᴅɴ'ᴛ ᴜɴᴍᴜᴛᴇ ᴛʜᴀᴛ ᴜꜱᴇʀ. ᴄʜᴇᴄᴋ ᴍʏ ʀᴇꜱᴛʀɪᴄᴛ ᴍᴇᴍʙᴇʀꜱ ʀɪɢʜᴛ.")
    mid = PENDING.pop((chat.id, uid), None)
    if mid is not None:
        await _delete(ctx.bot, chat.id, mid)
    await reply(update, f"✅ {mention(uid, name)} ɪꜱ ᴀʟʟᴏᴡᴇᴅ ᴛᴏ ᴄʜᴀᴛ ɴᴏᴡ.")


@command("captchahelp")
async def cmd_captchahelp(update, ctx):
    await reply(update,
        "🛡 <b>ᴘʀᴇᴍɪᴜᴍ ᴄᴀᴘᴛᴄʜᴀ — ʜᴇʟᴘ</b>\n\n"
        "<b>ᴡʜᴀᴛ ɪᴛ ᴅᴏᴇꜱ</b>\n"
        "ᴡʜᴇɴ ᴀ ᴛᴇʟᴇɢʀᴀᴍ ᴘʀᴇᴍɪᴜᴍ ᴜꜱᴇʀ ᴊᴏɪɴꜱ, ɪ ᴍᴜᴛᴇ ᴛʜᴇᴍ ᴀɴᴅ ᴘᴏꜱᴛ ᴀ ᴄᴀᴘᴛᴄʜᴀ ᴄᴀʀᴅ (ᴡɪᴛʜ ᴛʜᴇɪʀ ᴘʜᴏᴛᴏ). "
        "ᴛʜᴇʏ ᴍᴜꜱᴛ ʙᴏᴏꜱᴛ ᴛʜᴇ ɢʀᴏᴜᴘ ᴛʜᴇ ꜱᴇᴛ ɴᴜᴍʙᴇʀ ᴏꜰ ᴛɪᴍᴇꜱ (ᴅᴇꜰᴀᴜʟᴛ 4), ᴛʜᴇɴ ᴘʀᴇꜱꜱ <b>ᴠᴇʀɪꜰʏ ᴄᴀᴘᴛᴄʜᴀ</b>. "
        "ɪ ᴄᴏᴜɴᴛ ᴛʜᴇɪʀ ʙᴏᴏꜱᴛꜱ ᴀɴᴅ ᴜɴᴍᴜᴛᴇ ᴛʜᴇᴍ ᴡʜᴇɴ ɪᴛ'ꜱ ᴇɴᴏᴜɢʜ. ᴜꜱᴇʀꜱ ᴡʜᴏ ᴀʟʀᴇᴀᴅʏ ɢᴀᴠᴇ ᴇɴᴏᴜɢʜ ʙᴏᴏꜱᴛꜱ ᴀʀᴇ ɴᴏᴛ ᴍᴜᴛᴇᴅ ᴀᴛ ᴀʟʟ.\n\n"
        "<b>ᴄᴏᴍᴍᴀɴᴅꜱ (ᴀᴅᴍɪɴꜱ)</b>\n"
        "/captcha on|off — ꜱᴡɪᴛᴄʜ ɪᴛ ᴏɴ ᴏʀ ᴏꜰꜰ (ɴᴏ ᴀʀɢᴜᴍᴇɴᴛ ꜱʜᴏᴡꜱ ᴛʜᴇ ꜱᴇᴛᴛɪɴɢꜱ)\n"
        "/captchaboosts &lt;1-10&gt; — ʙᴏᴏꜱᴛꜱ ɴᴇᴇᴅᴇᴅ\n"
        "/captchamode premium|all — ᴘʀᴇᴍɪᴜᴍ ᴜꜱᴇʀꜱ ᴏɴʟʏ, ᴏʀ ᴇᴠᴇʀʏᴏɴᴇ (ᴏᴛʜᴇʀꜱ ᴊᴜꜱᴛ ᴘʀᴇꜱꜱ ᴠᴇʀɪꜰʏ)\n"
        "/captchatime &lt;minutes&gt;|off — ʀᴇᴍᴏᴠᴇ ᴜꜱᴇʀꜱ ᴡʜᴏ ᴅᴏɴ'ᴛ ꜱᴏʟᴠᴇ ɪᴛ ɪɴ ᴛɪᴍᴇ\n"
        "/captchapass — ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴜꜱᴇʀ (ᴏʀ ɢɪᴠᴇ ᴀɴ ɪᴅ) ᴛᴏ ʟᴇᴛ ᴛʜᴇᴍ ɪɴ ᴍᴀɴᴜᴀʟʟʏ\n\n"
        "<b>ꜱᴇᴛᴜᴘ</b>\n"
        "1. ᴍᴀᴋᴇ ᴍᴇ ᴀɴ ᴀᴅᴍɪɴ ᴡɪᴛʜ <b>ʀᴇꜱᴛʀɪᴄᴛ ᴍᴇᴍʙᴇʀꜱ</b> (ᴀɴᴅ <b>ʙᴀɴ ᴜꜱᴇʀꜱ</b> + <b>ᴅᴇʟᴇᴛᴇ ᴍᴇꜱꜱᴀɢᴇꜱ</b>).\n"
        "2. ᴛʜᴇ ɢʀᴏᴜᴘ ᴍᴜꜱᴛ ʙᴇ ᴀ ꜱᴜᴘᴇʀɢʀᴏᴜᴘ ᴡɪᴛʜ ʙᴏᴏꜱᴛꜱ ᴀᴠᴀɪʟᴀʙʟᴇ (ᴛᴇʟᴇɢʀᴀᴍ ʙᴏᴏꜱᴛꜱ ᴡᴏʀᴋ ɪɴ ꜱᴜᴘᴇʀɢʀᴏᴜᴘꜱ ᴀɴᴅ ᴄʜᴀɴɴᴇʟꜱ).\n"
        "3. ꜱᴇɴᴅ /captcha on.\n\n"
        "<i>ᴏɴʟʏ ᴛʜᴇ ᴜꜱᴇʀ ᴏɴ ᴛʜᴇ ᴄᴀʀᴅ ᴄᴀɴ ᴘʀᴇꜱꜱ ɪᴛꜱ ʙᴜᴛᴛᴏɴꜱ. ɪꜰ ɪ ᴄᴀɴ'ᴛ ʀᴇᴀᴅ ʙᴏᴏꜱᴛꜱ ɪ ɴᴇᴠᴇʀ ᴍᴜᴛᴇ ᴀɴʏʙᴏᴅʏ.</i>")
