# Provenance checklist — proposed pilot review

- [x] Source: `CodeGraderBench/CodeGraderBench`; immutable revision `4d9ffacbeb4dc5a86793b78736b94e0907834d53`.
- [x] Download timestamp: `2026-11-02T11:56:23.598674+00:00`; raw manifest and original Parquet hashes verified offline.
- [x] Card license: MIT. Full license notice and citation preserved in `../raw/upstream/README.md`.
  README SHA-256: `97436497bb082ff1877d349a592b2491ad800bc15086120f8c5d817d3bab95c6`. This is publisher license evidence, not a legal/consent verification.
- [x] Publisher citation is retained verbatim in the v1.0 dataset audit report and original README; cite the pinned repository as well.
- [ ] Existing human evaluator identities/count, independence, adjudication and consensus: **UNKNOWN**.
- [ ] Verify publisher annotation provenance and permitted research use before approval.
- [x] Original categorical labels remain unmodified; no numerical marks, criterion maxima or weights inferred.
- [ ] Confirm categorical calibration and handling of ambiguous B/C definitions; freeze a protocol interpretation memo separately.
- [x] One exact original question, one problem-specific rubric, 50 unique source hashes; no cross-problem merging.
- [ ] Hash uniqueness does not prove distinct student identities; identical or near-identical solutions may share authorship.
- [x] Original split and row indices retained. Diversity selection uses publisher labels; the sample is exploratory and may oversample rare classes.
- [ ] Related submissions, student overlap, course/institution sampling and any model pretraining contamination remain unknown.
- [x] Static language, missing-source, criterion conflict and description checks inherited from v1.0 and rechecked on raw records.
- [ ] No compiler verification: variable-length arrays, standard version, macros, integer widths and hidden dependencies may remain.
- [ ] Observed criterion union is not an authoritative rubric-version history. Publisher record duplicates and undisclosed rater versions are not new independent annotations.
- [x] Proposed E1/E2 blind workflow and separate adjudication preserve independent labels; no claim that publisher labels followed this process.
- [ ] Approve privacy/access/retention and check source comments for identifiers before distributing unchanged source packets.
- [ ] Review and approve problem choice and the proposed sample. No backend import, database migration, LLM call or code execution has occurred.

## Publisher citation (metadata preserved from the card)

````text
If you use this dataset in your research, please cite it as:

```
  @dataset{CodeGraderBench,
    title     = {CodeGraderBench: evaluating  LLMs on rubric-based grading of beginner level source code},
    year      = {2026},
    license   = {MIT},
    note      = {Available on Hugging Face Datasets}
  }
```
---
````

## Artifact separation

Coordinator-only label-bearing files: sample manifest, label distributions,
selection report, problem inventory and raw data. Only an approved source packet,
the unchanged problem/rubric and annotation instructions go to independent raters.
Do not mistake possession of a public dataset for enforced blinding. Confirm
prior exposure, prohibit lookup, and document the remaining limitation.
