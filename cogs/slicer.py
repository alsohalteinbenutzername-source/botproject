from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands


logger = logging.getLogger(__name__)

MAX_MODEL_BYTES = 25 * 1024 * 1024
MAX_DISCORD_UPLOAD_BYTES = int(9.5 * 1024 * 1024)
MAX_SLICE_SECONDS = 180
MAX_SLICER_ERROR_CHARS = 1500
MAX_AUTOCOMPLETE_CHOICES = 25
SUPPORTED_MODEL_SUFFIXES = {".stl", ".3mf", ".obj"}

METADATA_PATTERNS = {
    "time": re.compile(
        r";\s*estimated printing time \(normal mode\)\s*=\s*(.+)", re.IGNORECASE
    ),
    "weight_g": re.compile(r";\s*filament used \[g\]\s*=\s*(\d+(?:\.\d+)?)", re.I),
    "length_mm": re.compile(
        r";\s*filament used \[mm\]\s*=\s*(\d+(?:\.\d+)?)", re.IGNORECASE
    ),
    "cost": re.compile(r";\s*total filament cost\s*=\s*(\d+(?:\.\d+)?)", re.I),
}


@dataclass(frozen=True)
class SlicerInstallation:
    executable: Path
    profiles_dir: Path


def _find_slicer_executable() -> Optional[Path]:
    configured = os.getenv("PRUSA_SLICER_BIN")
    if configured:
        configured_path = Path(configured).expanduser()
        if configured_path.is_file():
            return configured_path.resolve()
        resolved = shutil.which(configured)
        if resolved:
            return Path(resolved).resolve()
        logger.warning("PRUSA_SLICER_BIN does not point to an executable.")

    executable_names = (
        ("prusa-slicer-console.exe", "prusa-slicer.exe")
        if os.name == "nt"
        else ("prusa-slicer-console", "prusa-slicer")
    )
    for name in executable_names:
        resolved = shutil.which(name)
        if resolved:
            return Path(resolved).resolve()

    if os.name == "nt":
        roots = (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
        )
        for root in roots:
            for name in executable_names:
                candidate = root / "Prusa3D" / "PrusaSlicer" / name
                if candidate.is_file():
                    return candidate
    elif sys.platform == "darwin":
        candidate = Path(
            "/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer"
        )
        if candidate.is_file():
            return candidate

    return None


def _find_profiles_directory(executable: Path) -> Optional[Path]:
    configured = os.getenv("PRUSA_PROFILES_DIR")
    if configured:
        configured_path = Path(configured).expanduser()
        if configured_path.is_dir() and any(configured_path.glob("*.ini")):
            return configured_path.resolve()
        logger.warning("PRUSA_PROFILES_DIR does not contain vendor .ini profiles.")

    candidates = [
        executable.parent / "resources" / "profiles",
        executable.parent.parent / "Resources" / "profiles",
        Path("/usr/share/prusa3d/resources/profiles"),
        Path("/usr/local/share/prusa3d/resources/profiles"),
    ]
    for candidate in candidates:
        if candidate.is_dir() and any(candidate.glob("*.ini")):
            return candidate.resolve()
    return None


def find_installation() -> Optional[SlicerInstallation]:
    executable = _find_slicer_executable()
    if executable is None:
        return None
    profiles_dir = _find_profiles_directory(executable)
    if profiles_dir is None:
        return None
    return SlicerInstallation(executable=executable, profiles_dir=profiles_dir)


class VendorBundleIndex:
    """Reads bundled vendor presets and resolves their inheritance chains."""

    def __init__(self, vendor_dir: Optional[Path]):
        self.sections: dict[str, dict[str, dict[str, str]]] = {
            "printer": {},
            "filament": {},
            "print": {},
        }
        if vendor_dir is not None:
            self.load_all(vendor_dir)

    def load_all(self, vendor_dir: Path) -> None:
        for path in sorted(vendor_dir.glob("*.ini")):
            vendor = path.stem
            current_category: Optional[str] = None
            current_name: Optional[str] = None
            try:
                with path.open("r", encoding="utf-8", errors="replace") as profile_file:
                    for raw_line in profile_file:
                        line = raw_line.strip()
                        if not line or line.startswith(("#", ";")):
                            continue

                        if line.startswith("[") and line.endswith("]"):
                            category, separator, profile_name = line[1:-1].partition(":")
                            if separator and category in self.sections and profile_name:
                                current_category = category
                                current_name = f"{vendor} | {profile_name}"
                                self.sections[category].setdefault(
                                    current_name, {"_vendor": vendor}
                                )
                            else:
                                current_category = None
                                current_name = None
                            continue

                        if current_category is None or current_name is None:
                            continue
                        key, separator, value = line.partition("=")
                        if separator:
                            self.sections[current_category][current_name][
                                key.strip()
                            ] = value.strip()
            except OSError:
                logger.warning("Unable to read PrusaSlicer profile file: %s", path)

    def resolve_profile(
        self, category: str, full_name: str, visited: Optional[set[str]] = None
    ) -> dict[str, str]:
        if category not in self.sections or full_name not in self.sections[category]:
            return {}
        if visited is None:
            visited = set()
        if full_name in visited:
            return {}

        current_visited = {*visited, full_name}
        raw_profile = self.sections[category][full_name]
        vendor = raw_profile.get("_vendor", "")
        merged: dict[str, str] = {}

        for parent in raw_profile.get("inherits", "").split(";"):
            parent = parent.strip()
            if not parent:
                continue
            parent_name = (
                parent if " | " in parent else f"{vendor} | {parent}"
            )
            merged.update(
                self.resolve_profile(category, parent_name, current_visited)
            )

        merged.update(
            {
                key: value
                for key, value in raw_profile.items()
                if key not in {"inherits", "_vendor"}
            }
        )
        return merged

    def public_names(self, category: str) -> list[str]:
        if category not in self.sections:
            return []

        names = []
        for name in self.sections[category]:
            _, separator, profile_name = name.partition(" | ")
            if not separator or profile_name.startswith("*") or len(name) > 100:
                continue
            if category == "printer":
                technology = self.resolve_profile(category, name).get(
                    "printer_technology", "FFF"
                )
                if technology.upper() != "FFF":
                    continue
            names.append(name)
        return sorted(names)

    def pick_print_profile(self, vendor: str, layer_height: float) -> dict[str, str]:
        candidates = [
            name
            for name in self.public_names("print")
            if name.startswith(f"{vendor} | ")
        ]
        if not candidates:
            return {}

        def distance(profile_name: str) -> tuple[float, str]:
            match = re.search(
                r"(\d+(?:\.\d+)?)\s*mm\b", profile_name, re.IGNORECASE
            )
            if match is None:
                return float("inf"), profile_name
            return abs(float(match.group(1)) - layer_height), profile_name

        selected = min(candidates, key=distance)
        return self.resolve_profile("print", selected)

    def build_flat_ini(
        self,
        printer_name: str,
        filament_name: str,
        layer_height: float,
        output_path: Path,
    ) -> None:
        vendor = printer_name.partition(" | ")[0]
        printer_profile = self.resolve_profile("printer", printer_name)
        filament_profile = self.resolve_profile("filament", filament_name)
        if not printer_profile or not filament_profile:
            raise ValueError("Selected printer or filament profile is unavailable.")

        # configuration hierarchy: printer baseline, print process, then filament material.
        flat: dict[str, str] = {}
        flat.update(printer_profile)
        flat.update(self.pick_print_profile(vendor, layer_height))
        flat.update(filament_profile)
        flat.setdefault("filament_cost", "20")
        flat.setdefault("filament_density", "1.24")

        with output_path.open("w", encoding="utf-8", newline="\n") as config_file:
            for key, value in flat.items():
                config_file.write(f"{key} = {value}\n")


def parse_gcode_metadata(gcode_path: Path) -> dict[str, str]:
    stats = {
        "time": "Unknown",
        "weight_g": "Unknown",
        "length_m": "Unknown",
        "cost": "Unknown",
    }
    with gcode_path.open("r", encoding="utf-8", errors="replace") as gcode_file:
        for line in gcode_file:
            for key, pattern in METADATA_PATTERNS.items():
                match = pattern.search(line)
                if match is None:
                    continue
                value = match.group(1).strip()
                if key == "length_mm":
                    stats["length_m"] = f"{float(value) / 1000:.2f} m"
                elif key == "weight_g":
                    stats[key] = f"{float(value):.1f} g"
                elif key == "cost":
                    stats[key] = f"${float(value):.2f}"
                else:
                    stats[key] = value
    return stats


def _safe_model_name(filename: str) -> tuple[str, str]:
    name = PurePosixPath(filename.replace("\\", "/")).name
    suffix = Path(name).suffix.lower()
    stem = Path(name).stem
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")
    return safe_stem or "model", suffix


def _zip_gcode(gcode_path: Path, zip_path: Path, model_name: str) -> None:
    with zipfile.ZipFile(
        zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as archive:
        archive.write(gcode_path, arcname=f"{model_name}.gcode")


class SlicerCog(commands.Cog, name="3D Slicer"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.installation = find_installation()
        profiles_dir = (
            self.installation.profiles_dir if self.installation is not None else None
        )
        self.bundle_index = VendorBundleIndex(profiles_dir)
        self.printer_list = self.bundle_index.public_names("printer")
        self.filament_list = self.bundle_index.public_names("filament")
        self._slice_semaphore = asyncio.Semaphore(1)

        self.unavailable_reason: Optional[str] = None
        if self.installation is None:
            self.unavailable_reason = (
                "PrusaSlicer or its bundled profiles could not be found on the bot host."
            )
            logger.error(self.unavailable_reason)
        elif not self.printer_list or not self.filament_list:
            self.unavailable_reason = (
                "PrusaSlicer was found, but no usable printer or filament profiles were loaded."
            )
            logger.error(
                "%s Profile directory: %s",
                self.unavailable_reason,
                self.installation.profiles_dir,
            )
        else:
            logger.info(
                "Loaded %s printer and %s filament presets from %s.",
                len(self.printer_list),
                len(self.filament_list),
                self.installation.profiles_dir,
            )

    async def printer_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        if interaction.response.is_done():
            return []
        query = current.casefold()
        matches = [
            name for name in self.printer_list if query in name.casefold()
        ][:MAX_AUTOCOMPLETE_CHOICES]
        return [app_commands.Choice(name=name, value=name) for name in matches]

    async def filament_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        if interaction.response.is_done():
            return []
        query = current.casefold()
        candidates = self.filament_list
        selected_printer = getattr(interaction.namespace, "printer", None)
        if isinstance(selected_printer, str) and " | " in selected_printer:
            vendor = selected_printer.partition(" | ")[0].casefold()
            preferred = [
                name
                for name in self.filament_list
                if name.partition(" | ")[0].casefold() in {vendor, "generic"}
            ]
            if preferred:
                candidates = preferred

        matches = [
            name for name in candidates if query in name.casefold()
        ][:MAX_AUTOCOMPLETE_CHOICES]
        return [app_commands.Choice(name=name, value=name) for name in matches]

    @app_commands.command(
        name="slice",
        description="Slice a 3D model using a PrusaSlicer printer profile",
    )
    @app_commands.describe(
        model="3D model file (.stl, .3mf, .obj; maximum 25 MB)",
        printer="Choose a built-in printer profile",
        filament="Choose a built-in filament profile",
        layer_height="Layer height in mm (0.05-0.60, default 0.20)",
        infill="Infill percentage (0-100, default 15)",
        supports="Enable automatic support structures",
    )
    @app_commands.autocomplete(printer=printer_autocomplete, filament=filament_autocomplete)
    @app_commands.checks.cooldown(1, 15.0, key=lambda interaction: interaction.user.id)
    async def slice_command(
        self,
        interaction: discord.Interaction,
        model: discord.Attachment,
        printer: str,
        filament: str,
        layer_height: app_commands.Range[float, 0.05, 0.6] = 0.2,
        infill: app_commands.Range[int, 0, 100] = 15,
        supports: bool = False,
    ) -> None:
        if self.unavailable_reason is not None:
            await interaction.response.send_message(
                self.unavailable_reason, ephemeral=True
            )
            return
        if self.installation is None:
            await interaction.response.send_message(
                "PrusaSlicer is not ready on the bot host.", ephemeral=True
            )
            return
        if printer not in self.printer_list or filament not in self.filament_list:
            await interaction.response.send_message(
                "Choose a printer and filament from the autocomplete suggestions.",
                ephemeral=True,
            )
            return
        if model.size > MAX_MODEL_BYTES:
            await interaction.response.send_message(
                "The model is too large. The maximum upload size is 25 MB.",
                ephemeral=True,
            )
            return

        model_name, suffix = _safe_model_name(model.filename)
        if suffix not in SUPPORTED_MODEL_SUFFIXES:
            await interaction.response.send_message(
                "Upload a valid `.stl`, `.3mf`, or `.obj` model.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        async with self._slice_semaphore:
            with tempfile.TemporaryDirectory(prefix="discord-prusa-slicer-") as temp_dir:
                working_dir = Path(temp_dir)
                input_path = working_dir / f"model{suffix}"
                config_path = working_dir / "profiles.ini"
                gcode_path = working_dir / f"{model_name}.gcode"
                zip_path = working_dir / f"{model_name}.zip"

                try:
                    await model.save(input_path)
                    self.bundle_index.build_flat_ini(
                        printer, filament, layer_height, config_path
                    )
                except (discord.HTTPException, OSError, ValueError):
                    logger.exception("Could not prepare model for slicing.")
                    await interaction.followup.send(
                        "I couldn't download the model or prepare its profiles. Please try again.",
                        ephemeral=True,
                    )
                    return

                command = [
                    str(self.installation.executable),
                    "--export-gcode",
                    "--load",
                    str(config_path),
                    f"--layer-height={layer_height:.3f}",
                    f"--fill-density={infill}%",
                    "--output",
                    str(gcode_path),
                    str(input_path),
                ]
                if supports:
                    command.append("--support-material")

                try:
                    process = await asyncio.create_subprocess_exec(
                        *command,
                        stdin=asyncio.subprocess.DEVNULL,
                        stdout=asyncio.subprocess.DEVNULL,
                        stderr=asyncio.subprocess.PIPE,
                    )
                except OSError:
                    logger.exception(
                        "Could not start PrusaSlicer at %s.",
                        self.installation.executable,
                    )
                    await interaction.followup.send(
                        "I couldn't start PrusaSlicer. Check its installation on the bot host.",
                        ephemeral=True,
                    )
                    return

                try:
                    _, stderr = await asyncio.wait_for(
                        process.communicate(), timeout=MAX_SLICE_SECONDS
                    )
                except asyncio.TimeoutError:
                    if process.returncode is None:
                        process.kill()
                    await process.communicate()
                    await interaction.followup.send(
                        "Slicing took too long and was stopped. Try a smaller or simpler model.",
                        ephemeral=True,
                    )
                    return

                if process.returncode != 0 or not gcode_path.is_file():
                    error_detail = stderr.decode("utf-8", errors="replace").strip()
                    logger.error(
                        "PrusaSlicer failed with exit code %s: %s",
                        process.returncode,
                        error_detail[-MAX_SLICER_ERROR_CHARS:],
                    )
                    user_detail = error_detail[-MAX_SLICER_ERROR_CHARS:]
                    message = "PrusaSlicer could not slice this model or profile."
                    if user_detail:
                        message = f"{message}\n```text\n{user_detail}\n```"
                    await interaction.followup.send(message, ephemeral=True)
                    return

                try:
                    stats = await asyncio.to_thread(parse_gcode_metadata, gcode_path)
                    output_path = gcode_path
                    upload_name = f"{model_name}.gcode"
                    zip_note = ""
                    output_size = gcode_path.stat().st_size
                    if output_size > MAX_DISCORD_UPLOAD_BYTES:
                        await asyncio.to_thread(
                            _zip_gcode, gcode_path, zip_path, model_name
                        )
                        zipped_size = zip_path.stat().st_size
                        if zipped_size > MAX_DISCORD_UPLOAD_BYTES:
                            await interaction.followup.send(
                                "The G-code is too large for Discord, even after compression.",
                                ephemeral=True,
                            )
                            return
                        output_path = zip_path
                        upload_name = f"{model_name}.zip"
                        zip_note = (
                            f"\nAutomatically compressed "
                            f"({output_size / (1024 * 1024):.1f} MB to "
                            f"{zipped_size / (1024 * 1024):.1f} MB)."
                        )
                except (OSError, ValueError, zipfile.LargeZipFile):
                    logger.exception("Could not prepare sliced output for upload.")
                    await interaction.followup.send(
                        "Slicing finished, but I couldn't prepare the output file.",
                        ephemeral=True,
                    )
                    return

                embed = discord.Embed(
                    title=f"Sliced: {model_name}"[:256],
                    description=(
                        f"Printer: {printer}\n"
                        f"Filament: {filament}\n"
                        f"Settings: {layer_height:g} mm layer, {infill}% infill"
                        f"{zip_note}"
                    ),
                    color=discord.Color.green(),
                )
                embed.add_field(name="Estimated time", value=stats["time"], inline=True)
                embed.add_field(
                    name="Filament weight", value=stats["weight_g"], inline=True
                )
                embed.add_field(
                    name="Filament length", value=stats["length_m"], inline=True
                )
                embed.add_field(name="Estimated cost", value=stats["cost"], inline=True)

                try:
                    await interaction.followup.send(
                        embed=embed,
                        file=discord.File(output_path, filename=upload_name),
                        ephemeral=True,
                    )
                except discord.HTTPException:
                    logger.exception("Discord rejected the sliced file upload.")
                    await interaction.followup.send(
                        "Slicing finished, but Discord couldn't deliver the file.",
                        ephemeral=True,
                    )

    async def cog_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ) -> None:
        if isinstance(error, app_commands.CommandOnCooldown):
            message = (
                f"Please wait {error.retry_after:.1f} seconds before slicing another model."
            )
        else:
            logger.error(
                "Unhandled slicer command error.",
                exc_info=(type(error), error, error.__traceback__),
            )
            message = "The slice command failed unexpectedly. Please try again later."

        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(SlicerCog(bot))
