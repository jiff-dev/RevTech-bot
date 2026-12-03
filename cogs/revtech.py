"""RevTechX: /revtech posts the PURCHASE panel (replaces Ticket Tool). Orders get a form, a number from #0001,
Claim, staff-only Close, HTML transcripts and ratings (shared engine in cogs/ticket_engine.py). Text: content/revtech.py."""
import discord
from discord import app_commands
from discord.ext import commands

from cogs.ticket_engine import TicketSystem
from content import revtech as rt

REVTECH = TicketSystem(rt, "rx")   # ids: "rxtbtn:<role>", "rxt:claim", "rxt:close"


class RevTech(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        REVTECH.register(self.bot)

    @app_commands.command(name="revtech", description="Post the RevTechX PURCHASE panel in this channel")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(staff_role="The role that sees and handles purchase tickets",
                           channel="Where to post it (leave empty = this channel)")
    async def revtech(self, interaction: discord.Interaction, staff_role: discord.Role,
                      channel: discord.TextChannel | None = None):
        await REVTECH.post_panel(interaction, staff_role, channel)


async def setup(bot: commands.Bot):
    await bot.add_cog(RevTech(bot))
