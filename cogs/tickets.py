from __future__ import annotations

import asyncio
import datetime
import io
import logging
import os
import re
from dataclasses import dataclass
from typing import Optional, Tuple

import discord
from discord import app_commands
from discord.ext import commands


logger = logging.getLogger(__name__)

MAX_TRANSCRIPT_MESSAGES = 1000
TICKET_CATEGORIES = (
    ("General Support", "Questions and general help", "💬"),
    ("Billing", "Payments and refunds", "💳"),
    ("Player Report", "Report rule violations or bugs", "🛡️"),
)


class TicketConfigurationError(ValueError):
    pass


@dataclass(frozen=True)
class TicketSettings:
    staff_role_id: int
    category_id: int
    transcript_channel_id: int

    @classmethod
    def from_environment(cls) -> TicketSettings:
        values = {}
        for name in (
            "TICKET_STAFF_ROLE_ID",
            "TICKET_CATEGORY_ID",
            "TICKET_TRANSCRIPT_CHANNEL_ID",
        ):
            raw_value = os.getenv(name, "").strip()
            if not raw_value or not raw_value.isascii() or not raw_value.isdecimal():
                raise TicketConfigurationError(
                    f"{name} must be set to a positive Discord ID."
                )
            value = int(raw_value)
            if value <= 0:
                raise TicketConfigurationError(
                    f"{name} must be set to a positive Discord ID."
                )
            values[name] = value

        return cls(
            staff_role_id=values["TICKET_STAFF_ROLE_ID"],
            category_id=values["TICKET_CATEGORY_ID"],
            transcript_channel_id=values["TICKET_TRANSCRIPT_CHANNEL_ID"],
        )


def _topic_value(topic: Optional[str], key: str) -> Optional[str]:
    if topic is None:
        return None

    prefix = f"{key}="
    for part in topic.split("|"):
        part = part.strip()
        if part.startswith(prefix):
            return part[len(prefix) :]
    return None


def _ticket_owner_id(topic: Optional[str]) -> Optional[int]:
    value = _topic_value(topic, "ticket_owner")
    if value is None or not value.isascii() or not value.isdecimal():
        return None
    return int(value)


def _set_topic_value(topic: Optional[str], key: str, value: str) -> str:
    parts = [
        part.strip()
        for part in (topic or "").split("|")
        if part.strip() and not part.strip().startswith(f"{key}=")
    ]
    parts.append(f"{key}={value}")
    return " | ".join(parts)[:1024]


def _is_staff(member: discord.Member, staff_role: discord.Role) -> bool:
    return member.guild_permissions.administrator or staff_role in member.roles


def _channel_slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", value.lower())
    return re.sub(r"-+", "-", slug).strip("-") or "ticket"


class TicketCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        # serialize ticket creation for each user in a guild to prevent duplicate channels.
        self._open_locks: dict[Tuple[int, int], asyncio.Lock] = {}
        self._channel_locks: dict[int, asyncio.Lock] = {}

    def _lock_for_user(self, guild_id: int, user_id: int) -> asyncio.Lock:
        return self._open_locks.setdefault((guild_id, user_id), asyncio.Lock())

    def _lock_for_channel(self, channel_id: int) -> asyncio.Lock:
        return self._channel_locks.setdefault(channel_id, asyncio.Lock())

    def _resources_for_guild(
        self, guild: discord.Guild
    ) -> Optional[
        Tuple[
            TicketSettings,
            discord.Role,
            discord.CategoryChannel,
            discord.TextChannel,
        ]
    ]:
        try:
            settings = TicketSettings.from_environment()
        except TicketConfigurationError as exc:
            logger.error("Ticket configuration is invalid: %s", exc)
            return None

        staff_role = guild.get_role(settings.staff_role_id)
        category = guild.get_channel(settings.category_id)
        transcript_channel = guild.get_channel(settings.transcript_channel_id)
        if (
            staff_role is None
            or staff_role == guild.default_role
            or not isinstance(category, discord.CategoryChannel)
            or not isinstance(transcript_channel, discord.TextChannel)
        ):
            logger.error(
                "Ticket role, category, or transcript channel is missing or has the wrong type in guild %s.",
                guild.id,
            )
            return None

        return settings, staff_role, category, transcript_channel

    async def cog_load(self) -> None:
        self.bot.add_view(TicketPanelView(self))
        self.bot.add_view(TicketControlView(self))

    @commands.command(name="setup_tickets")
    @commands.guild_only()
    @commands.has_guild_permissions(administrator=True)
    async def setup_tickets(self, ctx: commands.Context) -> None:
        guild = ctx.guild
        if guild is None:
            return

        if self._resources_for_guild(guild) is None:
            await ctx.send(
                "Ticket setup is unavailable. Check the ticket IDs in the bot's environment."
            )
            return

        bot_member = guild.me
        if bot_member is None or not bot_member.guild_permissions.manage_channels:
            await ctx.send("I need the **Manage Channels** permission to create tickets.")
            return

        embed = discord.Embed(
            title="Support Tickets",
            description=(
                "Choose a category below to open a private ticket with the support team."
            ),
            color=discord.Color.green(),
        )
        await ctx.send(embed=embed, view=TicketPanelView(self))

    @app_commands.command(
        name="ticket", description="Open a private support ticket"
    )
    @app_commands.allowed_installs(guilds=True, users=False)
    @app_commands.allowed_contexts(
        guilds=True, dms=False, private_channels=False
    )
    async def ticket(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "Tickets can only be opened in a server.", ephemeral=True
            )
            return

        if self._resources_for_guild(guild) is None:
            await interaction.response.send_message(
                "The ticket system is not configured correctly. Please contact a server administrator.",
                ephemeral=True,
            )
            return

        bot_member = guild.me
        if bot_member is None or not bot_member.guild_permissions.manage_channels:
            await interaction.response.send_message(
                "The bot needs the **Manage Channels** permission to create a ticket.",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            "Choose a category to start your ticket.",
            view=TicketPanelView(self),
            ephemeral=True,
        )

    async def _open_ticket(
        self,
        interaction: discord.Interaction,
        category_label: str,
        subject: str,
        details: str,
    ) -> None:
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message(
                "Tickets can only be opened in a server.", ephemeral=True
            )
            return

        resources = self._resources_for_guild(guild)
        if resources is None:
            await interaction.response.send_message(
                "The ticket system is not configured correctly. Please contact a server administrator.",
                ephemeral=True,
            )
            return

        _, staff_role, category, _ = resources
        bot_member = guild.me
        if bot_member is None or not bot_member.guild_permissions.manage_channels:
            await interaction.response.send_message(
                "The bot needs the **Manage Channels** permission to create a ticket.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        async with self._lock_for_user(guild.id, member.id):
            existing_ticket = next(
                (
                    channel
                    for channel in guild.text_channels
                    if _ticket_owner_id(channel.topic) == member.id
                ),
                None,
            )
            if existing_ticket is not None:
                await interaction.followup.send(
                    f"You already have an open ticket: {existing_ticket.mention}",
                    ephemeral=True,
                )
                return

            channel_name = (
                f"{_channel_slug(category_label)}-"
                f"{_channel_slug(member.name)}-{member.id}"
            )[:100].strip("-")
            overwrites = {
                guild.default_role: discord.PermissionOverwrite(view_channel=False),
                member: discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    read_message_history=True,
                    attach_files=True,
                ),
                staff_role: discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    read_message_history=True,
                    attach_files=True,
                ),
                bot_member: discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    read_message_history=True,
                    manage_channels=True,
                    attach_files=True,
                    embed_links=True,
                ),
            }

            try:
                ticket_channel = await guild.create_text_channel(
                    name=channel_name,
                    category=category,
                    overwrites=overwrites,
                    topic=(
                        f"ticket_owner={member.id} | "
                        f"ticket_category={category_label}"
                    ),
                    reason=f"Support ticket opened by {member} ({member.id})",
                )
            except discord.HTTPException:
                logger.exception("Could not create a ticket channel in guild %s.", guild.id)
                await interaction.followup.send(
                    "I couldn't create the ticket channel. Please check the bot's permissions.",
                    ephemeral=True,
                )
                return

            embed = discord.Embed(
                title=f"{category_label} Support",
                description=f"Hello {member.mention}, staff will be with you shortly.",
                color=discord.Color.blurple(),
                timestamp=datetime.datetime.now(datetime.timezone.utc),
            )
            embed.add_field(name="Subject", value=subject, inline=False)
            embed.add_field(name="Details", value=details, inline=False)
            embed.set_footer(text=f"Ticket owner ID: {member.id}")

            try:
                await ticket_channel.send(
                    content=f"{member.mention} {staff_role.mention}",
                    embed=embed,
                    view=TicketControlView(self),
                    allowed_mentions=discord.AllowedMentions(
                        users=[member], roles=[staff_role], everyone=False
                    ),
                )
            except discord.HTTPException:
                logger.exception(
                    "Could not initialize ticket channel %s.", ticket_channel.id
                )
                try:
                    await ticket_channel.delete(
                        reason="Ticket initialization failed."
                    )
                except discord.HTTPException:
                    logger.exception(
                        "Could not clean up incomplete ticket channel %s.",
                        ticket_channel.id,
                    )
                await interaction.followup.send(
                    "I created the channel but couldn't initialize the ticket. Please contact a server administrator.",
                    ephemeral=True,
                )
                return

        await interaction.followup.send(
            f"Your ticket has been created: {ticket_channel.mention}",
            ephemeral=True,
        )

    async def _claim_ticket(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        if _button.custom_id != "ticket:claim":
            await interaction.response.send_message(
                "Invalid ticket action.", ephemeral=True
            )
            return

        guild = interaction.guild
        channel = interaction.channel
        member = interaction.user
        if (
            guild is None
            or not isinstance(channel, discord.TextChannel)
            or not isinstance(member, discord.Member)
        ):
            await interaction.response.send_message(
                "This ticket action is only available in a server ticket channel.",
                ephemeral=True,
            )
            return

        owner_id = _ticket_owner_id(channel.topic)
        if owner_id is None:
            await interaction.response.send_message(
                "This channel isn't recognized as a ticket.", ephemeral=True
            )
            return

        resources = self._resources_for_guild(guild)
        if resources is None:
            await interaction.response.send_message(
                "The ticket system is not configured correctly. Please contact a server administrator.",
                ephemeral=True,
            )
            return

        _, staff_role, _, _ = resources
        if not _is_staff(member, staff_role):
            await interaction.response.send_message(
                "Only support staff can claim tickets.", ephemeral=True
            )
            return

        message = interaction.message
        if message is None:
            await interaction.response.send_message(
                "I couldn't find the ticket message.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        async with self._lock_for_channel(channel.id):
            current_claim = _topic_value(channel.topic, "ticket_claimed")
            if current_claim is not None:
                await interaction.followup.send(
                    f"This ticket has already been claimed by <@{current_claim}>.",
                    ephemeral=True,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                return

            # the channel topic persists the claim even after the bot restarts.
            new_topic = _set_topic_value(
                channel.topic, "ticket_claimed", str(member.id)
            )
            try:
                await channel.edit(topic=new_topic, reason=f"Ticket claimed by {member}.")
            except discord.HTTPException:
                logger.exception("Could not record claim for ticket %s.", channel.id)
                await interaction.followup.send(
                    "I couldn't save the ticket claim. Please check the bot's channel permissions.",
                    ephemeral=True,
                )
                return

            try:
                await message.edit(
                    view=TicketControlView(self, claimed_by=member.display_name)
                )
            except discord.HTTPException:
                logger.exception("Could not update claim controls for ticket %s.", channel.id)
                await interaction.followup.send(
                    "The ticket is claimed, but I couldn't update its button. The claim is saved.",
                    ephemeral=True,
                )
                return

        await interaction.followup.send(
            "You claimed this ticket.", ephemeral=True
        )

    async def _close_ticket(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        if _button.custom_id != "ticket:close":
            await interaction.response.send_message(
                "Invalid ticket action.", ephemeral=True
            )
            return

        guild = interaction.guild
        channel = interaction.channel
        member = interaction.user
        if (
            guild is None
            or not isinstance(channel, discord.TextChannel)
            or not isinstance(member, discord.Member)
        ):
            await interaction.response.send_message(
                "This ticket action is only available in a server ticket channel.",
                ephemeral=True,
            )
            return

        owner_id = _ticket_owner_id(channel.topic)
        if owner_id is None:
            await interaction.response.send_message(
                "This channel isn't recognized as a ticket.", ephemeral=True
            )
            return

        resources = self._resources_for_guild(guild)
        if resources is None:
            await interaction.response.send_message(
                "The ticket system is not configured correctly. Please contact a server administrator.",
                ephemeral=True,
            )
            return

        _, staff_role, _, transcript_channel = resources
        if member.id != owner_id and not _is_staff(member, staff_role):
            await interaction.response.send_message(
                "Only the ticket owner or support staff can close this ticket.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        async with self._lock_for_channel(channel.id):
            current_owner_id = _ticket_owner_id(channel.topic)
            if current_owner_id is None:
                await interaction.followup.send(
                    "This channel isn't recognized as a ticket.", ephemeral=True
                )
                return

            transcript_saved = _topic_value(
                channel.topic, "ticket_transcript_saved"
            ) == "1"
            if not transcript_saved:
                try:
                    transcript = await self._build_transcript(
                        channel, current_owner_id, member
                    )
                    await transcript_channel.send(
                        content=(
                            f"Transcript for **{channel.name}** "
                            f"(closed by {member.mention})"
                        ),
                        file=discord.File(
                            io.BytesIO(transcript),
                            filename=f"transcript-{channel.name}.txt",
                        ),
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                except discord.HTTPException:
                    logger.exception(
                        "Could not create or deliver transcript for ticket %s.",
                        channel.id,
                    )
                    await interaction.followup.send(
                        "I couldn't save the transcript, so the ticket has been left open. Please check my channel permissions and try again.",
                        ephemeral=True,
                    )
                    return

                # mark the archive before deletion so a failed deletion won't resend the transcript.
                new_topic = _set_topic_value(
                    channel.topic, "ticket_transcript_saved", "1"
                )
                try:
                    await channel.edit(
                        topic=new_topic, reason="Ticket transcript saved."
                    )
                except discord.HTTPException:
                    logger.exception(
                        "Transcript was delivered but ticket %s could not be marked archived.",
                        channel.id,
                    )
                    await interaction.followup.send(
                        "The transcript was delivered, but I couldn't update the ticket state. The channel was left open; contact an administrator before retrying.",
                        ephemeral=True,
                    )
                    return

            try:
                await channel.delete(reason=f"Ticket closed by {member}.")
            except discord.HTTPException:
                logger.exception("Could not delete closed ticket %s.", channel.id)
                await interaction.followup.send(
                    "The transcript is saved, but I couldn't delete the ticket channel. You can retry closing it or ask an administrator.",
                    ephemeral=True,
                )
                return

        await interaction.followup.send(
            "Ticket closed and transcript saved.", ephemeral=True
        )

    @staticmethod
    async def _build_transcript(
        channel: discord.TextChannel,
        owner_id: int,
        closed_by: discord.Member,
    ) -> bytes:
        category = _topic_value(channel.topic, "ticket_category") or "unknown"
        lines = [
            f"Transcript for #{channel.name}",
            f"Ticket owner: {owner_id}",
            f"Category: {category}",
            f"Closed by: {closed_by} ({closed_by.id})",
            f"Generated: {datetime.datetime.now(datetime.timezone.utc).isoformat()}",
            f"Showing up to the most recent {MAX_TRANSCRIPT_MESSAGES} messages.",
            "-" * 60,
        ]
        messages = [
            message
            async for message in channel.history(
                limit=MAX_TRANSCRIPT_MESSAGES, oldest_first=False
            )
        ]
        for message in reversed(messages):
            lines.append(
                f"[{message.created_at.isoformat()}] {message.author} ({message.author.id}):"
            )
            if message.clean_content:
                lines.append(message.clean_content)
            for embed in message.embeds:
                if embed.title:
                    lines.append(f"Embed title: {embed.title}")
                if embed.description:
                    lines.append(f"Embed description: {embed.description}")
                for field in embed.fields:
                    lines.append(f"{field.name}: {field.value}")
            for attachment in message.attachments:
                lines.append(f"Attachment: {attachment.filename} ({attachment.url})")
            if not message.clean_content and not message.embeds and not message.attachments:
                lines.append("[no text content]")
            lines.append("")

        return "\n".join(lines).encode("utf-8")


class TicketModal(discord.ui.Modal):
    def __init__(self, cog: TicketCog, category_label: str):
        super().__init__(title=f"{category_label} Ticket")
        self.cog = cog
        self.category_label = category_label
        self.subject = discord.ui.TextInput(
            label="Subject / Short Summary",
            placeholder="Briefly describe what you need help with...",
            max_length=100,
            required=True,
        )
        self.details = discord.ui.TextInput(
            label="Detailed Description",
            style=discord.TextStyle.paragraph,
            placeholder="Include relevant IDs, screenshot links, or context...",
            max_length=1000,
            required=True,
        )
        self.add_item(self.subject)
        self.add_item(self.details)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog._open_ticket(
            interaction,
            self.category_label,
            self.subject.value,
            self.details.value,
        )


class CategorySelect(discord.ui.Select):
    def __init__(self, cog: TicketCog):
        self.cog = cog
        options = [
            discord.SelectOption(label=label, description=description, emoji=emoji)
            for label, description, emoji in TICKET_CATEGORIES
        ]
        super().__init__(
            placeholder="Select a ticket category...",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="ticket:category_select",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        interaction_data = interaction.data or {}
        values = interaction_data.get("values", [])
        selected_category = values[0] if isinstance(values, list) and values else None
        if not isinstance(selected_category, str) or selected_category not in {
            label for label, _, _ in TICKET_CATEGORIES
        }:
            await interaction.response.send_message(
                "Please select a valid ticket category.", ephemeral=True
            )
            return
        await interaction.response.send_modal(
            TicketModal(self.cog, selected_category)
        )


class TicketPanelView(discord.ui.View):
    def __init__(self, cog: TicketCog):
        super().__init__(timeout=None)
        self.add_item(CategorySelect(cog))


class TicketControlView(discord.ui.View):
    def __init__(self, cog: TicketCog, claimed_by: Optional[str] = None):
        super().__init__(timeout=None)
        self.cog = cog
        if claimed_by is not None:
            for child in self.children:
                if isinstance(child, discord.ui.Button) and child.custom_id == "ticket:claim":
                    child.label = f"Claimed: {claimed_by}"[:80]
                    child.disabled = True

    @discord.ui.button(
        label="Claim Ticket",
        style=discord.ButtonStyle.success,
        emoji="🙋",
        custom_id="ticket:claim",
    )
    async def claim_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self.cog._claim_ticket(interaction, button)

    @discord.ui.button(
        label="Close & Save Transcript",
        style=discord.ButtonStyle.danger,
        emoji="🔒",
        custom_id="ticket:close",
    )
    async def close_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self.cog._close_ticket(interaction, button)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(TicketCog(bot))
