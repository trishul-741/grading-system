# Milestone 8B · Human annotation workflow

**Status `PREPARED_PENDING_RESEARCH_APPROVAL`**

The coordinator CLI implements local approval verification, private role-specific
handoff preparation, validated intake, versioned locks, blinded adjudication,
and a reproducible reference export. The live register contains 17 pending
decisions and four unfilled role slots. No real annotation activity has occurred.

From the repository root in PowerShell:

```powershell
$python = '.\research\dataset_audit\.venv\Scripts\python.exe'
$workflow = 'research.dataset_audit.milestone_8b'
& $python -B -m $workflow --help
& $python -B -m $workflow status
```

`init` is safe to repeat and preserves existing records. It creates the blank
forms inside the ignored coordinator-only directory
`annotation_private/milestone_8b/`. A status check reports the approval decision
and submission states without printing source or annotation rows.

- [Initial audit](MILESTONE-8B-INITIAL-AUDIT.md)
- [Implementation](MILESTONE-8B-IMPLEMENTATION.md)
- [Approval register](MILESTONE-8B-APPROVAL-REGISTER.md)
- [Operations guide](MILESTONE-8B-OPERATIONS-GUIDE.md)
- [Security and privacy](MILESTONE-8B-SECURITY-AND-PRIVACY.md)
- [Verification](MILESTONE-8B-VERIFICATION.md)
- [Handoff to 8C](MILESTONE-8B-HANDOFF-TO-8C.md)

| Activity | Live state |
| --- | --- |
| Frozen 8A package | Verified locally |
| 8B implementation | Prepared and verified with synthetic data |
| Research approval and onboarding | Pending |
| Packet distribution and E1/E2 intake | Blocked |
| Independent and final adjudication | Blocked |
| Reference export and 8C handoff | Blocked |

| Status history (UTC date) | Previous | New | Evidence |
| --- | --- | --- | --- |
| 2026-11-05 | Initial preparation | PREPARED_PENDING_RESEARCH_APPROVAL | [8A verification](../VERIFICATION-8A.md) and the initial 8B audit |

Future status changes require an approval register, verified evidence and a
verification report. Test runs never establish authority or human completion.
