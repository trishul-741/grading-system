"""Pure descriptive/reliability statistics; no ORM, provider, or plotting code.

The population unit is a submission. Callers aggregate repeated model scores
within submission before invoking ``agreement``. Missing data never become zero.
"""

from bisect import bisect_right
from itertools import combinations
import math
import random
import statistics


def _number(value):
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("A boolean is not a score")
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Scores must be finite numbers or null") from None
    if not math.isfinite(result):
        raise ValueError("Scores must be finite numbers or null")
    return result


def repeated_consistency(scores, *, include_pairwise=True) -> dict:
    """Sample SD/variance (ddof=1), with original 1-based pair positions."""
    values = [_number(value) for value in scores]
    present = [(index + 1, value) for index, value in enumerate(values) if value is not None]
    observed = [value for _, value in present]
    n = len(observed)
    mean = statistics.mean(observed) if n else None
    variance = statistics.variance(observed) if n >= 2 else None
    sd = math.sqrt(variance) if variance is not None else None
    return {
        "n": n, "missing": len(values) - n,
        "mean": mean, "standard_deviation": sd, "variance": variance,
        "minimum": min(observed) if n else None, "maximum": max(observed) if n else None,
        "range": max(observed) - min(observed) if n else None,
        "coefficient_of_variation": sd / mean if n >= 2 and mean > 0 else None,
        "unavailable_reasons": {
            **({"location": "No completed scores"} if not n else {}),
            **({"variance": "At least two completed repetitions are required"} if n < 2 else {}),
            **({"coefficient_of_variation": "Requires at least two scores and a positive mean"}
               if n < 2 or mean <= 0 else {}),
        },
        "pairwise_included": include_pairwise,
        "pairwise_differences": [{"first": left[0], "second": right[0],
            "difference": right[1] - left[1], "absolute_difference": abs(right[1] - left[1])}
            for left, right in combinations(present, 2)] if include_pairwise else [],
    }


def pearson(pairs) -> dict:
    n = len(pairs)
    if n < 3:
        return {"value": None, "n": n, "reason": "At least three paired submissions are required"}
    x_mean = statistics.mean(x for x, _ in pairs)
    y_mean = statistics.mean(y for _, y in pairs)
    xx = sum((x - x_mean) ** 2 for x, _ in pairs)
    yy = sum((y - y_mean) ** 2 for _, y in pairs)
    if xx == 0 or yy == 0:
        return {"value": None, "n": n, "reason": "Both score series must vary"}
    value = sum((x - x_mean) * (y - y_mean) for x, y in pairs) / math.sqrt(xx * yy)
    # Correct only floating arithmetic roundoff, never input/model scores.
    return {"value": min(1.0, max(-1.0, value)), "n": n, "reason": None}


def icc_absolute_single(pairs) -> dict:
    """ICC(A,1): two-way mixed, absolute agreement, single measurement.

    The two columns are the submission model mean and its human reference.
    The two methods are fixed, while submissions represent sampled subjects;
    results are not generalized to a population of other grading methods.
    """
    n, k = len(pairs), 2
    meta = {"n": n, "model": "two-way mixed effects (fixed methods, sampled submissions)", "type": "single measurement",
            "definition": "absolute agreement", "notation": "ICC(A,1)"}
    if n < 3:
        return {**meta, "value": None, "reason": "At least three paired submissions are required"}
    row_means = [statistics.mean(row) for row in pairs]
    column_means = [statistics.mean(row[j] for row in pairs) for j in range(k)]
    grand = statistics.mean(row_means)
    msr = k * sum((value - grand) ** 2 for value in row_means) / (n - 1)
    msc = n * sum((value - grand) ** 2 for value in column_means) / (k - 1)
    mse = sum((pairs[i][j] - row_means[i] - column_means[j] + grand) ** 2
              for i in range(n) for j in range(k)) / ((n - 1) * (k - 1))
    denominator = msr + (k - 1) * mse + k * (msc - mse) / n
    if msr == 0 or denominator <= 0:
        return {**meta, "value": None, "reason": "No estimable between-submission variation or degenerate denominator"}
    return {**meta, "value": (msr - mse) / denominator, "reason": None,
            "mean_squares": {"subjects": msr, "methods": msc, "error": mse}}


def quadratic_kappa(pairs, boundaries=None) -> dict:
    n = len(pairs)
    meta = {"n": n, "weights": "quadratic", "ordinal_boundaries": boundaries}
    if boundaries is None:
        return {**meta, "value": None, "reason": "No ordinal categories were explicitly configured"}
    edges = [_number(value) for value in boundaries]
    if (not edges or any(value is None or not 0 < value < 100 for value in edges)
            or edges != sorted(set(edges))):
        raise ValueError("Ordinal boundaries must be distinct increasing interior percentages")
    if n < 3:
        return {**meta, "value": None, "reason": "At least three paired submissions are required"}
    if any(not 0 <= value <= 100 for row in pairs for value in row):
        raise ValueError("Ordinal grading categories require scores on a 0–100 scale")
    k = len(edges) + 1
    counts = [[0] * k for _ in range(k)]
    for model, human in pairs:
        counts[bisect_right(edges, model)][bisect_right(edges, human)] += 1
    rows = [sum(row) for row in counts]
    columns = [sum(counts[i][j] for i in range(k)) for j in range(k)]
    observed = sum((i - j) ** 2 * counts[i][j] / n for i in range(k) for j in range(k))
    expected = sum((i - j) ** 2 * rows[i] * columns[j] / n ** 2
                   for i in range(k) for j in range(k))
    if expected == 0:
        return {**meta, "value": None, "reason": "Expected weighted disagreement is zero"}
    return {**meta, "value": 1 - observed / expected, "reason": None}


def _basic(pairs, tolerance):
    n = len(pairs)
    if not n:
        return {key: None for key in ("mae", "rmse", "bias", "exact_agreement", "within_tolerance_agreement")}
    differences = [model - human for model, human in pairs]
    return {
        "mae": statistics.mean(abs(value) for value in differences),
        "rmse": math.sqrt(statistics.mean(value ** 2 for value in differences)),
        "bias": statistics.mean(differences),
        "exact_agreement": sum(abs(value) <= 1e-9 for value in differences) / n,
        "within_tolerance_agreement": sum(abs(value) <= tolerance + 1e-9 for value in differences) / n,
    }


def _percentile(values, probability):
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def agreement(model_scores, human_scores, *, tolerance=5, ordinal_boundaries=None,
              bootstrap_samples=1000, bootstrap_seed=0, calculate_intervals=True) -> dict:
    """One pair per submission; deterministic percentile bootstrap on subjects."""
    if len(model_scores) != len(human_scores):
        raise ValueError("Paired score arrays must have equal lengths")
    tolerance = _number(tolerance)
    if tolerance is None or tolerance < 0:
        raise ValueError("Tolerance must be nonnegative")
    if type(bootstrap_samples) is not int or not 200 <= bootstrap_samples <= 5000:
        raise ValueError("Bootstrap repetitions must be between 200 and 5000")
    if type(bootstrap_seed) is not int:
        raise ValueError("Bootstrap seed must be an integer")
    rows = [(_number(left), _number(right)) for left, right in zip(model_scores, human_scores)]
    pairs = [(left, right) for left, right in rows if left is not None and right is not None]
    n = len(pairs)
    result = {"n": n, "missing_pairs": len(rows) - n, "tolerance": tolerance,
              "unit": "submission", **_basic(pairs, tolerance),
              "pearson": pearson(pairs), "icc": icc_absolute_single(pairs),
              "weighted_kappa": quadratic_kappa(pairs, ordinal_boundaries)}
    interval = {"method": "percentile bootstrap", "level": 0.95,
                "resampling_unit": "submission", "samples": bootstrap_samples,
                "seed": bootstrap_seed, "n": n, "intervals": {}, "reason": None}
    if not calculate_intervals:
        interval["reason"] = "Bootstrap intervals are reported for prespecified total-score endpoints only"
    elif n < 5:
        interval["reason"] = "At least five paired submissions are required; small pilots remain descriptive"
    else:
        rng = random.Random(bootstrap_seed)
        estimates = {key: [] for key in ("mae", "rmse", "bias", "exact_agreement", "within_tolerance_agreement")}
        for _ in range(bootstrap_samples):
            sample = [pairs[rng.randrange(n)] for _ in range(n)]
            values = _basic(sample, tolerance)
            for key, value in values.items():
                estimates[key].append(value)
        interval["intervals"] = {key: {"lower": _percentile(values, 0.025),
            "upper": _percentile(values, 0.975), "valid_samples": len(values)}
            for key, values in estimates.items()}
    result["confidence_intervals"] = interval
    return result
