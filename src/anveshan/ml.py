"""Seeded gradient boosting with regression stumps and an isolation forest."""
from collections import defaultdict
import math

import numpy as np

from .risk import FEATURES
from .synthetic import generate

def _sigmoid(values):
    return 1 / (1 + np.exp(-np.clip(values, -35, 35)))

def _candidate_splits(x):
    for column in range(x.shape[1]):
        for cut in np.unique(np.quantile(x[:, column], np.linspace(.05, .95, 15))):
            mask = x[:, column] <= cut
            if min(mask.sum(), (~mask).sum()) >= 12:
                yield column, float(cut), mask

def fit_boost(x, y, rounds, rate):
    prior = float(np.clip(y.mean(), .001, .999))
    bias = math.log(prior / (1 - prior))
    predictions = np.full(len(y), bias)
    candidates = list(_candidate_splits(x))
    if not candidates:
        return {"bias": bias, "stumps": []}
    masks = np.array([mask for _, _, mask in candidates], dtype=float)
    stumps = []
    for _ in range(rounds):
        probabilities = _sigmoid(predictions)
        residual = y - probabilities
        hessian = probabilities * (1 - probabilities)
        left_gradient, left_hessian = masks @ residual, masks @ hessian
        right_gradient, right_hessian = residual.sum() - left_gradient, hessian.sum() - left_hessian
        gains = left_gradient ** 2 / (left_hessian + 1) + right_gradient ** 2 / (right_hessian + 1)
        best = int(gains.argmax())
        if gains[best] < 1e-8:
            break
        column, cut, mask = candidates[best]
        left = float(rate * left_gradient[best] / (left_hessian[best] + 1))
        right = float(rate * right_gradient[best] / (right_hessian[best] + 1))
        stumps.append([column, cut, left, right])
        predictions += np.where(mask, left, right)
    return {"bias": bias, "stumps": stumps}

def boost_scores(model, x):
    score = np.full(len(x), model["bias"])
    for column, cut, left, right in model["stumps"]:
        score += np.where(x[:, column] <= cut, left, right)
    return _sigmoid(score)

def _tree(values, depth, limit, rng):
    count = len(values)
    if count <= 1 or depth >= limit:
        return [count]
    low, high = values.min(axis=0), values.max(axis=0)
    active = np.flatnonzero(high > low)
    if not len(active):
        return [count]
    column = int(rng.choice(active))
    cut = float(rng.uniform(low[column], high[column]))
    mask = values[:, column] <= cut
    return [column, cut, _tree(values[mask], depth + 1, limit, rng),
            _tree(values[~mask], depth + 1, limit, rng)]

def fit_isolation(x, trees, sample, seed):
    rng = np.random.default_rng(seed)
    sample = min(sample, len(x))
    limit = math.ceil(math.log2(max(2, sample)))
    return {"sample": sample, "trees": [_tree(x[rng.choice(len(x), sample, replace=False)],
                                               0, limit, rng) for _ in range(trees)]}

def _adjustment(count):
    if count < 2:
        return 0
    if count == 2:
        return 1
    return 2 * (math.log(count - 1) + .5772156649) - 2 * (count - 1) / count

def _length(tree, row):
    depth = 0
    while len(tree) != 1:
        column, cut, left, right = tree
        tree = left if row[column] <= cut else right
        depth += 1
    return depth + _adjustment(tree[0])

def isolation_scores(model, x):
    scale = max(_adjustment(model["sample"]), 1)
    return np.array([2 ** (-sum(_length(tree, row) for tree in model["trees"])
                          / (len(model["trees"]) * scale)) for row in x])

def metrics(y, scores, threshold):
    labels, predicted = np.asarray(y, dtype=bool), np.asarray(scores) >= threshold
    tp = int((labels & predicted).sum())
    fp = int((~labels & predicted).sum())
    fn = int((labels & ~predicted).sum())
    tn = len(labels) - tp - fp - fn
    p, r = tp / max(tp + fp, 1), tp / max(tp + fn, 1)
    ordered = np.argsort(-np.asarray(scores), kind="stable")
    sorted_scores = np.asarray(scores)[ordered]
    bins = np.r_[np.flatnonzero(np.diff(sorted_scores)), len(y) - 1] if len(y) else []
    hit = np.cumsum(labels[ordered])[bins] if len(y) else np.array([])
    recall = hit / max(int(labels.sum()), 1)
    ap = float(np.sum(np.diff(np.r_[0, recall]) * hit / (np.asarray(bins) + 1))) if len(y) else 0
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0,
            "pr_auc_average_precision": ap, "confusion": [[tn, fp], [fn, tp]],
            "positive_count": int(labels.sum()), "count": len(labels), "threshold": float(threshold)}

def _threshold(y, scores):
    choices = [(metrics(y, scores, value), value) for value in np.unique(scores)]
    return float(max(choices, key=lambda pair: (pair[0]["f1"], pair[0]["precision"], pair[1]))[1])

def split(rows, train_fraction, validation_fraction):
    groups = defaultdict(list)
    for row in rows:
        groups[row["case"]].append(row)
    for case, values in groups.items():
        if len({row["as_of"] for row in values}) != 1:
            raise ValueError(f"Expected one cut-off per case: {case}")
    times = sorted({row["as_of"] for row in rows})
    a, b = int(len(times) * train_fraction), int(len(times) * (train_fraction + validation_fraction))
    if not 0 < a < b < len(times):
        raise ValueError("Three nonempty chronological blocks are required.")
    return [[row for row in rows if row["as_of"] in set(group)]
            for group in (times[:a], times[a:b], times[b:])]

def fit_and_evaluate(config, rows=None):
    params = config["ml"]
    train, validation, test = split(list(generate(config) if rows is None else rows),
                                    params["train_fraction"], params["validation_fraction"])
    def arrays(records):
        return (np.array([row["features"] for row in records], dtype=float),
                np.array([row["label"] for row in records], dtype=int))
    x, y = arrays(train)
    xv, yv = arrays(validation)
    xt, yt = arrays(test)
    if len(np.unique(y)) != 2 or len(np.unique(yv)) != 2:
        raise ValueError("Training and validation each need both labels.")
    boost = fit_boost(x, y, params["boost_rounds"], params["learning_rate"])
    anomaly = fit_isolation(x[y == 0], params["isolation_trees"],
                            params["isolation_sample"], config["seed"])
    def scores(values):
        return {"gradient_boosting": boost_scores(boost, values),
                "isolation_forest": isolation_scores(anomaly, values),
                "written_rules": values[:, FEATURES.index("rule_score")]}
    validation_scores, test_scores = scores(xv), scores(xt)
    thresholds = {key: _threshold(yv, values) for key, values in validation_scores.items()}
    results = {key: {"validation": metrics(yv, validation_scores[key], cutoff),
                     "test": metrics(yt, test_scores[key], cutoff)}
               for key, cutoff in thresholds.items()}
    return ({"schema_version": 1, "features": list(FEATURES), "gradient_boosting": boost,
             "isolation_forest": anomaly, "thresholds": thresholds, "seed": config["seed"]},
            {"data": "independent synthetic case groups", "metrics": results,
             "split": {name: {"accounts": len(block), "cases": len({r["case"] for r in block}),
                              "start": min(r["as_of"] for r in block), "end": max(r["as_of"] for r in block)}
                       for name, block in zip(("train", "validation", "test"), (train, validation, test))}})

def apply_model(model, risk):
    if model.get("features") != list(FEATURES):
        raise ValueError("Model feature schema does not match this version.")
    if not risk:
        return
    x = np.array([row["features"] for row in risk], dtype=float)
    boost = boost_scores(model["gradient_boosting"], x)
    anomaly = isolation_scores(model["isolation_forest"], x)
    for row, probability, oddity in zip(risk, boost, anomaly):
        row["ml"] = {"synthetic_boost_score": float(probability),
                     "isolation_score": float(oddity), "thresholds": model["thresholds"],
                     "triage": bool(probability >= model["thresholds"]["gradient_boosting"])}
