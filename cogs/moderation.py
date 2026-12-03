from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands


def can_act(interaction: discord.Interaction, target: discord.Member) -> str | None:
    """Return an error string if the invoker/bot can't act on target, else None."""
    if target == interaction.user:
        return "You can't do that to yourself."
    if target == interaction.guild.owner:
        return "You can't do that to the server owner."
    if interaction.user != interaction.guild.owner and target.top_role >= interaction.user.top_role:
        return "That member's role is equal to or higher than yours."
    if target.top_role >= interaction.guild.me.top_role:
        return "That member's role is higher than mine — move my role up."
    return None


class Moderation(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(description="Kick a member")
    @app_commands.guild_only()
    @app_commands.default_permissions(kick_members=True)
    @app_commands.checks.has_permissions(kick_members=True)
    @app_commands.checks.bot_has_permissions(kick_members=True)
    async def kick(self, interaction: discord.Interaction, member: discord.Member, reason: str | None = None):
        if err := can_act(interaction, member):
            return await interaction.response.send_message(err, ephemeral=True)
        await member.kick(reason=f"{interaction.user}: {reason or 'no reason'}")
        await interaction.response.send_message(f"👢 Kicked **{member}** — {reason or 'no reason given'}")

    @app_commands.command(description="Ban a member")
    @app_commands.guild_only()
    @app_commands.default_permissions(ban_members=True)
    @app_commands.checks.has_permissions(ban_members=True)
    @app_commands.checks.bot_has_permissions(ban_members=True)
    @app_commands.describe(delete_days="Delete their messages from the last N days (0-7)")
    async def ban(self, interaction: discord.Interaction, member: discord.Member, reason: str | None = None,
                  delete_days: app_commands.Range[int, 0, 7] = 0):
        if err := can_act(interaction, member):
            return await interaction.response.send_message(err, ephemeral=True)
        await member.ban(reason=f"{interaction.user}: {reason or 'no reason'}", delete_message_days=delete_days)
        await interaction.response.send_message(f"🔨 Banned **{member}** — {reason or 'no reason given'}")

    @app_commands.command(description="Unban a user by ID")
    @app_commands.guild_only()
    @app_commands.default_permissions(ban_members=True)
    @app_commands.checks.has_permissions(ban_members=True)
    @app_commands.checks.bot_has_permissions(ban_members=True)
    async def unban(self, interaction: discord.Interaction, user_id: str):
        try:
            user = await self.bot.fetch_user(int(user_id))
            await interaction.guild.unban(user, reason=f"Unbanned by {interaction.user}")
        except (ValueError, discord.NotFound):
            return await interaction.response.send_message("Couldn't find a ban for that ID.", ephemeral=True)
        await interaction.response.send_message(f"✅ Unbanned **{user}**")

    @app_commands.command(description="Timeout a member")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.checks.bot_has_permissions(moderate_members=True)
    @app_commands.describe(minutes="Length in minutes (max 40320 = 28 days)")
    async def timeout(self, interaction: discord.Interaction, member: discord.Member,
                      minutes: app_commands.Range[int, 1, 40320], reason: str | None = None):
        if err := can_act(interaction, member):
            return await interaction.response.send_message(err, ephemeral=True)
        await member.timeout(timedelta(minutes=minutes), reason=f"{interaction.user}: {reason or 'no reason'}")
        await interaction.response.send_message(f"🔇 Timed out **{member}** for {minutes} min — {reason or 'no reason given'}")

    @app_commands.command(description="Remove a member's timeout")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.checks.bot_has_permissions(moderate_members=True)
    async def untimeout(self, interaction: discord.Interaction, member: discord.Member):
        await member.timeout(None, reason=f"Removed by {interaction.user}")
        await interaction.response.send_message(f"🔊 Removed timeout from **{member}**")

    @app_commands.command(description="Bulk delete recent messages")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.checks.bot_has_permissions(manage_messages=True, read_message_history=True)
    @app_commands.describe(amount="How many messages (1-100)", member="Only delete messages from this member")
    async def purge(self, interaction: discord.Interaction, amount: app_commands.Range[int, 1, 100],
                    member: discord.Member | None = None):
        await interaction.response.defer(ephemeral=True)
        check = (lambda m: m.author == member) if member else (lambda m: True)
        deleted = await interaction.channel.purge(limit=amount, check=check)
        await interaction.followup.send(f"🧹 Deleted {len(deleted)} messages.", ephemeral=True)

    @app_commands.command(description="Set channel slowmode")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_channels=True)
    @app_commands.checks.has_permissions(manage_channels=True)
    @app_commands.checks.bot_has_permissions(manage_channels=True)
    @app_commands.describe(seconds="0 to disable, max 21600")
    async def slowmode(self, interaction: discord.Interaction, seconds: app_commands.Range[int, 0, 21600]):
        await interaction.channel.edit(slowmode_delay=seconds)
        await interaction.response.send_message(
            f"🐢 Slowmode set to {seconds}s." if seconds else "Slowmode disabled.")


async def setup(bot: commands.Bot):
    await bot.add_cog(Moderation(bot))
