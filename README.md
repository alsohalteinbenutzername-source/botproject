# Discord Bot

A Discord bot built with Python and `discord.py`. It provides button-based games, a latency check, bug report submission, and support tickets.

## Features

- **Connect Four** - Choose red or yellow and play against Easy, Medium, or Hard bot difficulty.
- **Battleship** - Play against the bot.
- **Minesweeper** - Choose who places the mines and select Easy, Medium, or Hard difficulty.
- **Bug reports** - Submit a report and optional screenshot or video to a configured API.
- **Support tickets** - Create private support channels with category selection, staff claiming, and transcript delivery.
- **Ping** - Check the bot's Discord latency.

## Requirements

- Python 3.10 or newer
- A Discord application and bot account
- Internet access for bug report submissions

## Installation

1. Clone or download this repository.
2. Create and activate a virtual environment:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

3. Install the dependencies:

```powershell
python -m pip install discord.py python-dotenv aiohttp
```

4. Create a `.env` file in the project directory:

```dotenv
DISCORD_TOKEN=your_discord_bot_token
BUG_REPORT_API_URL=https://your-api.example.com/reports
API_SECRET_KEY=your_api_secret
TICKET_STAFF_ROLE_ID=your_staff_role_id
TICKET_CATEGORY_ID=your_ticket_category_id
TICKET_TRANSCRIPT_CHANNEL_ID=your_transcript_channel_id
```

`DISCORD_TOKEN` is required. The two bug report variables are required only for `/bugreport`; without them, bug report submissions are unavailable. The three ticket IDs are required for `!setup_tickets` and ticket creation.

Keep `.env` private and never commit bot tokens or API secrets to Git.

## Discord setup

1. Create an application at the [Discord Developer Portal](https://discord.com/developers/applications).
2. Add a bot and copy its token into `DISCORD_TOKEN`.
3. Under **Installation > Installation Contexts**, enable both **Guild Install** and **User Install**.
4. Configure the default install scopes:
   - **Guild Install**: `bot` and `applications.commands`
   - **User Install**: `applications.commands`
5. To add the bot to a server, generate an OAuth2 URL with the `bot` and `applications.commands` scopes, select the needed bot permissions, and complete the server install.
6. To let a user add the app to their Discord client from your website, use an OAuth2 authorization URL with `integration_type=1` and the `identify` and `applications.commands` scopes. Do not include `bot` in this website flow; the OAuth callback and account linking belong on the website backend.
7. Enable the **Message Content Intent** for the bot application; the ticket setup command uses the `!` prefix.

The bot supports commands in guilds, bot DMs, and private channels. It syncs commands globally at startup so they are available for both installation types. Keep the website's Discord OAuth client secret on the website backend; it is not needed by this bot.

The ticket system requires a **Guild Install** and currently uses one set of IDs for one server. Set the three ticket IDs in `.env` using IDs from that server. Keep the transcript channel private to staff. The bot needs **Manage Channels**, **Send Messages**, and **Embed Links** in the panel channel, plus permission to view, send messages, read history, attach files, and embed links in ticket channels; it needs **Send Messages** and **Attach Files** in the transcript channel. Then run `!setup_tickets` in the server as an administrator to post the ticket panel. The ticket owner or a support staff member can close a ticket; transcripts include up to the latest 1,000 messages.

## Run the bot

```powershell
python discordbot.py
```

The bot synchronizes its slash commands when it starts. It may take a few moments for Discord to display them in a server.

## Slash commands

| Command | Parameters | Description |
| --- | --- | --- |
| `/connect4` | `color`, optional `difficulty` | Play Connect Four against the bot |
| `/battleship` | None | Start Battleship |
| `/minesweeper` | `mode`, `difficulty` | Start a Minesweeper challenge |
| `/ticket` | None | Open the private ticket category picker |
| `/ping` | None | Show bot latency in milliseconds |
| `/bugreport` | Optional `screenshot` | Submit a bug report and attachment URL |
| `/submit_report` | None | Placeholder report confirmation |
| `/minigame` | None | Placeholder command |

## Ticket setup

`/ticket` opens an ephemeral category picker for users in the server where the bot is installed. Alternatively, `!setup_tickets` posts a persistent panel and is restricted to server administrators. Staff need access to the configured ticket category and transcript channel.

## Bug report API

`/bugreport` sends a JSON request to `BUG_REPORT_API_URL` using `Authorization: Bearer <API_SECRET_KEY>`.

The payload includes:

- `reporter_id`
- `reporter_name`
- `title`
- `description`
- `steps_to_reproduce`
- `guild_id`
- `screenshot_url`
