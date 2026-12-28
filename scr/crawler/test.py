"""Exercise the shared review crawler and inspect external provider links."""

import sys

if __package__:
    from . import run as crawler
else:
    import run as crawler


# Expose the crawler helpers for interactive use from this test script.
CROWN_HOTEL_URL = crawler.CROWN_HOTEL_URL
REVIEW_PANEL_SELECTOR = crawler.REVIEW_PANEL_SELECTOR
REVIEW_CARD_SELECTOR = crawler.REVIEW_CARD_SELECTOR
EXTERNAL_REVIEW_LABEL = crawler.EXTERNAL_REVIEW_LABEL
get_scroll_height = crawler.get_scroll_height
scroll_down_step = crawler.scroll_down_step
scroll_up_tiny = crawler.scroll_up_tiny
scroll_until_end = crawler.scroll_until_end
expand_all_read_more = crawler.expand_all_read_more
collect_reviews = crawler.collect_reviews
collect_review_source_links = crawler.collect_review_source_links
crawl_reviews = crawler.crawl_reviews
save_reviews_csv = crawler.save_reviews_csv


def main():
    parser, args = crawler.parse_review_args(default_url=CROWN_HOTEL_URL)
    source_links: dict[str, str] = {}
    reviews = crawl_reviews(args.url, headless=args.headless, source_links=source_links)
    trip_advisor = source_links.get("trip_advisor")
    tripcom = source_links.get("tripcom")
    bookingcom = source_links.get("bookingcom")

    for provider, url in {
        **source_links,
        "trip_advisor": trip_advisor,
        "tripcom": tripcom,
        "bookingcom": bookingcom,
    }.items():
        if url is not None:
            print(f"{provider} = {url}", file=sys.stderr)
    crawler.write_review_output(parser, args, reviews)


if __name__ == "__main__":
    main()
