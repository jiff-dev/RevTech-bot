"""Ticket ratings + staff activity for the RevTechX purchase tickets.

- When a ticket closes, the player gets a DM with 1-5 star buttons. The rating is saved in that server's ticket log
  channel as a small embed, so it survives restarts without a database.
- /staff-stats [days]   claims, closes and average rating per staff member (from the log channel).
- Every Monday the bot posts a weekly staff leaderboard in each ticket log channel.
- The dashboard's Staff page uses collect() too.
"""
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands, tasks

from cogs.ticket_engine import SYSTEMS

MENTION = re.compile(r"<@!?(\d+)>")
RATING_TITLE = "⭐ Rating"
BOARD_TITLE = "🏆 Weekly staff leaderboard"
NO_PINGS = discord.AllowedMentions.none()
LABELS = {1: "Bad", 2: "Meh", 3: "OK", 4: "Good", 5: "Amazing"}


def system_for(prefix: str):
    return next((s for s in SYSTEMS if s.prefix == prefix), None)


class RateButton(discord.ui.DynamicItem[discord.ui.Button],
                 template=r"tr:(?P<p>[a-z]+):(?P<g>\d+):(?P<n>\d+):(?P<s>\d+):(?P<r>[1-5])"):
    def __init__(self, prefix: str, guild_id: int, number: int, staff_id: int, stars: int):
        super().__init__(discord.ui.Button(
            label=f"{stars}", emoji="⭐", style=discord.ButtonStyle.success if stars >= 4 else discord.ButtonStyle.secondary,
            custom_id=f"tr:{prefix}:{guild_id}:{number}:{staff_id}:{stars}"))
        self.prefix, self.guild_id, self.number, self.staff_id, self.stars = prefix, guild_id, number, staff_id, stars

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["p"], int(match["g"]), int(match["n"]), int(match["s"]), int(match["r"]))

    async def callback(self, interaction: discord.Interaction):
        system = system_for(self.prefix)
        guild = interaction.client.get_guild(self.guild_id)
        log = discord.utils.get(guild.text_channels, name=system.cfg.LOG_CHANNEL) if (guild and system) else None
        if log is None:
            return await interaction.response.send_message("Thanks! (The server's log channel is gone, so it wasn't saved.)",
                                                           ephemeral=True)
        n = system.num(self.number)
        e = discord.Embed(title=f"{RATING_TITLE} · Ticket #{n}", color=system.cfg.COLOR, timestamp=discord.utils.utcnow(),
                          description="⭐" * self.stars + "☆" * (5 - self.stars) + f"  **{LABELS[self.stars]}**")
        e.add_field(name="Staff", value=f"<@{self.staff_id}>")
        e.add_field(name="From", value=interaction.user.mention)
        e.add_field(name="Stars", value=str(self.stars))
        await log.send(embed=e, allowed_mentions=NO_PINGS)
        done = interaction.message.embeds[0] if interaction.message.embeds else discord.Embed()
        done.description = f"Thanks! You rated ticket **#{n}** {'⭐' * self.stars} ({LABELS[self.stars]})."
        await interaction.response.edit_message(embed=done, view=None)


def rating_view(prefix: str, guild_id: int, number: int, staff_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for stars in range(1, 6):
        view.add_item(RateButton(prefix, guild_id, number, staff_id, stars))
    return view


def field(e: discord.Embed, name: str) -> str:
    return next((f.value or "" for f in e.fields if f.name == name), "")


def user_id(text: str) -> int | None:
    m = MENTION.search(text or "")
    return int(m[1]) if m else None


async def collect(system, guild: discord.Guild, days: int) -> dict[int, dict]:
    """{staff_id: {claims, closes, ratings: [stars], open}} for the last `days` days, read from the log channel."""
    stats: dict[int, dict] = defaultdict(lambda: {"claims": 0, "closes": 0, "ratings": [], "open": 0})
    log = discord.utils.get(guild.text_channels, name=system.cfg.LOG_CHANNEL)
    if log is None:
        return {}
    after = discord.utils.utcnow() - timedelta(days=days)
    async for m in log.history(limit=5000, after=after):
        if m.author != guild.me or not m.embeds:
            continue
        e = m.embeds[0]
        title = e.title or ""
        if title.startswith(RATING_TITLE):
            sid = user_id(field(e, "Staff"))
            stars = field(e, "Stars")
            if sid and stars.isdigit():
                stats[sid]["ratings"].append(int(stars))
        elif " closed" in title:
            if (cid := user_id(field(e, "Closed by"))):
                stats[cid]["closes"] += 1
            if (sid := user_id(field(e, "Claimed by"))):
                stats[sid]["claims"] += 1
    # tickets claimed right now
    category = discord.utils.get(guild.categories, name=system.cfg.CATEGORY)
    for c in (category.text_channels if category else []):
        if not system.info(c):
            continue
        async for m in c.history(limit=5, oldest_first=True):
            if m.author == guild.me and m.embeds and (sid := user_id(field(m.embeds[0], "📋 Status"))):
                stats[sid]["open"] += 1
                break
    return dict(stats)


def score(s: dict) -> float:
    """Ranking: handled tickets count most, good ratings add on top."""
    avg = sum(s["ratings"]) / len(s["ratings"]) if s["ratings"] else 0
    return s["claims"] + s["closes"] * 0.5 + len(s["ratings"]) * (avg - 3) * 0.5


def rows(stats: dict, guild: discord.Guild) -> list[dict]:
    out = []
    for sid, s in stats.items():
        m = guild.get_member(sid)
        avg = round(sum(s["ratings"]) / len(s["ratings"]), 2) if s["ratings"] else None
        out.append({"id": str(sid), "name": m.display_name if m else str(sid), "avatar": m.display_avatar.url if m else None,
                    "claims": s["claims"], "closes": s["closes"], "open": s["open"], "ratings": len(s["ratings"]),
                    "avg": avg, "score": round(score(s), 1)})
    out.sort(key=lambda r: -r["score"])
    return out


def board_embed(system, guild: discord.Guild, table: list[dict], days: int, title: str) -> discord.Embed:
    e = discord.Embed(title=title, color=system.cfg.COLOR, timestamp=discord.utils.utcnow(),
                      description=f"**{system.cfg.NAME}** · last {days} days")
    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for k, r in enumerate(table[:15]):
        rate = f"{r['avg']:.1f}⭐ ({r['ratings']})" if r["avg"] is not None else "no ratings"
        lines.append(f"{medals[k] if k < 3 else f'`{k + 1}.`'} <@{r['id']}> · **{r['claims']}** claimed · "
                     f"**{r['closes']}** closed · {rate}")
    e.add_field(name="Staff", value="\n".join(lines)[:1024] if lines else "No tickets handled yet.", inline=False)
    count = sum(r["ratings"] for r in table)
    if count:
        avg = sum(r["avg"] * r["ratings"] for r in table if r["avg"] is not None) / count
        e.add_field(name="Team rating", value=f"{avg:.2f}⭐ from {count} ratings")
    e.set_footer(text="Claim tickets and get good ratings to climb.")
    return e


class TicketStats(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_dynamic_items(RateButton)
        self.weekly.start()

    async def cog_unload(self):
        self.weekly.cancel()

    def systems_in(self, guild: discord.Guild):
        return [s for s in SYSTEMS if discord.utils.get(guild.text_channels, name=s.cfg.LOG_CHANNEL)]

    @app_commands.command(name="staff-stats", description="Claims, closes and ratings per staff member")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.describe(days="How many days back (default 7)")
    async def staff_stats(self, interaction: discord.Interaction, days: app_commands.Range[int, 1, 90] = 7):
        systems = self.systems_in(interaction.guild)
        if not systems:
            return await interaction.response.send_message("No ticket panel has been set up in this server yet.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        embeds = []
        for s in systems:
            table = rows(await collect(s, interaction.guild, days), interaction.guild)
            embeds.append(board_embed(s, interaction.guild, table, days, "📊 Staff stats"))
        await interaction.followup.send(embeds=embeds[:10], ephemeral=True)

    @tasks.loop(hours=1)
    async def weekly(self):
        now = datetime.now(timezone.utc)
        if now.weekday() != 0 or now.hour < 12:   # Mondays from 12:00 UTC
            return
        for guild in self.bot.guilds:
            for s in self.systems_in(guild):
                log = discord.utils.get(guild.text_channels, name=s.cfg.LOG_CHANNEL)
                posted = False
                async for m in log.history(limit=200, after=discord.utils.utcnow() - timedelta(days=6)):
                    if m.author == guild.me and m.embeds and (m.embeds[0].title or "").startswith(BOARD_TITLE):
                        posted = True
                        break
                if posted:
                    continue
                try:
                    table = rows(await collect(s, guild, 7), guild)
                    await log.send(embed=board_embed(s, guild, table, 7, BOARD_TITLE), allowed_mentions=NO_PINGS)
                except discord.HTTPException:
                    pass

    @weekly.before_loop
    async def before_weekly(self):
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot):
    await bot.add_cog(TicketStats(bot))
