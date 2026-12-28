"""Resolve a typed hotel query to Google Travel properties with review pages."""

import re
import unicodedata
from urllib.parse import urlencode

from playwright.sync_api import Error as PlaywrightError, Page, TimeoutError as PlaywrightTimeoutError

from scr.crawler import run as crawler


class HotelSearchError(RuntimeError):
    """Google Travel could not provide a usable hotel search page."""


def _words(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", text.casefold())
    return re.findall(r"[^\W_]+", "".join(c for c in normalized if not unicodedata.combining(c)))


def _matches(query: str, text: str) -> bool:
    # An unrecognized query can return the user's local hotels by default.
    words = _words(text)
    terms = [term for term in _words(query) if term not in {"hotel", "hotels", "in", "the"}]
    return bool(terms) and all(any(word.startswith(term) for word in words) for term in terms)


def _search_url(query: str) -> str:
    return crawler.GOOGLE_TRAVEL + "?" + urlencode({"q": query, "hl": "en"})


def _properties(page: Page, query: str) -> list[dict[str, str]]:
    # A name search may open a single property's overview instead of a results list.
    direct = 'a[data-href^="/entity/"]:not([data-href="/entity/"])[aria-label^="Open "][target="_blank"]'
    selectors = f"{crawler.HOTEL_LINKS_SELECTOR}, .K4nuhf span, [aria-label^='hotel address is ']"
    ready = page.locator(selectors).or_(page.get_by_text("No results", exact=True))
    ready.first.wait_for(state="attached", timeout=8500)

    entry = page.locator(direct).first
    if entry.count() and page.get_by_role("tab", name="Reviews", exact=True).count():
        address = page.locator('[aria-label^="hotel address is "]').first
        if address.count():
            location = address.get_attribute("aria-label").removeprefix("hotel address is ")
        else:
            location = page.locator(".K4nuhf span").first.inner_text(timeout=2000)
        name = page.get_by_role("heading").first.inner_text(timeout=2000)
        cards = [{"name": name, "entity": entry.get_attribute("data-href")}]
    elif page.locator(crawler.HOTEL_LINKS_SELECTOR).count():
        heading = page.locator("h1").first.inner_text(timeout=2000)
        location = re.split(r"\s*\u00b7\s*", heading)[0]
        location = re.sub(r"^near\s+(?:\d+,\s*)?", "", location, flags=re.I)
        cards = crawler._hotel_card_attributes(page)
    else:
        return []

    properties = []
    for card in cards:
        name = card["name"].strip()
        entity = card["entity"] or ""
        if not name or not location.strip() or not re.fullmatch(r"/entity/[\w-]+", entity):
            continue
        if _matches(query, f"{name} {location}"):
            properties.append({
                "name": name,
                "location": location.strip(),
                "url": f"https://www.google.com/travel/hotels{entity}?hl=en",
            })
    return properties


def _completions(page: Page, query: str) -> list[str]:
    """Find possible completions for a partial name with no matching cards."""
    box = page.get_by_role("combobox", name=crawler.SEARCHBOX_NAME).first
    box.click(timeout=2500)
    page.keyboard.press("Control+A")
    page.keyboard.insert_text(query)
    options = page.locator('li[role="option"][data-suggestion]:visible')
    try:
        options.first.wait_for(timeout=1800)
    except PlaywrightTimeoutError:
        return []
    names = options.evaluate_all("items => items.map(item => item.dataset.suggestion)")
    return list(dict.fromkeys(
        name for name in names if name.casefold() != query.casefold() and _matches(query, name)
    ))[:3]


def search_hotels(query: str) -> list[dict[str, str]]:
    """Return up to eight distinct Google Travel properties matching a hotel or destination."""
    query = query.strip()
    if not _words(query):
        return []
    try:
        with crawler.google_travel_page() as page:
            page.goto(_search_url(query), wait_until="domcontentloaded", timeout=12000)
            matches = _properties(page, query)
            if not matches:
                # Search suggestions include free text. Only surface those that resolve
                # to a property on Google Travel, in the original suggestion order.
                pages = []
                for completion in _completions(page, query):
                    tab = page.context.browser.new_page(locale="en-AU")
                    tab.evaluate("url => location.assign(url)", _search_url(completion))
                    pages.append(tab)
                failures = 0
                for tab in pages:
                    try:
                        matches.extend(_properties(tab, query))
                    except PlaywrightTimeoutError:
                        failures += 1
                if pages and failures == len(pages):
                    raise HotelSearchError("Google Travel could not resolve the suggested hotels.")
    except PlaywrightError as error:
        raise HotelSearchError("Google Travel search is unavailable. Try again in a moment.") from error

    distinct = {}
    for hotel in matches:
        distinct.setdefault(hotel["url"], hotel)
    return list(distinct.values())[:8]
