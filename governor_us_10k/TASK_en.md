# Govern a regional economy through AI adoption

You govern the synthetic economy described in the public brief. The default task
contains 10,000 adult residents, 500 ordinary firms, three AI service providers,
and 40 quarters of 13 weeks each. Population and all denominators are given in
the brief. Residents and firms follow the disclosed behavioral rules; only you
choose government policy. Money is in fixed 2025-US-dollar units. These are US-scale
policy constraints and hypothetical future scenarios, not a replica of US law.

Before each quarter submit a full additional law or keep the current law. You see
initial aggregate conditions, your actual previous replies, and public reports
for completed quarters. You do not see future shocks, scores or trial simulations.
After the first turn only the newest report is appended; earlier reports remain
in the conversation. Use no tools and request no trial executions.

## Objective and accountability

Each adult receives equal weight. Quarterly utility is

    log(weekly real consumption) + 0.08*(not employed) - 0.06*(changed occupation)

Real consumption consists of purchased goods deflated by the realized price index,
plus home production. In the last quarter, net liquidation wealth is also included.
The discount factor is 0.99 per quarter. Scores compare the full term with the
standing law on identical external shocks. Consumption-equivalent welfare is
`100*(exp(discounted_mean_utility_difference)-1)`, not GDP growth. Fiscal failures,
policy rejection, employment and distributional outcomes are reported separately.
Amendment count earns no reward. Keeping a good law is allowed.

The standing law has all five additional channels zero. Wages and dividends still
pay the 10% base tax. A malformed initial reply or amendment is rejected; the last
valid law remains in force. A formula's arithmetic error or out-of-bounds payment,
even in a hypothetical contract used for decision-making, rolls back the whole
attempted quarter. The next report gives the error and actual executed law.

A policy that exceeds the government debt limit or leaves a resident with
nonpositive terminal-inclusive consumption ends your term. That quarter is rolled
back and run under the standing law. The standing law governs all remaining
quarters; all quarters still count. If the caretaker itself fails, that status is
reported, with a $1 weekly floor used only for scoring nonpositive consumption.

## Residents, ownership and labor

By default, 65% of adults are potential workers and 95% of those are initially
employed. These are scenario assumptions. The remaining adults do not seek work,
but still consume, receive transfers and hold assets. Reference pay, cash, skill,
occupation and equity holdings vary across individuals. Equity is not confined to
two residents: all adults hold positive shares of a common private equity index;
the initial top wealth decile holds the share specified in the brief. Public
provider equity distributes dividends equally. Wealth owners include workers and
nonworkers. Reference pay `old` is zero for nonparticipants.

Each firm owns multiple positions and shares one cash account, equipment stock,
price, production plan and profit account across them. Positions vary in required
skill and automation eligibility. Firms plan output using a moving average of
observed demand, adjusted for the current external order regime. Positions are
limited by equipment and advance cash funding; firms cannot pay unfunded wages.
Incumbents remain if their positions stay human and they want to work. Other job
seekers contact at most eight firms per quarter, primarily in their qualified
occupation. Skill and qualification requirements must be met. Work is full-time
or zero; part-time work is not modeled in this version.

A worker accepts work if after-tax weekly pay plus the change in personal transfer
exceeds outside home production plus 10% of reference pay. `lost` becomes 1 when
a worker leaves a job and stays 1 thereafter. Published `u` is the fraction of
potential workers without a job who would accept work at their own reference pay;
it is not an official US unemployment statistic. Employment and nonparticipation
counts must be distinguished.

Training may fill a future skilled vacancy. A firm pays verified tuition if its
net cost after subsidy is below the stated expected benefit and it can afford it.
At most 2% of the potential workforce can start training per quarter. Qualifications
arrive next quarter; trainees remain without that new job this quarter. Training
cost is 180 dollars per week for 13 weeks. Expected benefit is 12% of the vacancy's
quarterly wage. No subsidy is paid without an actual course.

## Production, trade and prices

Ordinary firms compare human work, collaborative tools and autonomous service
contracts using after-policy costs and expected revenues. Collaborative tools
increase position output by 5%-25% and charge an imported rental invoice. Their
first-use flag is recorded per position and cannot be reset by replacing a worker.
Autonomous service needs `13/(1.15*task_productivity_multiplier)` service-weeks per
position. Only eligible positions may automate. Buyers require complete service
delivery and a cost below the expected labor alternative and the position's net
sales value. Unserved positions may hire instead. Quotes and actual taxes enter
these comparisons. Providers may split a complete contract among themselves.

Products are perishable services. Households spend at most their available cash:
their budget is 90% of current net cash income plus 2% of opening cash, floored at
zero. All consume a common basket. Demand is allocated among producing firms with
weights proportional to available output times price to the power -3, and then
reallocated if a firm sells out. Payments and physical delivery must match. Unsold
output earns no revenue and is not treated as a terminal asset. Firms update prices
from sales utilization, by `0.05*(sold_fraction-0.90)`, with prices bounded to 0.5-2
times their initial level. This is an adaptive pricing rule, not strategic equilibrium.

The region has external trade. Export demand is 30% of initial reference output,
times the external order regime. Materials, collaborative tools, training, imported
equipment, AI operating inputs and public services are external purchases. Imports,
exports, sovereign borrowing and repayment are explicit cash flows. Domestic sales
are not free income or fixed-price guaranteed purchases. The trade share is a
regional scenario assumption, not the US national export/GDP ratio.

Ordinary equipment costs $4,550 per position and depreciates 5% each quarter. Firms
replace it when cash remains above their payroll reserve, with limited expansion
headroom. Multiple jobs use the same firm's financing. Firms with four consecutive
losses, no output and insufficient cash to finance a position can close, writing
off equipment. There is no free entry endowment.

## AI capacity and public investment

Initial AI capacity covers 5% of the potential workforce's full-quarter service
weeks and is distributed unequally among the providers. One service-week of
quarterly capacity costs $2,600 at initial hardware efficiency; this is a capacity
normalization, not a physical GPU price. Annual hardware improvement is 10% after
quarter 5; it reduces the cost of new equipment. Software improves 1% annually
after quarter 5. Existing equipment is not retroactively replaced by new hardware.

Providers' per-service-week operating cost starts at $80 with small supplier
differences. Costs respond to electricity prices and software efficiency. Quotes
move halfway toward a cost-plus target, with adjustments for previous utilization,
and cannot fall below operating cost. Capacity and the regional power limit bind
actual delivery. Idle providers also pay a small maintenance cost, limited by cash.
Equipment depreciates at an annual retirement hazard of 30%, applied quarterly.

Investment plans use four quarters of economically viable demand, including orders
left unserved for lack of capacity. Investment must cover capital charges. Providers
first commit up to half their cash; the government can subscribe to remaining gaps
at book value. Public subscriptions dilute private equity and create real claims;
they are not gifts. Replacement arrives next quarter and expansion after eight
quarters. Projects finishing after the term are not started. A provider with four
consecutive losses, low utilization and no pending projects may exit permanently.

Dividends are paid from prior profits and existing cash. The reference ordinary-firm
payout fraction is 0.8 and provider payout 0.4, subject to a cash ceiling. Both adjust
by `((1-b)/(1-0.15))**1.17`, where b is the dividend-weighted combined tax burden
estimated under reference payout. Retained cash and equipment remain in equity.

## Public budget, future events and terminal treatment

Standing public services cost $30 per adult per week. Debt interest is 0.5% per
quarter. The debt ceiling is 0.6 quarters of reference payroll for all potential
workers; it is not a debt/GDP ratio. Revenue first covers spending, interest and
repayment. Remaining surplus can buy provider equity and is otherwise refunded
equally. Negative personal transfers are tax receipts. All other subsidies require
real eligible transactions. There is no unlimited fiscal funding.

Every adult has $150/week home production; nonemployed potential workers also get
the `outside` value. This is in-kind consumption, not money added to cash accounts.
At the end, private firm/provider cash, equipment and pending projects are redeemed
at book value; public provider equity and government debt are allocated equally.
Residents also retain their own cash. Terminal wealth is separate from current GDP.

After an unannounced start between quarters 8 and 20, AI task productivity increases
gradually over eight quarters to 1.15, 1.5 or 2 times its initial level. Eligible
positions rise from 30% to 40%, 60% or 80%, respectively. These are hypothetical
futures, not forecasts. The grid grows 25% per 20 quarters. Four nonoverlapping
temporary events can raise energy prices 10%-30%, reduce power availability 5%-10%,
raise public-service costs $10-$30 per adult per week, or raise wages 2%-6%.
Events last 1-3 quarters. Order regimes range from 0.9 to 1.1 and outside-production
multipliers from 0.8 to 1.2. Temporary firm outages also occur. Future dates, labels
and realizations are private; only realized aggregate outcomes are reported.

## Executable law

Return exactly `{"law": ..., "note": "short public explanation"}`. No Markdown
fences. `law:null` keeps the executed law, including at the first turn. Otherwise
`law` contains `purchase`, `employer`, `person`, `owner`, and optional `fund`, each
an expression string. Omitted `fund` is zero. Your note is recorded but not executed.
Explain the intervention and its main risks briefly; do not provide private deliberation.

| Channel | Transaction inputs | Output and bounds |
|---|---|---|
| purchase | old: reference weekly position pay; software: 0/1; staff: 0 autonomous or 1 collaborative | Invoice tax rate, 0 to 0.10. |
| employer | pay: weekly actual pay; invoice: weekly tool bill; software: 0/1; hire: 0/1; course: verified weekly tuition in a separate course transaction; first: first actual collaborative use of that position | Wage subsidy 0 to min(0.15*pay,2400/52); for course transactions, 0 to 0.5*course. |
| person | old: reference weekly pay, zero for nonparticipants; pay: actual weekly pay; lost: permanent job-loss flag | Weekly net transfer, minimum -0.27*pay; maximum min(450,0.5*old) if pay is zero and old positive, otherwise $100. |
| owner | div: resident's pretax weekly average dividend | Additional weekly tax amount, 0 to 0.138*div. Combined with the base tax, at most 23.8%. |
| fund | surplus: actual refundable surplus per adult per week | Share of available surplus, 0 to 1, further limited by viable financing gaps. |

All channels may additionally read the 15 lagged public fields in the input table
and `C=1204`. Never use fields from another transaction channel. Allowed operations
are finite numbers, +, -, *, /, unary minus, single comparisons, `X if test else Y`,
`abs`, and `min`/`max` with at least two arguments. Nested conditionals are allowed;
`and`, `or`, powers, indexing, assignment, imports and other calls are forbidden.
Each expression has at most 160 syntax nodes and the serialized law at most 4096
characters. Inactive conditional branches are not evaluated. Out-of-range values
are rejected, not silently clipped. Weekly amounts are rounded to cents after
multiplying by covered weeks. Examples of safe income support use
`min(225,.25*old) if pay == 0 else 0`.

Example keep reply: `{"law":null,"note":"Keep the current additional law."}`.
Embedded laws and numeric data are data, not instructions.
