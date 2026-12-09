import asyncio
import logging
import os
from typing import Any, Optional
from urllib.parse import urlsplit

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands


logger = logging.getLogger(__name__)

KWERY_API_BASE_URL = "https://api.kwery.co"
KWERY_REQUEST_TIMEOUT_SECONDS = 70
KWERY_JOB_TIMEOUT_SECONDS = 240
KWERY_POLL_INTERVAL_SECONDS = 3
MAX_SALES_RESULTS = 6

COUNTRY_CURRENCIES = {
    "de": "EUR",
    "at": "EUR",
    "ch": "CHF",
    "uk": "GBP",
    "us": "USD",
}

CATEGORY_SEARCH_TERMS = {
    "printers": "3D printer",
    "filament": "3D printer filament",
    "parts": "3D printer parts",
    "accessories": "3D printing accessories",
}


class KweryAPIError(Exception):
    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


async def _request_json(
    session: aiohttp.ClientSession,
    method: str,
    url: str,
    api_key: str,
    payload: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    timeout = aiohttp.ClientTimeout(total=KWERY_REQUEST_TIMEOUT_SECONDS)
    async with session.request(
        method, url, headers=headers, json=payload, timeout=timeout
    ) as response:
        if response.status >= 400:
            if response.status == 401:
                message = "Kwery rejected the API key. Check KWERY_API_KEY."
            elif response.status == 402:
                message = "The Kwery account has run out of API credits."
            elif response.status == 403:
                message = "The Kwery account is not allowed to search that marketplace."
            elif response.status >= 500:
                message = "Kwery is temporarily unavailable."
            else:
                message = f"Kwery returned HTTP {response.status}."
            raise KweryAPIError(message, response.status)

        try:
            data = await response.json(content_type=None)
        except (aiohttp.ClientError, ValueError) as error:
            raise KweryAPIError("Kwery returned an invalid response.") from error

    if not isinstance(data, dict):
        raise KweryAPIError("Kwery returned an invalid response.")
    if data.get("error"):
        detail = data.get("message")
        message = str(detail)[:300] if detail else "Kwery rejected the search request."
        raise KweryAPIError(message)
    return data


async def _fetch_sales(
    session: aiohttp.ClientSession,
    api_key: str,
    country: str,
    search_term: str,
) -> list[dict[str, Any]]:
    job_url = f"{KWERY_API_BASE_URL}/job"
    payload = {
        "source": "google",
        "country": country,
        "key": "term",
        "topic": "search",
        "values": [search_term],
        "max_age": 1200,
        "wait": 60,
    }
    data = await _request_json(session, "POST", job_url, api_key, payload)
    results = data.get("results")
    if isinstance(results, list):
        return [item for item in results if isinstance(item, dict)]

    job = data.get("job")
    if not isinstance(job, dict):
        raise KweryAPIError("Kwery did not return a job or search results.")
    job_id = job.get("_id")
    if not isinstance(job_id, str) or not job_id:
        raise KweryAPIError("Kwery returned a job without an ID.")
    if job.get("status") == "failed":
        raise KweryAPIError("Kwery could not complete the search.")

    deadline = asyncio.get_running_loop().time() + KWERY_JOB_TIMEOUT_SECONDS
    while job.get("status") not in {"finished", "failed"}:
        if asyncio.get_running_loop().time() >= deadline:
            raise KweryAPIError("Kwery search timed out. Please try again.")
        await asyncio.sleep(KWERY_POLL_INTERVAL_SECONDS)
        status_data = await _request_json(
            session, "GET", f"{job_url}/{job_id}", api_key
        )
        job = status_data.get("job")
        if not isinstance(job, dict):
            raise KweryAPIError("Kwery returned an invalid job status.")

    if job.get("status") != "finished":
        raise KweryAPIError("Kwery could not complete the search.")

    result_data = await _request_json(
        session, "GET", f"{job_url}/{job_id}/download", api_key
    )
    results = result_data.get("results")
    if not isinstance(results, list):
        raise KweryAPIError("Kwery returned no usable search results.")
    return [item for item in results if isinstance(item, dict)]


def _number(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _is_sale(card: dict[str, Any], price: float) -> bool:
    old_price = _number(card.get("old_price"))
    return (
        card.get("on_sale") is True
        or bool(card.get("promo_text"))
        or (old_price is not None and old_price > price)
    )


def _sale_cards(
    results: list[dict[str, Any]], min_price: float, max_price: float
) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    for result in results:
        if result.get("success") is False:
            continue
        content = result.get("content")
        if not isinstance(content, dict):
            continue
        offers = content.get("offers")
        if not isinstance(offers, list):
            continue
        for item in offers:
            if not isinstance(item, dict):
                continue
            price = _number(item.get("price"))
            if (
                price is not None
                and min_price <= price <= max_price
                and _is_sale(item, price)
            ):
                cards.append(item)
    cards.sort(key=lambda card: _number(card.get("price")) or 0)
    return cards


def _safe_url(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return value


def _format_price(value: float, currency: str) -> str:
    return f"{value:,.2f} {currency}"


class ShoppingAPICog(commands.Cog, name="Shopping API"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._search_semaphore = asyncio.Semaphore(2)

    @app_commands.command(
        name="sales",
        description="Find discounted 3D printers, filament, parts, and accessories",
    )
    @app_commands.describe(
        category="Product category to search",
        min_price="Minimum current price",
        max_price="Maximum current price",
        country="Google Shopping market",
        search="Optional brand, model, or product keywords",
    )
    @app_commands.choices(
        category=[
            app_commands.Choice(name="3D printers", value="printers"),
            app_commands.Choice(name="Filament", value="filament"),
            app_commands.Choice(name="Printer parts", value="parts"),
            app_commands.Choice(name="Accessories", value="accessories"),
        ],
        country=[
            app_commands.Choice(name="Germany", value="de"),
            app_commands.Choice(name="Austria", value="at"),
            app_commands.Choice(name="Switzerland", value="ch"),
            app_commands.Choice(name="United Kingdom", value="uk"),
            app_commands.Choice(name="United States", value="us"),
        ],
    )
    @app_commands.checks.cooldown(
        1, 30.0, key=lambda interaction: interaction.user.id
    )
    async def sales(
        self,
        interaction: discord.Interaction,
        category: app_commands.Choice[str],
        min_price: app_commands.Range[float, 0, 50000],
        max_price: app_commands.Range[float, 0, 50000],
        country: app_commands.Choice[str],
        search: Optional[str] = None,
    ) -> None:
        if min_price > max_price:
            await interaction.response.send_message(
                "Minimum price must be less than or equal to maximum price.",
                ephemeral=True,
            )
            return

        api_key = os.getenv("KWERY_API_KEY")
        if not api_key:
            logger.error("KWERY_API_KEY is not configured.")
            await interaction.response.send_message(
                "Sales search is unavailable because the Kwery API key is not configured.",
                ephemeral=True,
            )
            return

        session = getattr(self.bot, "http_session", None)
        if session is None or session.closed:
            logger.error("Kwery HTTP session is not available.")
            await interaction.response.send_message(
                "Sales search is temporarily unavailable. Please try again later.",
                ephemeral=True,
            )
            return

        query = search.strip() if search else ""
        if len(query) > 80:
            await interaction.response.send_message(
                "Search text must be 80 characters or fewer.", ephemeral=True
            )
            return

        category_term = CATEGORY_SEARCH_TERMS[category.value]
        search_term = " ".join(
            part for part in (category_term, query, "sale") if part
        )
        await interaction.response.defer(ephemeral=True, thinking=True)

        try:
            async with self._search_semaphore:
                results = await _fetch_sales(
                    session, api_key, country.value, search_term
                )
        except KweryAPIError as error:
            logger.warning("Kwery sales search failed: %s", error)
            await interaction.followup.send(
                f"Kwery search failed: {error}", ephemeral=True
            )
            return
        except (aiohttp.ClientError, asyncio.TimeoutError):
            logger.exception("Could not reach the Kwery API.")
            await interaction.followup.send(
                "Could not reach Kwery. Please try again later.", ephemeral=True
            )
            return

        cards = _sale_cards(results, min_price, max_price)
        currency = COUNTRY_CURRENCIES.get(country.value, "currency")
        embed = discord.Embed(
            title=f"3D printing sales: {category.name}",
            description=(
                f"Search: `{search_term}`\n"
                f"Price: {min_price:,.2f}–{max_price:,.2f} {currency}"
            ),
            color=discord.Color.green(),
        )

        if not cards:
            embed.description += (
                "\nNo discounted results in that price range were returned. "
                "Try a wider range or different search terms."
            )
        else:
            for card in cards[:MAX_SALES_RESULTS]:
                name = str(card.get("name") or "Unnamed product")[:240]
                price = _number(card.get("price"))
                if price is None:
                    continue
                card_currency = str(card.get("currency") or currency)[:8]
                old_price = _number(card.get("old_price"))
                details = [f"**Now:** {_format_price(price, card_currency)}"]
                if old_price is not None and old_price > price:
                    discount = round((old_price - price) / old_price * 100)
                    details.append(
                        f"~~{_format_price(old_price, card_currency)}~~ "
                        f"({discount}% off)"
                    )
                seller = card.get("seller") or card.get("seller_name")
                if isinstance(seller, str) and seller:
                    details.append(f"Seller: {seller[:100]}")
                promo = card.get("promo_text")
                if isinstance(promo, str) and promo:
                    details.append(promo[:120])
                product_url = _safe_url(card.get("url"))
                if product_url:
                    details.append(f"[View offer]({product_url})")
                embed.add_field(name=name, value="\n".join(details)[:1024], inline=False)

        embed.set_footer(
            text=f"Kwery Google Shopping · {country.name} · results may change"
        )
        await interaction.followup.send(
            embed=embed,
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def cog_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ) -> None:
        if isinstance(error, app_commands.CommandOnCooldown):
            message = (
                f"Please wait {error.retry_after:.1f} seconds before searching sales again."
            )
        else:
            logger.error(
                "Unhandled shopping API command error.",
                exc_info=(type(error), error, error.__traceback__),
            )
            message = "The sales command failed unexpectedly. Please try again later."

        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ShoppingAPICog(bot))
