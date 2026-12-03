"""RevTechX purchase panel (/revtech). Replaces Ticket Tool's PURCHASE button. Edit the text and the order form here."""

NAME = "RevTechX"
COLOR = 0xE53935             # red
START_NUMBER = 1059          # first order is #1059, then #1060, #1061...
NUMBER_FORMAT = "{:04d}"
CATEGORY = "🛒 REVTECHX ORDERS"
LOG_CHANNEL = "📋・revtech-order-logs"
BUTTON = ("PURCHASE", "📩")   # one button, like Ticket Tool (no dropdown)

PANEL_TITLE = "🛒 PC Tweaks"
PANEL_TEXT = ("**Click the button below to open a purchase ticket. Our support team will assist you shortly.**\n\n"
              "💻 PC Optimization · 🔥 Max PC Tuning\n🖱️ Lowest Input Lag · ⚡ 0 Delay")
PANEL_NOTE = "-# 🔒 Only pay inside your ticket. Staff will never ask you to pay in DMs."

# The order form (max 5 questions, labels max 45 characters): (label, "short"/"long", required)
TYPES = [
    {"key": "purchase", "label": "Purchase", "emoji": "🛒", "desc": "Buy PC tweaks", "panel": "Buy PC tweaks",
     "questions": [("What do you want? (Optimization / Max Tuning)", "short", True),
                   ("PC specs (CPU, GPU, RAM)", "long", True),
                   ("Main game(s)", "short", True),
                   ("Current FPS / problems", "long", False),
                   ("How will you pay?", "short", True)]},
]
