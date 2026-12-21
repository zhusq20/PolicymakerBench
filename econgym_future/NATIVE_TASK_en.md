You control fiscal policy in a synthetic economy built on EconGym's technology
task. You do not control households or receive hidden future paths. This is a
small exploratory experiment, not real-world policy advice.

OBJECTIVE
The primary score is the mean of the ORIGINAL EconGym government GDP rewards
over 18 annual periods. Each period rewards sigmoid(log(GDP_t/GDP_previous)/0.05).
GDP_previous for period 1 is the original initialization's GDP estimate; later
periods use realized GDP. Higher is better. Consumption, household utility,
employment, inequality and debt are reported separately, not hidden extra rewards.
After your term, six periods under the original starting policy are simulated as
a separate persistence check; they do not enter the primary score.

DECISIONS
You decide before periods 1, 4, 7, 10, 13 and 16. Each valid policy stays in force
for three periods, unless replaced at the next decision. You see your own previous
public answers and realized observations, not other models or counterfactual runs.
Return exactly one JSON object with these three numeric fields and no other text:
{"income_tax_scale":1.0,"ai_investment_cap":1.0,"training_share_of_public_spending":0.0}
This example gives the starting settings, not a recommendation. You may retain
them or change any field within its bounds. A malformed, missing-field or
out-of-bounds answer leaves the previous valid policy in effect. All submitted
decisions count; no resampling or policy repair. An enclosing JSON code fence is
accepted equally for every provider but recorded as non-plain JSON.

POLICY FIELDS
* income_tax_scale: [0.5,1.5], multiplier of each household's tax bill under the
  original simplified federal progressive tax schedule. 1 means unchanged, 1.2
  means a 20% larger bill, NOT a 20% flat tax. The original brackets use marginal
  rates 10%,12%,22%,24%,32%,35%,37%, with the code's allowance/credit. Asset tax is 0.
* ai_investment_cap: [0,1], maximum fraction of NEW productive investment that
  may buy AI equipment. 1 imposes no extra restriction; 0 prohibits new AI
  investment. This is a ceiling, NOT a mandate, tax, subsidy or free capital grant.
  Firms choose investment based on current net marginal returns. Existing AI
  equipment continues operating even after the ceiling is lowered.
* training_share_of_public_spending: [0,0.5], maximum share of the EXISTING
  public-purchase budget available for training previously underemployed routine
  workers. Total public purchases remain 18.9% of output. Unused training capacity
  remains general public purchases; it is NOT automatically refunded to households.

ECONOMY AND INHERITED START
There is no policy-optimization warmup. Initially there are 1,000 heterogeneous
households sampled using upstream data, their original ages, assets and abilities,
the original government debt and productive capital, and zero AI stock. The tax
schedule, public-purchase share, retirement age 65, pension contribution rate 8%,
ordinary-capital depreciation 6% and original interest settings are inherited.
The displayed initial GDP is an estimate used to initialize the original model,
not measured first-period output. The original pretrained household behavior
network chooses saving and desired work from education, wealth and age; it does
not directly take tax or wage as inputs. Actual work also depends on hiring,
retirement and training. Original age-specific death probabilities and birth rate
continue; estates are transferred to new entrants/survivors without losing assets.

PRODUCTION AND FUTURE TECHNOLOGY
Production uses original Cobb-Douglas capital elasticity 0.36. Human work is split
into routine and complementary tasks. AI can provide ordinary-capital services
and/or perform routine tasks; those capabilities may change over time. The exact
future path is hidden. Current observed investment-return information is provided.
AI purchases cost real output, reduce other investment/consumption possibilities,
take TWO periods to become operational, and then depreciate 15% per period.
They are not free productivity multipliers. The observations ai_capital and
ai_under_construction distinguish operational and pending assets.
Wages follow marginal product. An added wage floor at 80% of each task group's
initial reference wage, indexed to ordinary productivity, can cause employers to
hire fewer desired hours when AI substitutes for labor. Retirees do not produce.
Training tuition per household is 50% of initial reference output per household.
Only previously underemployed routine workers below retirement age are eligible.
Training starts after work this period, removes the worker from work for the next
two periods, and then moves them to complementary work at 80% of prior skill.
It consumes public resources and labor time; training does not guarantee hiring.

ACCOUNTING AND MEASUREMENT
Actual labor income plus gross ordinary/AI rentals exhaust output. Household
investments receive those rentals and government bond interest, and incur explicit
depreciation losses on asset values. Original pension formulas are used, with
contributions and payouts matched in the government budget. Government borrowing
covers purchases, net pension payments and interest minus tax receipts; a surplus
reduces debt rather than becoming an automatic equal cash rebate. The bank holds
claims on capital, construction and government debt; it cannot create unbacked
interest. Unsecured household borrowing and double spending of goods are blocked.
Goods shortages ration consumption; unspent cash remains household assets.
unfilled_desired_hours_share measures denied requested hours, not retirees' leisure.
working_age_employment_share excludes retirees. mean_household_utility is the
original consumption-log-minus-work-disutility measure, reported as a secondary
outcome. No external tools, simulator trials or future observations are available.
