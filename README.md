# TakenMC Discord Bot

A modular Discord bot for **TakenMC** built with Node.js 18+ and discord.js v14. Its primary message-command format is `!command` (such as `!status`); slash commands and bot-mention commands are also supported. It includes interactive server-status controls and a Java status query with automatic API fallback.

## Features

- `!status`, `!players`, `!ip`, `!java`, `!bedrock`, `!rules`, `!vote`, `!ping`, and `!help`
- The same commands also work as slash commands (for example, `/status`) or by mentioning the bot (for example, `@TakenMC-Bot status`)
- Status from mcsrvstat.us v3, falling back to mcstatus.io v2; network/API failures are shown as a graceful offline status
- 30-second configurable cache; the Refresh button bypasses that cache and edits the existing message
- Per-user 10-second refresh cooldown and an ephemeral Server IP button
- Rules, vote URLs/rewards, addresses, colors, and timing values are editable in `config.json`
- A secured `POST /api/payment-proof` endpoint forwards a Minecraft username and uploaded payment screenshot to a configured Discord channel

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
PAYMENT_CHANNEL_ID=your_discord_payment_channel_id
PAYMENT_WEBHOOK_SECRET=generate_a_long_random_secret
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

This bot also starts a tiny native HTTP health endpoint so it can run as a Render **Web Service**. In Render, connect this repository, choose branch `main`, leave **Root Directory** blank, set build command to `npm install`, and start command to `npm start`. Add `DISCORD_TOKEN` and `CLIENT_ID` under **Environment**; `GUILD_ID` is optional. For payment-proof delivery, also add `PAYMENT_CHANNEL_ID` and `PAYMENT_WEBHOOK_SECRET`. Set the health check path to `/health` if Render asks for one. No `PORT` variable is needed; Render supplies it automatically. Run `npm run deploy` once from a terminal with the same Discord IDs to register slash commands.

Render's free Web Services can spin down after 15 minutes without inbound traffic, so a Discord bot may go offline while idle. An external uptime monitor can request `https://YOUR-SERVICE.onrender.com/health` every 5–10 minutes to keep it active, but this is not a guaranteed 24/7 setup. For reliable always-on hosting, use a paid always-on Web Service/Background Worker or a VPS. Keep secrets in Render's environment settings and never upload `.env`.

## Website payment-proof integration

The bot exposes this endpoint on the same Render Web Service:

```text
POST https://YOUR-SERVICE.onrender.com/api/payment-proof
```

Configure these values in Render → your service → **Environment** (or in local `.env`):

- `PAYMENT_CHANNEL_ID`: ID of the Discord text channel where staff should receive payment proofs. Enable Developer Mode in Discord, right-click the channel, and choose **Copy Channel ID**. Ensure the bot can view the channel, send messages, embed links, and attach files.
- `PAYMENT_WEBHOOK_SECRET`: a long, random secret shared only between your website's backend and the bot. Generate one with `node -e "console.log(require('node:crypto').randomBytes(32).toString('hex'))"`. Do not put it in browser JavaScript, HTML, or a public repo.

Your website backend must call the bot **after the payment provider has verified/confirmed payment**. Do not call this endpoint directly from the public browser: it would expose the secret, and a screenshot alone is not proof that a payment succeeded. The endpoint transports the screenshot and username; it does not verify payments itself.

Send JSON with an Authorization bearer secret and a base64 screenshot (PNG, JPEG, or WEBP; maximum image size 7 MB):

```js
const response = await fetch(`${process.env.TAKENMC_BOT_URL}/api/payment-proof`, {
  method: 'POST',
  headers: {
    'content-type': 'application/json',
    authorization: `Bearer ${process.env.PAYMENT_WEBHOOK_SECRET}`
  },
  body: JSON.stringify({
    username: 'MinecraftPlayer',
    screenshotBase64: screenshotBuffer.toString('base64'),
    screenshotMimeType: 'image/png',
    paymentId: 'payment-reference-from-your-provider'
  })
});

if (!response.ok) throw new Error(`Bot delivery failed: ${await response.text()}`);
```

`TAKENMC_BOT_URL` and `PAYMENT_WEBHOOK_SECRET` in this example belong in your **website backend's** private environment settings. `screenshotBuffer` must be the image bytes your backend received from the website upload. The endpoint returns HTTP `201` after the proof is posted to Discord; other responses include a JSON error.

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
