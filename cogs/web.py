"""Small web server: /health (is the bot online?) and /transcript/... (the "View transcript" button).

Runs when Railway gives the service a domain (it sets PORT). Without a domain the bot still works; transcripts
are then only the .html file in the log channel.
"""
import logging
import os

import discord
from aiohttp import web
from discord.ext import commands

from cogs import transcript as tr

log = logging.getLogger("web")
GONE = "<!doctype html><meta charset=utf-8><title>Not found</title><body style='font:16px system-ui;background:#111;color:#ddd;display:grid;place-items:center;min-height:90vh'><p>This transcript doesn't exist or was deleted.</p>"


class Web(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.runner: web.AppRunner | None = None

    async def cog_load(self):
        port = os.getenv("PORT") or os.getenv("HEALTH_PORT")
        if not port:
            return
        app = web.Application()
        app.router.add_get("/", self.health)
        app.router.add_get("/health", self.health)
        app.router.add_get("/robots.txt", lambda _r: web.Response(text="User-agent: *\nDisallow: /\n"))
        app.router.add_get(r"/transcript/{channel:\d+}/{message:\d+}", self.transcript)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        await web.TCPSite(self.runner, "0.0.0.0", int(port)).start()
        log.info("Web server on port %s", port)

    async def cog_unload(self):
        if self.runner:
            await self.runner.cleanup()

    async def health(self, _request):
        if self.bot.is_ready() and not self.bot.is_closed():
            return web.Response(text=f"ok, {self.bot.latency * 1000:.0f} ms")
        return web.Response(status=503, text="discord not connected")

    async def transcript(self, request: web.Request):
        cid, mid = int(request.match_info["channel"]), int(request.match_info["message"])
        if not tr.check(cid, mid, request.query.get("s", "")):
            return web.Response(text=GONE, content_type="text/html", status=404)
        channel = self.bot.get_channel(cid)
        try:
            msg = await channel.fetch_message(mid) if channel else None
        except discord.HTTPException:
            msg = None
        att = next((a for a in (msg.attachments if msg else []) if a.filename.endswith(".html")), None)
        if msg is None or msg.author != self.bot.user or att is None:
            return web.Response(text=GONE, content_type="text/html", status=404)
        return web.Response(body=await att.read(), content_type="text/html", charset="utf-8", headers={
            "Cache-Control": "private, no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; img-src data: https:; style-src 'unsafe-inline'; "
                                       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})


async def setup(bot: commands.Bot):
    await bot.add_cog(Web(bot))
