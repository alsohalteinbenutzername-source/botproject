# Discord Bot

A Discord bot built with Python and `discord.py`. It provides several button-based games, trivia and word challenges, a latency check, and bug report submission.

## Features

- **Blackjack** - Play a ten-hand match.
- **Connect Four** - Choose red or yellow and play against Easy, Medium, or Hard bot difficulty.
- **Battleship** - Play against the bot.
- **Minesweeper** - Choose who places the mines and select Easy, Medium, or Hard difficulty.
- **Trivia** - Answer random multiple-choice questions from Open Trivia Database.
- **Wordle** - Play one to ten rounds of a five-letter word game.
- **Rock, Paper, Scissors** - Play against the bot.
- **Bug reports** - Submit a report and optional screenshot or video to a configured API.
- **Ping** - Check the bot's Discord latency.
- **Colony tycoon** - Collect offline gold and wood, upgrade production buildings, and compare colonies on the leaderboard.

## Requirements

- Python 3.10 or newer
- A Discord application and bot account
- Internet access for Trivia and bug report submissions

## Installation

1. Clone or download this repository.
2. Create and activate a virtual environment:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

3. Install the dependencies:

```powershell
python -m pip install discord.py python-dotenv aiohttp aiosqlite
```

4. Create a `.env` file in the project directory:

```dotenv
DISCORD_TOKEN=your_discord_bot_token
BUG_REPORT_API_URL=https://your-api.example.com/reports
API_SECRET_KEY=your_api_secret
```

`DISCORD_TOKEN` is required. The two bug report variables are required only for `/bugreport`; without them, bug report submissions are unavailable.

Keep `.env` private and never commit bot tokens or API secrets to Git.

## Discord setup

1. Create an application at the [Discord Developer Portal](https://discord.com/developers/applications).
2. Add a bot and copy its token into `DISCORD_TOKEN`.
3. Under **OAuth2 > URL Generator**, select the `bot` and `applications.commands` scopes.
4. Add the needed bot permissions and invite the bot to a server.
5. Enable the **Message Content Intent** for the bot application if required by your configuration.

## Run the bot

```powershell
python discordbot.py
```

The bot synchronizes its slash commands when it starts. It may take a few moments for Discord to display them in a server.

## Slash commands

| Command | Parameters | Description |
| --- | --- | --- |
| `/blackjack` | None | Start a ten-hand Blackjack match |
| `/connect4` | `color`, optional `difficulty` | Play Connect Four against the bot |
| `/battleship` | None | Start Battleship |
| `/minesweeper` | `mode`, `difficulty` | Start a Minesweeper challenge |
| `/trivia` | Optional `rounds` (1–10) | Answer random trivia questions |
| `/wordle` | Optional `rounds` (1–10) | Play five-letter word rounds |
| `/rps` | None | Play Rock, Paper, Scissors |
| `/ping` | None | Show bot latency in milliseconds |
| `/base` | None | View your colony, collect resources, and upgrade buildings |
| `/leaderboard` | None | View the ten colonies with the most gold |
| `/bugreport` | Optional `screenshot` | Submit a bug report and attachment URL |
| `/submit_report` | None | Placeholder report confirmation |
| `/minigame` | None | Placeholder command |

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

## Colony tycoon

Use `/base` to start a colony. Gold mines produce 100 gold per hour per level, and lumber mills produce 80 wood per hour per level. Use the buttons to collect production or upgrade a building; upgrade costs increase with each level. Offline production is capped at 24 hours.

Player balances and building levels are stored in `tycoon.db` next to `discordbot.py`. Back up this file to preserve colony progress.
