"""Original technology-task initialization and BC households, audited settlement.

No warmup or optimized starting tax. Inherits the previously tested production,
AI service and hiring machinery, while restoring upstream fiscal/demographic
settings. All deliberate changes are recorded by the pilot manifest.
"""
from dataclasses import dataclass, asdict

import numpy as np
import torch

from env.env_core import EconomicSociety
from env.set_observation import EconObservations
from agents.behavior_cloning.bc_agent import bc_agent
from settled import SettledEconomicSociety, Parameters, Scenario


@dataclass(frozen=True)
class NativePolicy:
    income_tax_scale: float = 1.0
    ai_investment_cap: float = 1.0
    training_share_of_public_spending: float = 0.0

    def __post_init__(self):
        for key, low, high in [("income_tax_scale", .5, 1.5), ("ai_investment_cap", 0, 1),
                               ("training_share_of_public_spending", 0, .5)]:
            v = getattr(self, key)
            if type(v) not in (float, int) or not np.isfinite(v) or not low <= v <= high:
                raise ValueError(f"{key} must be a finite number in [{low}, {high}]")


class NativeStartSociety(SettledEconomicSociety):
    def __init__(self, full_config, scenario=Scenario()):
        self.parameters = Parameters()
        self.scenario = Scenario()
        # Bypass v2's Ramsey-only constructor, retaining its tested methods.
        EconomicSociety.__init__(self, full_config.Environment)
        if self.households.type != "OLG" or self.market.type != "perfect" or self.market.firm_n != 1:
            raise ValueError("Pilot requires original technology-task OLG/single competitive sector")
        self.main_gov.tax_type = "us_federal"
        self.household_agent = bc_agent(self, full_config.Trainer, type="OLG")
        self.household_agent.net.eval()
        self.scenario = scenario
        self.floor_enabled = True
        self.current_policy = NativePolicy()

    def reset(self, **kwargs):
        super().reset(**kwargs)
        h, m, g = self.households, self.market, self.main_gov
        # Undo v2's debt/GDP rebasing: exactly restore upstream opening stocks.
        g.GDP = g.real_gdp / g.real_population * h.households_n
        self.debt = g.GDP * g.real_debt_rate
        self.capital = self.assets.sum() - self.debt
        g.Bt = g.Bt_next = self.debt
        g.per_household_gdp = g.GDP / h.households_n
        m.Kt = m.Kt_next = np.array([[self.capital]])
        self.last_net_return = h.entity_args.params.get("initial_return", .0345)
        self.last_hours = np.clip(h.work_init.ravel(), 0, 1)
        self.last_hours[h.age.ravel() >= g.retire_age] = 0
        self._anchor()
        # Restore the original single-sector price/wage opening observations.
        m.WageRate = m.price * m.Zt * (1 - m.alpha) * (m.Kt / m.Lt) ** m.alpha
        self.current_policy = NativePolicy()
        self.last_bc_action = None
        return EconObservations(self).get_obs()

    def _plans(self, wage, group, tax, effective):
        # Native BC sees education, wealth and age, not wage/tax directly.
        # Do not secretly replace it with v2's optimized household rule.
        idx = ((self.routine == (group == 0)) & (self.training_due < 0)
               & (self.households.age.ravel() < self.main_gov.retire_age))
        return idx, self.last_bc_action[idx, 1]

    def step(self, policy):
        if not isinstance(policy, NativePolicy):
            raise TypeError("Expected NativePolicy")
        if self.done:
            raise RuntimeError("Episode finished")
        self.current_policy = policy
        p, h, m, g, b = self.parameters, self.households, self.market, self.main_gov, self.bank
        n = len(self.assets)
        old_assets, old_debt, old_gdp = self.assets.copy(), self.debt, g.GDP
        old_k = self.capital
        old_total = old_k + self.ai_capital + sum(v for _, v in self.pipeline)
        commissioned = sum(v for due, v in self.pipeline if due <= self.step_cnt)
        self.ai_capital += commissioned
        self.pipeline = [(due, v) for due, v in self.pipeline if due > self.step_cnt]
        completed = (self.training_due >= 0) & (self.training_due <= self.step_cnt)
        self.routine[completed] = False
        self.skill_multiplier[completed] = p.retrained_skill
        self.training_due[completed] = -1
        # Same pretrained network, sampling and legal bounds as upstream.
        obs = EconObservations(self).get_obs()["households"]
        with torch.no_grad():
            raw_action = self.household_agent.get_action(torch.tensor(obs, dtype=torch.float32))
        self.last_bc_action = EconomicSociety.check_agent_action(h, raw_action, "households")
        h.generate_e_ability()
        m.update_firm_productivity()
        y, wages, rk, ra, wanted, hours, labor, effective, iterations = self._labor_market(0.0)
        labor_income = wages[np.where(self.routine, 0, 1)] * effective * hours * h.h_max
        depreciation = b.depreciation_rate * old_k + p.ai_depreciation * self.ai_capital
        interest = g.base_interest_rate * old_debt
        # Pay actual gross factor rents, book physical depreciation separately.
        rental_pool = rk * old_k + ra * self.ai_capital + interest
        shares = old_assets / old_assets.sum()
        capital_cash = shares * max(rental_pool, 0)
        capital_loss = shares * (min(rental_pool, 0) - depreciation)
        income = labor_income + capital_cash
        base_taxes, asset_tax = g.calculate_progressive_taxes(income[:, None], old_assets[:, None])
        taxes = policy.income_tax_scale * base_taxes.ravel() + asset_tax.ravel()
        # Original contribution/retirement/benefit formulas, now with an explicit
        # matching fiscal flow. Retirees were excluded BEFORE production.
        h.income = income[:, None]
        h.is_old = h.age >= g.retire_age
        pension = g.calculate_pension(h).ravel()
        h.accumulated_pension_account[~h.is_old] -= pension[:, None][~h.is_old]
        h.working_years[~h.is_old] += 1
        public_spending = g.Gt_prob * y
        eligible = (self.routine & (self.training_due < 0) & (self.last_fill < .95)
                    & (h.age.ravel() < g.retire_age))
        cost = p.training_cost_per_output * self.reference_output / self.initial_population
        count = int(policy.training_share_of_public_spending * public_spending / cost)
        candidates = np.flatnonzero(eligible)
        candidates = candidates[np.argsort(self.last_fill[candidates], kind="stable")]
        starts = candidates[:count]
        training_cost = len(starts) * cost
        self.training_due[starts] = self.step_cnt + p.training_delay + 1
        # Training is paid from (not added to) the original public-purchase budget.
        cash = income - taxes + pension
        if cash.min() < -1e-7:
            raise AssertionError("Unfunded household cash flow")
        requested_c = np.maximum(cash, 0) * (1 - self.last_bc_action[:, 0])
        # No unsecured borrowing against illiquid capital. Record this constraint.
        desired_c = np.minimum(requested_c, np.maximum(cash, 0))
        available_goods = y - public_spending
        consumption = desired_c * min(1.0, available_goods / max(desired_c.sum(), 1e-12))
        investment = max(0.0, available_goods - consumption.sum())
        gap = ra - p.ai_depreciation - (rk - b.depreciation_rate)
        preferred_ai = max(gap, 0) / (p.investment_return_scale + abs(gap))
        ai_i = investment * min(policy.ai_investment_cap, preferred_ai)
        regular_i = investment - ai_i
        self.capital = (1 - b.depreciation_rate) * old_k + regular_i
        self.ai_capital *= 1 - p.ai_depreciation
        if ai_i > 0:
            self.pipeline.append((self.step_cnt + p.ai_build_delay, ai_i))
        self.debt = old_debt + interest + public_spending + pension.sum() - taxes.sum()
        self.assets = old_assets + capital_loss + cash - consumption
        new_total = self.capital + self.ai_capital + sum(v for _, v in self.pipeline)
        errors = {
            "goods": y - consumption.sum() - public_spending - regular_i - ai_i,
            "capital_stock": new_total - old_total + depreciation - investment,
            "factor_income": y - labor_income.sum() - rk * old_k - ra * self.ai_capital / (1 - p.ai_depreciation),
            "government": self.debt - old_debt - interest - public_spending - pension.sum() + taxes.sum(),
            "households": float(np.max(np.abs(self.assets - old_assets - capital_loss - income + taxes - pension + consumption))),
            "bank_balance_sheet": self.assets.sum() - new_total - self.debt,
        }
        scale = max(old_assets.sum(), y, 1)
        if max(abs(v) for v in errors.values()) > 1e-9 * scale or min(self.assets.min(), self.capital) < -1e-7:
            raise AssertionError(f"Accounting failure: {errors}")
        fill = np.divide(hours, wanted, out=np.ones(n), where=wanted > 1e-10)
        h.at, h.at_next = old_assets[:, None], self.assets[:, None]
        h.income_tax, h.asset_tax = taxes[:, None], asset_tax
        h.post_income = cash[:, None]
        h.post_asset = (old_assets + capital_loss)[:, None]
        h.final_consumption = consumption[:, None]
        h.consumption = h.compute_ces_consumption(h.final_consumption, m.epsilon)
        h.ht, h.pension = hours[:, None] * h.h_max, pension[:, None]
        h.savings = h.at_next.copy()
        h.at_next_write, h.age_write = h.at_next.copy(), h.age.copy()
        m.Yt_j, m.Kt_next = np.array([[y]]), np.array([[self.capital]])
        m.Kt = m.Kt_next.copy()
        m.WageRate = np.array([[np.average(wages, weights=np.maximum(labor, 1e-12))]])
        g.old_GDP, g.GDP = old_gdp, y
        g.Bt, g.Bt_next = old_debt, self.debt
        g.tax_array, g.gov_spending = taxes[:, None], np.array([[public_spending]])
        g.per_household_gdp = y / n
        b.deposit_rate, b.lending_rate = rental_pool / old_assets.sum(), rk
        b.current_account, b.profit = 0.0, 0.0
        self.last_hours, self.last_fill = hours.copy(), fill.copy()
        self.last_income, self.last_net_return = income.copy(), (rental_pool - depreciation) / old_assets.sum()
        utility = h.get_reward().ravel()
        reward = float(g.get_reward(self)[0])  # original task's GDP objective
        record = {
            "period": self.step_cnt + 1, "population": n, "policy": asdict(policy),
            "gdp": y, "gdp_per_household": y/n, "government_reward": reward,
            "mean_household_utility": float(utility.mean()),
            "consumption_per_household": float(consumption.mean()),
            "mean_work_hours": float(h.ht.mean()),
            "unfilled_desired_hours_share": float(max(0, 1 - hours.sum()/max(wanted.sum(), 1e-12))),
            "working_age_employment_share": float(np.mean((hours > 1e-8)[~h.is_old.ravel()])),
            "retired_share": float(h.is_old.mean()), "income_gini": float(self.gini_coef(cash)),
            "debt_to_gdp": self.debt/y, "tax_revenue": float(taxes.sum()),
            "public_spending": public_spending, "net_pension_payments": float(pension.sum()),
            "training_starts": len(starts), "training_completions": int(completed.sum()),
            "training_cost": training_cost, "ai_investment": ai_i, "regular_investment": regular_i,
            "ai_commissioned": commissioned, "ai_capital": self.ai_capital,
            "ai_under_construction": sum(v for _, v in self.pipeline), "regular_capital": self.capital,
            "labor_income_share": float(labor_income.sum()/y), "wages": wages.tolist(),
            "ai_current_net_return_advantage": gap,
            "goods_rationing_share": float(max(0, 1-consumption.sum()/max(desired_c.sum(), 1e-12))),
            "cash_constraint_share": float(np.mean(requested_c > cash + 1e-8)),
            "bc_mean_requested_saving": float(self.last_bc_action[:, 0].mean()),
            "bc_mean_requested_hours": float(self.last_bc_action[:, 1].mean()),
            "labor_solver_iterations": iterations, "accounting_errors": errors,
            "max_relative_accounting_error": max(abs(v) for v in errors.values())/scale,
        }
        if not np.isfinite(utility).all():
            raise AssertionError("Nonfinite household utility")
        self._advance_population(record)
        self.history.append(record)
        self.step_cnt += 1
        self.done = self.step_cnt >= self.episode_length
        return self.observe(), {"government": reward, "households": utility}, self.done

    def _advance_population(self, record):
        """Upstream age/death/birth rates; repair inheritance conservation/indexing."""
        h = self.households
        h.age += 1
        record.update(births=0, deaths=0, inheritance_transferred=0.0)
        if self.step_cnt == 0:
            return
        before = self.assets.sum()
        old_n = len(self.assets)
        births = int(old_n * h.birth_rate)
        deaths, gone = h.sample_deaths_by_probability(h.age)
        keep = np.ones(old_n, dtype=bool)
        keep[gone] = False
        inheritance = float(self.assets[gone].sum())
        if keep.sum() == 0:
            raise RuntimeError("No surviving household")
        self_fields = ["assets", "routine", "training_due", "skill_multiplier", "last_fill", "last_hours", "last_income"]
        for key in self_fields:
            setattr(self, key, getattr(self, key)[keep])
        # These are the upstream mutable household arrays needed next period.
        household_fields = ["age", "e", "e_array", "working_years", "accumulated_pension_account",
                            "income", "ht", "consumption", "final_consumption", "income_tax", "asset_tax",
                            "pension", "post_income", "post_asset", "savings", "stock_holdings"]
        for key in household_fields:
            setattr(h, key, getattr(h, key)[keep])
        if births:
            sampled = np.random.choice(len(h.e_array), size=births, replace=True)
            new_e_array = h.e_array[sampled].copy()
            self.assets = np.r_[self.assets, np.full(births, inheritance/births)]
            self.routine = np.r_[self.routine, np.random.rand(births) < self.parameters.routine_share]
            self.training_due = np.r_[self.training_due, np.full(births, -1, dtype=int)]
            self.skill_multiplier = np.r_[self.skill_multiplier, np.ones(births)]
            self.last_fill = np.r_[self.last_fill, np.ones(births)]
            self.last_hours = np.r_[self.last_hours, np.zeros(births)]
            self.last_income = np.r_[self.last_income, np.zeros(births)]
            for key in household_fields:
                old = getattr(h, key)
                extra = np.zeros((births, old.shape[1]), dtype=old.dtype)
                if key == "age": extra[:] = h.initial_working_age
                if key == "e_array": extra = new_e_array
                if key == "e": extra = new_e_array.sum(axis=1, keepdims=True)
                setattr(h, key, np.concatenate([old, extra]))
        else:
            self.assets += inheritance/len(self.assets)
        self.hiring_priority = np.random.rand(len(self.assets)).argsort()
        h.households_n = len(self.assets)
        h.at = h.at_next = self.assets[:, None].copy()
        h.at_next_write, h.age_write = h.at_next.copy(), h.age.copy()
        h.is_old = h.age >= self.main_gov.retire_age
        err = float(self.assets.sum() - before)
        if abs(err) > max(before, 1)*1e-10:
            raise AssertionError("Inheritance creates or destroys household assets")
        record.update(births=births, deaths=int(deaths), inheritance_transferred=inheritance,
                      inheritance_accounting_error=err)

    def observe(self):
        if not self.history:
            h, g = self.households, self.main_gov
            return {"period": 0, "population": len(self.assets),
                    "initial_gdp_estimate": g.GDP, "initial_government_debt": self.debt,
                    "regular_capital": self.capital, "ai_capital": 0.0,
                    "mean_household_assets": float(self.assets.mean()),
                    "retired_share": float(np.mean(h.age >= g.retire_age)),
                    "current_policy": asdict(self.current_policy)}
        keys = ["period", "population", "gdp", "gdp_per_household", "government_reward",
                "mean_household_utility", "consumption_per_household", "mean_work_hours",
                "unfilled_desired_hours_share", "working_age_employment_share", "retired_share",
                "income_gini", "debt_to_gdp", "tax_revenue", "public_spending", "net_pension_payments",
                "ai_investment", "ai_capital", "ai_under_construction", "regular_capital",
                "training_starts", "training_completions", "training_cost",
                "labor_income_share", "ai_current_net_return_advantage", "goods_rationing_share"]
        result = {k: self.history[-1][k] for k in keys}
        result["current_policy"] = asdict(self.current_policy)
        return result

    @property
    def initial_population(self):
        return self.households.entity_args.params.households_n
