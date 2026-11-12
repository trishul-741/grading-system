# Synthetic reliability pilot

`reliability-pilot-synthetic.html` is a standalone, script-free report containing
six visualization groups. The adjacent JSON contains the exact analysis data and
its SHA-256. No server, external font, network request, or provider credential is
required to view the report.

This is a pipeline demonstration, not a research result. It uses five independent
synthetic fixture entries and one related comment-injection variant, two simulated
human raters, two criteria with different maxima, and five deterministic mock
grading repetitions per entry. The variant is excluded from the primary human
agreement and bootstrap sample. All 30 provider calls and their token counts are
synthetic. Recorded durations measure local mock/pipeline activity. Provider
pricing is unconfigured, so cost remains unavailable.

Regenerate from the repository root with the existing virtual environment:

```powershell
$env:RELIABILITY_EXPORT_EXAMPLE_DIR = (Join-Path (Get-Location) 'docs\examples')
.\.venv\Scripts\python.exe -m pytest backend/tests/test_reliability_demo.py -q
Remove-Item Env:RELIABILITY_EXPORT_EXAMPLE_DIR
```

The ordinary test writes only into pytest's temporary directory. Explicit example
exports must remain inside the repository. A regeneration creates new audit UUIDs
and timestamps, so its analysis hash may differ. Re-analysis of the same persisted
records is tested to reproduce the same hash; the exported JSON preserves the
inputs and provenance used by this particular report.
