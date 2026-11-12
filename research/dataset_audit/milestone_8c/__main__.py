"""Coordinator-only Milestone 8C commands with no input or status override."""

import argparse
import json
import subprocess

from ..milestone_8b.storage import WorkflowError, json_bytes, private_path, require, sha, utc_now
from .analysis import analyze
from .handoff import PLAN_ID, PLAN_PATH, PRIVATE_ROOT, initialize_workspace, live_handoff, review, reviewed_plan
from .reporting import artifacts, publish, run_contract, verify_run

WAITING = "WAITING_FOR_VERIFIED_8B_HANDOFF"
READY = "HANDOFF_VERIFIED_ANALYSIS_READY"
COMPLETE = "ANALYSIS_COMPLETE_PENDING_REVIEW"
APPROVED = "ANALYSIS_APPROVED"
ORIGIN = "Verified human handoff for the selected pilot"


def command_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, description in {
        "init": "Prepare empty restricted 8C directories",
        "status": "Derive readiness from the journal, review evidence and verified outputs",
        "verify-handoff": "Recheck the authorized 8B export against its locked provenance",
        "validate-reference": "Check exact criterion coverage, the data contract and eligibility",
        "analysis-plan": "Show the proposed analysis plan identifier and document checksum",
        "analyze-agreement": "Return aggregate independent agreement for an approved plan",
        "analyze-adjudication": "Return aggregate adjudication and eligibility for an approved plan",
        "analyze-quality": "Return aggregate reference quality checks for an approved plan",
        "build-reports": "Publish a verified, private dataset, reports, figures and manifest",
        "verify-outputs": "Reconstruct and check every byte of the current analysis run",
    }.items():
        commands.add_parser(name, help=description)
    return parser


def analysis_command(command, snapshot, handoff_digest, handoff_at, now):
    try:
        plan_sha, plan_review, plan_at = reviewed_plan(snapshot, handoff_digest, handoff_at, now)
    except WorkflowError as error:
        if command == "status":
            return {"status": WAITING, "handoff_verified": True, "blocker": str(error)}
        raise
    if command.startswith("analyze-"):
        metrics = analyze(snapshot)
        section = command.removeprefix("analyze-")
        result = {section: metrics[section]}
        if section != "quality":
            result["criteria"] = [{"criterion": item["criterion"], section: item[section]}
                                  for item in metrics["criteria"]]
        if section == "agreement":
            result["highest_observed_disagreement"] = metrics["highest_observed_disagreement"]
        return result

    contract = run_contract(snapshot, handoff_digest, plan_sha, plan_review)
    run_id = sha(json_bytes(contract))
    target = private_path(PRIVATE_ROOT, f"runs/{run_id}")
    if command == "status" and not target.exists():
        return {"status": READY, "handoff_verified": True, "analysis_plan_verified": True}
    if command == "verify-outputs":
        require(target.is_dir(), "8C analysis outputs have not been built for this verified input and plan")
    files = artifacts(snapshot, origin=ORIGIN)
    if command == "build-reports" and not target.exists():
        publish(PRIVATE_ROOT, target, contract, files, utc_now())
    try:
        manifest, digest = verify_run(target, contract, files, not_before=plan_at, now=utc_now())
    except WorkflowError as error:
        if command == "status":
            return {"status": READY, "handoff_verified": True, "blocker": str(error)}
        raise
    if command == "verify-outputs":
        return {"verified": True, "artifact_count": len(files), "run_id": run_id}
    state = {"status": COMPLETE, "handoff_verified": True, "run_id": run_id}
    try:
        review(PRIVATE_ROOT, "analysis-review", {"run_id": run_id, "analysis_manifest_sha256": digest},
               now=utc_now(), not_before=manifest["generated_at_utc"])
    except WorkflowError as error:
        return {**state, "blocker": str(error)}
    return {**state, "status": APPROVED}


def execute(command):
    if command == "init":
        initialize_workspace()
        return {"workspace_prepared": True}
    if command == "analysis-plan":
        return {"plan_id": PLAN_ID, "plan_sha256": sha(PLAN_PATH.read_bytes()), "review_required": True}
    with live_handoff() as (snapshot, handoff_digest, handoff_at, now):
        if command in {"verify-handoff", "validate-reference"}:
            return {"handoff_verified": True, "source_groups": 50, "criteria": len(snapshot.criteria),
                    "criterion_records": len(snapshot.rows), "eligible_records": snapshot.manifest["eligible_records"],
                    "unresolved_records": snapshot.manifest["unresolved_records"]}
        return analysis_command(command, snapshot, handoff_digest, handoff_at, now)


def main(argv=None):
    args = command_parser().parse_args(argv)
    try:
        print(json.dumps(execute(args.command), ensure_ascii=True))
        return 0
    except WorkflowError as error:
        if args.command == "status":
            print(json.dumps({"status": WAITING, "blocker": str(error)}))
            return 0
        print(f"Blocked: {error}")
        return 2
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as error:
        # Keep paths, identity data, source and submitted content out of diagnostics.
        print(f"Operation failed safely ({type(error).__name__})")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
