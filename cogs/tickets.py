import io
import datetime
import discord
from discord.ext import commands

STAFF_ROLE_ID = 123456789012345678
TICKET_CATEGORY_ID = 1580151573504458772
TRANSCRIPT_CHANNEL_ID = 1580151671181549669


class TicketModal(discord.ui.Modal):
    def __init__(self, category_label: str):
        super().__init__(title=f"{category_label} Ticket")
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
            placeholder="Include any relevant IDs, screenshot links, or context...",
            max_length=1000,
            required=True,
        )
        self.add_item(self.subject)
        self.add_item(self.details)

    async def on_submit(self, interaction: discord.Interaction):
        guild = interaction.guild
        staff_role = guild.get_role(STAFF_ROLE_ID)
        category = guild.get_channel(TICKET_CATEGORY_ID)

        if not staff_role or not category:
            return await interaction.response.send_message(
                "Bot configuration error: Staff role or ticket category not found.",
                ephemeral=True,
            )

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True
            ),
            staff_role: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True
            ),
            guild.me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, manage_channels=True
            ),
        }

        channel_name = f"{self.category_label.lower()}-{interaction.user.name}"
        ticket_channel = await guild.create_text_channel(
            name=channel_name,
            category=category,
            overwrites=overwrites,
            topic=f"Opened by {interaction.user.id} | Category: {self.category_label}",
        )

        embed = discord.Embed(
            title=f"🎫 {self.category_label} Support",
            description=f"Hello {interaction.user.mention}, staff will be with you shortly.",
            color=discord.Color.blurple(),
            timestamp=datetime.datetime.now(datetime.timezone.utc),
        )
        embed.add_field(name="Subject", value=self.subject.value, inline=False)
        embed.add_field(name="Details", value=self.details.value, inline=False)
        embed.set_footer(text=f"User ID: {interaction.user.id}")

        await ticket_channel.send(
            content=f"{interaction.user.mention} {staff_role.mention}",
            embed=embed,
            view=TicketControlView(),
        )
        await interaction.response.send_message(
            f"✅ Ticket created: {ticket_channel.mention}", ephemeral=True
        )


class TicketControlView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Claim Ticket",
        style=discord.ButtonStyle.success,
        emoji="🙋",
        custom_id="ticket:claim",
    )
    async def claim_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        staff_role = interaction.guild.get_role(STAFF_ROLE_ID)
        if staff_role not in interaction.user.roles:
            return await interaction.response.send_message(
                "Only staff members can claim tickets.", ephemeral=True
            )

        button.disabled = True
        button.label = f"Claimed by {interaction.user.display_name}"
        await interaction.message.edit(view=self)
        await interaction.response.send_message(
            f"📌 **{interaction.user.mention}** has claimed this ticket."
        )

    @discord.ui.button(
        label="Close & Save Transcript",
        style=discord.ButtonStyle.danger,
        emoji="🔒",
        custom_id="ticket:close",
    )
    async def close_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Generating transcript and closing ticket...")

        lines = [
            f"Transcript for #{interaction.channel.name}",
            f"Closed by: {interaction.user} ({interaction.user.id})",
            "-" * 50,
        ]
        async for msg in interaction.channel.history(limit=None, oldest_first=True):
            timestamp = msg.created_at.strftime("%Y-%m-%d %H:%M UTC")
            content = msg.content or "[Embed / Attachment]"
            lines.append(f"[{timestamp}] {msg.author}: {content}")

        transcript_file = discord.File(
            io.BytesIO("\n".join(lines).encode("utf-8")),
            filename=f"transcript-{interaction.channel.name}.txt",
        )

        log_channel = interaction.guild.get_channel(TRANSCRIPT_CHANNEL_ID)
        if log_channel:
            await log_channel.send(
                content=f"📄 Transcript for **{interaction.channel.name}** (closed by {interaction.user.mention})",
                file=transcript_file,
            )

        await interaction.channel.delete(reason=f"Ticket closed by {interaction.user}")


class CategorySelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="General Support", description="Questions and general help", emoji="💬"),
            discord.SelectOption(label="Billing", description="Payments and refunds", emoji="💳"),
            discord.SelectOption(label="Player Report", description="Report rule violations or bugs", emoji="🛡️"),
        ]
        super().__init__(
            placeholder="Select a ticket category...",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="ticket:category_select",
        )

    async def callback(self, interaction: discord.Interaction):
        chosen_category = self.values[0]
        await interaction.message.edit(view=self.view)
        await interaction.response.send_modal(TicketModal(chosen_category))


class TicketPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(CategorySelect())


# COG CLASS
class TicketCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(TicketPanelView())
        self.bot.add_view(TicketControlView())

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def setup_tickets(self, ctx: commands.Context):
        embed = discord.Embed(
            title="Support Tickets",
            description="Choose a category from the dropdown below to open a private ticket with our team.",
            color=discord.Color.green(),
        )
        await ctx.send(embed=embed, view=TicketPanelView())
        await ctx.message.delete()


async def setup(bot: commands.Bot):
    await bot.add_cog(TicketCog(bot))
