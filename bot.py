"""RevTechX Ticket Bot: PURCHASE panel, purchase tickets, transcripts, ratings, staff stats, welcome/leave, moderation."""
import asyncio
import logging
import os
import re

import discord
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bot")

TOKEN = os.getenv("DISCORD_TOKEN")
# Server ID(s), any separator. When set, commands are registered per server, so they show up instantly
# (in these servers and every server the bot is in or joins later). Empty = global commands (slower to show).
GUILD_IDS = [int(x) for x in re.findall(r"\d{15,21}", os.getenv("GUILD_IDS") or os.getenv("GUILD_ID") or "")]
STATUS = os.getenv("BOT_STATUS") or "📩 PURCHASE to order tweaks"

COGS = ["cogs.general", "cogs.moderation", "cogs.fun", "cogs.welcome", "cogs.revtech", "cogs.ticket_stats", "cogs.web"]


class Bot(commands.Bot):
    def __init__(self, message_content: bool = True, members: bool = True):
        intents = discord.Intents.default()
        intents.members = members                  # welcome/leave, member info (privileged)
        intents.message_content = message_content  # so transcripts include what people typed (privileged)
        super().__init__(command_prefix="!", intents=intents)
        self.tree.error(on_app_command_error)
        self._synced: set[int] = set()

    async def setup_hook(self):
        for cog in COGS:
            await self.load_extension(cog)
            log.info("Loaded %s", cog)
        if not GUILD_IDS:
            synced = await self.tree.sync()
            log.info("Synced %d commands globally (can take a while to show; set GUILD_ID for instant)", len(synced))

    async def sync_guild(self, guild: discord.Guild):
        if not GUILD_IDS or guild.id in self._synced:
            return
        self.tree.copy_global_to(guild=guild)
        try:
            synced = await self.tree.sync(guild=guild)
        except discord.HTTPException as e:
            log.error("Couldn't register commands in %s (%s): %s. Re-invite the bot with the "
                      "'applications.commands' scope.", guild.name, guild.id, e)
            return
        self._synced.add(guild.id)
        log.info("Registered %d commands in %s (%s)", len(synced), guild.name, guild.id)

    async def on_ready(self):
        log.info("Logged in as %s (%s)", self.user, self.user.id)
        await self.change_presence(activity=discord.Game(STATUS))
        for guild in self.guilds:
            await self.sync_guild(guild)

    async def on_guild_join(self, guild: discord.Guild):
        await self.sync_guild(guild)   # commands show up right away in a new server


async def on_app_command_error(interaction: discord.Interaction, error: discord.app_commands.AppCommandError):
    if isinstance(error, discord.app_commands.MissingPermissions):
        msg = "You don't have permission to use this command."
    elif isinstance(error, discord.app_commands.BotMissingPermissions):
        msg = f"I'm missing permissions: {', '.join(error.missing_permissions)}"
    elif isinstance(error, discord.app_commands.CommandOnCooldown):
        msg = f"Slow down, try again in {error.retry_after:.1f}s."
    else:
        log.exception("Command error", exc_info=error)
        msg = "Something went wrong running that command."
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)


async def run(message_content: bool, members: bool):
    async with Bot(message_content, members) as bot:
        await bot.start(TOKEN)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("DISCORD_TOKEN missing: copy .env.example to .env and fill it in (or set it on Railway).")
    # Start with both privileged intents; if one is switched off in the Developer Portal, drop it so the bot
    # still comes online. Turn them on: Developer Portal -> Bot -> SERVER MEMBERS + MESSAGE CONTENT INTENT -> Save.
    for content, members, warning in [
        (True, True, None),
        (False, True, "MESSAGE CONTENT INTENT is off: transcripts will show (empty message) until you turn it on."),
        (False, False, "SERVER MEMBERS INTENT is off too: welcome/leave messages won't work until you turn both on."),
    ]:
        if warning:
            log.warning(warning)
        try:
            asyncio.run(run(content, members))
            break
        except discord.PrivilegedIntentsRequired:
            continue
