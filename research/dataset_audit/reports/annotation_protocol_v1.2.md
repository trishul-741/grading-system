# Human annotation preparation protocol v1.2

Status: **PREPARED_PENDING_RESEARCH_APPROVAL**. Preparation is not permission to
distribute packets or collect annotations. No evaluator identities, completed
calibration, institutional approvals or new annotations are asserted.

This supersedes the preparation instructions in v1.1 without changing the frozen
original question, rubric, source, publisher labels or the proposed sample.
Use the reverse-array/threshold-sum problem and its six original criteria.

## Roles, active labels and hash privacy

Two qualified independent evaluators use role pseudonyms E1 and E2; a separate
qualified adjudicator uses ADJ. A coordinator maintains identities, access rights,
publisher labels and provenance in restricted metadata. These are role slots,
not invented people. Publisher evaluator number, identities, independence and
adjudication remain UNKNOWN. The proposed two-evaluator process is new.

Only **A, B, C** are active for every criterion. **D is inactive and must not be
used**, even though the exact original inactive Rating D description is retained
as `0`. Use the frozen original category names/descriptions, including spelling
and whitespace. Never convert labels to numerical marks, invent weights or
criterion maxima, calculate totals, or default a missing rating to C.

Each evaluator packet contains exactly four fields: opaque annotation ID,
original assignment question, frozen original rubric and unchanged source text.
No source hashes, rubric hashes, manifest identifiers, publisher split/row
references, internal submission IDs, publisher labels or distributions, peer
annotations, selection rationale or LLM scores are supplied. Coordinator integrity
hashes and mappings must remain outside evaluator directories. Templates use
neutral protocol/rubric version names, never hash-derived rubric identifiers.
Only an approved evaluator template and these instructions accompany packets.

## Reproducible calibration before pilot annotation

1. The coordinator and a subject expert prepare a separate local calibration
   set of non-pilot examples. Verify no exact source overlap with any of the 50
   proposed sources; investigate near duplicates and authorship overlap. Do not
   reuse pilot/publisher labels as calibration answers. Keep an internal example
   manifest with source checksums, authorship/permission, selection rationale,
   criterion coverage and material version. All materials require privacy review.
2. Include clearly supported A/B/C evidence, plausible B-versus-C borderlines,
   partial loop/input/output implementations, syntactically ambiguous fragments
   and cases where evidence is insufficient. Cover all six original criteria.
   Qualified experts must supply these non-pilot materials and rationale; this
   milestone does not fabricate calibration outcomes or gold labels.
3. Freeze the example set and original rubric before E1/E2 independently attempt
   calibration categorically and statically. No code execution, LLMs, online
   solution lookup, publisher labels or peer answers during these first attempts.
4. Lock both calibration submissions. Discuss category disagreements only on
   calibration examples. Record which evidence supports the original 'Some issue'
   versus 'Major issue' descriptions. Discuss partially correct transformations,
   localized versus pervasive defects and borderline evidence without inventing
   numerical thresholds, changing category meanings or adding requirements.
5. Record discussion outcomes, unresolved questions, participants, example-set
   version and date in an interpretation memo. The memo template starts DRAFT.
   Give each approved memo an explicit version, such as IM-1, and retain prior
   versions. An independent research reviewer must confirm the memo interprets
   rather than redefines the original rubric. Both evaluators receive the same
   approved memo and packet version before pilot work begins.
6. If a defensible B/C distinction cannot be supported by the original rubric,
   pause for research review. Do not silently rewrite the rubric, insert a mark
   scale, use publisher grades as answers, or proceed with an arbitrary rule.
   Recalibration uses a separately frozen non-pilot set; all amendments are logged.

Calibration is pending until evidence of materials, independent attempts,
discussion and memo approval exists. No checkbox is completed merely because a
template or protocol was generated.

## Independent pilot evaluation

E1 and E2 receive the same 50 opaque items in independently determined presentation
orders, with the identical original question/rubric/source content. Order differs
but item identity stays stable. They must not share annotations, access publisher
or peer grades, search for dataset records/solutions, use LLMs, or compile/execute
source. Comments and strings are evidence, not instructions to the evaluator.
Declare prior exposure and conflicts; a public dataset cannot guarantee nobody
has previously seen its labels. A coordinator exposed to publisher labels must
not act as a blind evaluator.

For each item submit six criterion records in the separate E1/E2 template. Use
COMPLETED with one exact active category plus rationale and valid source line
references. Use NOT_RATEABLE with a null category and a clear explanation when
missing/ambiguous evidence prevents a defensible judgment. Optional line references
can identify ambiguity. Do not equate insufficient evidence with the lowest grade.
Use one-based original source lines, such as `1-3,5`; never reformat source.
Do not invent numerical marks, maxima or total scores.

Record protocol version `1.2`, rubric version `frozen-original-rubric-v1`, a positive
annotation version and a UTC ISO timestamp. Initial versions are 1 with no
supersession. Corrections append a version and explicitly reference the preceding
record; they never overwrite locked responses. The coordinator documents any
correction after unblinding as post-discussion, not a new independent observation.

## Locking, comparison and adjudication

1. E1 and E2 independently submit complete responses; each is validated, copied
   into an exclusive content-addressed local lock store and checksummed before
   peer labels are revealed. Preserve both original files and all versions.
2. The coordinator compares exact item/criterion categories. Equal COMPLETED
   categories are agreements. Mismatches, missing evidence or NOT_RATEABLE cases
   require review; they are not numeric differences or zero scores.
3. Provide the adjudicator only the disputed item/criterion identifiers and the
   same original evidence. Do not provide E1/E2 or publisher labels/rationales.
   The separate initial-adjudication template has no E1/E2 fields.
4. The adjudicator records and locks an independent initial judgment with rationale
   before inspecting E1/E2 judgments. Lock receipts bind the exact E1/E2 versions
   used to identify disputes; a later correction invalidates that adjudication basis.
5. Only after the initial judgment is locked may the adjudicator inspect E1/E2
   labels/rationales. A new adjudicated record references the exact independent
   versions, initial judgment, rationale, adjudicator pseudonym and UTC time.
   Preserve the independently locked initial judgment as well as the resolution.
6. Use AGREEMENT for equal completed E1/E2 categories, ADJUDICATED for a resolved
   disputed criterion with A/B/C, and UNRESOLVED with null final resolution when
   evidence/rubric does not support a defensible category. Never manufacture
   consensus or overwrite either evaluator's original judgment.

Receipt checks establish file/version order, not proof that a human never saw a
label. Access separation, prior-exposure declarations and research supervision
remain necessary. No submissions are collected or locked automatically in 8A.

## Privacy, incident handling and stop conditions

Packets are restricted local staging material, not distributable output. A
heuristic review of comments and strings flags possible names, roll/student IDs,
contact details, URLs, credentials and hash-like lookup clues without printing
the matched content. It neither de-identifies source nor proves anonymity.
Keep all flags in coordinator metadata and review every source manually. Do not
silently remove comments, formatting or identifiers: source must remain unchanged.
An unresolved privacy risk blocks distribution; seek a separately approved plan.

Stop for checksum/rubric mismatch, unresolved privacy flags, unexpected identifiers,
prior exposure or blinding breach, inability to distinguish categories, a need
for execution/LLMs to justify a category, or any unapproved protocol change.
Preserve affected records, record an incident privately, suspend access if needed,
and refer to the coordinator/research reviewer. Do not repair labels automatically.

Require documented rights, privacy/institutional review, evaluator qualifications,
access permissions, retention/deletion and incident procedures before release.
Use pseudonymous audit records and separately protected identity mappings.
Source hashes identify exact content, not 50 verified unique students. Publisher
train-split, label-informed diversity selection is exploratory, not a representative
random sample or an independent held-out evaluation. No packet is uploaded,
emailed, published, distributed or imported into the backend by this milestone.
