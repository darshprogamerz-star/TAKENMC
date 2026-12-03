# TakenMC Discord Bot

A modular Discord bot for **TakenMC** built with Node.js 18+ and discord.js v14. Its primary message-command format is `!command` (such as `!status`); slash commands and bot-mention commands are also supported. It includes interactive server-status controls and a Java status query with automatic API fallback.

> **Note — two bots live in this repo:**
> 1. **Python bot — [`TakenMC.py`](TakenMC.py)** (discord.py): the main all-in-one TakenMC bot (moderation, verification, tickets, giveaways, events, Minecraft ID linking, Staff SIDs, spotlight, applications and more). **This is the bot deployed on Render** — see [Python bot on Render](#python-bot-takenmypy-on-render) below.
> 2. **Node.js bot — [`src/`](src/)** (discord.js): the original server-status bot documented in the rest of this README. The Render service does not run it.

## Python bot (`TakenMC.py`) on Render

`TakenMC.py` is a single-file discord.py bot. It needs **Python 3.10+** and [`discord.py`](https://pypi.org/project/discord.py/) (pinned in [`requirements.txt`](requirements.txt)). The Python version for Render is pinned in [`runtime.txt`](runtime.txt), and [`render.yaml`](render.yaml) defines the service as a **Background Worker** (a Discord bot holds a persistent gateway connection — do **not** use a Web Service for it).

### 1. Discord Developer Portal setup (once)

1. Open the [Developer Portal](https://discord.com/developers/applications) → your application → **Bot**.
2. **Reset the bot token** and use only the new one (tokens pasted in chats/uploads should always be considered compromised).
3. Under **Privileged Gateway Intents**, enable all three — the bot requests them at startup and will fail to login without them:
   - **SERVER MEMBERS INTENT**
   - **MESSAGE CONTENT INTENT**
   - **PRESENCE INTENT**
4. Invite the bot with the `bot` + `applications.commands` scopes and the permissions it needs (kick/ban, manage roles, manage channels, moderate members timeout, etc., depending on the commands you use).

### 2. Deploy on Render

**Option A — Blueprint (recommended):** push this repo to GitHub → Render Dashboard → **New → Blueprint** → select `darshprogamerz-star/TAKENMC` → Render reads [`render.yaml`](render.yaml) → when asked, paste your bot token as the `DISCORD_TOKEN` environment value → **Apply**.

**Option B — manual:** Render Dashboard → **New → Background Worker** → connect the repo → branch `main` →
- **Runtime:** Python (from `runtime.txt`)
- **Build command:** `pip install -r requirements.txt`
- **Start command:** `python -u TakenMC.py`
- **Environment variable:** `DISCORD_TOKEN` = your bot token (never commit it)

Slash commands are synced automatically when the bot starts (`on_ready` → `bot.tree.sync()`), so no separate deploy step is needed. Global slash commands can take a few minutes to appear.

### 3. Run locally

```bash
pip install -r requirements.txt
export DISCORD_TOKEN=your_bot_token   # Windows: set DISCORD_TOKEN=your_bot_token
python TakenMC.py
```

If `DISCORD_TOKEN` is missing, the bot exits immediately with instructions instead of crashing.

### Python bot troubleshooting

- **`PrivilegedIntentsRequired` on startup:** enable the three intents in step 1 above, then redeploy/restart.
- **`Python 3.10 or newer is required`:** Render is not using `runtime.txt`; recreate the service or fix the `runtime.txt` value.
- **`InvalidToken` / `LoginFailure`:** the token was reset or is wrong — copy the current token from the Developer Portal and update `DISCORD_TOKEN` in Render → Environment.
- **Bot online but commands don't show:** wait a few minutes for global sync, or re-invite with the `applications.commands` scope.

## Features

- `!status`, `!players`, `!ip`, `!java`, `!bedrock`, `!rules`, `!vote`, `!ping`, and `!help`
- The same commands also work as slash commands (for example, `/status`) or by mentioning the bot (for example, `@TakenMC-Bot status`)
- Status from mcsrvstat.us v3, falling back to mcstatus.io v2; network/API failures are shown as a graceful offline status
- 30-second configurable cache; the Refresh button bypasses that cache and edits the existing message
- Per-user 10-second refresh cooldown and an ephemeral Server IP button
- Rules, vote URLs/rewards, addresses, colors, and timing values are editable in `config.json`

The project keeps commands, handlers, events, utilities, and Minecraft networking in separate modules. Small files are intentionally not merged so each feature has a clear responsibility.

## Requirements

- Node.js 18 or newer and npm
- A Discord application/bot
- Access to the TakenMC Discord server to invite the bot

## 1. Create and configure the Discord bot

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and choose **New Application**.
2. Name it (for example, `TakenMC Bot`), open **Bot**, and choose **Add Bot**.
3. On the Bot page, copy/reset the bot token. Keep it private; put it only in your local `.env` file.
4. Open **General Information** and copy the **Application ID**. This is the `CLIENT_ID`.
5. On the **Bot** page, enable **Message Content Intent** under **Privileged Gateway Intents**. Without this intent, `@Bot status` and `!status` cannot read message contents. Save the change.
6. To invite the bot, open **OAuth2 → URL Generator**. Select scopes `bot` and `applications.commands`. Select the `View Channels`, `Send Messages`, `Embed Links`, and `Read Message History` bot permissions. Copy the generated URL, open it, and authorize the bot in your server. Do not grant Administrator unless you have a separate reason to do so.

## 2. Install

From a terminal, clone the repository and enter the project folder:

```bash
git clone <your-repository-url>
cd <repository-folder>
npm install
```

This bot uses Node.js's built-in `fetch` (available in Node 18+) for Minecraft API requests, so no extra HTTP client such as axios is needed. `discord.js` and `dotenv` are installed through `package.json`.

## 3. Configure secrets and server settings

Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env
```

```dotenv
DISCORD_TOKEN=your_real_bot_token
CLIENT_ID=your_application_id
GUILD_ID=your_test_server_id_optional
```

`GUILD_ID` is optional. When present, slash commands register only in that server and update quickly. When empty, commands register globally, and Discord may take time to propagate them.

Edit `config.json` to change server details, theme colors, cache/cooldown values, rules, voting links, or reward copy. The `/vote` command currently has one configured vote link for TakenMC on Minecraft Server List. Current connection values are Java `takenmc.mcsh.gg:25565` and Bedrock `takenmc.mcsh.gg:19132`.

## 4. Register slash commands

```bash
npm run deploy
```

Run this again whenever slash-command definitions change. Make sure `DISCORD_TOKEN` and `CLIENT_ID` are set. For a quick test, set `GUILD_ID` to your Discord server ID before deploying.

## 5. Run the bot

```bash
npm start
```

For development with Node's watch mode:

```bash
npm run dev
```

## 6. Keep it online 24/7

On a Linux VPS, install PM2 and start the bot from the repository root:

```bash
npm install -g pm2
pm2 start src/index.js --name takenmc-bot
pm2 save
pm2 startup
```

Run the command printed by `pm2 startup` to enable startup on reboot.

### Render Web Service

This bot also starts a tiny native HTTP health endpoint so it can run as a Render **Web Service**. In Render, connect this repository, choose branch `main`, leave **Root Directory** blank, set build command to `npm install`, and start command to `npm start`. Add `DISCORD_TOKEN` and `CLIENT_ID` under **Environment**; `GUILD_ID` is optional. Set the health check path to `/health` if Render asks for one. No `PORT` variable is needed; Render supplies it automatically. Run `npm run deploy` once from a terminal with the same Discord IDs to register slash commands.

Render's free Web Services can spin down after 15 minutes without inbound traffic, so a Discord bot may go offline while idle. An external uptime monitor can request `https://YOUR-SERVICE.onrender.com/health` every 5–10 minutes to keep it active, but this is not a guaranteed 24/7 setup. For reliable always-on hosting, use a paid always-on Web Service/Background Worker or a VPS. Keep secrets in Render's environment settings and never upload `.env`.

## 7. Test commands

After the bot is online, use these message commands in a channel the bot can read:

- `!status`
- `!players`
- `!ip`
- `!java`
- `!bedrock`
- `!rules`
- `!vote`
- `!ping`
- `!help`

The same commands also work as slash commands (such as `/status`) or by mentioning the bot (such as `@TakenMC-Bot status`). Replace `TakenMC-Bot` with the bot's actual mention.

Replace `TakenMC-Bot` with the bot's actual mention. The bot ignores its own messages and other bot messages. Ensure **Message Content Intent** is enabled in both the Developer Portal and the bot's configured intents (the latter is already set in this project).

## Minecraft status behavior

Java status first requests `https://api.mcsrvstat.us/3/takenmc.mcsh.gg`; if that request fails or reports offline, it tries `https://api.mcstatus.io/v2/status/java/takenmc.mcsh.gg`. If neither provider can confirm the server online, the bot returns an offline result instead of throwing. Latency measures the API request duration. Status results are cached for 30 seconds by default, and the Refresh button forces a fresh API call after the per-user cooldown.

Bedrock status uses a separate function, `getBedrockStatus()`, and the Bedrock endpoint `https://api.mcsrvstat.us/bedrock/3/takenmc.mcsh.gg`; Bedrock uses a different query from Java. The current `/status` command intentionally reports Java status.

## Troubleshooting

- **Bot appears offline:** Check that `npm start` is running, the token is correct, the bot was invited, and the application has the `bot` scope. Inspect the console logs for login errors.
- **Slash commands do not show:** Run `npm run deploy`, confirm `CLIENT_ID`, and confirm the invite used `applications.commands`. Guild deployment with `GUILD_ID` is quickest for testing. Global registration can take time to appear.
- **Mention/prefix commands do not work:** Enable the **Message Content Intent** in Developer Portal → Bot, then restart the process. Also confirm the bot can view and read message history in that channel, and that you mention the actual bot.
- **Server appears offline:** Check the address/ports in `config.json` and whether the Minecraft server is reachable. API timeouts, provider outages, or query restrictions can temporarily show offline. The bot will log provider failures and will continue running.
- **Invalid token:** Reset/copy the token from the Developer Portal's Bot page, update `DISCORD_TOKEN` in `.env`, and restart. Never paste the token into chat, source code, or GitHub.
- **Missing permission or deleted status message:** Grant View Channel, Send Messages, and Embed Links. A Refresh button on a deleted message cannot update that deleted message; the bot logs the issue without crashing.
