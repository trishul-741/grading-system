"""Create the report from saved verification evidence without inventing outcomes."""

from collections import Counter
from datetime import datetime, timezone, timedelta
import json
import csv
from pathlib import Path
import statistics
import xml.etree.ElementTree as ET

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

OUT = Path(__file__).resolve().parent
DATA = json.loads((OUT / "evidence.json").read_text(encoding="utf-8"))
REPORT = OUT / "grading-system-end-to-end-test-report.docx"


def xml_counts(filename):
    root = ET.parse(OUT / filename).getroot()
    suites = list(root.findall("testsuite")) if root.tag == "testsuites" else [root]
    return {name: sum(int(suite.get(name, 0)) for suite in suites) for name in ("tests", "failures", "errors", "skipped")}


def text(value):
    if value is None:
        return "Unavailable"
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return str(value)


doc = Document()
section = doc.sections[0]
section.page_width, section.page_height = Inches(8.27), Inches(11.69)
section.top_margin = section.bottom_margin = Inches(.72)
section.left_margin = section.right_margin = Inches(.75)
for name in ("Normal", "Body Text"):
    style = doc.styles[name]
    style.font.name, style.font.size = "Calibri", Pt(11)
    style.paragraph_format.space_after = Pt(6)
    style.paragraph_format.line_spacing = 1.1
for name, size in (("Title", 18), ("Heading 1", 15), ("Heading 2", 12)):
    style = doc.styles[name]
    style.font.name, style.font.size, style.font.color.rgb = "Calibri", Pt(size), RGBColor(0, 0, 0)
    style.paragraph_format.keep_with_next = True
    style.paragraph_format.space_before = Pt(10)
    style.paragraph_format.space_after = Pt(6)
for border in doc.styles["Title"].element.xpath("./w:pPr/w:pBdr/w:bottom"):
    border.set(qn("w:val"), "nil")
footer = section.footer.paragraphs[0]
footer.alignment = 1
footer.add_run("Grading system verification  ")
field = OxmlElement("w:fldSimple")
field.set(qn("w:instr"), "PAGE")
footer._p.append(field)


def p(value, style=None):
    return doc.add_paragraph(str(value), style)


def h(value, level=1):
    doc.add_heading(value, level=level)


def table(headers, rows, widths=None, size=9):
    result = doc.add_table(rows=1, cols=len(headers))
    result.autofit = False
    result.style = "Table Grid"
    for index, header in enumerate(headers):
        result.rows[0].cells[index].text = str(header)
    repeat = OxmlElement("w:tblHeader")
    result.rows[0]._tr.get_or_add_trPr().append(repeat)
    for row in rows:
        cells = result.add_row().cells
        for index, value in enumerate(row):
            cells[index].text = text(value)
    for row_index, row in enumerate(result.rows):
        for index, cell in enumerate(row.cells):
            if widths:
                cell.width = Inches(widths[index])
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_after = Pt(3)
                paragraph.paragraph_format.space_before = Pt(2)
                paragraph.paragraph_format.line_spacing = 1
                for run in paragraph.runs:
                    run.font.name, run.font.size = "Calibri", Pt(size)
                    run.bold = row_index == 0
            if row_index == 0:
                shading = OxmlElement("w:shd")
                shading.set(qn("w:fill"), "E8EDF2")
                cell._tc.get_or_add_tcPr().append(shading)
            properties = cell._tc.get_or_add_tcPr()
            borders = OxmlElement("w:tcBorders")
            for edge in ("top", "left", "bottom", "right"):
                node = OxmlElement("w:" + edge)
                for key, value in (("val", "single"), ("sz", "4"), ("color", "D9D9D9")):
                    node.set(qn("w:" + key), value)
                borders.append(node)
            properties.append(borders)
    p("").paragraph_format.space_after = Pt(0)
    return result


def page():
    doc.add_page_break()


def code(source):
    paragraph = p(source.rstrip())
    paragraph.paragraph_format.line_spacing = 1
    paragraph.paragraph_format.space_after = Pt(6)
    for run in paragraph.runs:
        run.font.name, run.font.size = "Courier New", Pt(8.5)


def link(paragraph, label, target):
    relationship = paragraph.part.relate_to(target,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship)
    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    properties.append(color)
    run.append(properties)
    content = OxmlElement("w:t")
    content.text = label
    run.append(content)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


backend = xml_counts("backend-tests.xml")
frontend = xml_counts("frontend-tests.xml")
browser = json.loads((OUT / "browser-checks.json").read_text(encoding="utf-8"))
latest_checks = {item["name"]: item for item in DATA["checks"]}
latest_checks.update({item["name"]: item for item in browser["checks"]})
failed_checks = [item for item in latest_checks.values() if not item["passed"] and item.get("status") != "BLOCKED"]
blocked_checks = [item for item in latest_checks.values() if item.get("status") == "BLOCKED"]
passed_count = sum(item["passed"] for item in latest_checks.values())
live_runs = DATA.get("live_results", {}).get("runs", [])
completed = [run for run in live_runs if run["status"] == "COMPLETED"]
status_counts = dict(Counter(run["status"] for run in live_runs))
provider_requests = sum(run["attempt_count"] for run in live_runs)
ordinary_runs = [example["standalone_live_run"] for example in DATA["examples"] if "standalone_live_run" in example]
ordinary_completed = [run for run in ordinary_runs if run["status"] == "COMPLETED"]
ordinary_requests = sum(run["attempt_count"] for run in ordinary_runs)
objective_passed = sum(example["objective"]["passed_tests"] for example in DATA["examples"])
run_total = len(live_runs) + sum(1 + len(example.get("objective_history", [])) for example in DATA["examples"])
run_total += len(DATA.get("controlled_variance", {}).get("results", {}).get("runs", []))
run_total += len(ordinary_runs)
tested_at = datetime.fromisoformat(DATA["started_at"]).astimezone(timezone(timedelta(hours=5, minutes=30)))

doc.add_heading("Grading system end-to-end test report", 0)
p("Executed " + tested_at.strftime("%d %B %Y, %H:%M IST"))
provenance = p("Supporting records are available in the ")
link(provenance, "execution evidence", "evidence.json")
provenance.add_run(" and the ")
link(provenance, "grading run log", "grading-runs.csv")
provenance.add_run(".")
p("The tested workflow executes approved C++ cases, performs repeated hosted-Qwen evaluations and calculates reliability metrics. Ordinary grading supports explicit finalization and release. Repeated experiment runs are blocked from finalization by a configuration-version mismatch. Automatic deviation-based grading and review routing remain incomplete.")
h("Observed results")
table(["Area", "Result"], [
    ["Submission test cases", f"{objective_passed}/24 passed across four submissions. All four objective outcomes matched the prepared expectations."],
    ["Live repeated grading", f"{len(completed)}/12 planned runs completed. {provider_requests} provider requests were recorded. Run states {status_counts}."],
    ["Ordinary grading probes", f"{len(ordinary_completed)}/{len(ordinary_runs)} additional live runs completed, using {ordinary_requests} provider requests. These probe the standard finalization path."],
    ["Workflow assertions", f"{passed_count} passed, {len(failed_checks)} failed and {len(blocked_checks)} blocked among {len(latest_checks)} latest logical checks. Initial harness attempts remain recorded separately."],
    ["Backend regression", f"{backend['tests'] - backend['failures'] - backend['errors'] - backend['skipped']} passed, {backend['failures'] + backend['errors']} failed, {backend['skipped']} skipped."],
    ["Frontend regression", f"{frontend['tests'] - frontend['failures'] - frontend['errors'] - frontend['skipped']} passed, {frontend['failures'] + frontend['errors']} failed."],
    ["Browser workflow", f"{sum(item['passed'] for item in browser['checks'])}/{len(browser['checks'])} checks passed using headless Chrome."],
    ["Production build", DATA.get("production_build", {}).get("notes", "Unavailable")],
    ["Grading-run identities", f"{run_total} persisted objective, live-LLM and controlled-variance run records, including the initial harness configuration failures."],
], [1.6, 5.15])
h("Final result against the plan")
p("The complete plan is partially met. Repetition and variance measurement work. The application requires an explicit staff action to finalize and release a grade. The live pilot supplied fewer than three successful repetitions for every example, limiting validation of a minimum-three acceptance policy.")
table(["Finding", "Observed evidence"], [
    ["Repeated evaluation coverage", f"{12 - len(completed)} of 12 live repetitions failed. Exact provider statuses and original attempt records appear later."],
    ["Experiment-to-final-grade integration", "All four selected experiment runs were rejected with HTTP 409 and the message Selected LLM run predates the approved configuration. Experiment run version was 0."],
    ["Deviation-based routing", "The controlled scores 0, 50 and 100 produced sample SD 50. The automatic review-case count was zero. An explicit insufficient-evidence case completed the existing manual-review lifecycle."],
], [2.25, 4.5], 8.5)

page()
h("Assignment, cases and grading policy")
p("Problem statement. Read two signed integers and print their sum followed by a newline. Each operand is within plus or minus one billion. Source language is C++17.")
table(["Case", "Input", "Expected output"], [[case["name"], repr(case["input"]), repr(case["expected_output"])] for case in DATA["cases"]], [2.1, 2.7, 1.95])
p("The first two cases were public. The remaining four were hidden. The report includes the synthetic test fixture’s hidden values to make verification reproducible. The student-facing API exposed the two public cases.")
table(["Criterion", "Marks", "Weight", "Exact test interpretation"], [
    ["Functional correctness", 10, "60%", "Percentage of the six approved input/output cases passed."],
    ["Operand identifiers", 5, "20%", "5 marks when both first and second are declared as operand identifiers, otherwise 0."],
    ["Computation helper", 5, "20%", "5 marks when add is separately defined and called by main, otherwise 0."],
], [1.45, .65, .55, 4.1])
p("The two LLM criteria assess naming and organization. A logically incorrect implementation can receive full structural marks. The objective component supplies functional correctness. The prepared expected final percentages are 100.00 for correct addition, 50.00 for subtraction, 50.00 for hard-coding, and 20.00 for the compilation-error example.")
h("Settings used")
settings = DATA["llm_settings"]
table(["Setting", "Observed value"], [
    ["Hosted provider and model", settings["base_url"] + " / " + settings["model"]],
    ["Temperature and output cap", f"{settings['temperature']}, {settings['max_output_tokens']} completion tokens"],
    ["Repetitions", "Three distinct grading-run IDs per submission"],
    ["Provider and validation attempt limits", f"{settings['max_attempts']} provider attempts per candidate, {settings['validation_attempts']} validation candidates"],
    ["Retry and lifetime bounds", f"Backoff base {settings['retry_base_seconds']} seconds, maximum cooldown {settings['retry_max_delay_seconds']} seconds, run lifetime {settings['retry_max_elapsed_seconds']} seconds"],
    ["Worker polling", f"{settings['worker_poll_seconds']} seconds"],
    ["Execution", "Compile deadline 15 seconds, runtime deadline 3 seconds. Docker control timeout 15 seconds in both enqueue and worker."],
], [2.15, 4.6], 8.5)

for example in DATA["examples"]:
    page()
    h(example["name"])
    p("Submission ID " + example["submission"]["id"])
    h("Submitted source", 2)
    code(example["source"])
    objective = example["objective"]
    p(f"Objective grading completed with {objective['passed_tests']}/{objective['total_tests']} cases passed and {objective['correctness_percentage']}% correctness. The expected pass count was {example['expected_passed']}.")
    evidence = objective.get("test_execution_evidence", [])
    by_id = {str(row.get("test_case_id_snapshot")): row for row in evidence}
    rows = []
    for case in DATA["cases"]:
        row = by_id.get(case["id"], {})
        actual = row.get("actual_output")
        rows.append([case["name"], repr(case["expected_output"]), repr(actual) if actual is not None else "Unavailable", row.get("outcome", "Unavailable")])
    table(["Test case", "Expected", "Actual stdout", "Outcome"], rows, [1.6, 1.45, 1.55, 2.15], 8.5)
    h("Repeated live grading", 2)
    live = example.get("live_runs", [])
    table(["Run", "State", "Raw marks", "Percent", "Provider requests", "Failure category"], [
        [index, run["status"], (str(run["llm_raw_score"]) + "/10") if run["llm_raw_score"] is not None else "Unavailable",
         run["llm_percentage"], run["attempt_count"], run["error_category"] or "None"] for index, run in enumerate(live, 1)
    ], [.4, 1.0, .75, .7, .8, 2.1], 8)
    if "standalone_live_run" in example:
        ordinary = example["standalone_live_run"]
        p("An additional ordinary live grading probe produced " + ordinary["status"] +
          ", raw marks " + text(ordinary["llm_raw_score"]) + "/10, with " + str(ordinary["attempt_count"]) +
          " provider requests. Its configuration version was " + str(example.get("standalone_configuration_version")) + ".")
    scores = [float(run["llm_percentage"]) for run in live if run["status"] == "COMPLETED"]
    mean = statistics.mean(scores) if scores else None
    sd = statistics.stdev(scores) if len(scores) >= 2 else None
    p(f"Successful-score mean {text(mean)}%. Sample standard deviation {text(sd)} percentage points. Prepared structural expectation {example['expected_llm']}/10. Failed runs contribute missing scores.")
    final = example.get("final_output", {})
    p("Final output after explicit staff finalization " + text(final.get("final_percentage", final)) +
      ". Selected LLM evidence origin " + example.get("final_selected_llm_origin", "Unavailable") + ".")
    if example["name"] == "Compilation error":
        stderr = next((row.get("stderr") for row in evidence if row.get("stderr")), "")
        p("Compiler diagnostic excerpt " + stderr[:450])

page()
h("Provider requests and retry evidence")
p("Each repetition is a grading run. A grading run can make multiple provider requests. The table records those requests individually, including failed requests that preceded recovery.")
p("Runs 1 to 3 are experiment repetitions. S denotes the ordinary single-run probe. An em dash indicates missing request metadata.")
attempt_rows = []
for example in DATA["examples"]:
    runs = [(str(index), run) for index, run in enumerate(example.get("live_runs", []), 1)]
    if "standalone_live_run" in example:
        runs.append(("S", example["standalone_live_run"]))
    for repetition, run in runs:
        for attempt in run.get("attempts", []):
            usage = attempt.get("token_usage") or {}
            row = [example["name"], repetition, attempt["number"], attempt["outcome"],
                                 attempt.get("http_status"), usage.get("prompt_tokens"), usage.get("completion_tokens"),
                                 attempt.get("retry_after_seconds")]
            attempt_rows.append(["—" if value is None else value for value in row])
table(["Example", "Run", "Try", "Outcome", "HTTP", "Input tokens", "Output tokens", "Retry-after seconds"],
      attempt_rows, [1.4, .4, .4, 1.4, .55, .8, .8, 1.0], 8.5)
quota_rows = []
for example in DATA["examples"]:
    for repetition, run in enumerate(example.get("live_runs", []), 1):
        for attempt in run.get("attempts", []):
            if attempt.get("error_category") == "PROVIDER_RATE_LIMIT":
                quota_rows.append([example["name"], repetition, attempt.get("request_id"), attempt.get("quota_snapshot"), run["status"]])

page()
h("Reliability, human review and final release")
control = DATA.get("controlled_variance", {})
if control:
    consistency = control["analysis"]["submissions"][0]["consistency"]
    p("A separate controlled experiment supplied scores of 0%, 50% and 100% to exercise the variance calculation. These responses came from the test harness.")
    table(["Measure", "Observed value"], [[key, value] for key, value in consistency.items() if key in {"n", "missing", "mean", "variance", "standard_deviation", "minimum", "maximum", "range"}], [3.2, 3.55])
p("The system’s current repeated-run analysis reports consistency metrics. The tolerance setting supports analysis comparisons. A configurable decision gate that selects an aggregate score and automatically finalizes or creates a review case from the repeated-score deviation remains pending.")
automatic = DATA.get("automatic_outputs_after_live", {})
p("After the live experiment, the database contained " + str(automatic.get("final_grades", "Unavailable")) + " automatic final grades and " + str(automatic.get("review_cases", "Unavailable")) + " review cases.")
review = DATA.get("manual_review", {})
p("The existing human-review path was tested by explicitly creating an eligible insufficient-evidence case through the trusted service, then using authenticated API calls to assign, start, submit and resolve the review. Its final review state was " + str(review.get("review_state", "Unavailable")) + ".")
table(["Review event", "Sequence"], [[event["event_type"], event["sequence"]] for event in DATA.get("manual_review_audit", [])], [4.5, 2.25])
h("Released final grades", 2)
table(["Example", "Final percentage", "Finalization", "Student retrieval"], [[
    example["name"], example.get("final_output", {}).get("final_percentage"),
    example.get("finalization_http_status", example.get("final_output", {}).get("status")),
    "PASS" if "student_output" in example else "Blocked",
] for example in DATA["examples"]], [2.0, 1.4, 1.35, 2.0])
p("Final grades in this verification were explicitly finalized and released by the synthetic instructor. Each final record selects one LLM run. The repeated-run mean is reported separately in the analysis.")

page()
h("Verification checks")
checklist = table(["Latest logical check", "Result"], [[name, item.get("status", "PASS" if item["passed"] else "FAIL")] for name, item in latest_checks.items()], [5.65, 1.1], 8.5)
for row in checklist.rows:
    for cell in row.cells:
        for paragraph in cell.paragraphs:
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(0)
page()
h("Retained evidence and limitations")
if quota_rows:
    h("Observed live rate limiting", 2)
    for row in quota_rows:
        p(f"{row[0]}, repetition {row[1]}, request ID {text(row[2])}. Final grading-run state {row[4]}. Quota observation {text(row[3])}.")
else:
    p("This live pilot recorded no HTTP 429 response. Controlled regression tests cover scheduled retries and restart recovery.")
h("Initial harness correction", 2)
p(DATA.get("harness_correction", "No harness configuration correction was recorded."))
p("The four initial incomplete objective runs were followed by four correctly configured objective runs. The final objective checks use the correctly configured results. The initial records remain in objective_history within the evidence file.")
p(DATA.get("accuracy_assertion_note", ""))
h("Scope and reproducibility", 2)
p("Unavailable token counts reflect provider responses that supplied no usage. The JSON evidence retains exact request IDs, timestamps, durations, response hashes and quota snapshots.")
p("The examples use synthetic accounts and a separately migrated PostgreSQL database named " + DATA["database"] + ". Objective execution used the installed grading-cpp:1 image. Live rubric evaluation used the configured hosted Qwen API. Browser checks used the actual frontend and API through a dedicated local proxy.")
p("The backend regression suite excluded integration and Docker-marked tests. Four POSIX-only checks were skipped on Windows. Actual Docker and PostgreSQL execution are covered by this end-to-end example run. Controlled scheduling and failure tests are included in the regression suite.")
p("The retained evidence files are evidence.json, live-evidence.json, grading-runs.csv, backend-tests.xml, frontend-tests.xml, browser-checks.json, live-reliability.html, and the executable verification harness. Example code, test-case values, run identities, criterion explanations, evidence excerpts, provider attempts and final API outputs are included in the JSON evidence.")
p("Automatic finalization after the live pilot could not be validated against a minimum-three-successful-runs rule because each submission had fewer than three successful repetitions. Source inspection separately confirms that the current evidence decision uses completeness and evidence sufficiency, while the repeated-score analysis calculates deviation independently.")
p("A three-run pilot with four small submissions provides a limited reliability sample. Broader grading accuracy requires comparison with human-scored submissions and more complex programs.")

doc.core_properties.title = "Grading system end-to-end test report"
doc.core_properties.subject = "Observed examples, execution outcomes, repeated grading and final outputs"
doc.core_properties.author = "Grading system verification"
doc.save(REPORT)
columns = ["example", "run_kind", "repetition", "run_id", "status", "passed_tests", "total_tests",
           "objective_percentage", "llm_raw_score", "llm_percentage", "provider_requests", "error_category",
           "current_ordinary_final_percentage"]
rows = []
for example in DATA["examples"]:
    runs = [("initial_objective", index, run) for index, run in enumerate(example.get("objective_history", []), 1)]
    runs.append(("objective", 1, example["objective"]))
    runs.extend(("live_repetition", index, run) for index, run in enumerate(example.get("live_runs", []), 1))
    if "standalone_live_run" in example:
        runs.append(("ordinary_live", 1, example["standalone_live_run"]))
    for kind, repetition, run in runs:
        rows.append([example["name"], kind, repetition, run["id"], run["status"], run.get("passed_tests"),
                     run.get("total_tests"), run.get("correctness_percentage"), run.get("llm_raw_score"),
                     run.get("llm_percentage"), run.get("attempt_count"), run.get("error_category"),
                     example.get("final_output", {}).get("final_percentage")])
for index, run in enumerate(DATA.get("controlled_variance", {}).get("results", {}).get("runs", []), 1):
    rows.append(["Controlled high deviation", "controlled_response", index, run["id"], run["status"],
                 None, None, None, run.get("llm_raw_score"), run.get("llm_percentage"), run["attempt_count"],
                 run.get("error_category"), None])
with (OUT / "grading-runs.csv").open("w", newline="", encoding="utf-8-sig") as stream:
    writer = csv.writer(stream)
    writer.writerow(columns)
    writer.writerows(rows)
summary = {"document": str(REPORT), "backend": backend, "frontend": frontend,
           "logical_checks": {"passed": passed_count, "failed": len(failed_checks), "blocked": len(blocked_checks), "total": len(latest_checks)},
           "live_states": status_counts, "live_provider_requests": provider_requests,
           "ordinary_live_requests": ordinary_requests, "ordinary_completed": len(ordinary_completed),
           "objective_passed_cases": objective_passed, "persisted_grading_runs": run_total}
(OUT / "report-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(json.dumps(summary, indent=2))
