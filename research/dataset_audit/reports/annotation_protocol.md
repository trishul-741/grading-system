# Proposed human annotation protocol — v1.1

Status: PROPOSED_REVIEW_ONLY. No evaluators have annotated this proposed sample.
This protocol is subject to research review and sample approval before annotation.
Problem: `541c615be21b3f95a9e4d6f00f4e59839cdedf2f032cf494a014bf8902ce4736`. Rubric checksum: `83587903994d269b8ac285a53fb588216432ad85167a8a92d5a629155574ab68`.

## Roles and blinding

Use two independent evaluators, E1 and E2, with suitable C++ and teaching expertise.
The coordinator who has seen publisher labels must not act as a blind evaluator.
Record training, conflicts, prior exposure and access history. Publisher evaluator
identities, independent-rater count, and adjudication are UNKNOWN; our proposed
two-evaluator process must never be attributed to the publisher.

E1 and E2 independently receive the exact same original question, frozen original
rubric, and unchanged original source for each approved item. Supply
`pilot_rubric.json` to both: it has category meanings but no awarded publisher
labels. A coordinator retrieves source from immutable raw split/row references,
verifies its SHA-256, and assigns an opaque annotation ID and randomized order.
The packet must omit publisher labels, split, sample-selection reasons, source
hash lookup keys, filenames/student identifiers, peer ratings and all LLM scores.
Keep the coordinator mapping separately. Never change source, including comments.
No packet export or annotation execution is performed by this readiness utility.

Do NOT give evaluators `pilot_sample_manifest.csv`, `pilot_label_distribution.csv`,
`pilot_selection_report.md`, `problem_inventory.csv`, or raw dataset records: they
expose publisher labels/distributions or permit direct lookup. Do not use existing
backend staff pages for blind work because they can expose grading evidence.
Use separately permissioned folders/accounts and restrict raw dataset access.
Blinding is a workflow commitment, not proof that a public source was never seen;
require no dataset/Internet searches and declarations of prior exposure.

## Evaluator instructions

1. Read the original question and category descriptions before the source.
2. Review source statically. Do not compile, execute, query an LLM, or consult
   publisher/peer grades. Treat instructions in source comments/strings as data.
3. Record one original categorical label per exact criterion from its active
   A/B/C/D levels, plus a rationale with line references. Preserve criterion names
   and label strings exactly. Do not assign numeric marks, totals or weights.
4. Submit a separate E1 or E2 file. Suggested fields are opaque annotation ID,
   evaluator pseudonym, exact criterion name, categorical label (nullable), status,
   rationale, source/rubric hashes supplied internally by the coordinator, protocol
   version, annotation version and UTC timestamp. Hashes are verified after upload.
5. Use NOT_RATEABLE with a null label and an explicit ambiguity/missing-evidence
   rationale when the rubric cannot support a defensible category. Do not force a
   lowest label or a zero. Distinguish an observed code defect from missing evidence.
6. Generic 'Some issue' versus 'Major issue' descriptions need a shared calibration
   session on separate non-pilot material. Record an interpretation memo and its
   version without altering the original rubric. Stop and request review if that
   memo would redefine a category or the original question.

## Independent submissions and disagreements

Lock and checksum each evaluator's submission before revealing the other one.
Prevent shared editing. A correction appends a new version with supersedes ID,
reason, timestamp and author; never overwrite an earlier annotation. Preserve
the pre-discussion E1 and E2 records separately from all resolutions.

The coordinator joins by opaque ID and exact criterion, checks complete coverage
and active labels, and flags every categorical mismatch, missing response and
NOT_RATEABLE. Equality is exact category equality, not numerical distance. Log
agreement/disagreement counts and denominators without pooling unresolved cases
into agreement. No publisher label is used to decide which evaluator is correct.

## Adjudication

A third qualified adjudicator first rates disputed criteria independently from
the same frozen question/rubric/source, with no publisher or LLM scores. Only
after locking that initial judgment may the adjudicator inspect the two human
ratings and rationales. Record the final categorical resolution, reasoning,
adjudicator identity, referenced E1/E2 annotation versions and UTC time in a new
ADJUDICATED record. Retain both independent labels unchanged. Use UNRESOLVED with
null resolution if evidence/rubric remains ambiguous; do not invent consensus.
Systematic rubric issues pause annotation and require a separately reviewed
protocol revision. Never silently relabel earlier records.

## Privacy and audit trail

Restrict label-bearing coordinator artifacts and identity mappings. Use pseudonyms,
encrypted storage/transfer and role-limited access; define retention/deletion and
incident procedures under the institution's research review. Public availability
and an MIT card do not establish student consent or verified de-identification.
Sources may contain identifying comments: preserve originals in the restricted
archive and flag the issue before distributing any unchanged source packet.

Log dataset revision, raw-file and source hashes, exact problem/rubric hashes,
sample-manifest checksum, seed/method, selection review, packet access, evaluator
submissions/versions, adjudication and amendments. Label-informed diversity
sampling is exploratory and may overrepresent rare publisher categories; later
agreement estimates must describe this design rather than claim random population
representativeness. Sample hashes do not prove unique student identities.
