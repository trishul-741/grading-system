"""Small synthetic fixtures for the initial categorical evaluator."""

from copy import deepcopy

import pytest

from research.dataset_audit.milestone_9.evaluation import evaluate_categorical

_UNSET = object()


def evaluate(predictions, references):
    return evaluate_categorical(predictions, references, synthetic=True)


def reference(annotation_id, criterion_name, label="A", *, eligible=True, unresolved=False,
              final_status="AGREEMENT", e1_status="COMPLETED", e2_status="COMPLETED",
              e1_label=_UNSET, e2_label=_UNSET):
    e1_label = label if e1_label is _UNSET else e1_label
    e2_label = label if e2_label is _UNSET else e2_label
    return {
        "annotation_id": annotation_id,
        "criterion_name": criterion_name,
        "agreement_status": "AGREEMENT" if (
            e1_status == e2_status == "COMPLETED" and e1_label == e2_label
        ) else "DISAGREEMENT",
        "final_reference_label": label,
        "final_adjudication_status": final_status,
        "unresolved": unresolved,
        "eligible": eligible,
        "E1_label": e1_label,
        "E1_status": e1_status,
        "E2_label": e2_label,
        "E2_status": e2_status,
    }


def prediction(annotation_id, criterion_name, label):
    return {"annotation_id": annotation_id, "criterion_name": criterion_name, "label": label}


def test_perfect_categorical_agreement():
    references = [reference("AN-01", "Logic", "A"), reference("AN-02", "Tests", "C")]
    predictions = [prediction("AN-01", "Logic", "A"), prediction("AN-02", "Tests", "C")]

    result = evaluate(predictions, references)

    assert result["evaluation_status"] == "SYNTHETIC_TEST_ONLY"
    assert result["synthetic"] is True
    assert result["complete_prediction_coverage"] is True
    assert result["evaluated_count"] == 2
    assert result["agreement_count"] == 2
    assert result["disagreement_count"] == 0
    assert result["exact_agreement"] == 1


def test_disagreement_is_reported_without_numeric_grade_conversion():
    refs = [reference("AN-01", "Logic", "A"), reference("AN-02", "Tests", "C")]
    preds = [prediction("AN-01", "Logic", "B"), prediction("AN-02", "Tests", "C")]

    result = evaluate(preds, refs)

    assert result["agreement_count"] == 1
    assert result["disagreement_count"] == 1
    assert result["exact_agreement"] == 0.5
    assert result["confusion_matrix"]["B"]["A"] == 1
    assert set(result["confusion_matrix"]) == {"A", "B", "C"}
    assert "grade" not in result and "marks" not in result


def test_duplicate_prediction_keys_are_rejected_even_when_equal():
    refs = [reference("AN-01", "Logic")]
    preds = [prediction("AN-01", "Logic", "A"), prediction("AN-01", "Logic", "A")]

    with pytest.raises(ValueError, match="Duplicate prediction key"):
        evaluate(preds, refs)


def test_missing_prediction_key_is_reported_and_partial_metrics_are_not_computed():
    refs = [reference("AN-01", "Logic"), reference("AN-02", "Tests", "C")]

    result = evaluate([prediction("AN-01", "Logic", "A")], refs)

    assert result["complete_prediction_coverage"] is False
    assert result["missing_prediction_keys"] == [["AN-02", "Tests"]]
    assert result["unexpected_prediction_keys"] == []
    assert result["evaluated_count"] == 0
    assert result["agreement_count"] is None
    assert result["exact_agreement"] is None


def test_unexpected_prediction_key_is_reported_and_partial_metrics_are_not_computed():
    refs = [reference("AN-01", "Logic")]
    preds = [prediction("AN-01", "Logic", "A"), prediction("AN-99", "Logic", "B")]

    result = evaluate(preds, refs)

    assert result["complete_prediction_coverage"] is False
    assert result["missing_prediction_keys"] == []
    assert result["unexpected_prediction_keys"] == [["AN-99", "Logic"]]
    assert result["confusion_matrix"] is None


@pytest.mark.parametrize("bad_label", ["D", "a", "", 1, None])
def test_invalid_prediction_labels_are_rejected(bad_label):
    with pytest.raises(ValueError, match="prediction label"):
        evaluate([prediction("AN-01", "Logic", bad_label)], [reference("AN-01", "Logic")])


def test_invalid_reference_labels_are_rejected():
    invalid = reference("AN-01", "Logic")
    invalid["final_reference_label"] = "D"

    with pytest.raises(ValueError, match="final_reference_label"):
        evaluate([prediction("AN-01", "Logic", "A")], [invalid])


def test_unresolved_reference_is_explicitly_excluded():
    refs = [
        reference("AN-01", "Logic", "A"),
        reference("AN-02", "Logic", None, eligible=False, unresolved=True, final_status="UNRESOLVED",
                  e1_status="NOT_RATEABLE", e2_status="COMPLETED", e1_label=None, e2_label="B"),
    ]
    preds = [prediction("AN-01", "Logic", "A"), prediction("AN-02", "Logic", "C")]

    result = evaluate(preds, refs)

    assert result["unresolved_reference_count"] == 1
    assert result["excluded_for_ineligible_reference"] == 1
    assert result["eligible_reference_count"] == result["evaluated_count"] == 1
    assert result["agreement_count"] == 1


def test_not_rateable_peer_is_preserved_and_adjudicated_reference_remains_eligible():
    refs = [reference(
        "AN-01", "Logic", "B", final_status="ADJUDICATED", e1_status="NOT_RATEABLE",
        e2_status="COMPLETED", e1_label=None, e2_label="A",
    )]

    result = evaluate([prediction("AN-01", "Logic", "B")], refs)

    assert result["reference_rows_with_unrateable_peer"] == 1
    assert result["unrateable_peer_assessments"] == 1
    assert result["eligible_reference_count"] == result["evaluated_count"] == 1
    assert result["agreement_count"] == 1


def test_input_order_does_not_change_results():
    refs = [reference("AN-01", "Logic"), reference("AN-02", "Tests", "C")]
    preds = [prediction("AN-01", "Logic", "B"), prediction("AN-02", "Tests", "C")]

    forward = evaluate(preds, refs)
    reversed_result = evaluate(reversed(preds), reversed(refs))

    assert reversed_result == forward


def test_repeated_execution_is_deterministic():
    refs = [reference("AN-01", "Logic"), reference("AN-02", "Tests", "C")]
    preds = [prediction("AN-01", "Logic", "A"), prediction("AN-02", "Tests", "B")]

    assert evaluate(preds, refs) == evaluate(preds, refs)


def test_empty_inputs_produce_no_agreement_rate():
    result = evaluate([], [])

    assert result["complete_prediction_coverage"] is True
    assert result["reference_record_count"] == 0
    assert result["evaluated_count"] == 0
    assert result["agreement_count"] == 0
    assert result["disagreement_count"] == 0
    assert result["exact_agreement"] is None


def test_evaluation_does_not_mutate_caller_records():
    refs = [reference("AN-01", "Logic")]
    preds = [prediction("AN-01", "Logic", "A")]
    refs_before, preds_before = deepcopy(refs), deepcopy(preds)

    evaluate(preds, refs)

    assert refs == refs_before
    assert preds == preds_before


def test_duplicate_reference_keys_and_inconsistent_reference_states_fail_closed():
    refs = [reference("AN-01", "Logic"), reference("AN-01", "Logic")]
    with pytest.raises(ValueError, match="Duplicate reference key"):
        evaluate([prediction("AN-01", "Logic", "A")], refs)

    invalid = reference("AN-01", "Logic", None, eligible=False, unresolved=True, final_status="UNRESOLVED",
                        e1_status="NOT_RATEABLE", e2_status="COMPLETED", e1_label=None, e2_label="B")
    invalid["eligible"] = True
    with pytest.raises(ValueError, match="unresolved and eligible"):
        evaluate([prediction("AN-01", "Logic", "A")], [invalid])

    unresolved_agreement = reference(
        "AN-01", "Logic", None, eligible=False, unresolved=True, final_status="UNRESOLVED",
        e1_label="A", e2_label="A",
    )
    with pytest.raises(ValueError, match="inconsistent unresolved outcome"):
        evaluate([prediction("AN-01", "Logic", "A")], [unresolved_agreement])


def test_real_evaluation_is_not_enabled_by_this_synthetic_only_module():
    with pytest.raises(TypeError):
        evaluate_categorical([], [])

    with pytest.raises(ValueError, match="not enabled"):
        evaluate_categorical([], [], synthetic=False)
    for synthetic in (1, "true", None):
        with pytest.raises(ValueError, match="not enabled"):
            evaluate_categorical([], [], synthetic=synthetic)
