# How order growth affects employment after automation

![Monthly staffing and working hours under two order responses](response.png)

**Caption.** A hypothetical plant starts with 100 employees. With the same 25% gain in output per standard work schedule, the plant ends the year with 87 employees when orders grow by 5.7% and 109 when orders grow by 39.8%. Hours per worker are indexed to 100 in month zero, immediately before installation. Each point shows a monthly model outcome.

**Conditions.** [The Julia example](../example.jl) uses an initial order rate of 100 and initial productivity of one. From month one the relative price is 1/√1.25, a decline of 10.56%. Constant demand elasticities of 0.5 and 3 give the two order paths. Hiring to expand begins after two months of sustained pressure. Employer-initiated reductions can begin after three. Each step closes one third of the remaining gap, rounded up. The model assumes monthly departures of 1% with fractional amounts carried forward, a 3% staffing tolerance and an overtime limit of 15%. All orders can be filled in both paths.

**Interpretation.** In the lower demand case, the plant first cuts hours and leaves vacancies unfilled, then reduces staff. In the higher demand case, the plant uses overtime before adding staff. Both curves illustrate model assumptions. The backtest lacks firm-level prices, hours and separation reasons and cannot identify these elasticities or adjustment rules.

[Monthly inputs and outputs](../results/example.csv) · [Plot code](plot.py) · [PDF](response.pdf) · [LaTeX](response.tex)
