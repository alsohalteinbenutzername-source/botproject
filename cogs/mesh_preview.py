from __future__ import annotations

import asyncio
import io
import logging
import struct
import tempfile
import zipfile
from xml.etree.ElementTree import ParseError
from pathlib import Path

import discord
import numpy as np
import trimesh
from discord import app_commands
from discord.ext import commands
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from mpl_toolkits.mplot3d.art3d import Poly3DCollection


logger = logging.getLogger(__name__)

SUPPORTED_MODEL_SUFFIXES = {".stl", ".3mf", ".obj"}
MAX_INPUT_FACES = 2_000_000
MAX_RENDER_FACES = 150_000
MAX_PREVIEW_SECONDS = 90


class MeshPreviewError(ValueError):
    pass


def _render_mesh_preview(model_path: Path) -> bytes:
    try:
        loaded = trimesh.load(model_path, force="scene", process=False)
        if isinstance(loaded, trimesh.Scene):
            mesh = loaded.dump(concatenate=True)
        else:
            mesh = loaded
    except (
        OSError,
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        struct.error,
        zipfile.BadZipFile,
        ParseError,
        trimesh.exceptions.MeshError,
    ) as error:
        raise MeshPreviewError("I couldn't read that mesh file.") from error

    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        raise MeshPreviewError("That file does not contain a renderable mesh.")
    if len(mesh.faces) > MAX_INPUT_FACES:
        raise MeshPreviewError(
            f"This upload exceeds the preview limit of {MAX_INPUT_FACES:,} faces."
        )
    if not np.isfinite(mesh.vertices).all():
        raise MeshPreviewError("That mesh contains invalid coordinates.")

    if len(mesh.faces) > MAX_RENDER_FACES:
        try:
            mesh = mesh.simplify_quadric_decimation(face_count=MAX_RENDER_FACES)
        except (ImportError, RuntimeError, ValueError) as error:
            raise MeshPreviewError(
                "I couldn't simplify this detailed mesh for preview."
            ) from error

    bounds = mesh.bounds
    if not np.isfinite(bounds).all():
        raise MeshPreviewError("That mesh contains invalid coordinates.")
    extent = float(np.max(bounds[1] - bounds[0]))
    if extent <= 0:
        raise MeshPreviewError("That mesh has no measurable dimensions.")

    center = (bounds[0] + bounds[1]) / 2
    vertices = (mesh.vertices - center) / extent
    triangles = vertices[mesh.faces]

    figure = Figure(figsize=(10, 8), dpi=120, facecolor="#f4f6f8")
    FigureCanvasAgg(figure)
    views = (
        ("Front", 0),
        ("Right", 90),
        ("Back", 180),
        ("Left", 270),
    )

    for index, (label, azimuth) in enumerate(views, start=1):
        axes = figure.add_subplot(2, 2, index, projection="3d")
        axes.add_collection3d(
            Poly3DCollection(
                triangles,
                facecolors="#82b6d9",
                edgecolors="#3d596b",
                linewidths=0.04,
            )
        )
        axes.set_xlim(-0.55, 0.55)
        axes.set_ylim(-0.55, 0.55)
        axes.set_zlim(-0.55, 0.55)
        axes.set_box_aspect((1, 1, 1))
        axes.view_init(elev=22, azim=azimuth)
        axes.set_axis_off()
        axes.set_title(label, fontsize=12, color="#263746", pad=4)

    output = io.BytesIO()
    figure.savefig(output, format="png", facecolor=figure.get_facecolor())
    figure.clear()
    return output.getvalue()


class MeshPreviewCog(commands.Cog, name="Mesh Preview"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._preview_semaphore = asyncio.Semaphore(1)

    async def _render_attachment(self, model: discord.Attachment) -> bytes:
        async with self._preview_semaphore:
            with tempfile.TemporaryDirectory(prefix="discord-mesh-preview-") as directory:
                model_path = Path(directory) / f"model{Path(model.filename).suffix.lower()}"
                await model.save(model_path)
                return await asyncio.to_thread(_render_mesh_preview, model_path)

    @app_commands.command(
        name="preview",
        description="Preview an STL, 3MF, or OBJ mesh from four angles",
    )
    @app_commands.describe(model="3D model file (.stl, .3mf, .obj)")
    @app_commands.checks.cooldown(1, 10.0, key=lambda interaction: interaction.user.id)
    async def preview(
        self, interaction: discord.Interaction, model: discord.Attachment
    ) -> None:
        suffix = Path(model.filename).suffix.lower()
        if suffix not in SUPPORTED_MODEL_SUFFIXES:
            await interaction.response.send_message(
                "Upload a valid `.stl`, `.3mf`, or `.obj` model.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        render_task = asyncio.create_task(self._render_attachment(model))
        try:
            image = await asyncio.wait_for(
                asyncio.shield(render_task), timeout=MAX_PREVIEW_SECONDS
            )
        except asyncio.TimeoutError:
            render_task.add_done_callback(self._log_background_render_error)
            await interaction.followup.send(
                "Preview generation took too long. Try a simpler model.",
                ephemeral=True,
            )
            return
        except MeshPreviewError as error:
            await interaction.followup.send(str(error), ephemeral=True)
            return
        except (
            discord.HTTPException,
            OSError,
            ValueError,
            TypeError,
            IndexError,
            KeyError,
            RuntimeError,
            struct.error,
            zipfile.BadZipFile,
        ):
            logger.exception("Could not download or render the model for preview.")
            await interaction.followup.send(
                "I couldn't download or render that model. Please try again.",
                ephemeral=True,
            )
            return

        file = discord.File(io.BytesIO(image), filename="mesh-preview.png")
        embed = discord.Embed(title="3D mesh preview", color=discord.Color.blue())
        embed.set_image(url="attachment://mesh-preview.png")
        try:
            await interaction.followup.send(
                embed=embed,
                file=file,
                ephemeral=True,
            )
        except discord.HTTPException:
            logger.exception("Discord rejected the mesh preview upload.")
            await interaction.followup.send(
                "The preview was generated, but Discord couldn't deliver the image.",
                ephemeral=True,
            )

    @staticmethod
    def _log_background_render_error(task: asyncio.Task[bytes]) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            logger.error(
                "Timed-out mesh preview failed while cleaning up.",
                exc_info=(type(error), error, error.__traceback__),
            )

    async def cog_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ) -> None:
        if isinstance(error, app_commands.CommandOnCooldown):
            message = (
                f"Please wait {error.retry_after:.1f} seconds before previewing another model."
            )
        else:
            logger.error(
                "Unhandled mesh preview command error.",
                exc_info=(type(error), error, error.__traceback__),
            )
            message = "The preview command failed unexpectedly. Please try again later."

        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(MeshPreviewCog(bot))
