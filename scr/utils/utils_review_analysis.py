"""Prepare crawled hotel reviews and apply the trained aspect model."""

import argparse
import csv
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd

from scr.config import config
from scr.utils.utils_aspect_miner import AspectMiner
from scr.utils.utils_preprocess import cleanse_doc, de_phrase, normalize_doc, sentencify_doc


def analyze_reviews(reviews: list[str], hotel_name: str) -> pd.DataFrame:
    """Return one row per review with cleaned text and the clauses assigned to each aspect."""
    miner = AspectMiner()
    clauses_by_review = sentencify_doc(reviews, split_clauses=True)
    normalized_reviews = normalize_doc(reviews)
    cleansed_reviews = cleanse_doc(normalized_reviews)

    clauses = [clause for review_clauses in clauses_by_review for clause in review_clauses]
    cleansed_clauses = iter(de_phrase(cleanse_doc(normalize_doc(clauses))))

    rows = []
    for review, review_clauses, normalized, cleansed in zip(
        reviews, clauses_by_review, normalized_reviews, cleansed_reviews, strict=True
    ):
        aspects = miner.assign_aspect_to_sentences(
            review_clauses,
            cleansed_sentences=[next(cleansed_clauses) for _ in review_clauses],
        )
        rows.append({
            "Hotel_Name": hotel_name,
            "Review": review,
            "Review_Clauses": review_clauses,
            "Normalized_Text": normalized,
            "Cleansed_Text": cleansed,
            **{aspect: " ".join(aspects[aspect]["Raw"]) for aspect in config.ASPECT_TERMS},
        })
    return pd.DataFrame.from_records(rows)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Apply the trained aspect model to a hotel review CSV.")
    parser.add_argument("input", type=Path, help="Crawler CSV with a review or Review column.")
    parser.add_argument("--hotel", required=True, help="Hotel name for the output rows.")
    parser.add_argument("--output", type=Path, required=True, help="Path for the processed review CSV.")
    args = parser.parse_args(argv)

    if args.input.resolve() == args.output.resolve():
        parser.error("Choose a different path for the processed CSV.")

    with args.input.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        field = next((column for column in reader.fieldnames or () if column.casefold() == "review"), None)
        if field is None:
            parser.error("The input CSV needs a review column.")
        reviews = [text for row in reader if (text := row.get(field)) and text.strip()]
    if not reviews:
        parser.error("The input CSV has no written reviews.")

    result = analyze_reviews(reviews, args.hotel)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=args.output.parent, delete=False) as file:
        temporary_path = Path(file.name)
    try:
        result.to_csv(temporary_path, index=False, encoding="utf-8")
        temporary_path.replace(args.output)
    finally:
        temporary_path.unlink(missing_ok=True)
    print(f"Analyzed {len(result)} reviews for {args.hotel}. Saved {args.output}.")


if __name__ == "__main__":
    main()
