"""Audited, policy-responsive extension of EconGym's single-sector Ramsey case.

Uses upstream entities, population sampling, ability shocks, Cobb-Douglas output,
tax calculation and household utility. Replaces the inconsistent sequential
settlement with one joint goods/financial clearing. This is a model extension,
not a bug-only patch and not a reproduction of upstream economic results.
"""
from dataclasses import dataclass, asdict

import numpy as np
from scipy.optimize import brentq
from env.env_core import EconomicSociety
from env.set_observation import EconObservations


@dataclass(frozen=True)
class Policy:
    tax: float = 0.30
    ai_investment_cap: float = 0.0
    training_budget_share: float = 0.0

    def __post_init__(self):
        if not (0 <= self.tax <= 0.6 and 0 <= self.ai_investment_cap <= 1
                and 0 <= self.training_budget_share <= 1):
            raise ValueError("Policy outside supported bounds")


@dataclass(frozen=True)
class Scenario:
    name: str = "no_ai"
    capital_services: float = 0.0
    routine_services: float = 0.0
    onset: int = 4
    ramp: int = 12

    def progress(self, t):
        return float(np.clip((t - self.onset + 1) / self.ramp, 0, 1))


@dataclass(frozen=True)
class Parameters:
    routine_share: float = 0.60
    future_earnings_discount: float = 0.75
    ai_depreciation: float = 0.15
    ai_build_delay: int = 2
    training_delay: int = 2
    training_cost_per_output: float = 0.50
    retrained_skill: float = 0.80
    wage_floor_ratio: float = 0.80
    investment_return_scale: float = 0.10


def household_choice(assets, nonlabor_cash, net_fulltime_wage, future_income,
                     expected_return, job_risk=0.0, max_hours=1.0):
    """Bounded-rational saving rule plus an intratemporal labor optimum.

    Saving responds to returns, job risk and a two-year income buffer. Capital
    fund principal is illiquid within the period: consumption uses cash income,
    not an assumed sale of existing factories. Conditional on that saving rule,
    hours maximize log((1-s)*(nonlabor+w*h))-6.25*h^2, matching upstream utility.
    This is not a solved life-cycle/precautionary-saving model or a calibration.
    """
    target = 2 * np.maximum(future_income, 1.0)
    buffer_gap = (target - assets) / np.maximum(target + assets, 1.0)
    saving = np.clip(0.22 + 0.8 * max(expected_return - 1, 0)
                     + 0.25 * job_risk + 0.12 * buffer_gap, 0.05, 0.65)
    base = np.maximum(nonlabor_cash, 0) * (1 - saving) + 1e-10
    wage = np.maximum(np.asarray(net_fulltime_wage), 0)
    wage = wage * (1 - saving)
    chi = 12.5
    hours = 2 * wage / (chi * base + np.sqrt((chi * base) ** 2 + 4 * chi * wage ** 2))
    hours = np.clip(hours, 0, max_hours)
    return hours, saving


class SettledEconomicSociety(EconomicSociety):
    """Supported scope: one competitive sector, Ramsey households, fiscal gov.

    Bank is explicitly a pass-through pooled asset fund: deposits are claims on
    physical capital, AI construction and government bonds. No fractional-reserve
    credit creation, fixed deposit promise, risky stocks or OLG pension branch.
    """

    def __init__(self, cfg, parameters=Parameters()):
        self.parameters = parameters
        self.scenario = Scenario()
        super().__init__(cfg)
        if (self.market.firm_n != 1 or self.market.type != "perfect"
                or self.households.type != "ramsey" or set(self.government) != {"tax"}
                or self.households.CRRA != 1 or self.households.IFE != 1):
            raise ValueError("Unsupported upstream configuration for audited extension")

    def reset(self, **kwargs):
        obs = super().reset(**kwargs)
        h, m, g = self.households, self.market, self.main_gov
        self.assets = h.at.ravel().copy()
        if np.any(self.assets < 0) or m.Kt.item() <= 0:
            raise ValueError("Initial balance sheet requires nonnegative assets and positive capital")
        self.capital = float(m.Kt.item())
        self.ai_capital = 0.0
        self.pipeline = []  # (completion step, original goods cost)
        self.debt = float(g.Bt_next)
        self.routine = np.random.rand(h.households_n) < self.parameters.routine_share
        if self.routine.all() or not self.routine.any():
            raise ValueError("Both occupation groups are required")
        self.hiring_priority = np.random.rand(h.households_n).argsort()
        self.training_due = np.full(h.households_n, -1, dtype=int)
        self.skill_multiplier = np.ones(h.households_n)
        self.last_fill = np.ones(h.households_n)
        self.last_net_return = 0.03
        self.last_transfer = 0.0
        self.last_tax = 0.30
        self.last_income = np.maximum(h.income.ravel(), 1.0)
        self.last_hours = np.full(h.households_n, 0.3)
        self.floor_enabled = False
        self.history = []
        self._anchor()
        # The upstream initial GDP is an external per-person number, whereas
        # this sampled household economy has its own realized production scale.
        # Initialize the requested debt/GDP ratio against THAT production, while
        # retaining every household asset and the identity assets=K+government B.
        wealth = self.assets.sum()
        def debt_gap(debt):
            self.capital = wealth - debt
            return debt - g.real_debt_rate * self.production(self.reference_labor)[0]
        self.debt = brentq(debt_gap, 0.0, wealth * (1 - 1e-9))
        self.capital = wealth - self.debt
        self._anchor()
        g.GDP = self.reference_output
        g.Bt = g.Bt_next = self.debt
        m.Kt = m.Kt_next = np.array([[self.capital]])
        y, _, rk, _ = self.production(self.reference_labor)
        self.last_net_return = (rk * self.capital - self.bank.depreciation_rate * self.capital
                                + g.base_interest_rate * self.debt) / wealth
        return EconObservations(self).get_obs()

    def _anchor(self):
        h, p = self.households, self.parameters
        effective = h.e.ravel() * self.skill_multiplier
        self.reference_labor = np.array([
            np.sum(effective[self.routine] * self.last_hours[self.routine]) * h.h_max,
            np.sum(effective[~self.routine] * self.last_hours[~self.routine]) * h.h_max,
        ])
        if np.any(self.reference_labor <= 0):
            raise ValueError("Positive reference labor required")
        self.reference_capital = self.capital
        self.labor_normalizer = self.reference_labor.sum() / (
            self.reference_labor[0] ** p.routine_share
            * self.reference_labor[1] ** (1 - p.routine_share))
        y, wages, _, _ = self.production(self.reference_labor)
        self.reference_output = y
        self.reference_wages = wages
        self.reference_productivity = float(self.market.Zt.item())

    def start_future(self, scenario, horizon):
        if self.pipeline or self.ai_capital or np.any(self.training_due >= 0):
            raise ValueError("Start scenarios from the common no-AI, no-training warmup")
        self.scenario = Scenario()  # anchors do not depend on future identity
        self._anchor()
        self.scenario = scenario
        self.step_cnt = 0
        self.episode_length = horizon
        self.done = False
        self.floor_enabled = True
        self.history = []

    def technology(self):
        s = self.scenario
        progress = s.progress(self.step_cnt)
        return (s.capital_services * progress,
                s.routine_services * progress * self.reference_labor[0] / self.reference_capital)

    def production(self, labor):
        """Native output with effective K and a two-task labor composite.

        K_eff=K+phi*A; routine task input=Lr+kappa*A. Inputs have constant
        returns jointly, so marginal factor payments exhaust output exactly.
        """
        phi, kappa = self.technology() if hasattr(self, "reference_capital") else (0, 0)
        ke = self.capital + phi * self.ai_capital
        routine = max(float(labor[0]) + kappa * self.ai_capital, 1e-12)
        complementary = max(float(labor[1]), 1e-12)
        p, alpha = self.parameters.routine_share, self.market.alpha
        effective_labor = self.labor_normalizer * routine ** p * complementary ** (1 - p)
        y = float(self.market.production_output(np.array([[ke]]), np.array([[effective_labor]])).item())
        wages = np.array([(1 - alpha) * p * y / routine,
                          (1 - alpha) * (1 - p) * y / complementary])
        rental_k = alpha * y / ke
        rental_ai = phi * rental_k + kappa * wages[0]
        return y, wages, rental_k, rental_ai

    def _plans(self, wage, group, tax, effective):
        idx = (self.routine == (group == 0)) & (self.training_due < 0)
        expected_nonlabor = max(self.last_net_return, 0) * self.assets[idx]
        expected_tax = tax * np.maximum(expected_nonlabor, 0)
        transfer_guess = self.last_transfer * tax / max(self.last_tax, 1e-8)
        fulltime_net = (1 - tax) * wage * effective[idx] * self.households.h_max
        future_income = (self.parameters.future_earnings_discount * fulltime_net
                         * np.maximum(self.last_hours[idx], 0.1) * self.last_fill[idx])
        hours, _ = household_choice(
            self.assets[idx], expected_nonlabor - expected_tax + transfer_guess,
            fulltime_net, future_income, 1 + self.last_net_return,
            job_risk=1 - self.last_fill[idx])
        return idx, hours

    def _labor_market(self, tax):
        effective = self.households.e.ravel() * self.skill_multiplier
        floor = (self.parameters.wage_floor_ratio * self.reference_wages
                 * float(self.market.Zt.item()) / self.reference_productivity
                 if self.floor_enabled else np.full(2, 1e-8))
        floor = np.maximum(floor, 1e-8)  # numerical bracket, including no-floor ablation
        labor = np.maximum(self.reference_labor.copy(), 1e-8)
        alpha, p = self.market.alpha, self.parameters.routine_share
        powers = [(1 - alpha) * p, (1 - alpha) * (1 - p)]
        _, kappa = self.technology()
        iterations = 0
        for iterations in range(100):
            old = labor.copy()
            for group in (0, 1):
                def supply(w):
                    idx, hrs = self._plans(w, group, tax, effective)
                    return float(np.dot(effective[idx], hrs) * self.households.h_max)

                def mp(q):
                    probe = labor.copy()
                    probe[group] = max(q, 1e-12)
                    return self.production(probe)[1][group]

                available = supply(floor[group])
                if available <= 0:
                    labor[group] = 0.0
                elif mp(available) <= floor[group]:
                    offset = kappa * self.ai_capital if group == 0 else 0.0
                    # Analytical demand at a binding wage floor.
                    desired = ((mp(available) / floor[group]) ** (1 / (1 - powers[group]))
                               * (available + offset) - offset)
                    labor[group] = max(0.0, min(available, desired))
                else:
                    upper = max(floor[group] * 2, 1.0)
                    while upper < mp(supply(upper)):
                        upper *= 2
                        if upper > 1e12:
                            raise RuntimeError("Unable to bracket competitive wage")
                    wage = brentq(lambda w: w - mp(supply(w)), floor[group], upper,
                                  xtol=1e-10, rtol=1e-11)
                    labor[group] = supply(wage)
            if np.max(np.abs(labor - old) / np.maximum(old, 1.0)) < 1e-9:
                break
        else:
            raise RuntimeError("Labor market did not converge")
        wages = np.maximum(self.production(labor)[1], floor)
        wanted, actual = np.zeros(len(effective)), np.zeros(len(effective))
        for group in (0, 1):
            idx, hrs = self._plans(wages[group], group, tax, effective)
            wanted[idx] = hrs
            order = self.hiring_priority[idx[self.hiring_priority]]
            capacities = effective[order] * wanted[order] * self.households.h_max
            before = np.cumsum(capacities) - capacities
            used = np.minimum(capacities, np.maximum(0, labor[group] - before))
            actual[order] = used / np.maximum(effective[order] * self.households.h_max, 1e-12)
        realized = np.array([np.sum(effective[self.routine] * actual[self.routine]),
                             np.sum(effective[~self.routine] * actual[~self.routine])]) * self.households.h_max
        y, marginal_wages, rk, ra = self.production(realized)
        wages = marginal_wages  # Exact factor pricing; no unfunded wage payments.
        if np.any((realized > 1e-6) & (wages < floor * (1 - 1e-6))):
            raise AssertionError("Paid wages below the binding floor")
        return y, wages, rk, ra, wanted, actual, realized, effective, iterations + 1

    def step(self, policy):
        if not isinstance(policy, Policy):
            raise TypeError("This extension uses step(Policy), not upstream agent action arrays")
        if self.done:
            raise RuntimeError("Episode has finished")
        p, h, m, g, b = self.parameters, self.households, self.market, self.main_gov, self.bank
        n = len(self.assets)
        old_assets, old_debt = self.assets.copy(), self.debt
        old_total_capital = self.capital + self.ai_capital + sum(v for _, v in self.pipeline)
        commissioning = sum(v for due, v in self.pipeline if due <= self.step_cnt)
        self.ai_capital += commissioning
        self.pipeline = [(due, v) for due, v in self.pipeline if due > self.step_cnt]
        completed = (self.training_due >= 0) & (self.training_due <= self.step_cnt)
        self.routine[completed] = False
        self.skill_multiplier[completed] = p.retrained_skill
        self.training_due[completed] = -1
        h.generate_e_ability()
        m.update_firm_productivity()
        y, wages, rk, ra, wanted, hours, labor, effective, iters = self._labor_market(policy.tax)
        labor_income = wages[np.where(self.routine, 0, 1)] * effective * hours * h.h_max
        depreciation = b.depreciation_rate * self.capital + p.ai_depreciation * self.ai_capital
        debt_interest = g.base_interest_rate * old_debt
        capital_income_pool = rk * self.capital + ra * self.ai_capital - depreciation + debt_interest
        ownership = old_assets / old_assets.sum()
        capital_cash = ownership * max(capital_income_pool, 0.0)
        capital_loss = ownership * min(capital_income_pool, 0.0)
        income = labor_income + capital_cash
        g.tau, g.xi, g.tau_a, g.xi_a = policy.tax, 0.0, 0.0, 0.0
        taxes, asset_tax = g.compute_tax(income[:, None], old_assets[:, None])
        taxes = taxes.ravel()
        fiscal_room = max(0.0, taxes.sum() - debt_interest)
        # Train previously displaced routine workers. New starts lose work time
        # from NEXT period; tuition is paid now, completion is delayed.
        eligible = self.routine & (self.training_due < 0) & (self.last_fill < 0.95)
        cost_per_worker = p.training_cost_per_output * self.reference_output / n
        slots = int(policy.training_budget_share * fiscal_room / cost_per_worker)
        candidates = np.flatnonzero(eligible)
        candidates = candidates[np.argsort(self.last_fill[candidates], kind="stable")]
        starts = candidates[:slots]
        training_cost = len(starts) * cost_per_worker
        self.training_due[starts] = self.step_cnt + p.training_delay + 1
        transfer_total = fiscal_room - training_cost
        transfer = transfer_total / n
        # Re-optimize consumption with realized wages, taxes and fiscal transfers;
        # work hours are already contracted. No unexplained interest is credited.
        cash = income - taxes + transfer
        if np.min(cash) < -1e-7:
            raise AssertionError("Unfunded household cash balance")
        fill = np.divide(hours, wanted, out=np.ones(n), where=wanted > 1e-10)
        future_income = (p.future_earnings_discount * (1 - policy.tax)
                         * wages[np.where(self.routine, 0, 1)] * effective * h.h_max
                         * np.maximum(hours, 0.1) * fill)
        next_return = 1 + capital_income_pool / old_assets.sum()
        _, saving_fraction = household_choice(
            old_assets, capital_cash * (1 - policy.tax) + transfer,
            (1 - policy.tax) * wages[np.where(self.routine, 0, 1)] * effective * h.h_max,
            future_income, next_return, job_risk=1 - fill)
        desired_c = np.maximum(cash, 0) * (1 - saving_fraction)
        available_goods = y - training_cost
        if available_goods < 0:
            raise AssertionError("Training must be backed by actual goods")
        consumption = desired_c * min(1.0, available_goods / max(desired_c.sum(), 1e-12))
        investment = max(0.0, available_goods - consumption.sum())
        # Private allocation reacts to CURRENT marginal returns. Government only
        # caps the AI share; neither firms nor policies receive the future path.
        gap = ra - p.ai_depreciation - (rk - b.depreciation_rate)
        desired_ai_share = max(0.0, gap) / (p.investment_return_scale + abs(gap))
        ai_share = min(policy.ai_investment_cap, desired_ai_share)
        ai_investment = investment * ai_share
        regular_investment = investment - ai_investment
        self.capital = (1 - b.depreciation_rate) * self.capital + regular_investment
        self.ai_capital *= 1 - p.ai_depreciation
        if ai_investment > 0:
            self.pipeline.append((self.step_cnt + p.ai_build_delay, ai_investment))
        self.debt = old_debt + debt_interest + training_cost + transfer_total - taxes.sum()
        self.assets = old_assets + capital_loss + cash - consumption
        new_total_capital = self.capital + self.ai_capital + sum(v for _, v in self.pipeline)
        errors = {
            "goods": y - consumption.sum() - training_cost - regular_investment - ai_investment,
            "capital_stock": new_total_capital - old_total_capital + depreciation - investment,
            "factor_income": y - labor_income.sum() - rk * (self.capital - regular_investment) / (1 - b.depreciation_rate)
                            - ra * self.ai_capital / (1 - p.ai_depreciation),
            "government": self.debt - old_debt - debt_interest - training_cost - transfer_total + taxes.sum(),
            "households": float(np.max(np.abs(self.assets - old_assets - capital_loss - income + taxes - transfer + consumption))),
            "bank_balance_sheet": self.assets.sum() - new_total_capital - self.debt,
        }
        scale = max(old_assets.sum(), y, 1.0)
        if max(abs(v) for v in errors.values()) > scale * 1e-9:
            raise AssertionError(f"Accounting failed: {errors}")
        if min(self.capital, self.ai_capital, self.assets.min()) < -1e-7:
            raise AssertionError("Negative asset stock")
        h.at, h.at_next = old_assets[:, None], self.assets[:, None]
        h.income, h.income_tax = income[:, None], taxes[:, None]
        h.asset_tax = asset_tax
        h.post_income = (income - taxes + transfer)[:, None]
        h.post_asset = old_assets[:, None]
        h.final_consumption = consumption[:, None]
        h.consumption = h.compute_ces_consumption(h.final_consumption, m.epsilon)
        h.ht = hours[:, None] * h.h_max
        h.savings = h.at_next.copy()
        h.at_next_write, h.age_write = h.at_next.copy(), h.age.copy()
        m.Yt_j = np.array([[y]])
        m.Kt_next = np.array([[self.capital]])
        m.Kt = m.Kt_next.copy()
        m.WageRate = np.array([[np.average(wages, weights=np.maximum(labor, 1e-12))]])
        g.old_GDP, g.GDP = g.GDP, y
        g.Bt, g.Bt_next = old_debt, self.debt
        g.gov_spending = np.array([[training_cost]])
        g.tax_array = taxes[:, None]
        g.per_household_gdp = y / n
        b.deposit_rate = capital_income_pool / old_assets.sum()
        b.lending_rate, b.current_account, b.profit = rk, 0.0, 0.0
        self.last_net_return, self.last_transfer, self.last_tax = b.deposit_rate, transfer, policy.tax
        self.last_income, self.last_hours, self.last_fill = income.copy(), hours.copy(), fill.copy()
        utility = h.get_reward().ravel()
        income_gini = self.gini_coef(np.maximum(h.post_income.ravel(), 0))
        record = {
            "period": self.step_cnt + 1, "policy": asdict(policy),
            "output_per_household": y / n, "consumption_per_household": float(consumption.mean()),
            "mean_utility": float(utility.mean()), "mean_hours_fraction": float(hours.mean()),
            "unfilled_desired_hours_share": float(1 - hours.sum() / max(wanted.sum(), 1e-12)),
            "working_households_share": float(np.mean(hours > 1e-8)),
            "training_households": int(np.sum(self.training_due >= 0)),
            "training_starts": len(starts), "training_completions": int(completed.sum()),
            "training_cost": training_cost, "ai_investment": ai_investment,
            "regular_investment": regular_investment, "ai_commissioned": commissioning,
            "ai_capital": self.ai_capital, "regular_capital": self.capital,
            "ai_under_construction": sum(v for _, v in self.pipeline),
            "labor_income_share": float(labor_income.sum() / y),
            "income_gini": float(income_gini), "debt_to_output": self.debt / y,
            "wages": wages.tolist(), "ai_net_return_advantage": gap,
            "goods_rationing_share": float(1 - consumption.sum() / max(desired_c.sum(), 1e-12)),
            "mean_planned_saving_fraction": float(saving_fraction.mean()),
            "labor_solver_iterations": iters, "accounting_errors": errors,
            "max_relative_accounting_error": max(abs(v) for v in errors.values()) / scale,
        }
        if not np.isfinite(utility).all():
            raise AssertionError("Nonfinite welfare")
        self.history.append(record)
        self.step_cnt += 1
        self.done = self.step_cnt >= self.episode_length
        return self.observe(), {"households": utility, "government": float(utility.mean())}, self.done

    def observe(self):
        # Only realized data. Scenario identity and future parameters are absent.
        if not self.history:
            return {"period": self.step_cnt, "unfilled_desired_hours_share": 0.0,
                    "ai_net_return_advantage": 0.0}
        row = self.history[-1]
        return {k: row[k] for k in ["period", "output_per_household", "consumption_per_household",
                                    "unfilled_desired_hours_share", "income_gini", "debt_to_output",
                                    "ai_capital", "ai_under_construction", "ai_net_return_advantage"]}
