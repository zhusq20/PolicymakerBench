# Can historical robot import records distinguish employment outcomes?

**Caption.** Mean forecast probabilities and observed shares by within-year forecast quartile. The left panel concerns a decline in average employment. The right panel requires both a rise in producer-price-adjusted industrial output value and an increase in average employment. The outcomes are measured from the year before the first observed import to the following year. Error bars show descriptive 95% Wilson intervals for observed proportions.

**Conditions.** The 290 firms come from the Chinese manufacturing panel in [Tan (2024), version 1](https://doi.org/10.17632/vgnzgft54m.1). Cohorts cover 2006–2009. A conditional replay of the BeforeIT employment rule uses operating data through the prior year and the event year's reported import quantity and value. Within each cohort, firms are independently ranked for each outcome. Equal scores are ordered by anonymized case ID. Each tail receives the integer part of one quarter of the cohort, with remaining cases assigned to the center. Pooled group sizes are 71, 73, 75 and 71. The intervals assume independent firms and do not account for common shocks, model estimation or censoring.

**Interpretation.** Workforce reductions occurred in 13 of 71 firms in the lowest risk group and 35 of 71 in the highest. Joint expansion was more frequent than forecast in both lower quartiles. Neither observed series is monotone. The comparison identifies neither employer-initiated layoffs nor a causal effect of robots.

[Data](../results/calibration.csv) · [Plot](plot.py) · [LaTeX](forecast.tex)
