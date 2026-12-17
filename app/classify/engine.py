"""Training, saving and running the classifiers.

Three small scikit-learn models (TF-IDF features + logistic regression):
  * roman_language: English vs Hinglish vs Banglish, used only for Latin-script text
  * category
  * urgency
Native-script language is decided by the Unicode script, which is exact.
"""
from __future__ import annotations

import csv
import logging
from dataclasses import dataclass, field
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from .language import SCRIPT_LANGUAGE, detect_script
from .rules import at_least, security_rule
from .text import normalise

log = logging.getLogger("helpdesk.classify")

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_CSV = ROOT / "data" / "sample_tickets.csv"
MODEL_PATH = ROOT / "data" / "models" / "classifier.joblib"
MODEL_VERSION = 1


def make_pipeline() -> Pipeline:
    features = FeatureUnion(
        [
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)),
            ("word", TfidfVectorizer(analyzer="word", ngram_range=(1, 2), token_pattern=r"(?u)\b\w+\b", sublinear_tf=True)),
        ]
    )
    return Pipeline([("features", features), ("clf", LogisticRegression(max_iter=3000, C=10))])


@dataclass(frozen=True)
class Result:
    language: str | None
    script: str | None
    language_conf: float
    category: str | None
    category_conf: float
    urgency: str | None
    urgency_conf: float
    rule_hit: bool = False

    @property
    def min_conf(self) -> float:
        """Confidence used for the triage decision: the weakest of language and category."""
        return min(self.language_conf, self.category_conf)


@dataclass
class Classifier:
    roman_language: Pipeline
    category: Pipeline
    urgency: Pipeline
    version: int = MODEL_VERSION
    trained_on: int = 0
    meta: dict = field(default_factory=dict)

    def classify(self, text: str, use_rules: bool = True) -> Result:
        text = normalise(text)
        script = detect_script(text)
        if script.script is None:
            # No letters at all (digits, emoji): nothing to classify.
            return Result(None, None, 0.0, None, 0.0, None, 0.0)

        if script.script in SCRIPT_LANGUAGE:
            language, language_conf = SCRIPT_LANGUAGE[script.script], script.share
        else:
            language, language_conf = _predict(self.roman_language, text)

        category, category_conf = _predict(self.category, text)
        urgency, urgency_conf = _predict(self.urgency, text)

        rule_hit = False
        if use_rules:
            minimum = security_rule(text)
            if minimum:
                rule_hit = True
                category, category_conf = "security_incident", 1.0
                raised = at_least(urgency, minimum)
                if raised != urgency:
                    urgency, urgency_conf = raised, 1.0

        return Result(language, script.script, language_conf, category, category_conf, urgency, urgency_conf, rule_hit)


def _predict(pipeline: Pipeline, text: str) -> tuple[str, float]:
    probabilities = pipeline.predict_proba([text])[0]
    best = probabilities.argmax()
    return str(pipeline.classes_[best]), float(probabilities[best])


def read_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def train(rows: list[dict]) -> Classifier:
    """Fit all three models on labelled rows (columns: text, language, script, category, urgency)."""
    texts = [normalise(r["text"]) for r in rows]
    latin = [(t, r["language"]) for t, r in zip(texts, rows) if r["script"] == "latin"]

    roman = make_pipeline().fit([t for t, _ in latin], [lang for _, lang in latin])
    category = make_pipeline().fit(texts, [r["category"] for r in rows])
    urgency = make_pipeline().fit(texts, [r["urgency"] for r in rows])
    return Classifier(roman, category, urgency, trained_on=len(rows))


def save(model: Classifier, path: Path = MODEL_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)


def load(path: Path = MODEL_PATH) -> Classifier:
    return joblib.load(path)


_cached: Classifier | None = None


def get_classifier() -> Classifier:
    """Load the saved model. If none exists yet, train one from the sample tickets."""
    global _cached
    if _cached is not None:
        return _cached
    if MODEL_PATH.exists():
        try:
            model = load()
            if model.version == MODEL_VERSION:
                _cached = model
                return model
            log.warning("saved model has version %s, retraining", model.version)
        except Exception:
            log.exception("could not load %s, retraining", MODEL_PATH)
    log.info("training classifier from %s", SAMPLE_CSV)
    _cached = train(read_rows(SAMPLE_CSV))
    save(_cached)
    return _cached
