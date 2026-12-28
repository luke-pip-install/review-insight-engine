"""Connect Google Travel and the existing NLP pipeline to the website."""

import os
import sqlite3
from contextlib import closing
from pathlib import Path

from scr.crawler import run as crawler

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "scr" / "data" / "processed"
CROWN_ASPECTS = PROCESSED / "crown_towers_sydney_aspect_reviews.csv"
CROWN_INSIGHTS = PROCESSED / "crown_towers_sydney_sentiment_topics.csv"
CROWN = {
    "name": "Crown Towers Sydney",
    "location": "Barangaroo, Sydney, Australia",
    "url": crawler.CROWN_HOTEL_URL,
}
INSTANCE = ROOT / "app" / "instance"


class NoReviews(Exception):
    """The property has no accessible written comments to analyze."""


def saved_crown_report():
    import pandas as pd
    from app.report import build_report

    reviews = pd.read_csv(CROWN_ASPECTS, usecols=["Review"], keep_default_na=False)
    insights = pd.read_csv(CROWN_INSIGHTS, keep_default_na=False)
    if set(insights["Hotel_Name"]) != {CROWN["name"]}:
        raise ValueError("The saved predictions belong to another property.")
    return build_report(insights, len(reviews))


def _prepare_spell_cache(preprocess):
    """Seed a private cache for the web worker from the project's spell corrections."""
    cache = INSTANCE / "spell_cache.sqlite"
    source = Path(preprocess.SPELLCACHE)
    INSTANCE.mkdir(parents=True, exist_ok=True)
    if source.is_file() and not cache.exists():
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
            with closing(sqlite3.connect(cache)) as destination:
                original.backup(destination)
    preprocess.SPELLCACHE = str(cache)


def analyze_hotel(hotel, update):
    """Report real stage transitions while processing one selected property."""
    limit = int(os.getenv("STAYLENS_REVIEW_LIMIT", "0")) or None
    update("collect", "Opening the reviews on Google Travel…")
    with crawler.google_travel_page(headless=True) as page:
        if not crawler.open_reviews_on_hotel_page(page, hotel["url"]):
            raise NoReviews("Google Travel didn’t return a review list for this hotel.")
        update("collect", "Loading review cards and looking for written feedback…")
        crawler.scroll_until_end(page, max_reviews=limit)
        cards = page.locator(crawler.REVIEW_PANEL_SELECTOR).locator(crawler.REVIEW_CARD_SELECTOR)
        update("collect", f"Expanding the text on {cards.count():,} review cards…")
        sources = crawler.collect_review_source_links(page)
        reviews = crawler.collect_reviews(page, limit=limit)

    if not reviews:
        raise NoReviews("The available reviews have no accessible written comments.")

    update("group", f"Grouping comments from {len(reviews):,} written reviews by category…")
    # Keep site startup and saved reports independent of the large ML imports.
    os.environ.setdefault("USE_TF", "0")
    from scr.utils import utils_preprocess
    from scr.utils.utils_review_analysis import analyze_reviews
    from scr.utils.utils_review_insights import analyze_aspect_reviews
    from app.report import build_report

    _prepare_spell_cache(utils_preprocess)
    try:
        aspects = analyze_reviews(reviews, hotel["name"])
    finally:
        database = getattr(utils_preprocess._tls, "db", None)
        if database is not None:
            database.close()
            del utils_preprocess._tls.db
    update("predict", "Predicting one to five stars per category and identifying specific topics…")
    try:
        insights = analyze_aspect_reviews(aspects)
    except ValueError as error:
        if "no matched aspect text" in str(error):
            raise NoReviews("We found reviews but couldn’t identify any of the supported categories.") from error
        raise

    update("summarize", "Counting recurring themes and choosing representative excerpts…")
    try:
        report = build_report(insights, len(reviews))
    except ValueError as error:
        raise NoReviews("These reviews contained too little written feedback to summarize.") from error
    report["sources"] = sources
    report["limit"] = limit
    return report
