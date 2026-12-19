"""Verify ordinary grading independently of experiment-run finalization."""
from decimal import Decimal
import time

import run_e2e as runner


def main():
    data, sessions, client, settings, _ = runner.initialize()
    from app.llm_grading.worker import LLMGradingWorker
    from app.models.llm_grading import LLMGradingRun
    from uuid import UUID

    aid = data["assignment_id"]
    with client:
        runner.login(data, client, "instructor")
        for example in data["examples"]:
            sid = example["submission"]["id"]
            runner.check(data, "Finalize experiment run - " + example["name"],
                         example.get("finalization_http_status") == 200,
                         {"http_status": example.get("finalization_http_status"), "response": example.get("final_output")})
            example["experiment_finalization_output"] = example.get("final_output")
            example["experiment_finalization_http_status"] = example.get("finalization_http_status")
            base = f"/assignments/{aid}/submissions/{sid}"
            queued = runner.request(data, client, "POST", base + "/grade/llm", {}, 202).json()
            consumer = LLMGradingWorker(settings, session_factory=sessions)
            deadline = time.monotonic() + 240
            while time.monotonic() < deadline:
                consumer.run_once()
                current = runner.request(data, client, "GET", base + "/llm-grading-runs/" + queued["id"], expected=200).json()
                example["standalone_live_run"] = current
                runner.save(data)
                if current["status"] in {"COMPLETED", "FAILED"}:
                    break
                time.sleep(15)
            with sessions() as db:
                actual = db.get(LLMGradingRun, UUID(queued["id"]))
                example["standalone_configuration_version"] = actual.configuration_version
            runner.check(data, "Ordinary live evaluation completes - " + example["name"], current["status"] == "COMPLETED",
                         {"status": current["status"], "requests": current["attempt_count"], "failure": current["error_category"]})
            if current["status"] != "COMPLETED":
                example["ordinary_finalization"] = {"status": "BLOCKED", "reason": "The ordinary live LLM run did not complete."}
                continue
            final = runner.request(data, client, "POST", base + "/final-grade/", {
                "objective_run_id": example["objective"]["id"], "llm_run_id": current["id"]})
            example["ordinary_finalization_http_status"] = final.status_code
            example["ordinary_finalization"] = final.json()
            runner.check(data, "Ordinary finalization succeeds - " + example["name"], final.status_code == 200,
                         {"status": final.status_code, "response": final.json()})
            if final.status_code == 200:
                example["final_output"] = final.json()
                example["finalization_http_status"] = 200
                example["final_selected_llm_origin"] = "live Qwen ordinary single-run grading"
                expected = Decimal(str(example["objective"]["correctness_percentage"])) * Decimal("0.6") + Decimal(current["llm_percentage"]) * Decimal("0.4")
                runner.check(data, "Weighted final grade - " + example["name"], abs(Decimal(final.json()["final_percentage"]) - expected) <= Decimal("0.01"),
                             {"expected": str(expected), "observed": final.json()["final_percentage"]})
                example["release"] = runner.request(data, client, "POST", base + "/final-grade/release", {"final_grade_id": final.json()["id"]}, 200).json()
                runner.login(data, client, "student")
                example["student_output"] = runner.request(data, client, "GET", base + "/released-grade", expected=200).json()
                runner.check(data, "Student receives released grade - " + example["name"], True, example["student_output"])
                runner.login(data, client, "instructor")
            runner.save(data)
            time.sleep(settings.worker_poll_seconds)
    data["phases"]["ordinary_finalization_probe"] = runner.now()
    runner.save(data)


main()
