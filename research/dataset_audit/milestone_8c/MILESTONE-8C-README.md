# Milestone 8C · Human reference and reliability analysis

**`WAITING_FOR_VERIFIED_8B_HANDOFF`**

The 8C verifier and analysis tools are prepared. The live 8B workflow is
pending research approval. Human reference rows, human agreement results,
adjudication statistics and study figures are unavailable.

From the repository root in PowerShell:

```powershell
$python = '.\research\dataset_audit\.venv\Scripts\python.exe'
$workflow = 'research.dataset_audit.milestone_8c'
& $python -B -m $workflow --help
& $python -B -m $workflow status
& $python -B -m $workflow analysis-plan
```

The CLI has fixed live paths. The coordinator may use `init` to prepare empty
restricted 8C directories for later review records. Once 8B completes and the
handoff is authorized, `verify-handoff` and `validate-reference` verify the
canonical journal and coverage. The three `analyze-*` commands require the
reviewed plan and return private aggregate diagnostics. `build-reports`
publishes a private manifest and artifact bundle, and `verify-outputs` checks
their exact reconstruction. Status reads never advance approval themselves.

| State | Required evidence |
| --- | --- |
| `PREPARATION_ONLY_NO_8B_HANDOFF` | Preimplementation state before a usable framework exists |
| `WAITING_FOR_VERIFIED_8B_HANDOFF` | Implemented tooling with missing or invalid handoff or plan approval |
| `HANDOFF_VERIFIED_ANALYSIS_READY` | Verified canonical export, handoff approval and analysis plan |
| `ANALYSIS_COMPLETE_PENDING_REVIEW` | Verified output bundle and provenance |
| `ANALYSIS_APPROVED` | Verified bundle plus manifest-scoped authorized analysis review |

Exit 0 means a successful command or readable status. Exit 2 means a blocked
operation or invalid CLI usage. Exit 1 indicates an unexpected artifact or
environment error. Protect terminal logs from approved analyses as research
outputs. No alternate path, fixture flag or status override is available.

- [Initial audit](MILESTONE-8C-INITIAL-AUDIT.md)
- [Implementation](MILESTONE-8C-IMPLEMENTATION.md)
- [Proposed analysis plan](MILESTONE-8C-ANALYSIS-PLAN.md)
- [Reference dataset](MILESTONE-8C-REFERENCE-DATASET.md)
- [Statistical methods](MILESTONE-8C-STATISTICAL-METHODS.md)
- [Dataset quality](MILESTONE-8C-DATASET-QUALITY.md)
- [Security and privacy](MILESTONE-8C-SECURITY-AND-PRIVACY.md)
- [Verification](MILESTONE-8C-VERIFICATION.md)
- [Future handoff](MILESTONE-8C-HANDOFF.md)
