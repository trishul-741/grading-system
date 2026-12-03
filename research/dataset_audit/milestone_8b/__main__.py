"""Local coordinator CLI. All execution commands enforce their own approval gate."""

import argparse
import json
import subprocess

from .adjudication import Workflow
from .approvals import APPROVED
from .storage import WorkflowError
from .workflow import SUBMISSION_ROLES


def evidence_options(command):
    command.add_argument("--evidence-file", required=True, help="Basename of the coordinator-only evidence document")
    command.add_argument("--evidence-sha256", required=True, help="SHA-256 of the exact evidence document bytes")


def command_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    descriptions = {
        "init": "Prepare private blank approval and participant forms",
        "status": "Verify the local approval register and report the gate status",
        "approval-scope": "Compute the scope checksum for a documented final authorization",
        "record-approvals": "Audit the current evidence and record the decision",
        "stage-evaluator": "Prepare a private, role-specific bundle for manual handoff",
        "confirm-handoff": "Record a verified recipient confirmation",
        "validate": "Validate a complete inbox submission without accepting it",
        "receive": "Verify origin, validate and preserve a complete inbox submission",
        "lock": "Commit the exact previously received bytes to an exclusive lock",
        "verify-lock": "Verify a lock and its audit provenance",
        "disagreements": "Write a coordinator-only disagreement register",
        "stage-adjudicator": "Prepare only the disputed source evidence and a blank template",
        "stage-peer-review": "Prepare disputed peer judgments after the independent lock",
        "build-export": "Create a private reproducible reference export with reviewed eligibility",
        "verify-export": "Reconstruct and verify the private reference export",
    }
    sub = {name: commands.add_parser(name, help=help_text) for name, help_text in descriptions.items()}
    sub["stage-evaluator"].add_argument("--role", choices=("E1", "E2"), required=True)
    sub["confirm-handoff"].add_argument("--stage-id", required=True)
    sub["lock"].add_argument("--intake-id", required=True)
    sub["verify-lock"].add_argument("--lock-event", required=True)
    for name in ("validate", "receive"):
        sub[name].add_argument("--phase", choices=tuple(SUBMISSION_ROLES), required=True)
        sub[name].add_argument("--input", required=True, help="CSV basename inside the corresponding private role inbox")
        sub[name].add_argument("--previous-lock", help="Prior lock event ID for a peer correction")
        sub[name].add_argument("--reason", help="Nonidentifying correction reason")
    for name in ("confirm-handoff", "receive", "build-export"):
        evidence_options(sub[name])
    return parser


def main(argv=None):
    args = command_parser().parse_args(argv)
    work = Workflow()
    action = args.command
    evidence = {"reference": args.evidence_file, "sha256": args.evidence_sha256} if hasattr(args, "evidence_file") else None
    try:
        if action == "init":
            work.initialize()
            print("Private approval and participant forms initialized or already present")
            return 0
        if action == "status":
            print(json.dumps(work.status()))
            return 0
        if action == "approval-scope":
            print(work.scope_digest())
            return 0
        if action == "record-approvals":
            result = work.record_approvals()
            print(result)
            return 0 if result == APPROVED else 2
        if action == "verify-lock":
            result = work.verify_lock(args.lock_event)
            print(json.dumps({k: result[k] for k in ("lock_id", "submission_sha256", "record_count", "lock_status")}))
            return 0
        if action == "verify-export":
            result = work.verify_export()
            print(json.dumps({k: result[k] for k in ("sha256", "record_count", "eligible_records", "unresolved_records")}))
            return 0
        if action == "validate":
            report = work.validate_submission(args.phase, args.input, args.previous_lock, args.reason)
            print(json.dumps(report))
            return 0 if report["validation_status"] == "VALID" else 2
        if action == "receive":
            event, report = work.receive(args.phase, args.input, evidence, args.previous_lock, args.reason)
            if event is None:
                print(json.dumps(report))
                return 2
        else:
            operations = {
                "stage-evaluator": lambda: work.stage_evaluator(args.role),
                "confirm-handoff": lambda: work.confirm_handoff(args.stage_id, evidence),
                "lock": lambda: work.lock(args.intake_id),
                "disagreements": work.disagreements,
                "stage-adjudicator": work.stage_initial,
                "stage-peer-review": work.stage_review,
                "build-export": lambda: work.build_export(evidence),
            }
            event = operations[action]()
        print(json.dumps({"event_type": event["event_type"], "event_id": event["event_id"],
                          "sequence": event["sequence"]}))
        return 0
    except WorkflowError as error:
        print(f"Blocked: {error}")
        return 2
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as error:
        # Never echo filenames, source, submitted values, or evidence content.
        print(f"Operation failed safely ({type(error).__name__})")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
