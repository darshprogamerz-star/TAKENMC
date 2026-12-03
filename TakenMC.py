from datetime import datetime, timedelta, timezone
import json
import os
import random
import re
import sys
import time
import urllib.request
import asyncio
import discord
from discord import app_commands
from discord.ext import commands, tasks

# The bot uses Python 3.10+ syntax (X | Y type hints). Fail with a clear
# message instead of a cryptic TypeError on older interpreters.
if sys.version_info < (3, 10):
    raise SystemExit(
        "Python 3.10 or newer is required to run this bot "
        f"(found {sys.version_info.major}.{sys.version_info.minor}). "
        "Check runtime.txt / your Python version."
    )

# Initialize bot with necessary intents
intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.messages = True
intents.message_content = True  # Required for message content scanning
intents.presences = True

bot = commands.Bot(command_prefix="!", intents=intents)

# Indian Standard Time (IST = UTC+5:30)
IST_TZ = timezone(timedelta(hours=5, minutes=30))

# Server moderation settings storage (guild_id: settings_dict)
ACTIVE_MODERATION_SETTINGS = {}
# Spam tracking storage (guild_id: {user_id: {"last_time": float, "strikes": int}})
SPAM_TRACKER = {}
# Database mapping verified users (guild_id: {mc_uuid_str: user_id_int})
VERIFIED_MINECRAFT_USERS = {}
# Direct /ask-id storage (guild_id: {user_id_int: mc_id_str})
ASKED_MINECRAFT_IDS = {}
# Guild-isolated Minecraft ID ownership: guild_id -> {normalized_mc_key: owner_user_id}
REGISTERED_MINECRAFT_OWNERS = {}
# Active giveaways storage
ACTIVE_GIVEAWAYS = {}

# Staff ID storage:
# staff_id_counter: int
# STAFF_SIDS: {sid_15_digits: staff_record_dict}
# USER_STAFF_SIDS: {user_id: [sid_15_digits, ...]}
staff_id_counter = 0
STAFF_SIDS = {}
USER_STAFF_SIDS = {}

# Private Spotlight storage: guild_id -> {user_id_str: {"user_id": int, "display_name": str, "text": str, "submitted_at": str}}
SPOTLIGHT_SUBMISSIONS = {}

# Ticket panels storage: guild_id -> {panel_id: panel_config_dict}
TICKET_PANELS = {}

# Comprehensive Multilingual Swear Words Dictionary + Link Filter patterns
GLOBAL_SWEAR_WORDS = {
    "fuck", "fucking", "fucked", "fucker", "shit", "shitty", "bitch", "bastard", "asshole",
    "cunt", "dick", "pussy", "cock", "whore", "slut", "motherfucker", "bullshit",
    "ass", "piss", "douche", "prick", "wanker", "bollocks", "arse", "nigger", "fag",
    "puta", "puto", "mierda", "cabrón", "cabron", "pendejo", "idiota", "estúpido", "estupido",
    "coño", "gilipollas", "maricón", "maricon", "zorra", "imbécil", "imbecil", "culero", "chinga",
    "merde", "putain", "connard", "connasse", "salope", "enculé", "encule", "pute", "foutre",
    "bordel", "bite", "couille", "chie", "nique",
    "scheiße", "scheisse", "arschloch", "schlampe", "fotze", "wichser", "hurensohn", "verdammt",
    "kacke", "schwachkopf", "nutte",
    "madarchod", "bhenchod", "bhosdike", "chutiya", "gaand", "lund", "randi", "haramzada",
    "saala", "bhadwa", "laude", "gaandu", "choot", "tatte",
    "caralho", "porra", "merda", "puta", "viado", "buceta", "fdp", "filho da puta", "cuzao", "cuzão",
    "cazzo", "merda", "stronzo", "vaffanculo", "puttana", "troia", "bastardo", "minchia",
    "kanker", "tering", "tyfus", "lul", "kut", "hoer", "godverdomme"
}

# In-memory storage (Guild-isolated)
active_events = {}          # guild_id -> {event_id: event_data}
event_bans = {}             # guild_id -> set of banned user IDs
event_timeouts = {}         # guild_id -> {user_id: count}
user_kick_counts = {}       # user_id: total kicks tracked
user_timeout_history = {}   # user_id: {"count": int, "total_minutes": int}
scheduled_messages = []     # Scheduled messages list

# Minecraft ID Storage Database
user_minecraft_ids = {}       # user_id -> mc_id_str

# Application System Storage
applications_data = {}      # guild_id -> {app_id: app_dict}
accepted_app_users = {}     # guild_id -> {app_id: set(user_ids)}
denied_app_cooldowns = {}   # guild_id -> {app_id: {user_id: expire_datetime}}
application_counter = 0     # Global submission counter

# Booster System Storage
booster_configs = {}        # guild_id -> booster setup dictionary

# Guild-isolated command permissions: guild_id -> {cmd_key: set of role_ids or user_ids}
cmd_permissions = {}
authorized_roles_global = {}  # guild_id -> set of role_ids
logs_channel_id = {}        # guild_id -> channel_id

# Ticket System Storage
ticket_counter = {}         # guild_id -> current ticket integer count
ticket_staff_roles = {}     # guild_id -> set of staff role IDs
ticket_data = {}            # channel_id -> ticket info dictionary
ticket_archive_by_id = {}   # guild_id -> {ticket_id: ticket_info_dict}

# Basic message tracking for info stats
user_message_counts = {}
user_last_messages = {}
user_repetition_flags = {}
user_active_seconds = {}
user_session_start = {}
report_counter = 0          # Counter for reports
user_report_counts = {}     # Tracks report counts per staff member (user_id -> count)

# Complete list of every single command available for /authorize & /unauthorize
ALL_AUTHORIZABLE_COMMANDS = [
    "ask-id",
    "ask-spotlight",
    "spotlight",
    "staff-id",
    "revoke-staff",
    "sid list",
    "dm",
    "verification",
    "activate-moderation",
    "deactivated-moderation",
    "setup panel",
    "add staff",
    "add button",
    "a create",
    "add question",
    "close application",
    "open application",
    "authorize",
    "unauthorize",
    "log",
    "booster",
    "re-booster",
    "try boost",
    "info",
    "post message",
    "submit",
    "warn",
    "e create",
    "e pause",
    "e close",
    "e ban",
    "e disqualify",
    "e timeout",
    "schedule message",
    "grant-deny-permission",
    "announce-giveaway",
    "stop-giveaway",
    "giveaway-ban",
    "giveaway-unban",
    "giveaway-timeout",
    "help"
]

AUTHORIZE_CHOICES_WITH_ALL = ["all"] + ALL_AUTHORIZABLE_COMMANDS


# --- Giveaway Text & Time Helpers ---

def format_end_button_label(end_time_utc: datetime) -> str:
    """Formats a UTC datetime into 'Friday, November 28, 7 AM IST'."""
    ist_dt = end_time_utc.replace(tzinfo=timezone.utc).astimezone(IST_TZ)
    day_name = ist_dt.strftime("%A")
    month_name = ist_dt.strftime("%B")
    day_num = ist_dt.day
    hour_12 = ist_dt.strftime("%I").lstrip("0") or "12"
    minute = ist_dt.minute
    ampm = ist_dt.strftime("%p")

    if minute == 0:
        time_part = f"{hour_12} {ampm}"
    else:
        time_part = f"{hour_12}:{minute:02d} {ampm}"

    return f"{day_name}, {month_name} {day_num}, {time_part} IST"


def format_embed_text(text: str, guild: discord.Guild) -> str:
    """Converts @RoleName and :custom_emoji: into proper Discord mentions and custom emojis for embed title/description."""
    if not text or not guild:
        return text

    def replace_emoji(match):
        emoji_name = match.group(1)
        emoji = discord.utils.get(guild.emojis, name=emoji_name)
        return str(emoji) if emoji else match.group(0)

    text = re.sub(r'(?<!<)(?<!<a):([a-zA-Z0-9_]{2,32}):(?!\d+>)', replace_emoji, text)

    sorted_roles = sorted(guild.roles, key=lambda r: len(r.name), reverse=True)
    for role in sorted_roles:
        if role.is_default():
            continue
        pattern = re.compile(rf'(?<!<)&?@{re.escape(role.name)}\b', re.IGNORECASE)
        text = pattern.sub(role.mention, text)

    return text


def format_plain_text(text: str, guild: discord.Guild) -> str:
    """Converts raw <@&12345> into @RoleName and strips raw <:name:12345> to :name: for footers/buttons."""
    if not text:
        return text

    if guild:
        def replace_role_id(match):
            role_id = int(match.group(1))
            role = guild.get_role(role_id)
            return f"@{role.name}" if role else "@deleted-role"

        text = re.sub(r'<@&(\d+)>', replace_role_id, text)

        def replace_user_id(match):
            user_id = int(match.group(1))
            member = guild.get_member(user_id)
            return f"@{member.display_name}" if member else "@user"

        text = re.sub(r'<@!?(\d+)>', replace_user_id, text)

    text = re.sub(r'<a?:([a-zA-Z0-9_]+):\d+>', r':\1:', text)
    return text


def parse_button_label_and_emoji(raw_label: str, guild: discord.Guild):
    """Extracts a custom/unicode emoji for the button's `emoji` slot and cleans the text label."""
    if not raw_label:
        return "Join Giveaway", None

    extracted_emoji = None
    cleaned_label = raw_label

    full_custom = re.search(r'<(a?):([a-zA-Z0-9_]+):(\d+)>', cleaned_label)
    if full_custom:
        animated = bool(full_custom.group(1))
        name = full_custom.group(2)
        emoji_id = int(full_custom.group(3))
        extracted_emoji = discord.PartialEmoji(name=name, id=emoji_id, animated=animated)
        cleaned_label = cleaned_label.replace(full_custom.group(0), "").strip()

    if not extracted_emoji and guild:
        short_custom = re.search(r':([a-zA-Z0-9_]{2,32}):', cleaned_label)
        if short_custom:
            found = discord.utils.get(guild.emojis, name=short_custom.group(1))
            if found:
                extracted_emoji = found
                cleaned_label = cleaned_label.replace(short_custom.group(0), "").strip()

    cleaned_label = format_plain_text(cleaned_label, guild).strip()
    if not cleaned_label and not extracted_emoji:
        cleaned_label = "Join Giveaway"

    return cleaned_label or None, extracted_emoji


# Helper function for ordinal numbers
def get_ordinal(n: int) -> str:
    if 11 <= (n % 100) <= 13:
        suffix = 'th'
    else:
        suffix = {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
    return f"{n}{suffix}"


# Color converter helper (supports lime, yellow, purple & standard colors)
def get_discord_color(color_name: str) -> discord.Color:
    color_map = {
        "lime": discord.Color.green(),
        "red": discord.Color.red(),
        "green": discord.Color.green(),
        "yellow": discord.Color.gold(),
        "purple": discord.Color.purple(),
        "blurple": discord.Color.blurple(),
        "grey": discord.Color.light_grey(),
        "blue": discord.Color.blue()
    }
    return color_map.get(color_name.lower(), discord.Color.blurple())


# Button style converter helper (supports lime/green, yellow, purple & red)
def get_button_style(style_name: str) -> discord.ButtonStyle:
    style_map = {
        "lime": discord.ButtonStyle.success,
        "green": discord.ButtonStyle.success,
        "red": discord.ButtonStyle.danger,
        "yellow": discord.ButtonStyle.secondary,
        "purple": discord.ButtonStyle.primary,
        "blurple": discord.ButtonStyle.primary,
        "grey": discord.ButtonStyle.secondary,
        "blue": discord.ButtonStyle.primary
    }
    return style_map.get(style_name.lower(), discord.ButtonStyle.primary)


# Helper function to format total timeout minutes
def format_timeout_duration(total_minutes: int) -> str:
    if total_minutes <= 0:
        return "0 mins"
    weeks = total_minutes // (7 * 24 * 60)
    remainder = total_minutes % (7 * 24 * 60)
    days = remainder // (24 * 60)
    remainder %= (24 * 60)
    hours = remainder // 60
    mins = remainder % 60
    parts = []
    if weeks > 0:
        parts.append(f"{weeks} week{'s' if weeks > 1 else ''}")
    if days > 0:
        parts.append(f"{days} day{'s' if days > 1 else ''}")
    if hours > 0:
        parts.append(f"{hours} hour{'s' if hours > 1 else ''}")
    if mins > 0:
        parts.append(f"{mins} min{'s' if mins > 1 else ''}")
    return " ".join(parts) if parts else f"{total_minutes} mins"


# Helper function to send action logs
async def send_bot_log(guild: discord.Guild, title: str, description: str, color=discord.Color.blurple()):
    if not guild:
        return
    ch_id = logs_channel_id.get(guild.id)
    if not ch_id:
        return
    channel = guild.get_channel(ch_id)
    if channel:
        try:
            embed = discord.Embed(title=title, description=description, color=color, timestamp=datetime.now())
            await channel.send(embed=embed)
        except discord.HTTPException:
            pass


# Helper to get or create #minecraft-id-list channel and post ID updates
async def post_minecraft_id_update(guild: discord.Guild, member: discord.Member, old_id: str, new_id: str, source: str):
    if not guild:
        return
    target_channel = discord.utils.find(
        lambda c: isinstance(c, discord.TextChannel) and c.name.lower() == "minecraft-id-list",
        guild.text_channels
    )
    if not target_channel:
        try:
            target_channel = await guild.create_text_channel(name="minecraft-id-list")
        except Exception:
            return

    embed = discord.Embed(
        title="🆔 Minecraft ID Updated",
        color=discord.Color.green(),
        timestamp=datetime.now()
    )
    embed.add_field(name="Member", value=f"{member.mention} (`{member.id}`)", inline=False)
    embed.add_field(name="Previous ID", value=f"`{old_id}`", inline=True)
    embed.add_field(name="New ID", value=f"`{new_id}`", inline=True)
    embed.set_footer(text=f"Source: {source}")
    try:
        embed.set_thumbnail(url=member.display_avatar.url)
    except Exception:
        pass

    try:
        await target_channel.send(embed=embed)
    except discord.HTTPException:
        pass


# --- MINECRAFT API VERIFICATION HELPER ---
def verify_minecraft_account_sync(raw_input: str) -> tuple[str | None, str | None]:
    """
    Verifies a Minecraft username or UUID using Mojang's public API.
    Returns (username, formatted_uuid) if valid, else (None, None).
    """
    cleaned = raw_input.strip()
    if not cleaned:
        return None, None

    uuid_no_dashes = cleaned.replace("-", "").lower()
    is_uuid = bool(re.fullmatch(r"[0-9a-f]{32}", uuid_no_dashes))

    try:
        if is_uuid:
            url = f"https://sessionserver.mojang.com/session/minecraft/profile/{uuid_no_dashes}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as response:
                if response.status == 200:
                    data = json.loads(response.read().decode())
                    mc_name = data.get("name")
                    mc_id = data.get("id")
                    if mc_name and mc_id:
                        formatted_uuid = f"{mc_id[0:8]}-{mc_id[8:12]}-{mc_id[12:16]}-{mc_id[16:20]}-{mc_id[20:32]}"
                        return mc_name, formatted_uuid
        else:
            if not re.fullmatch(r"[A-Za-z0-9_]{1,16}", cleaned):
                return None, None
            url = f"https://api.mojang.com/users/profiles/minecraft/{cleaned}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as response:
                if response.status == 200:
                    data = json.loads(response.read().decode())
                    mc_name = data.get("name")
                    mc_id = data.get("id")
                    if mc_name and mc_id:
                        formatted_uuid = f"{mc_id[0:8]}-{mc_id[8:12]}-{mc_id[12:16]}-{mc_id[16:20]}-{mc_id[20:32]}"
                        return mc_name, formatted_uuid
    except Exception as e:
        print(f"Minecraft API Error: {e}")

    return None, None


# --- MINECRAFT ID UNIQUENESS & LOOKUP HELPERS ---
def _extract_minecraft_keys(raw_value: str) -> list[str]:
    if not raw_value:
        return []
    val = raw_value.strip().lower()
    keys = {val, val.replace("-", "")}
    match = re.match(r'^(.+?)\s*\(([0-9a-fA-F-]{32,36})\)$', val)
    if match:
        uname = match.group(1).strip()
        uid_dashed = match.group(2).strip().lower()
        uid_nodash = uid_dashed.replace("-", "")
        keys.update([uname, uid_dashed, uid_nodash])
    return [k for k in keys if k]


def release_user_minecraft_ids(guild_id: int, user_id: int):
    owners = REGISTERED_MINECRAFT_OWNERS.get(guild_id, {})
    to_remove = [k for k, uid in owners.items() if uid == user_id]
    for k in to_remove:
        del owners[k]


def claim_minecraft_id_for_user(guild_id: int, user_id: int, mc_value: str) -> tuple[bool, int | None]:
    owners = REGISTERED_MINECRAFT_OWNERS.setdefault(guild_id, {})
    new_keys = _extract_minecraft_keys(mc_value)

    for key in new_keys:
        existing_owner = owners.get(key)
        if existing_owner is not None and existing_owner != user_id:
            return False, existing_owner

    release_user_minecraft_ids(guild_id, user_id)

    for key in new_keys:
        owners[key] = user_id

    return True, None


def find_user_by_minecraft_id(guild: discord.Guild, query_value: str) -> int | None:
    if not guild or not query_value:
        return None
    gid = guild.id
    owners = REGISTERED_MINECRAFT_OWNERS.get(gid, {})
    for key in _extract_minecraft_keys(query_value):
        if key in owners:
            return owners[key]

    q_lower = query_value.strip().lower()
    for uid, val in user_minecraft_ids.items():
        if q_lower in _extract_minecraft_keys(str(val)):
            return uid

    for uid, val in ASKED_MINECRAFT_IDS.get(gid, {}).items():
        if q_lower in _extract_minecraft_keys(str(val)):
            return uid

    return None


# --- UNIQUE 15-DIGIT STAFF SID GENERATOR ---
def generate_unique_15_digit_sid() -> str:
    while True:
        sid = f"{random.randint(1, 9)}{random.randint(0, 99999999999999):014d}"
        if sid not in STAFF_SIDS:
            return sid


def get_staff_position_str(member: discord.Member) -> str:
    if not member:
        return "No Role"
    roles = [r.mention for r in reversed(member.roles) if r != member.guild.default_role]
    return roles[0] if roles else "No Role"


# Helper check to verify command authorization
def is_user_cmd_authorized(user: discord.Member, guild: discord.Guild, cmd_key: str) -> bool:
    if not guild:
        return False
    if user.id == guild.owner_id or user.guild_permissions.administrator:
        return True

    user_role_ids = [r.id for r in user.roles]
    allowed_targets = cmd_permissions.get(guild.id, {}).get(cmd_key, set())
    if user.id in allowed_targets:
        return True
    if any(r_id in allowed_targets for r_id in user_role_ids):
        return True

    return False


# Custom permission check decorators
def requires_cmd_perm(cmd_key: str):
    async def predicate(interaction: discord.Interaction):
        if is_user_cmd_authorized(interaction.user, interaction.guild, cmd_key):
            return True
        raise app_commands.CheckFailure("not_authorized")
    return app_commands.check(predicate)


def requires_warn_perm():
    async def predicate(interaction: discord.Interaction):
        guild = interaction.guild
        user = interaction.user
        if not guild:
            return False
        if user.guild_permissions.moderate_members or is_user_cmd_authorized(user, guild, "warn"):
            return True
        raise app_commands.CheckFailure("not_authorized")
    return app_commands.check(predicate)


def can_run_authorize():
    async def predicate(interaction: discord.Interaction):
        guild = interaction.guild
        user = interaction.user
        if not guild:
            return False
        if user.id == guild.owner_id or user.guild_permissions.administrator:
            return True

        user_role_ids = [r.id for r in user.roles]
        g_auth_roles = authorized_roles_global.get(guild.id, set())
        if any(r_id in g_auth_roles for r_id in user_role_ids):
            return True
        if is_user_cmd_authorized(user, guild, "authorize"):
            return True

        raise app_commands.CheckFailure("authorize_role_only")
    return app_commands.check(predicate)


async def authorize_cmd_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    return [
        app_commands.Choice(name="all (All Commands)", value="all") if cmd == "all" else app_commands.Choice(name=cmd, value=cmd)
        for cmd in AUTHORIZE_CHOICES_WITH_ALL
        if current.lower() in cmd.lower()
    ][:25]


def get_active_time_str(user_id: int) -> str:
    total_secs = user_active_seconds.get(user_id, 0)
    if user_id in user_session_start:
        total_secs += (datetime.now() - user_session_start[user_id]).total_seconds()
    hours = int(total_secs // 3600)
    minutes = int((total_secs % 3600) // 60)
    return f"{hours} hour{'s' if hours > 1 else ''} {minutes} min{'s' if minutes > 1 else ''}" if hours > 0 else f"{minutes} min{'s' if minutes > 1 else ''}"


def parse_flexible_date(date_str: str) -> datetime:
    now = datetime.now()
    date_str = date_str.strip()
    for fmt in ("%y/%m/%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    try:
        parsed_md = datetime.strptime(date_str, "%m/%d")
        target = parsed_md.replace(year=now.year)
        if target < now:
            target = target.replace(year=now.year + 1)
        return target
    except ValueError:
        raise ValueError("Invalid date format")


# --- Verification Puzzle Configuration ---
CHALLENGE_POOL = {
    "Dog": "https://images.unsplash.com/photo-1543466835-00a7907e9de1?w=400",
    "Cat": "https://images.unsplash.com/photo-1514888286974-6c03e2ca1dba?w=400",
    "Plane": "https://images.unsplash.com/photo-1436491865332-7a61a109cc05?w=400",
    "Elephant": "https://images.unsplash.com/photo-1557050543-4d5f4e07ef46?w=400"
}


class MinecraftModal(discord.ui.Modal, title="Minecraft Verification"):
    minecraft_id_input = discord.ui.TextInput(
        label="Minecraft Username or UUID",
        placeholder="Enter your Minecraft username or UUID here...",
        required=True,
        max_length=100
    )

    def __init__(self, role_to_assign: discord.Role = None, log_channel: discord.TextChannel = None):
        super().__init__()
        self.role_to_assign = role_to_assign
        self.log_channel = log_channel

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        raw_input = self.minecraft_id_input.value.strip()

        mc_username, mc_uuid = await asyncio.to_thread(verify_minecraft_account_sync, raw_input)

        if not mc_uuid or not mc_username:
            await interaction.followup.send(
                "❌ **Invalid Minecraft Account!** Please try again with a valid Minecraft username or UUID.",
                ephemeral=True
            )
            return

        guild_id = interaction.guild.id
        new_id_str = f"{mc_username} ({mc_uuid})"

        claimed, existing_owner = claim_minecraft_id_for_user(guild_id, interaction.user.id, new_id_str)
        if not claimed:
            await interaction.followup.send(
                f"❌ **This Minecraft ID/account is already registered to another user (<@{existing_owner}>)!** "
                f"They must change their Minecraft ID using `/ask-id` before it can be used again.",
                ephemeral=True
            )
            return

        if guild_id not in VERIFIED_MINECRAFT_USERS:
            VERIFIED_MINECRAFT_USERS[guild_id] = {}
        VERIFIED_MINECRAFT_USERS[guild_id] = {
            k: v for k, v in VERIFIED_MINECRAFT_USERS[guild_id].items() if v != interaction.user.id
        }
        VERIFIED_MINECRAFT_USERS[guild_id][mc_uuid.lower()] = interaction.user.id

        old_id = user_minecraft_ids.get(interaction.user.id, "None")
        user_minecraft_ids[interaction.user.id] = new_id_str
        if old_id != "None" and old_id != new_id_str:
            await post_minecraft_id_update(interaction.guild, interaction.user, old_id, new_id_str, "Verification")

        response_text = f"SUCCESSFULLY VERIFIED ✅️\nLinked Minecraft Account: **{mc_username}** (`UUID: {mc_uuid}`)"
        if self.role_to_assign and interaction.guild:
            try:
                await interaction.user.add_roles(self.role_to_assign)
                response_text += f"\nAssigned role: {self.role_to_assign.mention} 🎉"
            except discord.HTTPException:
                pass

        if self.log_channel and interaction.guild:
            try:
                log_embed = discord.Embed(
                    title="📝 New Minecraft User Verified",
                    color=discord.Color.green(),
                    timestamp=discord.utils.utcnow()
                )
                log_embed.add_field(name="Discord User", value=f"{interaction.user.mention} (`{interaction.user}`)", inline=False)
                log_embed.add_field(name="Minecraft Username", value=mc_username, inline=True)
                log_embed.add_field(name="Minecraft UUID", value=f"`{mc_uuid}`", inline=True)
                log_embed.set_thumbnail(url=f"https://mc-heads.net/avatar/{mc_uuid.replace('-', '')}/150")
                await self.log_channel.send(embed=log_embed)
            except discord.HTTPException:
                pass

        await interaction.followup.send(response_text, ephemeral=True)


class VerificationChoiceButton(discord.ui.Button):
    def __init__(self, label: str, correct_answer: str, role_to_assign: discord.Role = None, log_channel: discord.TextChannel = None):
        super().__init__(style=discord.ButtonStyle.secondary, label=label)
        self.target_label = label
        self.correct_answer = correct_answer
        self.role_to_assign = role_to_assign
        self.log_channel = log_channel

    async def callback(self, interaction: discord.Interaction):
        if self.target_label == self.correct_answer:
            modal = MinecraftModal(role_to_assign=self.role_to_assign, log_channel=self.log_channel)
            await interaction.response.send_modal(modal)
        else:
            await interaction.response.send_message("❌ Incorrect object! Try clicking the verify button again to retry.", ephemeral=True)


class VerificationPuzzleView(discord.ui.View):
    def __init__(self, correct_answer: str, role_to_assign: discord.Role = None, log_channel: discord.TextChannel = None):
        super().__init__(timeout=180)
        options = list(CHALLENGE_POOL.keys())
        random.shuffle(options)
        for option in options:
            self.add_item(VerificationChoiceButton(option, correct_answer, role_to_assign, log_channel))


class MainVerificationView(discord.ui.View):
    def __init__(self, button_label: str, button_style: discord.ButtonStyle, role_to_assign: discord.Role = None, log_channel: discord.TextChannel = None):
        super().__init__(timeout=None)
        self.role_to_assign = role_to_assign
        self.log_channel = log_channel
        btn = discord.ui.Button(style=button_style, label=button_label, custom_id="start_verification_btn")
        btn.callback = self.button_callback
        self.add_item(btn)

    async def button_callback(self, interaction: discord.Interaction):
        correct_object = random.choice(list(CHALLENGE_POOL.keys()))
        image_url = CHALLENGE_POOL[correct_object]
        embed = discord.Embed(title="🔒 Security Verification", description="**What is the object in picture?**", color=discord.Color.blurple())
        embed.set_image(url=image_url)
        embed.set_footer(text="Click the matching option below to verify.")
        puzzle_view = VerificationPuzzleView(correct_answer=correct_object, role_to_assign=self.role_to_assign, log_channel=self.log_channel)
        await interaction.response.send_message(embed=embed, view=puzzle_view, ephemeral=True)


# --- Unified /ask-id Modal & View ---

class AskMinecraftIdModal(discord.ui.Modal, title="Minecraft ID Verification"):
    minecraft_id_field = discord.ui.TextInput(
        label="Minecraft Id?",
        placeholder="Enter your Minecraft username or UUID...",
        required=True,
        max_length=50
    )

    def __init__(self, guild_id: int, target_user_id: int, dm_message: discord.Message, original_embed: discord.Embed):
        super().__init__()
        self.guild_id = guild_id
        self.target_user_id = target_user_id
        self.dm_message = dm_message
        self.original_embed = original_embed

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        raw_id = self.minecraft_id_field.value.strip()

        mc_username, mc_uuid = await asyncio.to_thread(verify_minecraft_account_sync, raw_id)
        if not mc_uuid or not mc_username:
            await interaction.followup.send("❌️ Minecraft Id not found try again", ephemeral=True)
            return

        new_id = f"{mc_username} ({mc_uuid})"
        claimed, existing_owner = claim_minecraft_id_for_user(self.guild_id, self.target_user_id, new_id)
        if not claimed:
            await interaction.followup.send(
                f"❌️ That Minecraft ID is already registered to another user (<@{existing_owner}>)! They must change their ID using `/ask-id` first.",
                ephemeral=True
            )
            return

        if self.guild_id not in ASKED_MINECRAFT_IDS:
            ASKED_MINECRAFT_IDS[self.guild_id] = {}

        old_id = user_minecraft_ids.get(self.target_user_id, ASKED_MINECRAFT_IDS[self.guild_id].get(self.target_user_id, "None"))

        if self.target_user_id in ASKED_MINECRAFT_IDS[self.guild_id]:
            del ASKED_MINECRAFT_IDS[self.guild_id][self.target_user_id]
        ASKED_MINECRAFT_IDS[self.guild_id][self.target_user_id] = new_id
        user_minecraft_ids[self.target_user_id] = new_id

        VERIFIED_MINECRAFT_USERS.setdefault(self.guild_id, {})
        VERIFIED_MINECRAFT_USERS[self.guild_id] = {
            k: v for k, v in VERIFIED_MINECRAFT_USERS[self.guild_id].items() if v != self.target_user_id
        }
        VERIFIED_MINECRAFT_USERS[self.guild_id][mc_uuid.lower()] = self.target_user_id

        closed_embed = self.original_embed.copy()
        closed_embed.color = discord.Color.red()

        closed_view = discord.ui.View(timeout=None)
        closed_btn = discord.ui.Button(
            style=discord.ButtonStyle.danger,
            label="⚠️ Completed",
            disabled=True
        )
        closed_view.add_item(closed_btn)

        try:
            await self.dm_message.edit(embed=closed_embed, view=closed_view)
        except Exception:
            pass

        await interaction.followup.send("✅️ Id Verified, Old Id replaced", ephemeral=True)

        guild = bot.get_guild(self.guild_id)
        member = guild.get_member(self.target_user_id) if guild else None
        if guild and member and old_id != "None" and old_id != new_id:
            await post_minecraft_id_update(guild, member, old_id, new_id, "/ask-id")

        if guild:
            await send_bot_log(
                guild,
                "🆔 Minecraft ID Updated via /ask-id",
                f"**User:** {interaction.user.mention} (`{interaction.user.id}`)\n**Old ID:** `{old_id}`\n**New ID:** `{new_id}`",
                discord.Color.green()
            )


class AskMinecraftIdView(discord.ui.View):
    def __init__(
        self,
        guild_id: int,
        target_user_id: int,
        button_label: str,
        button_style: discord.ButtonStyle,
        embed: discord.Embed
    ):
        super().__init__(timeout=None)
        self.guild_id = guild_id
        self.target_user_id = target_user_id
        self.embed = embed
        self.dm_message: discord.Message = None

        btn = discord.ui.Button(style=button_style, label=button_label)
        btn.callback = self.btn_callback
        self.add_item(btn)

    async def btn_callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.target_user_id:
            await interaction.response.send_message("❌ This prompt is not for you!", ephemeral=True)
            return

        msg_to_edit = interaction.message or self.dm_message
        modal = AskMinecraftIdModal(
            guild_id=self.guild_id,
            target_user_id=self.target_user_id,
            dm_message=msg_to_edit,
            original_embed=self.embed
        )
        await interaction.response.send_modal(modal)


# --- Spotlight Commission Modal & View ---

class SpotlightModal(discord.ui.Modal, title="Spotlight Commission"):
    spotlight_details = discord.ui.TextInput(
        label="Tell us how you want to be?",
        placeholder="You can tell about yourself use emojis etcs",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=2000
    )

    def __init__(self, guild_id: int, target_user: discord.User):
        super().__init__()
        self.guild_id = guild_id
        self.target_user = target_user

    async def on_submit(self, interaction: discord.Interaction):
        text_value = self.spotlight_details.value.strip()
        guild_store = SPOTLIGHT_SUBMISSIONS.setdefault(self.guild_id, {})
        guild_store[str(self.target_user.id)] = {
            "user_id": self.target_user.id,
            "display_name": self.target_user.display_name,
            "text": text_value,
            "submitted_at": datetime.now().strftime("%Y-%m-%d %H:%M")
        }
        await interaction.response.send_message("✅ Your spotlight details have been saved privately!", ephemeral=True)


class SpotlightDMView(discord.ui.View):
    def __init__(self, guild_id: int, target_user: discord.User, button_label: str, button_style: discord.ButtonStyle):
        super().__init__(timeout=None)
        self.guild_id = guild_id
        self.target_user = target_user

        btn = discord.ui.Button(label=button_label, style=button_style)
        btn.callback = self.open_modal
        self.add_item(btn)

    async def open_modal(self, interaction: discord.Interaction):
        if interaction.user.id != self.target_user.id:
            await interaction.response.send_message("❌ This spotlight commission prompt is not for you!", ephemeral=True)
            return

        modal = SpotlightModal(guild_id=self.guild_id, target_user=self.target_user)
        await interaction.response.send_modal(modal)


async def spotlight_user_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    gid = interaction.guild.id if interaction.guild else None
    if not gid or gid not in SPOTLIGHT_SUBMISSIONS:
        return []

    choices = []
    for uid_str, entry in SPOTLIGHT_SUBMISSIONS[gid].items():
        member = interaction.guild.get_member(int(uid_str)) if interaction.guild else None
        label_name = member.display_name if member else entry.get("display_name", uid_str)
        if current.lower() in label_name.lower() or current in uid_str:
            choices.append(app_commands.Choice(name=label_name[:100], value=uid_str))
    return choices[:25]


# --- Giveaway Logic & View ---

class GiveawayButtonView(discord.ui.View):
    def __init__(self, giveaway_id: str, end_text: str, button_label: str = None, button_emoji=None):
        super().__init__(timeout=None)
        self.giveaway_id = giveaway_id

        self.btn = discord.ui.Button(
            style=discord.ButtonStyle.success,
            label=button_label,
            emoji=button_emoji,
            custom_id=f"giveaway_join_{giveaway_id}"
        )
        self.btn.callback = self.join_callback
        self.add_item(self.btn)

        self.end_btn = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            label=end_text,
            custom_id=f"giveaway_end_display_{giveaway_id}",
            disabled=True
        )
        self.add_item(self.end_btn)

    async def join_callback(self, interaction: discord.Interaction):
        g_data = ACTIVE_GIVEAWAYS.get(self.giveaway_id)
        if not g_data or not g_data["active"]:
            await interaction.response.send_message("❌ This giveaway has already ended!", ephemeral=True)
            return

        user_id = interaction.user.id
        if user_id in g_data.get("banned", []) or user_id in g_data.get("timed_out", []):
            await interaction.response.send_message("❌ You are restricted from participating in this giveaway!", ephemeral=True)
            return

        if user_id in g_data["entrants"]:
            g_data["entrants"].remove(user_id)
            await interaction.response.send_message("❌ You have left the giveaway!", ephemeral=True)
        else:
            g_data["entrants"].append(user_id)
            await interaction.response.send_message("✅ You have successfully entered the giveaway! 🎉", ephemeral=True)


async def giveaway_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    return [
        app_commands.Choice(name=f"{gid} - {data['prize']}", value=gid)
        for gid, data in ACTIVE_GIVEAWAYS.items()
        if data["active"] and (current.lower() in gid.lower() or current.lower() in data["prize"].lower())
    ][:25]


async def close_giveaway(bot_instance, giveaway_id: str):
    g_data = ACTIVE_GIVEAWAYS.get(giveaway_id)
    if not g_data or not g_data["active"]:
        return

    g_data["active"] = False
    channel = bot_instance.get_channel(g_data["channel_id"])
    end_text = g_data.get("end_text", "Ended")

    if channel:
        try:
            msg = await channel.fetch_message(g_data["message_id"])
            if msg and msg.embeds:
                embed = msg.embeds[0]
                embed.color = discord.Color.red()
                ended_view = discord.ui.View()
                ended_view.add_item(
                    discord.ui.Button(
                        style=discord.ButtonStyle.secondary,
                        label="🔒",
                        custom_id=f"closed_{giveaway_id}",
                        disabled=True
                    )
                )
                ended_view.add_item(
                    discord.ui.Button(
                        style=discord.ButtonStyle.secondary,
                        label=end_text,
                        custom_id=f"closed_time_{giveaway_id}",
                        disabled=True
                    )
                )
                await msg.edit(embed=embed, view=ended_view)
        except Exception:
            pass

    entrants = g_data["entrants"]
    w_count = g_data["winners_count"]
    boost_role = g_data.get("boost_role")
    multiplier = g_data.get("multiplier", 1)
    prize_name = g_data["prize"]
    embed_color = g_data.get("embed_color", discord.Color.green())

    if channel:
        if entrants:
            weighted_pool = []
            guild = channel.guild
            for uid in entrants:
                weighted_pool.append(uid)
                if boost_role:
                    member = guild.get_member(uid)
                    if member and boost_role in member.roles:
                        for _ in range(multiplier - 1):
                            weighted_pool.append(uid)

            chosen_winners = []
            while len(chosen_winners) < min(len(set(entrants)), w_count) and weighted_pool:
                winner_id = random.choice(weighted_pool)
                if winner_id not in chosen_winners:
                    chosen_winners.append(winner_id)

            winner_mentions = ", ".join([f"<@{uid}>" for uid in chosen_winners])
            formatted_prize = format_embed_text(prize_name, guild)
            winner_embed = discord.Embed(
                description=f"The winners of **{formatted_prize}** Giveaway 🎉",
                color=embed_color
            )
            await channel.send(content=winner_mentions, embed=winner_embed)
        else:
            await channel.send("❌ Giveaway ended with no valid entrants.")


# Global command surveillance listener
@bot.event
async def on_app_command_completion(interaction: discord.Interaction, command: app_commands.Command):
    if not command:
        return
    user = interaction.user
    channel = interaction.channel
    options_str = "None"
    if interaction.namespace:
        opts = [f"`{k}`: {v}" for k, v in interaction.namespace.__dict__.items() if v is not None]
        if opts:
            options_str = ", ".join(opts)

    full_cmd_name = f"/{command.qualified_name}"
    desc = (
        f"**Command:** `{full_cmd_name}`\n"
        f"**Executed By:** {user.mention} (`{user.name}` | ID: `{user.id}`)\n"
        f"**Channel:** {channel.mention if channel else 'DM'}\n"
        f"**Arguments:** {options_str}"
    )
    await send_bot_log(interaction.guild, "📡 Command Surveillance Log", desc, discord.Color.dark_purple())


# Helper function to finalize closing a ticket
async def close_ticket_process(channel: discord.TextChannel, guild: discord.Guild, closed_by: discord.Member, reason: str = None):
    t_info = ticket_data.get(channel.id, {})
    if not t_info:
        return

    opener_id = t_info.get("opener_id")
    claimed_id = t_info.get("claimed_by")
    t_num = t_info.get("number")
    t_id = t_info.get("ticket_id")
    created_at = t_info.get("created_at")
    closed_cat_id = t_info.get("closed_cat_id")

    t_info["closed_by"] = closed_by.id
    t_info["close_reason"] = reason

    ticket_archive_by_id.setdefault(guild.id, {})[t_id] = t_info

    if opener_id:
        opener_member = guild.get_member(opener_id)
        if opener_member:
            try:
                await channel.set_permissions(opener_member, overwrite=None)
            except discord.HTTPException:
                pass

    closed_category = guild.get_channel(closed_cat_id) if closed_cat_id else None
    if closed_category and isinstance(closed_category, discord.CategoryChannel):
        try:
            await channel.edit(category=closed_category)
        except discord.HTTPException:
            pass

    if opener_id:
        opener_member = guild.get_member(opener_id)
        if opener_member:
            msg_counts = t_info.get("msg_counts", {})
            counts_lines = []
            for u_id, count in msg_counts.items():
                u_mem = guild.get_member(u_id)
                u_name = u_mem.mention if u_mem else f"User ID `{u_id}`"
                counts_lines.append(f"{count} messages by {u_name}")

            counts_str = "\n".join(counts_lines) if counts_lines else "No messages recorded."

            claimed_member = guild.get_member(claimed_id) if claimed_id else None
            claimed_str = claimed_member.mention if claimed_member else "None"

            dm_embed = discord.Embed(
                title=f"Ticket {t_num} closed",
                description=(
                    f"**Closed by**\n{closed_by.mention}\n\n"
                    f"**Created by**\n{opener_member.mention}\n\n"
                    f"**Claimed by**\n{claimed_str}\n\n"
                    f"**Opened on**\n{created_at}\n\n"
                    f"{counts_str}\n\n"
                    f"**Ticket id:** `{t_id}`"
                ),
                color=discord.Color.red(),
                timestamp=datetime.now()
            )

            try:
                await opener_member.send(embed=dm_embed)
            except discord.HTTPException:
                pass


# --- HELPER: BUILD BOOSTER EMBED ---
def build_booster_embed(member: discord.Member, guild: discord.Guild, config: dict) -> discord.Embed:
    title_text = config["title"]
    desc_text = config["description"]
    color_choice = config["colour"].lower()
    image_url = config.get("image_url")

    color_map = {
        "pink": discord.Color.from_rgb(255, 105, 180),
        "purple": discord.Color.purple(),
        "red": discord.Color.red(),
        "green": discord.Color.green()
    }
    embed_color = color_map.get(color_choice, discord.Color.purple())
    boost_count = guild.premium_subscription_count or 1

    formatted_body = (
        f"Another amazing boost from {member.mention}, **{guild.name}** now has **{boost_count}** boosts! 🚀\n\n"
        f"{desc_text}"
    )

    embed = discord.Embed(
        title=title_text,
        description=formatted_body,
        color=embed_color,
        timestamp=datetime.now()
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    if image_url:
        embed.set_image(url=image_url)

    return embed


# --- HELPER: UPDATE LIVE BOOSTER LIST EMBED ---
async def update_booster_list_message(guild: discord.Guild, config: dict):
    list_channel = guild.get_channel(config["booster_list_channel_id"])
    if not list_channel:
        return

    boosters = guild.premium_subscribers
    if boosters:
        booster_lines = [f"💎 {b.mention} (`{b.name}`)" for b in boosters]
        list_desc = "\n".join(booster_lines)
    else:
        list_desc = "*No active boosters right now.*"

    list_embed = discord.Embed(
        title=f"🌟 {guild.name} — Server Boosters",
        description=list_desc,
        color=discord.Color.magenta(),
        timestamp=datetime.now()
    )
    list_embed.set_footer(text=f"Total Boosts: {guild.premium_subscription_count}")

    msg_id = config.get("booster_list_msg_id")
    if msg_id:
        try:
            existing_msg = await list_channel.fetch_message(msg_id)
            await existing_msg.edit(embed=list_embed)
            return
        except discord.HTTPException:
            pass

    try:
        new_msg = await list_channel.send(embed=list_embed)
        config["booster_list_msg_id"] = new_msg.id
    except discord.HTTPException:
        pass


# --- ACCEPTED MESSAGE MODAL ---
class AcceptMessageModal(discord.ui.Modal, title="Accept Application"):
    def __init__(self, app_id: str, applicant_id: int, target_role_id: int, original_view: discord.ui.View):
        super().__init__()
        self.app_id = app_id
        self.applicant_id = applicant_id
        self.target_role_id = target_role_id
        self.original_view = original_view

        self.dm_msg_input = discord.ui.TextInput(
            label="Message to send to his DMs",
            placeholder="Hey, [user] congratulations 🎊 you have been accepted...",
            default=(
                "Hey, congratulations 🎊 you have been accepted as the new staff member "
                "please head to mod-info to choose your team, and if you have any questions ❓️ "
                "you can ask them in mod-info by contacting directly the owner and server developer"
            ),
            style=discord.TextStyle.paragraph,
            required=True
        )
        self.add_item(self.dm_msg_input)

    async def on_submit(self, interaction: discord.Interaction):
        guild = interaction.guild
        applicant = guild.get_member(self.applicant_id)
        custom_msg = self.dm_msg_input.value.strip()

        accepted_app_users.setdefault(guild.id, {}).setdefault(self.app_id, set()).add(self.applicant_id)

        if self.target_role_id and applicant:
            role = guild.get_role(self.target_role_id)
            if role:
                try:
                    await applicant.add_roles(role)
                except discord.HTTPException:
                    pass

        if applicant:
            try:
                await applicant.send(custom_msg)
            except discord.HTTPException:
                pass

        embed = interaction.message.embeds[0]
        new_embed = discord.Embed.from_dict(embed.to_dict())
        new_embed.color = discord.Color.green()
        new_embed.add_field(name="Status", value=f"✅ **Accepted by {interaction.user.mention}**", inline=False)

        for child in self.original_view.children:
            child.disabled = True

        await interaction.message.edit(embed=new_embed, view=self.original_view)
        await interaction.response.send_message(
            f"✅ Application accepted! {applicant.mention if applicant else ''} was granted the role and notified in DM.",
            ephemeral=True
        )


# --- APPLICATION REVIEW VIEW (ACCEPT / DENY BUTTONS) ---
class ApplicationReviewView(discord.ui.View):
    def __init__(self, app_id: str, applicant_id: int, target_role_id: int):
        super().__init__(timeout=None)
        self.app_id = app_id
        self.applicant_id = applicant_id
        self.target_role_id = target_role_id

    @discord.ui.button(label="Accepted", style=discord.ButtonStyle.success, custom_id="app_accept_btn")
    async def accept_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        modal = AcceptMessageModal(self.app_id, self.applicant_id, self.target_role_id, self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Deny", style=discord.ButtonStyle.danger, custom_id="app_deny_btn")
    async def deny_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        applicant = guild.get_member(self.applicant_id)

        cooldown_expiry = datetime.now() + timedelta(days=3)
        denied_app_cooldowns.setdefault(guild.id, {}).setdefault(self.app_id, {})[self.applicant_id] = cooldown_expiry

        if applicant:
            dm_text = "Sorry, your application was denied 😔  better luck next time⏳️"
            try:
                await applicant.send(dm_text)
            except discord.HTTPException:
                pass

        embed = interaction.message.embeds[0]
        new_embed = discord.Embed.from_dict(embed.to_dict())
        new_embed.color = discord.Color.red()
        new_embed.add_field(name="Status", value=f"❌ **Denied by {interaction.user.mention}**", inline=False)

        for child in self.children:
            child.disabled = True

        await interaction.message.edit(embed=new_embed, view=self)
        await interaction.response.send_message(
            "❌ Application denied! The user was placed on a 3-day cooldown and notified in DM.",
            ephemeral=True
        )


# --- DYNAMIC APPLICATION MODAL & VIEWS ---
class DynamicApplicationModal(discord.ui.Modal):
    def __init__(self, app_id: str, app_title: str, questions: list, form_channel_id: int, target_role_id: int):
        super().__init__(title=app_title[:45])
        self.app_id = app_id
        self.app_title = app_title
        self.questions = questions
        self.form_channel_id = form_channel_id
        self.target_role_id = target_role_id

        for q in questions:
            is_short = q.get("type") == "short"
            input_style = discord.TextStyle.short if is_short else discord.TextStyle.paragraph
            max_len = 250 if is_short else 1000

            text_input = discord.ui.TextInput(
                label=q["label"][:45],
                placeholder=q["placeholder"] or "Type your answer here...",
                style=input_style,
                max_length=max_len,
                required=True
            )
            self.add_item(text_input)

    async def on_submit(self, interaction: discord.Interaction):
        global application_counter
        await interaction.response.defer(ephemeral=True)

        for i, child in enumerate(self.children):
            q_type = self.questions[i].get("type", "long")
            word_count = len(child.value.split())

            if q_type == "short" and word_count > 50:
                await interaction.followup.send(
                    f"❌ Answer for **'{self.questions[i]['label']}'** exceeds the 50-word limit! (You typed {word_count} words)",
                    ephemeral=True
                )
                return
            elif q_type == "long" and len(child.value) > 1000:
                await interaction.followup.send(
                    f"❌ Answer for **'{self.questions[i]['label']}'** exceeds the 1000-character limit! (You typed {len(child.value)} characters)",
                    ephemeral=True
                )
                return

        application_counter += 1
        guild = interaction.guild
        form_channel = guild.get_channel(self.form_channel_id) if self.form_channel_id else None

        embed = discord.Embed(
            title=f"Application #{application_counter}",
            description=(
                f"Hey, server developer and owner this is the form application of {interaction.user.mention} "
                f"review their answers and click on the green accepted button if the form is good or red deny button if the form is bad"
            ),
            color=discord.Color.blurple(),
            timestamp=datetime.now()
        )
        embed.set_thumbnail(url=interaction.user.display_avatar.url)

        for i, child in enumerate(self.children):
            q_label = self.questions[i]["label"]
            embed.add_field(name=q_label, value=child.value, inline=False)

        review_view = ApplicationReviewView(self.app_id, interaction.user.id, self.target_role_id)

        if form_channel:
            try:
                await form_channel.send(embed=embed, view=review_view)
            except discord.HTTPException:
                pass

        await interaction.followup.send("✅ Your application has been successfully submitted! Thank you.", ephemeral=True)
        await send_bot_log(
            guild,
            f"📄 Application Submitted ({self.app_id})",
            f"**Applicant:** {interaction.user.mention}\n**Application:** {self.app_title}",
            discord.Color.green()
        )


class ApplicationLaunchView(discord.ui.View):
    def __init__(self, app_id: str, app_title: str, button_label: str, button_style: discord.ButtonStyle, questions: list, form_channel_id: int, target_role_id: int):
        super().__init__(timeout=None)
        self.app_id = app_id
        self.app_title = app_title
        self.questions = questions
        self.form_channel_id = form_channel_id
        self.target_role_id = target_role_id

        self.btn = discord.ui.Button(label=button_label, style=button_style, custom_id=f"apply_btn_{app_id}")
        self.btn.callback = self.launch_modal
        self.add_item(self.btn)

    async def launch_modal(self, interaction: discord.Interaction):
        gid = interaction.guild.id
        uid = interaction.user.id
        app_info = applications_data.get(gid, {}).get(self.app_id)

        if not app_info or not app_info.get("is_open", True):
            await interaction.response.send_message("❌ This application is currently closed!", ephemeral=True)
            return

        g_accepted = accepted_app_users.get(gid, {}).get(self.app_id, set())
        if uid in g_accepted:
            await interaction.response.send_message("🚫 You have already been accepted for this application and cannot submit again!", ephemeral=True)
            return

        g_denied = denied_app_cooldowns.get(gid, {}).get(self.app_id, {})
        if uid in g_denied:
            expiry = g_denied[uid]
            if datetime.now() < expiry:
                remaining = expiry - datetime.now()
                days = remaining.days
                hours = int(remaining.seconds // 3600)
                await interaction.response.send_message(
                    f"⏳ Your previous application was denied. You can re-apply in **{days} day(s) {hours} hour(s)**.",
                    ephemeral=True
                )
                return

        questions_list = app_info.get("questions", [])
        if not questions_list:
            await interaction.response.send_message("⚠️ No questions have been added to this application yet!", ephemeral=True)
            return

        modal = DynamicApplicationModal(self.app_id, self.app_title, questions_list, app_info.get("form_channel_id"), app_info.get("target_role_id"))
        await interaction.response.send_modal(modal)


# --- MINECRAFT ID VERIFICATION MODAL FOR EVENT REGISTRATION ---
class MinecraftIdModal(discord.ui.Modal, title="Minecraft ID Verification"):
    def __init__(self, event_id: int, event_title: str):
        super().__init__()
        self.event_id = event_id
        self.event_title = event_title

        self.minecraft_input = discord.ui.TextInput(
            label="Minecraft Id",
            placeholder="Enter your exact Minecraft username or UUID...",
            style=discord.TextStyle.short,
            required=True,
            min_length=2,
            max_length=50
        )
        self.add_item(self.minecraft_input)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        raw_mc = self.minecraft_input.value.strip()
        user_id = interaction.user.id
        gid = interaction.guild.id

        mc_username, mc_uuid = await asyncio.to_thread(verify_minecraft_account_sync, raw_mc)
        if not mc_uuid or not mc_username:
            await interaction.followup.send("❌️ Minecraft Id not found try again", ephemeral=True)
            return

        minecraft_id = f"{mc_username} ({mc_uuid})"
        claimed, existing_owner = claim_minecraft_id_for_user(gid, user_id, minecraft_id)
        if not claimed:
            await interaction.followup.send(
                f"❌️ That Minecraft ID is already registered to another user (<@{existing_owner}>)! They must change their ID using `/ask-id` first.",
                ephemeral=True
            )
            return

        old_id = user_minecraft_ids.get(user_id, "None")
        user_minecraft_ids[user_id] = minecraft_id
        if old_id != "None" and old_id != minecraft_id:
            await post_minecraft_id_update(interaction.guild, interaction.user, old_id, minecraft_id, "Event Registration")

        event = active_events.get(gid, {}).get(self.event_id)
        if not event or event["status"] == "closed":
            await interaction.followup.send("❌ This event is currently closed!", ephemeral=True)
            return

        if user_id not in [p["user_id"] for p in event["participants"]]:
            event["participants"].append({"user_id": user_id, "member": interaction.user})

        await interaction.followup.send(
            f"✅ Minecraft ID `{minecraft_id}` verified & successfully registered for **{self.event_title}**!",
            ephemeral=True
        )


# --- TICKET SYSTEM MODAL & VIEWS ---
class TicketCloseReasonModal(discord.ui.Modal, title="Close Ticket with Reason"):
    def __init__(self, staff_role_ids: list, closed_cat_id: int):
        super().__init__()
        self.staff_role_ids = staff_role_ids
        self.closed_cat_id = closed_cat_id

        self.reason_input = discord.ui.TextInput(
            label="Reason for closing",
            placeholder="Issue resolved, inactive, etc.",
            style=discord.TextStyle.paragraph,
            required=True
        )
        self.add_item(self.reason_input)

    async def on_submit(self, interaction: discord.Interaction):
        reason = self.reason_input.value.strip()
        channel = interaction.channel
        guild = interaction.guild

        embed = discord.Embed(
            title="🔒 Ticket Closed",
            description=f"Ticket closed by {interaction.user.mention}\n**Reason:** `{reason}`",
            color=discord.Color.red(),
            timestamp=datetime.now()
        )
        await interaction.response.send_message(embed=embed)
        await close_ticket_process(channel, guild, interaction.user, reason)
        await send_bot_log(
            guild,
            "🎫 Ticket Closed (With Reason)",
            f"**Channel:** {channel.name}\n**Closed By:** {interaction.user.mention}\n**Reason:** `{reason}`",
            discord.Color.red()
        )


class TicketControlView(discord.ui.View):
    def __init__(self, staff_role_ids: list, closed_cat_id: int):
        super().__init__(timeout=None)
        self.staff_role_ids = staff_role_ids
        self.closed_cat_id = closed_cat_id

    def is_staff(self, user: discord.Member, guild: discord.Guild) -> bool:
        if user.id == guild.owner_id or user.guild_permissions.administrator:
            return True
        user_role_ids = [r.id for r in user.roles]
        gid = guild.id
        global_staff = ticket_staff_roles.get(gid, set())

        if any(r_id in self.staff_role_ids for r_id in user_role_ids):
            return True
        if any(r_id in global_staff for r_id in user_role_ids):
            return True
        return False

    @discord.ui.button(label="Close", style=discord.ButtonStyle.danger, custom_id="ticket_close_btn")
    async def close_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.is_staff(interaction.user, interaction.guild):
            await interaction.response.send_message("❌ Only staff members can use this button!", ephemeral=True)
            return

        channel = interaction.channel
        guild = interaction.guild

        embed = discord.Embed(
            title="🔒 Ticket Closed",
            description=f"Ticket closed by {interaction.user.mention}.",
            color=discord.Color.red(),
            timestamp=datetime.now()
        )
        await interaction.response.send_message(embed=embed)
        await close_ticket_process(channel, guild, interaction.user)
        await send_bot_log(
            guild,
            "🎫 Ticket Closed",
            f"**Channel:** {channel.name}\n**Closed By:** {interaction.user.mention}",
            discord.Color.red()
        )

    @discord.ui.button(label="Close with a reason", style=discord.ButtonStyle.secondary, custom_id="ticket_close_reason_btn")
    async def close_reason_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.is_staff(interaction.user, interaction.guild):
            await interaction.response.send_message("❌ Only staff members can use this button!", ephemeral=True)
            return

        modal = TicketCloseReasonModal(self.staff_role_ids, self.closed_cat_id)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Claim", style=discord.ButtonStyle.success, custom_id="ticket_claim_btn")
    async def claim_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.is_staff(interaction.user, interaction.guild):
            await interaction.response.send_message("❌ Only staff members can use this button!", ephemeral=True)
            return

        t_info = ticket_data.setdefault(interaction.channel.id, {})
        if t_info.get("claimed_by"):
            claimed_user = interaction.guild.get_member(t_info["claimed_by"])
            c_name = claimed_user.mention if claimed_user else "Another staff member"
            await interaction.response.send_message(f"⚠️ This ticket is already claimed by {c_name}!", ephemeral=True)
            return

        t_info["claimed_by"] = interaction.user.id
        button.disabled = True
        button.label = "Claimed"
        await interaction.message.edit(view=self)

        embed = discord.Embed(
            title="🖐 Ticket Claimed",
            description=f"This ticket has been claimed by {interaction.user.mention}! They will be assisting you.",
            color=discord.Color.green()
        )
        await interaction.response.send_message(embed=embed)


class TicketOpenButton(discord.ui.Button):
    def __init__(self, btn_config: dict):
        style_val = btn_config["button_style"]
        style_obj = get_button_style(style_val) if isinstance(style_val, str) else style_val

        color_val = btn_config.get("custom_ticket_colour")
        if isinstance(color_val, str):
            color_obj = get_discord_color(color_val)
        elif isinstance(color_val, discord.Color):
            color_obj = color_val
        else:
            color_obj = discord.Color.blue()

        self.btn_config = {
            "button_label": btn_config["button_label"],
            "button_style": style_obj,
            "staff_role_id": btn_config["staff_role_id"],
            "open_cat_id": btn_config["open_cat_id"],
            "closed_cat_id": btn_config["closed_cat_id"],
            "emoji": btn_config.get("emoji"),
            "custom_ticket_title": btn_config.get("custom_ticket_title"),
            "custom_ticket_desc": btn_config.get("custom_ticket_desc"),
            "custom_ticket_colour": color_obj,
        }

        super().__init__(
            label=self.btn_config["button_label"],
            style=self.btn_config["button_style"],
            emoji=self.btn_config["emoji"]
        )

    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        gid = guild.id
        user = interaction.user

        ticket_counter[gid] = ticket_counter.get(gid, 0) + 1
        t_num = ticket_counter[gid]
        t_id = f"{random.randint(100000, 999999)}"

        open_category = guild.get_channel(self.btn_config["open_cat_id"])
        if not open_category or not isinstance(open_category, discord.CategoryChannel):
            await interaction.response.send_message("❌ Target open tickets category not found or invalid!", ephemeral=True)
            return

        all_staff_role_ids = list(ticket_staff_roles.get(gid, set()))
        if self.btn_config["staff_role_id"] not in all_staff_role_ids:
            all_staff_role_ids.append(self.btn_config["staff_role_id"])

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            user: discord.PermissionOverwrite(read_messages=True, send_messages=True, attach_files=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True, manage_channels=True)
        }

        for r_id in all_staff_role_ids:
            s_role = guild.get_role(r_id)
            if s_role:
                overwrites[s_role] = discord.PermissionOverwrite(read_messages=True, send_messages=True)

        try:
            ticket_channel = await guild.create_text_channel(
                name=f"ticket-{t_num}",
                category=open_category,
                overwrites=overwrites
            )
        except discord.HTTPException:
            await interaction.response.send_message("❌ Failed to create ticket channel. Check bot permissions!", ephemeral=True)
            return

        formatted_time = datetime.now().strftime("%Y-%m-%d %H:%M")

        ticket_data[ticket_channel.id] = {
            "number": t_num,
            "ticket_id": t_id,
            "opener_id": user.id,
            "staff_role_ids": all_staff_role_ids,
            "closed_cat_id": self.btn_config["closed_cat_id"],
            "claimed_by": None,
            "closed_by": None,
            "created_at": formatted_time,
            "msg_counts": {},
            "history": []
        }

        final_title = self.btn_config["custom_ticket_title"] or f"Ticket {t_num}"
        final_desc = self.btn_config["custom_ticket_desc"] or f"Hey {user.mention} thanks for opening a support ticket..."
        final_desc = final_desc.replace("[user]", user.mention)

        welcome_embed = discord.Embed(
            title=final_title,
            description=f"{final_desc}\n\nTicket made by {user.mention} | on {formatted_time}",
            color=self.btn_config["custom_ticket_colour"]
        )

        control_view = TicketControlView(all_staff_role_ids, self.btn_config["closed_cat_id"])
        await ticket_channel.send(embed=welcome_embed, view=control_view)

        await interaction.response.send_message(f"✅ Your ticket has been created: {ticket_channel.mention}", ephemeral=True)


class TicketLaunchView(discord.ui.View):
    def __init__(self, buttons_list: list):
        super().__init__(timeout=None)
        for btn_cfg in buttons_list:
            self.add_item(TicketOpenButton(btn_cfg))


def build_ticket_panel_embed(panel_cfg: dict) -> discord.Embed:
    embed = discord.Embed(
        title=panel_cfg["panel_title"],
        description=panel_cfg["panel_desc"],
        color=get_discord_color(panel_cfg["panel_colour"])
    )
    if panel_cfg.get("image_url"):
        embed.set_image(url=panel_cfg["image_url"])
    embed.set_footer(text=f"Powered by {bot.user.name} | made on {panel_cfg['created_on']}")
    return embed


async def ticket_panel_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    gid = interaction.guild.id if interaction.guild else None
    if not gid or gid not in TICKET_PANELS:
        return []

    results = []
    for pid, cfg in TICKET_PANELS[gid].items():
        ch = interaction.guild.get_channel(cfg.get("channel_id")) if interaction.guild else None
        ch_name = f"#{ch.name}" if ch else "channel"
        label = f"{cfg['panel_title']} ({ch_name}) [{pid}]"
        if current.lower() in label.lower() or current in pid:
            results.append(app_commands.Choice(name=label[:100], value=pid))
    return results[:25]


# --- TICKET SETUP MODAL ---
class TicketSetupModal(discord.ui.Modal, title="Ticket Welcome Embed Configuration"):
    def __init__(self, panel_title: str, panel_desc: str, panel_colour: str, staff_team: discord.Role, tickets_open_category: discord.CategoryChannel, tickets_closed_move_to_category: discord.CategoryChannel, button_label: str, button_colour: str, emoji: str = None, attached_image: discord.Attachment = None):
        super().__init__()
        self.panel_title = panel_title
        self.panel_desc = panel_desc
        self.panel_colour = panel_colour
        self.staff_team = staff_team
        self.tickets_open_category = tickets_open_category
        self.tickets_closed_move_to_category = tickets_closed_move_to_category
        self.button_label = button_label
        self.button_colour = button_colour
        self.emoji = emoji
        self.attached_image = attached_image

        self.welcome_title = discord.ui.TextInput(
            label="Ticket Welcome Title",
            placeholder="Support Ticket",
            default="Support Ticket",
            style=discord.TextStyle.short,
            required=True,
            max_length=256
        )
        self.welcome_description = discord.ui.TextInput(
            label="Ticket Welcome Description",
            placeholder="A member of the staff will be here shortly :)",
            default="A member of the staff will be here shortly :)",
            style=discord.TextStyle.paragraph,
            required=True,
            max_length=2000
        )
        self.welcome_colour = discord.ui.TextInput(
            label="Ticket Welcome Embed Colour",
            placeholder="red, green, blurple, grey, blue",
            default="blurple",
            style=discord.TextStyle.short,
            required=True,
            max_length=20
        )

        self.add_item(self.welcome_title)
        self.add_item(self.welcome_description)
        self.add_item(self.welcome_colour)

    async def on_submit(self, interaction: discord.Interaction):
        t_title = self.welcome_title.value.strip()
        t_desc = self.welcome_description.value.strip()
        t_colour = self.welcome_colour.value.strip()

        formatted_date = datetime.now().strftime("%Y-%m-%d %H:%M")
        panel_id = f"{random.randint(100000, 999999)}"

        initial_button = {
            "button_label": self.button_label,
            "button_style": self.button_colour,
            "staff_role_id": self.staff_team.id,
            "open_cat_id": self.tickets_open_category.id,
            "closed_cat_id": self.tickets_closed_move_to_category.id,
            "emoji": self.emoji,
            "custom_ticket_title": t_title,
            "custom_ticket_desc": t_desc,
            "custom_ticket_colour": t_colour
        }

        panel_cfg = {
            "panel_id": panel_id,
            "channel_id": interaction.channel.id,
            "message_id": None,
            "panel_title": self.panel_title,
            "panel_desc": self.panel_desc,
            "panel_colour": self.panel_colour,
            "image_url": self.attached_image.url if self.attached_image else None,
            "created_on": formatted_date,
            "buttons": [initial_button]
        }

        public_embed = build_ticket_panel_embed(panel_cfg)
        view = TicketLaunchView(panel_cfg["buttons"])

        sent_msg = await interaction.channel.send(embed=public_embed, view=view)
        panel_cfg["message_id"] = sent_msg.id
        TICKET_PANELS.setdefault(interaction.guild.id, {})[panel_id] = panel_cfg

        await interaction.response.send_message(f"✅ Support ticket panel deployed successfully! (Panel ID: `{panel_id}`)", ephemeral=True)


# --- PUNISHMENT & EXACT DM MODAL FOR GRANT BUTTON ---
class PunishmentModal(discord.ui.Modal, title="Grant Report & Send DM"):
    def __init__(self, report_num: int, reporter_user_id: int, reported_user_id: int, original_embed: discord.Embed, view: discord.ui.View):
        super().__init__()
        self.report_num = report_num
        self.reporter_user_id = reporter_user_id
        self.reported_user_id = reported_user_id
        self.original_embed = original_embed
        self.parent_view = view

        self.dm_message_input = discord.ui.TextInput(
            label="Exact message to send to reporter's DMs",
            placeholder="Thanks for the report you have been granted the permission to ban the user 📌",
            style=discord.TextStyle.paragraph,
            required=True,
            max_length=2000
        )
        self.add_item(self.dm_message_input)

    async def on_submit(self, interaction: discord.Interaction):
        exact_dm_message = self.dm_message_input.value
        lower_text = exact_dm_message.lower()
        guild = interaction.guild
        target_member = guild.get_member(self.reported_user_id)

        try:
            if target_member:
                if re.search(r'\bban\b', lower_text):
                    await target_member.ban(reason=f"Report #{self.report_num} accepted by {interaction.user}")
                elif re.search(r'\bkick\b', lower_text):
                    user_kick_counts[self.reported_user_id] = user_kick_counts.get(self.reported_user_id, 0) + 1
                    await target_member.kick(reason=f"Report #{self.report_num} accepted by {interaction.user}")
                elif re.search(r'\btimeout\b', lower_text):
                    match = re.search(r'\btimeout\s+(\d+)', lower_text)
                    mins = int(match.group(1)) if match else 10

                    history = user_timeout_history.setdefault(self.reported_user_id, {"count": 0, "total_minutes": 0})
                    history["count"] += 1
                    history["total_minutes"] += mins

                    await target_member.timeout(timedelta(minutes=mins), reason=f"Report #{self.report_num} accepted by {interaction.user}")
        except Exception as e:
            print(f"Failed to execute punishment: {e}")

        new_embed = discord.Embed.from_dict(self.original_embed.to_dict())
        new_embed.color = discord.Color.green()
        new_embed.add_field(name="Status", value=f"✅ **Granted by {interaction.user.mention}**\n**Sent DM:** {exact_dm_message}", inline=False)

        for child in self.parent_view.children:
            child.disabled = True

        await interaction.message.edit(embed=new_embed, view=self.parent_view)
        await interaction.response.send_message(f"✅ Report #{self.report_num} granted and exact message sent to reporter's DMs!", ephemeral=True)

        reporter = guild.get_member(self.reporter_user_id)
        if reporter:
            try:
                await reporter.send(exact_dm_message)
            except discord.HTTPException:
                pass


# --- REPORT REVIEW VIEW ---
class ReportReviewView(discord.ui.View):
    def __init__(self, report_num: int, reporter_user_id: int, reported_user_id: int):
        super().__init__(timeout=None)
        self.report_num = report_num
        self.reporter_user_id = reporter_user_id
        self.reported_user_id = reported_user_id

    async def check_button_perm_and_log(self, interaction: discord.Interaction, action_type: str) -> bool:
        is_auth = is_user_cmd_authorized(interaction.user, interaction.guild, "grant-deny-permission")

        status_str = "Authorized ✅" if is_auth else "Unauthorized Attempt ⛔️"
        log_desc = (
            f"**Action:** Report Review Button (`{action_type}`)\n"
            f"**Report ID:** #{self.report_num}\n"
            f"**Clicked By:** {interaction.user.mention} (`{interaction.user.name}` | ID: `{interaction.user.id}`)\n"
            f"**Channel:** {interaction.channel.mention if interaction.channel else 'Unknown'}\n"
            f"**Authorization Status:** {status_str}"
        )
        log_color = discord.Color.green() if is_auth else discord.Color.red()
        await send_bot_log(interaction.guild, f"🔘 Button Interaction Log: {action_type}", log_desc, log_color)

        if not is_auth:
            await interaction.response.send_message("You do not have the authorization to use the buttons ⛔️", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Grant", style=discord.ButtonStyle.success, custom_id="report_grant_btn")
    async def grant_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self.check_button_perm_and_log(interaction, "Grant"):
            return

        modal = PunishmentModal(
            report_num=self.report_num,
            reporter_user_id=self.reporter_user_id,
            reported_user_id=self.reported_user_id,
            original_embed=interaction.message.embeds[0],
            view=self
        )
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Deny", style=discord.ButtonStyle.danger, custom_id="report_deny_btn")
    async def deny_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self.check_button_perm_and_log(interaction, "Deny"):
            return

        embed = interaction.message.embeds[0]
        new_embed = discord.Embed.from_dict(embed.to_dict())
        new_embed.color = discord.Color.red()
        new_embed.add_field(name="Status", value="❌ **Denied**", inline=False)

        for child in self.children:
            child.disabled = True

        await interaction.message.edit(embed=new_embed, view=self)
        await interaction.response.send_message(f"❌ Report #{self.report_num} denied.", ephemeral=True)

        guild = interaction.guild
        reporter = guild.get_member(self.reporter_user_id)
        if reporter:
            try:
                await reporter.send("The report was denied you arent granted the perm to punish that user ❌")
            except discord.HTTPException:
                pass


# --- EVENT REGISTRATION VIEW ---
class EventRegistrationView(discord.ui.View):
    def __init__(self, event_id: int, guild_id: int, selected_participants: int, selected_substitute_players: int, button_label: str, button_style: discord.ButtonStyle, event_title: str):
        super().__init__(timeout=None)
        self.event_id = event_id
        self.guild_id = guild_id
        self.selected_participants = selected_participants
        self.selected_substitute_players = selected_substitute_players
        self.event_title = event_title

        self.register_button = discord.ui.Button(label=button_label, style=button_style, custom_id=f"register_{event_id}")
        self.register_button.callback = self.button_callback
        self.add_item(self.register_button)

    async def button_callback(self, interaction: discord.Interaction):
        user_id = interaction.user.id
        gid = interaction.guild.id
        event = active_events.get(gid, {}).get(self.event_id)

        if not event or event["status"] == "closed":
            await interaction.response.send_message("❌ This event is currently closed!", ephemeral=True)
            return

        if event["status"] == "paused":
            await interaction.response.send_message("🕑 The event is currently paused", ephemeral=True)
            return

        g_bans = event_bans.get(gid, set())
        if user_id in g_bans:
            await interaction.response.send_message("❌ You are banned from participating in events.", ephemeral=True)
            return

        g_timeouts = event_timeouts.get(gid, {})
        if user_id in g_timeouts and g_timeouts[user_id] > 0:
            remaining = g_timeouts[user_id]
            await interaction.response.send_message(f"❌ You are timed out from event registrations! ({remaining} event(s) remaining)", ephemeral=True)
            return

        if user_id in [p["user_id"] for p in event["participants"]]:
            await interaction.response.send_message("❌️ You have already registered for this event", ephemeral=True)
            return

        if user_id not in user_minecraft_ids:
            modal = MinecraftIdModal(self.event_id, self.event_title)
            await interaction.response.send_modal(modal)
            return

        event["participants"].append({"user_id": user_id, "member": interaction.user})
        await interaction.response.send_message(
            f"✅ Minecraft ID `{user_minecraft_ids[user_id]}` verified & successfully registered for **{self.event_title}**!",
            ephemeral=True
        )


# --- Moderation Setup View & Component Selects ---

class ImagesNotAllowedChannelSelect(discord.ui.ChannelSelect):
    def __init__(self):
        super().__init__(
            placeholder="Select channel where images are not allowed...",
            channel_types=[discord.ChannelType.text],
            min_values=0,
            max_values=1,
            row=0
        )

    async def callback(self, interaction: discord.Interaction):
        select = interaction.data.get('values', [])
        if select:
            self.view.images_not_allowed_id = int(select[0])
        await interaction.response.defer()


class EmojiLimitSelect(discord.ui.Select):
    def __init__(self):
        options = [discord.SelectOption(label=f"{i} Emoji(s)", value=str(i)) for i in range(1, 11)]
        super().__init__(placeholder="Select Emoji Spam Limit (1-10)...", min_values=1, max_values=1, options=options, row=2)

    async def callback(self, interaction: discord.Interaction):
        self.view.emoji_limit = int(self.values[0])
        await interaction.response.defer()


class CooldownSelect(discord.ui.Select):
    def __init__(self):
        options = [discord.SelectOption(label=f"{i} Second(s)", value=str(i)) for i in range(1, 6)]
        super().__init__(placeholder="Select Cooldown Time (1-5s)...", min_values=1, max_values=1, options=options, row=3)

    async def callback(self, interaction: discord.Interaction):
        self.view.cooldown_seconds = int(self.values[0])
        await interaction.response.defer()


class ModerationSetupView(discord.ui.View):
    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=180)
        self.guild = guild
        self.images_not_allowed_id = None
        self.emoji_limit = None
        self.cooldown_seconds = None

        self.add_item(ImagesNotAllowedChannelSelect())
        self.add_item(EmojiLimitSelect())
        self.add_item(CooldownSelect())

    @discord.ui.button(label="Save & Activate Moderation", style=discord.ButtonStyle.success, row=4)
    async def confirm_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.emoji_limit is None or self.cooldown_seconds is None:
            await interaction.response.send_message("❌ Please select both an **Emoji Limit** and a **Cooldown Time** before saving!", ephemeral=True)
            return

        ACTIVE_MODERATION_SETTINGS[self.guild.id] = {
            "images_not_allowed_id": self.images_not_allowed_id,
            "emoji_limit": self.emoji_limit,
            "cooldown": self.cooldown_seconds
        }

        channel_obj = self.guild.get_channel(self.images_not_allowed_id) if self.images_not_allowed_id else None
        ch_name = channel_obj.name if channel_obj else "None"

        await interaction.response.send_message(
            f"🛡️ **Moderation Activated Successfully!**\n• **Images Not Allowed Channel:** `{ch_name}`\n• **Private Channels / Slurs / Links Filter:** `Enforced Everywhere` 🔒\n• **Embed Images:** `Exempted (Preserved)` ✨",
            ephemeral=True
        )


# Tasks
@tasks.loop(seconds=5)
async def live_updates():
    for gid, events_dict in active_events.items():
        for event_id, event in events_dict.items():
            if event["status"] == "active" and event.get("listing_message"):
                participants = event["participants"]
                mentions = "  ".join([p["member"].mention for p in participants]) if participants else "No members joined yet."
                embed = discord.Embed(title="Joined members", description=mentions, color=discord.Color.blurple())
                embed.set_footer(text=f"Members of {event['title']}")
                try:
                    await event["listing_message"].edit(embed=embed)
                except discord.HTTPException:
                    pass


@tasks.loop(seconds=10)
async def check_scheduled_messages():
    now = datetime.now()
    for item in scheduled_messages[:]:
        if now >= item["target_time"]:
            try:
                if item["is_embed"]:
                    embed = discord.Embed(description=item["message"], color=discord.Color.blurple())
                    await item["channel"].send(embed=embed)
                else:
                    await item["channel"].send(item["message"])
            except discord.HTTPException:
                pass
            scheduled_messages.remove(item)


@tasks.loop(hours=168)
async def weekly_active_time_reset():
    user_active_seconds.clear()
    now = datetime.now()
    for uid in list(user_session_start.keys()):
        user_session_start[uid] = now


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user}! 🚀")
    if not live_updates.is_running():
        live_updates.start()
    if not check_scheduled_messages.is_running():
        check_scheduled_messages.start()
    if not weekly_active_time_reset.is_running():
        weekly_active_time_reset.start()
    try:
        synced = await bot.tree.sync()
        print(f"Synced {len(synced)} slash command(s). ✅")
    except Exception as e:
        print(f"Failed to sync commands: {e} ❌")


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot or not message.guild:
        await bot.process_commands(message)
        return

    guild_id = message.guild.id
    user_id = message.author.id

    settings = ACTIVE_MODERATION_SETTINGS.get(guild_id)

    if settings:
        content_lower = message.content.lower()

        message_words = set(re.findall(r'\b\w+\b', content_lower))
        if message_words.intersection(GLOBAL_SWEAR_WORDS):
            try:
                await message.delete()
                await message.author.send(f"hey, {message.author.mention} don't use bad words! 😡")
            except Exception:
                pass
            return

        if "http://" in content_lower or "https://" in content_lower or "discord.gg/" in content_lower:
            try:
                await message.delete()
                await message.guild.kick(message.author, reason="Sent unauthorized link/invite (http/https/discord.gg).")
            except Exception:
                pass
            return

        no_img_channel_id = settings.get("images_not_allowed_id")
        if no_img_channel_id and message.channel.id == no_img_channel_id:
            if message.attachments and not message.embeds:
                try:
                    await message.delete()
                    await message.author.send("⚠️ Direct image files are not allowed in this specific channel!")
                except Exception:
                    pass
                return

        emoji_limit = settings["emoji_limit"]
        custom_emojis = re.findall(r'<a?:\w+:\d+>', message.content)
        unicode_emojis = re.findall(r'[\U0001f000-\U0001f9ff]', message.content)
        if len(custom_emojis) + len(unicode_emojis) >= emoji_limit:
            try:
                await message.delete()
                await message.author.send(f"hey, {message.author.mention} don't send too many emojis 😡")
            except Exception:
                pass
            return

        cooldown_limit = settings["cooldown"]
        if guild_id not in SPAM_TRACKER:
            SPAM_TRACKER[guild_id] = {}

        current_time = time.time()
        if user_id in SPAM_TRACKER[guild_id]:
            if current_time - SPAM_TRACKER[guild_id][user_id]["last_time"] < cooldown_limit:
                SPAM_TRACKER[guild_id][user_id]["strikes"] += 1
                strikes = SPAM_TRACKER[guild_id][user_id]["strikes"]
                try:
                    await message.delete()
                    await message.author.send(f"⚠️ Slow down! Strike {strikes}/7 😡")
                except Exception:
                    pass
                if strikes >= 7:
                    try:
                        await message.guild.kick(message.author, reason="Anti-Spam rate limit exceeded.")
                        del SPAM_TRACKER[guild_id][user_id]
                    except Exception:
                        pass
                return
            else:
                SPAM_TRACKER[guild_id][user_id]["last_time"] = current_time
        else:
            SPAM_TRACKER[guild_id][user_id] = {"last_time": current_time, "strikes": 0}

    user_message_counts[user_id] = user_message_counts.get(user_id, 0) + 1

    if message.channel and message.channel.id in ticket_data:
        t_info = ticket_data[message.channel.id]
        msg_counts = t_info.setdefault("msg_counts", {})
        msg_counts[user_id] = msg_counts.get(user_id, 0) + 1

        history = t_info.setdefault("history", [])
        history.append(f"• **{message.author.display_name}**: {message.content}")
        if len(history) > 200:
            history.pop(0)

    content = message.content.strip()
    if content:
        if user_id not in user_last_messages:
            user_last_messages[user_id] = []
        last_msgs = user_last_messages[user_id]
        if last_msgs and last_msgs[-1] == content:
            user_repetition_flags[user_id] = True
        last_msgs.append(content)
        if len(last_msgs) > 5:
            last_msgs.pop(0)

    await bot.process_commands(message)


@bot.event
async def on_presence_update(before, after):
    user_id = after.id
    was_online = before.status != discord.Status.offline and before.status != discord.Status.invisible
    is_online = after.status != discord.Status.offline and after.status != discord.Status.invisible

    now = datetime.now()
    if not was_online and is_online:
        user_session_start[user_id] = now
    elif was_online and not is_online:
        if user_id in user_session_start:
            duration = (now - user_session_start[user_id]).total_seconds()
            user_active_seconds[user_id] = user_active_seconds.get(user_id, 0) + duration
            del user_session_start[user_id]


@bot.event
async def on_member_remove(member):
    try:
        async for entry in member.guild.audit_logs(limit=3, action=discord.AuditLogAction.kick):
            if entry.target.id == member.id:
                user_kick_counts[member.id] = user_kick_counts.get(member.id, 0) + 1
                break
    except discord.Forbidden:
        pass


@bot.event
async def on_member_update(before: discord.Member, after: discord.Member):
    guild = after.guild
    config = booster_configs.get(guild.id)
    if not config:
        return

    if before.premium_since is None and after.premium_since is not None:
        role = guild.get_role(config["role_id"])
        if role:
            try:
                await after.add_roles(role, reason="Server Boost Reward")
            except discord.HTTPException:
                pass

        announce_channel = guild.get_channel(config["booster_channel_id"])
        if announce_channel:
            embed = build_booster_embed(after, guild, config)
            try:
                await announce_channel.send(content=after.mention, embed=embed)
            except discord.HTTPException:
                pass

        await update_booster_list_message(guild, config)
        await send_bot_log(guild, "💎 New Server Boost", f"{after.mention} boosted the server!", discord.Color.magenta())

    elif before.premium_since is not None and after.premium_since is None:
        await update_booster_list_message(guild, config)


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.CheckFailure):
        msg = "❌ You do not have permission or authorization required to use this command!"
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)
    else:
        print(f"Unhandled command error: {error}")


# --- COMMAND GROUPS ---
setup_group = app_commands.Group(name="setup", description="Setup commands")
add_group = app_commands.Group(name="add", description="Add items")
remove_group = app_commands.Group(name="remove", description="Remove items")
a_group = app_commands.Group(name="a", description="Application commands")
close_group = app_commands.Group(name="close", description="Close commands")
open_group = app_commands.Group(name="open", description="Open commands")
schedule_group = app_commands.Group(name="schedule", description="Schedule commands")
post_group = app_commands.Group(name="post", description="Post commands")
e_group = app_commands.Group(name="e", description="Event commands")
try_group = app_commands.Group(name="try", description="Test commands")
sid_group = app_commands.Group(name="sid", description="Staff SID commands")


# --- Giveaway Slash Commands ---

@bot.tree.command(name="announce-giveaway", description="Creates an interactive giveaway event.")
@app_commands.describe(
    name="Title of the giveaway (supports @Role and :custom_emoji:)",
    description="Description of the giveaway (supports @Role and :custom_emoji:)",
    prize="Prize name (announced when giveaway ends)",
    note="Note displayed under the image",
    winners="Number of winners (1-15)",
    embed_colour="Embed color",
    button_label="Button label (supports custom emojis like :giveaway:)",
    end_in="Duration before giveaway ends",
    role_more_chance="Role for more winning chance",
    more_chance="Chance multiplier",
    attached_image="Attached image"
)
@app_commands.choices(
    embed_colour=[
        app_commands.Choice(name="Red", value="red"),
        app_commands.Choice(name="Green", value="green"),
        app_commands.Choice(name="Purple", value="purple"),
        app_commands.Choice(name="Pink", value="pink")
    ],
    end_in=[
        app_commands.Choice(name="1 day", value=1),
        app_commands.Choice(name="2 day", value=2),
        app_commands.Choice(name="3 day", value=3),
        app_commands.Choice(name="4 day", value=4),
        app_commands.Choice(name="5 day", value=5),
        app_commands.Choice(name="6 day", value=6),
        app_commands.Choice(name="7 day", value=7)
    ],
    more_chance=[
        app_commands.Choice(name="1x", value=1),
        app_commands.Choice(name="2x", value=2),
        app_commands.Choice(name="3x", value=3)
    ]
)
@requires_cmd_perm("announce-giveaway")
async def announce_giveaway(
    interaction: discord.Interaction,
    name: str,
    description: str,
    prize: str,
    note: str,
    winners: int,
    embed_colour: str,
    button_label: str,
    end_in: int = 1,
    role_more_chance: discord.Role = None,
    more_chance: int = 1,
    attached_image: discord.Attachment = None
):
    if winners < 1 or winners > 15:
        await interaction.response.send_message("❌ Winners count must be between 1 and 15.", ephemeral=True)
        return

    color_map = {
        "red": discord.Color.red(),
        "green": discord.Color.green(),
        "purple": discord.Color.purple(),
        "pink": discord.Color.from_rgb(255, 105, 180)
    }
    embed_color = color_map.get(embed_colour, discord.Color.blue())

    total_seconds = end_in * 86400
    end_time = datetime.utcnow() + timedelta(days=end_in)
    end_text = format_end_button_label(end_time)
    giveaway_id = str(random.randint(100000, 999999))
    target_channel = interaction.channel
    guild = interaction.guild

    ACTIVE_GIVEAWAYS[giveaway_id] = {
        "active": True,
        "entrants": [],
        "banned": [],
        "timed_out": [],
        "winners_count": winners,
        "prize": prize,
        "channel_id": target_channel.id,
        "end_time": end_time,
        "end_text": end_text,
        "boost_role": role_more_chance,
        "multiplier": more_chance,
        "embed_color": embed_color
    }

    host_avatar_url = interaction.user.display_avatar.url
    bot_avatar_url = bot.user.display_avatar.url if bot.user else None

    formatted_title = format_plain_text(name, guild)
    formatted_description = format_embed_text(description, guild)
    formatted_note = format_plain_text(note, guild)
    clean_btn_label, btn_emoji = parse_button_label_and_emoji(button_label, guild)

    embed = discord.Embed(
        title=formatted_title,
        description=formatted_description,
        color=embed_color
    )
    embed.set_author(name=interaction.user.name, icon_url=host_avatar_url)

    if attached_image:
        embed.set_image(url=attached_image.url)

    embed.set_footer(text=formatted_note, icon_url=bot_avatar_url)

    view = GiveawayButtonView(
        giveaway_id=giveaway_id,
        end_text=end_text,
        button_label=clean_btn_label,
        button_emoji=btn_emoji
    )
    msg = await target_channel.send(embed=embed, view=view)
    ACTIVE_GIVEAWAYS[giveaway_id]["message_id"] = msg.id

    await interaction.response.send_message(
        f"✅ Giveaway created with ID `{giveaway_id}` in {target_channel.mention}! Ends on **{end_text}** 🎉",
        ephemeral=True
    )

    async def end_giveaway_task():
        await asyncio.sleep(total_seconds)
        await close_giveaway(bot, giveaway_id)

    asyncio.create_task(end_giveaway_task())


@bot.tree.command(name="stop-giveaway", description="Stops an active giveaway.")
@app_commands.describe(event_id="Giveaway ID")
@app_commands.autocomplete(event_id=giveaway_autocomplete)
@requires_cmd_perm("stop-giveaway")
async def stop_giveaway(interaction: discord.Interaction, event_id: str):
    if event_id not in ACTIVE_GIVEAWAYS or not ACTIVE_GIVEAWAYS[event_id]["active"]:
        await interaction.response.send_message(f"❌ Active giveaway `{event_id}` not found.", ephemeral=True)
        return
    await close_giveaway(bot, event_id)
    await interaction.response.send_message(f"🛑 Giveaway `{event_id}` has been stopped.", ephemeral=True)


@bot.tree.command(name="giveaway-ban", description="Bans a user from a giveaway.")
@app_commands.describe(event_id="Giveaway ID", member="Member")
@app_commands.autocomplete(event_id=giveaway_autocomplete)
@requires_cmd_perm("giveaway-ban")
async def giveaway_ban(interaction: discord.Interaction, event_id: str, member: discord.Member):
    g_data = ACTIVE_GIVEAWAYS.get(event_id)
    if not g_data:
        await interaction.response.send_message("❌ Giveaway not found.", ephemeral=True)
        return
    if member.id not in g_data["banned"]:
        g_data["banned"].append(member.id)
        if member.id in g_data["entrants"]:
            g_data["entrants"].remove(member.id)
        await interaction.response.send_message(f"🔨 Banned {member.mention} from giveaway `{event_id}`.", ephemeral=True)
    else:
        await interaction.response.send_message("ℹ️ User is already banned.", ephemeral=True)


@bot.tree.command(name="giveaway-unban", description="Unbans a user from a giveaway.")
@app_commands.describe(event_id="Giveaway ID", member="Member")
@app_commands.autocomplete(event_id=giveaway_autocomplete)
@requires_cmd_perm("giveaway-unban")
async def giveaway_unban(interaction: discord.Interaction, event_id: str, member: discord.Member):
    g_data = ACTIVE_GIVEAWAYS.get(event_id)
    if not g_data:
        await interaction.response.send_message("❌ Giveaway not found.", ephemeral=True)
        return
    if member.id in g_data["banned"]:
        g_data["banned"].remove(member.id)
        await interaction.response.send_message(f"🔓 Unbanned {member.mention} from giveaway `{event_id}`.", ephemeral=True)
    else:
        await interaction.response.send_message("ℹ️ User is not banned from this giveaway.", ephemeral=True)


@bot.tree.command(name="giveaway-timeout", description="Times out a user from a giveaway.")
@app_commands.describe(event_id="Giveaway ID", member="Member", duration_seconds="Seconds")
@app_commands.autocomplete(event_id=giveaway_autocomplete)
@requires_cmd_perm("giveaway-timeout")
async def giveaway_timeout(interaction: discord.Interaction, event_id: str, member: discord.Member, duration_seconds: int):
    g_data = ACTIVE_GIVEAWAYS.get(event_id)
    if not g_data:
        await interaction.response.send_message("❌ Giveaway not found.", ephemeral=True)
        return
    if member.id not in g_data["timed_out"]:
        g_data["timed_out"].append(member.id)
        if member.id in g_data["entrants"]:
            g_data["entrants"].remove(member.id)
        await interaction.response.send_message(
            f"⏱️ Timed out {member.mention} from giveaway `{event_id}` for {duration_seconds}s.",
            ephemeral=True
        )

        async def remove_to():
            await asyncio.sleep(duration_seconds)
            if member.id in g_data["timed_out"]:
                g_data["timed_out"].remove(member.id)

        asyncio.create_task(remove_to())
    else:
        await interaction.response.send_message("ℹ️ User already timed out.", ephemeral=True)


# --- /staff-id, /revoke-staff & /sid list Commands ---
@bot.tree.command(name="staff-id", description="Generates a unique 15-digit Staff ID and sends it to the staff member's DMs")
@app_commands.describe(staff="Choose a person to send the Staff ID to")
@requires_cmd_perm("staff-id")
async def staff_id_cmd(interaction: discord.Interaction, staff: discord.Member):
    global staff_id_counter
    await interaction.response.defer(ephemeral=True)

    staff_id_counter += 1
    num = staff_id_counter
    unique_sid = generate_unique_15_digit_sid()
    launched_date = datetime.now().strftime("%Y-%m-%d")
    position_str = get_staff_position_str(staff)

    record = {
        "number": num,
        "sid": unique_sid,
        "status": "Valid",
        "guild_id": interaction.guild.id,
        "staff_id": staff.id,
        "staff_name": staff.name,
        "staff_display_name": staff.display_name,
        "staff_position": position_str,
        "staff_pfp_url": staff.display_avatar.url,
        "launched_date": launched_date,
        "launched_by_id": interaction.user.id,
        "launched_by_mention": interaction.user.mention,
        "launched_by_name": interaction.user.display_name,
        "revoked_by": None,
        "revoked_at": None,
    }

    STAFF_SIDS[unique_sid] = record
    USER_STAFF_SIDS.setdefault(staff.id, []).append(unique_sid)

    dm_embed = discord.Embed(
        title=f"Staff ID (#{num})",
        description=(
            f"**Staff Name:** {staff.mention} (`{staff.name}`)\n"
            f"**Staff Position:** {position_str} `:staff pfp:`\n"
            f"**Staff ID lauched:** `{launched_date}`\n"
            f"**Staff ID Lauched by** {interaction.user.mention} (`{interaction.user.display_name}`)\n"
            f"**SID:** `{unique_sid}`\n\n"
            f"**Note: Do not share your staff ID with anyone it is crucial to Transfer staff**"
        ),
        color=discord.Color.blurple(),
        timestamp=datetime.now()
    )
    dm_embed.set_thumbnail(url=staff.display_avatar.url)

    try:
        await staff.send(embed=dm_embed)
        await interaction.followup.send(
            f"✅ Staff ID **(#{num})** with SID `{unique_sid}` sent to {staff.mention}'s DMs!",
            ephemeral=True
        )
        await send_bot_log(
            interaction.guild,
            "🆔 Staff ID Launched",
            f"**Staff ID:** `#{num}`\n**SID:** `{unique_sid}`\n**Staff:** {staff.mention}\n**Launched By:** {interaction.user.mention}",
            discord.Color.blue()
        )
    except Exception:
        await interaction.followup.send(
            f"⚠️ Generated Staff ID **(#{num})** with SID `{unique_sid}`, but could not DM {staff.mention} (DMs may be closed).",
            ephemeral=True
        )


@bot.tree.command(name="revoke-staff", description="Deactivates/revokes a 15-digit Staff SID by entering its SID")
@app_commands.describe(sid="Enter the 15-digit Staff SID to revoke")
@requires_cmd_perm("revoke-staff")
async def revoke_staff_cmd(interaction: discord.Interaction, sid: str):
    clean_sid = sid.strip()
    record = STAFF_SIDS.get(clean_sid)

    if not record or record.get("guild_id") != interaction.guild.id:
        await interaction.response.send_message(f"❌ No Staff ID found for SID `{clean_sid}` in this server!", ephemeral=True)
        return

    if record.get("status") == "Revoked":
        await interaction.response.send_message(f"⚠️ Staff SID `{clean_sid}` is already **Revoked**!", ephemeral=True)
        return

    revoked_time = datetime.now().strftime("%Y-%m-%d %H:%M")
    record["status"] = "Revoked"
    record["revoked_by"] = interaction.user.mention
    record["revoked_at"] = revoked_time

    await interaction.response.send_message(
        f"⛔ Staff SID `{clean_sid}` (`#{record['number']}` for <@{record['staff_id']}>) has been marked as **Revoked**.",
        ephemeral=True
    )
    await send_bot_log(
        interaction.guild,
        "⛔ Staff SID Revoked",
        f"**SID:** `{clean_sid}` (`#{record['number']}`)\n**Staff:** <@{record['staff_id']}>\n**Revoked By:** {interaction.user.mention}\n**Status:** `Revoked`",
        discord.Color.red()
    )


@sid_group.command(name="list", description="Shows the list of Staff SIDs in this server (Admin or authorized only)")
@requires_cmd_perm("sid list")
async def sid_list_cmd(interaction: discord.Interaction):
    gid = interaction.guild.id
    guild_records = [rec for rec in STAFF_SIDS.values() if rec.get("guild_id") == gid]

    if not guild_records:
        await interaction.response.send_message("ℹ️ No Staff SIDs have been issued in this server yet.", ephemeral=True)
        return

    lines = []
    for rec in guild_records:
        status_emoji = "✅" if rec.get("status", "Valid") == "Valid" else "⛔"
        lines.append(
            f"{status_emoji} **#{rec['number']}** | SID: `{rec['sid']}` | Staff: <@{rec['staff_id']}> | Status: `{rec.get('status', 'Valid')}`"
        )

    description_text = "\n".join(lines)
    if len(description_text) > 3900:
        description_text = description_text[-3900:]

    embed = discord.Embed(
        title=f"🆔 Staff SID List — {interaction.guild.name}",
        description=description_text,
        color=discord.Color.blurple(),
        timestamp=datetime.now()
    )
    embed.set_footer(text=f"Total SIDs: {len(guild_records)}")
    await interaction.response.send_message(embed=embed, ephemeral=True)


# --- Single /ask-id Command ---
@bot.tree.command(name="ask-id", description="DMs a user to verify and replace their Minecraft ID")
@app_commands.describe(
    person="The user to send the DM to",
    title="Embed title",
    description="Embed description",
    button_colour="Button color (red/green/yellow)",
    embed_colour="Embed color (red/green/yellow)",
    button_label="Button text",
    attached_image="Optional image attachment"
)
@app_commands.choices(
    button_colour=[
        app_commands.Choice(name="Red", value="red"),
        app_commands.Choice(name="Green", value="green"),
        app_commands.Choice(name="Yellow", value="yellow")
    ],
    embed_colour=[
        app_commands.Choice(name="Red", value="red"),
        app_commands.Choice(name="Green", value="green"),
        app_commands.Choice(name="Yellow", value="yellow")
    ]
)
@requires_cmd_perm("ask-id")
async def ask_id(
    interaction: discord.Interaction,
    person: discord.Member,
    title: str,
    description: str,
    button_colour: str,
    embed_colour: str,
    button_label: str,
    attached_image: discord.Attachment = None
):
    await interaction.response.defer(ephemeral=True)

    embed_color_map = {
        "red": discord.Color.red(),
        "green": discord.Color.green(),
        "yellow": discord.Color.yellow()
    }
    btn_style_map = {
        "red": discord.ButtonStyle.danger,
        "green": discord.ButtonStyle.success,
        "yellow": discord.ButtonStyle.secondary
    }

    embed = discord.Embed(
        title=title,
        description=description,
        color=embed_color_map.get(embed_colour.lower(), get_discord_color(embed_colour)),
        timestamp=discord.utils.utcnow()
    )
    if attached_image:
        embed.set_image(url=attached_image.url)

    view = AskMinecraftIdView(
        guild_id=interaction.guild.id,
        target_user_id=person.id,
        button_label=button_label,
        button_style=btn_style_map.get(button_colour.lower(), get_button_style(button_colour)),
        embed=embed
    )

    try:
        sent_dm = await person.send(embed=embed, view=view)
        view.dm_message = sent_dm
        await interaction.followup.send(f"✅ Sent Minecraft ID request DM to {person.mention}!", ephemeral=True)
        await send_bot_log(
            interaction.guild,
            "🆔 /ask-id Prompt Sent",
            f"**Sent By:** {interaction.user.mention}\n**Recipient:** {person.mention} (`{person.id}`)\n**Title:** {title}",
            discord.Color.blue()
        )
    except Exception:
        await interaction.followup.send(f"❌ Could not DM {person.mention}. Their DMs may be disabled.", ephemeral=True)


# --- /ask-spotlight Command ---
@bot.tree.command(name="ask-spotlight", description="Sends a spotlight commission prompt to a target user's DM")
@app_commands.describe(
    target="The person to send the spotlight commission DM to",
    title="Title of the DM embed",
    description="Description of the spotlight commission DM embed",
    embed_colour="Choose embed color (yellow/green/purple)",
    button_colour="Choose button color (yellow/green/purple)",
    button_label="Label on the button",
    attached_image="Optional image attachment from gallery"
)
@app_commands.choices(
    embed_colour=[
        app_commands.Choice(name="Yellow", value="yellow"),
        app_commands.Choice(name="Green", value="green"),
        app_commands.Choice(name="Purple", value="purple"),
    ],
    button_colour=[
        app_commands.Choice(name="Yellow", value="yellow"),
        app_commands.Choice(name="Green", value="green"),
        app_commands.Choice(name="Purple", value="purple"),
    ]
)
@requires_cmd_perm("ask-spotlight")
async def ask_spotlight(
    interaction: discord.Interaction,
    target: discord.Member,
    title: str,
    description: str,
    embed_colour: str,
    button_colour: str,
    button_label: str,
    attached_image: discord.Attachment = None
):
    await interaction.response.defer(ephemeral=True)

    embed_color_map = {
        "yellow": discord.Color.yellow(),
        "green": discord.Color.green(),
        "purple": discord.Color.purple(),
    }
    btn_style_map = {
        "yellow": discord.ButtonStyle.secondary,
        "green": discord.ButtonStyle.success,
        "purple": discord.ButtonStyle.primary,
    }

    embed = discord.Embed(
        title=title,
        description=description,
        color=embed_color_map.get(embed_colour.lower(), discord.Color.purple()),
        timestamp=discord.utils.utcnow()
    )
    if attached_image:
        embed.set_image(url=attached_image.url)

    view = SpotlightDMView(
        guild_id=interaction.guild.id,
        target_user=target,
        button_label=button_label,
        button_style=btn_style_map.get(button_colour.lower(), discord.ButtonStyle.primary)
    )

    try:
        await target.send(embed=embed, view=view)
        await interaction.followup.send(f"✅ Sent spotlight commission prompt to {target.mention}'s DMs!", ephemeral=True)
    except Exception:
        await interaction.followup.send(f"❌ Could not DM {target.mention}. Their DMs may be disabled.", ephemeral=True)


# --- /spotlight Command ---
@bot.tree.command(name="spotlight", description="Posts a submitted spotlight commission entry in the current channel")
@app_commands.describe(whose_spotlight="Choose from users who submitted a spotlight")
@app_commands.autocomplete(whose_spotlight=spotlight_user_autocomplete)
@requires_cmd_perm("spotlight")
async def spotlight(interaction: discord.Interaction, whose_spotlight: str):
    gid = interaction.guild.id if interaction.guild else None
    entry = SPOTLIGHT_SUBMISSIONS.get(gid, {}).get(whose_spotlight)

    if not entry:
        await interaction.response.send_message("❌ Spotlight submission not found for that user.", ephemeral=True)
        return

    member = interaction.guild.get_member(entry["user_id"]) if interaction.guild else None
    mention_str = member.mention if member else f"<@{entry['user_id']}>"
    title_name = member.display_name if member else entry.get("display_name", "Spotlight")

    embed = discord.Embed(
        title=f"🌟 Spotlight — {title_name}",
        description=f"**User:** {mention_str}\n\n{entry['text']}",
        color=discord.Color.gold(),
        timestamp=datetime.now()
    )
    if member:
        embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text=f"Submitted on {entry.get('submitted_at', '')}")

    await interaction.channel.send(embed=embed)
    await interaction.response.send_message(f"✅ Spotlight for {mention_str} posted in {interaction.channel.mention}!", ephemeral=True)


# --- Additional Commands ---

@bot.tree.command(name="dm", description="Sends a custom DM to a user.")
@app_commands.describe(person="The user to send the DM to", message="The message text to send")
@requires_cmd_perm("dm")
async def dm(interaction: discord.Interaction, person: discord.Member, message: str):
    dm_content = f"**Message sent by {interaction.user.name}**\n{message}"
    try:
        await person.send(dm_content)
        await interaction.response.send_message(f"✅ Custom DM successfully sent to {person.mention}!", ephemeral=True)
    except Exception:
        await interaction.response.send_message(f"❌ Failed to send DM to {person.mention}. Their DMs might be closed.", ephemeral=True)


@bot.tree.command(name="verification", description="Sets up a Minecraft verification embed.")
@app_commands.describe(
    title="Title",
    description="Description",
    embed_colour="Color",
    button_colour="Button Color",
    button_label="Label",
    attached_image="Optional image attachment"
)
@requires_cmd_perm("verification")
async def verification(
    interaction: discord.Interaction,
    title: str,
    description: str,
    embed_colour: str,
    button_colour: str,
    button_label: str,
    after_verification_assigned_role: discord.Role = None,
    channel: discord.TextChannel = None,
    channel_to_send_id: discord.TextChannel = None,
    attached_image: discord.Attachment = None
):
    target_channel = channel or interaction.channel
    color_map = {"red": discord.Color.red(), "green": discord.Color.green(), "blue": discord.Color.blue()}
    style_map = {"red": discord.ButtonStyle.danger, "green": discord.ButtonStyle.success, "blue": discord.ButtonStyle.primary}

    embed = discord.Embed(title=title, description=description, color=color_map.get(embed_colour.lower(), discord.Color.blue()), timestamp=discord.utils.utcnow())
    if attached_image:
        embed.set_image(url=attached_image.url)

    view = MainVerificationView(
        button_label=button_label,
        button_style=style_map.get(button_colour.lower(), discord.ButtonStyle.primary),
        role_to_assign=after_verification_assigned_role,
        log_channel=channel_to_send_id
    )
    await target_channel.send(embed=embed, view=view)
    await interaction.response.send_message(f"✅ Verification panel deployed to {target_channel.mention}!", ephemeral=True)


@bot.tree.command(name="activate-moderation", description="Opens the moderation setup panel.")
@requires_cmd_perm("activate-moderation")
async def activate_moderation(interaction: discord.Interaction):
    view = ModerationSetupView(interaction.guild)
    embed = discord.Embed(
        title="🛡️ Moderation Setup Panel",
        description="Configure your strict filters, private channel protection, and image bans below.",
        color=discord.Color.blue()
    )
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


@bot.tree.command(name="deactivated-moderation", description="Deactivates moderation.")
@requires_cmd_perm("deactivated-moderation")
async def deactivated_moderation(interaction: discord.Interaction):
    guild_id = interaction.guild.id
    if guild_id in ACTIVE_MODERATION_SETTINGS:
        del ACTIVE_MODERATION_SETTINGS[guild_id]
        if guild_id in SPAM_TRACKER:
            del SPAM_TRACKER[guild_id]
        await interaction.response.send_message("🛑 **Moderation has been successfully deactivated.**", ephemeral=True)
    else:
        await interaction.response.send_message("ℹ️ Moderation was not active.", ephemeral=True)


# --- /SETUP PANEL COMMAND ---
@setup_group.command(name="panel", description="Set up a support ticket panel with custom embed modal")
@app_commands.describe(
    title="Title of the public panel embed",
    description="Description message inside the public panel embed",
    embed_colour="Choose public panel embed color (red/green/blurple/grey/blue)",
    button_label="Text label on the ticket button",
    button_colour="Choose button style (red/green/blurple/grey/blue)",
    staff_team="Role of the staff team handling tickets",
    tickets_open_category="Category where new ticket channels will open",
    tickets_closed_move_to_category="Category where closed ticket channels will move",
    emoji="Optional custom emoji or standard emoji on the button",
    attached_image="Optional image attachment for the public panel embed"
)
@app_commands.choices(
    embed_colour=[
        app_commands.Choice(name="Red", value="red"),
        app_commands.Choice(name="Green", value="green"),
        app_commands.Choice(name="Blurple", value="blurple"),
        app_commands.Choice(name="Grey", value="grey"),
        app_commands.Choice(name="Blue", value="blue"),
    ],
    button_colour=[
        app_commands.Choice(name="Red", value="red"),
        app_commands.Choice(name="Green", value="green"),
        app_commands.Choice(name="Blurple", value="blurple"),
        app_commands.Choice(name="Grey", value="grey"),
        app_commands.Choice(name="Blue", value="blue"),
    ]
)
@requires_cmd_perm("setup panel")
async def setup_panel(
    interaction: discord.Interaction,
    title: str,
    description: str,
    embed_colour: str,
    button_label: str,
    button_colour: str,
    staff_team: discord.Role,
    tickets_open_category: discord.CategoryChannel,
    tickets_closed_move_to_category: discord.CategoryChannel,
    emoji: str = None,
    attached_image: discord.Attachment = None
):
    modal = TicketSetupModal(
        panel_title=title,
        panel_desc=description,
        panel_colour=embed_colour,
        staff_team=staff_team,
        tickets_open_category=tickets_open_category,
        tickets_closed_move_to_category=tickets_closed_move_to_category,
        button_label=button_label,
        button_colour=button_colour,
        emoji=emoji,
        attached_image=attached_image
    )
    await interaction.response.send_modal(modal)


# --- /ADD BUTTON COMMAND ---
@add_group.command(name="button", description="Adds a new ticket button to an existing ticket panel and reposts it")
@app_commands.describe(
    ticket="Choose from running ticket panels",
    button_colour="Choose button color (red/green/yellow)",
    button_label="Text on the new ticket button",
    tickets_opened_category="Category where new tickets for this button open",
    tickets_closed_move_to_category="Category where closed tickets for this button move",
    emoji="Optional emoji on the button"
)
@app_commands.choices(
    button_colour=[
        app_commands.Choice(name="Red", value="red"),
        app_commands.Choice(name="Green", value="green"),
        app_commands.Choice(name="Yellow", value="yellow"),
    ]
)
@app_commands.autocomplete(ticket=ticket_panel_autocomplete)
@requires_cmd_perm("add button")
async def add_button(
    interaction: discord.Interaction,
    ticket: str,
    button_colour: str,
    button_label: str,
    tickets_opened_category: discord.CategoryChannel,
    tickets_closed_move_to_category: discord.CategoryChannel,
    emoji: str = None
):
    await interaction.response.defer(ephemeral=True)
    gid = interaction.guild.id
    panel_cfg = TICKET_PANELS.get(gid, {}).get(ticket)

    if not panel_cfg:
        await interaction.followup.send("❌ Selected ticket panel not found!", ephemeral=True)
        return

    panel_channel = interaction.guild.get_channel(panel_cfg["channel_id"])
    if not panel_channel:
        await interaction.followup.send("❌ Original ticket panel channel no longer exists!", ephemeral=True)
        return

    old_msg_id = panel_cfg.get("message_id")
    if old_msg_id:
        try:
            old_msg = await panel_channel.fetch_message(old_msg_id)
            await old_msg.delete()
        except Exception:
            pass

    base_btn = panel_cfg["buttons"][0] if panel_cfg.get("buttons") else {}
    staff_role_id = base_btn.get("staff_role_id")
    if not staff_role_id:
        staff_role_id = interaction.guild.default_role.id

    new_btn_cfg = {
        "button_label": button_label,
        "button_style": button_colour,
        "staff_role_id": staff_role_id,
        "open_cat_id": tickets_opened_category.id,
        "closed_cat_id": tickets_closed_move_to_category.id,
        "emoji": emoji,
        "custom_ticket_title": base_btn.get("custom_ticket_title", "Support Ticket"),
        "custom_ticket_desc": base_btn.get("custom_ticket_desc", "A member of the staff will be here shortly :)"),
        "custom_ticket_colour": base_btn.get("custom_ticket_colour", "blurple")
    }

    panel_cfg["buttons"].append(new_btn_cfg)

    reposted_embed = build_ticket_panel_embed(panel_cfg)
    reposted_view = TicketLaunchView(panel_cfg["buttons"])

    new_msg = await panel_channel.send(embed=reposted_embed, view=reposted_view)
    panel_cfg["message_id"] = new_msg.id

    await interaction.followup.send(f"✅ Added button **{button_label}** and reposted panel in {panel_channel.mention}!", ephemeral=True)
    await send_bot_log(
        interaction.guild,
        "🔘 Ticket Panel Button Added",
        f"**Panel:** `{panel_cfg['panel_title']}` (`{ticket}`)\n**New Button:** `{button_label}` (`{button_colour}`)\n**Open Category:** {tickets_opened_category.mention}\n**Closed Category:** {tickets_closed_move_to_category.mention}",
        discord.Color.green()
    )


# --- /ADD STAFF COMMAND ---
@add_group.command(name="staff", description="Adds a role to the ticket handling staff team")
@app_commands.describe(role="The staff role to grant access to ticket handling")
@requires_cmd_perm("add staff")
async def add_staff(interaction: discord.Interaction, role: discord.Role):
    gid = interaction.guild.id
    guild_staff = ticket_staff_roles.setdefault(gid, set())

    if role.id in guild_staff:
        await interaction.response.send_message(f"🚫 Role **{role.name}** is already in the ticket staff team!", ephemeral=True)
        return

    guild_staff.add(role.id)
    msg = f"✅ Added role **{role.name}** to the ticket handling staff team!"
    await interaction.response.send_message(msg, ephemeral=True)
    await send_bot_log(interaction.guild, "🎟️ Ticket Staff Added", msg, discord.Color.green())


# --- APPLICATION SYSTEM COMMANDS ---
@a_group.command(name="create", description="Creates an interactive application panel")
@app_commands.describe(
    name="Title of the application embed",
    description="Description of the application panel",
    embed_colour="Choose embed color (lime/red)",
    button_colour="Choose button style (lime/red)",
    button_label="Text label on the application button",
    channel_to_send_the_form="Channel where the application submission embed will be sent",
    accepted_role="Role to give if the person is accepted for the form",
    attached_image_in_the_embed="Optional attached image attachment"
)
@app_commands.choices(
    embed_colour=[
        app_commands.Choice(name="Lime", value="lime"),
        app_commands.Choice(name="Red", value="red"),
    ],
    button_colour=[
        app_commands.Choice(name="Lime", value="lime"),
        app_commands.Choice(name="Red", value="red"),
    ]
)
@requires_cmd_perm("a create")
async def a_create(
    interaction: discord.Interaction,
    name: str,
    description: str,
    embed_colour: str,
    button_colour: str,
    button_label: str,
    channel_to_send_the_form: discord.TextChannel,
    accepted_role: discord.Role = None,
    attached_image_in_the_embed: discord.Attachment = None
):
    gid = interaction.guild.id
    app_id = f"{random.randint(100000, 999999)}"

    embed_col = get_discord_color(embed_colour)
    btn_style = get_button_style(button_colour)

    embed = discord.Embed(title=name, description=description, color=embed_col)
    if attached_image_in_the_embed:
        embed.set_image(url=attached_image_in_the_embed.url)

    embed.set_footer(text=f"||Created by {interaction.user.name} | Application id: {app_id}||")

    role_id = accepted_role.id if accepted_role else None

    applications_data.setdefault(gid, {})[app_id] = {
        "id": app_id,
        "title": name,
        "is_open": True,
        "form_channel_id": channel_to_send_the_form.id,
        "target_role_id": role_id,
        "questions": []
    }

    view = ApplicationLaunchView(app_id, name, button_label, btn_style, [], channel_to_send_the_form.id, role_id)
    await interaction.channel.send(embed=embed, view=view)
    await interaction.response.send_message(f"✅ Application panel successfully created with ID `{app_id}`!", ephemeral=True)


@add_group.command(name="question", description="Adds a question to a specific application modal (max 10)")
@app_commands.describe(
    application_id="The 6-digit ID of the application",
    question_to_add_in_the_modal="The question text label",
    question_s_placeholder="Placeholder text inside the text input box",
    question_description="Default descriptive text / example for the question",
    long_answer_or_short_answer="Choose Short Answer (up to 50 words) or Long Answer (up to 1000 characters)"
)
@app_commands.choices(
    long_answer_or_short_answer=[
        app_commands.Choice(name="Short Answer (max 50 words)", value="short"),
        app_commands.Choice(name="Long Answer (max 1000 characters)", value="long")
    ]
)
@requires_cmd_perm("add question")
async def add_question(
    interaction: discord.Interaction,
    application_id: str,
    question_to_add_in_the_modal: str,
    question_s_placeholder: str,
    question_description: str,
    long_answer_or_short_answer: str
):
    gid = interaction.guild.id
    app_info = applications_data.get(gid, {}).get(application_id)

    if not app_info:
        await interaction.response.send_message("❌ Application ID not found in server records!", ephemeral=True)
        return

    if len(app_info["questions"]) >= 10:
        await interaction.response.send_message("⚠️ You can only add up to 10 questions per application!", ephemeral=True)
        return

    app_info["questions"].append({
        "label": question_to_add_in_the_modal,
        "placeholder": question_s_placeholder,
        "description": question_description,
        "type": long_answer_or_short_answer
    })

    total_q = len(app_info["questions"])
    type_label = "Short Answer (max 50 words)" if long_answer_or_short_answer == "short" else "Long Answer (max 1000 characters)"
    await interaction.response.send_message(f"✅ Added question **#{total_q}** ({type_label}) to application `{application_id}`!", ephemeral=True)


@close_group.command(name="application", description="Closes an application panel")
@app_commands.describe(application_id="The 6-digit ID of the application to close")
@requires_cmd_perm("close application")
async def close_application(interaction: discord.Interaction, application_id: str):
    gid = interaction.guild.id
    app_info = applications_data.get(gid, {}).get(application_id)

    if not app_info:
        await interaction.response.send_message("❌ Application ID not found!", ephemeral=True)
        return

    app_info["is_open"] = False
    await interaction.response.send_message(f"🔒 Application `{application_id}` has been **closed**.", ephemeral=True)


@open_group.command(name="application", description="Reopens a closed application panel")
@app_commands.describe(application_id="The 6-digit ID of the closed application to reopen")
@requires_cmd_perm("open application")
async def open_application(interaction: discord.Interaction, application_id: str):
    gid = interaction.guild.id
    app_info = applications_data.get(gid, {}).get(application_id)

    if not app_info:
        await interaction.response.send_message("❌ Application ID not found!", ephemeral=True)
        return

    app_info["is_open"] = True
    await interaction.response.send_message(f"🔓 Application `{application_id}` has been **reopened**.", ephemeral=True)


# --- AUTHORIZE & UNAUTHORIZE COMMANDS (WITH CMD-1, CMD-2, CMD-3 AND ALL) ---
def _resolve_authorize_cmds(raw_cmds: list[str | None]) -> tuple[list[str] | None, str | None]:
    selected = []
    for c in raw_cmds:
        if not c:
            continue
        c_clean = c.strip().lower()
        if c_clean == "all":
            return list(ALL_AUTHORIZABLE_COMMANDS), None
        if c_clean not in ALL_AUTHORIZABLE_COMMANDS:
            return None, c
        if c_clean not in selected:
            selected.append(c_clean)
    return selected, None


@bot.tree.command(name="authorize", description="Authorizes a role or person for commands or 'all' commands at once")
@app_commands.describe(
    cmd_1="First command to authorize (or 'all')",
    cmd_2="Optional second command to authorize",
    cmd_3="Optional third command to authorize",
    role="Optional role to authorize",
    person="Optional person to authorize"
)
@app_commands.autocomplete(
    cmd_1=authorize_cmd_autocomplete,
    cmd_2=authorize_cmd_autocomplete,
    cmd_3=authorize_cmd_autocomplete
)
@can_run_authorize()
async def authorize(
    interaction: discord.Interaction,
    cmd_1: str,
    cmd_2: str = None,
    cmd_3: str = None,
    role: discord.Role = None,
    person: discord.Member = None
):
    selected_cmds, invalid_cmd = _resolve_authorize_cmds([cmd_1, cmd_2, cmd_3])
    if invalid_cmd:
        await interaction.response.send_message(f"❌ Invalid command `{invalid_cmd}`! Please pick from the autocomplete list.", ephemeral=True)
        return

    if not role and not person:
        await interaction.response.send_message("❌ Please specify at least a role or a person to authorize!", ephemeral=True)
        return

    gid = interaction.guild.id
    guild_perms = cmd_permissions.setdefault(gid, {})

    target_labels = []
    if role:
        authorized_roles_global.setdefault(gid, set()).add(role.id)
        target_labels.append(f"role **{role.name}**")
    if person:
        target_labels.append(f"user {person.mention}")
    target_str = " and ".join(target_labels)

    newly_added_cmds = []
    already_had_cmds = []

    for cmd_name in selected_cmds:
        cmd_set = guild_perms.setdefault(cmd_name, set())
        added_for_this_cmd = False
        if role and role.id not in cmd_set:
            cmd_set.add(role.id)
            added_for_this_cmd = True
        if person and person.id not in cmd_set:
            cmd_set.add(person.id)
            added_for_this_cmd = True

        if added_for_this_cmd:
            newly_added_cmds.append(f"`{cmd_name}`")
        else:
            already_had_cmds.append(f"`{cmd_name}`")

    if not newly_added_cmds and already_had_cmds:
        await interaction.response.send_message(
            f"🚫 The {target_str} already had access to the selected command(s)!",
            ephemeral=True
        )
        return

    if len(newly_added_cmds) > 15:
        added_display = f"**ALL ({len(newly_added_cmds)}) commands**"
    else:
        added_display = ", ".join(newly_added_cmds)

    msg = f"✅ Authorized {target_str} for: {added_display}!"
    await interaction.response.send_message(msg, ephemeral=True)
    await send_bot_log(interaction.guild, "🔓 Authorization Configured", msg, discord.Color.green())


@bot.tree.command(name="unauthorize", description="Revokes authorization of a role or person for commands or 'all' commands")
@app_commands.describe(
    cmd_1="First command to unauthorize (or 'all')",
    cmd_2="Optional second command to unauthorize",
    cmd_3="Optional third command to unauthorize",
    role="Optional role to unauthorize",
    person="Optional person to unauthorize"
)
@app_commands.autocomplete(
    cmd_1=authorize_cmd_autocomplete,
    cmd_2=authorize_cmd_autocomplete,
    cmd_3=authorize_cmd_autocomplete
)
@can_run_authorize()
async def unauthorize(
    interaction: discord.Interaction,
    cmd_1: str,
    cmd_2: str = None,
    cmd_3: str = None,
    role: discord.Role = None,
    person: discord.Member = None
):
    selected_cmds, invalid_cmd = _resolve_authorize_cmds([cmd_1, cmd_2, cmd_3])
    if invalid_cmd:
        await interaction.response.send_message(f"❌ Invalid command `{invalid_cmd}`! Please pick from the autocomplete list.", ephemeral=True)
        return

    if not role and not person:
        await interaction.response.send_message("❌ Please specify at least a role or a person to unauthorize!", ephemeral=True)
        return

    gid = interaction.guild.id
    guild_perms = cmd_permissions.setdefault(gid, {})

    target_labels = []
    if role:
        target_labels.append(f"role **{role.name}**")
    if person:
        target_labels.append(f"user {person.mention}")
    target_str = " and ".join(target_labels)

    removed_cmds = []
    for cmd_name in selected_cmds:
        cmd_set = guild_perms.setdefault(cmd_name, set())
        removed_for_this_cmd = False
        if role and role.id in cmd_set:
            cmd_set.discard(role.id)
            removed_for_this_cmd = True
        if person and person.id in cmd_set:
            cmd_set.discard(person.id)
            removed_for_this_cmd = True

        if removed_for_this_cmd:
            removed_cmds.append(f"`{cmd_name}`")

    if cmd_1.strip().lower() == "all" and role:
        authorized_roles_global.setdefault(gid, set()).discard(role.id)

    if not removed_cmds:
        await interaction.response.send_message(
            f"⛔️ The {target_str} was not authorized for the selected command(s)!",
            ephemeral=True
        )
        return

    if len(removed_cmds) > 15:
        removed_display = f"**ALL ({len(removed_cmds)}) commands**"
    else:
        removed_display = ", ".join(removed_cmds)

    msg = f"❌ Unauthorized {target_str} from: {removed_display}!"
    await interaction.response.send_message(msg, ephemeral=True)
    await send_bot_log(interaction.guild, "🔒 Authorization Revoked", msg, discord.Color.red())


# --- /LOGS COMMAND ---
@bot.tree.command(name="logs", description="Sets the channel where command surveillance logs are sent")
@app_commands.describe(channel="The channel where audit logs will be posted")
@requires_cmd_perm("log")
async def logs_command(interaction: discord.Interaction, channel: discord.TextChannel):
    gid = interaction.guild.id
    logs_channel_id[gid] = channel.id
    await interaction.response.send_message(f"✅ Bot surveillance logs channel successfully set to {channel.mention}!", ephemeral=True)
    await send_bot_log(interaction.guild, "📋 Logs Channel Configured", f"Command surveillance log channel was set to {channel.mention} by {interaction.user.mention}.", discord.Color.purple())


# --- /BOOSTER SETUP COMMAND ---
@bot.tree.command(name="booster", description="Sets up the custom server booster embed and tracking system")
@app_commands.describe(
    title="Title of the booster embed",
    description="Custom description text inside the embed",
    role_to_assign="Role given automatically when someone boosts",
    embed_colour="Choose embed color (pink/purple/red/green)",
    booster_channel="Channel where the booster announcement embed will be sent",
    booster_list="Channel where the active boosters list will be maintained",
    attached_image="Optional image attachment from gallery"
)
@app_commands.choices(
    embed_colour=[
        app_commands.Choice(name="Pink", value="pink"),
        app_commands.Choice(name="Purple", value="purple"),
        app_commands.Choice(name="Red", value="red"),
        app_commands.Choice(name="Green", value="green"),
    ]
)
@requires_cmd_perm("booster")
async def booster_setup(
    interaction: discord.Interaction,
    title: str,
    description: str,
    role_to_assign: discord.Role,
    embed_colour: str,
    booster_channel: discord.TextChannel,
    booster_list: discord.TextChannel,
    attached_image: discord.Attachment = None
):
    await interaction.response.defer(ephemeral=True)
    gid = interaction.guild.id

    booster_configs[gid] = {
        "title": title,
        "description": description,
        "role_id": role_to_assign.id,
        "colour": embed_colour,
        "booster_channel_id": booster_channel.id,
        "booster_list_channel_id": booster_list.id,
        "image_url": attached_image.url if attached_image else None,
        "booster_list_msg_id": None
    }

    await update_booster_list_message(interaction.guild, booster_configs[gid])

    await interaction.followup.send(
        f"✅ **Booster system successfully configured!**\n"
        f"📢 **Announcement Channel:** {booster_channel.mention}\n"
        f"📋 **Booster List Channel:** {booster_list.mention}\n"
        f"🎭 **Reward Role:** {role_to_assign.mention}\n"
        f"🎨 **Embed Color:** `{embed_colour.capitalize()}`",
        ephemeral=True
    )


# --- /RE-BOOSTER COMMAND ---
@bot.tree.command(name="re-booster", description="Deletes and resets the current server booster setup")
@requires_cmd_perm("re-booster")
async def re_booster(interaction: discord.Interaction):
    gid = interaction.guild.id
    if gid not in booster_configs:
        await interaction.response.send_message("⚠️ There is no active booster setup to delete!", ephemeral=True)
        return

    del booster_configs[gid]
    await interaction.response.send_message("🗑️ **Current booster setup has been deleted!** You can run `/booster` anytime to set it up again.", ephemeral=True)


# --- /TRY BOOST COMMAND ---
@try_group.command(name="boost", description="Sends a test booster embed in the current channel using your profile")
@requires_cmd_perm("try boost")
async def try_boost(interaction: discord.Interaction):
    gid = interaction.guild.id
    config = booster_configs.get(gid)

    if not config:
        await interaction.response.send_message("❌ No booster setup found! Please run `/booster` first before testing.", ephemeral=True)
        return

    test_embed = build_booster_embed(interaction.user, interaction.guild, config)
    await interaction.channel.send(content=f"🧪 *(Test Preview)* {interaction.user.mention}", embed=test_embed)
    await interaction.response.send_message("✅ Test booster embed sent!", ephemeral=True)


# --- HELPER TO BUILD MEMBER INFO EMBED ---
async def build_member_info_embed(interaction: discord.Interaction, user: discord.Member, header_note: str = None) -> discord.Embed:
    gid = interaction.guild.id
    target_channel = interaction.channel

    collected_messages = []
    try:
        async for msg in target_channel.history(limit=2000):
            if msg.author.id == user.id and msg.content.strip():
                collected_messages.append(f"• {msg.content}")
                if len(collected_messages) >= 200:
                    break
    except Exception:
        pass

    collected_messages.reverse()
    messages_str = "\n".join(collected_messages) if collected_messages else f"*No recent messages found in {target_channel.mention}.*"

    if len(messages_str) > 3100:
        messages_str = "...(oldest messages trimmed to fit Discord limit)\n" + messages_str[-3100:]

    rank_str = user.top_role.mention if user.top_role else "None"
    total_msgs = user_message_counts.get(user.id, 0)
    active_time = get_active_time_str(user.id)
    current_time_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    kicks_count = user_kick_counts.get(user.id, 0)
    t_data = user_timeout_history.get(user.id, {"count": 0, "total_minutes": 0})
    timeout_count = t_data["count"]
    timeout_time_formatted = format_timeout_duration(t_data["total_minutes"])

    mc_id_val = user_minecraft_ids.get(user.id, ASKED_MINECRAFT_IDS.get(gid, {}).get(user.id, "Not Registered / Linked Yet"))

    intro_line = (
        f"{header_note}\n\n"
        f"Hey, {interaction.user.mention} you have opened the info file of {user.mention} "
        f"here is his info check it out wisely\n\n"
        if header_note else
        f"Hey, {interaction.user.mention} you have opened the info file of {user.mention} "
        f"here is his info check it out wisely\n\n"
    )

    embed = discord.Embed(
        title=f"Info about {user.display_name}",
        description=(
            f"{intro_line}"
            f"**Username & Discord Id**\n`{user.name}` (`{user.id}`)\n\n"
            f"**Minecraft ID**\n`{mc_id_val}`\n\n"
            f"**Rank**\n{rank_str}\n\n"
            f"**Timeouts**\n{timeout_count} time{'s' if timeout_count != 1 else ''} [{timeout_time_formatted}]\n\n"
            f"**Kicks**\n{kicks_count} time{'s' if kicks_count != 1 else ''}\n\n"
            f"**Total messages sent**\n{total_msgs:,}\n\n"
            f"**Total time online**\n{active_time}\n\n"
            f"**Messages that he sent (Latest {len(collected_messages)}/200 in {target_channel.mention})**\n{messages_str}\n\n"
            f"If you find anything suspicious you can submit a report for this person using **/submit** thank you :)\n\n"
            f"||Command used by {interaction.user.mention}| at {current_time_str}||"
        ),
        color=discord.Color.blue()
    )
    embed.set_thumbnail(url=user.display_avatar.url)
    return embed


# --- RESTRICTED /INFO COMMAND ---
@bot.tree.command(name="info", description="Displays detailed security info for a user, Minecraft ID, Staff SID, or ticket")
@app_commands.describe(
    person="Optional member to inspect",
    ticket="Optional 6-digit ticket ID to inspect",
    minecraft_id="Optional Minecraft username or UUID to look up registered owner's info",
    sid="Optional 15-digit Staff SID to look up Staff ID details"
)
@requires_cmd_perm("info")
async def info(
    interaction: discord.Interaction,
    person: discord.Member = None,
    ticket: str = None,
    minecraft_id: str = None,
    sid: str = None
):
    await interaction.response.defer(ephemeral=True)
    gid = interaction.guild.id

    if sid:
        clean_sid = sid.strip()
        record = STAFF_SIDS.get(clean_sid)
        if not record:
            await interaction.followup.send(f"❌ No Staff ID record found for SID `{clean_sid}`!", ephemeral=True)
            return

        staff_member = interaction.guild.get_member(record["staff_id"]) if interaction.guild else None
        current_pos = get_staff_position_str(staff_member) if staff_member else record["staff_position"]
        staff_mention = staff_member.mention if staff_member else f"<@{record['staff_id']}>"
        pfp_url = staff_member.display_avatar.url if staff_member else record["staff_pfp_url"]
        status_val = record.get("status", "Valid")
        embed_color = discord.Color.blurple() if status_val == "Valid" else discord.Color.red()

        sid_embed = discord.Embed(
            title=f"Staff ID (#{record['number']})",
            description=(
                f"**SID:** `{record['sid']}`\n"
                f"**Status:** `{status_val}`\n\n"
                f"**Staff Name:** {staff_mention} (`{record['staff_name']}`)\n"
                f"**Staff Position:** {current_pos} `:staff pfp:`\n"
                f"**Staff ID lauched:** `{record['launched_date']}`\n"
                f"**Staff ID Lauched by** {record['launched_by_mention']}"
            ),
            color=embed_color,
            timestamp=datetime.now()
        )
        sid_embed.set_thumbnail(url=pfp_url)
        await interaction.followup.send(embed=sid_embed, ephemeral=True)
        return

    if minecraft_id:
        owner_uid = find_user_by_minecraft_id(interaction.guild, minecraft_id)
        if not owner_uid:
            await interaction.followup.send(f"❌ Minecraft ID `{minecraft_id}` is not registered to any user in this server!", ephemeral=True)
            return

        owner_member = interaction.guild.get_member(owner_uid)
        if not owner_member:
            await interaction.followup.send(f"❌ Registered user (`{owner_uid}`) for Minecraft ID `{minecraft_id}` is no longer in this server!", ephemeral=True)
            return

        member_embed = await build_member_info_embed(
            interaction,
            owner_member,
            header_note=f"**Minecraft ID:** `{minecraft_id}`"
        )
        await interaction.followup.send(embed=member_embed, ephemeral=True)
        return

    if ticket:
        archived_tickets = ticket_archive_by_id.get(gid, {})
        t_info = archived_tickets.get(ticket)

        if not t_info:
            for ch_id, data in ticket_data.items():
                if data.get("ticket_id") == ticket:
                    t_info = data
                    break

        if not t_info:
            await interaction.followup.send("❌ Ticket ID not found in server records!", ephemeral=True)
            return

        t_num = t_info.get("number")
        opener = interaction.guild.get_member(t_info.get("opener_id"))
        opener_str = opener.mention if opener else f"User ID `{t_info.get('opener_id')}`"

        claimer = interaction.guild.get_member(t_info.get("claimed_by")) if t_info.get("claimed_by") else None
        claimer_str = claimer.mention if claimer else "None"

        closer = interaction.guild.get_member(t_info.get("closed_by")) if t_info.get("closed_by") else None
        closer_str = closer.mention if closer else "Not Closed Yet"

        history_msgs = t_info.get("history", [])[-200:]
        history_str = "\n".join(history_msgs) if history_msgs else "*No messages recorded.*"
        if len(history_str) > 3400:
            history_str = "...(oldest messages trimmed to fit Discord embed limit)\n" + history_str[-3400:]

        embed = discord.Embed(
            title=f"Ticket {t_num}",
            description=(
                f"Hey, {interaction.user.mention} you used a ticket info command for some reason "
                f"here is all the information for ticket **{t_num}**\n\n"
                f"**Ticket opened by**\n{opener_str}\n\n"
                f"**Ticket claimed by**\n{claimer_str}\n\n"
                f"**Ticket closed by**\n{closer_str}\n\n"
                f"**The messages sent in the ticket (Latest 200)**\n{history_str}"
            ),
            color=discord.Color.blue()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)
        return

    user = person or interaction.user
    member_embed = await build_member_info_embed(interaction, user)
    await interaction.followup.send(embed=member_embed, ephemeral=True)


# --- /POST MESSAGE COMMAND ---
@post_group.command(name="message", description="Posts a message to a specific channel (plain or embed)")
@app_commands.describe(
    message="The text content to post",
    channel="The channel where the message will be sent",
    embed="Send as an embed (true/false)",
    attached_image="Optional static image from gallery",
    attached_animated="Optional animated image/GIF from gallery"
)
@requires_cmd_perm("post message")
async def post_message(
    interaction: discord.Interaction,
    message: str,
    channel: discord.TextChannel,
    embed: bool,
    attached_image: discord.Attachment = None,
    attached_animated: discord.Attachment = None
):
    await interaction.response.defer(ephemeral=True)
    try:
        files = []
        if attached_image:
            files.append(await attached_image.to_file())
        if attached_animated:
            files.append(await attached_animated.to_file())

        if embed:
            announcement_embed = discord.Embed(
                description=message,
                color=discord.Color.blurple(),
                timestamp=datetime.now()
            )
            announcement_embed.set_footer(
                text=f"Announcement by {interaction.user.display_name}",
                icon_url=interaction.user.display_avatar.url
            )
            if attached_image:
                announcement_embed.set_image(url=attached_image.url)
            elif attached_animated:
                announcement_embed.set_image(url=attached_animated.url)

            await channel.send(
                embed=announcement_embed,
                files=files if files else discord.utils.MISSING
            )
        else:
            await channel.send(
                content=message,
                files=files if files else discord.utils.MISSING
            )

        await interaction.followup.send(f"✅ Successfully posted message to {channel.mention}!", ephemeral=True)
    except discord.HTTPException:
        await interaction.followup.send("❌ Failed to send message to the specified channel.", ephemeral=True)


# --- DIRECT /SUBMIT SLASH COMMAND ---
@bot.tree.command(name="submit", description="Submits a staff report for rule violations")
@app_commands.describe(
    reported_person="The member who broke the rule",
    reporting_person="The member who reported the issue",
    evidence_picture="Upload the evidence photo from your gallery",
    violation="Describe the rule violation",
    submit_report_channel="The channel where the report embed will be sent"
)
@requires_cmd_perm("submit")
async def submit(
    interaction: discord.Interaction,
    reported_person: discord.User,
    reporting_person: discord.User,
    evidence_picture: discord.Attachment,
    violation: str,
    submit_report_channel: discord.TextChannel
):
    global report_counter
    report_counter += 1

    staff_id = interaction.user.id
    user_report_counts[staff_id] = user_report_counts.get(staff_id, 0) + 1
    user_ordinal_str = get_ordinal(user_report_counts[staff_id])

    embed = discord.Embed(
        title=f"Report #{report_counter}",
        description=(
            f"A member of the staff {interaction.user.mention} had submitted a report "
            f"about a person violating the rules of the community. Higher-ups please review the report and deliver justice"
        ),
        color=discord.Color.blurple(),
        timestamp=datetime.now()
    )
    embed.set_thumbnail(url=interaction.user.display_avatar.url)

    embed.add_field(name="1) Reported Person", value=f"Ans:\n{reported_person.mention} (`{reported_person.id}`)", inline=False)
    embed.add_field(name="2) Reporting Person", value=f"Ans:\n{reporting_person.mention} (`{reporting_person.id}`)", inline=False)
    embed.add_field(name="3) Violation", value=f"Ans:\n{violation}", inline=False)
    embed.add_field(name="4) Evidence Picture", value="Ans:\n*(Attached Image Below)*", inline=False)

    embed.set_image(url=evidence_picture.url)
    embed.set_footer(text=f"This is the {user_ordinal_str} report created by {interaction.user.display_name}")

    view = ReportReviewView(
        report_num=report_counter,
        reporter_user_id=interaction.user.id,
        reported_user_id=reported_person.id
    )

    try:
        await submit_report_channel.send(embed=embed, view=view)
        await interaction.response.send_message(f"✅ Report #{report_counter} successfully submitted to {submit_report_channel.mention}!", ephemeral=True)
    except discord.HTTPException:
        await interaction.response.send_message("❌ Failed to send report embed to the specified channel.", ephemeral=True)


# --- MODERATION COMMAND (/warn - Accessible to Timeout Perms OR /authorize) ---
@bot.tree.command(name="warn", description="Warns a member and sends a warning DM")
@app_commands.describe(person="The member to warn", reason="Reason for warning")
@requires_warn_perm()
async def warn(interaction: discord.Interaction, person: discord.Member, reason: str = "No reason provided"):
    try:
        await person.send(f"⚠️ You have received a warning in **{interaction.guild.name}**.\nReason: `{reason}`")
    except discord.HTTPException:
        pass

    await interaction.response.send_message(f"⚠️ Successfully warned {person.mention} and sent a warning DM for: `{reason}`", ephemeral=True)
    await send_bot_log(interaction.guild, "⚠️ Member Warned", f"**Moderator:** {interaction.user.mention}\n**Target:** {person.mention}\n**Reason:** `{reason}`", discord.Color.orange())


# --- EVENT COMMANDS (/e create, /e pause, /e close, /e ban, /e disqualify, /e timeout) ---
@e_group.command(name="create", description="Creates an event panel with custom text, optional thread & attached image (sent by executor)")
@app_commands.describe(
    message="Custom message text to send",
    selected_participants="Number of main participants that can be selected",
    selected_substitute_players="Number of substitute players that can be selected",
    button_colour="Choose button style: green or red",
    roles_to_assign_after_selection="The role given upon registration",
    sent_list_of_members_in="Channel where the selected members list will be posted when paused",
    join_member_listing_channel="Channel to show live updating list of joined members",
    title="Title of the event",
    description="Description of the event",
    button_label="Text to display on the registration button",
    schedule_date="Optional date (yy/mm/dd or mm/dd format)",
    schedule_time="Optional time in HH:MM format (24-hour)",
    thread_name="Optional thread title to create on the message",
    thread_message="Optional message to send inside the created thread",
    attached_image="Optional image attachment from gallery"
)
@app_commands.choices(
    button_colour=[
        app_commands.Choice(name="Green", value="green"),
        app_commands.Choice(name="Red", value="red"),
    ]
)
@requires_cmd_perm("e create")
async def e_create(
    interaction: discord.Interaction,
    message: str,
    selected_participants: int,
    selected_substitute_players: int,
    button_colour: str,
    roles_to_assign_after_selection: discord.Role,
    sent_list_of_members_in: discord.TextChannel,
    join_member_listing_channel: discord.TextChannel,
    title: str,
    description: str,
    button_label: str,
    schedule_date: str = None,
    schedule_time: str = "12:00",
    thread_name: str = None,
    thread_message: str = None,
    attached_image: discord.Attachment = None
):
    event_id = random.randint(100000, 999999)
    gid = interaction.guild.id

    style_mapping = {
        "green": discord.ButtonStyle.success,
        "red": discord.ButtonStyle.danger,
    }
    btn_style = style_mapping.get(button_colour, discord.ButtonStyle.success)

    schedule_str_display = "None"
    if schedule_date:
        try:
            parsed_date = parse_flexible_date(schedule_date)
            time_parts = schedule_time.split(":")
            hour = int(time_parts[0])
            minute = int(time_parts[1]) if len(time_parts) > 1 else 0
            target_time = parsed_date.replace(hour=hour, minute=minute, second=0, microsecond=0)

            if target_time <= datetime.now():
                await interaction.response.send_message("❌ The scheduled date/time must be in the future!", ephemeral=True)
                return

            scheduled_messages.append({
                "channel": join_member_listing_channel,
                "message": f"⏰ **Scheduled Event Notice**: Event **{title}** (`{event_id}`) is starting now!",
                "target_time": target_time,
                "is_embed": False
            })
            schedule_str_display = target_time.strftime('%Y-%m-%d %H:%M')
        except ValueError:
            await interaction.response.send_message("❌ Invalid schedule date/time format!", ephemeral=True)
            return

    await interaction.response.defer(ephemeral=True)

    sent_preset_msg = None
    try:
        webhook = await interaction.channel.create_webhook(name=interaction.user.display_name)
        files = [await attached_image.to_file()] if attached_image else []
        sent_preset_msg = await webhook.send(
            content=message,
            files=files,
            username=interaction.user.display_name,
            avatar_url=interaction.user.display_avatar.url,
            wait=True
        )
        await webhook.delete()
    except Exception:
        files = [await attached_image.to_file()] if attached_image else []
        sent_preset_msg = await interaction.channel.send(content=message, files=files)

    if sent_preset_msg and thread_name and thread_message:
        try:
            thread = await sent_preset_msg.create_thread(name=thread_name)
            try:
                t_webhook = await interaction.channel.create_webhook(name=interaction.user.display_name)
                await t_webhook.send(
                    content=thread_message,
                    thread=thread,
                    username=interaction.user.display_name,
                    avatar_url=interaction.user.display_avatar.url
                )
                await t_webhook.delete()
            except Exception:
                await thread.send(thread_message)
        except Exception as e:
            print(f"Failed to create event thread: {e}")

    guild_events = active_events.setdefault(gid, {})
    guild_events[event_id] = {
        "status": "active",
        "max": selected_participants,
        "sub_max": selected_substitute_players,
        "participants": [],
        "title": title,
        "log_channel": sent_list_of_members_in,
        "join_channel": join_member_listing_channel,
        "role": roles_to_assign_after_selection,
        "selected_chosen": [],
        "view": None,
        "message": None,
        "listing_message": None,
    }

    embed = discord.Embed(title=title, description=description, color=discord.Color.green())
    footer_text = f"Created by {interaction.user} | event id : {event_id}"
    if schedule_date:
        footer_text += f" | Scheduled: {schedule_str_display}"
    embed.set_footer(text=footer_text)

    view = EventRegistrationView(event_id, gid, selected_participants, selected_substitute_players, button_label, btn_style, title)
    guild_events[event_id]["view"] = view

    reg_msg = await interaction.channel.send(embed=embed, view=view)
    guild_events[event_id]["message"] = reg_msg

    initial_embed = discord.Embed(title="Joined members", description="No members joined yet.", color=discord.Color.blurple())
    initial_embed.set_footer(text=f"Members of {title}")
    try:
        listing_msg = await join_member_listing_channel.send(embed=initial_embed)
        guild_events[event_id]["listing_message"] = listing_msg
    except discord.HTTPException:
        pass

    await interaction.followup.send(f"✅ Event **{title}** (`{event_id}`) launched!", ephemeral=True)


@e_group.command(name="pause", description="Pauses event, randomly selects players, DMs them, and logs list")
@app_commands.describe(event_id="The 6-digit unique ID of the event")
@requires_cmd_perm("e pause")
async def e_pause(interaction: discord.Interaction, event_id: int):
    gid = interaction.guild.id
    guild_events = active_events.get(gid, {})
    if event_id not in guild_events:
        await interaction.response.send_message("❌ Event ID not found in this server!", ephemeral=True)
        return

    event = guild_events[event_id]
    if event["status"] == "closed":
        await interaction.response.send_message("⚠️ This event is already closed!", ephemeral=True)
        return

    event["status"] = "paused"

    g_timeouts = event_timeouts.setdefault(gid, {})
    for uid in list(g_timeouts.keys()):
        if g_timeouts[uid] > 0:
            g_timeouts[uid] -= 1
            if g_timeouts[uid] <= 0:
                del g_timeouts[uid]

    participants = event["participants"]
    max_slots = event["max"]
    sub_slots = event["sub_max"]
    log_channel = event["log_channel"]
    assign_role = event["role"]

    main_mentions = "None"
    sub_mentions = "None"
    chosen_participants = []

    selection_dm_text = (
        "🎉 Congratulations you have been selected for upcoming event\n"
        "❓️ Confused about something? Reach out to host anytime\n"
        "⚠️  Follow the Instrustions and Rules of the event, Best of Luck"
    )

    if len(participants) > 0:
        total_needed = max_slots + sub_slots
        selection_count = min(len(participants), total_needed)
        chosen_participants = random.sample(participants, selection_count)
        event["selected_chosen"] = chosen_participants

        main_group = chosen_participants[:max_slots]
        sub_group = chosen_participants[max_slots:]

        for participant in main_group:
            try:
                await participant["member"].send(selection_dm_text)
                await participant["member"].add_roles(assign_role)
            except discord.HTTPException:
                pass

        for participant in sub_group:
            try:
                await participant["member"].send(selection_dm_text)
                await participant["member"].add_roles(assign_role)
            except discord.HTTPException:
                pass

        if main_group:
            main_mentions = ", ".join([c["member"].mention for c in main_group])
        if sub_group:
            sub_mentions = ", ".join([c["member"].mention for c in sub_group])

    log_embed = discord.Embed(title=f"Event Paused & Participants Selected: {event['title']} (`{event_id}`)", color=discord.Color.gold())
    log_embed.add_field(name="Main Participants", value=main_mentions, inline=False)
    log_embed.add_field(name="Substitute Participants", value=sub_mentions, inline=False)
    log_embed.add_field(name="Total Participants Registered", value=str(len(participants)), inline=True)

    try:
        await log_channel.send(embed=log_embed)
    except discord.HTTPException:
        pass

    await interaction.response.send_message(f"⏸️ Event **{event_id}** has been paused! Lists sent to {log_channel.mention}.", ephemeral=True)


@e_group.command(name="close", description="Shuts down an event, turns embed red, and locks button")
@app_commands.describe(event_id="The 6-digit unique ID of the event")
@requires_cmd_perm("e close")
async def e_close(interaction: discord.Interaction, event_id: int):
    gid = interaction.guild.id
    guild_events = active_events.get(gid, {})
    if event_id not in guild_events:
        await interaction.response.send_message("❌ Event ID not found in this server!", ephemeral=True)
        return

    event = guild_events[event_id]
    if event["status"] == "closed":
        await interaction.response.send_message("⚠️ This event is already closed!", ephemeral=True)
        return

    event["status"] = "closed"
    assign_role = event["role"]

    for participant in event.get("selected_chosen", []):
        try:
            await participant["member"].remove_roles(assign_role)
        except discord.HTTPException:
            pass

    view = event.get("view")
    msg = event.get("message")

    if msg:
        try:
            old_embed = msg.embeds[0]
            new_embed = discord.Embed.from_dict(old_embed.to_dict())
            new_embed.color = discord.Color.red()

            if view:
                for child in view.children:
                    if isinstance(child, discord.ui.Button):
                        child.style = discord.ButtonStyle.danger
                        child.label = "Closed"
                        child.disabled = True

            await msg.edit(embed=new_embed, view=view)
        except discord.HTTPException:
            pass

    await interaction.response.send_message(f"🔒 Event **{event_id}** permanently closed.", ephemeral=True)


@e_group.command(name="ban", description="Bans a person from events")
@app_commands.describe(person="The user to ban from events")
@requires_cmd_perm("e ban")
async def e_ban(interaction: discord.Interaction, person: discord.Member):
    gid = interaction.guild.id
    event_bans.setdefault(gid, set()).add(person.id)
    await interaction.response.send_message(f"🔨 {person.mention} has been banned from participating in events.", ephemeral=True)


@e_group.command(name="disqualify", description="Removes a selected person from active events")
@app_commands.describe(person="The user to disqualify")
@requires_cmd_perm("e disqualify")
async def e_disqualify(interaction: discord.Interaction, person: discord.Member):
    gid = interaction.guild.id
    guild_events = active_events.get(gid, {})
    for ev_id, data in guild_events.items():
        data["participants"] = [p for p in data["participants"] if p["user_id"] != person.id]
        assign_role = data["role"]
        for participant in data.get("selected_chosen", []):
            if participant["user_id"] == person.id:
                try:
                    await person.remove_roles(assign_role)
                except discord.HTTPException:
                    pass
        data["selected_chosen"] = [p for p in data["selected_chosen"] if p["user_id"] != person.id]

    await interaction.response.send_message(f"🚫 {person.mention} has been disqualified from active events.", ephemeral=True)


@e_group.command(name="timeout", description="Times out a user from upcoming events")
@app_commands.describe(person="The user to timeout", events_count="Number of events blocked")
@app_commands.choices(
    events_count=[
        app_commands.Choice(name="1 Event", value=1),
        app_commands.Choice(name="3 Events", value=3),
        app_commands.Choice(name="5 Events", value=5),
        app_commands.Choice(name="7 Events", value=7),
        app_commands.Choice(name="9 Events", value=9),
        app_commands.Choice(name="12 Events", value=12),
    ]
)
@requires_cmd_perm("e timeout")
async def e_timeout(interaction: discord.Interaction, person: discord.Member, events_count: int):
    gid = interaction.guild.id
    g_timeouts = event_timeouts.setdefault(gid, {})
    g_timeouts[person.id] = g_timeouts.get(person.id, 0) + events_count
    await interaction.response.send_message(f"⏱️ {person.mention} timed out for next **{events_count}** event(s).", ephemeral=True)


@schedule_group.command(name="message", description="Schedules a message to be sent at a specific time")
@app_commands.describe(message="Message content", date="yy/mm/dd or mm/dd", time_str="HH:MM", channel_to_send="Channel", embed="Send as embed")
@requires_cmd_perm("schedule message")
async def schedule_message(interaction: discord.Interaction, message: str, date: str, time_str: str, channel_to_send: discord.TextChannel, embed: bool):
    try:
        target_time = parse_flexible_date(date)
        time_parts = time_str.split(":")
        hour = int(time_parts[0])
        minute = int(time_parts[1]) if len(time_parts) > 1 else 0
        target_time = target_time.replace(hour=hour, minute=minute, second=0, microsecond=0)
    except ValueError:
        await interaction.response.send_message("❌ Invalid date/time format!", ephemeral=True)
        return

    if target_time <= datetime.now():
        await interaction.response.send_message("❌ Date must be in the future!", ephemeral=True)
        return

    scheduled_messages.append({"channel": channel_to_send, "message": message, "target_time": target_time, "is_embed": embed})
    await interaction.response.send_message(f"✅ Scheduled for **{target_time.strftime('%Y-%m-%d %H:%M')}** in {channel_to_send.mention}! ⏰", ephemeral=True)


# --- REGISTER ALL COMMAND GROUPS TO BOT TREE ---
bot.tree.add_command(setup_group)
bot.tree.add_command(add_group)
bot.tree.add_command(remove_group)
bot.tree.add_command(a_group)
bot.tree.add_command(close_group)
bot.tree.add_command(open_group)
bot.tree.add_command(schedule_group)
bot.tree.add_command(post_group)
bot.tree.add_command(e_group)
bot.tree.add_command(try_group)
bot.tree.add_command(sid_group)


# --- Single Unified /help Command ---
@bot.tree.command(name="help", description="Displays all available commands from the bot.")
@requires_cmd_perm("help")
async def help_command(interaction: discord.Interaction):
    embed = discord.Embed(
        title="🤖 Unified Bot Command List",
        description="Here is the complete list of all available slash commands:",
        color=discord.Color.purple()
    )

    embed.add_field(
        name="⚙️ Authorization, Verification & Boosters",
        value=(
            "**/help** — Lists all available commands 📜\n"
            "**/authorize** — Authorizes a role or person for commands or `all` at once 🔓\n"
            "**/unauthorize** — Revokes authorization of a role or person for commands or `all` 🔒\n"
            "**/logs** — Sets the channel where command surveillance logs are sent 📋\n"
            "**/verification** — Sets up a Minecraft verification panel with optional image 🛡️\n"
            "**/booster** — Sets up the custom booster embed and tracking system 💎\n"
            "**/re-booster** — Wipes the active booster setup 🗑️\n"
            "**/try boost** — Sends a test booster embed in the current channel 🧪"
        ),
        inline=False
    )
    embed.add_field(
        name="📋 Ticket, Applications, Spotlight & Reporting",
        value=(
            "**/setup panel** — Sets up an interactive support ticket panel 🎫\n"
            "**/add button** — Adds a new ticket button to an existing panel and reposts it 🔘\n"
            "**/add staff** — Adds a role to the ticket handling staff team 👥\n"
            "**/a create** — Creates an application panel (supports accepted-role) 📝\n"
            "**/add question** — Adds a question to an application modal (up to 10) ❓\n"
            "**/close application** — Closes an application panel 🔒\n"
            "**/open application** — Reopens a closed application panel 🔓\n"
            "**/ask-spotlight** — DMs a target a spotlight commission prompt 🌟\n"
            "**/spotlight** — Posts a submitted spotlight entry in the current channel ✨\n"
            "**/submit** — Submits a staff report for rule violations 🚨\n"
            "**/post message** — Posts a message to a specific channel 📢"
        ),
        inline=False
    )
    embed.add_field(
        name="🛡️ Moderation, IDs, SIDs & User Info",
        value=(
            "**/dm** — Sends a custom DM to a user ✉️\n"
            "**/warn** — Warns a member (Timeout perms or `/authorize`) ⚠️\n"
            "**/staff-id** — Generates a unique 15-digit Staff SID and DMs the staff member 🆔\n"
            "**/revoke-staff** — Revokes a 15-digit Staff SID by entering its SID ⛔\n"
            "**/sid list** — Shows the list of Staff SIDs (Admin or authorized only) 📜\n"
            "**/info** — Displays detailed security info for a user, Minecraft ID, Staff SID, or ticket 🔍\n"
            "**/ask-id** — DMs a user to verify/update their Minecraft ID & logs updates 🆔\n"
            "**/activate-moderation** — Opens the moderation setup panel 🛡️\n"
            "**/deactivated-moderation** — Deactivates current moderation filters 🛑"
        ),
        inline=False
    )
    embed.add_field(
        name="🎁 Giveaways, Events & Schedules",
        value=(
            "**/announce-giveaway** — Creates an interactive IST giveaway with custom emojis & role multipliers 🎁\n"
            "**/stop-giveaway** — Stops an active giveaway and announces winners 🛑\n"
            "**/giveaway-ban** — Bans a user from a giveaway 🔨\n"
            "**/giveaway-unban** — Unbans a user from a giveaway 🔓\n"
            "**/giveaway-timeout** — Times out a user from a giveaway ⏱️\n"
            "**/e create** — Creates an event panel with custom text, optional thread & attached image 🏆\n"
            "**/e pause** — Pauses event, randomly selects players, DMs them, and logs list ⏸️\n"
            "**/e close** — Shuts down an event, turns embed red, and locks button 🔒\n"
            "**/e ban** — Bans a person from events 🔨\n"
            "**/e disqualify** — Removes a selected person from active events 🚫\n"
            "**/e timeout** — Times out a user from upcoming events ⏱️\n"
            "**/schedule message** — Schedules a message to be sent at a specific time ⏰"
        ),
        inline=False
    )

    await interaction.response.send_message(embed=embed, ephemeral=True)


if __name__ == "__main__":
    TOKEN = os.environ.get("DISCORD_TOKEN")
    if not TOKEN:
        raise SystemExit(
            "DISCORD_TOKEN environment variable is not set.\n"
            "  - On Render: Dashboard -> your service -> Environment -> add DISCORD_TOKEN\n"
            "  - Locally:   export DISCORD_TOKEN=your_bot_token  then run: python TakenMC.py"
        )
    bot.run(TOKEN)
