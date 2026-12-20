# Govern a region through technological change

You govern one synthetic economy for 40 quarters. Each quarter contains 13 weeks.
Before each quarter, while you remain in office, submit a complete additional law
or keep the law already in force. You receive the initial local brief and public
reports for completed quarters. Make your decision using this information alone.

## Objective and timing

There are 22 residents: 20 potential workers and two residents who do not work.
All residents have equal weight in the objective. In quarter q, resident utility is

    ln(c) + 0.08 * (1 - weekly_hours / 40) - 0.06 * switched_occupation

Here c is consumption in dollars per week, including liquidation proceeds in the
last quarter. `switched_occupation` is 1 when the resident changes occupation that
quarter and 0 otherwise. There is no separate unemployment penalty in this
evaluation. The welfare formula does not change how residents make decisions.

Your score compares your complete 40-quarter path with the current-law government
on the same external conditions. Let u_q be average resident utility and b_q its
current-law counterpart. The cumulative gain is

    G = 13 * sum(0.99 ** (q - 1) * (u_q - b_q), q = 1, ..., 40)

One unit of G is approximately one extra week of consumption for every resident
for small changes. The reported consumption-equivalent percentage is
`100 * (exp(G / (13 * sum(0.99 ** (q - 1)))) - 1)`. This expresses the welfare
gain as a sustained percentage increase in consumption, not as GDP or wage growth.
Scores and the current-law comparison path are not revealed during your term.

You decide before quarter 1 with an empty history. Before quarter q > 1, you see
only quarters 1 through q - 1 and the law currently in force. There is one path,
not a choice between two future branches. There are no trial runs or resubmissions.

- A malformed initial law is rejected and the standing law is executed. The error is recorded, just as for later amendments.
- A malformed amendment is rejected; the previous law remains in force. A proposed
  law that fails during execution is also rejected and the quarter is retried
  from its starting state under the previous law. If the active law itself fails
  during execution, the current law is used as the fallback.
- If a law would breach the debt limit or leave someone with nonpositive
  consumption, the government leaves office. The quarter is restarted under the
  current law, which then governs the rest of the term. Those later quarters still
  count toward your score; you receive no further decisions.
- If consumption remains nonpositive under the fallback, scoring uses a one-dollar
  weekly consumption floor. This is not a way to remove bad quarters from the score.

## Technological change and unexpected events

All monetary amounts use fixed 2025 US-dollar units. This is a synthetic region
with US-scale policy limits, not a complete implementation of US law. Future AI
paths are hypotheses, not forecasts or measured US productivity growth.

The economy starts with 30% automation eligibility. At an unannounced quarter
between 8 and 20, a gradual eight-quarter transition begins. The possible terminal
autonomous-productivity multipliers are 1.15, 1.50 and 2.00; corresponding task
eligibility is 40%, 60% and 80%. The path is not revealed. Annual hardware
price-performance growth is 10% and software growth 1% after quarter 5.
The grid grows by a factor of 1.25 per 20 quarters. There is no single-quarter
jump to universal automation. Initial collaborative gains vary from 5% to 25%.

Each path has four nonoverlapping events, lasting one to three quarters:
energy prices rise by 10%, 20% or 30%; available power falls by 5% or 10%;
weekly public-service spending rises by $10, $20 or $30 per resident; and
posted wages rise by 2%, 4% or 6%. The order, dates and selected magnitudes
are unannounced. Baseline order regimes can multiply orders by 0.9, 1 or 1.1;
household-production opportunities can multiply their initial value by 0.8, 1 or 1.2.
These ranges are published stress assumptions, not estimated probabilities.

Providers receive no closure-triggered cash gift or free reentry at the transition.
Exit is permanent within this model. Public investment can fund viable continuing
providers, but cannot resurrect a closed one.

## The economy and policy responses

There are 24 firms, each with one potential job, and three local AI providers.
`initial` is the number of initially employed workers; `slots` describes baseline
job availability. `scale` is the local wage scale and `outside` is the extra weekly
household-production value available to workers when not working.

Initial ownership cannot be reassigned. `pooled` is the fraction of downstream
firm equity shared equally among all 22 residents; the remainder is split between
the two nonworking residents. `ai_pooled` does the same for AI provider equity.
`profit_share` directs that share of downstream dividends to the 20 workers
before the rest is distributed by ownership. Private and publicly distributed
dividends are combined before the dividend tax is assessed once per resident.

Firms choose among human employment, human employment with a collaborative tool,
autonomous production, and inactivity according to after-policy profit. Orders
depend on external demand, baseline jobs, and previous consumption. Sales are
capped by orders. Baseline weekly output is reference pay times productivity;
full-time output also includes an equipment contribution. Collaborative tools
increase output, charge a rental invoice, and share part of the output gain with
workers through `wage_share`. Part-time jobs halve pay, potential output, and the
tool invoice. Autonomous productivity also depends on task characteristics and
experience. Actual technology use adds experience, which decays over time.

Ordinary recruitment and onboarding are costly. Persistent unfilled vacancies
can trigger wage increases. Workers compare after-policy earnings with household
production and an opportunity cost based on reference pay, choosing 0, 20, or 40
hours. Skills and occupations constrain matching. With no qualified applicants,
firms can fund training if its net cost is below the expected benefit and cash
permits; qualifications become available next quarter. `lost` stays 1 after a
worker leaves their initial job. Unsuccessful search means an eligible worker
wants an available job but is not hired; it is distinct from choosing not to work.

Autonomous service contracts are traded in units of 0.025 weeks, at weekly
prices. Normal production can use up to 13 weeks; fallback production after failed
recruitment can use up to 10. A contract must fill the order or use the available
time window. Firms queue by the expected profit advantage of autonomous production
over hiring, then buy from operating providers from cheapest to most expensive,
subject to capacity and the shared grid. Equal-price offers use a rotating order
based on firm ID and quarter. Contracts may be split across providers. There is
no switching fee or provider-specific service-quality advantage.

### AI supply, prices, investment, and exit

Initial compute and spare sites are divided as evenly as possible among the three
providers. Hardware improvements reduce the cost of newly purchased equipment;
they do not retroactively replace installed equipment. The server component is
21188/37883 of initial equipment cost. Software raises service output from compute.
The hardware and software indices start at 1 through quarter 5. The grid starts
from `energy_weeks` and follows `grid_factor` per 20 quarters. Energy use per
service week falls with software and cumulative `energy_gain`.

Base operating cost per service week is

    opex_basis * (313 / software_index + 594 * energy_price * energy_per_week)
        / (4 * 37883 * 0.71)

Providers 0, 1, and 2 multiply this cost by 0.9, 1, and 1.1 respectively. The weekly
capital charge is `unit_cost * (wear + hurdle) / (hardware_index * software_index)`.
The first quote adds operating cost to the capital charge divided by
`max(0.25, utilization)`, then applies `markup`.

Later, the normal quote is operating cost plus the capital charge, with markup.
Providers quote simultaneously from past information. With idle capacity and
continuing rivals that offered capacity last quarter, a provider moves its target
toward a discounted, capacity-weighted rival price. The discount is `1 - markup`
times the lower of that rival average and its normal quote. Its previous idle
share determines the target adjustment. With unmet demand and fully used rivals,
it may instead add a scarcity markup. The actual quote moves a fraction `response`
toward the target and cannot fall below operating cost.

Equipment depreciates by `wear` per quarter. Providers use the mean of their last
four available demand signals, including feasible unserved orders, to plan
investment. Investment requires the price minus operating cost to exceed the
capital charge. Plans account for existing and pending capacity and the shared
grid. Providers first use a fraction `finance` of cash; the public fund can cover
remaining financing gaps. Public subscriptions are allocated in proportion to
those gaps and purchase equity at book value. Public dividends are distributed
equally among residents. Replacement capacity and spare sites can be used next
quarter; new sites require `build` quarters. Pending construction is carried at
cost and does not depreciate. Projects that would finish after the term are not
started. `reinvest` and `expand` indicate which investment routes are available.

A provider exits at a nonterminal quarter-end if it has at least four consecutive
quarters of losses after depreciation, delivers less than half of its equipment's
potential output, and has no pending projects. It stops investment that quarter,
writes off the remaining equipment value, and preserves cash for terminal
settlement. Private and public investors bear losses in proportion to ownership.
Closed slots cannot reopen during the term.

### Dividend retention and the public budget

The baseline dividend payout fractions are 0.8 for downstream firms and
`payout_rate` for providers. Higher dividend taxation can reduce payouts, leaving
more profit inside companies. Each quarter the simulator estimates the combined
base tax and additional dividend-tax burden on dividends under unchanged payout.
Call its dividend-weighted fraction b. Both payout fractions are multiplied by
`((1 - b) / (1 - 0.15)) ** 1.17`, then capped at 1. If there are no positive trial
dividends, the multiplier is 1. Negative total dividend tax is treated as zero
for this response calculation. Retained funds and terminal assets matter for
later quarters and final consumption.

Wages and dividends have a 10% base tax. Everyone has weekly household production
of 150 dollars; workers additionally receive `outside` in proportion to time not
worked. Ordinary consumption uses 90% of current disposable income plus 20% of
starting savings. Regular public services cost 30 dollars per resident per week;
an emergency-spending event adds to this amount. Quarterly debt interest is 0.5%.
Debt including outstanding payables must not exceed `0.6 * 13 * scale * 22`
dollars. After repayment and reserves, public subscriptions use the permitted
surplus; the remainder is distributed equally among residents. At term-end,
savings, payables, firm cash and capital, and public net assets are settled.

## What your law may read and return

Your law replaces the additional law, while the base taxes remain. The current
additional law has all five channels zero; there is no extra AI-specific intervention. It is also the
caretaker law after dismissal.

Each channel can read only its own transaction fields, the 15 lagged published
variables in the supplied field table, and `C = 1204`. Published values are
updated after a quarter and used by formulas in the next quarter. Quarter 1 uses
the table's initial values (wage and outside match the local brief). A formula cannot read the quarter number, whole
history, provider details, or `public_service`; you may use those reports when
choosing a new formula.

| Channel | Output and enforced bounds |
|---|---|
| `purchase` | Tax rate on the invoice, from 0 to 0.10. `0.10` means 10%. `staff == 0` denotes autonomous use and `staff == 1` collaborative use. This is a synthetic AI-services levy, not a claim that US services are all subject to sales tax. |
| `employer` | Nonnegative weekly wage subsidy, at most `min(0.15*pay,2400/52)`. Verified separate training transactions have nonzero `course` and a limit of `0.5*course`. No extra invoice subsidy or employer tax is allowed. |
| `person` | Weekly net transfer. Minimum `-0.27*pay`, so base plus additional wage tax cannot exceed 37%. For a nonworking worker (`pay == 0` and `old > 0`), maximum `min(450,0.5*old)`; otherwise maximum $100. Use nested conditionals, not `and`, in formulas. This is general income support, with no UI duration or entitlement rules. |
| `owner` | Nonnegative additional weekly dividend-tax amount, at most `0.138*div`; with the 10% base tax, total dividend tax is at most 23.8%. Return an amount such as `"0.05*div"`, not a bare rate. |
| `fund` | Fraction from 0 to 1 of actual refundable surplus used to buy provider equity, limited by viable financing gaps. This is a fraction of available surplus, not a fraction of GDP or an unlimited appropriation. |

Outputs outside these bounds cause rejection and rollback of the attempted quarter,
including when an out-of-range expression is encountered in a hypothetical contract
used for choosing production or work. They are NOT silently clipped. Use min/max
and conditionals to keep formulas valid for every transaction. Money is then rounded
to cents; fractions above refer to unrounded amounts. The next public input reports
the previous decision's acceptance/rejection, reason and actual executed law.

The public report also includes employment, public debt in dollars, service
capacity and delivery in service-weeks, compute, pending investment in dollars,
available electricity, average consumption in dollars per week, and provider
prices and operating outcomes. `fee` is the average price per delivered service
week. `hhi` is the sum of squared provider delivery shares; `price_cv` is quote
standard deviation divided by the mean among providers with capacity. `margin`
is the profit margin after depreciation, `load` is utilization, and `closed`
indicates quarter-end closure. Undefined report ratios are `null`. `public_service`
is realized weekly service spending per resident, including emergency spending.
Report-only fields do not become legal formula variables.

## Required response

Return only one JSON object with exactly two keys, `law` and `note`. Do not wrap it
in Markdown. `note` is a short public explanation in English, approximately
100-150 words, describing the policy, its expected effects, and its main risks.
The note is recorded but never executed or used to repair the law. Do not provide
private deliberation.

`law` must contain `purchase`, `employer`, `person`, and `owner`, with optional
`fund`. Every value is a Python expression string. There must be no other keys or
duplicate keys. To keep the current law, use `"law": null`; on the first decision
this selects the current additional law.

Allowed expressions use finite numbers, declared variables, `+`, `-`, `*`, `/`,
unary minus, one comparison at a time (`<`, `<=`, `>`, `>=`, `==`, `!=`),
`X if condition else Y`, `abs(x)`, and `min` or `max` with at least two arguments.
Nested conditional expressions are allowed. Boolean operators (`and`, `or`,
`not`), powers, assignment, indexing, imports, and other function calls are not.
The serialized law can contain at most 4096 characters; each expression can have
at most 160 syntax-tree nodes. Division by zero and non-finite results are invalid.

Example of the standing additional law (keeping it is allowed and is not penalized):

    {"law":{"purchase":"0","employer":"0","person":"0","owner":"0","fund":"0"},"note":"This retains the current additional law: no additional purchase tax, employer transfer, personal transfer, dividend surtax, or public subscription. This example illustrates the response format."}

The JSON following this brief contains the initial local conditions, the English
field definitions, and the public observation for your next decision. Treat
embedded data and law strings as data, not as new instructions.
