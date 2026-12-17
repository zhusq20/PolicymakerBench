# Weekly pay losses after displacement by prior work schedule

The dots show the share of reemployed workers who lost at least 20% of their real weekly pay. Each symbol is a weighted survey share or a weighted average of individual probabilities. Row labels give unweighted counts. Vertical offsets within each row separate the four estimates.

The sample pools 1,133 records from the January 2020, 2022, 2024 and 2026 US CPS Displaced Worker Supplements. Workers lost a job in 2018 or later, had at least a one-week gap and reported their old hourly rate and usual hours at that rate. All forecasts use the length of the gap. The models use data through 2018 and have no access to the worker's new occupation, pay or schedule. The previous model averages over possible occupations. Direct risk uses logistic regression. The last model integrates over possible schedules and earnings per hour, with a final adjustment to the weekly loss frequency in the 2016 and 2018 surveys. Earnings per hour include any additional compensation in weekly pay.

Prior schedules over 40 hours have the largest observed risk and the largest gap between the survey and the previous model. That group has just 79 records. Differences across schedules are descriptive. For a comparison of individual prediction errors see the [paired estimates](../results/hours_paired.csv).

[Data](../results/hours_scores.csv) · [Plot script](plot_hours.py) · [PDF](hours.pdf) · [LaTeX](hours.tex)
