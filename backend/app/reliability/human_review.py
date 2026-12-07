"""Versioned Phase 11C human-review outcomes and lifecycle rules."""

from dataclasses import dataclass
from enum import Enum
from uuid import UUID


REVIEW_DECISION_CONTRACT_VERSION = "human-review-11c-v1"


class HumanReviewOutcome(str, Enum):
    EVIDENCE_SUFFICIENT = "EVIDENCE_SUFFICIENT"
    EVIDENCE_INSUFFICIENT = "EVIDENCE_INSUFFICIENT"
    INCONCLUSIVE = "INCONCLUSIVE"


class ReviewState(str, Enum):
    OPEN = "OPEN"
    ASSIGNED = "ASSIGNED"
    IN_REVIEW = "IN_REVIEW"
    REVIEW_SUBMITTED = "REVIEW_SUBMITTED"
    RESOLVED = "RESOLVED"


class ReviewEventType(str, Enum):
    ASSIGNED = "ASSIGNED"
    IN_REVIEW = "IN_REVIEW"
    REVIEW_SUBMITTED = "REVIEW_SUBMITTED"
    RESOLVED = "RESOLVED"


@dataclass(frozen=True)
class ReviewWorkflowSnapshot:
    state: ReviewState
    reviewer_id: UUID | None
    review_submission_id: UUID | None


_NEXT_EVENT = {
    ReviewState.OPEN: ReviewEventType.ASSIGNED,
    ReviewState.ASSIGNED: ReviewEventType.IN_REVIEW,
    ReviewState.IN_REVIEW: ReviewEventType.REVIEW_SUBMITTED,
    ReviewState.REVIEW_SUBMITTED: ReviewEventType.RESOLVED,
}


def derive_review_state(events: tuple | list) -> ReviewWorkflowSnapshot:
    """Derive workflow state from the ordered append-only event stream."""
    if not isinstance(events, (tuple, list)):
        raise ValueError("review events must be an ordered sequence")

    state = ReviewState.OPEN
    reviewer_id = None
    review_submission_id = None
    for expected_sequence, event in enumerate(events, start=1):
        if (
            type(event.sequence) is not int
            or event.sequence != expected_sequence
            or not isinstance(event.event_type, str)
            or not isinstance(event.actor_id, UUID)
        ):
            raise ValueError("review event sequence is malformed")
        try:
            event_type = ReviewEventType(event.event_type)
        except ValueError:
            raise ValueError("review event type is unsupported") from None
        if _NEXT_EVENT.get(state) != event_type:
            raise ValueError("review events contain an invalid lifecycle transition")
        if not isinstance(event.reviewer_id, UUID):
            raise ValueError("review event has no valid assigned reviewer")

        if event_type == ReviewEventType.ASSIGNED:
            if event.review_submission_id is not None:
                raise ValueError("assignment event cannot reference a review submission")
            reviewer_id = event.reviewer_id
        elif event.reviewer_id != reviewer_id:
            raise ValueError("review event reviewer conflicts with the original assignment")
        elif event_type == ReviewEventType.REVIEW_SUBMITTED:
            if event.actor_id != reviewer_id:
                raise ValueError("review submission actor is not the assigned reviewer")
            if not isinstance(event.review_submission_id, UUID):
                raise ValueError("review-submitted event must reference a review record")
            review_submission_id = event.review_submission_id
        elif event_type == ReviewEventType.IN_REVIEW and event.actor_id != reviewer_id:
            raise ValueError("review start actor is not the assigned reviewer")
        elif event.review_submission_id is not None:
            raise ValueError("lifecycle event has an unexpected review record")

        state = ReviewState(event_type.value)

    return ReviewWorkflowSnapshot(
        state=state,
        reviewer_id=reviewer_id,
        review_submission_id=review_submission_id,
    )
