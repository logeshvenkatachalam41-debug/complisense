"""ML analysis: prediction, confidence, explanation, similarity and recurring issues."""
import re
from pathlib import Path

import joblib
from sklearn.metrics.pairwise import cosine_similarity

from preprocess import clean_text

BASE = Path(__file__).parent
REVIEW_BELOW = 0.40  # category confidence under this goes to manual review

DEPARTMENTS = {
    "Academics": "Head of Department",
    "Examination": "Controller of Examinations",
    "Ragging & Harassment": "Anti-Ragging / Internal Complaints Committee",
    "Hostel": "Hostel Warden",
    "Canteen & Food": "Canteen Committee",
    "Transport": "Transport In-charge",
    "Infrastructure": "Maintenance Office",
    "Lab & IT": "System Administrator / Lab In-charge",
    "Library": "Librarian",
    "Fees & Scholarship": "Accounts Office",
    "Placement": "Placement Officer",
}
# Safety rule on top of ML: these words always mean High priority.
SAFETY = re.compile(r"\b(ragging|ragged|harass\w*|abus\w+|suicid\w*|self harm|kill\w*|knife|weapon|"
                    r"fire|electric shock|gas leak|unconscious|blackmail\w*|threat\w*|assault\w*)\b", re.I)
SELF_HARM = re.compile(r"\b(suicid\w*|self[- ]harm|kill(ing)? myself|end my life|want to die)\b", re.I)


class Engine:
    def __init__(self):
        if not (BASE / "model/category.joblib").exists():
            print("First run: training the models, please wait a minute...")
            from train import train_all
            train_all()
        self.category = joblib.load(BASE / "model/category.joblib")
        self.priority = joblib.load(BASE / "model/priority.joblib")
        self.labels = list(self.category.classes_)

    def vectors(self, texts):
        return self.category[0].transform(texts)

    def recognised(self, text):
        return self.category[0].transformer_list[0][1].transform([text]).nnz > 0

    def analyse(self, text):
        probs = self.category.predict_proba([text])[0]
        ranked = sorted(zip(self.labels, probs), key=lambda p: -p[1])
        category, confidence = ranked[0]
        rule = SAFETY.search(text) or SELF_HARM.search(text)
        priority = "High" if rule else self.priority.predict([text])[0]
        return {
            "category": category, "confidence": float(confidence), "top": ranked[:3],
            "priority": str(priority), "rule": rule.group(0) if rule else None,
            "department": DEPARTMENTS[category], "review": bool(confidence < REVIEW_BELOW),
            "keywords": self.explain(text, category),
            "self_harm": bool(SELF_HARM.search(text)),
        }

    def explain(self, text, category):
        """Important words: how much confidence drops when a word is removed."""
        words = text.split()[:40]
        if len(words) < 2:
            return []
        variants = [text] + [" ".join(words[:i] + words[i + 1:]) for i in range(len(words))]
        probs = self.category.predict_proba(variants)[:, self.labels.index(category)]
        scores = {}
        for word, p in zip(words, probs[1:]):
            key = clean_text(word)
            if key and probs[0] - p > 0.005:
                scores[key] = max(scores.get(key, 0), float(probs[0] - p))
        return sorted(scores, key=scores.get, reverse=True)[:4]

    def similar(self, text, rows, limit=3, threshold=0.35):
        if not rows:
            return []
        sims = cosine_similarity(self.vectors([text]), self.vectors([r["complaint"] for r in rows]))[0]
        found = sorted(((s, r) for s, r in zip(sims, rows) if s >= threshold), key=lambda x: -x[0])
        return [{"score": float(s), "row": r} for s, r in found[:limit]]

    def recurring(self, rows, threshold=0.45):
        """Group similar complaints (same category) to find repeated problems."""
        if len(rows) < 2:
            return []
        sims = cosine_similarity(self.vectors([r["complaint"] for r in rows]))
        used, groups = set(), []
        for i, row in enumerate(rows):
            if i in used:
                continue
            members = [j for j in range(len(rows)) if j not in used
                       and rows[j]["category"] == row["category"] and sims[i, j] >= threshold]
            used.update(members)
            if len(members) > 1:
                groups.append({"example": row["complaint"], "category": row["category"],
                               "count": len(members)})
        return sorted(groups, key=lambda g: -g["count"])[:5]
