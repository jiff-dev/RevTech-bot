"""Reusable Tickets-v2-style ticket system: dropdown panel, form per type, numbered tickets, Claim + staff-only Close.

Each server gets its own config module (see content/revtech.py) and a short prefix, so panels, buttons and
ticket channels from different servers never mix:
    panel dropdown id   "<p>ticket:<staff role id>"
    ticket buttons      "<p>t:claim", "<p>t:close"
    ticket topic        "<p>ticket:<owner>:<type>:<number>:<staff role>"

Ticket numbers live in the panel footer, open tickets and the logs, so they survive restarts without a database.
"""
import asyncio
import re
from types import ModuleType

import discord

from cogs.perms import BOT_OW, access
from cogs.transcript import send_log

NUM_RE = re.compile(r"#(\d+)")
CLAIM_RE = re.compile(r"Claimed by <@!?(\d+)>")
NO_PINGS = discord.AllowedMentions.none()
SYSTEMS: list["TicketSystem"] = []   # every configured system, used by /ticket-add and /ticket-remove


class TicketSystem:
    def __init__(self, cfg: ModuleType, prefix: str):
        self.cfg, self.prefix = cfg, prefix
        self.types = {t["key"]: t for t in cfg.TYPES}
        self.topic_re = re.compile(rf"{prefix}ticket:(\d+):(\w+):(\d+):(\d+)")
        self.fmt = getattr(cfg, "NUMBER_FORMAT", "{}")
        self.lock = asyncio.Lock()
        self.Select = self._make_select()
        self.Controls = self._make_controls()
        SYSTEMS.append(self)

    # ---------- helpers ----------

    def num(self, n: int) -> str:
        return self.fmt.format(n)

    def info(self, channel):
        m = self.topic_re.match(getattr(channel, "topic", None) or "")
        return {"owner": int(m[1]), "type": m[2], "number": int(m[3]), "staff": int(m[4])} if m else None

    @staticmethod
    def is_staff(member: discord.Member, staff_role_id: int) -> bool:
        return member.guild_permissions.manage_messages or any(r.id == staff_role_id for r in member.roles)

    def is_premium(self, member: discord.Member) -> bool:
        return member.premium_since is not None or any(
            p in r.name.lower() for r in member.roles for p in getattr(self.cfg, "PREMIUM_ROLES", []))

    async def ensure_category(self, guild: discord.Guild, staff: discord.Role):
        hidden = {guild.default_role: discord.PermissionOverwrite(view_channel=False), guild.me: BOT_OW,
                  staff: access("write", False)}
        category = discord.utils.get(guild.categories, name=self.cfg.CATEGORY)
        if category is None:
            category = await guild.create_category(self.cfg.CATEGORY, overwrites=hidden)
        log = discord.utils.get(guild.text_channels, name=self.cfg.LOG_CHANNEL)
        if log is None:
            log = await guild.create_text_channel(self.cfg.LOG_CHANNEL, category=category, overwrites=hidden,
                                                  topic="Transcripts of closed tickets.")
        return category, log

    async def next_number(self, guild: discord.Guild, panel: discord.Message | None) -> int:
        """Highest number seen in the panel, open tickets and the logs, plus one."""
        seen = [self.cfg.START_NUMBER - 1]
        if panel and panel.embeds and panel.embeds[0].footer.text:
            seen += [int(n) for n in NUM_RE.findall(panel.embeds[0].footer.text)]
        category = discord.utils.get(guild.categories, name=self.cfg.CATEGORY)
        if category:
            seen += [i["number"] for c in category.text_channels if (i := self.info(c))]
        log = discord.utils.get(guild.text_channels, name=self.cfg.LOG_CHANNEL)
        if log:
            async for m in log.history(limit=100):
                if m.author == guild.me and m.embeds:
                    seen += [int(n) for n in NUM_RE.findall(m.embeds[0].title or "")]
        return max(seen) + 1

    def panel_embed(self, guild: discord.Guild, last: int) -> discord.Embed:
        c = self.cfg
        if getattr(c, "BUTTON", None):   # one-button panel (like Ticket Tool): no list of types
            text = f"{c.PANEL_TEXT}\n\n{c.PANEL_NOTE}".strip()
        else:
            lines = "\n".join(f"> • {t['emoji']} **{t['label']}** - {t['panel']}" for t in c.TYPES)
            text = f"{c.PANEL_TEXT}\n{lines}\n\n{c.PANEL_NOTE}"
        e = discord.Embed(title=c.PANEL_TITLE, color=c.COLOR, description=text)
        e.set_footer(text=f"{c.NAME} • Last ticket #{self.num(last)}", icon_url=guild.icon.url if guild.icon else None)
        return e

    def panel_view(self, staff_role_id: int) -> discord.ui.View:
        view = discord.ui.View(timeout=None)
        view.add_item(self.Button(staff_role_id) if getattr(self.cfg, "BUTTON", None) else self.Select(staff_role_id))
        return view

    async def open_form(self, interaction: discord.Interaction, t: dict, staff_role_id: int):
        """Checks (premium, one open ticket per person), then shows the ticket form."""
        if t["key"] == "premium" and not self.is_premium(interaction.user):
            return await interaction.response.send_message(
                "🚀 Premium tickets are for **Server Boosters, VIPs and Public Figures**. "
                "Please pick **General Support** instead.", ephemeral=True)
        category = discord.utils.get(interaction.guild.categories, name=self.cfg.CATEGORY)
        for c in (category.text_channels if category else []):
            i = self.info(c)
            if i and i["owner"] == interaction.user.id:
                return await interaction.response.send_message(f"You already have an open ticket: {c.mention}",
                                                               ephemeral=True)
        await interaction.response.send_modal(self.Form(t, staff_role_id, interaction.message))

    async def post_panel(self, interaction: discord.Interaction, staff_role: discord.Role, channel):
        target = channel or interaction.channel
        await interaction.response.defer(ephemeral=True)
        try:
            category, log = await self.ensure_category(interaction.guild, staff_role)
            last = await self.next_number(interaction.guild, None) - 1
            await target.send(embed=self.panel_embed(interaction.guild, last), view=self.panel_view(staff_role.id))
        except discord.Forbidden:
            return await interaction.followup.send(
                f"I'm missing permissions. I need **Manage Channels** and **Manage Roles**, plus Send Messages in {target.mention}.",
                ephemeral=True)
        await interaction.followup.send(
            f"✅ Panel posted in {target.mention}. Tickets go in **{category.name}**, transcripts in {log.mention}. "
            f"Next ticket: **#{self.num(last + 1)}**.", ephemeral=True)

    async def close_ticket(self, ch: discord.TextChannel, by: discord.abc.User, i: dict):
        claimer = None
        async for m in ch.history(limit=10, oldest_first=True):   # the ticket's first embed holds the claim
            if m.author == ch.guild.me and m.embeds:
                for f in m.embeds[0].fields:
                    if f.name == "📋 Status" and (cm := CLAIM_RE.search(f.value or "")):
                        claimer = int(cm[1])
            if claimer:
                break
        log = discord.utils.get(ch.guild.text_channels, name=self.cfg.LOG_CHANNEL)
        if log:
            t = self.types.get(i["type"], {"label": "Ticket", "emoji": "🎫"})
            n = self.num(i["number"])
            e = discord.Embed(title=f"{t['emoji']} Ticket #{n} closed · {t['label']}", color=self.cfg.COLOR,
                              timestamp=discord.utils.utcnow())
            e.add_field(name="Opened by", value=f"<@{i['owner']}>")
            e.add_field(name="Closed by", value=by.mention)
            e.add_field(name="Claimed by", value=f"<@{claimer}>" if claimer else "—")
            await send_log(log, e, ch, f"ticket-{n}", f"{t['label']} · Ticket #{n}")
        await ch.delete(reason=f"Ticket #{self.num(i['number'])} closed by {by}")
        if getattr(self.cfg, "RATINGS", True):
            await self.ask_rating(ch.guild, i, claimer or by.id)

    async def ask_rating(self, guild: discord.Guild, i: dict, staff_id: int):
        """DM the player 1-5 star buttons. Ratings are saved in the log channel (see cogs/ticket_stats.py)."""
        if staff_id == i["owner"]:
            return
        member = guild.get_member(i["owner"])
        if member is None or member.bot:
            return
        from cogs.ticket_stats import rating_view   # avoid an import loop
        n = self.num(i["number"])
        e = discord.Embed(title=f"⭐ How was your ticket #{n}?", color=self.cfg.COLOR, description=(
            f"Your **{self.cfg.NAME}** ticket was closed. How happy are you with the help you got from <@{staff_id}>?\n\n"
            "Tap a rating below. It only takes a second and helps us pick who gets promoted."))
        e.set_footer(text=self.cfg.NAME, icon_url=guild.icon.url if guild.icon else None)
        try:
            await member.send(embed=e, view=rating_view(self.prefix, guild.id, i["number"], staff_id))
        except discord.HTTPException:
            pass   # DMs closed

    # ---------- UI classes (built per system so their custom ids differ) ----------

    def _make_select(self):
        system = self

        class TicketSelect(discord.ui.DynamicItem[discord.ui.Select], template=rf"{system.prefix}ticket:(?P<role>\d+)"):
            def __init__(self, staff_role_id: int):
                super().__init__(discord.ui.Select(
                    custom_id=f"{system.prefix}ticket:{staff_role_id}", placeholder="Click here to open a ticket!",
                    options=[discord.SelectOption(label=t["label"], value=t["key"], emoji=t["emoji"], description=t["desc"][:100])
                             for t in system.cfg.TYPES]))
                self.staff_role_id = staff_role_id

            @classmethod
            async def from_custom_id(cls, interaction, item, match):
                return cls(int(match["role"]))

            async def callback(self, interaction: discord.Interaction):
                await system.open_form(interaction, system.types[self.item.values[0]], self.staff_role_id)

        class TicketButton(discord.ui.DynamicItem[discord.ui.Button], template=rf"{system.prefix}tbtn:(?P<role>\d+)"):
            def __init__(self, staff_role_id: int):
                label, emoji = getattr(system.cfg, "BUTTON", None) or ("Open a ticket", "🎫")
                super().__init__(discord.ui.Button(label=label, emoji=emoji, style=discord.ButtonStyle.secondary,
                                                   custom_id=f"{system.prefix}tbtn:{staff_role_id}"))
                self.staff_role_id = staff_role_id

            @classmethod
            async def from_custom_id(cls, interaction, item, match):
                return cls(int(match["role"]))

            async def callback(self, interaction: discord.Interaction):
                await system.open_form(interaction, system.cfg.TYPES[0], self.staff_role_id)

        self.Button = TicketButton

        class TicketForm(discord.ui.Modal):
            def __init__(self, t: dict, staff_role_id: int, panel: discord.Message | None):
                super().__init__(title=t["label"][:45])
                self.t, self.staff_role_id, self.panel = t, staff_role_id, panel
                self.inputs = []
                for label, kind, required in t["questions"][:5]:
                    ti = discord.ui.TextInput(label=label[:45], required=required, max_length=1000 if kind == "long" else 100,
                                              style=discord.TextStyle.paragraph if kind == "long" else discord.TextStyle.short)
                    self.add_item(ti)
                    self.inputs.append((label[:45], kind, ti))

            async def on_submit(self, interaction: discord.Interaction):
                guild, user, t, c = interaction.guild, interaction.user, self.t, system.cfg
                staff = guild.get_role(self.staff_role_id)
                if staff is None:
                    return await interaction.response.send_message(
                        "The staff role for this panel was deleted. Ask an admin to post a new panel.", ephemeral=True)
                await interaction.response.defer(ephemeral=True, thinking=True)
                async with system.lock:  # two people opening at once never get the same number
                    category, _ = await system.ensure_category(guild, staff)
                    n = await system.next_number(guild, self.panel)
                    shown = system.num(n)
                    overwrites = {guild.default_role: discord.PermissionOverwrite(view_channel=False), guild.me: BOT_OW,
                                  staff: access("write", False), user: access("write", False)}
                    ch = await guild.create_text_channel(
                        f"{t['emoji']}・ticket-{shown}", category=category, overwrites=overwrites,
                        topic=f"{system.prefix}ticket:{user.id}:{t['key']}:{n}:{staff.id} | {t['label']} #{shown}")
                    if self.panel and self.panel.embeds:
                        pe = self.panel.embeds[0]
                        pe.set_footer(text=f"{c.NAME} • Last ticket #{shown}", icon_url=pe.footer.icon_url)
                        try:
                            await self.panel.edit(embed=pe)
                        except discord.HTTPException:
                            pass

                premium = t["key"] == "premium"
                e = discord.Embed(title=f"{t['emoji']} {t['label']} · Ticket #{shown}", color=c.COLOR,
                                  timestamp=discord.utils.utcnow(),
                                  description=f"Hey {user.mention}, thanks for reaching out! Staff will be with you soon."
                                              + ("\n\n🚀 **Priority ticket.**" if premium else ""))
                for label, kind, ti in self.inputs:
                    e.add_field(name=label, value=(ti.value or "—")[:1024], inline=kind == "short")
                e.add_field(name="📋 Status", value="🕐 Waiting for staff", inline=False)
                e.set_footer(text=f"{c.NAME} • {user} ({user.id})")
                await ch.send(f"{user.mention} {staff.mention}" + (" 🚀 **PRIORITY**" if premium else ""), embed=e,
                              view=system.Controls(), allowed_mentions=discord.AllowedMentions(users=True, roles=True))
                await interaction.followup.send(f"🎫 Ticket **#{shown}** created: {ch.mention}", ephemeral=True)

        self.Form = TicketForm
        return TicketSelect

    def _make_controls(self):
        system = self

        class ConfirmClose(discord.ui.View):
            def __init__(self, staff_id: int, i: dict):
                super().__init__(timeout=60)
                self.staff_id, self.i = staff_id, i

            @discord.ui.button(label="Yes, close it", emoji="🔒", style=discord.ButtonStyle.danger)
            async def yes(self, interaction: discord.Interaction, _):
                if interaction.user.id != self.staff_id:
                    return await interaction.response.send_message("Not your button.", ephemeral=True)
                await interaction.response.edit_message(content="🔒 Closing…", view=None)
                await interaction.channel.send(f"🔒 Ticket closed by {interaction.user.mention}. Deleting in 5 seconds…",
                                               allowed_mentions=NO_PINGS)
                await asyncio.sleep(5)
                await system.close_ticket(interaction.channel, interaction.user, self.i)

            @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
            async def no(self, interaction: discord.Interaction, _):
                await interaction.response.edit_message(content="Cancelled. The ticket stays open.", view=None)

        class TicketControls(discord.ui.View):
            def __init__(self):
                super().__init__(timeout=None)
                self.claim.custom_id = f"{system.prefix}t:claim"
                self.close.custom_id = f"{system.prefix}t:close"

            @discord.ui.button(label="Claim", emoji="🙋", style=discord.ButtonStyle.secondary, custom_id="x:claim")
            async def claim(self, interaction: discord.Interaction, _):
                i = system.info(interaction.channel)
                if not i or not system.is_staff(interaction.user, i["staff"]):
                    return await interaction.response.send_message("Only staff can claim tickets.", ephemeral=True)
                e = interaction.message.embeds[0] if interaction.message.embeds else discord.Embed(color=system.cfg.COLOR)
                idx = next((k for k, f in enumerate(e.fields) if f.name == "📋 Status"), None)
                if idx is not None and e.fields[idx].value.startswith("🙋"):
                    return await interaction.response.send_message("This ticket is already claimed.", ephemeral=True)
                value = f"🙋 Claimed by {interaction.user.mention}"
                if idx is None:
                    e.add_field(name="📋 Status", value=value, inline=False)
                else:
                    e.set_field_at(idx, name="📋 Status", value=value, inline=False)
                await interaction.response.edit_message(embed=e)
                await interaction.channel.send(f"🙋 {interaction.user.mention} will be handling your ticket.",
                                               allowed_mentions=NO_PINGS)

            @discord.ui.button(label="Close", emoji="🔒", style=discord.ButtonStyle.danger, custom_id="x:close")
            async def close(self, interaction: discord.Interaction, _):
                i = system.info(interaction.channel)
                if not i:
                    return await interaction.response.send_message("This isn't a ticket.", ephemeral=True)
                if not system.is_staff(interaction.user, i["staff"]):
                    return await interaction.response.send_message("🔒 Only staff can close tickets.", ephemeral=True)
                await interaction.response.send_message(
                    f"⚠️ **Are you sure you want to close ticket #{system.num(i['number'])}?**\nA transcript is saved to the logs.",
                    view=ConfirmClose(interaction.user.id, i), ephemeral=True)

        return TicketControls

    def register(self, bot):
        bot.add_dynamic_items(self.Select, self.Button)
        bot.add_view(self.Controls())


def find_ticket(channel):
    """(system, info) for whichever ticket system owns this channel."""
    for s in SYSTEMS:
        if (i := s.info(channel)):
            return s, i
    return None, None
