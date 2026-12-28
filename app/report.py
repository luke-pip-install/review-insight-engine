"""Turn the project's per-aspect predictions into a hotel dashboard."""

import re

import pandas as pd

from scr.utils.utils_review_summary import (
    TOPIC_WORDS,
    TRANSLATION_MARKER,
    UNRANKED_TOPICS,
    _rank_topics,
    _topic_key,
    summarize_reviews,
)


# Prefer short passages that explicitly discuss the assigned aspect.
EXCERPT_HINTS = {
    "Service": {"staff", "reception", "service", "concierge", "desk", "check-in"},
    "Cleanliness & Maintenance": {
        "clean", "cleaned", "dirty", "stain", "stained", "spotless", "dust", "housekeeping",
    },
    "Amenities": {"pool", "spa", "gym", "bed", "shower", "bath", "sauna", "facilities"},
    "Food": {"food", "breakfast", "buffet", "dinner", "restaurant", "coffee", "lunch"},
    "Location": {"location", "walk", "walking", "view", "views", "nearby", "close"},
    "Value": {"worth", "price", "value", "expensive", "money", "cost", "paid", "overpriced"},
}
PRAISE_HINTS = {
    "friendly", "helpful", "excellent", "attentive", "amazing", "great", "comfortable",
    "delicious", "clean", "spotless", "beautiful", "worth", "loved",
}
COMPLAINT_HINTS = {
    "dirty", "poor", "slow", "delay", "wait", "waited", "disappointed",
    "broken", "cold", "expensive", "overpriced", "stained", "unhelpful",
}
TOPIC_LIMIT = 4


def _topic_list(topics: list[dict]) -> list[dict]:
    return [{"topic": entry["topic"], "count": entry["review_count"]} for entry in topics]


def _sentiment_counts(stars: pd.Series) -> dict[str, int]:
    return {
        "positive": int(stars.ge(4).sum()),
        "neutral": int(stars.eq(3).sum()),
        "negative": int(stars.le(2).sum()),
    }


def _representative_excerpts(rows: pd.DataFrame, aspect: str) -> list[dict]:
    hints = EXCERPT_HINTS.get(aspect, set())

    def rank(row):
        text = row.Aspect_Text
        words = set(re.findall(r"[\w-]+", text.casefold()))
        # Only order excerpts here. The stars always come from the project's model.
        relevance = 0
        if row.Predicted_Stars >= 4:
            relevance = len(words & PRAISE_HINTS) - len(words & {"not", "never"})
        elif row.Predicted_Stars <= 2:
            relevance = len(words & COMPLAINT_HINTS)
        return (
            bool(words & hints),
            not TRANSLATION_MARKER.search(text) and "\u2026" not in text and "||" not in text,
            45 <= len(text) <= 260 and text.endswith((".", "!", "?")),
            relevance,
            -abs(len(text) - 130),
        )

    excerpts = []
    for ratings in ((4, 5), (1, 2), (3,)):
        candidates = rows[rows["Predicted_Stars"].isin(ratings)].drop_duplicates("Aspect_Text")
        best = sorted(candidates.itertuples(index=False), key=rank, reverse=True)[:2]
        for row in best:
            excerpts.append({
                "aspect": aspect,
                "stars": int(row.Predicted_Stars),
                "text": row.Aspect_Text,
                "review_id": int(row.Review_ID),
            })
    return excerpts


def build_report(insights: pd.DataFrame, review_count: int) -> dict:
    """Summarize one hotel's ratings and keep the original evidence for each excerpt."""
    if insights.empty:
        raise ValueError("No reviews had usable aspect ratings.")

    if "Hotel_Name" in insights and insights["Hotel_Name"].nunique() > 1:
        raise ValueError("A report must contain reviews for one hotel.")

    summary = summarize_reviews(insights, top_n=TOPIC_LIMIT)
    if summary.empty:
        raise ValueError("No reviews had usable aspect ratings.")

    # Match the summary's filter for translation markers without changing the quoted text.
    text = insights["Aspect_Text"].fillna("").str.replace(TRANSLATION_MARKER, "", regex=True)
    rows = insights.loc[text.str.contains(TOPIC_WORDS, na=False)].copy()
    rows["Predicted_Stars"] = pd.to_numeric(rows["Predicted_Stars"])
    rows["Topic"] = rows["Topic"].fillna("")
    stars = rows["Predicted_Stars"]
    unranked = UNRANKED_TOPICS | {_topic_key(summary.iloc[0]["Hotel_Name"])}
    unranked.update(_topic_key(name) for name in summary["Aspect"])

    aspects = []
    excerpts = []
    for result in summary.itertuples(index=False):
        group = rows[rows["Aspect"].eq(result.Aspect)]
        aspects.append({
            "name": result.Aspect,
            "score": float(result.Average_Predicted_Stars),
            "count": int(result.Review_Count),
            **_sentiment_counts(group["Predicted_Stars"]),
            "praise": _topic_list(result.Top_Praise),
            "complaints": _topic_list(result.Top_Complaints),
        })
        excerpts.extend(_representative_excerpts(group, result.Aspect))

    return {
        "review_count": int(review_count),
        "matched_count": int(rows["Review_ID"].nunique()),
        "excerpt_count": len(rows),
        "score": round(float(stars.mean()), 2),
        "sentiment": _sentiment_counts(stars),
        "aspects": aspects,
        "praise": _topic_list(_rank_topics(rows[stars.ge(4)], TOPIC_LIMIT, unranked)),
        "complaints": _topic_list(_rank_topics(rows[stars.le(2)], TOPIC_LIMIT, unranked)),
        "excerpts": excerpts,
    }
