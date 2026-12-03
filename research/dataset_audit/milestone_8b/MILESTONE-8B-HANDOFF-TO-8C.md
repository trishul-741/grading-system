# Milestone 8B handoff to 8C

**Live handoff is pending research approval and actual annotation.** The tooling
is ready for verification against authorized, complete, independently acquired
peer locks and any required adjudication. Synthetic tests are software evidence.

The proposed policy `v1.2-agreed-or-adjudicated-retain-unresolved-v1` requires
explicit research review before export. Exact equal completed A/B/C labels are
eligible as AGREEMENT. A disputed criterion is eligible only after a reasoned,
locked ADJUDICATED A/B/C decision. Retain UNRESOLVED rows in the private audit
dataset with null reference labels and `eligible: false`. Preserve any
NOT_RATEABLE as an independent null category with its explicit status and
rationale. A missing or invalid criterion blocks the entire export.

Eligibility review JSON has exactly `policy`, `packet_manifest_sha256`,
`reviewer_ref`, `approved_at_utc` and a separate checksum reference
`review_evidence`. If a reviewer requires a different rule, pause export and
version the reviewed policy before implementation.

The coordinator reviews the private `reference.jsonl` and
`reference_manifest.json` together, verifies the reconstruction, checks
free-text privacy and transfers only the approved materials under the
institutional policy. Provide relevant receipt IDs and methodological context.
Keep source mappings, evaluator identities, keys, approval records and the raw
packet archive in coordinator custody. Until an actual export and handoff are
verified, 8C has no human reference dataset from this workflow.

The 300 criterion rows describe 50 source groups on one programming problem.
The design is label-informed diversity sampling. Report that sampling design
and retain unresolved cases in the denominator disclosures. Publisher labels
remain outside the human reference workflow. This export contains categorical
judgments, with no numeric marks or computed student grades.
