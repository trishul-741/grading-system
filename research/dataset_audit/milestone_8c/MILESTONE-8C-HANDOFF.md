# Milestone 8C handoff

**`WAITING_FOR_VERIFIED_8B_HANDOFF`**

Complete the approved 8B workflow and verify the current reference export
before preparing the handoff. The 8C CLI rechecks that same canonical
journal. Provide the pilot scope, lock and policy provenance, verified
eligibility, and sampling and privacy limitations to the authorized reviewer.

## Coordinator evidence

After `init`, record each actual approval under
`annotation_private/milestone_8c/approvals/`. Store supporting documents
separately under `approvals/evidence/`. Each review JSON has exactly
`kind`, `scope`, `reviewer_ref`, `approved_at_utc`, and `evidence`.
Use the filename without `.json` as the kind, the documented opaque
`person-<reference>`, an actual UTC decision time, and an evidence object
with a safe basename `reference` and the exact `sha256`. Keep underlying
institutional authorization, privacy review, and reviewer authority evidence.

| Review JSON | Exact scope fields |
| --- | --- |
| `handoff-review.json` | `export_event_id` from the 8B export event, `input_export_sha256` and `input_manifest_sha256` from the two exact files, and `packet_manifest_sha256` and `policy_evidence_sha256` from the 8B manifest. |
| `plan-review.json` | All handoff scope fields plus `handoff_review_sha256` of the exact review file, `plan_id` and `plan_sha256` from `analysis-plan`. |
| `analysis-review.json` | `run_id` and `analysis_manifest_sha256` from the verified 8C run and its exact manifest bytes. |

The handoff review follows the export. The scoped plan review follows
handoff approval. Analysis approval follows verified output generation.
The CLI checks checksums and scope. Document verification of actual
reviewer authority independently of these local files.

## Subsequent evaluation

After `verify-outputs` and authorized analysis review, share only the
separately approved artifacts. Use the eligible dataset view for later
categorical evaluation under that milestone's plan. Retain the complete
view and unresolved count for denominator disclosures and provenance.
Transfer the verified manifest, scope and limitations without transferring
identity mappings, keys, source archive or private evidence.
No human dataset or 8C results are available for the current handoff.
