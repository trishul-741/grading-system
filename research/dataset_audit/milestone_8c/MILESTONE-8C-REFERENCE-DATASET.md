# Milestone 8C reference dataset

The input is the actual 8B version-1 `reference.jsonl` and
`reference_manifest.json` from the canonical journal. It must contain all
300 distinct expected pairs of opaque annotation ID and exact criterion
name. The manifest binds the files to the dataset revision, protocol,
rubric, eligibility review and current peer and adjudication receipts.

The complete 8C view keeps the exact 8B row schema. E1 and E2 categories,
rateability, rationales, line references and version fields remain separate
from the adjudicator initial category and status, resolution reasoning,
final category and eligibility. Independent ADJ rationale and line evidence
remain in the verified 8B initial lock. The 8C manifest ties both dataset
views to that receipt and all other relevant receipts. Historic peer
versions and correction reasons remain in the 8B chain.

| Artifact | Coverage |
| --- | --- |
| `reference_all.jsonl` | Every verified key, including ineligible unresolved rows and independent NOT_RATEABLE evidence |
| `reference_eligible.jsonl` | Only keys eligible under the explicitly reviewed policy |
| `analysis_manifest.json` | Source export and manifest checksums, relevant lock IDs, code and plan scope, runtime and output checksums |

Completed peer equality yields AGREEMENT. A reasoned and independently
locked dispute may be ADJUDICATED. UNRESOLVED carries a null label and false
eligibility. NOT_RATEABLE remains a null independent category with its
original rationale. These files carry no score or final student grade.
