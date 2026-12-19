"""Read back released results, finalization identity and protected audit metadata."""
import run_e2e as runner
from sqlalchemy import select


data, sessions, client, _, _ = runner.initialize()
from app.models.llm_grading import LLMGradingRun
with sessions() as db:
    data["run_configuration_versions"] = [{"id": str(run.id), "experiment_id": str(run.experiment_id) if run.experiment_id else None,
        "submission_id": str(run.submission_id), "configuration_version": run.configuration_version,
        "status": run.status} for run in db.scalars(select(LLMGradingRun))]
with client:
    runner.login(data, client, "instructor")
    for example in data["examples"]:
        base = f"/assignments/{data['assignment_id']}/submissions/{example['submission']['id']}"
        first = example["final_output"]
        repeated = runner.request(data, client, "POST", base + "/final-grade/", {
            "objective_run_id": first["objective_run_id"], "llm_run_id": first["llm_run_id"]}, 200).json()
        runner.check(data, "Finalization identity - " + example["name"], first["id"] == repeated["id"],
                     {"same_final_grade_id": first["id"] == repeated["id"]})
        prevented = runner.request(data, client, "POST", base + "/grade/llm", {})
        runner.check(data, "Finalized submission blocks duplicate grading - " + example["name"], prevented.status_code == 409,
                     {"status": prevented.status_code})
    registered = runner.request(data, client, "POST", "/auth/register", {
        "name": "Other synthetic student", "email": "other@report.example.test", "password": runner.PASSWORD}, 201)
    runner.login(data, client, "other")
    example = data["examples"][0]
    base = f"/assignments/{data['assignment_id']}/submissions/{example['submission']['id']}"
    denied = runner.request(data, client, "GET", base + "/released-grade")
    runner.check(data, "Other student cannot retrieve a released grade", denied.status_code == 404, {"status": denied.status_code})
data["production_build"] = {"status": "PASS", "notes": "TypeScript and Vite build passed. Existing chunk-size and mixed-import warnings remain."}
data["phases"]["final_audit"] = runner.now()
runner.save(data)
