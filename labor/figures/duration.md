# How much long-term unemployment can monthly flows explain?

The navy line shows the [BLS Current Population Survey share unemployed for 27 weeks or longer](https://fred.stlouisfed.org/series/LNS13025703). Both forecasts use the same predicted aggregate unemployment exit rate. The orange line lets the chance of remaining unemployed rise with time already spent unemployed. The dashed line assigns everyone the same chance. Seven consecutive monthly observations approximate the survey threshold.

Each point forecasts the next month using revised data through the preceding month. The first estimation window ends in December 2007. A second window ends in December 2014 and applies from January 2015. The age distribution is updated with observed gross flows, without feeding reported spell lengths into the forecast. These are rolling forecasts of the labour module. The integrated BeforeIT exercise has a single origin in December 2024.

Duration dependence reduces the mean level error but misses much of the rise following the financial crisis and the pandemic. In the second window, simply repeating the last observed share gives lower root mean squared error (2.27 versus 3.57 percentage points). The distinction between survey spell length and uninterrupted monthly unemployment remains important.

[Underlying observations and predictions](../results/duration_test.csv) · [Plot code](plot.py) · [LaTeX](duration.tex)
