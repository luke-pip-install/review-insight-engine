"""Predict five-star ratings and specific topics for aspect text in a hotel review CSV."""

import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd
from tqdm import tqdm

from scr.config import config
from scr.utils.utils_sentiment_miner import SentimentMiner
from scr.utils.utils_text_generator import TextGenerator


BATCH_SIZE = 32


def analyze_aspect_reviews(reviews: pd.DataFrame) -> pd.DataFrame:
    """Return one row per review and matched aspect, with its predicted stars and topic."""
    required_columns = ["Hotel_Name", *config.ASPECT_TERMS]
    missing = [column for column in required_columns if column not in reviews]
    if missing:
        raise ValueError(f"Aspect review CSV is missing columns: {', '.join(missing)}")

    aspect_rows = reviews.assign(Review_ID=range(1, len(reviews) + 1)).melt(
        id_vars=["Review_ID", "Hotel_Name"], value_vars=config.ASPECT_TERMS,
        var_name="Aspect", value_name="Aspect_Text",
    )
    aspect_rows = aspect_rows.dropna(subset=["Aspect_Text"])
    aspect_rows = aspect_rows.loc[aspect_rows["Aspect_Text"].str.strip().ne("")]
    if aspect_rows.empty:
        raise ValueError("The input has no matched aspect text.")

    aspect_rows = aspect_rows.sort_values("Review_ID", kind="stable").reset_index(drop=True)
    aspect_rows["Predicted_Stars"] = SentimentMiner().predict_stars(aspect_rows["Aspect_Text"].tolist())

    comments = list(aspect_rows[["Aspect", "Aspect_Text"]].itertuples(index=False, name=None))
    generator = TextGenerator(model_directory=Path(config.MODEL_DIR) / config.LLM_MODEL_NAME)
    topics = []
    for start in tqdm(range(0, len(comments), BATCH_SIZE), desc="Labeling topics", mininterval=2):
        topics.extend(generator.get_specific_topics(comments[start:start + BATCH_SIZE]))
    aspect_rows["Topic"] = topics
    return aspect_rows


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Add five-star predictions and topic labels to a hotel aspect CSV.")
    parser.add_argument("input", type=Path, help="Processed aspect review CSV.")
    parser.add_argument("--output", type=Path, required=True, help="Path for the sentiment and topic CSV.")
    args = parser.parse_args(argv)
    if args.input.resolve() == args.output.resolve():
        parser.error("Choose a different path for the insights CSV.")

    reviews = pd.read_csv(args.input, encoding="utf-8-sig", keep_default_na=False)
    result = analyze_aspect_reviews(reviews)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=args.output.parent, delete=False) as file:
        temporary_path = Path(file.name)
    try:
        result.to_csv(temporary_path, index=False, encoding="utf-8")
        temporary_path.replace(args.output)
    finally:
        temporary_path.unlink(missing_ok=True)
    print(f"Saved {len(result)} aspect results from {result['Review_ID'].nunique()} reviews to {args.output}.")


if __name__ == "__main__":
    main()
