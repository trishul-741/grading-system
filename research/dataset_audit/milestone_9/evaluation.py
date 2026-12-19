"""Deterministic categorical evaluation against the verified Milestone 8C schema.

Reference inputs are rows from the 8C reference export (or a projection that
retains the fields listed in :func:`evaluate_categorical`). The caller must
first verify the export and its manifest with the Milestone 8C handoff tools.
Predictions contain ``annotation_id``, ``criterion_name``, and an A/B/C
``label``. Every reference key, including unresolved keys, requires exactly
one prediction. Agreement is calculated only for rows marked eligible by the
reviewed 8B policy; unresolved rows remain explicitly excluded.

This initial implementation is deliberately restricted to synthetic fixtures.
It does not load private artifacts, validate export checksums, or map categories
to numeric grades.
"""

from collections.abc import Iterable, Mapping
from typing import Any

from ..milestone_8c.reference import LABELS

_REFERENCE_FIELDS = {
    "annotation_id",
    "criterion_name",
    "agreement_status",
    "final_reference_label",
    "final_adjudication_status",
    "unresolved",
    "eligible",
    "E1_label",
    "E1_status",
    "E2_label",
    "E2_status",
}
_PREDICTION_FIELDS = {"annotation_id", "criterion_name", "label"}
_PEER_STATUSES = {"COMPLETED", "NOT_RATEABLE"}
_FINAL_STATUSES = {"AGREEMENT", "ADJUDICATED", "UNRESOLVED"}


def _key(record: Mapping[str, Any], *, kind: str) -> tuple[str, str]:
    annotation_id = record.get("annotation_id")
    criterion_name = record.get("criterion_name")
    if not isinstance(annotation_id, str) or not annotation_id:
        raise ValueError(f"{kind} annotation_id must be a non-empty string")
    if not isinstance(criterion_name, str) or not criterion_name:
        raise ValueError(f"{kind} criterion_name must be a non-empty string")
    return annotation_id, criterion_name


def _label(value: Any, *, field: str, allow_none: bool = False) -> str | None:
    if allow_none and value is None:
        return None
    if not isinstance(value, str) or value not in LABELS:
        raise ValueError(f"{field} must be one of {', '.join(LABELS)}"
                         + (" or null" if allow_none else ""))
    return value


def _validate_reference(record: Mapping[str, Any], key: tuple[str, str]) -> None:
    missing = _REFERENCE_FIELDS - record.keys()
    if missing:
        raise ValueError(f"Reference {key!r} is missing required fields: {', '.join(sorted(missing))}")

    e1_status, e2_status = record["E1_status"], record["E2_status"]
    if (not isinstance(e1_status, str) or e1_status not in _PEER_STATUSES
            or not isinstance(e2_status, str) or e2_status not in _PEER_STATUSES):
        raise ValueError(f"Reference {key!r} has an invalid peer rateability status")
    e1_label = _label(record["E1_label"], field="E1_label", allow_none=e1_status == "NOT_RATEABLE")
    e2_label = _label(record["E2_label"], field="E2_label", allow_none=e2_status == "NOT_RATEABLE")
    if (e1_status == "NOT_RATEABLE") != (e1_label is None):
        raise ValueError(f"Reference {key!r} has inconsistent E1 rateability and label")
    if (e2_status == "NOT_RATEABLE") != (e2_label is None):
        raise ValueError(f"Reference {key!r} has inconsistent E2 rateability and label")

    agreement_status = record["agreement_status"]
    expected_agreement = (
        "AGREEMENT"
        if e1_status == e2_status == "COMPLETED" and e1_label == e2_label
        else "DISAGREEMENT"
    )
    if agreement_status != expected_agreement:
        raise ValueError(f"Reference {key!r} has inconsistent peer agreement status")

    final_status = record["final_adjudication_status"]
    eligible, unresolved = record["eligible"], record["unresolved"]
    if (not isinstance(final_status, str) or final_status not in _FINAL_STATUSES
            or type(eligible) is not bool or type(unresolved) is not bool):
        raise ValueError(f"Reference {key!r} has invalid final status or eligibility flags")
    if unresolved != (final_status == "UNRESOLVED") or eligible == unresolved:
        raise ValueError(f"Reference {key!r} has inconsistent unresolved and eligible flags")

    final_label = _label(record["final_reference_label"], field="final_reference_label", allow_none=True)
    if final_status == "AGREEMENT":
        if (agreement_status != "AGREEMENT" or final_label != e1_label
                or not eligible or unresolved):
            raise ValueError(f"Reference {key!r} has an inconsistent agreement outcome")
    elif final_status == "ADJUDICATED":
        if agreement_status != "DISAGREEMENT" or final_label is None or not eligible or unresolved:
            raise ValueError(f"Reference {key!r} has an inconsistent adjudicated outcome")
    elif (agreement_status != "DISAGREEMENT" or final_label is not None
            or eligible or not unresolved):
        raise ValueError(f"Reference {key!r} has an inconsistent unresolved outcome")


def _index(
    records: Iterable[Mapping[str, Any]],
    *,
    kind: str,
) -> dict[tuple[str, str], Mapping[str, Any]]:
    indexed = {}
    for record in records:
        if not isinstance(record, Mapping):
            raise ValueError(f"Every {kind.lower()} record must be a mapping")
        key = _key(record, kind=kind)
        if key in indexed:
            raise ValueError(f"Duplicate {kind.lower()} key: {key!r}")
        indexed[key] = record
    return indexed


def evaluate_categorical(
    predictions: Iterable[Mapping[str, Any]],
    references: Iterable[Mapping[str, Any]],
    *,
    synthetic: bool,
) -> dict[str, Any]:
    """Compare synthetic A/B/C predictions with verified 8C reference rows.

    The reference key is ``(annotation_id, criterion_name)``. Predictions
    must cover all reference keys, including unresolved records; extra
    prediction keys are reported. On incomplete coverage the function returns
    key diagnostics and null metrics rather than computing partial agreement.
    Duplicate keys and invalid labels/reference states raise ``ValueError``.

    Agreement is exact categorical agreement over eligible reference rows only.
    The reviewed 8B eligibility flag is authoritative: unresolved rows are
    excluded, while an adjudicated row remains eligible even if a peer marked
    their annotation NOT_RATEABLE. Such peer rateability is reported separately.
    The function cannot be used for real data in this initial synthetic-only
    milestone.
    """
    if synthetic is not True:
        raise ValueError("Real empirical evaluation is not enabled; use synthetic=True")

    reference_by_key = _index(references, kind="Reference")
    prediction_by_key = _index(predictions, kind="Prediction")
    for key, record in reference_by_key.items():
        _validate_reference(record, key)
    for key, record in prediction_by_key.items():
        missing = _PREDICTION_FIELDS - record.keys()
        if missing:
            raise ValueError(f"Prediction {key!r} is missing required fields: {', '.join(sorted(missing))}")
        _label(record["label"], field="prediction label")

    reference_keys = set(reference_by_key)
    prediction_keys = set(prediction_by_key)
    missing_keys = sorted(reference_keys - prediction_keys)
    unexpected_keys = sorted(prediction_keys - reference_keys)
    complete = not missing_keys and not unexpected_keys

    eligible_keys = sorted(key for key, row in reference_by_key.items() if row["eligible"])
    unresolved_count = sum(row["unresolved"] for row in reference_by_key.values())
    unrateable_rows = [
        row for row in reference_by_key.values()
        if row["E1_status"] == "NOT_RATEABLE" or row["E2_status"] == "NOT_RATEABLE"
    ]
    confusion = {predicted: {reference: 0 for reference in LABELS} for predicted in LABELS}
    agreement_count = 0
    if complete:
        for key in eligible_keys:
            predicted = prediction_by_key[key]["label"]
            reference = reference_by_key[key]["final_reference_label"]
            confusion[predicted][reference] += 1
            agreement_count += predicted == reference

    evaluated_count = len(eligible_keys) if complete else 0
    return {
        "evaluation_status": "SYNTHETIC_TEST_ONLY",
        "synthetic": True,
        "label_set": list(LABELS),
        "identity_fields": ["annotation_id", "criterion_name"],
        "complete_prediction_coverage": complete,
        "reference_record_count": len(reference_by_key),
        "prediction_record_count": len(prediction_by_key),
        "missing_prediction_keys": [list(key) for key in missing_keys],
        "unexpected_prediction_keys": [list(key) for key in unexpected_keys],
        "eligible_reference_count": len(eligible_keys),
        "unresolved_reference_count": unresolved_count,
        "reference_rows_with_unrateable_peer": len(unrateable_rows),
        "unrateable_peer_assessments": sum(
            row["E1_status"] == "NOT_RATEABLE" for row in unrateable_rows
        ) + sum(row["E2_status"] == "NOT_RATEABLE" for row in unrateable_rows),
        "excluded_for_ineligible_reference": unresolved_count,
        "evaluated_count": evaluated_count,
        "agreement_count": agreement_count if complete else None,
        "disagreement_count": evaluated_count - agreement_count if complete else None,
        "exact_agreement": agreement_count / evaluated_count if complete and evaluated_count else None,
        "confusion_matrix": confusion if complete else None,
    }
