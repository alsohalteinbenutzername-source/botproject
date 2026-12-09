import asyncio
import logging
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands


logger = logging.getLogger(__name__)

MAX_ADMESH_SECONDS = 180
MAX_DISCORD_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_ADMESH_ERROR_CHARS = 1500


def _find_admesh_executable() -> Optional[Path]:
    configured = os.getenv("ADMESH_BIN")
    if configured:
        configured_path = Path(configured).expanduser()
        if configured_path.is_file():
            return configured_path.resolve()
        resolved = shutil.which(configured)
        if resolved:
            return Path(resolved).resolve()
        logger.warning("ADMESH_BIN does not point to an executable.")

    executable_names = ("admesh.exe", "admesh") if os.name == "nt" else ("admesh",)
    for name in executable_names:
        resolved = shutil.which(name)
        if resolved:
            return Path(resolved).resolve()
    return None


def _safe_model_stem(filename: str) -> str:
    name = PurePosixPath(filename.replace("\\", "/")).name
    stem = Path(name).stem
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")
    return (safe_stem or "model")[:80]


def _zip_repaired_stl(stl_path: Path, zip_path: Path, archive_name: str) -> None:
    with zipfile.ZipFile(
        zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as archive:
        archive.write(stl_path, arcname=archive_name)


class RepairCog(commands.Cog, name="STL Repair"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.executable = _find_admesh_executable()
        self._repair_semaphore = asyncio.Semaphore(1)
        if self.executable is None:
            logger.error(
                "ADMesh was not found. Install it or set ADMESH_BIN to its executable."
            )
        else:
            logger.info("Using ADMesh executable at %s.", self.executable)

    @app_commands.command(
        name="repair",
        description="Repair an STL mesh with ADMesh and return the repaired file",
    )
    @app_commands.describe(model="STL mesh to repair")
    @app_commands.checks.cooldown(1, 15.0, key=lambda interaction: interaction.user.id)
    async def repair_command(
        self, interaction: discord.Interaction, model: discord.Attachment
    ) -> None:
        if self.executable is None:
            await interaction.response.send_message(
                "STL repair is unavailable because ADMesh is not installed on the bot host.",
                ephemeral=True,
            )
            return

        model_name = _safe_model_stem(model.filename)
        suffix = PurePosixPath(model.filename.replace("\\", "/")).suffix.lower()
        if suffix != ".stl":
            await interaction.response.send_message(
                "Upload an `.stl` file. ADMesh only supports STL input.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        async with self._repair_semaphore:
            with tempfile.TemporaryDirectory(prefix="discord-admesh-") as temp_dir:
                working_dir = Path(temp_dir)
                input_path = working_dir / "input.stl"
                repaired_path = working_dir / "repaired.stl"
                zip_path = working_dir / "repaired.zip"
                repaired_name = f"{model_name}_repaired.stl"

                try:
                    await model.save(input_path)
                except (discord.HTTPException, OSError):
                    logger.exception("Could not download the STL for repair.")
                    await interaction.followup.send(
                        "I couldn't download the STL file. Please try again.",
                        ephemeral=True,
                    )
                    return

                command = [
                    str(self.executable),
                    f"--write-binary-stl={repaired_path}",
                    str(input_path),
                ]
                try:
                    process = await asyncio.create_subprocess_exec(
                        *command,
                        stdin=asyncio.subprocess.DEVNULL,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.STDOUT,
                    )
                except OSError:
                    logger.exception("Could not start ADMesh at %s.", self.executable)
                    await interaction.followup.send(
                        "I couldn't start ADMesh. Check its installation on the bot host.",
                        ephemeral=True,
                    )
                    return

                try:
                    output, _ = await asyncio.wait_for(
                        process.communicate(), timeout=MAX_ADMESH_SECONDS
                    )
                except asyncio.TimeoutError:
                    if process.returncode is None:
                        process.kill()
                    await process.communicate()
                    await interaction.followup.send(
                        "STL repair took too long and was stopped. Try a simpler model.",
                        ephemeral=True,
                    )
                    return

                if (
                    process.returncode != 0
                    or not repaired_path.is_file()
                    or repaired_path.stat().st_size == 0
                ):
                    detail = output.decode("utf-8", errors="replace").strip()
                    logger.error(
                        "ADMesh failed with exit code %s: %s",
                        process.returncode,
                        detail[-MAX_ADMESH_ERROR_CHARS:],
                    )
                    message = "ADMesh could not repair this STL."
                    if detail:
                        message = (
                            f"{message}\n```text\n"
                            f"{detail[-MAX_ADMESH_ERROR_CHARS:]}\n```"
                        )
                    await interaction.followup.send(message, ephemeral=True)
                    return

                try:
                    output_path = repaired_path
                    upload_name = repaired_name
                    if repaired_path.stat().st_size > MAX_DISCORD_UPLOAD_BYTES:
                        await asyncio.to_thread(
                            _zip_repaired_stl,
                            repaired_path,
                            zip_path,
                            repaired_name,
                        )
                        if zip_path.stat().st_size > MAX_DISCORD_UPLOAD_BYTES:
                            await interaction.followup.send(
                                "The repaired STL is too large for Discord, even after compression.",
                                ephemeral=True,
                            )
                            return
                        output_path = zip_path
                        upload_name = f"{model_name}_repaired.zip"
                except (OSError, zipfile.LargeZipFile):
                    logger.exception("Could not prepare repaired STL for upload.")
                    await interaction.followup.send(
                        "Repair finished, but I couldn't prepare the output file.",
                        ephemeral=True,
                    )
                    return

                try:
                    await interaction.followup.send(
                        content=(
                            "ADMesh repaired the STL. Review the mesh before printing; "
                            "automatic repairs can change its geometry."
                        ),
                        file=discord.File(output_path, filename=upload_name),
                        ephemeral=True,
                    )
                except discord.HTTPException:
                    logger.exception("Discord rejected the repaired STL upload.")
                    await interaction.followup.send(
                        "Repair finished, but Discord couldn't deliver the file.",
                        ephemeral=True,
                    )

    async def cog_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ) -> None:
        if isinstance(error, app_commands.CommandOnCooldown):
            message = (
                f"Please wait {error.retry_after:.1f} seconds before repairing another STL."
            )
        else:
            logger.error(
                "Unhandled STL repair command error.",
                exc_info=(type(error), error, error.__traceback__),
            )
            message = "The repair command failed unexpectedly. Please try again later."

        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RepairCog(bot))
