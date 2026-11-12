# Proposed 50-submission pilot — coordinator-only review

**NOT APPROVED; NOT RESEARCH-READY. Do not distribute publisher labels to evaluators.**

Recommended: **Reverse array and sum values above x**, `541c615be21b3f95a9e4d6f00f4e59839cdedf2f032cf494a014bf8902ce4736`.

Explicit bounded inputs and two output lines; threshold comparison and reverse traversal align with six focused criteria. No discretionary bonus/penalty criteria. Generic B/C descriptions still need evaluator calibration.

There are 152 strictly eligible unique source groups; 50 are proposed, with 6 criteria each.
The largest eligible pool was not automatically chosen. All selected sources share one exact question and one exact rubric; no labels or source bytes were changed.

Method: `rare-marginal-coverage_then_seeded-sha256-fill-v1`; seed: `20261102`. First greedily cover rare original criterion/label pairs using exact inverse-frequency weights, then fill remaining positions by SHA-256(seed, submission ID). Final display order is also hash-based.
Coverage seeds intentionally overrepresent rare labels. Hash fill is deterministic without replacement; no uniform-random or population-representative claim is made. Different seeds can still select the same rare, necessary items.

## Original categorical label distribution

| Criterion | Category | Eligible pool | Proposed sample |
| --- | --- | ---: | ---: |
| Accepting input | A | 145 | 47 |
| Accepting input | B | 3 | 2 |
| Accepting input | C | 4 | 1 |
| Calculating sum | A | 139 | 43 |
| Calculating sum | B | 4 | 2 |
| Calculating sum | C | 9 | 5 |
| Declaration of variables and array | A | 142 | 44 |
| Declaration of variables and array | B | 8 | 5 |
| Declaration of variables and array | C | 2 | 1 |
| Output | A | 133 | 41 |
| Output | B | 11 | 6 |
| Output | C | 8 | 3 |
| Prints array/vector in reverse | A | 140 | 45 |
| Prints array/vector in reverse | B | 2 | 1 |
| Prints array/vector in reverse | C | 10 | 4 |
| Traversing of the loop | A | 145 | 47 |
| Traversing of the loop | B | 1 | 1 |
| Traversing of the loop | C | 6 | 2 |

Observed criterion/label pairs retained: 18 / 18.
Split counts in proposed sample: `{"train":50}`.
Publisher splits are preserved in coordinator records, not treated as a new training/test partition. No held-out or confirmatory claim is made after label-informed selection.

## Rubric and provenance readiness

All selected items have exact observed criterion coverage, valid original active labels, complete descriptions and no conflicting criterion records. The problem has a single observed definition for each criterion. Whitespace, spelling, unused D=0 descriptions and category meanings are preserved.
Publisher rater count, identities and consensus/adjudication remain UNKNOWN. Two independent blind evaluators are proposed for new annotations, not asserted for existing labels. Human agreement cannot be assumed.
Standard C++ is a static candidate classification, not a compiler guarantee; variable-length arrays, integer-width assumptions and other undeclared dependencies may remain. Do not execute code at this stage.
Generic B/C meanings require calibration. No category-to-mark, total-score or weight mapping exists. Hashes identify source groups, not verified unique students.
Review this sample, the question/rubric, selection bias, rights/privacy and evaluator protocol before approval or any backend import, source packet distribution, annotation or LLM experiment.
