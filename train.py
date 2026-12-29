"""Compare ML algorithms, keep the best one, and write model/report.txt.  Run: python train.py"""
from pathlib import Path

import joblib
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import RandomForestClassifier, VotingClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, classification_report, confusion_matrix,
                             f1_score, precision_recall_fscore_support)
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import make_pipeline, make_union
from sklearn.svm import LinearSVC

from database import get_verified, init_db
from preprocess import clean_text

BASE = Path(__file__).parent


def algorithms():
    nb = ComplementNB(alpha=0.5)
    lr = LogisticRegression(C=5, max_iter=3000)
    svm = CalibratedClassifierCV(LinearSVC(C=1), cv=3)  # gives probabilities for SVM
    return {
        "Naive Bayes": nb,
        "Logistic Regression": lr,
        "Linear SVM": svm,
        "Random Forest": RandomForestClassifier(n_estimators=150, random_state=42),
        "Voting Ensemble": VotingClassifier([("nb", nb), ("lr", lr), ("svm", svm)], voting="soft"),
    }


def build(classifier):
    features = make_union(
        TfidfVectorizer(preprocessor=clean_text, ngram_range=(1, 2), sublinear_tf=True),
        TfidfVectorizer(preprocessor=clean_text, analyzer="char_wb", ngram_range=(3, 5),
                        sublinear_tf=True))
    return make_pipeline(features, classifier)


def train_one(data, extra, target):
    x_train, x_test, y_train, y_test = train_test_split(
        data["complaint"], data[target], test_size=0.2, random_state=42, stratify=data[target])
    folds = StratifiedKFold(5, shuffle=True, random_state=42)
    lines = [f"===== {target.upper()} MODEL =====",
             f"Training: {len(x_train)}   Test: {len(x_test)}", "",
             f"{'Algorithm':22s}{'CV':>8s}{'Accuracy':>10s}{'Precision':>11s}{'Recall':>9s}{'Macro F1':>10s}"]
    cv, predictions = {}, {}
    for name, classifier in algorithms().items():
        cv[name] = cross_val_score(build(classifier), x_train, y_train, cv=folds).mean()
        predictions[name] = build(classifier).fit(x_train, y_train).predict(x_test)
        precision, recall, f1, _ = precision_recall_fscore_support(
            y_test, predictions[name], average="macro", zero_division=0)
        lines.append(f"{name:22s}{cv[name]:8.1%}{accuracy_score(y_test, predictions[name]):10.1%}"
                     f"{precision:11.1%}{recall:9.1%}{f1:10.1%}")
    best = max(cv, key=cv.get)  # chosen on training data only
    labels = sorted(data[target].unique())
    lines += ["", f"Selected (best 5-fold CV): {best}", "",
              classification_report(y_test, predictions[best], zero_division=0),
              "Confusion matrix (rows = actual, columns = predicted): " + ", ".join(labels),
              str(confusion_matrix(y_test, predictions[best], labels=labels)), ""]
    # Final model uses all data, including staff-verified complaints.
    final = build(algorithms()[best]).fit(
        pd.concat([data["complaint"], extra["complaint"]]),
        pd.concat([data[target], extra[target]]))
    joblib.dump(final, BASE / f"model/{target}.joblib")
    return lines


def train_all():
    init_db()
    (BASE / "model").mkdir(exist_ok=True)
    data = pd.read_csv(BASE / "data/complaints.csv").dropna().drop_duplicates("complaint")
    extra = pd.DataFrame(get_verified(), columns=["complaint", "category", "priority"])
    report = [f"Dataset: {len(data)} complaints, staff-verified extra: {len(extra)}", ""]
    for target in ("category", "priority"):
        report += train_one(data, extra, target)
    (BASE / "model/report.txt").write_text("\n".join(report))
    print("\n".join(report))


if __name__ == "__main__":
    train_all()
