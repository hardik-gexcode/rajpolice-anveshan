"""Evaluate a precision-first referral policy with a frozen model."""
import numpy as np

from .ml import boost_scores, metrics, split
from .synthetic import generate

def assess(config, model, *, target=.95, minimum_alerts=20, test_seed=51723):
    if config["seed"] == test_seed:
        raise ValueError("Use a separate seed for the frozen holdout.")
    params = config["ml"]
    _, validation, _ = split(list(generate(config)), params["train_fraction"], params["validation_fraction"])
    _, _, holdout = split(list(generate(config | {"seed": test_seed})),
                           params["train_fraction"], params["validation_fraction"])
    def score(rows):
        x = np.asarray([row["features"] for row in rows], dtype=float)
        y = np.asarray([row["label"] for row in rows], dtype=int)
        return y, boost_scores(model["gradient_boosting"], x)
    y, scores = score(validation)
    results = [metrics(y, scores, cutoff) for cutoff in np.unique(scores)]
    eligible = [stats for stats in results if stats["confusion"][0][1] + stats["confusion"][1][1] >= minimum_alerts]
    target_choices = [stats for stats in eligible if stats["precision"] >= target]
    if not eligible:
        raise ValueError("Validation has insufficient alert support.")
    selected = max(target_choices, key=lambda stats: (stats["recall"], stats["precision"], stats["threshold"])) if target_choices else max(
        eligible, key=lambda stats: (stats["precision"], stats["recall"], stats["threshold"]))
    labels, held_scores = score(holdout)
    return {"target": target, "minimum_validation_alerts": minimum_alerts, "validation_reached_target": bool(target_choices),
            "test_seed": test_seed, "validation": selected, "precision_first": metrics(labels, held_scores, selected["threshold"]),
            "standard": metrics(labels, held_scores, model["thresholds"]["gradient_boosting"]),
            "dataset": "Independent synthetic case groups. Threshold selected on validation before scoring a fresh holdout."}
