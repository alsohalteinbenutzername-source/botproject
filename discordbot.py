import asyncio
import html
from itertools import combinations
import logging
import os
import random
import re
from pathlib import Path
import time
from typing import Dict, List, Literal, Optional, Set, Tuple, TypedDict

import aiohttp
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv


load_dotenv(Path(__file__).resolve().with_name(".env"))

logger = logging.getLogger(__name__)

intents = discord.Intents.default()
intents.message_content = True

COLONY_DB_PATH = Path(__file__).resolve().with_name("tycoon.db")


class ColonyPlayer(TypedDict):
    user_id: int
    gold: int
    wood: int
    gold_mine: int
    lumber_mill: int
    last_collected: float


def get_rates(gold_mine_lvl: int, lumber_mill_lvl: int) -> Tuple[int, int]:
    return gold_mine_lvl * 100, lumber_mill_lvl * 80


def get_upgrade_costs(level: int) -> Tuple[int, int]:
    multiplier = 1.5 ** (level - 1)
    return int(150 * multiplier), int(100 * multiplier)


def calculate_pending(player: ColonyPlayer) -> Tuple[int, int, float]:
    elapsed_hours = min(max((time.time() - player["last_collected"]) / 3600, 0), 24)
    gold_rate, wood_rate = get_rates(player["gold_mine"], player["lumber_mill"])
    return int(gold_rate * elapsed_hours), int(wood_rate * elapsed_hours), elapsed_hours


def colony_player_from_row(row: aiosqlite.Row) -> ColonyPlayer:
    return {
        "user_id": row["user_id"],
        "gold": row["gold"],
        "wood": row["wood"],
        "gold_mine": row["gold_mine"],
        "lumber_mill": row["lumber_mill"],
        "last_collected": row["last_collected"],
    }


async def init_colony_db():
    async with aiosqlite.connect(COLONY_DB_PATH) as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS players (
                user_id INTEGER PRIMARY KEY,
                gold INTEGER NOT NULL DEFAULT 200,
                wood INTEGER NOT NULL DEFAULT 150,
                gold_mine INTEGER NOT NULL DEFAULT 1,
                lumber_mill INTEGER NOT NULL DEFAULT 1,
                last_collected REAL NOT NULL
            )
            """
        )
        await db.commit()


async def get_or_create_player(user_id: int) -> ColonyPlayer:
    async with aiosqlite.connect(COLONY_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(
            "INSERT OR IGNORE INTO players (user_id, last_collected) VALUES (?, ?)",
            (user_id, time.time()),
        )
        await db.commit()
        cursor = await db.execute("SELECT * FROM players WHERE user_id = ?", (user_id,))
        row = await cursor.fetchone()
        if row is None:
            raise RuntimeError(f"Could not load colony for user {user_id}.")
        return colony_player_from_row(row)


class BugReportModal(discord.ui.Modal, title="Submit a Bug Report"):
    bug_title = discord.ui.TextInput(
        label="Short Summary / Title",
        placeholder="e.g., Inventory crashes when opening page 2",
        max_length=100,
        required=True,
    )
    description = discord.ui.TextInput(
        label="What happened?",
        style=discord.TextStyle.paragraph,
        placeholder="Describe the bug in detail...",
        max_length=1000,
        required=True,
    )
    steps = discord.ui.TextInput(
        label="Steps to Reproduce (Optional)",
        style=discord.TextStyle.paragraph,
        placeholder="1. Go to...\n2. Click on...\n3. Error appears",
        max_length=1000,
        required=False,
    )

    def __init__(self, screenshot_url: Optional[str] = None):
        super().__init__()
        self.screenshot_url = screenshot_url

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        api_url = os.getenv("BUG_REPORT_API_URL")
        api_secret = os.getenv("API_SECRET_KEY")
        if not api_url or not api_secret:
            logger.error("Bug report API URL or API secret is not configured.")
            await interaction.followup.send(
                "Bug reports are temporarily unavailable because the server is not configured.",
                ephemeral=True,
            )
            return

        payload = {
            "reporter_id": str(interaction.user.id),
            "reporter_name": str(interaction.user),
            "title": self.bug_title.value,
            "description": self.description.value,
            "steps_to_reproduce": self.steps.value or "None provided",
            "guild_id": str(interaction.guild_id) if interaction.guild_id else "DM",
            "screenshot_url": self.screenshot_url,
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_secret}",
        }
        session = bot.http_session
        if session is None or session.closed:
            logger.error("Bug report HTTP session is not available.")
            await interaction.followup.send(
                "Bug reports are temporarily unavailable. Please try again later.",
                ephemeral=True,
            )
            return

        try:
            async with session.post(api_url, json=payload, headers=headers) as response:
                if response.status in (200, 201):
                    await interaction.followup.send(
                        "Bug report sent! Thank you for helping us improve.",
                        ephemeral=True,
                    )
                else:
                    logger.error("Bug report API returned HTTP %s.", response.status)
                    await interaction.followup.send(
                        f"Server error ({response.status}). Could not save bug report.",
                        ephemeral=True,
                    )
        except (aiohttp.ClientError, asyncio.TimeoutError):
            logger.exception("Could not reach the bug report API.")
            await interaction.followup.send(
                "Could not reach the website server.",
                ephemeral=True,
            )


class Bot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="!", intents=intents)
        self.http_session: Optional[aiohttp.ClientSession] = None

    async def setup_hook(self):
        await init_colony_db()
        self.http_session = aiohttp.ClientSession()
        await self.tree.sync()
        print("Slash commands work.")

    async def close(self):
        if self.http_session is not None and not self.http_session.closed:
            await self.http_session.close()
        await super().close()

    async def on_ready(self):
        print(f"Logged in as {self.user} (ID: {self.user.id})")
        await self.change_presence(
            activity=discord.Game(name="Testing /ping")
        )


class BaseView(discord.ui.View):
    def __init__(self, owner_id: int):
        super().__init__(timeout=120)
        self.owner_id = owner_id

    async def build_embed(self) -> discord.Embed:
        player = await get_or_create_player(self.owner_id)
        pending_gold, pending_wood, elapsed = calculate_pending(player)
        gold_rate, wood_rate = get_rates(player["gold_mine"], player["lumber_mill"])
        mine_gold_cost, mine_wood_cost = get_upgrade_costs(player["gold_mine"])
        mill_gold_cost, mill_wood_cost = get_upgrade_costs(player["lumber_mill"])

        embed = discord.Embed(title="🏰 Your Colony Overview", color=discord.Color.gold())
        embed.add_field(
            name="💰 Storage",
            value=f"**Gold:** `{player['gold']:,}`\n**Wood:** `{player['wood']:,}`",
            inline=True,
        )
        embed.add_field(
            name="⏳ Uncollected Offline",
            value=(
                f"**+{pending_gold:,}** Gold | **+{pending_wood:,}** Wood\n"
                f"*(Elapsed: {elapsed:.1f}h / 24h cap)*"
            ),
            inline=True,
        )
        embed.add_field(
            name=f"⛏️ Gold Mine (Lvl {player['gold_mine']})",
            value=(
                f"Produces: `{gold_rate:,} Gold/hr`\n"
                f"Upgrade Cost: `{mine_gold_cost:,} Gold, {mine_wood_cost:,} Wood`"
            ),
            inline=False,
        )
        embed.add_field(
            name=f"🪓 Lumber Mill (Lvl {player['lumber_mill']})",
            value=(
                f"Produces: `{wood_rate:,} Wood/hr`\n"
                f"Upgrade Cost: `{mill_gold_cost:,} Gold, {mill_wood_cost:,} Wood`"
            ),
            inline=False,
        )
        return embed

    async def check_owner(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Run `/base` to manage your own colony!", ephemeral=True
            )
            return False
        return True

    @discord.ui.button(
        label="Collect Resources",
        style=discord.ButtonStyle.success,
        emoji="📦",
    )
    async def collect(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self.check_owner(interaction):
            return

        async with aiosqlite.connect(COLONY_DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            await db.execute("BEGIN IMMEDIATE")
            cursor = await db.execute(
                "SELECT * FROM players WHERE user_id = ?", (self.owner_id,)
            )
            row = await cursor.fetchone()
            if row is None:
                await db.rollback()
                raise RuntimeError(f"Could not load colony for user {self.owner_id}.")

            player = colony_player_from_row(row)
            pending_gold, pending_wood, _ = calculate_pending(player)
            if pending_gold == 0 and pending_wood == 0:
                await db.rollback()
                await interaction.response.send_message(
                    "Nothing to collect yet! Wait a little longer.", ephemeral=True
                )
                return

            await db.execute(
                """
                UPDATE players
                SET gold = gold + ?, wood = wood + ?, last_collected = ?
                WHERE user_id = ?
                """,
                (pending_gold, pending_wood, time.time(), self.owner_id),
            )
            await db.commit()

        await interaction.response.edit_message(
            content=f"✅ Collected **+{pending_gold:,} Gold** and **+{pending_wood:,} Wood**!",
            embed=await self.build_embed(),
            view=self,
        )

    async def _upgrade(
        self,
        interaction: discord.Interaction,
        building_column: Literal["gold_mine", "lumber_mill"],
        building_name: str,
    ):
        if not await self.check_owner(interaction):
            return

        async with aiosqlite.connect(COLONY_DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            await db.execute("BEGIN IMMEDIATE")
            cursor = await db.execute(
                "SELECT * FROM players WHERE user_id = ?", (self.owner_id,)
            )
            row = await cursor.fetchone()
            if row is None:
                await db.rollback()
                raise RuntimeError(f"Could not load colony for user {self.owner_id}.")

            player = colony_player_from_row(row)
            gold_cost, wood_cost = get_upgrade_costs(player[building_column])
            if player["gold"] < gold_cost or player["wood"] < wood_cost:
                await db.rollback()
                await interaction.response.send_message(
                    f"❌ Not enough resources! Need `{gold_cost:,} Gold` and "
                    f"`{wood_cost:,} Wood`.",
                    ephemeral=True,
                )
                return

            await db.execute(
                f"""
                UPDATE players
                SET gold = gold - ?, wood = wood - ?, {building_column} = {building_column} + 1
                WHERE user_id = ?
                """,
                (gold_cost, wood_cost, self.owner_id),
            )
            await db.commit()

        await interaction.response.edit_message(
            content=f"🎉 Upgraded **{building_name}** to Level "
            f"{player[building_column] + 1}!",
            embed=await self.build_embed(),
            view=self,
        )

    @discord.ui.button(
        label="Upgrade Gold Mine",
        style=discord.ButtonStyle.primary,
        emoji="⛏️",
    )
    async def upgrade_mine(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await self._upgrade(interaction, "gold_mine", "Gold Mine")

    @discord.ui.button(
        label="Upgrade Lumber Mill",
        style=discord.ButtonStyle.primary,
        emoji="🪓",
    )
    async def upgrade_mill(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await self._upgrade(interaction, "lumber_mill", "Lumber Mill")


class TriviaView(discord.ui.View):
    def __init__(
        self,
        player: discord.User,
        question: str,
        category: str,
        choices: List[str],
        correct_answer: str,
        round_number: int,
        total_rounds: int,
    ):
        super().__init__(timeout=60)
        self.player = player
        self.question = question
        self.category = category
        self.correct_answer = correct_answer
        self.round_number = round_number
        self.total_rounds = total_rounds
        self.finished = False
        self.game_message: Optional[discord.Message] = None

        for choice in choices:
            button = discord.ui.Button(label=choice[:80], style=discord.ButtonStyle.primary)
            button.callback = self._make_choice_callback(choice)
            self.add_item(button)

    def make_embed(self, result: Optional[str] = None) -> discord.Embed:
        embed = discord.Embed(
            title=f"Trivia · Round {self.round_number}/{self.total_rounds}",
            description=self.question,
            color=discord.Color.blurple(),
        )
        embed.set_author(name=self.category)
        if result is not None:
            embed.add_field(name="Result", value=result, inline=False)
            if self.round_number < self.total_rounds:
                embed.set_footer(text="Next round in 5 seconds.")
        else:
            embed.set_footer(text="Choose an answer below.")
        return embed

    def _make_choice_callback(self, choice: str):
        async def callback(interaction: discord.Interaction):
            await self.answer(interaction, choice)

        return callback

    async def answer(self, interaction: discord.Interaction, choice: str):
        if interaction.user != self.player:
            await interaction.response.send_message(
                "Only the player who started this trivia game can answer.",
                ephemeral=True,
            )
            return
        if self.finished:
            await interaction.response.send_message(
                "This trivia question has already ended.", ephemeral=True
            )
            return

        self.finished = True
        for child in self.children:
            child.disabled = True
        self.stop()
        if interaction.message is not None:
            self.game_message = interaction.message

        result = (
            "Correct! 🎉"
            if choice == self.correct_answer
            else f"Not quite! The correct answer was **{self.correct_answer}**."
        )
        await interaction.response.edit_message(
            embed=self.make_embed(result),
            view=self,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        if self.round_number < self.total_rounds:
            await asyncio.sleep(5)
            await send_trivia_round(
                interaction,
                self.player,
                self.round_number + 1,
                self.total_rounds,
            )

    async def on_timeout(self):
        self.finished = True
        for child in self.children:
            child.disabled = True
        if self.game_message is not None:
            await self.game_message.edit(
                embed=self.make_embed(
                    f"Time's up! The correct answer was **{self.correct_answer}**."
                ),
                view=self,
                allowed_mentions=discord.AllowedMentions.none(),
            )


WORDLE_WORDS = (
    "about", "apple", "beach", "black", "brain", "bread", "bring", "brown",
    "chair", "charm", "chess", "cloud", "crown", "dance", "dream", "drink",
    "eagle", "earth", "flame", "floor", "fruit", "ghost", "grape", "green",
    "happy", "heart", "house", "light", "magic", "metal", "night", "ocean",
    "paint", "piano", "plant", "quick", "river", "robot", "smile", "stone",
    "storm", "table", "tiger", "train", "water", "whale", "world", "write",
    "youth",
)


class WordleGuessModal(discord.ui.Modal, title="Enter Your Guess"):
    guess = discord.ui.TextInput(
        label="Your five-letter word",
        placeholder="Enter a five-letter word",
        min_length=5,
        max_length=5,
        required=True,
    )

    def __init__(self, game: "WordleView", game_message: Optional[discord.Message]):
        super().__init__()
        self.game = game
        self.game_message = game_message

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user != self.game.player:
            await interaction.response.send_message(
                "Only the player who started this Wordle game can guess.",
                ephemeral=True,
            )
            return
        if self.game.finished:
            await interaction.response.send_message(
                "This Wordle game has already ended.", ephemeral=True
            )
            return

        guess = self.guess.value.strip().lower()
        if len(guess) != 5 or not guess.isascii() or not guess.isalpha():
            await interaction.response.send_message(
                "Please enter exactly five letters.", ephemeral=True
            )
            return

        pattern = self.game.add_guess(guess)
        solved = guess == self.game.answer
        out_of_guesses = len(self.game.guesses) == 6 and not solved
        if solved or out_of_guesses:
            self.game.finished = True
            self.game.end_reason = "solved" if solved else "lost"
            self.game.stop()
            for child in self.game.children:
                child.disabled = True

        if solved:
            status = "You got it! 🎉"
        elif out_of_guesses:
            status = f"No guesses left. The word was **{self.game.answer.upper()}**."
        else:
            status = f"{6 - len(self.game.guesses)} guesses remaining."

        await interaction.response.send_message(
            embed=discord.Embed(
                description=f"{guess.upper()} {pattern}\n{status}",
                color=discord.Color.green() if solved else discord.Color.blurple(),
            ),
            ephemeral=True,
        )
        if self.game_message is not None:
            await self.game_message.edit(embed=self.game.make_embed(), view=self.game)
        if solved or out_of_guesses:
            if self.game.round_number < self.game.total_rounds:
                await asyncio.sleep(5)
                await send_wordle_round(
                    interaction,
                    self.game.player,
                    self.game.round_number + 1,
                    self.game.total_rounds,
                )


class WordleView(discord.ui.View):
    def __init__(
        self,
        player: discord.User,
        answer: str,
        round_number: int,
        total_rounds: int,
    ):
        super().__init__(timeout=300)
        self.player = player
        self.answer = answer
        self.round_number = round_number
        self.total_rounds = total_rounds
        self.guesses: List[Tuple[str, str]] = []
        self.finished = False
        self.end_reason: Optional[str] = None
        self.game_message: Optional[discord.Message] = None

    def add_guess(self, guess: str) -> str:
        marks = ["⬛"] * len(self.answer)
        remaining = {}
        for index, letter in enumerate(self.answer):
            if guess[index] == letter:
                marks[index] = "🟩"
            else:
                remaining[letter] = remaining.get(letter, 0) + 1

        for index, letter in enumerate(guess):
            if marks[index] == "⬛" and remaining.get(letter, 0) > 0:
                marks[index] = "🟨"
                remaining[letter] -= 1

        pattern = "".join(marks)
        self.guesses.append((guess, pattern))
        return pattern

    def make_embed(self) -> discord.Embed:
        board = "\n".join(
            f"{guess.upper()} {pattern}" for guess, pattern in self.guesses
        )
        embed = discord.Embed(
            title=f"Wordle · Round {self.round_number}/{self.total_rounds}",
            description="Guess the five-letter word in six tries.",
            color=discord.Color.blurple(),
        )
        if board:
            embed.add_field(name="Guesses", value=board, inline=False)
        if self.end_reason == "solved":
            embed.color = discord.Color.green()
            embed.add_field(name="Result", value="Solved! 🎉", inline=False)
        elif self.end_reason in ("lost", "expired"):
            embed.color = discord.Color.red()
            end_message = (
                "Game expired."
                if self.end_reason == "expired"
                else "No guesses left."
            )
            embed.add_field(
                name="Result",
                value=f"{end_message} The word was **{self.answer.upper()}**.",
                inline=False,
            )
        elif len(self.guesses) < 6:
            embed.set_footer(text="Use the button below to enter your next guess.")
        if self.end_reason in ("solved", "lost") and self.round_number < self.total_rounds:
            embed.set_footer(text="Next round in 5 seconds.")
        return embed

    @discord.ui.button(label="Make a guess", style=discord.ButtonStyle.primary)
    async def make_guess(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        if interaction.user != self.player:
            await interaction.response.send_message(
                "Only the player who started this Wordle game can guess.",
                ephemeral=True,
            )
            return
        if self.finished:
            await interaction.response.send_message(
                "This Wordle game has already ended.", ephemeral=True
            )
            return

        self.game_message = interaction.message
        await interaction.response.send_modal(
            WordleGuessModal(self, interaction.message)
        )

    async def on_timeout(self):
        self.finished = True
        self.end_reason = "expired"
        for child in self.children:
            child.disabled = True
        if self.game_message is not None:
            await self.game_message.edit(embed=self.make_embed(), view=self)


class RPSView(discord.ui.View):
    def __init__(self, player: discord.User):
        super().__init__(timeout=30)
        self.player = player

    async def play(self, interaction: discord.Interaction, user_choice: str):
        if interaction.user != self.player:
            await interaction.response.send_message(
                "Start your own game with `/rps`!", ephemeral=True
            )
            return

        bot_choice = random.choice(["Rock", "Paper", "Scissors"])
        if user_choice == bot_choice:
            result = "It's a **Tie**!"
        elif (
            (user_choice == "Rock" and bot_choice == "Scissors")
            or (user_choice == "Paper" and bot_choice == "Rock")
            or (user_choice == "Scissors" and bot_choice == "Paper")
        ):
            result = "You **Win**! 🎉"
        else:
            result = "You **Lose**! 💀"

        for child in self.children:
            child.disabled = True

        await interaction.response.edit_message(
            content=f"You chose **{user_choice}** | Bot chose **{bot_choice}**\n{result}",
            view=self,
        )

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            await self.message.edit(view=self)

    @discord.ui.button(
        label="Rock", style=discord.ButtonStyle.secondary, emoji="🪨"
    )
    async def rock(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.play(interaction, "Rock")

    @discord.ui.button(
        label="Paper", style=discord.ButtonStyle.primary, emoji="📄"
    )
    async def paper(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.play(interaction, "Paper")

    @discord.ui.button(
        label="Scissors", style=discord.ButtonStyle.danger, emoji="✂️"
    )
    async def scissors(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.play(interaction, "Scissors")


class BlackjackView(discord.ui.View):
    suits = ("♠", "♥", "♦", "♣")
    ranks = (
        ("A", 11), ("2", 2), ("3", 3), ("4", 4), ("5", 5),
        ("6", 6), ("7", 7), ("8", 8), ("9", 9), ("10", 10),
        ("J", 10), ("Q", 10), ("K", 10),
    )
    total_hands = 10

    def __init__(self, player: discord.User):
        super().__init__(timeout=900)
        self.player = player
        self.hand_number = 1
        self.wins = 0
        self.losses = 0
        self.pushes = 0
        self.expired = False
        self.game_message: Optional[discord.Message] = None
        self._start_hand()

    @staticmethod
    def hand_value(hand: List[Tuple[str, str, int]]) -> int:
        total = sum(card[2] for card in hand)
        aces = sum(card[0] == "A" for card in hand)
        while total > 21 and aces:
            total -= 10
            aces -= 1
        return total

    def _draw(self) -> Tuple[str, str, int]:
        return self.deck.pop()

    def _start_hand(self):
        self.deck = [
            (rank, suit, value)
            for rank, value in self.ranks
            for suit in self.suits
        ]
        random.shuffle(self.deck)
        self.player_hand = [self._draw(), self._draw()]
        self.dealer_hand = [self._draw(), self._draw()]
        self.hand_complete = False
        self.hand_result = ""
        if self.hand_value(self.player_hand) == 21 or self.hand_value(self.dealer_hand) == 21:
            player_total = self.hand_value(self.player_hand)
            dealer_total = self.hand_value(self.dealer_hand)
            if player_total == dealer_total:
                self._finish_hand("push")
            elif player_total == 21:
                self._finish_hand("win")
            else:
                self._finish_hand("loss")
        else:
            self._set_controls()

    def _finish_hand(self, outcome: str):
        if self.hand_complete:
            return
        self.hand_complete = True
        if outcome == "win":
            self.wins += 1
            self.hand_result = "You win this hand!"
        elif outcome == "loss":
            self.losses += 1
            self.hand_result = "Dealer wins this hand."
        else:
            self.pushes += 1
            self.hand_result = "Push — this hand is a tie."
        self._set_controls()

    def _set_controls(self):
        for child in self.children:
            if child.custom_id == "blackjack_hit":
                child.disabled = self.hand_complete
            elif child.custom_id == "blackjack_stand":
                child.disabled = self.hand_complete
            elif child.custom_id == "blackjack_next":
                child.disabled = (
                    not self.hand_complete or self.hand_number >= self.total_hands
                )

    @staticmethod
    def _format_hand(hand: List[Tuple[str, str, int]]) -> str:
        return "  ".join(f"{rank}{suit}" for rank, suit, _ in hand)

    def make_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title=f"Blackjack · Hand {self.hand_number}/{self.total_hands}",
            color=discord.Color.gold(),
        )
        dealer_cards = (
            self._format_hand(self.dealer_hand)
            if self.hand_complete
            else f"{self._format_hand(self.dealer_hand[:1])}  🂠"
        )
        embed.add_field(
            name=f"Dealer · {self.hand_value(self.dealer_hand) if self.hand_complete else '?'}",
            value=dealer_cards,
            inline=False,
        )
        embed.add_field(
            name=f"You · {self.hand_value(self.player_hand)}",
            value=self._format_hand(self.player_hand),
            inline=False,
        )
        embed.add_field(
            name="Match score",
            value=f"Wins: **{self.wins}** · Losses: **{self.losses}** · Pushes: **{self.pushes}**",
            inline=False,
        )
        if self.expired:
            embed.set_footer(text="Match timed out. Start a new match to play again.")
        elif self.hand_complete:
            embed.add_field(name="Hand result", value=self.hand_result, inline=False)
            if self.hand_number == self.total_hands:
                if self.wins > self.losses:
                    summary = "You won the match! 🏆"
                    embed.color = discord.Color.green()
                elif self.wins < self.losses:
                    summary = "The dealer won the match."
                    embed.color = discord.Color.red()
                else:
                    summary = "The match is a draw."
                embed.set_footer(text=summary)
            else:
                embed.set_footer(text="Deal the next hand when you're ready.")
        else:
            embed.set_footer(text="Hit to draw a card, or stand to let the dealer play.")
        return embed

    @discord.ui.button(
        label="Hit", style=discord.ButtonStyle.primary, custom_id="blackjack_hit"
    )
    async def hit(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user != self.player:
            await interaction.response.send_message(
                "Only the player who started this match can play.", ephemeral=True
            )
            return
        if self.hand_complete:
            await interaction.response.send_message(
                "This hand is over.", ephemeral=True
            )
            return
        self.player_hand.append(self._draw())
        if self.hand_value(self.player_hand) > 21:
            self._finish_hand("loss")
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(
        label="Stand", style=discord.ButtonStyle.secondary, custom_id="blackjack_stand"
    )
    async def stand(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user != self.player:
            await interaction.response.send_message(
                "Only the player who started this match can play.", ephemeral=True
            )
            return
        if self.hand_complete:
            await interaction.response.send_message(
                "This hand is over.", ephemeral=True
            )
            return
        while self.hand_value(self.dealer_hand) < 17:
            self.dealer_hand.append(self._draw())
        player_total = self.hand_value(self.player_hand)
        dealer_total = self.hand_value(self.dealer_hand)
        if dealer_total > 21 or player_total > dealer_total:
            self._finish_hand("win")
        elif player_total < dealer_total:
            self._finish_hand("loss")
        else:
            self._finish_hand("push")
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(
        label="Next hand",
        style=discord.ButtonStyle.success,
        custom_id="blackjack_next",
        row=1,
        disabled=True,
    )
    async def next_hand(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        if interaction.user != self.player:
            await interaction.response.send_message(
                "Only the player who started this match can play.", ephemeral=True
            )
            return
        if not self.hand_complete or self.hand_number >= self.total_hands:
            await interaction.response.send_message(
                "There isn't another hand to deal.", ephemeral=True
            )
            return
        self.hand_number += 1
        self._start_hand()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    async def on_timeout(self):
        self.expired = True
        self.hand_complete = True
        for child in self.children:
            child.disabled = True
        if self.game_message is not None:
            await self.game_message.edit(embed=self.make_embed(), view=self)


class ConnectFourView(discord.ui.View):
    rows = 6
    columns = 7
    player_piece = 1
    bot_piece = 2
    center_order = (3, 2, 4, 1, 5, 0, 6)

    def __init__(
        self,
        player: discord.User,
        player_color: str = "red",
        difficulty: str = "medium",
    ):
        super().__init__(timeout=900)
        if player_color not in ("red", "yellow"):
            raise ValueError("player_color must be 'red' or 'yellow'")
        if difficulty not in ("easy", "medium", "hard"):
            raise ValueError("difficulty must be 'easy', 'medium', or 'hard'")
        self.player = player
        self.player_color = player_color
        self.difficulty = difficulty
        self.bot_color = "yellow" if player_color == "red" else "red"
        self.player_emoji = "🔴" if player_color == "red" else "🟡"
        self.bot_emoji = "🟡" if self.bot_color == "yellow" else "🔴"
        self.board = [[0 for _ in range(self.columns)] for _ in range(self.rows)]
        self.finished = False
        self.expired = False
        self.game_message: Optional[discord.Message] = None
        for column in range(self.columns):
            button = discord.ui.Button(
                label=str(column + 1),
                style=discord.ButtonStyle.secondary,
                row=column // 4,
                custom_id=f"connect_four_{column}",
            )
            button.callback = self._make_drop_callback(column)
            self.add_item(button)
        if self.bot_color == "red":
            self._bot_move()

    def _make_drop_callback(self, column: int):
        async def callback(interaction: discord.Interaction):
            await self.play_column(interaction, column)

        return callback

    @classmethod
    def _drop(cls, board: List[List[int]], column: int, piece: int) -> bool:
        for row in range(cls.rows - 1, -1, -1):
            if board[row][column] == 0:
                board[row][column] = piece
                return True
        return False

    @classmethod
    def _winner(cls, board: List[List[int]]) -> int:
        directions = ((0, 1), (1, 0), (1, 1), (1, -1))
        for row in range(cls.rows):
            for column in range(cls.columns):
                piece = board[row][column]
                if piece == 0:
                    continue
                for row_step, column_step in directions:
                    end_row = row + 3 * row_step
                    end_column = column + 3 * column_step
                    if not (0 <= end_row < cls.rows and 0 <= end_column < cls.columns):
                        continue
                    if all(
                        board[row + offset * row_step][column + offset * column_step]
                        == piece
                        for offset in range(1, 4)
                    ):
                        return piece
        return 0

    @classmethod
    def _evaluate(cls, board: List[List[int]]) -> int:
        score = sum(
            2 if board[row][3] == cls.bot_piece else
            -2 if board[row][3] == cls.player_piece else 0
            for row in range(cls.rows)
        )
        windows = []
        for row in range(cls.rows):
            for column in range(cls.columns - 3):
                windows.append([board[row][column + offset] for offset in range(4)])
        for row in range(cls.rows - 3):
            for column in range(cls.columns):
                windows.append([board[row + offset][column] for offset in range(4)])
        for row in range(cls.rows - 3):
            for column in range(cls.columns - 3):
                windows.append(
                    [board[row + offset][column + offset] for offset in range(4)]
                )
                windows.append(
                    [board[row + 3 - offset][column + offset] for offset in range(4)]
                )

        for window in windows:
            bot_count = window.count(cls.bot_piece)
            player_count = window.count(cls.player_piece)
            empty_count = window.count(0)
            if bot_count == 4:
                score += 100
            elif bot_count == 3 and empty_count == 1:
                score += 8
            elif bot_count == 2 and empty_count == 2:
                score += 3
            if player_count == 3 and empty_count == 1:
                score -= 10
            elif player_count == 2 and empty_count == 2:
                score -= 3
        return score

    @classmethod
    def _minimax(
        cls,
        board: List[List[int]],
        depth: int,
        alpha: int,
        beta: int,
        maximizing: bool,
    ) -> int:
        winner = cls._winner(board)
        if winner == cls.bot_piece:
            return 100000 + depth
        if winner == cls.player_piece:
            return -100000 - depth
        valid_columns = [
            column for column in cls.center_order if board[0][column] == 0
        ]
        if depth == 0 or not valid_columns:
            return cls._evaluate(board)

        if maximizing:
            value = -float("inf")
            for column in valid_columns:
                next_board = [row[:] for row in board]
                cls._drop(next_board, column, cls.bot_piece)
                value = max(
                    value,
                    cls._minimax(next_board, depth - 1, alpha, beta, False),
                )
                alpha = max(alpha, value)
                if alpha >= beta:
                    break
            return int(value)

        value = float("inf")
        for column in valid_columns:
            next_board = [row[:] for row in board]
            cls._drop(next_board, column, cls.player_piece)
            value = min(
                value,
                cls._minimax(next_board, depth - 1, alpha, beta, True),
            )
            beta = min(beta, value)
            if alpha >= beta:
                break
        return int(value)

    def _bot_move(self):
        valid_columns = [
            column for column in self.center_order if self.board[0][column] == 0
        ]
        if not valid_columns:
            return
        if self.difficulty == "easy":
            self._drop(self.board, random.choice(valid_columns), self.bot_piece)
            return

        search_depth = 2 if self.difficulty == "medium" else 4
        best_score = -float("inf")
        best_columns = []
        for column in valid_columns:
            next_board = [row[:] for row in self.board]
            self._drop(next_board, column, self.bot_piece)
            score = self._minimax(
                next_board,
                search_depth,
                -1000000,
                1000000,
                False,
            )
            if score > best_score:
                best_score = score
                best_columns = [column]
            elif score == best_score:
                best_columns.append(column)
        if best_columns:
            self._drop(self.board, random.choice(best_columns), self.bot_piece)

    def make_embed(self) -> discord.Embed:
        symbols = {
            0: "⚪",
            self.player_piece: self.player_emoji,
            self.bot_piece: self.bot_emoji,
        }
        board_text = "\n".join(
            "".join(symbols[cell] for cell in row) for row in self.board
        )
        embed = discord.Embed(
            title=f"Connect Four · {self.difficulty.title()}",
            description=f"```\n{board_text}\n```",
            color=discord.Color.blurple(),
        )
        if self.expired:
            embed.color = discord.Color.dark_grey()
            status = "Match timed out. Start a new game to play again."
        elif self.finished:
            winner = self._winner(self.board)
            if winner == self.player_piece:
                embed.color = discord.Color.green()
                status = "You connected four and won! 🏆"
            elif winner == self.bot_piece:
                embed.color = discord.Color.red()
                status = "The bot connected four."
            else:
                status = "The board is full — it's a draw."
        else:
            status = (
                f"You are {self.player_emoji} ({self.player_color.title()}); "
                f"the bot is {self.bot_emoji} ({self.bot_color.title()}). "
                "Choose a column."
            )
        embed.add_field(name="Match", value=status, inline=False)
        return embed

    async def play_column(self, interaction: discord.Interaction, column: int):
        if interaction.user != self.player:
            await interaction.response.send_message(
                "Only the player who started this match can play.", ephemeral=True
            )
            return
        if self.finished:
            await interaction.response.send_message(
                "This match is over.", ephemeral=True
            )
            return
        if not self._drop(self.board, column, self.player_piece):
            await interaction.response.send_message(
                "That column is full. Choose another one.", ephemeral=True
            )
            return
        if self._winner(self.board) == self.player_piece:
            self.finished = True
        elif all(self.board[0][col] != 0 for col in range(self.columns)):
            self.finished = True
        else:
            self._bot_move()
            if self._winner(self.board) == self.bot_piece or all(
                self.board[0][col] != 0 for col in range(self.columns)
            ):
                self.finished = True

        if self.finished:
            self.stop()
            for child in self.children:
                child.disabled = True
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    async def on_timeout(self):
        self.finished = True
        self.expired = True
        for child in self.children:
            child.disabled = True
        if self.game_message is not None:
            await self.game_message.edit(embed=self.make_embed(), view=self)


class BattleshipView(discord.ui.View):
    size = 5
    ship_lengths = (3, 2)

    def __init__(self, player: discord.User):
        super().__init__(timeout=900)
        self.player = player
        self.player_ships = self._place_ships()
        self.bot_ships = self._place_ships()
        self.player_attacks: Dict[Tuple[int, int], bool] = {}
        self.bot_attacks: Dict[Tuple[int, int], bool] = {}
        self.finished = False
        self.end_reason: Optional[str] = None
        self.game_message: Optional[discord.Message] = None

        for row in range(self.size):
            for column in range(self.size):
                position = (row, column)
                button = discord.ui.Button(
                    label=self._coordinate(position),
                    style=discord.ButtonStyle.secondary,
                    row=row,
                    custom_id=f"battleship_{row}_{column}",
                )
                button.callback = self._make_attack_callback(position)
                self.add_item(button)

    @classmethod
    def _place_ships(cls) -> Set[Tuple[int, int]]:
        occupied: Set[Tuple[int, int]] = set()
        for length in cls.ship_lengths:
            while True:
                row = random.randrange(cls.size)
                column = random.randrange(cls.size)
                horizontal = random.choice((True, False))
                cells = {
                    (row, column + offset) if horizontal else (row + offset, column)
                    for offset in range(length)
                }
                if all(
                    cell_row < cls.size and cell_column < cls.size
                    for cell_row, cell_column in cells
                ) and cells.isdisjoint(occupied):
                    occupied.update(cells)
                    break
        return occupied

    @staticmethod
    def _coordinate(position: Tuple[int, int]) -> str:
        row, column = position
        return f"{chr(ord('A') + row)}{column + 1}"

    def _make_attack_callback(self, position: Tuple[int, int]):
        async def callback(interaction: discord.Interaction):
            await self.attack(interaction, position)

        return callback

    def _render_grid(
        self,
        shots: Dict[Tuple[int, int], bool],
        ships: Optional[Set[Tuple[int, int]]] = None,
    ) -> str:
        lines = []
        for row in range(self.size):
            cells = []
            for column in range(self.size):
                position = (row, column)
                if position in shots:
                    cells.append("💥" if shots[position] else "🌊")
                elif ships is not None and position in ships:
                    cells.append("🚢")
                else:
                    cells.append("⬜")
            lines.append("".join(cells))
        return "\n".join(lines)

    def make_embed(self) -> discord.Embed:
        if self.end_reason == "win":
            title = "Fleet Battle · You win! 🏆"
            color = discord.Color.green()
        elif self.end_reason == "loss":
            title = "Fleet Battle · Bot wins"
            color = discord.Color.red()
        elif self.end_reason == "expired":
            title = "Fleet Battle · Match expired"
            color = discord.Color.dark_grey()
        else:
            title = "Fleet Battle"
            color = discord.Color.blurple()
        embed = discord.Embed(
            title=title,
            description="Choose a square on the enemy grid to fire.",
            color=color,
        )
        embed.add_field(
            name="Enemy waters · A–E / 1–5",
            value=self._render_grid(self.player_attacks),
        )
        embed.add_field(
            name="Your fleet",
            value=self._render_grid(self.bot_attacks, self.player_ships),
        )
        embed.add_field(
            name="Hits",
            value=(
                f"You: **{sum(self.player_attacks.values())}/{len(self.bot_ships)}**"
                f" · Bot: **{sum(self.bot_attacks.values())}/{len(self.player_ships)}**"
            ),
            inline=False,
        )
        if self.end_reason == "expired":
            embed.set_footer(text="Your fleet was not sunk, but the match timed out.")
        return embed

    def _refresh_buttons(self):
        for child in self.children:
            if not isinstance(child, discord.ui.Button) or not child.custom_id:
                continue
            _, row, column = child.custom_id.split("_")
            position = (int(row), int(column))
            if position in self.player_attacks:
                child.disabled = True
                child.emoji = "💥" if self.player_attacks[position] else "🌊"
                child.style = (
                    discord.ButtonStyle.danger
                    if self.player_attacks[position]
                    else discord.ButtonStyle.secondary
                )
            elif self.finished:
                child.disabled = True

    async def attack(
        self, interaction: discord.Interaction, position: Tuple[int, int]
    ):
        if interaction.user != self.player:
            await interaction.response.send_message(
                "Only the player who started this match can fire.", ephemeral=True
            )
            return
        if self.finished:
            await interaction.response.send_message(
                "This match is over.", ephemeral=True
            )
            return
        if position in self.player_attacks:
            await interaction.response.send_message(
                "You already fired at that square.", ephemeral=True
            )
            return

        self.player_attacks[position] = position in self.bot_ships
        if sum(self.player_attacks.values()) == len(self.bot_ships):
            self.finished = True
            self.end_reason = "win"
        else:
            available = [
                (row, column)
                for row in range(self.size)
                for column in range(self.size)
                if (row, column) not in self.bot_attacks
            ]
            bot_position = random.choice(available)
            self.bot_attacks[bot_position] = bot_position in self.player_ships
            if sum(self.bot_attacks.values()) == len(self.player_ships):
                self.finished = True
                self.end_reason = "loss"

        if self.finished:
            self.stop()
        self._refresh_buttons()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    async def on_timeout(self):
        self.finished = True
        self.end_reason = "expired"
        self._refresh_buttons()
        if self.game_message is not None:
            await self.game_message.edit(embed=self.make_embed(), view=self)


class MinesweeperGame:
    size = 5
    mine_count = 5
    think_times = {"easy": 0.5, "medium": 1.0, "hard": 1.5}

    def __init__(self, mines: Set[Tuple[int, int]], difficulty: str):
        if difficulty not in self.think_times:
            raise ValueError(f"Unknown Minesweeper difficulty: {difficulty}")
        if len(mines) != self.mine_count:
            raise ValueError(f"Exactly {self.mine_count} mines are required.")
        if any(
            not (0 <= row < self.size and 0 <= column < self.size)
            for row, column in mines
        ):
            raise ValueError("Mine locations must be within the board.")

        self.mines = set(mines)
        self.difficulty = difficulty
        self.coordinates = [
            (row, column)
            for row in range(self.size)
            for column in range(self.size)
        ]
        self.revealed: Dict[Tuple[int, int], int] = {}
        self.known_mines: Set[Tuple[int, int]] = set()
        self.moves = 0
        self.finished = False
        self.outcome: Optional[str] = None

    @property
    def think_time(self) -> float:
        return self.think_times[self.difficulty]

    @staticmethod
    def _neighbors(position: Tuple[int, int]) -> List[Tuple[int, int]]:
        row, column = position
        return [
            (neighbor_row, neighbor_column)
            for neighbor_row in range(max(0, row - 1), min(5, row + 2))
            for neighbor_column in range(max(0, column - 1), min(5, column + 2))
            if (neighbor_row, neighbor_column) != position
        ]

    def _unknown_cells(self) -> List[Tuple[int, int]]:
        return [
            position
            for position in self.coordinates
            if position not in self.revealed and position not in self.known_mines
        ]

    def _constraints(
        self,
    ) -> List[Tuple[Set[Tuple[int, int]], int]]:
        constraints = []
        for position, clue in self.revealed.items():
            neighbors = set(self._neighbors(position))
            unknown = neighbors - set(self.revealed) - self.known_mines
            mines_left = clue - len(neighbors & self.known_mines)
            if mines_left < 0 or mines_left > len(unknown):
                raise RuntimeError("The bot's mine deductions became inconsistent.")
            if unknown:
                constraints.append((unknown, mines_left))
        return constraints

    def _deduce_local_safes(self) -> Set[Tuple[int, int]]:
        safe_cells: Set[Tuple[int, int]] = set()
        changed = True
        while changed:
            changed = False
            for unknown, mines_left in self._constraints():
                if mines_left == 0:
                    safe_cells.update(unknown)
                elif mines_left == len(unknown):
                    new_mines = unknown - self.known_mines
                    if new_mines:
                        self.known_mines.update(new_mines)
                        changed = True
            safe_cells.difference_update(self.known_mines)
        return safe_cells

    def _choose_hard_move(
        self, unknown: List[Tuple[int, int]]
    ) -> Tuple[int, int]:
        mines_left = self.mine_count - len(self.known_mines)
        if mines_left < 0 or mines_left > len(unknown):
            raise RuntimeError("The bot's mine count became inconsistent.")
        constraints = self._constraints()
        if not constraints:
            return random.choice(unknown)

        mine_frequencies = {position: 0 for position in unknown}
        model_count = 0
        for model in combinations(unknown, mines_left):
            model_set = set(model)
            if all(
                len(cells & model_set) == clue
                for cells, clue in constraints
            ):
                model_count += 1
                for position in model:
                    mine_frequencies[position] += 1
        if model_count == 0:
            raise RuntimeError("The bot could not find a consistent mine layout.")

        certain_mines = {
            position
            for position, frequency in mine_frequencies.items()
            if frequency == model_count
        }
        self.known_mines.update(certain_mines)
        safe_cells = [
            position
            for position, frequency in mine_frequencies.items()
            if frequency == 0
        ]
        if safe_cells:
            return random.choice(safe_cells)

        lowest_risk = min(mine_frequencies.values())
        lowest_risk_cells = [
            position
            for position, frequency in mine_frequencies.items()
            if frequency == lowest_risk
        ]
        return random.choice(lowest_risk_cells)

    def choose_move(self) -> Tuple[int, int]:
        unknown = self._unknown_cells()
        if not unknown:
            raise RuntimeError("The bot has no unrevealed cells left.")
        if self.difficulty == "easy":
            return random.choice(unknown)

        safe_cells = self._deduce_local_safes()
        if safe_cells:
            return random.choice(list(safe_cells))
        unknown = self._unknown_cells()
        if not unknown:
            raise RuntimeError("The bot has no unrevealed cells left.")
        if self.difficulty == "medium":
            return random.choice(unknown)
        return self._choose_hard_move(unknown)

    def play_move(self, position: Tuple[int, int]):
        if position in self.revealed or position in self.known_mines:
            raise RuntimeError("The bot selected a cell that was already resolved.")
        self.moves += 1
        if position in self.mines:
            self.finished = True
            self.outcome = "player_win"
            return

        clue = sum(neighbor in self.mines for neighbor in self._neighbors(position))
        self.revealed[position] = clue
        if len(self.revealed) == self.size * self.size - self.mine_count:
            self.finished = True
            self.outcome = "bot_win"
            self.known_mines.update(self.mines)

    def make_embed(self) -> discord.Embed:
        grid = ["  1 2 3 4 5"]
        for row in range(self.size):
            cells = []
            for column in range(self.size):
                position = (row, column)
                if position in self.revealed:
                    clue = self.revealed[position]
                    cells.append(str(clue) if clue else "·")
                elif self.finished and position in self.mines:
                    cells.append("💣")
                elif position in self.known_mines:
                    cells.append("🚩")
                else:
                    cells.append("■")
            grid.append(f"{chr(ord('A') + row)} " + " ".join(cells))

        embed = discord.Embed(
            title=f"Minesweeper · Bot {self.difficulty.title()}",
            description=f"```\n{chr(10).join(grid)}\n```",
            color=discord.Color.blurple(),
        )
        embed.add_field(
            name="Progress",
            value=(
                f"Safe squares: **{len(self.revealed)}/"
                f"{self.size * self.size - self.mine_count}**"
                f" · Guesses: **{self.moves}**"
            ),
            inline=False,
        )
        if self.outcome == "bot_win":
            embed.color = discord.Color.green()
            embed.add_field(
                name="Result",
                value="The bot cleared every safe square! Better mine placement next time.",
                inline=False,
            )
        elif self.outcome == "player_win":
            embed.color = discord.Color.gold()
            embed.add_field(
                name="Result",
                value=f"The bot hit a mine after **{self.moves}** guesses. You win! 🏆",
                inline=False,
            )
        elif self.outcome == "error":
            embed.color = discord.Color.red()
            embed.add_field(
                name="Result",
                value="The bot could not continue because its clue deductions conflicted.",
                inline=False,
            )
        else:
            embed.set_footer(text="The bot is thinking about its next move…")
        return embed


class MinesweeperPlacementModal(discord.ui.Modal, title="Lay the Mines"):
    locations = discord.ui.TextInput(
        label="Choose five unique locations (A1–E5)",
        placeholder="A1, B2, C3, D4, E5",
        max_length=40,
        required=True,
    )

    def __init__(self, difficulty: str):
        super().__init__()
        self.difficulty = difficulty

    @staticmethod
    def parse_locations(value: str) -> Optional[Set[Tuple[int, int]]]:
        tokens = [
            token
            for token in re.split(r"[\s,;]+", value.strip().upper())
            if token
        ]
        if (
            len(tokens) != MinesweeperGame.mine_count
            or len(set(tokens)) != MinesweeperGame.mine_count
            or any(
                len(token) != 2
                or token[0] not in "ABCDE"
                or token[1] not in "12345"
                for token in tokens
            )
        ):
            return None
        return {
            (ord(token[0]) - ord("A"), int(token[1]) - 1)
            for token in tokens
        }

    async def on_submit(self, interaction: discord.Interaction):
        mines = self.parse_locations(self.locations.value)
        if mines is None:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="Invalid mine locations",
                    description=(
                        "Enter exactly five unique squares from A1 to E5, "
                        "separated by commas or spaces."
                    ),
                    color=discord.Color.red(),
                ),
                ephemeral=True,
            )
            return

        game = MinesweeperGame(mines, self.difficulty)
        await interaction.response.defer(ephemeral=True)
        message = await interaction.followup.send(
            embed=game.make_embed(),
            wait=True,
        )
        while not game.finished:
            await asyncio.sleep(game.think_time)
            try:
                position = game.choose_move()
                game.play_move(position)
            except RuntimeError:
                logger.exception("Minesweeper bot could not complete its turn.")
                game.finished = True
                game.outcome = "error"
            await message.edit(embed=game.make_embed())


class MinesweeperPlayerView(discord.ui.View):
    size = 5
    mine_counts = {"easy": 4, "medium": 5, "hard": 7}

    def __init__(self, player: discord.User, difficulty: str):
        super().__init__(timeout=300)
        if difficulty not in self.mine_counts:
            raise ValueError(f"Unknown Minesweeper difficulty: {difficulty}")
        self.player = player
        self.difficulty = difficulty
        self.mine_count = self.mine_counts[difficulty]
        self.mines = set(
            random.sample(
                [(row, column) for row in range(self.size) for column in range(self.size)],
                self.mine_count,
            )
        )
        self.revealed: Dict[Tuple[int, int], int] = {}
        self.finished = False
        self.outcome: Optional[str] = None
        self.game_message: Optional[discord.Message] = None

        for row in range(self.size):
            for column in range(self.size):
                position = (row, column)
                button = discord.ui.Button(
                    label=self._coordinate(position),
                    style=discord.ButtonStyle.secondary,
                    row=row,
                    custom_id=f"minesweeper_player_{row}_{column}",
                )
                button.callback = self._make_reveal_callback(position)
                self.add_item(button)

    @staticmethod
    def _coordinate(position: Tuple[int, int]) -> str:
        row, column = position
        return f"{chr(ord('A') + row)}{column + 1}"

    def _neighbors(self, position: Tuple[int, int]) -> List[Tuple[int, int]]:
        row, column = position
        return [
            (neighbor_row, neighbor_column)
            for neighbor_row in range(max(0, row - 1), min(self.size, row + 2))
            for neighbor_column in range(
                max(0, column - 1), min(self.size, column + 2)
            )
            if (neighbor_row, neighbor_column) != position
        ]

    def _make_reveal_callback(self, position: Tuple[int, int]):
        async def callback(interaction: discord.Interaction):
            await self.reveal(interaction, position)

        return callback

    def _reveal_safe_region(self, position: Tuple[int, int]):
        pending = [position]
        while pending:
            current = pending.pop()
            if current in self.revealed or current in self.mines:
                continue
            neighbors = self._neighbors(current)
            self.revealed[current] = sum(
                neighbor in self.mines for neighbor in neighbors
            )
            if self.revealed[current] == 0:
                pending.extend(
                    neighbor
                    for neighbor in neighbors
                    if neighbor not in self.revealed and neighbor not in self.mines
                )

    def _refresh_buttons(self):
        for child in self.children:
            if not isinstance(child, discord.ui.Button) or not child.custom_id:
                continue
            _, _, row, column = child.custom_id.split("_")
            position = (int(row), int(column))
            if position in self.revealed:
                clue = self.revealed[position]
                child.label = str(clue) if clue else "·"
                child.style = (
                    discord.ButtonStyle.primary
                    if clue
                    else discord.ButtonStyle.success
                )
                child.disabled = True
            elif self.finished:
                child.disabled = True
                if position in self.mines:
                    child.label = "💣"
                    child.style = discord.ButtonStyle.danger

    def make_embed(self) -> discord.Embed:
        grid = ["  1 2 3 4 5"]
        for row in range(self.size):
            cells = []
            for column in range(self.size):
                position = (row, column)
                if position in self.revealed:
                    clue = self.revealed[position]
                    cells.append(str(clue) if clue else "·")
                elif self.finished and position in self.mines:
                    cells.append("💣")
                else:
                    cells.append("■")
            grid.append(f"{chr(ord('A') + row)} " + " ".join(cells))

        embed = discord.Embed(
            title=f"Minesweeper · You Solve · {self.difficulty.title()}",
            description=f"```\n{chr(10).join(grid)}\n```",
            color=discord.Color.blurple(),
        )
        embed.add_field(
            name="Progress",
            value=f"Safe squares: **{len(self.revealed)}/{self.size * self.size - self.mine_count}**",
            inline=False,
        )
        if self.outcome == "player_win":
            embed.color = discord.Color.green()
            result = "You cleared the board! 🏆"
            embed.add_field(name="Result", value=result, inline=False)
        elif self.outcome == "bot_win":
            embed.color = discord.Color.red()
            result = "You hit a mine. The bot wins this round."
            embed.add_field(name="Result", value=result, inline=False)
        elif self.outcome == "timeout":
            embed.color = discord.Color.dark_grey()
            embed.add_field(
                name="Result",
                value="Time expired. Start a new game to try again.",
                inline=False,
            )
        else:
            embed.add_field(
                name="Challenge",
                value=f"The bot placed **{self.mine_count}** mines. Reveal every safe square.",
                inline=False,
            )
        return embed

    async def reveal(
        self, interaction: discord.Interaction, position: Tuple[int, int]
    ):
        if interaction.user != self.player:
            await interaction.response.send_message(
                "Only the player who started this game can reveal squares.",
                ephemeral=True,
            )
            return
        if self.finished:
            await interaction.response.send_message(
                "This game is over.", ephemeral=True
            )
            return
        if position in self.revealed:
            await interaction.response.send_message(
                "That square is already clear.", ephemeral=True
            )
            return

        if not self.revealed and position in self.mines:
            replacement = random.choice(
                [
                    (row, column)
                    for row in range(self.size)
                    for column in range(self.size)
                    if (row, column) != position and (row, column) not in self.mines
                ]
            )
            self.mines.remove(position)
            self.mines.add(replacement)

        if position in self.mines:
            self.finished = True
            self.outcome = "bot_win"
        else:
            self._reveal_safe_region(position)
            if len(self.revealed) == self.size * self.size - self.mine_count:
                self.finished = True
                self.outcome = "player_win"
        if self.finished:
            self.stop()
        self._refresh_buttons()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    async def on_timeout(self):
        self.finished = True
        self.outcome = "timeout"
        self._refresh_buttons()
        if self.game_message is not None:
            await self.game_message.edit(embed=self.make_embed(), view=self)


bot = Bot()


@bot.tree.command(name="blackjack", description="Play a 10-hand blackjack match")
async def blackjack(interaction: discord.Interaction):
    view = BlackjackView(interaction.user)
    await interaction.response.send_message(
        embed=view.make_embed(),
        view=view,
        ephemeral=True,
    )
    view.game_message = await interaction.original_response()


@bot.tree.command(name="connect4", description="Play Connect Four against the bot")
@app_commands.choices(
    color=[
        app_commands.Choice(name="Red", value="red"),
        app_commands.Choice(name="Yellow", value="yellow"),
    ]
)
@app_commands.describe(difficulty="Bot strength")
async def connect4(
    interaction: discord.Interaction,
    color: app_commands.Choice[str],
    difficulty: Literal["Easy", "Medium", "Hard"] = "Medium",
):
    view = ConnectFourView(
        interaction.user,
        player_color=color.value,
        difficulty=difficulty.lower(),
    )
    await interaction.response.send_message(
        embed=view.make_embed(),
        view=view,
        ephemeral=True,
    )
    view.game_message = await interaction.original_response()


@bot.tree.command(name="battleship", description="Play Battleship against the bot")
async def battleship(interaction: discord.Interaction):
    view = BattleshipView(interaction.user)
    await interaction.response.send_message(
        embed=view.make_embed(),
        view=view,
        ephemeral=True,
    )
    view.game_message = await interaction.original_response()


@bot.tree.command(name="minesweeper", description="Play a Minesweeper challenge")
@app_commands.choices(
    mode=[
        app_commands.Choice(
            name="You lay mines · Bot solves", value="player_places"
        ),
        app_commands.Choice(
            name="Bot lays mines · You solve", value="bot_places"
        ),
    ]
)
@app_commands.choices(
    difficulty=[
        app_commands.Choice(name="Easy", value="easy"),
        app_commands.Choice(name="Medium", value="medium"),
        app_commands.Choice(name="Hard", value="hard"),
    ]
)
@app_commands.describe(mode="Choose who places the mines", difficulty="Select the challenge level")
async def minesweeper(
    interaction: discord.Interaction,
    mode: app_commands.Choice[str],
    difficulty: app_commands.Choice[str],
):
    if mode.value == "player_places":
        await interaction.response.send_modal(
            MinesweeperPlacementModal(difficulty.value)
        )
        return

    view = MinesweeperPlayerView(interaction.user, difficulty.value)
    await interaction.response.send_message(
        embed=view.make_embed(),
        view=view,
        ephemeral=True,
    )
    view.game_message = await interaction.original_response()


async def post_round_embed(
    interaction: discord.Interaction,
    embed: discord.Embed,
    view: Optional[discord.ui.View] = None,
    use_followup: bool = False,
) -> Optional[discord.Message]:
    if use_followup:
        return await interaction.followup.send(
            embed=embed,
            view=view,
            wait=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    channel = interaction.channel
    if channel is None:
        logger.error("Cannot post the next game round because the channel is unavailable.")
        return None
    return await channel.send(
        embed=embed,
        view=view,
        allowed_mentions=discord.AllowedMentions.none(),
    )


async def send_trivia_round(
    interaction: discord.Interaction,
    player: discord.User,
    round_number: int,
    total_rounds: int,
    use_followup: bool = False,
):
    session = bot.http_session
    if session is None or session.closed:
        await post_round_embed(
            interaction,
            discord.Embed(
                title="Trivia unavailable",
                description="Please try again later.",
                color=discord.Color.red(),
            ),
            use_followup=use_followup,
        )
        return

    try:
        async with session.get(
            "https://opentdb.com/api.php",
            params={"amount": 1, "type": "multiple"},
        ) as response:
            response.raise_for_status()
            data = await response.json()
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        logger.exception("Could not retrieve a trivia question.")
        await post_round_embed(
            interaction,
            discord.Embed(
                title="Could not load trivia",
                description="Please try again later.",
                color=discord.Color.red(),
            ),
            use_followup=use_followup,
        )
        return

    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list) or not results or not isinstance(results[0], dict):
        logger.error("Trivia API returned no usable question.")
        await post_round_embed(
            interaction,
            discord.Embed(
                title="No trivia available",
                description="Please try again later.",
                color=discord.Color.red(),
            ),
            use_followup=use_followup,
        )
        return

    question_data = results[0]
    try:
        question = html.unescape(question_data["question"])
        correct_answer = html.unescape(question_data["correct_answer"])
        choices = [
            html.unescape(answer)
            for answer in question_data["incorrect_answers"]
        ]
        category = html.unescape(question_data["category"])
    except (KeyError, TypeError):
        logger.error("Trivia API returned an invalid question.")
        await post_round_embed(
            interaction,
            discord.Embed(
                title="No trivia available",
                description="Please try again later.",
                color=discord.Color.red(),
            ),
            use_followup=use_followup,
        )
        return

    if len(choices) != 3 or not all(
        isinstance(answer, str) for answer in [question, correct_answer, category] + choices
    ):
        logger.error("Trivia API returned invalid answer choices.")
        await post_round_embed(
            interaction,
            discord.Embed(
                title="No trivia available",
                description="Please try again later.",
                color=discord.Color.red(),
            ),
            use_followup=use_followup,
        )
        return

    choices.append(correct_answer)
    random.shuffle(choices)
    view = TriviaView(
        player=player,
        question=question,
        category=category,
        choices=choices,
        correct_answer=correct_answer,
        round_number=round_number,
        total_rounds=total_rounds,
    )
    view.game_message = await post_round_embed(
        interaction,
        view.make_embed(),
        view=view,
        use_followup=use_followup,
    )


async def send_wordle_round(
    interaction: discord.Interaction,
    player: discord.User,
    round_number: int,
    total_rounds: int,
    use_followup: bool = False,
):
    view = WordleView(
        player=player,
        answer=random.choice(WORDLE_WORDS),
        round_number=round_number,
        total_rounds=total_rounds,
    )
    view.game_message = await post_round_embed(
        interaction,
        view.make_embed(),
        view=view,
        use_followup=use_followup,
    )


@bot.tree.command(name="trivia", description="Answer random trivia questions")
@app_commands.describe(rounds="Number of trivia rounds to play (1–10)")
async def trivia(
    interaction: discord.Interaction,
    rounds: app_commands.Range[int, 1, 10] = 1,
):
    await interaction.response.defer()
    await send_trivia_round(
        interaction,
        interaction.user,
        round_number=1,
        total_rounds=rounds,
        use_followup=True,
    )


@bot.tree.command(name="wordle", description="Play a five-letter word game")
@app_commands.describe(rounds="Number of Wordle rounds to play (1–10)")
async def wordle(
    interaction: discord.Interaction,
    rounds: app_commands.Range[int, 1, 10] = 1,
):
    await interaction.response.defer()
    await send_wordle_round(
        interaction,
        interaction.user,
        round_number=1,
        total_rounds=rounds,
        use_followup=True,
    )


@bot.tree.command(name="rps", description="Play Rock, Paper, Scissors against the bot")
async def rps(interaction: discord.Interaction):
    await interaction.response.send_message(
        "Choose your move:", view=RPSView(player=interaction.user)
    )


@bot.tree.command(name="ping", description="Check the bot's latency")
async def ping(interaction: discord.Interaction):
    latency = round(bot.latency * 1000)
    await interaction.response.send_message(f"Pong! Latency: `{latency}ms`")


@bot.tree.command(name="base", description="View and manage your colony")
async def base(interaction: discord.Interaction):
    view = BaseView(owner_id=interaction.user.id)
    await interaction.response.send_message(embed=await view.build_embed(), view=view)


@bot.tree.command(name="leaderboard", description="View the richest colonies")
async def leaderboard(interaction: discord.Interaction):
    async with aiosqlite.connect(COLONY_DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT user_id, gold, gold_mine, lumber_mill
            FROM players
            ORDER BY gold DESC, user_id ASC
            LIMIT 10
            """
        )
        rows = await cursor.fetchall()

    if not rows:
        await interaction.response.send_message(
            "No colonies built yet! Run `/base` to start."
        )
        return

    lines = [
        f"**{rank}.** <@{user_id}> — `{gold:,} Gold` "
        f"*(Mine Lvl {gold_mine} | Mill Lvl {lumber_mill})*"
        for rank, (user_id, gold, gold_mine, lumber_mill) in enumerate(rows, start=1)
    ]
    embed = discord.Embed(
        title="🏆 Colony Leaderboard",
        description="\n".join(lines),
        color=discord.Color.purple(),
    )
    await interaction.response.send_message(
        embed=embed, allowed_mentions=discord.AllowedMentions.none()
    )


@bot.tree.command(name="submit_report", description="Submit a report")
async def submit_report(interaction: discord.Interaction):
    
    await interaction.response.send_message("Report submitted!")


@bot.tree.command(name="bugreport", description="Submit a bug report to the developers")
@app_commands.describe(screenshot="Optional screenshot or video of the bug")
async def bugreport(
    interaction: discord.Interaction,
    screenshot: Optional[discord.Attachment] = None,
):
    await interaction.response.send_modal(
        BugReportModal(screenshot_url=screenshot.url if screenshot else None)
    )


@bot.tree.command(name="minigame", description="Play a mini-game")
async def minigame(interaction: discord.Interaction):
    await interaction.response.send_message("Mini-game is under development!", ephemeral=True)


@bot.tree.command(name="schedule_print", description="Schedule a print job")
async def schedule_print(interaction: discord.Interaction):
    await interaction.response.send_message("This is a placeholder for the schedule_print command.", ephemeral=True)

@bot.tree.command(name="get_printer_status", description="Get the status of the printer")
async def get_printer_status(interaction: discord.Interaction):
    await interaction.response.send_message("This is a placeholder for the get_printer_status command.", ephemeral=True)



bot.run(os.environ["DISCORD_TOKEN"])