"""Channel permission presets used by the ticket system."""
import discord

OW = discord.PermissionOverwrite
BOT_OW = OW(view_channel=True, send_messages=True, embed_links=True, attach_files=True,
            read_message_history=True, manage_messages=True, manage_channels=True, connect=True)


def access(level: str, voice: bool) -> discord.PermissionOverwrite:
    """"hide" (can't see), "read" (see, can't type) or "write" (see + type)."""
    if level == "hide":
        return OW(view_channel=False)
    if voice:
        return OW(view_channel=True, connect=level == "write", speak=level == "write")
    if level == "read":
        return OW(view_channel=True, read_message_history=True, send_messages=False, add_reactions=True,
                  create_public_threads=False, create_private_threads=False, send_messages_in_threads=False)
    return OW(view_channel=True, read_message_history=True, send_messages=True, embed_links=True,
              attach_files=True, add_reactions=True, use_application_commands=True)
