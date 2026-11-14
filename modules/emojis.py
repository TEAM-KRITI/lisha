"""Owner-only /setemoji: choose the premium (animated) emojis used in the /start message and its buttons.

Telegram only lets a bot send custom emojis when the bot owner has Telegram Premium (or the bot bought extra
usernames on Fragment). Everybody sees them; Premium users see them animated, others see the normal emoji."""
from config import SUDO
from core import EMOJI_SLOTS, command, db, emoji_ids, esc, register_help, reply

register_help('owner', [
    ('setemoji', 'ᴏᴡɴᴇʀ ᴏɴʟʏ. /setemoji &lt;slot&gt; [&lt;slot&gt; ...] ꜰᴏʟʟᴏᴡᴇᴅ ʙʏ ᴛʜᴇ ꜱᴀᴍᴇ ɴᴜᴍʙᴇʀ ᴏꜰ ᴘʀᴇᴍɪᴜᴍ ᴇᴍᴏᴊɪꜱ (ᴏʀ ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴍᴇꜱꜱᴀɢᴇ '
                 'ᴛʜᴀᴛ ʜᴀꜱ ᴛʜᴇᴍ). /setemoji all = ᴇᴠᴇʀʏ ꜱʟᴏᴛ, ɪɴ ᴛʜᴇ ᴏʀᴅᴇʀ ᴏꜰ /emojis'),
    ('emojis', 'ᴏᴡɴᴇʀ ᴏɴʟʏ. ꜱʜᴏᴡ ᴛʜᴇ ᴇᴍᴏᴊɪ ꜱʟᴏᴛꜱ ᴀɴᴅ ᴡʜɪᴄʜ ᴏɴᴇꜱ ʜᴀᴠᴇ ᴀ ᴘʀᴇᴍɪᴜᴍ ᴇᴍᴏᴊɪ'),
    ('resetemoji', 'ᴏᴡɴᴇʀ ᴏɴʟʏ. /resetemoji &lt;slot&gt; ᴏʀ /resetemoji all'),
])


def custom_ids(msg):
    """Custom emoji ids in a message, in the order they were written."""
    ents = [e for e in (msg.entities or msg.caption_entities or []) if e.type == "custom_emoji"]
    return [e.custom_emoji_id for e in sorted(ents, key=lambda e: e.offset)]


@command("emojis")
async def cmd_emojis(update, ctx):
    if update.effective_user.id not in SUDO:
        return
    cur = emoji_ids()
    lines = [f"{n}. <code>{s}</code> {fb} — {'✅ ᴘʀᴇᴍɪᴜᴍ ᴇᴍᴏᴊɪ ꜱᴇᴛ' if s in cur else 'ɴᴏʀᴍᴀʟ ᴇᴍᴏᴊɪ'}"
             for n, (s, fb) in enumerate(EMOJI_SLOTS.items(), 1)]
    await reply(update, "<b>ᴇᴍᴏᴊɪ ꜱʟᴏᴛꜱ</b> (ᴜꜱᴇᴅ ɪɴ /start ᴀɴᴅ ɪᴛꜱ ʙᴜᴛᴛᴏɴꜱ)\n\n" + "\n".join(lines) +
                "\n\nᴇxᴀᴍᴘʟᴇ: <code>/setemoji spark moderation</code> ᴀɴᴅ ᴛʜᴇɴ ᴛᴡᴏ ᴘʀᴇᴍɪᴜᴍ ᴇᴍᴏᴊɪꜱ ɪɴ ᴛʜᴇ ꜱᴀᴍᴇ ᴍᴇꜱꜱᴀɢᴇ.\n"
                "ᴏʀ <code>/setemoji all</code> ᴡɪᴛʜ ᴏɴᴇ ᴘʀᴇᴍɪᴜᴍ ᴇᴍᴏᴊɪ ᴘᴇʀ ꜱʟᴏᴛ, ɪɴ ᴛʜᴇ ᴏʀᴅᴇʀ ᴀʙᴏᴠᴇ.")


@command("setemoji")
async def cmd_setemoji(update, ctx):
    msg, user = update.effective_message, update.effective_user
    if user.id not in SUDO:
        return
    words = [w.lower() for w in ctx.args if w.lower() in EMOJI_SLOTS or w.lower() == "all"]
    slots = list(EMOJI_SLOTS) if "all" in words else words
    ids = custom_ids(msg) or (custom_ids(msg.reply_to_message) if msg.reply_to_message else [])
    if not slots or not ids:
        return await reply(update, "ᴜꜱᴀɢᴇ: /setemoji &lt;slot&gt; [&lt;slot&gt; ...] ᴀɴᴅ ᴛʜᴇ ꜱᴀᴍᴇ ɴᴜᴍʙᴇʀ ᴏꜰ <b>ᴘʀᴇᴍɪᴜᴍ ᴇᴍᴏᴊɪꜱ</b> "
                                   "ɪɴ ᴛʜᴇ ᴍᴇꜱꜱᴀɢᴇ (ᴏʀ ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴍᴇꜱꜱᴀɢᴇ ᴛʜᴀᴛ ʜᴀꜱ ᴛʜᴇᴍ). ꜱᴇᴇ /emojis ꜰᴏʀ ᴛʜᴇ ꜱʟᴏᴛꜱ.")
    if len(ids) != len(slots):
        return await reply(update, f"ʏᴏᴜ ɢᴀᴠᴇ {len(slots)} ꜱʟᴏᴛ(ꜱ) ʙᴜᴛ {len(ids)} ᴘʀᴇᴍɪᴜᴍ ᴇᴍᴏᴊɪ(ꜱ). ᴛʜᴇʏ ᴍᴜꜱᴛ ᴍᴀᴛᴄʜ.")
    cur = emoji_ids()
    cur.update(dict(zip(slots, ids)))
    db.put("bot", "emoji", cur)
    await reply(update, f"✅ ꜱᴀᴠᴇᴅ: {', '.join(esc(s) for s in slots)}. ꜱᴇɴᴅ /start ᴛᴏ ꜱᴇᴇ ɪᴛ.\n"
                        "ɪꜰ ʏᴏᴜ ꜱᴛɪʟʟ ꜱᴇᴇ ᴛʜᴇ ɴᴏʀᴍᴀʟ ᴇᴍᴏᴊɪꜱ, ᴛʜᴇ ʙᴏᴛ ᴏᴡɴᴇʀ ɴᴇᴇᴅꜱ ᴛᴇʟᴇɢʀᴀᴍ ᴘʀᴇᴍɪᴜᴍ.")


@command("resetemoji")
async def cmd_resetemoji(update, ctx):
    if update.effective_user.id not in SUDO:
        return
    a = (ctx.args[0].lower() if ctx.args else "")
    cur = emoji_ids()
    if a == "all":
        cur = {}
    elif a in EMOJI_SLOTS:
        cur.pop(a, None)
    else:
        return await reply(update, "ᴜꜱᴀɢᴇ: /resetemoji &lt;slot&gt; ᴏʀ /resetemoji all")
    db.put("bot", "emoji", cur)
    await reply(update, "ᴅᴏɴᴇ, ᴛʜᴇ ɴᴏʀᴍᴀʟ ᴇᴍᴏᴊɪ ɪꜱ ᴜꜱᴇᴅ ᴀɢᴀɪɴ.")
