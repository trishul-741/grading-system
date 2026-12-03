# Milestone 8C implementation

| Module | Role |
| --- | --- |
| `handoff.py` | Read the canonical 8B journal under its existing mutex and verify current authorization, frozen input, authenticated handoffs and intake, lock history, adjudication chronology, policy, and reviewer evidence. |
| `reference.py` | Validate the actual 8B v1 export schema and checksum, 50 by six grid, peer categories and rationales, receipt references, and policy-consistent outcomes. |
| `analysis.py` | Calculate overall and per-criterion agreement, rateability, adjudication, and quality from the verified snapshot. |
| `charts.py` | Render standalone count-annotated SVG plots from the aggregate tables, with explicit denominators and frozen order. |
| `reporting.py` | Assemble the complete and eligible reference views, tables, figures, scoped manifest and deterministic verification. |
| `__main__.py` | Apply the evidence gates and derive CLI state. |

The verifier first reuses the 8B approval and journal integrity machinery.
It rechecks every peer lock and correction against its immutable prior
snapshots, verifies the approved role-specific transfer evidence, and checks
that the current ADJ independent lock precedes peer reveal. It then runs an
independent row and manifest validator and byte-compares the export with a
fresh reconstruction from the locked submissions and resolution. A
well-formed manifest with a newly computed checksum is insufficient.

The two dataset views, metrics, six Markdown reports and two SVG plots are
published as one coordinator-only directory. An OS mutex serializes live
operations on the 8B basis during publication. Temporary files are created
exclusively under a restricted parent before the directory is renamed.
Rebuilds verify an existing run rather than overwrite it. Stop on any
integrity or permission error and preserve the artifacts for review.

The run ID hashes the input, frozen metadata, review scopes, code, runtime
and analysis configuration. Output contents and checksums are deterministic.
The manifest records the first generation UTC time. Reverification preserves
that timestamp and rebuilds every other manifest field and output byte.
A new installation's first generation can have a different timestamp.
The locked receipt references and input checksums provide export provenance
without embedding any of the 8B identity or approval documents.

No changes are required to earlier milestone code, frozen records or the
grading backend. The future workflow depends on 8B's current authorization
and active access windows. If 8B authority or role windows expire, obtain a
reviewed way to verify that archived evidence before continuing.
