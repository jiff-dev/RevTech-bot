"""Join messages go to the welcome channel, leave messages to a separate leave channel.

Pick the channels with /welcome-channel and /leave-channel (admin). The choice is saved as a small tag in the
channel topic, so it survives restarts and works per server without a database.
If nothing is picked:
  welcome  -> WELCOME_CHANNEL_ID, a channel with "welcome" in its name, or the server's system channel
  leave    -> LEAVE_CHANNEL_ID, or a channel with "leave", "goodbye" or "bye" in its name
              (no leave channel = no leave message, so leaves never land in the welcome channel)
"""
import os

import discord
from discord import app_commands
from discord.ext import commands

TAGS = {"welcome": "[welcome-msgs]", "leave": "[leave-msgs]"}
NAME_HINTS = {"welcome": ("welcome",), "leave": ("leave", "goodbye", "bye")}
NO_PINGS = discord.AllowedMentions.none()


def env_id(name: str) -> int | None:
    v = os.getenv(name, "").strip()
    return int(v) if v.isdigit() else None


class Welcome(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.env = {"welcome": env_id("WELCOME_CHANNEL_ID"), "leave": env_id("LEAVE_CHANNEL_ID")}

    def channel_for(self, guild: discord.Guild, kind: str) -> discord.TextChannel | None:
        chans = guild.text_channels
        tagged = next((c for c in chans if TAGS[kind] in (c.topic or "")), None)
        if tagged:
            return tagged
        if self.env[kind] and (c := guild.get_channel(self.env[kind])):
            return c
        other = TAGS["leave" if kind == "welcome" else "welcome"]
        named = next((c for c in chans if any(h in c.name.lower() for h in NAME_HINTS[kind])
                      and other not in (c.topic or "")), None)
        if named:
            return named
        return guild.system_channel if kind == "welcome" else None

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        channel = self.channel_for(member.guild, "welcome")
        if not channel:
            return
        embed = discord.Embed(
            title=f"Welcome, {member.display_name}! 👋",
            description=f"{member.mention} just joined **{member.guild.name}**. You're member #{member.guild.member_count}.",
            color=discord.Color.green(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            pass

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        channel = self.channel_for(member.guild, "leave")
        if not channel:
            return
        embed = discord.Embed(
            description=f"📤 **{member}** left the server. We're now **{member.guild.member_count}** members.",
            color=discord.Color.dark_grey(), timestamp=discord.utils.utcnow())
        embed.set_author(name=member.display_name, icon_url=member.display_avatar.url)
        embed.set_footer(text=f"ID {member.id}")
        try:
            await channel.send(embed=embed, allowed_mentions=NO_PINGS)
        except discord.HTTPException:
            pass

    async def pick(self, interaction: discord.Interaction, kind: str, channel: discord.TextChannel | None):
        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            return await interaction.response.send_message("Pick a normal text channel.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        try:
            # only one channel per kind: remove the tag (of this kind) from any other channel first
            for c in interaction.guild.text_channels:
                if c != target and TAGS[kind] in (c.topic or ""):
                    await c.edit(topic=(c.topic or "").replace(TAGS[kind], "").strip() or None)
            topic = (target.topic or "")
            for t in TAGS.values():       # a channel is either the welcome or the leave channel, not both
                topic = topic.replace(t, "")
            await target.edit(topic=f"{topic.strip()} {TAGS[kind]}".strip())
        except discord.Forbidden:
            return await interaction.followup.send(f"I need **Manage Channels** in {target.mention}.", ephemeral=True)
        what = "Join (welcome)" if kind == "welcome" else "Leave"
        await interaction.followup.send(f"✅ {what} messages now go to {target.mention}.", ephemeral=True)

    @app_commands.command(name="welcome-channel", description="Choose where join (welcome) messages go")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(channel="Leave empty = this channel")
    async def welcome_channel(self, interaction: discord.Interaction, channel: discord.TextChannel | None = None):
        await self.pick(interaction, "welcome", channel)

    @app_commands.command(name="leave-channel", description="Choose where leave messages go")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(channel="Leave empty = this channel")
    async def leave_channel(self, interaction: discord.Interaction, channel: discord.TextChannel | None = None):
        await self.pick(interaction, "leave", channel)


async def setup(bot: commands.Bot):
    await bot.add_cog(Welcome(bot))
