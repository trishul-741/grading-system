# Milestone 8A — local human annotation preparation

Overall status: **PREPARED_PENDING_RESEARCH_APPROVAL**.
The package is technically prepared as local restricted staging. It is **not
authorized for distribution**, not research-ready, and contains no actual human
annotations. This milestone does not start 8B, send packets, collect responses,
execute source, call a model, access PostgreSQL, or integrate with the backend.

## Inputs and integrity

The source is CodeGraderBench/CodeGraderBench at the v1.1 immutable revision and
the reverse-array/threshold-sum proposal: 50 exact source groups, one question,
six original criteria, active A/B/C, and inactive D. This is the previously proposed
label-informed diversity sample from the publisher train split; it is not a
representative random sample or 50 verified unique students. Publisher rater
identities, independent-rater count and adjudication remain UNKNOWN.

Preparation verifies raw/v1.0/v1.1 checksums, all sample references, the specified
original rubric checksum, exact question/rubric definitions and exact UTF-8 source
content before staging. The actual v1.1 verification files are at this directory's
root (`verification_v1_1.json`, `VERIFICATION-v1.1.md`), not under `reports/`.
No existing raw, question, rubric, label or v1.0/v1.1 artifact is rewritten.

## Reproducible IDs and presentation

Each ID is `AN-` plus the first 24 hex characters of HMAC-SHA256 over a domain-
separated internal source-group ID. The HMAC key is a newly generated random
32-byte coordinator secret, stored only in the ignored private directory. It is
not derived from public seed, labels, publisher indices or source hashes. Without
the key, a public list of original IDs does not reveal the mapping. Keep a protected
local backup of the key: a different key makes a different blinded package.

E1 and E2 orderings use different HMAC presentation domains with the same stable
opaque IDs. Both receive the same 50 sources with different orders. Packet bytes
and checksums reproduce with the same key, frozen inputs and packet version.
Preparation refuses to overwrite partial/existing packets; subsequent invocation
verifies a complete existing package rather than replacing it. Do not delete a
key or reset a package to hide a failed integrity check.

Each JSON packet contains exactly four keys: `annotation_id`, `question`, `rubric`,
`source`. Original code and all original rubric descriptions, including inactive
D=`0`, remain unchanged. Rubric hashes, source hashes, publisher labels, splits,
row references, internal IDs, ordering seeds, selection rationale and peer/LLM
grades are not added to packets. Integrity manifests remain coordinator-only.

## Directory layout and access

```text
research/dataset_audit/
  annotation_common.py               # contracts, frozen-input and packet checks
  prepare_annotations.py             # local preparation / verify-only CLI
  validate_annotations.py            # schema/version and adjudication validation
  test_annotations.py                # synthetic tests + local snapshot checks
  ANNOTATION-README.md
  VERIFICATION-8A.md
  reports/
    annotation_protocol_v1.2.md
    annotation_readiness_checklist.md
    calibration_memo_template.md      # DRAFT; no invented outcomes
  annotation_private/                # ignored except its .gitignore
    .gitignore
    id_key.key                       # NEVER share or commit
    coordinator_mapping.csv          # 50 private provenance mappings
    packet_manifest.json             # private order/integrity/release metadata
    privacy_review.csv               # locations/signals only; no matched PII
    E1/                              # exactly 50 JSON packets, no metadata files
    E2/                              # exactly 50 JSON packets, no metadata files
    templates/
      evaluator_E1_template.csv       # 300 blank criterion records
      evaluator_E2_template.csv       # 300 blank criterion records
      adjudicator_initial_template.csv # blank independent phase, no peer fields
      adjudication_template.csv      # separate combined resolution phase
    validation/
      annotation_validation_report.json
      E1_template_validation.json
      E2_template_validation.json
      locked/                        # only future explicit validated lock actions
```

Windows preparation removes inherited directory access and grants the current
coordinator account and SYSTEM. POSIX uses owner-only directory mode 0700. The
actual Windows ACL was independently checked. Owner/administrator actions remain
trusted; this is not encryption, a signature service or protection from a machine
administrator. Review explicit permissions again before handoff. Both staging
directories are currently controlled by the coordinator, not actual E1/E2 accounts.
Separate evaluator identities/accounts and restricted handoff locations must be
established manually after approval. Never give an evaluator the parent private
folder, repository, raw dataset, coordinator mapping, key or manifest.

The parent and private `.gitignore` protect all private material. No private
content is sent to tools/services outside this local filesystem. No public API
exposes the package. Do not upload it, attach it to a chat, email it or publish it.

## Privacy and approval gates

The scanner examines comments/literals for possible names/author/student-ID
markers, contact numbers, email, URLs/profile links, credentials and hash-like
lookup clues. It records signal types and line locations, never matched contents.
The current scan has zero flagged items. **All 50 still require manual privacy
review**: the scanner is heuristic, may miss identifying information and may
produce false positives. It does not remove or rewrite comments/strings. Every
packet remains blocked pending research approval regardless of scan results.

Review rights, permitted use, institutional/privacy requirements, prior exposure,
conflicts, evaluator qualifications, calibration material and interpretation memo,
access separation, integrity, retention/deletion, incident reporting and explicit
coordinator/research authorization. No external checkbox is complete without
evidence. Calibration must use separate non-pilot materials with a frozen manifest
and no pilot overlap; expert discussion outcomes are not generated by this tool.
An inability to distinguish the original B/C descriptions requires a stop and
research review, not new labels, marks or thresholds.

## Commands safe to run now (from the repository root, PowerShell)

```powershell
$python = '.\research\dataset_audit\.venv\Scripts\python.exe'
$audit = 'research/dataset_audit'
& $python "$audit/prepare_annotations.py" --verify-only
& $python "$audit/validate_annotations.py" --evaluator E1 --template-check `
  --input "$audit/annotation_private/templates/evaluator_E1_template.csv" `
  --output "$audit/annotation_private/validation/E1_template_validation.json"
& $python "$audit/validate_annotations.py" --evaluator E2 --template-check `
  --input "$audit/annotation_private/templates/evaluator_E2_template.csv" `
  --output "$audit/annotation_private/validation/E2_template_validation.json"
& $python -m unittest discover -s $audit -p 'test_*.py' -v
```

To reproduce/verify preparation itself, use `prepare_annotations.py` without
`--verify-only`. Existing complete packets are only verified, never overwritten.
Key creation, ACL setup and source staging occur only when no complete package
exists. Verify Git-ignore protection without printing private contents:

```powershell
git check-ignore research/dataset_audit/annotation_private/coordinator_mapping.csv
git check-ignore research/dataset_audit/annotation_private/id_key.key
```

No command here distributes packets or collects annotations. The next human step
is reviewing `reports/annotation_readiness_checklist.md` and obtaining approval.

## Evaluator annotation schema

The exact columns are `annotation_id`, `evaluator_pseudonym`, `criterion_name`,
`categorical_label`, `annotation_status`, `rationale`, `source_line_references`,
`protocol_version`, `rubric_version`, `annotation_version`,
`supersedes_annotation_id`, `timestamp_utc`. Each evaluator file must have exactly
300 rows: the six exact original criteria for each of 50 known opaque IDs, without
duplicates, extra columns, publisher IDs or additional/missing items.

Use COMPLETED with exact A/B/C, a rationale and one-based original line references
(`1`, `1-3,5`). NOT_RATEABLE requires a blank CSV label (null), a rationale, and
optional valid references. D, lower-case labels, whitespace-padded labels, numbers
and the literal text `null` are not replacements for a valid category/null.
Protocol is `1.2`; rubric version is the neutral `frozen-original-rubric-v1`.
Timestamps must be valid UTC ISO values with seconds and `Z` or `+00:00`.

Blank preparation templates intentionally have no rating/status/rationale/time.
`--template-check` returns TEMPLATE_VALID_NOT_ANNOTATED with zero accepted
annotations. Ordinary validation rejects these blank templates. Never treat a
successful template check as completed human evaluation. A valid CSV is also not
proof of human identity, independence, consent or research approval.

Initial annotation versions are `1`, with blank supersession. A correction must
increment the preceding version by one and reference its stable record reference:
`E1/AN-<opaque suffix>/C01/v1` (role/item/original criterion ordinal/version).
This reference exposes no publisher identity or provenance hash. Pass the full
ordered history of prior locked snapshot receipts with repeated `--history`.
Unchanged criterion records retain their exact original contents and version.
The utility never trims/corrects annotations or replaces missing labels.

## Future commands — ONLY after explicit research approval

The following document a future coordinator workflow; they have not been run on
actual responses. Work on copies in a private `responses/` directory, never fill
the pristine templates in place. Changing a template or packet invalidates the
preparation checksums. Role pseudonyms are not real assigned evaluators.

```powershell
# After approval and independently receiving actual E1/E2 response copies:
& $python "$audit/validate_annotations.py" --evaluator E1 `
  --input "$audit/annotation_private/responses/E1-v1.csv" --lock `
  --output "$audit/annotation_private/validation/E1-v1-report.json"
& $python "$audit/validate_annotations.py" --evaluator E2 `
  --input "$audit/annotation_private/responses/E2-v1.csv" --lock `
  --output "$audit/annotation_private/validation/E2-v1-report.json"
```

`--lock` is an explicit future coordinator action after successful validation. It
copies exact CSV bytes into a content-addressed private store and creates an
exclusive checksum receipt. It never overwrites a response. Owner tampering is
detected on verification; logical locks/checksums are not OS-level WORM storage.
For a corrected evaluator snapshot, also pass each prior receipt in chronological
order with `--history`; the new receipt retains those links. Keep at most 50 prior
snapshots per validation operation. Never unblind then silently replace version 1.

## Future independent adjudication

Let `$e1Lock`, `$e2Lock` and later `$initialLock` be the private receipt paths from
the corresponding validation JSON, not the input CSV paths. Do not send these
receipts to evaluators/adjudicators.

```powershell
# After E1/E2 have independently submitted and been locked:
& $python "$audit/validate_annotations.py" --mode adjudicator-initial --evaluator ADJ `
  --e1-lock $e1Lock --e2-lock $e2Lock --make-initial-template
# Coordinator supplies only this new blank disputed-criteria template and
# corresponding approved evidence, without E1/E2 labels/rationales.

# After receiving the adjudicator's independent initial response:
& $python "$audit/validate_annotations.py" --mode adjudicator-initial --evaluator ADJ `
  --e1-lock $e1Lock --e2-lock $e2Lock `
  --input "$audit/annotation_private/responses/ADJ-initial-v1.csv" --lock `
  --output "$audit/annotation_private/validation/ADJ-initial-report.json"

# Only after the initial receipt is locked may peer labels/rationales be viewed:
& $python "$audit/validate_annotations.py" --mode adjudication --evaluator ADJ `
  --e1-lock $e1Lock --e2-lock $e2Lock --initial-lock $initialLock `
  --input "$audit/annotation_private/responses/adjudication-v1.csv" `
  --output "$audit/annotation_private/validation/adjudication-report.json"
```

The combined resolution template has the required E1/E2 labels, independent
initial label, status, final resolution, reasoning, pseudonym, annotation versions
and UTC time. AGREEMENT requires identical completed independent labels.
ADJUDICATED resolves a dispute to A/B/C; UNRESOLVED requires a blank final
resolution. The initial receipt must match the exact E1/E2 snapshots and precede
resolution. Corrected peer snapshots invalidate the old adjudication basis. Original
responses and the initial judgment are never rewritten. This preparation supports
version-1 final adjudication records; later resolution corrections need a separately
reviewed versioned procedure, not edits to an existing resolution.

Validation reports stay under private `validation/`, outside locked evidence.
Exit codes: 0 means structurally valid (or valid blank template), 2 means invalid
records, 1 means parse/integrity/usage failure. Reports contain counts and error
codes, not arbitrary submitted values or rationales. A forbidden output path uses
`validation_error_report.json` rather than overwriting protected evidence.

## Known limitations and stop conditions

Identity is a role/CSV check, not authenticated human enrollment. Public-source
prior exposure, peer collaboration or unseen lookups cannot be technically proven
absent. Scan false negatives and undeclared code dependencies remain possible.
Category meanings are qualitative and require calibration. Selection uses publisher
labels and comes entirely from train, so it is exploratory. Neither content hashes
nor 50 distinct sources establish distinct people. Research approval, manual source
privacy review and real evaluator access controls are pending. Do not start 8B
without explicit human authorization; no package release or collection is automated.
