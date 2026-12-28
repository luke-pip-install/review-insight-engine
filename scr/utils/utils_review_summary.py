"""Summarize predicted stars and recurring topics for each hotel aspect."""

import argparse
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd


ASPECT_KEYS = ["Hotel_Name", "Aspect"]
TOPIC_COLUMNS = ["Top_Praise", "Top_Complaints"]
SUMMARY_COLUMNS = [*ASPECT_KEYS, "Average_Predicted_Stars", "Review_Count", *TOPIC_COLUMNS]
TRANSLATION_MARKER = re.compile(r"\(\s*(?:translated by google|original)\s*\)", re.IGNORECASE)
TOPIC_WORDS = re.compile(r"[^\W_]+")
TOPIC_ARTICLES = {"a", "an", "of", "the"}


def _topic_key(topic: str) -> tuple[str, ...]:
    """Match casing, punctuation, and word-order variants of a label."""
    words = TOPIC_WORDS.findall(unicodedata.normalize("NFKC", topic).casefold())
    return tuple(sorted(word for word in words if word not in TOPIC_ARTICLES))


TOPIC_GROUPS = {
    "Service Quality": (
        "Service Issues", "Poor Service", "Terrible Service", "Service Was Terrible",
        "Customer Service Disappointment", "Service Excellence", "Best Service",
        "Exceptional Service", "Great Service", "Excellent Service", "Customer Service Excellence",
    ),
    "Friendly Staff": ("Staff Friendliness", "Staff Were Friendly", "Staff Was Friendly"),
    "Check-In Wait Time": ("Check-In Delay", "Check-In Delays", "Slow Check-In", "Check-In Waiting Time"),
    "Breakfast Variety": ("Breakfast Options", "Breakfast Selection", "Variety At Breakfast"),
    "Room Cleanliness": ("Clean Room", "Clean Rooms", "Dirty Room", "Dirty Rooms", "Room Cleaning Status"),
    "Hotel Location": ("Great Location", "Good Location", "Excellent Location", "Nice Location", "Convenient Location"),
    "Value for Money": ("Value of the Stay", "Value of the Experience", "Hotel Value", "Great Value", "Value Worthiness"),
}
TOPIC_ALIASES = {
    _topic_key(label): canonical
    for canonical, aliases in TOPIC_GROUPS.items()
    for label in (canonical, *aliases)
}
UNRANKED_TOPICS = {
    _topic_key(label) for label in (
        "", "Unknown", "Unknown Topic", "Service Quality", "Amazing", "Beautiful",
        "Thank You", "Highly Recommend", "Great Experience", "Great Stay",
        "Great Place", "Everything Was Amazing",
    )
}


def _rank_topics(
    rows: pd.DataFrame, top_n: int, unranked: set[tuple[str, ...]],
) -> list[dict[str, str | int]]:
    reviews_by_topic = defaultdict(set)
    labels = {}
    for review_id, topic in rows[["Review_ID", "Topic"]].itertuples(index=False, name=None):
        label = " ".join(topic.split()).strip(" .!?")
        label = TOPIC_ALIASES.get(_topic_key(label), label)
        key = _topic_key(label)
        if key in unranked:
            continue
        labels.setdefault(key, label)
        reviews_by_topic[key].add(review_id)

    ranked = sorted(reviews_by_topic, key=lambda key: (-len(reviews_by_topic[key]), labels[key].casefold()))
    return [
        {"topic": labels[key], "review_count": len(reviews_by_topic[key])}
        for key in ranked[:top_n]
    ]


def summarize_reviews(insights: pd.DataFrame, *, top_n: int = 3) -> pd.DataFrame:
    """Return one scorecard row per hotel and aspect using the saved predictions."""
    required = {*ASPECT_KEYS, "Review_ID", "Aspect_Text", "Predicted_Stars", "Topic"}
    missing = required.difference(insights.columns)
    if missing:
        raise ValueError(f"Review insights are missing columns: {', '.join(sorted(missing))}")
    if top_n < 1:
        raise ValueError("The number of topics must be at least 1.")

    # Google sometimes adds a translation marker as a standalone clause.
    review_text = insights["Aspect_Text"].fillna("").str.replace(TRANSLATION_MARKER, "", regex=True)
    rows = insights.loc[review_text.str.contains(TOPIC_WORDS, na=False)].copy()
    for column in [*ASPECT_KEYS, "Review_ID"]:
        if rows[column].fillna("").astype(str).str.strip().eq("").any():
            raise ValueError(f"Review insights contain a missing {column}.")

    rows["Predicted_Stars"] = pd.to_numeric(rows["Predicted_Stars"], errors="coerce")
    if not rows["Predicted_Stars"].isin(range(1, 6)).all():
        raise ValueError("Predicted_Stars must contain whole numbers from 1 to 5.")
    rows["Topic"] = rows["Topic"].fillna("")

    records = []
    for (hotel, aspect), group in rows.groupby(ASPECT_KEYS, sort=False):
        stars_by_review = group.groupby("Review_ID", sort=False)["Predicted_Stars"].mean()
        unranked = UNRANKED_TOPICS | {_topic_key(hotel), _topic_key(aspect)}
        records.append({
            "Hotel_Name": hotel,
            "Aspect": aspect,
            "Average_Predicted_Stars": round(stars_by_review.mean(), 2),
            "Review_Count": len(stars_by_review),
            "Top_Praise": _rank_topics(group[group["Predicted_Stars"].ge(4)], top_n, unranked),
            "Top_Complaints": _rank_topics(group[group["Predicted_Stars"].le(2)], top_n, unranked),
        })
    return pd.DataFrame.from_records(records, columns=SUMMARY_COLUMNS)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Summarize predicted stars and top topics by hotel aspect.")
    parser.add_argument("input", type=Path, help="CSV from the review insights command.")
    parser.add_argument("--output", type=Path, required=True, help="Path for the hotel summary CSV.")
    parser.add_argument("--top", type=int, default=3, help="Maximum topics per praise or complaint list.")
    args = parser.parse_args(argv)
    if args.input.resolve() == args.output.resolve():
        parser.error("Choose a different path for the summary CSV.")

    insights = pd.read_csv(args.input, encoding="utf-8-sig", keep_default_na=False, dtype={"Review_ID": str})
    try:
        summary = summarize_reviews(insights, top_n=args.top)
    except ValueError as error:
        parser.error(str(error))

    for column in TOPIC_COLUMNS:
        summary[column] = summary[column].map(lambda topics: json.dumps(topics, ensure_ascii=False))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=args.output.parent, delete=False) as file:
        temporary_path = Path(file.name)
    try:
        summary.to_csv(temporary_path, index=False, encoding="utf-8", float_format="%.2f")
        temporary_path.replace(args.output)
    finally:
        temporary_path.unlink(missing_ok=True)
    print(f"Saved {len(summary)} aspect summaries to {args.output}.")


if __name__ == "__main__":
    main()
