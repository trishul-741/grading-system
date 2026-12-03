# Milestone 8B operations guide

These setup commands are safe with blank approval forms. Approval-recording
commands are for the coordinator once the supporting evidence is assembled.

```powershell
$python = '.\research\dataset_audit\.venv\Scripts\python.exe'
$workflow = 'research.dataset_audit.milestone_8b'
& $python -B -m $workflow init
& $python -B -m $workflow status
```

All commands below use the same `& $python -B -m $workflow` prefix. The examples
use symbolic names. Obtain actual evidence, actors and timestamps from the
authorized workflow.

1. Review the [approval register](MILESTONE-8B-APPROVAL-REGISTER.md). Verify
   identity, qualifications, access, conflicts, prior exposure, calibration and
   privacy. Verify the same decisions with the relevant institutional authority.
   Use `approval-scope` to populate the final coordinator authorization evidence
   and `record-approvals` to audit it. Confirm `status` is authorized.
2. Run `stage-evaluator --role E1` and repeat for E2. Each event sequence identifies
   `audit/<sequence padded to eight digits>/handoff.zip` under the private root.
   Recheck `status` immediately before any manual delivery. Inspect the bundle
   allowlist, checksum, role and approved channel. Hand off
   only the ZIP through the separately tested, institution-approved restricted
   channel. Give evaluators access only to their own transfer account and
   workspace. Obtain authenticated acknowledgement and confirm the exact
   bundle via `confirm-handoff --stage-id <event-id> --evidence-file <name>
   --evidence-sha256 <checksum>`.
3. After independently receiving a file from the expected participant, copy its
   exact bytes into `inbox/E1/` or `inbox/E2/` as coordinator. Use a safe CSV
   basename. Run `validate --phase E1 --input <name.csv>` for diagnostics.
   `receive --phase E1 --input <name.csv> --evidence-file <name>
   --evidence-sha256 <checksum>` confirms source and stores only a successful
   complete intake. Do the same for E2. Invalid files need a new genuine
   submission. The utility reports codes and never edits labels.
4. Run `lock --intake-id <received-event-id>` and
   `verify-lock --lock-event <locked-event-id>`. A correction is a complete
   snapshot submitted by the same authenticated participant. Add
   `--previous-lock <locked-event-id> --reason <nonidentifying reason>` to
   validation/intake, increment changed row versions and reference the prior
   row IDs. Keep unchanged rows exact. The next lock uses the prior receipt ID.
5. Run `disagreements` after both peer locks. Keep that register private. If
   disputes exist, use `stage-adjudicator`, confirm the separate ADJ handoff,
   then receive and lock `--phase initial` via the ADJ inbox. The bundle contains
   only disputed source files and a blank disputed-criteria template with
   approved instructions and memo. Use `stage-peer-review` only after the
   independent lock. Confirm that handoff and receive and lock `--phase final`.
   Require reasoned ADJUDICATED or UNRESOLVED outcomes for every dispute.
6. Obtain research review of the documented eligibility policy. Use
   `build-export --evidence-file <reviewed-policy.json> --evidence-sha256
   <checksum>` followed by `verify-export`. Review the private handoff under
   institutional policy before providing any 8C access.

Recipient acknowledgement is a JSON record with exactly `kind`
(`RECIPIENT_CONFIRMATION`), `stage_id`, `role`, `participant_id`,
`bundle_sha256`, `channel_id` and `confirmed_at_utc`. Submission-origin proof
uses `kind` (`SUBMISSION_ORIGIN`), `release_id`, `role`, `participant_id`,
`submission_sha256`, `channel_id` and `confirmed_at_utc`. These records
attest a verified manual event. Keep the underlying authenticated transfer
record privately. On a correction, the record timestamp must follow the
previous lock and all changed row timestamps must precede intake.

The CLI returns 0 on success, including a readable pending status. It returns 2
for an unmet prerequisite, invalid submission or usage error, and 1 for an OS
or unexpected artifact error. On mutex contention, wait for the first
transaction, inspect the recorded event, and retry only if the action did not
commit. After interruption, an uncommitted directory under `staging/` may be
retained for private investigation. Only numbered journal commits are
authoritative. On integrity or access failure, pause, preserve artifacts and
escalate under the incident procedure. Never edit a committed event in place.
