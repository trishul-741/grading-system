"""Known-value statistics; no provider, database, or optional statistics package."""

import math

import pytest

from app.reliability.metrics import (
    agreement, icc_absolute_single, pearson, quadratic_kappa, repeated_consistency,
)


def test_repeated_consistency_uses_sample_variance_and_all_pairs():
    result = repeated_consistency([1, 2, 3, 4, 5])
    assert result["n"] == 5 and result["missing"] == 0
    assert result["mean"] == 3
    assert result["variance"] == 2.5
    assert result["standard_deviation"] == pytest.approx(math.sqrt(2.5))
    assert result["coefficient_of_variation"] == pytest.approx(math.sqrt(2.5) / 3)
    assert (result["minimum"], result["maximum"], result["range"]) == (1, 5, 4)
    assert len(result["pairwise_differences"]) == 10


def test_missing_repetition_is_not_a_zero_and_pair_positions_are_preserved():
    result = repeated_consistency([10, None, 14])
    assert result["mean"] == 12 and result["missing"] == 1
    assert result["pairwise_differences"] == [{"first": 1, "second": 3, "difference": 4, "absolute_difference": 4}]


@pytest.mark.parametrize("scores,n,mean", [([], 0, None), ([None], 0, None), ([2], 1, 2)])
def test_small_repetition_samples_do_not_invent_variance(scores, n, mean):
    result = repeated_consistency(scores)
    assert result["n"] == n and result["mean"] == mean
    assert result["variance"] is None and result["standard_deviation"] is None
    assert result["coefficient_of_variation"] is None


def test_zero_mean_coefficient_of_variation_is_unavailable():
    result = repeated_consistency([0, 0, 0])
    assert result["variance"] == 0 and result["range"] == 0
    assert result["coefficient_of_variation"] is None


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), True, object()])
def test_invalid_numeric_values_are_rejected(invalid):
    with pytest.raises(ValueError):
        repeated_consistency([invalid])


def test_agreement_known_error_values():
    result = agreement([10, 20, 40], [10, 25, 30], tolerance=5)
    assert result["n"] == 3
    assert result["mae"] == 5
    assert result["rmse"] == pytest.approx(math.sqrt(125 / 3))
    assert result["bias"] == pytest.approx(5 / 3)
    assert result["exact_agreement"] == pytest.approx(1 / 3)
    assert result["within_tolerance_agreement"] == pytest.approx(2 / 3)
    assert result["confidence_intervals"]["intervals"] == {}


def test_missing_pairs_are_dropped_pairwise_and_reported():
    result = agreement([10, None, 30], [10, 20, None])
    assert result["n"] == 1 and result["missing_pairs"] == 2
    assert result["mae"] == 0
    assert result["pearson"]["value"] is None and result["icc"]["value"] is None


def test_no_pairs_produce_unavailable_errors_not_zero():
    result = agreement([None], [20])
    for key in ("mae", "rmse", "bias", "exact_agreement", "within_tolerance_agreement"):
        assert result[key] is None


def test_pearson_does_not_equal_agreement_for_a_constant_bias():
    pairs = [(10, 11), (20, 21), (30, 31)]
    assert pearson(pairs)["value"] == pytest.approx(1)
    result = agreement([10, 20, 30], [11, 21, 31])
    assert result["bias"] == -1 and result["exact_agreement"] == 0


def test_icc_absolute_agreement_known_two_way_anova_value():
    # Subject MS=200, method MS=1.5, residual MS=0, n=3,k=2.
    result = icc_absolute_single([(10, 11), (20, 21), (30, 31)])
    assert result["value"] == pytest.approx(200 / 201)
    assert result["mean_squares"] == {"subjects": 200, "methods": 1.5, "error": 0}
    assert result["definition"] == "absolute agreement"


def test_perfect_agreement_has_icc_one():
    assert icc_absolute_single([(1, 1), (2, 2), (3, 3)])["value"] == 1


def test_negative_icc_is_retained():
    result = icc_absolute_single([(1, 3), (2, 1), (3, 2)])
    assert result["value"] < 0


@pytest.mark.parametrize("pairs", [[], [(1, 1)], [(1, 1), (1, 1), (1, 1)]])
def test_undefined_icc_and_correlation_have_reasons(pairs):
    assert icc_absolute_single(pairs)["value"] is None
    assert icc_absolute_single(pairs)["reason"]
    assert pearson(pairs)["value"] is None


def test_kappa_requires_explicit_ordinal_categories():
    result = quadratic_kappa([(10, 10), (60, 60), (90, 90)])
    assert result["value"] is None and "explicitly" in result["reason"]


def test_quadratic_kappa_known_contingency_value():
    assert quadratic_kappa([(10, 10), (60, 90), (90, 60)], [50, 75])["value"] == pytest.approx(.5)
    assert quadratic_kappa([(10, 10), (60, 60), (90, 90)], [50, 75])["value"] == 1


def test_kappa_zero_expected_disagreement_is_unavailable():
    assert quadratic_kappa([(10, 10)] * 3, [50, 75])["value"] is None


@pytest.mark.parametrize("boundaries", [[], [50, 50], [75, 50], [0], [100]])
def test_invalid_ordinal_boundaries_are_rejected(boundaries):
    with pytest.raises(ValueError):
        quadratic_kappa([(10, 10)] * 3, boundaries)


def test_bootstrap_uses_submissions_and_is_reproducible():
    result = agreement([10, 20, 30, 40, 50], [13, 23, 33, 43, 53], bootstrap_samples=200, bootstrap_seed=8)
    again = agreement([10, 20, 30, 40, 50], [13, 23, 33, 43, 53], bootstrap_samples=200, bootstrap_seed=8)
    assert result == again
    ci = result["confidence_intervals"]
    assert ci["resampling_unit"] == "submission"
    assert ci["intervals"]["bias"] == {"lower": -3, "upper": -3, "valid_samples": 200}
    assert ci["intervals"]["mae"]["lower"] == ci["intervals"]["mae"]["upper"] == 3


@pytest.mark.parametrize("kwargs", [{"tolerance": -1}, {"bootstrap_samples": 20}, {"bootstrap_seed": True}])
def test_invalid_analysis_configuration_rejected(kwargs):
    with pytest.raises(ValueError):
        agreement([1], [1], **kwargs)


def test_pair_arrays_must_have_equal_lengths():
    with pytest.raises(ValueError):
        agreement([1], [])
