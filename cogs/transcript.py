"""Discord-style HTML transcripts for every ticket type (RevTechX purchase tickets).

build(channel)      reads the whole channel and returns an HTML page that looks like the Discord chat:
                    avatars, names, role colours, times, markdown, mentions, embeds, images and files.
                    Images are copied INTO the file (Discord image links stop working once the ticket is deleted).
send_log(...)       posts the log embed + transcript file, then adds a "View transcript" button that opens it on
                    the website (/transcript/...), with a link signed for that one log message.
Not a cog: imported by the ticket cogs. The website route lives in cogs/web.py.
"""
import base64
import hashlib
import hmac
import html
import io
import logging
import os
import re
from datetime import datetime, timezone

import discord

MAX_IMAGE = 2_000_000        # copy images up to 2 MB each into the file ...
MAX_IMAGES_TOTAL = 6_000_000  # ... and 6 MB in total (Discord's upload limit for bots is 10 MB)
GROUP_SECONDS = 7 * 60        # same author within 7 min = one message group, like Discord
IMAGE_EXT = re.compile(r"\.(png|jpe?g|gif|webp)$", re.I)


# ---------- links ----------

def _key() -> bytes:
    seed = os.getenv("TRANSCRIPT_SECRET") or os.getenv("DISCORD_TOKEN") or "dev"
    return hashlib.sha256(b"transcript:" + seed.encode()).digest()


def sign(channel_id: int, message_id: int) -> str:
    return hmac.new(_key(), f"{channel_id}:{message_id}".encode(), hashlib.sha256).hexdigest()[:32]


def check(channel_id: int, message_id: int, sig: str) -> bool:
    return hmac.compare_digest(sig or "", sign(channel_id, message_id))


def site_base() -> str | None:
    if os.getenv("SITE_URL"):
        return os.getenv("SITE_URL").rstrip("/")
    if os.getenv("RAILWAY_PUBLIC_DOMAIN"):
        return "https://" + os.getenv("RAILWAY_PUBLIC_DOMAIN").strip("/")
    return None


def view_url(channel_id: int, message_id: int) -> str | None:
    base = site_base()
    return f"{base}/transcript/{channel_id}/{message_id}?s={sign(channel_id, message_id)}" if base else None


# ---------- markdown ----------

def _fmt_time(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%d %b %Y %H:%M UTC")


class Renderer:
    def __init__(self, guild: discord.Guild):
        self.guild = guild
        self.names: dict[int, str] = {}   # everyone seen in the ticket (works even if they left the server)

    def mention(self, kind: str, raw: int) -> str:
        if kind in ("@", "@!"):
            mem = self.guild.get_member(raw)
            name = mem.display_name if mem else self.names.get(raw, "unknown-user")
            return f'<span class="mention">@{html.escape(name)}</span>'
        if kind == "@&":
            role = self.guild.get_role(raw)
            return f'<span class="mention">@{html.escape(role.name if role else "deleted-role")}</span>'
        ch = self.guild.get_channel(raw)
        return f'<span class="mention">#{html.escape(ch.name if ch else "deleted-channel")}</span>'

    def md(self, text: str) -> str:
        if not text:
            return ""
        blocks = []

        def keep(s: str) -> str:
            blocks.append(s)
            return f"\x00{len(blocks) - 1}\x00"

        t = html.escape(text, quote=False)
        t = re.sub(r"```(?:\w+\n)?(.*?)```", lambda m: keep(f"<pre>{m.group(1).strip(chr(10))}</pre>"), t, flags=re.S)
        t = re.sub(r"`([^`\n]+)`", lambda m: keep(f"<code>{m.group(1)}</code>"), t)
        t = re.sub(r"&lt;(@!?|@&amp;|#)(\d{15,20})&gt;",
                   lambda m: keep(self.mention(m.group(1).replace("&amp;", "&"), int(m.group(2)))), t)
        t = re.sub(r"&lt;a?:(\w+):(\d+)&gt;", lambda m: keep(
            f'<img class="emoji" alt=":{m.group(1)}:" title=":{m.group(1)}:" '
            f'src="https://cdn.discordapp.com/emojis/{m.group(2)}.webp?size=44">'), t)
        t = re.sub(r"&lt;t:(\d+)(?::\w)?&gt;", lambda m: keep(
            f'<span class="mention">{_fmt_time(datetime.fromtimestamp(int(m.group(1)), timezone.utc))}</span>'), t)
        t = re.sub(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)", lambda m: keep(
            f'<a href="{m.group(2)}" rel="noopener noreferrer" target="_blank">{m.group(1)}</a>'), t)
        t = re.sub(r"(?<![\"=])(https?://[^\s<]+)", lambda m: keep(
            f'<a href="{m.group(1)}" rel="noopener noreferrer" target="_blank">{m.group(1)}</a>'), t)
        t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t, flags=re.S)
        t = re.sub(r"__(.+?)__", r"<u>\1</u>", t, flags=re.S)
        t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"<i>\1</i>", t, flags=re.S)
        t = re.sub(r"~~(.+?)~~", r"<s>\1</s>", t, flags=re.S)
        t = re.sub(r"\|\|(.+?)\|\|", r'<span class="spoiler">\1</span>', t, flags=re.S)
        t = re.sub(r"^#{1,3} (.+)$", r'<span class="h">\1</span>', t, flags=re.M)
        t = re.sub(r"^-# (.+)$", r'<span class="small">\1</span>', t, flags=re.M)
        t = re.sub(r"^&gt; ?(.*)$", r'<span class="quote">\1</span>', t, flags=re.M)
        t = t.replace("\n", "<br>")
        t = re.sub(r'(<span class="(?:quote|h|small)">.*?</span>)<br>', r"\1", t)   # block lines already break
        return re.sub(r"\x00(\d+)\x00", lambda m: blocks[int(m.group(1))], t)


# ---------- page ----------

CSS = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#313338;color:#dbdee1;font:16px/1.375 "gg sans","Noto Sans","Helvetica Neue",Helvetica,Arial,sans-serif}
a{color:#00a8fc;text-decoration:none}a:hover{text-decoration:underline}
header{display:flex;gap:16px;align-items:center;padding:20px 24px;background:#2b2d31;border-bottom:1px solid #1f2023}
header img,header .ph{width:64px;height:64px;border-radius:16px;flex:none;background:#5865f2;display:grid;place-items:center;font-weight:800;font-size:26px;color:#fff;object-fit:cover}
header h1{margin:0;font-size:20px;color:#f2f3f5}
header .meta{color:#949ba4;font-size:14px;margin-top:4px}
.stats{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.stats span{background:#1e1f22;border-radius:4px;padding:3px 8px;font-size:12px;color:#b5bac1}
.chan{padding:22px 16px 8px 72px;border-bottom:1px solid #3f4147;margin-bottom:8px}
.chan h2{margin:0;font-size:28px;color:#f2f3f5}.chan p{margin:6px 0 0;color:#b5bac1}
.group{display:flex;gap:16px;padding:2px 48px 2px 16px;margin-top:16px}
.group:hover{background:#2e3035}
.avatar{width:40px;height:40px;border-radius:50%;flex:none;margin-top:2px;background:#5865f2;object-fit:cover}
.body{min-width:0;flex:1}
.who{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.name{font-weight:600;color:#f2f3f5}
.tag{background:#5865f2;color:#fff;font-size:10px;font-weight:600;border-radius:3px;padding:1px 4px;text-transform:uppercase;position:relative;top:-1px}
.time{color:#949ba4;font-size:12px}
.msg{padding:1px 0;overflow-wrap:anywhere;white-space:normal}
.msg .edited{color:#949ba4;font-size:10px;margin-left:4px}
code{background:#2b2d31;border-radius:3px;padding:0 3px;font:14px Consolas,"Courier New",monospace}
pre{background:#2b2d31;border:1px solid #1e1f22;border-radius:4px;padding:8px;margin:4px 0;font:14px Consolas,"Courier New",monospace;white-space:pre-wrap;max-width:90%}
.mention{background:rgba(88,101,242,.3);color:#c9cdfb;border-radius:3px;padding:0 2px;font-weight:500}
.quote{display:block;border-left:4px solid #4e5058;padding-left:10px}
.h{display:block;font-size:20px;font-weight:700;color:#f2f3f5;margin:6px 0 2px}
.small{display:block;font-size:13px;color:#949ba4}
.spoiler{background:#1e1f22;color:#1e1f22;border-radius:3px}.spoiler:hover{color:#dbdee1}
.emoji{width:22px;height:22px;vertical-align:-5px}
.embed{display:flex;max-width:520px;background:#2b2d31;border-radius:4px;margin-top:6px;overflow:hidden}
.embed .bar{width:4px;flex:none;background:#1e1f22}
.embed .in{padding:10px 16px 14px 12px;min-width:0;flex:1;display:grid;grid-template-columns:1fr auto;gap:0 16px}
.embed .main{min-width:0}
.embed .author{display:flex;align-items:center;gap:8px;font-size:14px;font-weight:600;color:#f2f3f5;margin-top:4px}
.embed .author img{width:24px;height:24px;border-radius:50%}
.embed .title{font-weight:600;color:#f2f3f5;margin-top:6px}
.embed .desc{font-size:14px;margin-top:6px}
.fields{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:8px}
.field{grid-column:1/-1;font-size:14px;min-width:0}.field.inline{grid-column:auto}
.field .fn{font-weight:600;color:#f2f3f5;margin-bottom:2px}
.embed .thumb{width:80px;height:80px;border-radius:4px;object-fit:cover;margin-top:8px}
.embed .image{max-width:100%;border-radius:4px;margin-top:12px;display:block}
.embed .foot{display:flex;align-items:center;gap:8px;font-size:12px;color:#949ba4;margin-top:8px}
.embed .foot img{width:20px;height:20px;border-radius:50%}
.att img{max-width:min(400px,100%);max-height:350px;border-radius:8px;margin-top:6px;display:block}
.file{display:inline-flex;align-items:center;gap:10px;background:#2b2d31;border:1px solid #1e1f22;border-radius:8px;padding:10px 14px;margin-top:6px;max-width:100%}
.file b{display:block;color:#00a8fc;font-weight:500;word-break:break-all}.file span{font-size:12px;color:#949ba4}
.buttons{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}
.buttons span{background:#4e5058;color:#fff;border-radius:3px;padding:4px 14px;font-size:14px;font-weight:500}
.sys{color:#949ba4;font-size:14px;padding:6px 16px 6px 72px;margin-top:8px}
footer{overflow-wrap:anywhere;color:#949ba4;font-size:13px;text-align:center;padding:30px 16px 40px;border-top:1px solid #3f4147;margin-top:24px}
@media(max-width:600px){.group{padding:2px 12px}.chan,.sys{padding-left:16px}.fields{grid-template-columns:1fr}.embed .in{grid-template-columns:1fr}}
"""


def _color(c) -> str:
    v = getattr(c, "value", c) if c else 0
    return f"#{v:06x}" if v else "#1e1f22"


def _size(n: int) -> str:
    return f"{n / 1_048_576:.1f} MB" if n >= 1_048_576 else f"{max(1, n // 1024)} KB"


async def build(ch: discord.TextChannel, title: str | None = None) -> tuple[bytes, int, list[str]]:
    """(html bytes, message count, participant names) for the whole channel."""
    guild, r = ch.guild, Renderer(ch.guild)
    budget = MAX_IMAGES_TOTAL
    groups, last, count = [], None, 0
    people: dict[int, tuple[str, int]] = {}

    async def image(att: discord.Attachment) -> str | None:
        nonlocal budget
        if att.size > MAX_IMAGE or att.size > budget:
            return None
        try:
            data = await att.read()
        except discord.HTTPException:
            return None
        budget -= len(data)
        mime = att.content_type or "image/png"
        return f"data:{mime};base64,{base64.b64encode(data).decode()}"

    messages = [m async for m in ch.history(limit=None, oldest_first=True)]
    for m in messages:
        for u in [m.author, *getattr(m, "mentions", [])]:
            r.names.setdefault(u.id, getattr(u, "display_name", u.name))
    for m in messages:
        count += 1
        a = m.author
        name, cnt = people.get(a.id, (getattr(a, "display_name", a.name), 0))
        people[a.id] = (name, cnt + 1)
        if m.type not in (discord.MessageType.default, discord.MessageType.reply, discord.MessageType.chat_input_command):
            groups.append(f'<div class="sys">📌 {html.escape(m.system_content or str(m.type))} · {_fmt_time(m.created_at)}</div>')
            last = None
            continue
        parts = []
        if m.content:
            edited = '<span class="edited">(edited)</span>' if m.edited_at else ""
            parts.append(f'<div class="msg">{r.md(m.content)}{edited}</div>')
        for e in m.embeds:
            parts.append(_embed(e, r))
        for att in m.attachments:
            src = await image(att) if (att.content_type or "").startswith("image/") or IMAGE_EXT.search(att.filename) else None
            if src:
                parts.append(f'<div class="att"><img src="{src}" alt="{html.escape(att.filename)}"></div>')
            else:
                parts.append(f'<div class="file">📎<div><b>{html.escape(att.filename)}</b><span>{_size(att.size)} · '
                             f'link expires after the ticket is deleted</span></div></div>')
        labels = [c.label for row in m.components for c in getattr(row, "children", []) if getattr(c, "label", None)]
        if labels:
            parts.append('<div class="buttons">' + "".join(f"<span>{html.escape(x)}</span>" for x in labels) + "</div>")
        if not parts:
            parts.append('<div class="msg"><i>(empty message)</i></div>')
        same = last and last[0] == a.id and (m.created_at - last[1]).total_seconds() < GROUP_SECONDS
        if same:
            groups[-1] = groups[-1].replace("<!--more-->", "".join(parts) + "<!--more-->")
        else:
            color = getattr(getattr(a, "color", None), "value", 0)
            rgb = ((color >> 16) & 255, (color >> 8) & 255, color & 255)
            readable = color and (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) > 70   # very dark role colours vanish on the dark page
            style = f' style="color:#{color:06x}"' if readable else ""
            tag = '<span class="tag">Bot</span>' if a.bot else ""
            groups.append(
                f'<div class="group"><img class="avatar" src="{html.escape(a.display_avatar.url)}" alt="">'
                f'<div class="body"><div class="who"><span class="name"{style}>{html.escape(name)}</span>{tag}'
                f'<span class="time">{_fmt_time(m.created_at)}</span></div>{"".join(parts)}<!--more--></div></div>')
        last = (a.id, m.created_at)

    icon = (f'<img src="{html.escape(guild.icon.url)}" alt="">' if guild.icon
            else f'<span class="ph">{html.escape(guild.name[:1])}</span>')
    who = sorted(people.values(), key=lambda p: -p[1])
    heading = html.escape(title or f"#{ch.name}")
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>{heading} · {html.escape(guild.name)}</title><style>{CSS}</style></head><body>
<header>{icon}<div><h1>{html.escape(guild.name)}</h1><div class="meta">{heading} · #{html.escape(ch.name)}</div>
<div class="stats"><span>{count} messages</span><span>{len(people)} participants</span>
<span>Opened {_fmt_time(ch.created_at)}</span><span>Closed {_fmt_time(datetime.now(timezone.utc))}</span></div></div></header>
<div class="chan"><h2>#{html.escape(ch.name)}</h2><p>{html.escape(ch.topic.split("|", 1)[-1].strip() if ch.topic else "")}</p></div>
{"".join(groups)}
<footer>Participants: {html.escape(", ".join(f"{n} ({c})" for n, c in who))}<br>Transcript saved by {html.escape(guild.me.display_name)}</footer>
</body></html>"""
    return page.replace("<!--more-->", "").encode("utf-8"), count, [n for n, _ in who]


def _embed(e: discord.Embed, r: Renderer) -> str:
    out = []
    if e.author and e.author.name:
        img = f'<img src="{html.escape(e.author.icon_url)}" alt="">' if e.author.icon_url else ""
        out.append(f'<div class="author">{img}{html.escape(e.author.name)}</div>')
    if e.title:
        inner = (f'<a href="{html.escape(e.url)}" rel="noopener noreferrer" target="_blank">{html.escape(e.title)}</a>'
                 if e.url else r.md(e.title))
        out.append(f'<div class="title">{inner}</div>')
    if e.description:
        out.append(f'<div class="desc">{r.md(e.description)}</div>')
    if e.fields:
        out.append('<div class="fields">' + "".join(
            f'<div class="field{" inline" if f.inline else ""}"><div class="fn">{r.md(f.name)}</div><div>{r.md(f.value)}</div></div>'
            for f in e.fields) + "</div>")
    if e.image and e.image.url:
        out.append(f'<img class="image" src="{html.escape(e.image.url)}" alt="">')
    if (e.footer and e.footer.text) or e.timestamp:
        img = f'<img src="{html.escape(e.footer.icon_url)}" alt="">' if e.footer and e.footer.icon_url else ""
        bits = [html.escape(e.footer.text)] if e.footer and e.footer.text else []
        if e.timestamp:
            bits.append(_fmt_time(e.timestamp))
        out.append(f'<div class="foot">{img}{" • ".join(bits)}</div>')
    thumb = f'<img class="thumb" src="{html.escape(e.thumbnail.url)}" alt="">' if e.thumbnail and e.thumbnail.url else ""
    return (f'<div class="embed"><div class="bar" style="background:{_color(e.color)}"></div>'
            f'<div class="in"><div class="main">{"".join(out)}</div>{thumb}</div></div>')


async def send_log(log: discord.abc.Messageable, embed: discord.Embed, ch: discord.TextChannel, filename: str,
                   title: str | None = None) -> discord.Message:
    """Build the transcript, post it with the log embed, and add a "View transcript" link button.
    Never raises: if the transcript can't be made, the log embed is still posted, so the ticket always gets deleted."""
    try:
        return await _send_log(log, embed, ch, filename, title)
    except Exception:
        logging.getLogger("transcript").exception("Transcript for #%s failed", getattr(ch, "name", "?"))
        embed.add_field(name="Transcript", value="⚠️ Couldn't be saved this time.", inline=False)
        try:
            return await log.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            return None


async def _send_log(log, embed: discord.Embed, ch: discord.TextChannel, filename: str, title: str | None):
    page, count, people = await build(ch, title)
    embed.add_field(name="Messages", value=str(count))
    if people:
        embed.add_field(name="Participants", value=", ".join(people)[:1024], inline=False)
    name = re.sub(r"[^\w.-]", "", filename) or "transcript"
    msg = await log.send(embed=embed, file=discord.File(io.BytesIO(page), filename=f"{name}.html"),
                         allowed_mentions=discord.AllowedMentions.none())
    if (url := view_url(msg.channel.id, msg.id)):
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="View transcript", emoji="📄", url=url))
        try:
            await msg.edit(view=view)
        except discord.HTTPException:
            pass
    return msg
