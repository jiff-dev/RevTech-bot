import time
import platform

import discord
from discord import app_commands
from discord.ext import commands


class General(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.started = time.time()

    @app_commands.command(description="Check the bot's latency")
    async def ping(self, interaction: discord.Interaction):
        await interaction.response.send_message(f"🏓 Pong! `{self.bot.latency * 1000:.0f} ms`")

    @app_commands.command(description="List all commands")
    async def help(self, interaction: discord.Interaction):
        embed = discord.Embed(title="Commands", color=discord.Color.blurple())
        for cmd in sorted(self.bot.tree.get_commands(), key=lambda c: c.name):
            embed.add_field(name=f"/{cmd.name}", value=cmd.description or "—", inline=True)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(description="Info about this server")
    @app_commands.guild_only()
    async def serverinfo(self, interaction: discord.Interaction):
        g = interaction.guild
        embed = discord.Embed(title=g.name, color=discord.Color.blurple())
        if g.icon:
            embed.set_thumbnail(url=g.icon.url)
        embed.add_field(name="Owner", value=g.owner.mention if g.owner else "?")
        embed.add_field(name="Members", value=g.member_count)
        embed.add_field(name="Channels", value=len(g.channels))
        embed.add_field(name="Roles", value=len(g.roles))
        embed.add_field(name="Boosts", value=g.premium_subscription_count)
        embed.add_field(name="Created", value=discord.utils.format_dt(g.created_at, "R"))
        await interaction.response.send_message(embed=embed)

    @app_commands.command(description="Info about a member")
    @app_commands.guild_only()
    async def userinfo(self, interaction: discord.Interaction, member: discord.Member | None = None):
        m = member or interaction.user
        embed = discord.Embed(title=str(m), color=m.color)
        embed.set_thumbnail(url=m.display_avatar.url)
        embed.add_field(name="ID", value=m.id)
        embed.add_field(name="Joined", value=discord.utils.format_dt(m.joined_at, "R") if m.joined_at else "?")
        embed.add_field(name="Account created", value=discord.utils.format_dt(m.created_at, "R"))
        roles = [r.mention for r in reversed(m.roles) if r != interaction.guild.default_role]
        embed.add_field(name=f"Roles ({len(roles)})", value=" ".join(roles[:15]) or "None", inline=False)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(description="Show someone's avatar")
    async def avatar(self, interaction: discord.Interaction, user: discord.User | None = None):
        u = user or interaction.user
        embed = discord.Embed(title=f"{u.display_name}'s avatar").set_image(url=u.display_avatar.url)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(description="Bot stats")
    async def botinfo(self, interaction: discord.Interaction):
        up = int(time.time() - self.started)
        h, rem = divmod(up, 3600)
        m, s = divmod(rem, 60)
        embed = discord.Embed(title="Bot info", color=discord.Color.blurple())
        embed.add_field(name="Uptime", value=f"{h}h {m}m {s}s")
        embed.add_field(name="Servers", value=len(self.bot.guilds))
        embed.add_field(name="Python", value=platform.python_version())
        embed.add_field(name="discord.py", value=discord.__version__)
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(General(bot))
