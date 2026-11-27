"""Seeded gradient boosting with regression stumps and an isolation forest."""
from collections import defaultdict
from datetime import datetime, timezone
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

def fit_boost(x, y, rounds, rate, depth=1):
    prior = float(np.clip(y.mean(), .001, .999))
    bias = math.log(prior / (1 - prior))
    predictions = np.full(len(y), bias)
    candidates = list(_candidate_splits(x))
    if not candidates:
        return {"bias": bias, "trees": []}
    masks = np.array([mask for _, _, mask in candidates], dtype=float)
    trees = []
    for _ in range(rounds):
        probabilities = _sigmoid(predictions)
        residual = y - probabilities
        hessian = probabilities * (1 - probabilities)
        def grow(branch, remaining):
            gradient, curvature = residual * branch, hessian * branch
            g, h = gradient.sum(), curvature.sum()
            fallback = [float(rate * g / (h + 1))]
            if not remaining or branch.sum() < 30:
                return fallback
            left_g, left_h = masks @ gradient, masks @ curvature
            count = masks @ branch
            gain = left_g ** 2 / (left_h + 1) + (g - left_g) ** 2 / (h - left_h + 1) - g ** 2 / (h + 1)
            gain[(count < 15) | (branch.sum() - count < 15)] = -np.inf
            best = int(gain.argmax())
            if gain[best] <= 1e-8:
                return fallback
            column, cut, mask = candidates[best]
            return [column, cut, grow(branch & mask, remaining - 1), grow(branch & ~mask, remaining - 1)]
        tree = grow(np.ones(len(y), dtype=bool), depth)
        trees.append(tree)
        predictions += _tree_scores(tree, x)
    return {"bias": bias, "trees": trees}

def _tree_scores(tree, x):
    if len(tree) == 1:
        return tree[0]
    column, cut, left, right = tree
    return np.where(x[:, column] <= cut, _tree_scores(left, x), _tree_scores(right, x))

def boost_scores(model, x):
    score = np.full(len(x), model["bias"])
    for column, cut, left, right in model.get("stumps", ()):
        score += np.where(x[:, column] <= cut, left, right)
    for tree in model.get("trees", ()):
        score += _tree_scores(tree, x)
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
    order = np.argsort(-scores, kind="stable")
    descending = scores[order]
    ends = np.r_[np.flatnonzero(np.diff(descending)), len(descending) - 1]
    positive = np.cumsum(y[order])[ends]
    total_positive = y.sum()
    best = max(range(len(ends)), key=lambda index: (
        2 * positive[index] / (ends[index] + 1 + total_positive),
        positive[index] / (ends[index] + 1), descending[ends[index]]))
    return float(descending[ends[best]])

def split(rows, train_fraction, validation_fraction):
    groups = defaultdict(list)
    for row in rows:
        stamp = datetime.fromisoformat(row["as_of"])
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        groups[row["case"]].append((stamp, row))
    for case, values in groups.items():
        if len({stamp for stamp, _ in values}) != 1:
            raise ValueError(f"Expected one cut-off per case: {case}")
    stamped = [pair for group in groups.values() for pair in group]
    times = sorted({stamp for stamp, _ in stamped})
    a, b = int(len(times) * train_fraction), int(len(times) * (train_fraction + validation_fraction))
    if not 0 < a < b < len(times):
        raise ValueError("Three nonempty chronological blocks are required.")
    return [[row for stamp, row in stamped if stamp in group]
            for group in map(set, (times[:a], times[a:b], times[b:]))]

def fit_and_evaluate(config, rows=None, previous=None):
    params = config["ml"]
    train, validation, test = split(list(generate(config) if rows is None else rows),
                                    params["train_fraction"], params["validation_fraction"])
    def arrays(records):
        return (np.array([row["features"] for row in records], dtype=float),
                np.array([row["label"] for row in records], dtype=int))
    x, y = arrays(train)
    xv, yv = arrays(validation)
    xt, yt = arrays(test)
    if any(values.shape[1] != len(FEATURES) or not np.isfinite(values).all() for values in (x, xv, xt)):
        raise ValueError("All training rows must match the current finite feature schema.")
    if len(np.unique(y)) != 2 or len(np.unique(yv)) != 2:
        raise ValueError("Training and validation each need both labels.")
    candidates = []
    for depth in (1, 2):
        candidate = fit_boost(x, y, params["boost_rounds"], params["learning_rate"], depth)
        values = boost_scores(candidate, xv)
        stats = metrics(yv, values, _threshold(yv, values))
        candidates.append((stats["f1"], stats["pr_auc_average_precision"], -depth, candidate))
    _, _, depth, boost = max(candidates, key=lambda value: value[:3])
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
    if previous:
        columns = [FEATURES.index(name) for name in previous["features"]]
        cutoff = previous["thresholds"]["gradient_boosting"]
        results["previous_gradient_boosting"] = {"test": metrics(
            yt, boost_scores(previous["gradient_boosting"], xt[:, columns]), cutoff)}
    return ({"schema_version": 2, "features": list(FEATURES), "gradient_boosting": boost,
             "isolation_forest": anomaly, "thresholds": thresholds, "seed": config["seed"]},
            {"data": "independent synthetic case groups", "metrics": results, "selected_boost_depth": -depth,
             "split": {name: {"accounts": len(block), "cases": len({r["case"] for r in block}),
                              "start": min(r["as_of"] for r in block), "end": max(r["as_of"] for r in block)}
                       for name, block in zip(("train", "validation", "test"), (train, validation, test))}})

def apply_model(model, risk):
    columns = model.get("features", [])
    if not columns or any(name not in FEATURES for name in columns):
        raise ValueError("Model feature schema does not match this version.")
    if not risk:
        return
    x = np.array([row["features"] for row in risk], dtype=float)[:, [FEATURES.index(name) for name in columns]]
    boost = boost_scores(model["gradient_boosting"], x)
    anomaly = isolation_scores(model["isolation_forest"], x)
    for row, probability, oddity in zip(risk, boost, anomaly):
        row["ml"] = {"synthetic_boost_score": float(probability),
                     "isolation_score": float(oddity), "thresholds": model["thresholds"],
                     "triage": bool(probability >= model["thresholds"]["gradient_boosting"])}
        precision = model.get("precision_evaluation")
        if precision:
            row["ml"]["precision_first"] = bool(probability >= precision["validation"]["threshold"])
