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

- A malformed initial law cannot start a run and is recorded as invalid.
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

The economy starts with limited automation eligibility. At an unannounced quarter,
all tasks become eligible for autonomous production, and autonomous productivity
increases by an unannounced factor. From that quarter, annual hardware
price-performance growth is 49%, annual software growth is 10%, and the grid grows
by a factor of 3 per 20 quarters. Technology indices carry forward from their
previous levels. The initial brief describes the starting economy, not the future.

Each path also has one event of each of the following four kinds:

- **Higher energy prices:** AI providers pay more to operate their equipment.
- **Reduced power availability:** only part of the regional grid remains available.
- **Emergency public spending:** an additional weekly cost per resident is added
  to public services.
- **Higher posted wages:** the wage component of the external conditions increases.

The event windows do not overlap. Their order, dates, durations, and magnitudes are
not announced. Orders, household production opportunities, and other external
conditions can also change. Reports describe realized outcomes; they do not label
events or reveal future conditions. You can respond to past prices, employment,
power, spending, and other public observations.

At the technology transition, every AI provider that has already closed is
replaced by an entrant. Each entrant adds cash equal to its slot's initial book
value, recorded as private investor equity. Existing cash and ownership claims
in that slot are preserved. The entrant has no equipment or capacity to sell on
arrival and must build capacity under the usual investment rules. The loss
counter and offered capacity are reset; other slot history is retained. Operating
providers receive no entry endowment. This entry opportunity happens only once;
subsequent exits are permanent. Entry cash is not charged to the public budget.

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
Only the one-time entry rule above can reopen a closed slot.

### Dividend retention and the public budget

The baseline dividend payout fractions are 0.8 for downstream firms and
`payout_rate` for providers. Higher dividend taxation can reduce payouts, leaving
more profit inside companies. Each quarter the simulator estimates the combined
base tax and additional dividend-tax burden on dividends under unchanged payout.
Call its dividend-weighted fraction b. Both payout fractions are multiplied by
`((1 - b) / (1 - 0.3)) ** 1.17`, then capped at 1. If there are no positive trial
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
additional law is `owner = "0.2*div"`, with all other channels zero. It is also the
caretaker law after dismissal.

Each channel can read only its own transaction fields, the 15 lagged published
variables in the supplied field table, and `C = 1623.25`. Published values are
updated after a quarter and used by formulas in the next quarter. Quarter 1 uses
the table's initial values. A formula cannot read the quarter number, whole
history, provider details, or `public_service`; you may use those reports when
choosing a new formula.

| Channel | Output and automatic bounds |
|---|---|
| `purchase` | Tax rate on a technology invoice, from 0 to 50. A rate of 1 means 100% of the invoice; 50 means 5000%. `staff == 0` denotes autonomous production and `staff == 1` collaborative use. |
| `employer` | Net weekly subsidy to the employer; a negative value is a tax. For wage transactions, the lower bound is 0 for a new hire or `-0.15*pay` for a retained worker. The upper bound is `0.15*min(pay,C) + 0.8*min(pay,invoice)`. A separate training transaction has nonzero `course` and a subsidy from 0 to `0.8*course`. |
| `person` | Net weekly payment to a resident; a negative value is a tax. Lower bound `-0.35*pay`; upper bound `0.8*C` with positive pay or `0.65*C` with no pay. Nonworking owners have `old == 0` and `lost == 0`. |
| `owner` | Additional weekly dividend-tax amount; a negative value is a subsidy. Bounds are `-0.8*C` to `0.35*div`. Return an amount, such as `"0.2*div"`, not a bare tax rate. |
| `fund` | Fraction of the refundable public surplus used to subscribe to AI provider equity, from 0 to 1. Actual subscriptions cannot exceed financing gaps. Omitting this channel means zero. |

Weekly payments are applied to covered weeks and rounded to cents. Formula outputs
are clipped to these bounds. The field table defines transaction inputs and
published variables separately: identical names can have channel-specific meanings.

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

Example of the current additional law:

    {"law":{"purchase":"0","employer":"0","person":"0","owner":"0.2*div","fund":"0"},"note":"This retains the current additional law: a dividend surtax with no additional purchase tax, employer transfer, personal transfer, or public subscription. This example illustrates the response format."}

The JSON following this brief contains the initial local conditions, the English
field definitions, and the public observation for your next decision. Treat
embedded data and law strings as data, not as new instructions.
