# Milestone 8C statistical methods

Use E1 and E2's latest valid independent versions. The overall table pools
criterion rows descriptively. It has 300 paired judgments nested in 50
source groups. Each criterion has 50 paired judgments before rateability
filtering. Clustered criteria are not independent student observations.

For mutually rateable A/B/C judgments, rows of the confusion matrix are E1
and columns are E2. Let `n` be the count of those pairs, `n_ii` the diagonal
cells, and `r_i` and `c_i` the two marginals. Observed agreement is
`sum(n_ii) / n`. Expected agreement is `sum(r_i * c_i) / n²`.
Unweighted Cohen's kappa is `(observed - expected) / (1 - expected)`.
All categories are nominal, in the frozen order A/B/C, including zero-count
categories. The expected-agreement calculation uses the same filtered
pairs as the observed numerator. The implementation uses integer cell
counts to detect degeneracy before dividing.

With zero mutually rateable pairs, grade agreement and kappa are undefined.
If both raters use the same single category for every pair, expected
agreement is one and kappa is undefined even though exact agreement is
100%. If one rater is constant and the other varies, kappa may be defined.
Negative results remain visible. Marginal imbalance and small rateable
subsets can make interpretation difficult. Apply no universal cutoff.

Rateability agreement divides the count of both rateable or neither rateable
by all valid pairs. Report E1-only, E2-only and neither-rateable explicitly
and preserve all-pair marginals. A neither-rateable pair is a dispute under
the separate 8B eligibility policy. The adjudicator does not contribute to
the two-rater kappa. Adjudicated and unresolved cases remain visible.

Per-criterion highest observed disagreement is descriptive. Resolution
fractions use the disputed denominator, while dispute and adjudicated
rates use all records. This proposed plan contains no intervals, weighted
kappa, p-values or pooled claims of wider reliability. Any separately
approved bootstrap must resample entire source groups with six criteria
kept together, declare its seed and replicate count, and report undefined
replicates and the limits of a diversity-sampled pilot.
