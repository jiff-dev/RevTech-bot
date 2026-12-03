# RevTechX Ticket Bot

Discord bot for the **RevTechX** server: a 📩 **PURCHASE** panel (replaces Ticket Tool) where people order PC tweaks.
Python (discord.py), hosted on Railway.

## What it does
- **`/revtech staff_role: [channel:]`** (admin) posts the PURCHASE panel. Clicking it opens an order form (what they want, PC specs, games, FPS/problems, payment).
- **Orders** are private channels in **🛒 REVTECHX ORDERS**, numbered from **#1059** and up. One open order per person.
- **Staff buttons:** Claim, and Close (staff only, asks "are you sure?").
- **Transcripts:** every closed order is saved as an HTML page that looks like the Discord chat (avatars, names, embeds, images) in **📋・revtech-order-logs**, with a **📄 View transcript** button when the bot has a domain.
- **Ratings:** the buyer gets a DM to rate the staff member 1-5 ⭐. **`/staff-stats`** shows claims, closes and ratings per staff member; a 🏆 weekly leaderboard is posted every Monday.
- **Welcome / leave** messages in separate channels: `/welcome-channel`, `/leave-channel`.
- **Moderation:** `/kick` `/ban` `/unban` `/timeout` `/untimeout` `/purge` `/slowmode`. **Info / fun:** `/help` `/ping` `/serverinfo` `/userinfo` `/avatar` `/botinfo` `/poll` `/8ball` `/roll` `/coinflip` `/choose`.

Panel text, order form, numbering and channel names: **`content/revtech.py`**.

## Set up
1. **Discord Developer Portal** → your bot → **Bot** tab: turn on **SERVER MEMBERS INTENT** and **MESSAGE CONTENT INTENT**, save. Copy the token (**Reset Token** if needed). Never post it anywhere.
2. **OAuth2 → URL Generator:** tick `bot` + `applications.commands`, permission **Administrator**. Open the link and add the bot to RevTechX. Drag its role above the staff role.
3. **Railway:** New service from this repo. Variables:
   - `DISCORD_TOKEN` = the bot token
   - `GUILD_ID` = `1311431542228390099`
4. Optional: Railway → service → **Settings → Networking → Generate Domain** to get the **View transcript** button and a `/health` link for uptime monitors.
5. In Discord: `/revtech` in the order channel, pick the staff role.

The bot always comes online, even if an intent is off (it logs a warning about what to turn on). Commands are registered in every server it's in, right when it joins.

## Run locally
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env   # fill in DISCORD_TOKEN
python bot.py
```
