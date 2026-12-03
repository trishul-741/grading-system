# Milestone 8B approval register

The live register is initialized in
`annotation_private/milestone_8b/approvals/register.json`. All entries start
PENDING with empty evidence, reviewer and decision time. `registry.json`
contains the four blank role slots. These files and all supporting documents
belong in the coordinator-only area.

| ID | Mandatory approval |
| --- | --- |
| `research_rights` | Research rights and permitted dataset use |
| `institutional_privacy` | Student privacy, consent, de-identification and institutional review |
| `coordinator` | Authorized research coordinator |
| `e1` | E1 identity, qualifications and approval |
| `e2` | E2 identity, qualifications and approval |
| `adjudicator` | Adjudicator identity, qualifications and approval |
| `conflicts` | Conflict-of-interest declarations |
| `prior_exposure` | Prior exposure declarations |
| `manual_privacy` | Manual privacy review of each of the 50 sources |
| `calibration_material` | Calibration material permission and approval |
| `calibration_overlap` | Calibration overlap and contamination review |
| `calibration_memo` | Calibration completion and approved interpretation memo |
| `packet_integrity` | Final packet integrity review |
| `evaluator_access` | Tested evaluator-specific access and secure handoff |
| `retention` | Retention and deletion policy |
| `incident_response` | Incident response procedure |
| `release` | Explicit coordinator authorization for this scope |

Every decision records its identifier as the decision key, the approval item,
status, opaque reviewer reference, UTC decision time, evidence and notes.
APPROVED is the only status that satisfies a mandatory item. PENDING, REJECTED,
NOT_APPLICABLE, missing items and conflicting data all block release. Use
`person-<opaque>` reviewer/person references in the forms. Actual identities
remain in the restricted evidence records under the approved retention policy.

An evidence reference has exactly `reference` and `sha256` fields. Use a safe
basename under `approvals/evidence/` and the SHA-256 of the complete evidence
document. Retain prior evidence under versioned filenames. Documents can have
institutionally required signatures or references. The CLI checks local bytes,
timestamps and scope. The coordinator must independently verify authority and
authenticity through the institution and record that verification.

The private role registry records the role, a distinct `R-` ID with 16 lowercase
hex characters, `person_ref`, `account_ref`, evidence for qualifications,
conflicts and prior exposure, approval status, UTC access start/end, packet
assignment and initial completion status. Use `COORDINATOR_ONLY`, `E1`, `E2`
and `DISPUTES_ONLY` as the corresponding assignments. Completion status starts
`NOT_STARTED` and the CLI derives progress from verified events. On Windows the
coordinator account reference is the current Windows SID. On POSIX use
`uid-<numeric uid>`. Each role must identify a different person and account.

Four decisions also require machine-readable evidence:

- `manual_privacy` contains `packet_manifest_sha256` and a `source_reviews`
  object covering exactly the frozen opaque IDs. Each value must be `CLEARED`
  following actual review. Keep supporting records private.
- `evaluator_access` contains `method` equal to
  `VERIFIED_ROLE_SEPARATED_MANUAL_HANDOFF`, the exact role-to-account map as
  `account_refs`, an opaque `channel_id` beginning `channel-`, and
  `access_test` pointing to independent evidence that isolation and secure
  transfer were tested. No usable channel means release remains blocked.
- `calibration_memo` contains separate checksum references `memo` and
  `calibration_record`. The first is the reviewed UTF-8 evaluator-safe memo
  carried in each initial role bundle. The second remains coordinator-only.
- `release` contains `scope_sha256` from `approval-scope`, `coordinator_id`
  from the approved role registry, and an `authority_verification` reference
  distinct from the coordinator's release document. The coordinator's person
  reference must match the final reviewer. The decision follows every
  prerequisite decision in UTC.

After evidence is genuine and complete, run `record-approvals` and review
`status`. The gate compares the exact normalized approval scope on subsequent
actions. A valid local evidence chain can record readiness but cannot determine
external authority, participant honesty or institutional policy by itself.
