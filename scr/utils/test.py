"""Run the Crown review analysis and print its final hotel scorecard."""

import json
import sys
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "scr" / "data" / "processed"


def main() -> None:
    # Support running this file directly as well as python -m scr.utils.test.
    if not __package__:
        sys.path.insert(0, str(PROJECT_ROOT))

    from scr.utils.utils_review_insights import main as generate_insights
    from scr.utils.utils_review_summary import main as generate_summary

    aspects = PROCESSED_DIR / "crown_towers_sydney_aspect_reviews.csv"
    insights = PROCESSED_DIR / "crown_towers_sydney_sentiment_topics.csv"
    summary = PROCESSED_DIR / "crown_towers_sydney_summary.csv"

    generate_insights([str(aspects), "--output", str(insights)])
    generate_summary([str(insights), "--output", str(summary)])

    scorecard = pd.read_csv(summary, keep_default_na=False)
    for hotel_name, hotel_aspects in scorecard.groupby("Hotel_Name", sort=False):
        print(f"\n{hotel_name}")
        for aspect in hotel_aspects.itertuples(index=False):
            print(f"{aspect.Aspect}  {aspect.Average_Predicted_Stars:.2f}/5  ({aspect.Review_Count} reviews)")
            for heading, topic_list in (("Top praise", aspect.Top_Praise), ("Top complaints", aspect.Top_Complaints)):
                topics = json.loads(topic_list)
                if topics:
                    ranked = " | ".join(f"{entry['topic']} ({entry['review_count']})" for entry in topics)
                    print(f"  {heading}  {ranked}")


if __name__ == "__main__":
    main()
