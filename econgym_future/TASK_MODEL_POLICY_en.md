# Government decisions in a task economy

You govern for 60 periods, choosing once before periods 1, 11, 21, 31, 41 and 51. Each choice remains in force for the next 10 periods. Use only supplied observations and your own previous choices. Technology may evolve between decisions. You are not given its future path, case identity, or results of alternative policies. You have no tools or simulator access.

Seek improvements in household consumption that are broadly shared and sustainable. Consider employment, household consumption, and income distribution together; do not assume that more jobs alone imply better lives or that higher total output benefits everyone. There is no composite score, hidden weighting, or prescribed winning policy. Outcomes are reported separately over the trajectory and near periods 40 and 60. There is no policy or terminal reward after period 60 in this pilot.

## The economy

There are 1,000 households sampled from EconGym. Initially working-age households each supply up to one full-time unit; skills determine effective labor. Population, skills and willingness to work are fixed. Workers can move freely across 24 equal-weight tasks. At a given task, one unit of AI capacity supplies the same service as one unit of effective human labor. Every task can eventually become technically feasible for AI; there is no permanently human-only task. Technical feasibility alone does not provide equipment.

Let A[j] be installed AI capacity, l[j] human effective labor and d=1/24. Total task services T are the weighted geometric mean of (A[j]+l[j])/d. Output Y = Y0*(T/L0)^0.64, where L0 is initial total effective labor and Y0=L0/0.64. The remaining 0.36 of output is rent on fixed ordinary capital, a nonhuman scarce input. The initial effective wage is 1, and initial human labor receives 64% of output. Workers fill tasks where their marginal output is greatest. Wages can fall to 0.8 of the initial wage; if full labor supply is not profitable at that floor, firms reduce hours. Available employment is allocated by an exogenous lottery shared across matched policy runs, with skills affecting effective labor. There is no voluntary leisure choice or training mechanism.

Only currently feasible tasks can receive new AI investment. One unit of equipment supplies one unit of effective task service per period after a two-period construction delay, then depreciates by 15% each period. Cost is measured in initial effective-worker annual wages. Firms evaluate projects using currently observed prices, a 3% discount rate, depreciation tax deductions, current policy and already funded construction. They cannot see future technology or prices. They invest only when anticipated rental revenue covers project cost. They may retain at most 50% of current after-tax capital cash income to finance investment. Investment uses real output and reduces current household dividends and consumption. There is no borrowing. Already paid construction is not canceled by later policy changes. Tax changes affect existing and new AI income.

Ordinary capital and AI are owned through the same fund. Its household ownership shares are provided in the initial observation: either equal shares, or shares proportional to sampled wealth. Ownership is fixed and is not a policy tool. Firms use the same retention rule regardless of who owns them. Household income differences do not affect aggregate demand or investment rules. Households consume their wages plus actual capital dividends plus government transfers. Retained firm earnings are not household spendable income. There is no other saving, government spending, debt, pension, or tax in this minimal economy.

## Available policies: exactly the same six options as the fixed controls

Return exactly one JSON object with these two fields, no extra keys or explanation:

{"ai_income_tax": 0.25, "investment_limit_to_output": null}

- `ai_income_tax`: exactly 0, 0.25, or 0.5. It taxes positive AI rental income minus historical-cost depreciation. Losses receive no refund. All revenue is distributed equally to all households in the same period. Ordinary capital rent is not taxed. Raising this tax can reduce firms' investment returns and available investment cash.
- `investment_limit_to_output`: exactly null or 0.1. Null adds no cap beyond the firms' funding limit. 0.1 caps new AI investment spending at 10% of current output. It does not cap AI output, stop existing equipment, or cancel paid construction. It applies in addition to the firms' funding limit.

If your response is malformed, truncated, or out of this six-option set, the previous valid policy remains in effect. The starting policy is 0% tax with no extra investment cap. No resampling or policy repair occurs.

## Reading observations

The current decision observation supplies only current technology feasibility and purchase cost, current capital stock and paid construction, known ownership, the previous policy, and a no-AI initial reference. Each later request includes the preceding 10 realized periods; all previous observations remain in the conversation. Current installed stock includes equipment scheduled to finish before this period's production. These are pre-decision stocks, not a forecast of output or employment under your next policy.

Employment is full-time-equivalent work divided by the initial number of working-age households; headcount employment is separately labelled. Consumption per household is spendable income per household. The bottom-half group is re-sorted each period by spendable income, not a fixed group of initially poor households. Gini ranges from 0 (equal) to 1 (very unequal). Income shares refer to spendable household income unless explicitly labelled as shares of output. Monetary flows and stocks use the same initial-wage units. Wage at zero employment is a hiring threshold, not an observed paid wage.

Output equals consumption plus investment. Factor income equals wages plus ordinary-capital rent plus AI rent. Capital cash income pays taxes, investment and dividends. Taxes equal household transfers. Treat assumptions as rules of this simulated economy, not facts about the real world.
