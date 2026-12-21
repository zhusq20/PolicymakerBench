"""Units and institutional assumptions, declared independently of model scores."""

from dataclasses import asdict, dataclass
import math

from governor_us_v1.calibration import SOURCES, EVIDENCE, FUTURES, EVENT_LEVELS

DEVELOPMENT_SEEDS = tuple(range(6580100, 6580108))
HOLDOUT_SEEDS = tuple(range(6581100, 6581132))


@dataclass(frozen=True)
class Config:
    adults: int = 10000
    firms: int = 500
    providers: int = 3
    sectors: int = 5
    quarters: int = 40
    weeks: int = 13
    participation: float = .65
    initial_employment: float = .95
    weekly_wage: float = 1204
    base_tax: float = .10
    service_weekly: float = 30
    debt_interest: float = .005
    debt_payroll_quarters: float = .60
    discount: float = .99
    leisure_weight: float = .08
    switching_cost: float = .06
    home_weekly: float = 150
    outside_weekly: float = 100
    ownership_top_decile: float = .85
    initial_cash_floor: float = 6000
    mean_equity_linked_cash: float = 24000
    consumption_income_share: float = .90
    consumption_cash_share: float = .02
    price_elasticity: float = 3
    price_response: float = .05
    export_share: float = .30  # regional trade assumption, not US national export/GDP
    input_share: float = .10
    firm_capital_per_position: float = 4550
    firm_depreciation: float = .05
    firm_cash_payroll_quarters: float = 2
    firm_payout: float = .80  # retain the earlier downstream-firm payout reference
    firm_position_headroom: float = 1.25
    initial_ai_job_share: float = .05
    ai_unit_cost: float = 2600  # dollars per service-week of quarterly capacity
    ai_operating_per_week: float = 80
    ai_depreciation: float = 1 - math.exp(-.30 / 4)
    ai_hurdle: float = .02
    ai_markup: float = .15
    ai_payout: float = .40
    ai_build_quarters: int = 8
    ai_loss_patience: int = 4
    job_contacts: int = 8
    max_training_workforce_share: float = .02
    training_weekly_cost: float = 180
    payout_reference: float = .15
    payout_elasticity: float = 1.17

    def __post_init__(self):
        for key in ("adults", "firms", "providers", "sectors", "quarters", "weeks", "ai_build_quarters", "ai_loss_patience", "job_contacts"):
            value = getattr(self, key)
            if type(value) is not int or value < 1:
                raise ValueError(key)
        if self.adults < 40 or self.firms > self.workforce or self.sectors > self.firms:
            raise ValueError("population, firm and sector sizes are inconsistent")
        if self.weeks != 13 or self.base_tax != .10:
            raise ValueError("policy interface requires 13-week quarters and 10% base tax")
        for key, value in asdict(self).items():
            if not math.isfinite(value) or value < 0:
                raise ValueError(key)
        for key in ("participation", "initial_employment", "ownership_top_decile", "discount",
                    "consumption_income_share", "consumption_cash_share", "firm_depreciation",
                    "ai_depreciation", "firm_payout", "ai_payout", "initial_ai_job_share"):
            if not 0 < getattr(self, key) <= 1:
                raise ValueError(key)
        if self.ownership_top_decile < .10 or self.firm_position_headroom < 1:
            raise ValueError("ownership or position headroom")

    @property
    def workforce(self):
        return round(self.adults * self.participation)

    @property
    def debt_limit_cents(self):
        return round(100 * self.debt_payroll_quarters * self.weeks * self.weekly_wage * self.workforce)

    def manifest(self):
        evidence = EVIDENCE | {"ownership": "Federal Reserve DFA motivates concentrated ownership. The top wealth decile holding 85% of a common equity index is a synthetic assumption, not a fitted US estimate. All adults, including workers, own shares."}
        return dict(parameters=asdict(self), sources=SOURCES, evidence=evidence,
                    future_assumptions=FUTURES, event_assumptions=EVENT_LEVELS,
                    literature={
                        "TaxAI": "https://arxiv.org/html/2309.16307v2",
                        "EuraceUnibi": "https://faculty.sites.iastate.edu/tesfatsi/archive/tesfatsi/eurace-unibi-model-2011-v1.pdf",
                    },
                    qualification="US-scale monetary anchors; population composition, firm sizes, behavior and future technology remain explicit synthetic assumptions. No claim to reproduce US national accounts or predict future AI.",
                    policy_limits="Inherited from governor_us_v1: purchase 10%, combined wage 37%, combined qualified-dividend analogue 23.8%, bounded wage/training/income support.")
