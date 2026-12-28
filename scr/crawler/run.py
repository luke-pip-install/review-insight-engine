"""Shared Playwright crawler for Google Travel hotel listings and reviews."""

import argparse
import csv
import json
import re
import sys
from contextlib import contextmanager
from itertools import count
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode, urljoin, urlsplit

from playwright.sync_api import Locator, Page, TimeoutError as PlaywrightTimeoutError, sync_playwright


CROWN_HOTEL_URL = (
    "https://www.google.com/travel/hotels/entity/ChkI5L3w2vHg_spZGg0vZy8xMXFqNTBmMmN3EAE"
    "?q=barangaroo&ts=CAEqBwoFOgNBVUQ&ictx=3&qs=CAAgACgA&ap=MAA&ei=JtUwa4HxIa26_PcP_7vTqAk"
    "&sa=X&ved=2ahUKEwiBnK6DnvOYAxUtHf8IHf_dFJUQyvcEegQIAxA6"
)
REVIEW_PANEL_SELECTOR = 'div[jsname="Pa5DKe"]:visible'
REVIEW_CARD_SELECTOR = "div.Svr5cf.bKhjM"
EXTERNAL_REVIEW_LABEL = re.compile(r"^Read\s+(?:more|(?:the\s+)?full\s+review)\s+on\s+", re.I)
GOOGLE_TRAVEL = "https://www.google.com/travel/search"
SEARCHBOX_NAME = "Search for places, hotels and more"
HOTEL_LINKS_SELECTOR = "a.PVOOXe[href]"
REVIEW_BODY_SELECTOR = ".K7oBsc:visible"


@contextmanager
def google_travel_page(*, headless: bool = True):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=headless)
        try:
            yield browser.new_page(locale="en-AU")
        finally:
            browser.close()


def _hotel_card_attributes(page: Page) -> list[dict[str, str]]:
    cards = page.locator(HOTEL_LINKS_SELECTOR)
    cards.first.wait_for(state="attached", timeout=15_000)
    return cards.evaluate_all("""links => links.map(link => ({
        name: link.getAttribute('aria-label')?.trim()
            || link.getAttribute('title')?.trim() || link.innerText.trim(),
        href: link.getAttribute('href').trim(),
        entity: link.getAttribute('data-href')?.trim() || '',
    }))""")


def collect_hotels_from_results(page: Page, limit: int | None = None) -> list[dict[str, str]]:
    """Read hotel names and absolute URLs from the search result cards."""
    hotels = []
    seen_urls = set()
    seen_entities = set()
    for card in _hotel_card_attributes(page):
        if not card["name"] or not card["href"]:
            continue
        url = urljoin(page.url, card["href"])
        if urlsplit(url).scheme not in {"http", "https"}:
            continue
        entity = card["entity"]
        if url in seen_urls or (entity and entity in seen_entities):
            continue
        hotels.append({"name": card["name"], "url": url})
        seen_urls.add(url)
        if entity:
            seen_entities.add(entity)
    return hotels[:limit]


def collect_hotel_urls_from_results(page: Page, limit: int | None = 30) -> list[str]:
    urls = dict.fromkeys(
        urljoin(page.url, card["href"])
        for card in _hotel_card_attributes(page)
        if card["href"]
    )
    return list(urls)[:limit]


def search_hotels(page: Page, query: str, *, limit: int | None = None) -> list[dict[str, str]]:
    search_params = urlencode({"q": query.strip()})
    page.goto(f"{GOOGLE_TRAVEL}?{search_params}", wait_until="domcontentloaded")
    return collect_hotels_from_results(page, limit)


def collect_hotel_name(page: Page, url: str) -> str | None:
    page.goto(url, wait_until="domcontentloaded")
    heading = page.get_by_role("heading").first
    try:
        heading.wait_for(state="visible", timeout=10_000)
    except PlaywrightTimeoutError:
        return None
    return heading.inner_text().strip()


def open_reviews_on_hotel_page(page: Page, hotel_url: str) -> bool:
    """Open the Reviews tab and wait for its first batch."""
    page.goto(hotel_url, wait_until="domcontentloaded")
    reviews_tab = page.get_by_role("tab", name="Reviews", exact=True)
    try:
        reviews_tab.wait_for(state="visible", timeout=15_000)
        if reviews_tab.get_attribute("aria-selected") != "true":
            reviews_tab.click(timeout=15_000)

        panel = page.locator(REVIEW_PANEL_SELECTOR).first
        panel.wait_for(state="visible", timeout=15_000)
        panel.locator(REVIEW_CARD_SELECTOR).first.wait_for(state="attached", timeout=15_000)
    except PlaywrightTimeoutError:
        return False
    print(f"Opened the Reviews tab on {page.title()}.", file=sys.stderr)
    return True


def get_scroll_height(page: Page) -> int:
    return page.evaluate("() => document.scrollingElement.scrollHeight")


def scroll_up_tiny(page: Page, px=200, pause_ms=150):
    page.evaluate("distance => window.scrollBy(0, distance)", -abs(px))
    page.wait_for_timeout(pause_ms)


def scroll_down_step(page: Page, px=1000, pause_ms=500):
    page.evaluate("distance => window.scrollBy(0, distance)", abs(px))
    page.wait_for_timeout(pause_ms)


def scroll_until_end(
    page: Page,
    step_px=1000,
    pause_ms=200,
    rescue_up_px=200,
    max_no_growth=3,
    end_selector: str | None = None,
    max_steps: int | None = None,
    *,
    max_reviews: int | None = None,
):
    """Load batches until the list stops growing or the requested sample is loaded."""
    page.wait_for_selector("body")
    cards = page.locator(REVIEW_PANEL_SELECTOR).locator(REVIEW_CARD_SELECTOR)
    no_growth = 0
    last_position = page.evaluate("window.scrollY")
    last_height = get_scroll_height(page)
    last_card_count = cards.count()

    steps = count() if max_steps is None else range(max_steps)
    for _ in steps:
        if end_selector and page.locator(end_selector).first.is_visible():
            break
        if max_reviews is not None and last_card_count >= max_reviews:
            if len(_visible_written_reviews(cards)) >= max_reviews:
                break

        scroll_down_step(page, px=step_px, pause_ms=pause_ms)
        position = page.evaluate("window.scrollY")
        height = get_scroll_height(page)
        card_count = cards.count()
        if card_count // 100 > last_card_count // 100:
            print(f"Loaded {card_count} review cards.", file=sys.stderr)
        if position > last_position or height > last_height or card_count > last_card_count:
            no_growth = 0
        else:
            no_growth += 1
            if no_growth >= max_no_growth:
                try:
                    cards.nth(card_count).wait_for(state="attached", timeout=5_000)
                except PlaywrightTimeoutError:
                    break
                no_growth = 0
            else:
                scroll_up_tiny(page, px=rescue_up_px)
        last_position = position
        last_height = height
        last_card_count = card_count

    print(f"Scrolled to page position {page.evaluate('window.scrollY'):.0f}.", file=sys.stderr)


def expand_all_read_more(cards: Locator) -> int:
    """Expand the review text before collecting it."""
    buttons = cards.get_by_role("button", name="Read more", exact=True).or_(
        cards.get_by_role("button").filter(has_text=re.compile(r"\bRead more\s*$", re.I))
    )
    expanded = 0
    # Clicking an item removes it from the set of "Read more" buttons.
    for button in reversed(buttons.all()):
        try:
            button.click(timeout=5_000)
        except PlaywrightTimeoutError:
            continue
        expanded += 1
    return expanded


def _visible_written_reviews(cards: Locator) -> list[str]:
    bodies = cards.locator(REVIEW_BODY_SELECTOR).all_inner_texts()
    return list(dict.fromkeys(text for body in bodies if (text := body.strip())))


def collect_reviews(page: Page, limit: int | None = None) -> list[str]:
    """Expand and collect the visible written reviews from their cards."""
    # Search each batch for its buttons, then read the text across all batches.
    panels = page.locator(REVIEW_PANEL_SELECTOR)
    expanded = sum(
        expand_all_read_more(panel.locator(REVIEW_CARD_SELECTOR))
        for panel in reversed(panels.all())
    )
    print(f"Expanded {expanded} Read more buttons.", file=sys.stderr)

    cards = panels.locator(REVIEW_CARD_SELECTOR)
    return _visible_written_reviews(cards)[:limit]


def collect_review_source_links(page: Page) -> dict[str, str]:
    """Keep one review URL per external provider, preferring the full-review link."""
    cards = page.locator(REVIEW_PANEL_SELECTOR).locator(REVIEW_CARD_SELECTOR)
    full_review_links = cards.get_by_role("link", name=EXTERNAL_REVIEW_LABEL)
    attribution_links = cards.locator("a.YhR3n[href]:visible")

    source_links = {}
    for links in (full_review_links, attribution_links):
        for link in links.evaluate_all("""anchors => anchors.map(anchor => ({
            label: (anchor.getAttribute('aria-label') || anchor.innerText || '').trim(),
            url: typeof anchor.href === 'string' ? anchor.href : '',
        }))"""):
            if not link["url"].startswith(("https://", "http://")):
                continue
            label = EXTERNAL_REVIEW_LABEL.sub("", link["label"])
            provider = re.sub(r"[^a-z0-9]", "", label.casefold())
            if not provider or provider in {"google", "googlemaps"}:
                continue
            key = "trip_advisor" if provider == "tripadvisor" else provider
            source_links.setdefault(key, link["url"])
    return source_links


def crawl_reviews(
    url: str,
    *,
    headless: bool = False,
    source_links: dict[str, str] | None = None,
    limit: int | None = None,
) -> list[str]:
    """Crawl written reviews and optionally populate one link per external source."""
    with google_travel_page(headless=headless) as page:
        if not open_reviews_on_hotel_page(page, url):
            raise PlaywrightTimeoutError("Could not open the hotel's Reviews tab.")
        scroll_until_end(page, max_reviews=limit)
        if source_links is not None:
            source_links.update(collect_review_source_links(page))
        return collect_reviews(page, limit=limit)


def save_reviews_csv(path: Path, reviews: list[str], *, overwrite: bool) -> Path:
    if overwrite:
        output = NamedTemporaryFile(
            mode="w", dir=path.parent, encoding="utf-8", newline="", delete=False
        )
    else:
        for number in count(1):
            candidate = path if number == 1 else path.with_name(f"{path.stem}_{number}{path.suffix}")
            try:
                output = candidate.open("x", encoding="utf-8", newline="")
                break
            except FileExistsError:
                continue

    destination = Path(output.name)
    try:
        with output:
            writer = csv.writer(output)
            writer.writerow(["review"])
            writer.writerows((review,) for review in reviews)
        if overwrite:
            destination.replace(path)
            return path
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return destination


def parse_review_args(default_url: str = CROWN_HOTEL_URL) -> tuple[argparse.ArgumentParser, argparse.Namespace]:
    parser = argparse.ArgumentParser(description="Collect written Google Travel reviews with Playwright.")
    parser.add_argument("--url", default=default_url, help="Hotel page (default: Crown Towers Sydney).")
    parser.add_argument("--headless", action="store_true", help="Run without a visible browser window.")
    parser.add_argument("--output", type=Path, help="Save a UTF-8 CSV, adding a number if the name is taken.")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing --output CSV.")
    args = parser.parse_args()
    if args.overwrite and args.output is None:
        parser.error("--overwrite requires --output.")
    return parser, args


def write_review_output(
    parser: argparse.ArgumentParser, args: argparse.Namespace, reviews: list[str]
) -> None:
    if not reviews:
        parser.exit(1, "No written reviews were collected.\n")
    if args.output is None:
        print(json.dumps(reviews, indent=2))
        return

    saved_path = save_reviews_csv(args.output, reviews, overwrite=args.overwrite)
    print(f"Saved {len(reviews)} written reviews to {saved_path}.")


def main():
    parser, args = parse_review_args()
    reviews = crawl_reviews(args.url, headless=args.headless)
    write_review_output(parser, args, reviews)


if __name__ == "__main__":
    main()
