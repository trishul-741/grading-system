"""Fail-closed approval and participant registry checks."""

import re

from .contracts import packets, validator
from .storage import json_bytes, private_path, read_bytes, read_json, require, sha, WorkflowError

ROLES = ("COORDINATOR", "E1", "E2", "ADJ")
ITEMS = {
    "research_rights": "Research rights and permitted dataset use",
    "institutional_privacy": "Student privacy, consent, de-identification and institutional review",
    "coordinator": "Authorized research coordinator",
    "e1": "E1 identity, qualifications and approval",
    "e2": "E2 identity, qualifications and approval",
    "adjudicator": "Adjudicator identity, qualifications and approval",
    "conflicts": "Participant conflict-of-interest declarations",
    "prior_exposure": "Participant prior exposure declarations",
    "manual_privacy": "Manual privacy review of all 50 sources",
    "calibration_material": "Calibration material approval",
    "calibration_overlap": "Calibration overlap and contamination review",
    "calibration_memo": "Calibration completion and interpretation memo approval",
    "packet_integrity": "Final packet integrity review",
    "evaluator_access": "Evaluator-specific access and handoff verification",
    "retention": "Retention and deletion policy",
    "incident_response": "Incident response procedure",
    "release": "Explicit coordinator authorization to distribute and begin annotation",
}
STATUSES = {"PENDING", "APPROVED", "REJECTED", "NOT_APPLICABLE"}
DECISION_FIELDS = {"item", "status", "reviewer_ref", "decision_at_utc", "evidence", "notes"}
PARTICIPANT_FIELDS = {
    "role", "participant_id", "person_ref", "account_ref", "qualification", "conflict_declaration",
    "prior_exposure_declaration", "approval_status", "access_start_utc", "access_end_utc",
    "packet_assignment", "completion_status",
}
PENDING = packets.STATUS
APPROVED = "APPROVED_FOR_ANNOTATION_EXECUTION"


def matches(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def object_fields(obj, fields):
    return isinstance(obj, dict) and set(obj) == set(fields)


def initial_register(packet_hash):
    return {"version": 1, "packet_manifest_sha256": packet_hash, "decisions": {
        key: {"item": item, "status": "PENDING", "reviewer_ref": None, "decision_at_utc": None,
              "evidence": None, "notes": ""}
        for key, item in ITEMS.items()
    }}


def initial_registry():
    return {"version": 1, "participants": {
        role: {**dict.fromkeys(PARTICIPANT_FIELDS), "role": role,
               "approval_status": "PENDING", "completion_status": "NOT_STARTED"}
        for role in ROLES
    }}


def check_evidence(root, reference):
    require(object_fields(reference, {"reference", "sha256"})
            and matches(reference["reference"], r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
            and matches(reference["sha256"], r"[0-9a-f]{64}"), "Invalid evidence reference")
    data = read_bytes(private_path(root, f"approvals/evidence/{reference['reference']}"))
    require(data.strip() and sha(data) == reference["sha256"], "Missing or modified approval evidence")
    return data


def authorization_scope(register, registry):
    return sha(json_bytes({
        "packet_manifest_sha256": register["packet_manifest_sha256"], "registry": registry,
        "decisions": {key: value for key, value in register["decisions"].items() if key != "release"},
    }))


def approval_state(root, manifest, now, account):
    """Verify complete local evidence and provenance. Human authority is attested externally."""
    errors = []
    files = {}
    for name in ("register", "registry"):
        try:
            files[name] = read_json(read_bytes(private_path(root, f"approvals/{name}.json")))
        except (WorkflowError, OSError):
            errors.append(f"{name.upper()}_MISSING_OR_INVALID")
    register, registry = files.get("register"), files.get("registry")
    if not object_fields(register, {"version", "packet_manifest_sha256", "decisions"}):
        return None, errors + ["INVALID_REGISTER_SCHEMA"]
    if register["version"] != 1 or register["packet_manifest_sha256"] != manifest["manifest_sha256"]:
        errors.append("REGISTER_PACKET_MISMATCH")
    decisions = register["decisions"]
    if not isinstance(decisions, dict) or set(decisions) - ITEMS.keys():
        return None, errors + ["UNKNOWN_OR_INVALID_APPROVAL_ITEMS"]
    if not object_fields(registry, {"version", "participants"}) or registry["version"] != 1:
        return None, errors + ["INVALID_REGISTRY_SCHEMA"]
    people = registry["participants"]
    if not object_fields(people, ROLES):
        return None, errors + ["INVALID_REGISTRY_ROLES"]
    for role, person in people.items():
        try:
            require(object_fields(person, PARTICIPANT_FIELDS) and person["role"] == role
                    and person["approval_status"] == "APPROVED"
                    and person["completion_status"] == "NOT_STARTED", "Role is not approved")
            require(matches(person["participant_id"], r"R-[a-f0-9]{16}")
                    and matches(person["person_ref"], r"person-[a-z0-9-]{1,64}")
                    and matches(person["account_ref"], r"[A-Za-z0-9][A-Za-z0-9_.-]{1,127}"), "Invalid role references")
            expected = {"COORDINATOR": "COORDINATOR_ONLY", "E1": "E1", "E2": "E2", "ADJ": "DISPUTES_ONLY"}
            require(person["packet_assignment"] == expected[role], "Incorrect role packet assignment")
            start, end = (validator.utc(person[f"access_{bound}_utc"]) for bound in ("start", "end"))
            require(start is not None and end is not None and start <= now < end, "Inactive role access")
            for field in ("qualification", "conflict_declaration", "prior_exposure_declaration"):
                check_evidence(root, person[field])
        except (WorkflowError, OSError):
            errors.append(f"ROLE_{role}_PENDING_OR_INVALID")
    if not any(error.startswith("ROLE_") for error in errors):
        for field in ("participant_id", "person_ref", "account_ref"):
            if len({p[field].casefold() for p in people.values()}) != len(ROLES):
                errors.append(f"ROLE_SEPARATION_{field.upper()}")
        if people["COORDINATOR"]["account_ref"] != account:
            errors.append("COORDINATOR_OS_ACCOUNT_MISMATCH")
    evidence = {}
    for key, item in ITEMS.items():
        decision = decisions.get(key)
        if not object_fields(decision, DECISION_FIELDS) or decision["item"] != item:
            errors.append(f"{key}:MISSING_OR_AMBIGUOUS")
            continue
        state = decision["status"]
        if not isinstance(state, str) or state not in STATUSES:
            errors.append(f"{key}:INVALID_STATUS")
        elif state != "APPROVED":
            errors.append(f"{key}:{state}")
        else:
            try:
                when = validator.utc(decision["decision_at_utc"])
                require(when is not None and when <= now and matches(decision["reviewer_ref"], r"person-[a-z0-9-]{1,64}")
                        and isinstance(decision["notes"], str), "Invalid approval decision")
                evidence[key] = check_evidence(root, decision["evidence"])
            except (WorkflowError, OSError):
                errors.append(f"{key}:INVALID_EVIDENCE_OR_DECISION")
    if errors:
        return None, errors
    try:
        scope = authorization_scope(register, registry)
        final = read_json(evidence["release"])
        require(object_fields(final, {"scope_sha256", "coordinator_id", "authority_verification"})
                and final["scope_sha256"] == scope
                and final["coordinator_id"] == people["COORDINATOR"]["participant_id"]
                and decisions["release"]["reviewer_ref"] == people["COORDINATOR"]["person_ref"]
                and all(validator.utc(d["decision_at_utc"]) <= validator.utc(decisions["release"]["decision_at_utc"])
                        for d in decisions.values()), "Final authorization scope or coordinator is invalid")
        require(final["authority_verification"] != decisions["release"]["evidence"],
                "External authority verification must have separate evidence")
        check_evidence(root, final["authority_verification"])
        privacy = read_json(evidence["manual_privacy"])
        require(object_fields(privacy, {"packet_manifest_sha256", "source_reviews"})
                and privacy["packet_manifest_sha256"] == manifest["manifest_sha256"]
                and object_fields(privacy["source_reviews"], manifest["source_metadata"])
                and all(state == "CLEARED" for state in privacy["source_reviews"].values()),
                "Manual privacy review must clear all frozen sources")
        access = read_json(evidence["evaluator_access"])
        require(object_fields(access, {"method", "account_refs", "channel_id", "access_test"})
                and access["method"] == "VERIFIED_ROLE_SEPARATED_MANUAL_HANDOFF"
                and access["account_refs"] == {r: p["account_ref"] for r, p in people.items()}
                and matches(access["channel_id"], r"channel-[a-z0-9-]{1,64}")
                and access["access_test"] != decisions["evaluator_access"]["evidence"],
                "Secure role-specific handoff is unavailable or unverified")
        check_evidence(root, access["access_test"])
        calibration = read_json(evidence["calibration_memo"])
        require(object_fields(calibration, {"memo", "calibration_record"})
                and calibration["memo"] != calibration["calibration_record"]
                and calibration["memo"] != decisions["calibration_memo"]["evidence"],
                "Approved evaluator-safe memo and calibration record must be separate")
        memo = check_evidence(root, calibration["memo"])
        try:
            memo.decode("utf-8")
        except UnicodeError:
            raise WorkflowError("Approved interpretation memo must be UTF-8 text") from None
        require(b"\0" not in memo, "Approved interpretation memo must be plain text")
        check_evidence(root, calibration["calibration_record"])
    except (WorkflowError, OSError) as error:
        return None, [str(error) if isinstance(error, WorkflowError) else "APPROVAL_EVIDENCE_UNAVAILABLE"]
    return {
        "fingerprint": sha(json_bytes(files)),
        "scope_sha256": scope,
        "coordinator_id": people["COORDINATOR"]["participant_id"],
        "people": people,
        "channel_id": access["channel_id"],
        "authorization": decisions["release"]["evidence"],
        "authorized_at_utc": decisions["release"]["decision_at_utc"],
        "memo": memo,
        "documents": files,
    }, []
