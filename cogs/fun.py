import random

import discord
from discord import app_commands
from discord.ext import commands

EIGHT_BALL = [
    "It is certain.", "Without a doubt.", "Yes — definitely.", "Most likely.", "Signs point to yes.",
    "Reply hazy, try again.", "Ask again later.", "Cannot predict now.",
    "Don't count on it.", "My sources say no.", "Very doubtful.", "Outlook not so good.",
]
NUMBER_EMOJI = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]


class Fun(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="8ball", description="Ask the magic 8-ball")
    async def eight_ball(self, interaction: discord.Interaction, question: str):
        await interaction.response.send_message(f"🎱 **{question}**\n{random.choice(EIGHT_BALL)}")

    @app_commands.command(description="Roll dice, e.g. 2d6")
    @app_commands.describe(dice="Format NdM, e.g. 1d20 or 3d6")
    async def roll(self, interaction: discord.Interaction, dice: str = "1d6"):
        try:
            n, sides = (int(x) for x in dice.lower().split("d"))
            assert 1 <= n <= 100 and 2 <= sides <= 1000
        except Exception:
            return await interaction.response.send_message("Use NdM, e.g. `2d6` (max 100 dice, 1000 sides).", ephemeral=True)
        rolls = [random.randint(1, sides) for _ in range(n)]
        detail = f" ({', '.join(map(str, rolls))})" if n > 1 else ""
        await interaction.response.send_message(f"🎲 **{dice}** → **{sum(rolls)}**{detail}")

    @app_commands.command(description="Flip a coin")
    async def coinflip(self, interaction: discord.Interaction):
        await interaction.response.send_message(f"🪙 **{random.choice(['Heads', 'Tails'])}**")

    @app_commands.command(description="Pick one option at random")
    @app_commands.describe(options="Comma-separated, e.g. pizza, burgers, tacos")
    async def choose(self, interaction: discord.Interaction, options: str):
        items = [o.strip() for o in options.split(",") if o.strip()]
        if len(items) < 2:
            return await interaction.response.send_message("Give me at least 2 comma-separated options.", ephemeral=True)
        await interaction.response.send_message(f"🤔 I choose: **{random.choice(items)}**")

    @app_commands.command(description="Create a reaction poll")
    @app_commands.describe(question="The question", options="Comma-separated options (leave empty for yes/no)")
    async def poll(self, interaction: discord.Interaction, question: str, options: str | None = None):
        items = [o.strip() for o in options.split(",") if o.strip()] if options else []
        if len(items) > 10:
            return await interaction.response.send_message("Max 10 options.", ephemeral=True)
        embed = discord.Embed(title=f"📊 {question}", color=discord.Color.gold())
        embed.set_footer(text=f"Poll by {interaction.user.display_name}")
        if items:
            embed.description = "\n".join(f"{NUMBER_EMOJI[i]} {o}" for i, o in enumerate(items))
            reactions = NUMBER_EMOJI[:len(items)]
        else:
            reactions = ["👍", "👎"]
        await interaction.response.send_message(embed=embed)
        msg = await interaction.original_response()
        for r in reactions:
            await msg.add_reaction(r)


async def setup(bot: commands.Bot):
    await bot.add_cog(Fun(bot))
