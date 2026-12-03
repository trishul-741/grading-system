# Milestone 8B implementation

| Module | Responsibility |
| --- | --- |
| `contracts.py` | Reuse the frozen 8A packet/validation contracts and pin the dataset revision. |
| `approvals.py` | Verify 17 mandatory decisions, evidence digests, private role assignments, access windows, privacy coverage and coordinator scope. |
| `storage.py` | Check private paths and OS permissions, serialize transactions, verify the audit chain and publish artifact bundles atomically. |
| `workflow.py` | Stage evaluator bundles, record confirmed handoffs, validate and receive exact CSV bytes, and lock validated snapshots. |
| `adjudication.py` | Compare verified peer locks, stage independently blinded evidence, gate peer review, preserve resolutions and reconstruct exports. |
| `__main__.py` | Coordinator CLI with no alternate live workspace or approval bypass flags. |

Each sensitive command verifies the local approval register and its evidence
under an OS mutex. The gate also checks the registered scope and current role
windows. A change to the recorded execution scope after staging stops further
operations until research review. Revoked, missing and ambiguous approvals
block operations immediately.

Handoff bundles contain only the allowlisted role artifacts. A release record
captures versions, recipient role, packet count and byte checksums, scope,
coordinator, and a separately verified manual receipt with its timestamp.
Intake likewise requires an authenticated-channel attestation for the exact
bytes. Only the coordinator runs the CLI, with distinct registry identities
and accounts for all four roles. Eligibility and participant completion are
derived from recorded events.

The journal uses numbered event directories. Each `event.json` includes its
predecessor and a checksum for each exact artifact in that transaction.
`PACKET_STAGED` is a coordinator staging event, while `PACKET_RELEASED` records
a confirmed manual handoff. Approval snapshots, validation outcomes, correction
reasons, receipts and export manifests are coordinator-only. Intake keeps exact
bytes, including an optional BOM or CRLF. A later lock reads those journal bytes
and revalidates them before committing an exclusive receipt. Per-row supersession
and receipt-level chains are both checked.

Equal completed categories become AGREEMENT mechanically. Every other pair,
including two NOT_RATEABLE records, is disputed. Only the disputed IDs and
criteria reach the initial adjudicator. A peer correction before review changes
the active basis and requires new independent adjudication on that basis.
Once peer review is staged, evaluator corrections and final amendments require
separate research review because v1.2 does not specify how to restore blinding
after exposure. Final intake accepts only disputed keys and verifies original
labels and versions against the current peer locks. The common 8A validator
checks the full resolution view using derived agreement rows internally.

The live 8A validator is limited to blank template checks. Its pure validation
functions and temporary fixture checks are retained. No packet, mapping,
question, rubric, dataset audit output, grading backend or schema is changed.
