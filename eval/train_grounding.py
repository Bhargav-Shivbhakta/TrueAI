"""Train the grounding classifier and report how well it does on occupations it has never seen.

  python eval/train_grounding.py            # cross-validate by occupation group, then train on everything and save
  python eval/train_grounding.py --cv-only  # just the honest estimate

Needs scikit-learn (pip install -e ".[dev]"). The saved model needs only numpy.

Cross-validation holds out whole SOC major groups (all of healthcare, all of construction...), so the score
says how the model does on a field it was not trained on, not on reworded copies of its training data.
Settings are chosen on that estimate: the most accurate one that keeps experience recall at 96% or more.
"""

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from live.grounding_model import LABELS, MODEL_PATH, WORD_PATTERN, GroundingModel, rule_features  # noqa: E402

QDIR = ROOT / "eval/data/questions"
RULES = ["rule:experience", "rule:past_you", "rule:situation", "rule:views", "rule:hypothetical",
         "rule:second_person", "rule:refers_back"]
MIN_EXPERIENCE_RECALL = 0.96


def load():
    """Every question once. Universal questions ("Tell me about yourself") repeat across files; keeping the
    repeats would put the same text in training and in a held-out group and inflate the score."""
    rows, seen = [], set()
    for path in sorted(QDIR.glob("*.json")):
        d = json.loads(path.read_text(encoding="utf-8"))
        for label, qs in d["questions"].items():
            for q in qs:
                key = re.sub(r"[^a-z0-9 ]", "", q.lower()).strip()
                if key not in seen:
                    seen.add(key)
                    rows.append((d["soc"], d["area"], label, q))
    return rows


def vectorizers():
    return (TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True, token_pattern=WORD_PATTERN),
            TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3, sublinear_tf=True))


def rule_matrix(texts):
    return csr_matrix([[1.0 if r in set(rule_features(t)) else 0.0 for r in RULES] for t in texts])


def fit(texts, y, C):
    wv, cv = vectorizers()
    X = hstack([wv.fit_transform(texts), cv.fit_transform(texts), rule_matrix(texts)]).tocsr()
    clf = LogisticRegression(C=C, max_iter=3000, class_weight="balanced").fit(X, y)
    return wv, cv, clf


def transform(wv, cv, texts):
    return hstack([wv.transform(texts), cv.transform(texts), rule_matrix(texts)]).tocsr()


def cross_validate(rows, Cs, thresholds):
    texts = [r[3] for r in rows]
    y = np.array([LABELS.index(r[2]) for r in rows])
    groups = sorted({r[0] for r in rows})
    folds = [set(groups[i::5]) for i in range(5)]
    results = []
    for C in Cs:
        P = np.zeros((len(rows), len(LABELS)))
        for held in folds:
            tr = [i for i, r in enumerate(rows) if r[0] not in held]
            te = [i for i, r in enumerate(rows) if r[0] in held]
            wv, cv, clf = fit([texts[i] for i in tr], y[tr], C)
            P[te] = clf.predict_proba(transform(wv, cv, [texts[i] for i in te]))
        for t in thresholds:
            pred = np.where(P[:, 3] >= t, 3, P.argmax(axis=1))
            rec = {LABELS[k]: float((pred[y == k] == k).mean()) for k in range(len(LABELS))}
            results.append({"C": C, "threshold": t, "accuracy": float((pred == y).mean()), "recall": rec})
    return results


def export(wv, cv, clf, threshold, meta):
    coef = clf.coef_  # (4, n_features)
    n_w, n_c = len(wv.vocabulary_), len(cv.vocabulary_)

    def block(vec, offset, n):
        inv = {i: t for t, i in vec.vocabulary_.items()}
        weights, idf = {}, {}
        for i in range(n):
            w = coef[:, offset + i]
            if np.abs(w).max() >= 0.02:  # tiny weights change nothing; dropping them keeps the file small
                weights[inv[i]] = [round(float(v), 4) for v in w]
        for i in range(n):  # every term keeps its idf: it still counts in the length normalization
            idf[inv[i]] = round(float(vec.idf_[i]), 5)
        return {"weights": weights, "idf": idf}

    rules = {r: [round(float(v), 4) for v in coef[:, n_w + n_c + j]] for j, r in enumerate(RULES)}
    return {"labels": LABELS, "experience_threshold": threshold, "bias": [round(float(v), 5) for v in clf.intercept_],
            "word": block(wv, 0, n_w), "char": block(cv, n_w, n_c), "rules": rules, "meta": meta}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cv-only", action="store_true")
    args = ap.parse_args(argv)
    rows = load()
    n_areas, n_groups = len({r[1] for r in rows}), len({r[0] for r in rows})
    print(f"{len(rows)} questions, {n_areas} job areas, {n_groups} occupation groups")
    results = cross_validate(rows, Cs=(4, 16, 32), thresholds=(0.2, 0.25, 0.3, 0.35, 0.4))
    for r in results:
        print(f"  C={r['C']:<3} threshold {r['threshold']:.2f}: accuracy {r['accuracy']:.1%}  "
              + "  ".join(f"{k} {v:.1%}" for k, v in r["recall"].items()))
    ok = [r for r in results if r["recall"]["experience"] >= MIN_EXPERIENCE_RECALL]
    best = max(ok, key=lambda r: r["accuracy"]) if ok else max(results, key=lambda r: r["recall"]["experience"])
    print(f"chosen C={best['C']} threshold {best['threshold']}: accuracy {best['accuracy']:.1%} on unseen "
          f"occupation groups, experience recall {best['recall']['experience']:.1%}")
    if args.cv_only:
        return 0
    texts = [r[3] for r in rows]
    y = np.array([LABELS.index(r[2]) for r in rows])
    wv, cv, clf = fit(texts, y, best["C"])
    meta = {"questions": len(rows), "areas": n_areas, "groups": n_groups, "C": best["C"],
            "cv": "5 folds, whole SOC major groups held out", "cv_accuracy": round(best["accuracy"], 4),
            "cv_recall": {k: round(v, 4) for k, v in best["recall"].items()}}
    MODEL_PATH.write_text(json.dumps(export(wv, cv, clf, best["threshold"], meta), separators=(",", ":"),
                                     sort_keys=True), encoding="utf-8")
    # the app's numpy version must agree with scikit-learn on every training question
    model = GroundingModel.load()
    sk = clf.predict_proba(transform(wv, cv, texts))
    ours = np.array([[model.proba(t)[lab] for lab in LABELS] for t in texts])
    print(f"saved {MODEL_PATH.relative_to(ROOT)} ({MODEL_PATH.stat().st_size // 1024} KB); "
          f"largest probability gap vs scikit-learn {np.abs(sk - ours).max():.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
