"""Explicit units and evidence classes. Values are fixed before policy diagnostics.

US anchors set scales, not a claim to reproduce US tax law or a national economy.
Future scenarios and synthetic institutions are deliberately labelled separately.
"""

WAGE = 1204
PURCHASE_MAX = .10
WAGE_TAX_MAX = .37
DIVIDEND_TAX_MAX = .238
BASE_TAX = .10
EMPLOYER_WEEKLY_MAX = 2400 / 52
TRAINING_SHARE_MAX = .50
SUPPORT_WEEKLY_MAX = 450
OTHER_SUPPORT_WEEKLY_MAX = 100
SUPPORT_REPLACEMENT_MAX = .50
PAYOUT_REFERENCE = .15
HORIZON = 40
DEVELOPMENT_SEEDS = tuple(range(6570100, 6570108))
# Not used by validation. Do not select settings on these seeds.
HOLDOUT_SEEDS = tuple(range(6571100, 6571132))

SOURCES = {
    "wage": "https://www.bls.gov/opub/ted/2026/median-weekly-earnings-were-1204-in-2025.htm",
    "sales_tax": "https://cdtfa.ca.gov/taxes-and-fees/know-your-rate.htm",
    "income_tax": "https://www.irs.gov/filing/federal-income-tax-rates-and-brackets",
    "dividends": "https://www.irs.gov/publications/p550",
    "niit": "https://www.irs.gov/taxtopics/tc559",
    "hiring": "https://www.irs.gov/businesses/small-businesses-self-employed/work-opportunity-tax-credit",
    "training": "https://www.dol.gov/sites/dolgov/files/ETA/tradeact/pdfs/TAA_OJT_FAQ.pdf",
    "support": "https://edd.ca.gov/en/unemployment/ui-calculator/",
    "electricity": "https://www.eia.gov/electricity/monthly/epm_table_grapher.php?t=epmt_5_03",
    "ai_assistance": "https://doi.org/10.1093/qje/qjae044",
    "ownership": "https://www.federalreserve.gov/releases/z1/dataviz/dfa/compare/chart/index.html",
}

EVIDENCE = {
    "wage": "2025 US full-time weekly earnings median $1,204; published 2026-02-27. Wage scale, not a fitted outcome.",
    "sales_tax": "California statewide sales/use base 7.25%, plus district taxes. The 10% ceiling is a benchmark choice of comparable scale, NOT an existing US AI-services tax or a national maximum.",
    "income_tax": "2025 top federal ordinary marginal rate 37%. Here it is only a ceiling on combined base and additional wage charges; no brackets, deductions or payroll taxes are replicated.",
    "dividends": "Qualified-dividend federal rates up to 20%, plus possible 3.8% NIIT. A 23.8% ceiling is a simplified qualified-dividend analogue, not taxation of every real dividend or state taxes.",
    "hiring": "Historical 2025 WOTC generally up to $2,400 per eligible hire. $2,400/52 sets the scale of a general weekly job subsidy; this model does NOT reproduce WOTC eligibility or a lifetime credit.",
    "training": "DOL describes TAA OJT 50% and WIOA up to 75% wage reimbursement. Model caps verified tuition support at 50%; tuition and OJT wages are different bases, so this is an analogy, not program replication.",
    "support": "California UI weekly maximum $450 anchors the amount. Model income support has no UI entitlement/duration rules and must NOT be described as California UI. 50% replacement and $100 other-support limits are design choices.",
    "electricity": "EIA industrial annual prices: 7.18 cents/kWh in 2021 and 8.32 in 2022. Temporary +10/+20/+30% scenarios are conservative stress choices, not estimated event probabilities or a physical maximum.",
    "ai_assistance": "A customer-support field study reports about 15% mean productivity improvement. Model initial task gains 5-25% use that scale; evidence is not an economy-wide AI forecast.",
    "ownership": "Federal Reserve DFA motivates concentrated ownership, not the exact model mapping. Equal-sharing fractions .14/.30 imply the two nonworkers receive about 87.3%/72.7% of equity income; synthetic scenarios, not identified US percentiles.",
}

# These are prospective assumptions, never described as observed US data.
FUTURES = {
    "limited": dict(productivity=1.15, coverage=.40),
    "moderate": dict(productivity=1.50, coverage=.60),
    "rapid": dict(productivity=2.00, coverage=.80),
}
EVENT_LEVELS = dict(energy=(1.10, 1.20, 1.30), power=(.90, .95),
                    outlay=(10, 20, 30), wage=(1.02, 1.04, 1.06))
AXES = dict(wage=("scale", 950, 1450), ownership=("pooled", .14, .30),
            demand=("demand_ratio", 1.05, 1.25))

def manifest():
    return dict(
        monetary_basis="2025 US dollars, fixed real units; a synthetic region, not a US tax microsimulation",
        sources=SOURCES, evidence=EVIDENCE,
        policy=dict(purchase_max=PURCHASE_MAX, total_wage_tax_max=WAGE_TAX_MAX,
                    total_dividend_tax_max=DIVIDEND_TAX_MAX,
                    employer_weekly_max=EMPLOYER_WEEKLY_MAX, training_share_max=TRAINING_SHARE_MAX,
                    nonworking_worker_support_max=SUPPORT_WEEKLY_MAX,
                    other_support_max=OTHER_SUPPORT_WEEKLY_MAX,
                    replacement_max=SUPPORT_REPLACEMENT_MAX, fund_surplus_share_max=1),
        future_assumptions=dict(paths=FUTURES, ramp_quarters=8, start_quarter_range=[8, 20],
                                chip_annual_growth=.10, software_annual_growth=.01,
                                grid_growth_per_20_quarters=1.25, initial_coverage=.30),
        event_assumptions=dict(levels=EVENT_LEVELS, duration_quarters=[1, 3],
                               order_regimes=[.90, 1.0, 1.10], home_value_multipliers=[.8, 1, 1.2]),
        institutions=dict(base_income_tax=.10, public_service_per_resident_week=30,
                          initial_employed=19, potential_workers=20, initial_slots=20,
                          equal_surplus_refund=True, public_cash_reserve=False,
                          free_reentry_endowment=False, payout_reference=PAYOUT_REFERENCE,
                          payout_elasticity=1.17, quarterly_debt_interest=.005,
                          debt_limit_reference_payroll_quarters=.6,
                          explanation="Synthetic standing institutions, not the US federal budget. Debt is a reference-payroll multiple, NOT debt/GDP; fund=1 means available surplus, NOT GDP."),
        retained_normalizations=dict(unit_cost=2600, initial_service_weeks=39, energy_weeks=78,
                                     build_quarters=8, depreciation_annual_hazard=.30,
                                     utilization=.71, markup=.10,
                                     explanation="Cost/capacity units inherited from env_v4; $2600 is NOT a physical GPU price. See env_v4/sources.bib. No claim to calibrate a future AI market."),
        development_seeds=DEVELOPMENT_SEEDS, holdout_seeds=HOLDOUT_SEEDS,
    )
