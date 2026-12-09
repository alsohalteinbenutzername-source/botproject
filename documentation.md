# Dokumentation

Dokumentation für den Printonomy Discord bot.

## Features

- **[Slicer]** — [Automatischer STL/3mf to GCODE Slicer.]
- **[Repairer]** — [Automatischer ADMESH Mesh Repairer.]
- **[SalesChecking]** — [Sales checking für Printer, Filament und Printer Teile.]

## Requirements

- Python, v3.15.2 empfohlen
- ADMESH durch MSYS2ORG, pacman -Syu, pacman -S --needed base-devel mingw-w64-ucrt-x86_64-toolchain mingw-w64-ucrt-x86_64-cmake mingw-w64-ucrt-x86_64-make git, dann
- cd /c/Users/Praktikant/Documents git clone https://github.com/admesh/admesh.git cd admesh cmake -S . -B build -G "MinGW Makefiles" -DCMAKE_BUILD_TYPE=Release
cmake --build build dann,
- env variable ADMESH_BIN=C:\Users\(user)\Documents\admesh\build\admesh.exe
- [pip install -r requirements.txt](requirements.txt)
- Alle Prusa Presets ("C:\Program Files\Prusa3D\PrusaSlicer\resources\profiles")

## Installation

1. [Clone or download the project.]
2. [Create and activate a virtual environment or install prerequisites.]
3. [Install dependencies.]

```text
[Installation commands]
```

4. [Create and configure the environment file.]

```dotenv
[REQUIRED_SETTING]=[value]
[OPTIONAL_SETTING]=[value]
```

[Explain which settings are required, optional, and where to obtain their values. State how secrets should be protected.]

## Discord setup

1. [Create or configure the Discord application.]
2. [Configure installation types, contexts, scopes, intents, and permissions.]
3. [Explain how users install or authorize the application.]
4. [Describe command synchronization and when new commands appear.]

## Discord account linking

[Describe the website sign-in and Discord OAuth flow.]

### OAuth configuration

- **Client ID:** [Where it is configured]
- **Client Secret:** [Where it is stored; never put it in the bot or frontend]
- **Redirect URL:** [Exact callback URL]
- **Scopes and integration type:** [Required values]

### Website callback and user record

[Describe state validation, authorization-code exchange, profile retrieval, database fields, uniqueness, relinking, and unlinking.]

### Bot-to-website status API

- **Method and route:** [HTTP method and full route]
- **Authentication:** [Header and secret configuration]
- **Request parameters:** [Required fields]
- **Success response:** [JSON response shape]
- **Failure responses:** [Expected status codes and behavior]

## Ticket setup

[Describe ticket categories, channels, roles, IDs/configuration, and the setup command.]

### Permissions

- [Required bot permissions]
- [Required channel/category permissions]
- [Required staff permissions]

### Ticket lifecycle

[Describe ticket creation, claiming, closing, transcript behavior, and limitations.]

## PrusaSlicer setup

[Explain how to install PrusaSlicer on the bot host and how executable/profile discovery works.]

```dotenv
PRUSA_SLICER_BIN=[Optional path to the executable]
PRUSA_PROFILES_DIR=[Optional path to bundled profiles]
```

### Using `/slice`

[List supported input formats, settings, limits, output format, runtime behavior, and required Discord permissions.]

## ADMesh setup

[Explain how to install the ADMesh command-line executable on the bot host.]

```dotenv
ADMESH_BIN=[Optional path to the ADMesh executable]
```

### Using `/repair`

[List supported input formats, repair behavior, limits, output format, and any important warnings.]

## Run the bot

```text
[Command to start the application]
```

[Describe expected startup output, command synchronization, and where to find logs.]

## Slash commands

| Command | Parameters | Description |
| --- | --- | --- |
| `/[command]` | [Parameters] | [What it does] |
| `/[command]` | [Parameters] | [What it does] |

## Kwery shopping API

[Describe how to obtain and configure the API key, which sources/markets are queried, how requests/results are processed, and any credit or caching behavior.]

### Using `/sales`

[List categories, search filters, supported countries/currencies, result behavior, and limitations.]

## Bug report API

- **Endpoint setting:** [Environment variable name and URL]
- **Authentication setting:** [Environment variable name and credential source]
- **Request format:** [HTTP method and payload fields]
- **Success behavior:** [What the user sees]
- **Failure behavior:** [Common errors and troubleshooting steps]

## Troubleshooting

| Symptom | Likely cause | How to resolve it |
| --- | --- | --- |
| [Describe a symptom] | [Likely cause] | [Resolution steps] |
| [Describe a symptom] | [Likely cause] | [Resolution steps] |

## Security and operations

[Document secret rotation, backups, logs, access control, updates, and deployment-specific precautions.]

## References

- [Official documentation or service link]
- [Related project documentation]
