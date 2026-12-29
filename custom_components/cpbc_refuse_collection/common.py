"""Fetch and parse Castle Point 'My Street' refuse data."""

from __future__ import annotations

import calendar
import logging
import re
from datetime import datetime

from aiohttp import ClientSession
from bs4 import BeautifulSoup

_LOGGER = logging.getLogger(__name__)

BASE_URL = "https://apps.castlepoint.gov.uk/cpapps/index.cfm"
DETAILS_URL = BASE_URL + "?fa=myStreet.displayDetails&roadID={road_id}"
SEARCH_URL = BASE_URL + "?fa=mystreet.search&l={letter}"

# Site CSS class -> value the Lovelace card uses for the week note and bin image.
# Recycling days are still marked pink on the council calendar. Blue paper/card
# sacks are collected on that same day. Textile Wednesdays are a separate
# bookable service and are left off the weekly collection calendar.
COLLECTION_CLASSES = {
    "pink": "recycling",
    "normal": "black",
}

SUMMARIES = {
    "recycling": "Recycling",
    "black": "Black",
}

_MONTH_YEAR = re.compile(
    r"(January|February|March|April|May|June|July|August|September|"
    r"October|November|December)\s+(\d{4})"
)
_ROAD_ID = re.compile(r"roadID=(\d+)")
_HEADERS = {"User-Agent": "cpbc-refuse-collection-homeassistant"}


async def fetch_road_names_and_ids(session: ClientSession | None = None):
    """Return (road name, road id) for every street on the A–Z index."""
    if session is None:
        async with ClientSession(headers=_HEADERS) as owned:
            return await _fetch_road_names_and_ids(owned)
    return await _fetch_road_names_and_ids(session)


async def _fetch_road_names_and_ids(session: ClientSession):
    roads = []
    seen = set()
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        async with session.get(SEARCH_URL.format(letter=letter)) as response:
            if response.status != 200:
                _LOGGER.warning(
                    "Street index %s returned HTTP %s", letter, response.status
                )
                continue
            html = await response.text()
        soup = BeautifulSoup(html, "html.parser")
        for link in soup.select("a[href*='roadID=']"):
            match = _ROAD_ID.search(link.get("href", ""))
            if not match:
                continue
            road_id = match.group(1)
            if road_id in seen:
                continue
            seen.add(road_id)
            name = " ".join(link.get_text().split())
            if name:
                roads.append((name, road_id))
    roads.sort(key=lambda item: item[0].upper())
    return roads


async def fetch_collection_events(road_id: str, session: ClientSession | None = None):
    """Download one street page and return collection events."""
    url = DETAILS_URL.format(road_id=road_id)
    if session is None:
        async with ClientSession(headers=_HEADERS) as owned:
            html = await _get_text(owned, url)
    else:
        html = await _get_text(session, url)
    return parse_collection_events(html)


async def _get_text(session: ClientSession, url: str) -> str:
    async with session.get(url) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status} for {url}")
        return await response.text()


def parse_collection_events(html: str) -> list[dict]:
    """Parse the weekly recycling and black-sack collection days.

    Recycling days are marked with the site CSS class pink. Blue sacks for
    paper and card are collected on those same days. Each event runs
    00:00–23:59 on the collection day. The redesigned page shows the current
    month and the following month.
    """
    soup = BeautifulSoup(html, "html.parser")
    anchor_month, anchor_year = _anchor_month_year(soup)
    events = []

    for table in soup.select("table.calendar"):
        header = table.find("th", attrs={"colspan": "7"})
        if header is None:
            continue
        month_name = header.get_text(strip=True)
        if month_name not in calendar.month_name:
            continue
        month = list(calendar.month_name).index(month_name)
        year = anchor_year + (1 if month < anchor_month else 0)

        for cell in table.find_all("td"):
            day_text = cell.get_text(strip=True)
            if not day_text.isdigit():
                continue
            classes = cell.get("class") or []
            kinds = []
            for css_class in classes:
                kind = COLLECTION_CLASSES.get(css_class)
                if kind and kind not in kinds:
                    kinds.append(kind)
            if not kinds:
                continue
            day = int(day_text)
            date_str = f"{year:04d}-{month:02d}-{day:02d}"
            for kind in kinds:
                events.append(
                    {
                        "summary": SUMMARIES[kind],
                        "description": kind,
                        "start": f"{date_str}T00:00:00",
                        "end": f"{date_str}T23:59:00",
                    }
                )

    events.sort(key=lambda event: (event["start"], event["description"]))
    return events


def _anchor_month_year(soup: BeautifulSoup) -> tuple[int, int]:
    heading = soup.find("h1")
    text = heading.get_text(" ", strip=True) if heading else ""
    match = _MONTH_YEAR.search(text)
    if match:
        return list(calendar.month_name).index(match.group(1)), int(match.group(2))
    today = datetime.now()
    return today.month, today.year
