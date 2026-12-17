# Do the forecast gains carry over to other robot importers?

![Paired changes in probability error and ranking](transfer.png)

**Caption.** Positive values favor the updated model. The first panel subtracts the updated three-class Brier score from each reference score. The other two panels subtract the reference AUC from the updated AUC. Points show paired differences. Lines give percentile intervals from 4,000 paired firm resamples within the import year, holding predictions fixed.

**Conditions.** The first two groups contain 290 first observed and 257 repeat industrial robot importers in 2006–2009. Changes span the year before import to the year after import. The last group contains 68 first observed importers in 2010. Changes span 2009 to 2010 because employment in 2011 is missing. The groups come from one Chinese firm panel. The first group informed development. The last two were scored after fixing the method. A job loss means a decrease in average headcount. Expansion requires increases in both average headcount and deflated industrial output value. AUC compares positive and negative cases within the same import year. The historical rates are constant within each year, giving AUC 0.5.

**Interpretation.** The reduction in probability error for repeat importers is the clearest gain. For both outcomes the intervals comparing ranking with the original model include zero. Historical rates outperform the updated forecasts on the 2010 probability score. This sample has a shorter window and an unusual break in several panel fields. Firm resampling cannot capture common annual shocks or uncertainty from training.

[Estimates](../results/changes.csv) · [Source](plot.py) · [PDF](transfer.pdf) · [LaTeX](transfer.tex)
