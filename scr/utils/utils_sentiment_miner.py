"""Predict review ratings with the five-star BERT checkpoint from the sentiment notebook."""

from pathlib import Path

import torch
from tqdm import tqdm
from transformers import BertTokenizer

from scr.config import config
from scr.utils.utils_data import load_pickled_object


class SentimentMiner:
    """Load the trained rating model once and reuse it for review or aspect text."""

    def __init__(self):
        model_path = Path(config.PICKLE_DIR) / "bert_rating.pkl"
        self.sentiment_model = load_pickled_object(model_path).to(config.device).eval()
        model_config = self.sentiment_model.config
        self.star_labels = [
            int(model_config.id2label[label_id]) for label_id in range(model_config.num_labels)
        ]
        if sorted(self.star_labels) != [1, 2, 3, 4, 5]:
            raise ValueError("The rating checkpoint must contain one label for each star from 1 to 5.")

        self.tokenizer = BertTokenizer.from_pretrained(
            model_config.rating_tokenizer,
            do_lower_case=model_config.rating_do_lower_case,
            local_files_only=True,
        )
        self.max_length = model_config.rating_max_length

    def predict_stars(self, texts: list[str]) -> list[int]:
        """Return each text's most likely star rating, in input order."""
        batch_size = 32
        predictions = []
        batches = tqdm(
            range(0, len(texts), batch_size),
            desc="Predicting stars", mininterval=2, disable=len(texts) <= batch_size,
        )
        with torch.inference_mode():
            for start in batches:
                inputs = self.tokenizer(
                    texts[start:start + batch_size], padding=True, truncation=True,
                    max_length=self.max_length, return_tensors="pt",
                ).to(config.device)
                logits = self.sentiment_model(**inputs).logits
                predictions.extend(self.star_labels[index] for index in logits.argmax(dim=-1).tolist())
        return predictions

    def predict_sentiment_from_cleaned_sentence(self, text: str) -> int:
        """Predict a star rating for one sentence."""
        return self.predict_stars([text])[0]

    def predict_sentiment_per_cleaned_sentences(self, text: list[str]) -> list[int]:
        """Predict star ratings for a list of sentences."""
        return self.predict_stars(text)


if __name__ == "__main__":
    reviews = [
        "The bathroom was dirty and the towels were stained.",
        "The check-in process was average.",
        "The staff were friendly and helpful.",
    ]
    ratings = SentimentMiner().predict_stars(reviews)
    for review, rating in zip(reviews, ratings, strict=True):
        print(f"{rating}/5  {review}")
