"""Observed-state capital budgeting, consistent wages, productive public capital.

The frozen native-start model remains unchanged. Prices are one good per unit.
Inventory backs uninvested funds; public capital is government-owned, not a
household financial claim. Firms use stationary expectations of observed labor,
technology and productivity, plus known depreciation and construction schedules.
"""
import contextlib
from dataclasses import asdict, dataclass, replace

import numpy as np
from scipy.optimize import minimize
import torch

from native_common import UPSTREAM
from native_start import NativeStartSociety, NativePolicy
from settled import Scenario
from env.env_core import EconomicSociety
from env.set_observation import EconObservations
from utils.config import load_config


@dataclass(frozen=True)
class EconomicSettings:
    public_investment_share: float = 802.3/4052.7  # BEA 2021, Sep 2022 vintage
    public_depreciation: float = .04
    public_output_elasticity: float = .122
    discount_rate: float = .03  # inherited risk-free rate, no fitted risk premium
    valuation_periods: int = 240
    ai_depreciation: float = .15  # inherited hypothesis, not an AI estimate
    training_cost_multiplier: float = 1.
    wage_floor_ratio: float = .8
    inventory_depreciation: float = 0.


class InvestmentForecast:
    """Concave expected incremental operating surplus, with fixed future labor.

    Wages and labor are held equal across the with/without-project forecasts,
    so their wage bills cancel. There is no hidden future technology access.
    End-of-horizon salvage is zero; horizon sensitivity is checked separately.
    """
    def __init__(self, capital, ai, pipeline, step, labor, phi, kappa, z,
                 labor_normalizer, alpha, routine_share, delta_k, delta_a,
                 ai_delay, discount, horizon):
        self.t=np.arange(1,horizon+1,dtype=float)
        self.weights=(1+discount)**(-self.t)
        self.k0=capital*(1-delta_k)**self.t
        self.a0=ai*(1-delta_a)**self.t
        for due,value in pipeline:
            delay=due-step
            self.a0+=np.where(self.t>=delay,value*(1-delta_a)**np.maximum(0,self.t-delay),0.)
        self.dk=(1-delta_k)**(self.t-1)
        self.da=np.where(self.t>=ai_delay,(1-delta_a)**np.maximum(0,self.t-ai_delay),0.)
        self.phi,self.kappa=phi,kappa
        self.labor=np.maximum(labor,1e-10)
        self.alpha,self.routine_share=alpha,routine_share
        self.z,self.normalizer=z,labor_normalizer
        self.base=self.output(self.k0,self.a0)[0]

    def output(self,k,a):
        ke=np.maximum(k+self.phi*a,1e-12)
        routine=np.maximum(self.labor[0]+self.kappa*a,1e-12)
        le=self.normalizer*routine**self.routine_share*self.labor[1]**(1-self.routine_share)
        y=self.z*ke**self.alpha*le**(1-self.alpha)
        rk=self.alpha*y/ke
        ra=self.phi*rk+self.kappa*(1-self.alpha)*self.routine_share*y/routine
        return y,rk,ra

    def value_gradient(self,invest):
        ik,ia=invest
        y,rk,ra=self.output(self.k0+ik*self.dk,self.a0+ia*self.da)
        value=float(np.dot(self.weights,y-self.base)-ik-ia)
        gradient=np.array([np.dot(self.weights,rk*self.dk)-1,np.dot(self.weights,ra*self.da)-1])
        return value,gradient

    def choose(self,budget,cap):
        if budget<=1e-8:return 0.,0.,dict(expected_npv=0.,initial_marginal_npv=[0.,0.],iterations=0)
        marginal=self.value_gradient([0.,0.])[1]
        # Concavity certifies no investment if all feasible edge directions lose.
        if marginal[0]<=0 and (1-cap)*marginal[0]+cap*marginal[1]<=0:
            return 0.,0.,dict(expected_npv=0.,initial_marginal_npv=marginal.tolist(),iterations=0)
        def objective(x):
            value,grad=self.value_gradient(np.asarray(x)*budget)
            return -value/budget,-grad
        constraints=[dict(type="ineq",fun=lambda x:1-x.sum(),jac=lambda x:np.array([-1.,-1.])),
                     dict(type="ineq",fun=lambda x:cap*x[0]-(1-cap)*x[1],jac=lambda x:np.array([cap,cap-1]))]
        opt=minimize(objective,[0.,0.],jac=True,method="SLSQP",bounds=[(0,1),(0,1)],
                     constraints=constraints,options=dict(ftol=1e-11,maxiter=150))
        if not opt.success:raise RuntimeError("Capital budgeting did not converge: "+opt.message)
        x=np.maximum(opt.x,0.)
        if x.sum()>1:x/=x.sum()
        if x[1]>cap*x.sum()+1e-8:raise AssertionError("AI policy constraint violated")
        value=self.value_gradient(x*budget)[0]
        if value < -1e-7*max(1,budget):raise AssertionError("Negative-NPV investment selected")
        if value<=1e-8:return 0.,0.,dict(expected_npv=0.,initial_marginal_npv=marginal.tolist(),iterations=int(opt.nit))
        return *(x*budget),dict(expected_npv=value,initial_marginal_npv=marginal.tolist(),iterations=int(opt.nit))


class ForwardEconomy(NativeStartSociety):
    def __init__(self,config,scenario,settings=EconomicSettings()):
        self.settings=settings
        self.inventory=0.
        self.public_capital=None
        self.reference_public_capital=None
        self.wage_reference_set=False
        super().__init__(config,scenario)
        self.parameters=replace(self.parameters,ai_depreciation=settings.ai_depreciation,
            wage_floor_ratio=settings.wage_floor_ratio,
            training_cost_per_output=self.parameters.training_cost_per_output*settings.training_cost_multiplier)

    def reset(self,**kwargs):
        self.inventory=0.
        self.public_capital=self.reference_public_capital=None
        self.wage_reference_set=False
        return super().reset(**kwargs)

    def public_multiplier(self):
        if self.public_capital is None:return 1.
        return (self.public_capital/self.reference_public_capital)**self.settings.public_output_elasticity

    def production(self,labor):
        y,w,rk,ra=super().production(labor)
        multiplier=self.public_multiplier()
        return y*multiplier,w*multiplier,rk*multiplier,ra*multiplier

    def _labor_market(self,tax):
        if not self.wage_reference_set:
            effective=self.households.e.ravel()*self.skill_multiplier
            supply=np.zeros(2)
            for group in (0,1):
                idx,hours=self._plans(1.,group,tax,effective)
                supply[group]=np.dot(effective[idx],hours)*self.households.h_max
            self.reference_wages=self.production(supply)[1]*self.reference_productivity/self.market.Zt.item()
            self.wage_reference_set=True
        return super()._labor_market(tax)

    def forecast(self,labor):
        phi,kappa=self.technology()
        return InvestmentForecast(self.capital,self.ai_capital,self.pipeline,self.step_cnt,labor,
            phi,kappa,float(self.market.Zt.item())*self.public_multiplier(),self.labor_normalizer,
            self.market.alpha,self.parameters.routine_share,self.bank.depreciation_rate,
            self.parameters.ai_depreciation,self.parameters.ai_build_delay,
            self.settings.discount_rate,self.settings.valuation_periods)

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
        old_inventory = self.inventory
        old_total = old_k + self.ai_capital + sum(v for _, v in self.pipeline) + old_inventory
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
        inventory_loss = self.settings.inventory_depreciation * old_inventory
        depreciation = b.depreciation_rate * old_k + p.ai_depreciation * self.ai_capital + inventory_loss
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
        if self.public_capital is None:
            self.public_capital = self.settings.public_investment_share * public_spending / self.settings.public_depreciation
            self.reference_public_capital = self.public_capital
        old_public_capital = self.public_capital
        eligible = (self.routine & (self.training_due < 0) & (self.last_fill < .95)
                    & (h.age.ravel() < g.retire_age))
        cost = p.training_cost_per_output * self.reference_output / self.initial_population
        count = int(policy.training_share_of_public_spending * public_spending / cost)
        candidates = np.flatnonzero(eligible)
        candidates = candidates[np.argsort(self.last_fill[candidates], kind="stable")]
        starts = candidates[:count]
        training_cost = len(starts) * cost
        self.training_due[starts] = self.step_cnt + p.training_delay + 1
        # Actual tuition crowds out public services and capital investment.
        general_budget = public_spending - training_cost
        public_investment = self.settings.public_investment_share * general_budget
        public_services = general_budget - public_investment
        self.public_capital = (1-self.settings.public_depreciation)*old_public_capital + public_investment
        cash = income - taxes + pension
        if cash.min() < -1e-7:
            raise AssertionError("Unfunded household cash flow")
        requested_c = np.maximum(cash, 0) * (1 - self.last_bc_action[:, 0])
        # No unsecured borrowing against illiquid capital. Record this constraint.
        desired_c = np.minimum(requested_c, np.maximum(cash, 0))
        available_goods = y - public_spending + old_inventory - inventory_loss
        consumption = desired_c * min(1.0, available_goods / max(desired_c.sum(), 1e-12))
        funding = max(0.0, available_goods - consumption.sum())
        forecast = self.forecast(labor)
        regular_i, ai_i, investment_plan = forecast.choose(funding, policy.ai_investment_cap)
        investment = regular_i + ai_i
        self.inventory = max(0.0, funding - investment)
        net_saving_goods = y - public_spending - consumption.sum()
        gap = ra - p.ai_depreciation - (rk - b.depreciation_rate)
        self.capital = (1 - b.depreciation_rate) * old_k + regular_i
        self.ai_capital *= 1 - p.ai_depreciation
        if ai_i > 0:
            self.pipeline.append((self.step_cnt + p.ai_build_delay, ai_i))
        self.debt = old_debt + interest + public_spending + pension.sum() - taxes.sum()
        self.assets = old_assets + capital_loss + cash - consumption
        new_total = self.capital + self.ai_capital + sum(v for _, v in self.pipeline) + self.inventory
        errors = {
            "goods": y - consumption.sum() - public_spending - regular_i - ai_i - self.inventory + old_inventory - inventory_loss,
            "private_real_assets": new_total - old_total + depreciation - net_saving_goods,
            "public_capital": self.public_capital - (1-self.settings.public_depreciation)*old_public_capital - public_investment,
            "public_budget_split": public_spending - training_cost - public_services - public_investment,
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
            "inventory": self.inventory, "inventory_depreciation": inventory_loss,
            "investment_inventory_change": self.inventory-old_inventory,
            "public_capital": self.public_capital, "public_capital_before": old_public_capital,
            "public_capital_depreciation": self.settings.public_depreciation*old_public_capital,
            "public_investment": public_investment, "general_public_services": public_services,
            "general_public_services_per_household": public_services/n,
            "public_investment_displaced_by_training": self.settings.public_investment_share*training_cost,
            "public_services_displaced_by_training": (1-self.settings.public_investment_share)*training_cost,
            "private_investment_npv": investment_plan["expected_npv"],
            "investment_initial_marginal_npv": investment_plan["initial_marginal_npv"],
            "investment_solver_iterations": investment_plan["iterations"],
            "wage_floor": (p.wage_floor_ratio*self.reference_wages*m.Zt.item()/self.reference_productivity).tolist(),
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

    def observe(self):
        result=super().observe()
        result.update(inventory=self.inventory,public_capital=self.public_capital)
        if self.history:
            for key in ["general_public_services_per_household","public_investment","training_cost",
                        "private_investment_npv","investment_inventory_change"]:
                result[key]=self.history[-1][key]
        return result


def build_forward(seed,scene,horizon=50,settings=EconomicSettings()):
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(1)
    with contextlib.chdir(UPSTREAM):
        cfg=load_config("technology")
        cfg.Environment.env_core.episode_length=horizon
        cfg.Trainer.cuda=False
        return ForwardEconomy(cfg,Scenario(**scene),settings)
