"""Current NZ bestseller listings from LEGO's public, structured product lists."""
import asyncio
import json
import re
from datetime import UTC, datetime
from html.parser import HTMLParser

import aiohttp

SOURCE_URL = "https://www.lego.com/en-nz/categories/bestsellers"
CACHE_KEY = "lego:bestsellers:en-nz:v1"
_lock = asyncio.Lock()


class _ProductLists(HTMLParser):
    def __init__(self):
        super().__init__()
        self.capture = False
        self.chunks = []
        self.documents = []

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("type") == "application/ld+json":
            self.capture = True
            self.chunks = []

    def handle_data(self, data):
        if self.capture:
            self.chunks.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.capture:
            self.capture = False
            try:
                self.documents.append(json.loads("".join(self.chunks)))
            except ValueError:
                pass


def parse_products(html):
    """Use ItemList data only, excluding navigation/recommendation product links."""
    parser = _ProductLists()
    parser.feed(html)
    results, seen = [], set()
    for document in parser.documents:
        for listing in document if isinstance(document, list) else [document]:
            if not isinstance(listing, dict) or listing.get("@type") != "ItemList":
                continue
            for entry in listing.get("itemListElement", []):
                item = entry.get("item", {})
                sku = str(item.get("sku", ""))
                if not re.fullmatch(r"\d{4,7}", sku) or not item.get("name") or sku in seen:
                    continue
                seen.add(sku)
                pieces = item.get("pieceCount", {})
                pieces = pieces.get("value") if isinstance(pieces, dict) else pieces
                try:
                    pieces = int(pieces)
                except (TypeError, ValueError):
                    pieces = None
                image = item.get("image")
                if isinstance(image, list):
                    image = next(iter(image), None)
                results.append({"set_num": f"{sku}-1", "name": item["name"],
                                "pieces": pieces, "image_url": image if isinstance(image, str) else None})
    return results


async def fetch_products():
    results, seen = [], set()
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as session:
        for page in range(1, 4):
            url = SOURCE_URL if page == 1 else f"{SOURCE_URL}?page={page}"
            for attempt in range(2):
                try:
                    async with session.get(url, headers={"User-Agent": "BrickGen/1.0 (local bestseller listing)"}) as response:
                        response.raise_for_status()
                        products = parse_products(await response.text())
                    break
                except (aiohttp.ClientError, asyncio.TimeoutError):
                    if attempt:
                        raise
                    await asyncio.sleep(1)
            if not products:
                if page == 1:
                    raise ValueError("The source no longer provides a readable product list")
                break
            previous_count = len(results)
            for product in products:
                if product["set_num"] not in seen:
                    seen.add(product["set_num"])
                    results.append(product)
            if len(results) >= 50 or len(results) == previous_count:
                break
    return results[:50]


async def load_bestsellers(cache, refresh=False):
    async with _lock:
        cached = cache.get(CACHE_KEY)
        age = float("inf")
        if cached:
            try:
                age = (datetime.now(UTC) - datetime.fromisoformat(cached["updated_at"])).total_seconds()
            except (KeyError, ValueError, TypeError):
                cached = None
        if cached and age < (60 if refresh else 86400):
            return {**cached, "stale": False}
        try:
            results = await fetch_products()
            if not results:
                raise ValueError("No bestseller sets returned")
            data = {"results": results, "count": len(results), "source_url": SOURCE_URL,
                    "region": "New Zealand", "updated_at": datetime.now(UTC).isoformat()}
            cache.set(CACHE_KEY, data)
            return {**data, "stale": False}
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            if cached:
                return {**cached, "stale": True,
                        "warning": "Could not update the bestseller list. Showing the last saved list."}
            raise ValueError("Could not load LEGO's NZ bestsellers. Try again later; normal search still works.") from None
