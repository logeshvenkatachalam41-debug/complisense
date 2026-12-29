"""Text cleaning shared by training and the web app."""
import re

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

# Negations carry meaning ("not working", "no water"), so keep them.
STOP_WORDS = ENGLISH_STOP_WORDS - {"no", "not", "never", "cannot", "without", "nobody"}


def clean_text(text):
    text = re.sub(r"[^a-z\s]", " ", str(text).lower())
    return " ".join(w for w in text.split() if w not in STOP_WORDS and len(w) > 1)
