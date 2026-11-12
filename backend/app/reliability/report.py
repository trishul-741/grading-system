"""Self-contained escaped HTML/SVG reporting; no statistical calculations here."""

from html import escape
import json


def _fmt(value):
    return "unavailable" if value is None else f"{value:.4g}" if isinstance(value, (int, float)) else escape(str(value))


def _svg(body, title, *, height=260):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 {height}" role="img" '
            f'aria-label="{escape(title, quote=True)}"><title>{escape(title)}</title>{body}</svg>')


def _empty(message):
    return f'<p class="empty">{escape(message)}</p>'


def _scatter(points, title, x_label, y_label, *, y_range=(0, 100), identity=False, bias=None):
    if not points:
        return _empty("No compatible paired submissions are available.")
    lo, hi = y_range
    if hi <= lo:
        hi = lo + 1
    x = lambda value: 62 + value / 100 * 550
    y = lambda value: 213 - (value - lo) / (hi - lo) * 185
    body = '<path d="M62 28V213H612" fill="none" stroke="#8494a7"/>'
    if identity:
        body += f'<path d="M{x(0)} {y(0)}L{x(100)} {y(100)}" stroke="#a7b2c2" stroke-dasharray="5 4"/>'
    if bias is not None:
        body += f'<path d="M62 {y(bias)}H612" stroke="#bc5226" stroke-dasharray="5 4"/>'
    for px, py, label in points:
        body += f'<circle cx="{x(px):.3f}" cy="{y(py):.3f}" r="4.5" fill="#295cad" opacity=".75"><title>{escape(str(label))}: {_fmt(px)}, {_fmt(py)}</title></circle>'
    for value in (0, 25, 50, 75, 100):
        body += f'<text x="{x(value)}" y="230" text-anchor="middle" font-size="11">{value}</text>'
    for fraction in (0, .5, 1):
        value = lo + fraction * (hi - lo)
        body += f'<text x="53" y="{y(value)+4}" text-anchor="end" font-size="11">{_fmt(value)}</text>'
    body += f'<text x="337" y="251" text-anchor="middle" font-size="12">{escape(x_label)}</text>'
    body += f'<text transform="translate(15 122) rotate(-90)" text-anchor="middle" font-size="12">{escape(y_label)}</text>'
    return _svg(body, title)


def _bars(items, title, unit):
    available = [(str(label), value) for label, value in items if value is not None]
    if not available:
        return _empty("No observed values are available for this chart.")
    height = max(170, 45 + len(available) * 30)
    maximum = max(value for _, value in available) or 1
    body = ""
    for index, (label, value) in enumerate(available):
        top = 20 + index * 30
        body += (f'<text x="195" y="{top+15}" text-anchor="end" font-size="12">{escape(label[:28])}</text>'
            f'<rect x="205" y="{top}" width="{value/maximum*340:.3f}" height="21" fill="#3974b8"/>'
            f'<text x="{215+value/maximum*340:.3f}" y="{top+15}" font-size="12">{_fmt(value)}</text>')
    body += f'<text x="350" y="{height-7}" text-anchor="middle" font-size="12">{escape(unit)}</text>'
    return _svg(body, title, height=height)


def _distribution(submissions):
    scores = [run["score_percentage"] for row in submissions for run in row["runs"] if run["score_percentage"] is not None]
    if not scores:
        return _empty("No compatible completed model scores are available.")
    bins = [0] * 10
    for score in scores:
        bins[min(9, int(score // 10))] += 1
    return _bars([(f"{10*i}–{10*(i+1)}%", count) for i, count in enumerate(bins)],
                 "Completed-run score distribution", "Observed run count; repeated runs are not independent subjects")


def _variation(submissions):
    rows = [row for row in submissions if row["consistency"]["n"]]
    if not rows:
        return _empty("No completed repetitions are available.")
    height = max(170, 50 + len(rows) * 24)
    body = ""
    for index, row in enumerate(rows):
        yy = 22 + index * 24
        values = row["consistency"]
        body += f'<text x="88" y="{yy+4}" text-anchor="end" font-size="11">{escape(row["submission_id"][:8])}</text>'
        body += f'<path d="M{100+values["minimum"]*5:.3f} {yy}H{100+values["maximum"]*5:.3f}" stroke="#295cad" stroke-width="3"/>'
        for run in row["runs"]:
            if run["score_percentage"] is not None:
                body += f'<circle cx="{100+run["score_percentage"]*5:.3f}" cy="{yy}" r="3" fill="#bc5226"><title>Repetition {run["repetition"]}: {_fmt(run["score_percentage"])}%</title></circle>'
    body += f'<text x="350" y="{height-10}" text-anchor="middle" font-size="12">Score percentage; points are repetitions, lines are observed ranges</text>'
    return _svg(body, "Repeated-run variation by submission", height=height)


def _table(headers, rows):
    return ('<div class="table"><table><thead><tr>' + ''.join(f'<th>{escape(value)}</th>' for value in headers)
        + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join(f'<td>{_fmt(value)}</td>' for value in row) + '</tr>' for row in rows)
        + '</tbody></table></div>')


def render_report(data: dict) -> str:
    """All strings are escaped; SVG coordinates come only from numeric metrics."""
    experiment, dataset = data["experiment"], data["dataset"]
    submissions = data["submissions"]
    paired = [row for row in submissions if row["included_in_primary_agreement"]
              and row["model_mean_percentage"] is not None and row["human_reference_percentage"] is not None]
    scatter = [(row["human_reference_percentage"], row["model_mean_percentage"], row["submission_id"][:8]) for row in paired]
    differences = [(row["model_mean_percentage"] + row["human_reference_percentage"]) / 2 for row in paired]
    bias_points = [(mean, row["model_mean_percentage"] - row["human_reference_percentage"], row["submission_id"][:8])
                   for mean, row in zip(differences, paired)]
    span = max([abs(point[1]) for point in bias_points] + [5]) * 1.2
    criterion_chart = [(item["name"], item["agreement"]["mae"] / item["max_marks"] * 100
                       if item["agreement"]["mae"] is not None else None) for item in data["criterion_results"]]
    operational = data["operational"]
    latency = operational["latency"]["provider_request_ms"]
    cost = operational["cost"]
    agreement = data["human_agreement"]
    sections = [
        ("LLM versus human scores", _scatter(scatter, "LLM mean versus human reference", "Human reference (%)", "Model mean (%)", identity=True)),
        ("Score distribution", _distribution(submissions)),
        ("Repeated-run variation", _variation(submissions)),
        ("Criterion-level error", _bars(criterion_chart, "Criterion mean absolute errors", "MAE as percentage of that criterion maximum (visual comparison only)")),
        ("Agreement and bias", _scatter(bias_points, "Differences versus means", "Mean of model and human (%)", "Model minus human (percentage points)", y_range=(-span, span), bias=agreement["bias"])),
        ("Latency and cost", _bars([("Mean latency", latency["mean"]), ("Median latency", latency["median"])], "Provider request latency", "Milliseconds")
            + _bars([("Known cost subtotal", cost["known_cost"]), ("Cost / successful submission", cost["cost_per_successful_submission"])], "Configured token cost", cost["currency"] or "No explicitly configured pricing")
            + f'<p>{escape(cost["reason"] or "Cost uses explicit configured rates and observed token usage.")}</p>'),
    ]
    charts = ''.join(f'<section><h2>{escape(title)}</h2>{chart}</section>' for title, chart in sections)
    summary_rows = [(key.replace("_", " "), value) for key, value in dataset.items()]
    metrics = _table(["Metric", "Value"], [(name, agreement[name]) for name in (
        "n", "missing_pairs", "mae", "rmse", "bias", "exact_agreement", "within_tolerance_agreement")]
        + [("Pearson correlation", agreement["pearson"]["value"]), ("ICC(A,1)", agreement["icc"]["value"]),
           ("Quadratic weighted kappa", agreement["weighted_kappa"]["value"])])
    criterion_table = _table(["Criterion", "Maximum", "Paired n", "MAE (raw marks)", "Bias (raw marks)", "Mean repetition variance"],
        [(row["name"], row["max_marks"], row["agreement"]["n"], row["agreement"]["mae"],
          row["agreement"]["bias"], row["mean_within_submission_variance"]) for row in data["criterion_results"]])
    consistency_table = _table(["Submission", "Completed n", "Missing", "Mean (%)", "Sample SD", "Range", "CV", "Human reference (%)", "Human n", "Current input change"],
        [(row["submission_id"][:8], row["consistency"]["n"], row["consistency"]["missing"],
          row["consistency"]["mean"], row["consistency"]["standard_deviation"], row["consistency"]["range"],
          row["consistency"]["coefficient_of_variation"], row["human_reference_percentage"],
          row["independent_human_evaluator_count"], row["current_input_change"]) for row in submissions])
    configuration = escape(json.dumps({key: experiment[key] for key in (
        "provider", "model", "prompt_version", "generation_config", "rubric_sha256", "analysis_config", "repetitions")}, indent=2))
    encoded_data = escape(json.dumps(data, sort_keys=True, indent=2, allow_nan=False))
    caveats = ''.join(f'<li>{escape(value)}</li>' for value in data["limitations"])
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{escape(experiment['name'])} — reliability report</title>
<style>body{{font:16px system-ui,sans-serif;color:#192b42;background:#f4f7fb;margin:0;padding:32px;line-height:1.5}}main{{max-width:1160px;margin:auto}}header,section{{background:white;padding:24px;margin:0 0 20px;border:1px solid #dfe6ef;border-radius:10px}}h1{{margin-top:0}}h2{{font-size:21px}}svg{{width:100%;max-height:1200px}}table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{border-bottom:1px solid #dfe6ef;padding:8px;text-align:left}}.table{{overflow:auto}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}}.empty{{padding:24px;background:#f5f7fa}}.meta{{color:#52647a}}.charts{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,440px),1fr));gap:20px}}.charts section{{margin:0}}li{{margin-bottom:6px}}</style></head>
<body><main><header><p class="meta">Reproducible evaluation report · {escape(data['analysis_version'])}</p>
<h1>{escape(experiment['name'])}</h1><p>{escape(experiment['description'] or 'No dataset description supplied.')}</p>
<p><strong>Hypothesis:</strong> {escape(experiment['hypothesis'] or 'Not specified.')}</p>
<p>Status: {escape(experiment['status'])} · Experiment: {escape(experiment['id'])}</p>
<p class="meta">Analysis SHA-256: {escape(data['analysis_sha256'])}</p></header>
<section><h2>Dataset and missing data</h2>{_table(['Measure','Value'],summary_rows)}</section>
<section><h2>Model, prompt, rubric and generation configuration</h2><pre>{configuration}</pre></section>
<section><h2>Agreement with human reference</h2>{metrics}<p>One model mean and one human reference per submission. Agreement fractions range from 0 to 1; error and bias units are percentage points.</p>
<pre>{escape(json.dumps(agreement['confidence_intervals'],indent=2))}</pre></section>
<div class="charts">{charts}</div>
<section><h2>Repeated-run consistency</h2>{consistency_table}</section>
<section><h2>Criterion results</h2>{criterion_table}<p>Raw criterion errors are not pooled across different maxima. Only the chart rescales MAE by its criterion maximum.</p></section>
<section><h2>Adversarial robustness</h2><pre>{escape(json.dumps(data['adversarial'],indent=2))}</pre><p>Synthetic cases are identified separately. Reviewed implementation equivalence is required for controlled attack comparisons; no automatic penalty is applied.</p></section>
<section><h2>Operations and missing cost data</h2><pre>{escape(json.dumps(operational,indent=2))}</pre></section>
<section><h2>Limitations and statistical caveats</h2><ul>{caveats}</ul></section>
<section><h2>Reproducible analysis data and provenance</h2><details><summary>Complete JSON data used for this report</summary><pre>{encoded_data}</pre></details></section>
</main></body></html>'''
