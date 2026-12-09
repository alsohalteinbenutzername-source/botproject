# Discord Bot

A Discord bot built with Python and `discord.py`. It provides button-based games, a latency check, bug report submission, support tickets, 3D model slicing, STL repair, and 3D printing shopping searches.

## Features

- **Connect Four** - Choose red or yellow and play against Easy, Medium, or Hard bot difficulty.
- **Battleship** - Play against the bot.
- **Minesweeper** - Choose who places the mines and select Easy, Medium, or Hard difficulty.
- **Bug reports** - Submit a report and optional screenshot or video to a configured API.
- **Support tickets** - Create private support channels with category selection, staff claiming, and transcript delivery.
- **3D model slicing** - Slice STL, 3MF, or OBJ uploads with PrusaSlicer and return G-code.
- **3D model previews** - Preview STL, 3MF, or OBJ uploads from four angles.
- **STL repair** - Repair STL uploads with ADMesh and return the repaired mesh.
- **Shopping sales** - Search Google Shopping through Kwery for discounted 3D printers, filament, parts, and accessories.
- **Ping** - Check the bot's Discord latency.

## Requirements

- Python 3.10 or newer
- A Discord application and bot account
- NumPy, Matplotlib, NetworkX, trimesh, and fast-simplification are installed from `requirements.txt` for `/preview`
- ADMesh available on the bot host for `/repair`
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
python -m pip install -r requirements.txt
```

4. Create a `.env` file in the project directory:

```dotenv
DISCORD_TOKEN=your_discord_bot_token
BUG_REPORT_API_URL=https://your-api.example.com/reports
API_SECRET_KEY=your_api_secret
DISCORD_LINK_STATUS_API_URL=https://your-site.example.com/api/bot/discord/link-status
DISCORD_LINK_API_KEY=your_separate_shared_bot_api_secret
KWERY_API_KEY=kwy_live_your_kwery_api_key
```

`DISCORD_TOKEN` is required. The two bug report variables are required only for `/bugreport`; without them, bug report submissions are unavailable. The two Discord link variables are required for `/profile`; the API key must match the key configured on the Laravel server and should be a separate secret. `KWERY_API_KEY` is required for `/sales`; create it in your Kwery account dashboard.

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

## Discord account linking

OAuth and account linking happen on the Laravel website, not in this bot. Configure a Discord OAuth application redirect URL for the Laravel callback, keep both Guild Install and User Install enabled, and use an authenticated website route to start OAuth. That route should generate and store a random `state`, then redirect to Discord with `integration_type=1`, scopes `identify applications.commands`, the exact registered `redirect_uri`, and **no `bot` scope**. The callback must validate and consume `state`, exchange the authorization code server-side, fetch `/users/@me`, and link that Discord ID to the currently signed-in website user. Store Discord IDs as strings with a unique constraint, handle already-linked IDs safely, and keep the Client Secret on the website only.

The bot's `/profile` command checks link status by sending this server-to-server request:

```http
GET /api/bot/discord/link-status?discord_id=123456789012345678
Authorization: Bearer <DISCORD_LINK_API_KEY>
Accept: application/json
```

Implement that Laravel API endpoint to authenticate the bearer key with a constant-time comparison, validate the ID, and look up whether a user has that `discord_id`. Return only the status, for example `{"linked": true}` or `{"linked": false}`; do not return user data the bot does not need. Serve the endpoint over HTTPS. Configure the full endpoint URL as `DISCORD_LINK_STATUS_API_URL` and use the same strong, separate shared key for `DISCORD_LINK_API_KEY` on both servers. `/profile` is informational; commands that require an account link should perform this same server-side check before doing the protected action.

The ticket system requires a **Guild Install** and currently uses hardcoded IDs for one server. Update `STAFF_ROLE_ID`, `TICKET_CATEGORY_ID`, and `TRANSCRIPT_CHANNEL_ID` near the top of `cogs/tickets.py` if those Discord resources change. Keep the transcript channel private to staff. The bot needs **Manage Channels**, **Send Messages**, and **Embed Links** in the panel channel, plus permission to view, send messages, read history, attach files, and embed links in ticket channels; it needs **Send Messages** and **Attach Files** in the transcript channel. Then run `!setup_tickets` in the server as an administrator to post the ticket panel. The ticket owner or a support staff member can close a ticket; transcripts include up to the latest 1,000 messages.

## PrusaSlicer setup

Install PrusaSlicer, including its bundled printer and filament profiles, on the same computer that runs the bot. The bot invokes PrusaSlicer locally; it does not connect to or send jobs to a printer. Windows installs in the default `C:\Program Files\Prusa3D\PrusaSlicer` location are detected automatically.

For a custom installation, or if automatic detection fails, add these optional paths to `.env` and update them for your installation:

```dotenv
PRUSA_SLICER_BIN=C:\Program Files\Prusa3D\PrusaSlicer\prusa-slicer-console.exe
PRUSA_PROFILES_DIR=C:\Program Files\Prusa3D\PrusaSlicer\resources\profiles
```

Restart the bot after installing PrusaSlicer or changing these paths. At startup, the bot logs how many printer and filament profiles it found. If it cannot find the executable or profiles, `/slice` will report that the slicer is unavailable.

Use `/slice` and attach an `.stl`, `.3mf`, or `.obj` file. The bot imposes no separate input-size limit; Discord's own attachment limits still apply. Choose a printer and filament from the autocomplete suggestions; layer height defaults to 0.20 mm, infill to 15%, and supports are optional. Slicing is limited to one job at a time and stops after three minutes. The resulting G-code is returned privately with a maximum final attachment size of 25 MiB; larger G-code is compressed into a ZIP first.

In server channels, allow the bot to **Send Messages**, **Embed Links**, and **Attach Files** where `/slice` will be used.

## ADMesh setup

`/repair` uses the ADMesh command-line executable and accepts STL files only. Install ADMesh on the same host as the bot and make `admesh` available on `PATH`. If it is installed elsewhere, set `ADMESH_BIN` in `.env` to the executable path, for example:

```dotenv
ADMESH_BIN=C:\path\to\admesh.exe
```

Restart the bot after installing ADMesh or changing the path. The bot applies ADMesh's default repair checks, returns a binary STL, and has no separate input-size limit beyond Discord's attachment rules. Repaired output over 25 MiB is compressed into a ZIP; the final attachment must fit within 25 MiB. Automatic mesh repair can change geometry, so inspect the result before printing.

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
| `/slice` | `model`, `printer`, `filament`, optional slicing settings | Slice a model and return G-code |
| `/preview` | `model` | Preview an STL, 3MF, or OBJ mesh from four angles |
| `/repair` | `model` | Repair an STL mesh with ADMesh |
| `/sales` | `category`, `min_price`, `max_price`, `country`, optional `search` | Find discounted 3D printing products on Google Shopping |
| `/profile` | None | Check if your Discord account is linked to the website |
| `/ping` | None | Show bot latency in milliseconds |
| `/bugreport` | Optional `screenshot` | Submit a bug report and attachment URL |
| `/submit_report` | None | Placeholder report confirmation |
| `/minigame` | None | Placeholder command |

## Ticket setup

`/ticket` opens an ephemeral category picker for users in the server where the bot is installed. Alternatively, `!setup_tickets` posts a persistent panel and is restricted to server administrators. Staff need access to the configured ticket category and transcript channel.

## Kwery shopping API

Create an API key in your Kwery dashboard and set it as `KWERY_API_KEY` in the bot's `.env`. `/sales` searches Google Shopping in the selected country for printers, filament, printer parts, or accessories. It optionally accepts brand/model keywords and filters results to the chosen current-price range, showing sale-marked offers with seller and link when available. The bot uses Kwery's batch `/job` API and polls/downloads the result; cached results may be served for 20 minutes. Live lookups can consume Kwery credits according to your plan. Supported country choices are Germany (EUR), Austria (EUR), Switzerland (CHF), the UK (GBP), and the US (USD). See the [Kwery API reference](https://docs.kwery.co/api-reference) for account access, credits, and response details.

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
