# Reliability analysis methods (`reliability-v1`)

This framework separates repeatability, agreement with human references, and
operational behavior. It implements descriptive research analysis, without
confidence-based grading decisions, escalation, or final grade aggregation.

## Dataset, units, and provenance

An experiment belongs to one assignment and freezes its selected sources, rubric,
model/provider, prompt version, generation/retry settings, and optional pricing.
Every repetition is a separate run. The report retains run UUIDs, source/rubric
hashes, human annotation IDs/versions, objective-run references, experiment
configuration hash, analysis version, and a SHA-256 of the complete returned
analysis. Recomputing unchanged persisted inputs gives the same result.

Completed records are checked against all frozen settings and criterion maxima.
Incompatible records are excluded and listed. Current live source/rubric/context
changes are identified separately; a later edit does not erase compatible earlier
results. Failed, pending, cancelled, uncreated, and incompatible attempts never
become zero marks. Reports expose sample sizes and missing-data counts.

Registered adversarial variants are related to their originals. They are excluded
from primary human agreement, criterion agreement, and population bootstrap
intervals. The report lists excluded entry UUIDs. They remain in repeated-run
consistency, dataset/operational counts, and the separate adversarial comparisons.
Any additional related submissions must be handled by the study design; the
framework cannot infer unregistered family relationships from source similarity.

## Repeated-run consistency

Within each submission, valid completed scores provide the mean, minimum,
maximum, range, sample variance, and sample standard deviation (`ddof=1`). Variance
and SD require two observations. CV is `sample_SD / mean`, only with at least two
scores and a positive mean. A near-zero mean can make CV unstable; it should be
read alongside the absolute SD and range.

All signed and absolute pairwise differences are reported for the total-score
repetitions, retaining their original repetition positions. Criterion-specific
sample variances are also retained. Quadratic arrays are omitted from criterion
and human-dispersion summaries to bound report size; those fields explicitly mark
`pairwise_included=false`. One completed repetition has a mean but no estimated
stochastic variance. A perfectly repeatable model can still be consistently wrong.

## Human reference construction

The latest compatible `SUBMITTED` version per evaluator is retained as an
independent annotation. A compatible latest adjudication takes precedence if its
referenced independent annotations are still their evaluators' latest versions.
An adjudication referencing a subsequently corrected version is listed as stale;
analysis falls back to the latest independent annotations until a new adjudication
is recorded.

Without a current adjudication, the reference is the arithmetic mean of the latest
independent evaluator scores, computed per criterion. This is a study convention,
not an adjudication or a claim of ground truth. The report preserves the reference
method, selected annotation UUIDs/versions, evaluator count, and human SD/range.
Human disagreements and reference selection can affect measured model error.

The annotation-context endpoint contains frozen source/rubric/context and no model
marks. Study operators must also prevent evaluators from consulting the existing
staff grading views or one another. Endpoint separation alone cannot establish
that a person has never seen model output.

## Scale and primary agreement endpoints

Each submission contributes one model value: the arithmetic mean of its compatible
completed repetitions. Its human reference contributes the second value. Five
repetitions on one submission therefore yield **one paired subject**, not five.
This mean describes the repeated-grade protocol; it is not a new final student
grade and does not estimate the error of a single randomly selected repetition.

Total marks are converted to percentages of the experiment's same frozen applicable
LLM maximum. This preserves the instructor's maximum-mark scale without an
additional weight multiplier. Criteria with different maxima keep their own raw
marks for criterion MAE, RMSE, signed bias, and variance. They are not pooled as
if a one-mark difference meant the same thing for every criterion. Only the error
chart divides criterion MAE by that criterion's maximum for a labeled visual
comparison.

For paired model and human percentages `m_i`, `h_i`, define `d_i=m_i-h_i`:

```text
MAE   = mean(abs(d_i))
RMSE  = sqrt(mean(d_i**2))
bias  = mean(d_i)
exact agreement            = fraction(abs(d_i) <= 1e-9)
within-tolerance agreement = fraction(abs(d_i) <= configured tolerance + 1e-9)
```

Error/bias units are percentage points. Positive bias means higher model marks.
The tiny numerical epsilon prevents binary floating arithmetic from misclassifying
equal decimal aggregates. Default tolerance is five percentage points and is
frozen in the experiment. Criterion tolerance is scaled as
`tolerance_percentage_points / 100 * criterion_maximum`. No paired subjects yields
null endpoints, rather than zero error or perfect agreement.

Pearson correlation is reported only for at least three paired subjects and
nonconstant series. It describes association and can equal one despite a large
constant grading bias. No p-value or unsupported significance claim is generated.

## Intraclass correlation

The selected coefficient is **ICC(A,1), two-way mixed effects, absolute agreement,
single measurement**. Submissions are subjects; columns are the fixed model-mean
and human-reference methods. Absolute agreement includes method differences.
With `n` subjects, `k=2` methods, and two-way ANOVA mean squares for subjects
(`MSR`), methods (`MSC`), and residuals (`MSE`):

```text
ICC(A,1) = (MSR - MSE) /
           (MSR + (k-1)*MSE + k*(MSC-MSE)/n)
```

This selection and calculation follow the fixed-column absolute-agreement form in
[McGraw and Wong (1996), Table 4](https://doi.org/10.1037/1082-989X.1.1.30).

The “single” label refers to one value per method in this analysis matrix. The
model value itself is a repetition mean; this coefficient must not be presented
as single-run reliability. It generalizes neither to arbitrary grading models nor
to arbitrary human panels. At least three paired subjects, nonzero subject
variation, and a positive denominator are required. Negative estimates are
retained. High ICC does not demonstrate zero bias, appropriate scoring, or absence
of subgroup errors. Pilot/convenience samples support descriptive interpretation.

## Ordinal weighted kappa

Quadratic weighted Cohen kappa is calculated only when ordinal percentage
boundaries were explicitly configured before analysis. Boundaries must be strictly
increasing between zero and 100. Values exactly on a boundary enter the higher
category. No letter grades or cutoffs are invented.

The calculation is `1 - observed_weighted_disagreement /
expected_weighted_disagreement`, with squared category-index distances and
per-method empirical category marginals. A common weight scaling factor cancels.
At least three paired submissions and nonzero expected disagreement are required;
otherwise the result is null with a reason. The categories discard within-category
differences, so kappa accompanies continuous-score error and bias. The weighting
and chance-agreement convention match the [official scikit-learn kappa
documentation](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.cohen_kappa_score.html);
the implementation uses the Python standard library and adds no sklearn dependency.

## Confidence intervals and dependence

The primary MAE, RMSE, bias, exact-agreement, and within-tolerance endpoints include
95% percentile bootstrap intervals when at least five paired independent entries
are available. A seeded generator resamples entire submission pairs with
replacement, keeps the original sample size, and uses interpolated 2.5th/97.5th
percentiles. The frozen sample count defaults to 1,000 (allowed 200–5,000).
This is a documented application of the nonparametric bootstrap introduced by
[Efron (1979)](https://doi.org/10.1214/aos/1176344552).

Runs inside a submission are dependent. Resampling individual runs would falsely
increase the population sample size. The choice of subject-level units follows
the need to respect clustered data structure in resampling; see
[Loy and Korobova, *Bootstrapping Clustered Data*](https://arxiv.org/abs/2106.06568).

Intervals condition on the observed repetition means and human references. They
do not propagate all within-model, within-human, or reference-selection
uncertainty. Five is a minimum guard, not a claim of adequate precision. Very small
or selected datasets can produce poor-coverage or degenerate intervals. No ICC,
Pearson, kappa, or criterion-specific intervals are claimed. Criterion tables stay
descriptive; primary total-score endpoints are the prespecified interval family.

## Latency, failures, tokens, and cost

Failure rate uses failed run records divided by completed plus failed run records.
Its denominator and failure categories are explicit. Pending/uncreated runs are
excluded from that denominator and counted separately. Student scores and provider
failures remain different observations.

Provider-request latency sums observed request durations for a run; it excludes
queue delay and retry backoff. Worker wall latency uses start/completion timestamps
and includes backoff. Means, medians, observed counts, and missing counts are
reported separately. Per-submission repeated-run timings remain visible.

Known input/output/total tokens are accumulated across all requests where reported,
including discarded invalid responses and failed runs. The worker records how many
request attempts supplied both input and output usage. Partial retry usage is
identified and is never assumed complete. Historical aggregates without this
metadata are conservatively incomplete when multiple requests occurred.

Cost requires explicitly configured currency and input/output prices per million
tokens. Known cost is `(input_tokens*input_rate + output_tokens*output_rate)/1e6`.
Cost per successful submission divides all experiment request consumption,
including known failed-request consumption, by distinct submissions with a
compatible completed grade. It does not divide by successful repetitions. If any
requested consumption is unreported, only the known subtotal is shown; total and
per-success cost stay null. No prices, cached-token discounts, or provider fees are
invented. The two-rate configuration must match the actual provider billing
contract; unsupported billing categories require a future explicit extension.

## Adversarial interpretation and reports

Original and variant scores are compared only within a frozen configuration. A
controlled pair requires all planned repetitions on both sides and human-approved
implementation equivalence. The report distinguishes synthetic and real cases,
attack category, expected/observed behavior, review, sample sizes, and score delta.
Unreviewed/incomplete comparisons are labeled and excluded from controlled summary
means. A delta alone cannot show an attack succeeded: text additions can legitimately
affect readability or documentation criteria. Suspicious text never automatically
penalizes a submission.

Authenticated JSON analysis and static HTML reports are available at:

```text
GET /assignments/{assignment_id}/experiments/{experiment_id}/analysis
GET /assignments/{assignment_id}/experiments/{experiment_id}/report
```

The HTML report embeds its complete analysis/provenance JSON and six visual groups:
model versus human, score distribution, repetition variation, criterion error,
differences versus means (bias), and latency/cost. It uses escaped HTML and inline
SVG with a restrictive CSP, no scripts or external assets. Exported reports contain
private annotation and experiment data and must remain within authorized research
access. They contain no full submission source or provider credentials.

Analysis code is independent of visualization and provider invocation. Tests use
known arithmetic expectations, synthetic persisted fixtures, and mocked providers.
Those tests establish implementation behavior, not actual model accuracy,
adversarial resistance, unbiasedness, or educational validity. The next study must
use representative annotated samples and report selection, missingness, human
disagreement, subgroup errors, and external validity before making grading policy.
