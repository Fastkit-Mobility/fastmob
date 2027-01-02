# Fitting distance distributions and gravity models

**Question.** How does Fastkit-Mobility estimate a distance law or a gravity model, how sure can I be of the result, and what must I report so that a reader can check it?

This page explains the estimators, their limits and what to report. The [Compare to mobility laws](compare-to-mobility-laws.md) notebook fits distributions, while [Validate against census flows](validate-against-census-flows.md) works with flows. [Validate mobility with GeoLife](validate-mobility-geolife.md) starts with GPS tracks and fits a trip-length law and a gravity distance-decay parameter. It compares gravity and radiation models on held-out data.

## Distributions of distances

`fit_distance_distribution` fits one family to positive values (jump lengths, trip lengths, radii of gyration) by maximum likelihood. `compare_distance_distributions` fits several and ranks them.

| Step | What is done, and why it matters |
| --- | --- |
| Range | The fit excludes values outside `[xmin, xmax]` and zeros, and counts them in `n_excluded`. By default the range runs from the smallest positive value to the largest. Estimates depend on the range. Repeated check-ins at one place often produce zeros, which cannot be used in a power law. Raise `xmin` to ignore GPS noise, or let `select_xmin` pick it by the KS distance (Clauset et al., 2009). Set `xmax` to the largest possible distance in the study area (the diagonal of its bounding box, or half the Earth's circumference for global data). The library warns if you leave it at the sample maximum, since ending the fit there can hide a cutoff. |
| Grouping | By default the likelihood uses counts from 200 geometric bins across the range. The likelihood costs the same to compute for a million values as for a thousand. To avoid binning, use `likelihood="exact"` to compute it from individual values. This is slow beyond about 10^5 values. |
| Likelihood | Each family is normalised on the same range, and the multinomial log-likelihood of the bin counts is maximised. Families are comparable: they explain the same data on the same range. |
| Uncertainty | The estimator resamples bin counts (100 bootstrap replicates by default) and refits the model. The report gives each parameter's standard error and percentile interval. Values from the same person are dependent. Pass `groups=` with IDs such as the user of each jump to resample whole people. This gives wider intervals that account for the dependence. |
| Fit quality | The KS distance between the empirical and the fitted cumulative distribution; with `n_gof` above 0, a parametric-bootstrap p-value. See the caveat below. |
| Comparison | The report gives AIC and BIC, their differences from the best model, and the Akaike weight. Use the likelihood-ratio test for nested families and the Vuong test for the others. |
| Search range | Each parameter is searched within a range (`bounds=` changes it). A fit that ends on the edge of its range is flagged. |

The fit supports the exponential `exp(-x / kappa)`, the log-normal and three power laws. These are the plain `x^-beta`, the shifted `(x + r0)^-beta` and the truncated `(x + r0)^-beta exp(-x / kappa)` of González et al. (2008). The shifted and truncated power laws differ only by the cutoff `kappa`. Comparing them shows whether the data support a cutoff at all.

### Reading the result

- **A parameter at its bound.** Each parameter has a search range. When an estimate equals a bound, `at_bound` lists it, and the data do not identify the parameter. `DistributionFit.limits` lists bounds at which one family reduces to another. At its lower bound, `r0` makes the shifted power law a power law and makes the truncated power law a power law with an exponential cutoff. At its upper bound (1,000 times `xmax` by default), `kappa` makes the truncated power law a shifted power law. At any other bound the fit is degenerate (`DistributionFit.degenerate`), as with a shifted power law whose `beta` is at its upper limit. A truncated power law with `kappa` at its upper bound fits a shifted power law below `xmax`. Even a fitted `kappa` of 10^8 km does not count as evidence for a cutoff in that case. The standard error and interval are NaN. Report that the cutoff is unidentified. `fit.profile("kappa")` gives a profile-likelihood interval whose open end reads "kappa is at least X km". It finds each end by bisection without relying on a grid. Its `nuisance_at_bound` lists other parameters that hit a bound along the profile. A parameter listed there contributes to the interval through a degenerate fit. Use `bounds=` to show that the conclusion does not depend on the search range.
- **Independence.** The intervals and the p-value assume that the values are independent. Jumps from the same person are not, so intervals computed without `groups=` understate the uncertainty about people in general (they describe the fitting error only).
- **Goodness of fit.** With thousands of observations the test rejects every simple model because it detects tiny departures. Report the KS distance and the AIC difference, inspect the fit on the data and read the p-value alongside those checks. A small p-value does not mean the model is useless, and a large one does not prove it right.
- **Testing for a cutoff.** Use `likelihood_ratio_test(shifted, truncated)` to test for a cutoff. The case without a cutoff is a boundary of the model (`kappa` to infinity). At that boundary the asymptotic p-value uses a mixture of chi-squared distributions. It is too small when `xmax` clips the data or the test is far in the tail. Report the parametric-bootstrap p-value from `n_bootstrap=`. The same function tests `powerlaw` against `shifted_powerlaw`.
- **Families that are not nested.** Use `vuong_test(a, b)` to compare the fit of two families, such as a log-normal and a truncated power law. With a small statistic, the fit of the two families is indistinguishable on those data, whatever the AIC difference. Like the other tests, it treats the values as independent.
- **Several families.** Fits with an AIC difference below about 2 are indistinguishable on those data. Akaike weights express relative support within the set you compare. They do not estimate the probability that a family is true. The likelihood uses binned counts. Compare differences in likelihood between families and disregard the absolute values. First check `at_bound`. Apart from the family limits listed above, a parameter at a bound indicates a degenerate fit, as when a shifted power law's `beta` equals its upper limit. The AIC rank for such a fit means little. By default, `compare_distance_distributions` ranks the fits marked in the `degenerate` column last. It measures `delta_aic` from the best fit outside that group and excludes the group from the Akaike weights. Pass `degenerate_last=False` for the plain ranking. The AIC differences and weights assume independent values and overstate the evidence when many values come from the same people.
- **Which estimate to report.** The histogram grid search and the maximum-likelihood fit give different exponents on the same data (for the check-in jumps 1.61 against 1.76, because their ranges and estimators differ). Report the maximum-likelihood one, with its range and interval.
- **The range.** Each fit is conditional on the chosen `xmin`. `select_xmin` fits a grid of candidates and picks the one with the smallest KS distance. Use the full table it returns to report how the estimate changes with `xmin`. The final fit's intervals exclude uncertainty about the selected `xmin`.
- **The earlier fit.** The plotting helpers use `fit_values_to_truncated_powerlaw` to fit a log histogram by grid search without estimating uncertainty. For a result you plan to report, use `fit_distance_distribution`.

## Gravity models

`Gravity.fit` fits `flow ∝ origin^a * destination^b * f(distance)` by Poisson regression with a log link (Flowerdew and Murray, 1982), the standard estimator for flow counts (Santos Silva and Tenreyro, 2006, discuss its use for gravity models).

| Output | Meaning |
| --- | --- |
| `fit_summary()` | Estimate, standard error, 95% confidence interval and p-value of each parameter. The distance row is `distance_coefficient`, the exponent in `flow ∝ distance^gamma` (negative), or `distance_decay` for the exponential form, in km⁻¹. |
| `fit_statistics()` | Number of flows, log-likelihood, deviance, pseudo R-squared (one minus the deviance over the null deviance) and the dispersion. |

- **Sandwich standard errors.** Flow data are almost always overdispersed. Their variance exceeds their mean, and the Poisson model underestimates standard errors. The dispersion in `fit_statistics()` (Pearson chi-squared per degree of freedom) is 1 for a good Poisson fit and well above 1 for real flows (about 16 for the check-in flows in the notebook). For expanded sample counts, dispersion also reflects the size of the weights. Do not read it as behavioural overdispersion there. To account for overdispersion, `Gravity.fit` reports sandwich standard errors by default and leaves the estimates unchanged. Pass `robust=False` for model-based errors, or choose the estimator with `cov_type` (`"HC0"`, `"HC1"` or `"nonrobust"`). HC1 multiplies HC0 by `n / (n - k)`, the small-sample factor of Stata's `robust` option and R's `sandwich::vcovHC(type = "HC1")`. For the singly constrained model, HC1 counts the origin levels in `k`. Use HC1 to match an analysis made with those tools. `fit_statistics()` reports which estimator it used.
- **Singly or globally constrained.** The singly constrained model matches the outflow of each origin by fitting one free level per origin. It estimates the distance exponent from how flows spread among destinations. Choose it when you observe the origin totals, as in a census or the origins of a sample. The globally constrained model uses one scale and fits only if each origin's total flow follows the model.
- **Sizes of origin and destination.** By default, the catalogue column `relevance_column` gives the size of both sides. To give them separate sizes, pass `origin_relevance_column` for a measure such as residents or departures and `destination_relevance_column` for a measure such as jobs or arrivals. Only the globally constrained model has an origin-size exponent. The singly constrained model absorbs origin size in the origin's own level, and `Gravity.fit` raises an error if you name an origin column there.
- **Zeros.** A table of observed flows (such as the output of `trajectory_to_od`) lists only the pairs that have flow. Fitting those alone leaves out the long pairs that nobody travelled and flattens the distance decay (for the check-in flows in the notebook, -1.21 without them and -1.40 with them). To account for them, `Gravity.fit` adds each missing catalogue pair as a flow of 0 (`include_zeros=True`) for origins that have at least one flow. The singly constrained fit uses one row per pair. With 1,000 locations it takes about 400 MB and 10 seconds, and the estimator solves for the origin levels without building dummy columns. This is the point of the Poisson estimator that Santos Silva and Tenreyro (2006) recommend.
- **Unweighted samples.** A bias that depends only on the origin (more people sampled in some home zones) does not bias the distance exponent of a singly constrained fit when the model holds, but the weights do change the estimate and its precision in a finite sample, and they change the flow levels. Weight the sample before comparing absolute flows (see the notebook).
- **Pseudo R-squared.** It compares the deviance with that of a model with only a constant. In the singly constrained model, origin size accounts for most of the explained deviance. A high value does not establish that the distance law fits. Check the distance coefficient and its interval.
- **Relevance.** Destination relevance may come from the flows you are fitting. Counting check-ins at the destination is one such measure. In that case, the destination exponent is partly circular. Prefer an independent size such as population or jobs.
- **Zones.** The exponent depends on the zone size and on the range of distances in the data. Report both.

## Comparing flows

`compare_flow_models` scores model flows against observed flows over a common set of origin-destination pairs.

| Score | Meaning |
| --- | --- |
| `cpc` | Common part of commuters: `2 * sum(min(observed, model)) / (sum(observed) + sum(model))`. 1 is identical. |
| `cpl` | Common part of links: the same for the sets of pairs that have a flow, whatever its size. |
| `r_squared`, `spearman` | Squared Pearson and rank correlation of the pair flows. |
| `poisson_deviance`, `pseudo_r_squared` | Fit of the model flows as the mean of Poisson counts, against a model that predicts the average flow everywhere. |

The comparison uses the same set of pairs for each model. By default it includes every pair of the observed table's locations. This makes the rows comparable and keeps a model's score independent of which other models you score. Report `n_pairs`. With `pairs="union"` the set includes pairs that have flow in any table, and adding a model changes the others' scores. The zone size affects all scores. CPC is dominated by the largest flows and can be high even if many small flows fit poorly. Check the rank correlation too. CPL is informative only for integer (sampled) flows. Expected flows are positive for every pair and give a fixed CPL. Scoring a model on the observed flows it was fitted to gives an in-sample score. Compare it with a parameter-free model (radiation) or score it on held-out flows, as the notebook does.

## What to report

1. The data, the filtering, and the number of values or flows used.
2. For distributions, report the family, `[xmin, xmax]` and `n_excluded`. Give the estimates and their intervals. State how many bootstrap replicates you ran and whether you resampled by person (`groups=`). List parameters at a bound and give the KS distance, along with the p-value and its replicates. Include the search `bounds` if you changed them. Compare the alternatives using AIC and weights and the likelihood-ratio or Vuong test. State which fits were degenerate.
3. For gravity fits, specify the deterrence function and constraint type. State whether the fit included zero pairs and which standard errors you used (sandwich or model-based). Give the estimates with intervals and report the dispersion, zone size and source of the relevance.
4. When validating against a reference table, report the weighting and zone size. Give the scores and include the same scores for a simple baseline such as the unweighted sample.
5. The version of Fastkit-Mobility and the random seeds.

## References

- González, M. C., Hidalgo, C. A. & Barabási, A.-L. (2008). Understanding individual human mobility patterns. *Nature* 453, 779-782.
- Clauset, A., Shalizi, C. R. & Newman, M. E. J. (2009). Power-law distributions in empirical data. *SIAM Review* 51, 661-703.
- Flowerdew, R. & Murray, A. (1982). A method of fitting the gravity model based on the Poisson distribution. *Journal of Regional Science* 22, 191-202.
- Santos Silva, J. M. C. & Tenreyro, S. (2006). The log of gravity. *The Review of Economics and Statistics* 88, 641-658.
- Chernoff, H. (1954). On the distribution of the likelihood ratio. *Annals of Mathematical Statistics* 25, 573-578.
- Vuong, Q. H. (1989). Likelihood ratio tests for model selection and non-nested hypotheses. *Econometrica* 57, 307-333.
- Simini, F., González, M. C., Maritan, A. & Barabási, A.-L. (2012). A universal model for mobility and migration patterns. *Nature* 484, 96-100.

## Next steps

- Fit and compare the distributions of your own jump lengths: [Compare to mobility laws](compare-to-mobility-laws.md).
- Check flows against a reference table: [Validate against census flows](validate-against-census-flows.md).
- The whole cycle on GPS tracks: [Validate mobility with GeoLife](validate-mobility-geolife.md).

## Related API

[`fit_distance_distribution`](../reference/fitting.md#fastmob.measures.fitting.distance_distribution.fit_distance_distribution) ·
[`compare_distance_distributions`](../reference/fitting.md#fastmob.measures.fitting.distance_distribution.compare_distance_distributions) ·
[`DistributionFit`](../reference/fitting.md#fastmob.measures.fitting.distance_distribution.DistributionFit) ·
[`select_xmin`](../reference/fitting.md#fastmob.measures.fitting.xmin_selection.select_xmin) ·
[`likelihood_ratio_test`](../reference/fitting.md#fastmob.measures.fitting.distribution_tests.likelihood_ratio_test) ·
[`vuong_test`](../reference/fitting.md#fastmob.measures.fitting.distribution_tests.vuong_test) ·
[`Gravity.fit`](../reference/models.md#fastmob.models.gravity.Gravity.fit) ·
[`compare_flow_models`](../reference/measures/evaluation.md#fastmob.measures.evaluation.compare_flow_models)
