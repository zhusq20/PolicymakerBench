"""Causal diagnostics only: no LLM requests, no changes to the frozen pilot.

Variants isolate depreciation, wage anchoring, time horizon and policy effects.
Static paid-capital swaps check the production and hiring equations separately.
"""
from dataclasses import replace, asdict
import hashlib
import json
from pathlib import Path
import types

import numpy as np
from scipy.optimize import brentq

from native_common import build, NativePolicy, HERE, ROOT
from native_pilot import read, write, verify_sources

OUT = HERE/"activation_diagnostics"
VARIANTS = {
    "original": dict(floor="original", delta=.15, policy=NativePolicy()),
    "no_new_ai": dict(floor="original", delta=.15, policy=NativePolicy(1,0,0)),
    "no_wage_floor": dict(floor="none", delta=.15, policy=NativePolicy()),
    "bc_wage_anchor": dict(floor="bc", delta=.15, policy=NativePolicy()),
    "bc_anchor_no_ai": dict(floor="bc", delta=.15, policy=NativePolicy(1,0,0)),
    "bc_anchor_training": dict(floor="bc", delta=.15, policy=NativePolicy(1,1,.5)),
    "equal_depreciation": dict(floor="original", delta=.06, policy=NativePolicy()),
}


def instrument(env, floor_mode):
    diagnostics = []
    original = env._labor_market
    def observed(self, tax):
        effective = self.households.e.ravel()*self.skill_multiplier
        full_supply = np.zeros(2)
        for group in (0,1):
            idx,hours=self._plans(1.,group,tax,effective)
            full_supply[group]=np.dot(effective[idx],hours)*self.households.h_max
        if self.step_cnt==0 and floor_mode=="bc":
            # Align only the wage-floor reference, not task units or K/L stocks.
            self.reference_wages=self.production(full_supply)[1]*self.reference_productivity/self.market.Zt.item()
        self.floor_enabled=floor_mode!="none"
        y,wages,rk,ra,wanted,hours,labor,effective,iters=original(tax)
        phi,kappa=self.technology()
        floors=(self.parameters.wage_floor_ratio*self.reference_wages*self.market.Zt.item()/self.reference_productivity
                if self.floor_enabled else np.zeros(2))
        full_wage=self.production(full_supply)[1]
        a=self.ai_capital
        try:
            self.ai_capital=0.
            no_ai_wages=self.production(full_supply)[1]
        finally:
            self.ai_capital=a
        eligible=self.routine & (self.training_due<0) & (self.last_fill<.95) & (self.households.age.ravel()<self.main_gov.retire_age)
        diagnostics.append(dict(period=self.step_cnt+1,
            capital_gross_return=rk,ai_gross_return=ra,
            capital_net_return=rk-self.bank.depreciation_rate,ai_net_return=ra-self.parameters.ai_depreciation,
            capital_service_component=phi*rk,routine_service_component=kappa*wages[0],
            net_return_advantage=ra-self.parameters.ai_depreciation-rk+self.bank.depreciation_rate,
            phi=phi,kappa=kappa,ai_before_production=a,capital_before_production=self.capital,
            full_supply=full_supply.tolist(),realized_labor=labor.tolist(),full_supply_wages=full_wage.tolist(),
            no_ai_full_supply_wages=no_ai_wages.tolist(),wage_floor=floors.tolist(),paid_wages=wages.tolist(),
            floor_to_full_wage=(floors/full_wage).tolist(),
            ai_routine_services_fraction=float(kappa*a/max(full_supply[0],1e-12)),
            reference_labor=self.reference_labor.tolist(),eligible_training_workers=int(eligible.sum()),
            denied_routine_hours=float(np.sum((wanted-hours)[self.routine])),
            denied_complement_hours=float(np.sum((wanted-hours)[~self.routine])),
            static_ai_project_pv=ra/((1.03)*(.03+self.parameters.ai_depreciation)),
            static_regular_project_pv=rk/(.03+self.bank.depreciation_rate)))
        return y,wages,rk,ra,wanted,hours,labor,effective,iters
    env._labor_market=types.MethodType(observed,env)
    return diagnostics


def summarize(rows, diag, horizon):
    rows,diag=rows[:horizon],diag[:horizon]
    def first(key):
        return next((r["period"] for r in rows if r[key]>1e-8),None)
    return dict(periods=len(rows),first_ai_investment=first("ai_investment"),
        first_unfilled_work=first("unfilled_desired_hours_share"),first_training=first("training_starts"),
        ai_investment_total=sum(r["ai_investment"] for r in rows),training_starts=sum(r["training_starts"] for r in rows),
        mean_unfilled_work=float(np.mean([r["unfilled_desired_hours_share"] for r in rows])),
        max_unfilled_work=max(r["unfilled_desired_hours_share"] for r in rows),
        mean_consumption=float(np.mean([r["consumption_per_household"] for r in rows])),
        mean_household_utility=float(np.mean([r["mean_household_utility"] for r in rows])),
        final_gdp=rows[-1]["gdp"],final_gdp_per_household=rows[-1]["gdp_per_household"],
        final_debt_to_gdp=rows[-1]["debt_to_gdp"],final_ai=rows[-1]["ai_capital"],
        final_investment_return_gap=diag[-1]["net_return_advantage"],
        max_accounting_error=max(r["max_relative_accounting_error"] for r in rows))


def static_checks(case):
    """Fixed state, mature technology, cost-preserving K->AI conversion.

    These are laboratory states, not additional forecasts or initial policies.
    The frozen household decision and ability shocks are taken from period one.
    """
    env=build(case["seed"],case["scenario"],horizon=1)
    env.step(NativePolicy())
    env.step_cnt=16
    total=env.capital+env.ai_capital
    original_k,original_a=env.capital,env.ai_capital
    records=[]
    for share in [0.,.05,.10,.20,.40,.60,.80]:
        env.capital,env.ai_capital=total*(1-share),total*share
        y,w,rk,ra,wanted,hours,labor,eff,_=env._labor_market(0.)
        factor_error=abs(y-np.dot(w,labor)-rk*env.capital-ra*env.ai_capital)/y
        max_derivative_error=0.
        for j in (0,1):
            q=labor.copy();eps=max(1.,q[j])*1e-5
            if q[j]<=eps: continue
            q[j]+=eps;hi=env.production(q)[0]
            q[j]-=2*eps;lo=env.production(q)[0]
            numerical=(hi-lo)/(2*eps)
            max_derivative_error=max(max_derivative_error,abs(numerical/w[j]-1))
        for attr,analytic in [("capital",rk),("ai_capital",ra)]:
            value=getattr(env,attr);eps=max(1.,value)*1e-5
            if value<=eps:continue
            setattr(env,attr,value+eps);hi=env.production(labor)[0]
            setattr(env,attr,value-eps);lo=env.production(labor)[0]
            setattr(env,attr,value)
            max_derivative_error=max(max_derivative_error,abs((hi-lo)/(2*eps)/analytic-1))
        assert factor_error<1e-10 and max_derivative_error<1e-6
        # Interior and boundary hiring conditions at the floor, independently
        # evaluated using the profit from hiring one additional effective hour.
        effective=env.households.e.ravel()*env.skill_multiplier
        floors=.8*env.reference_wages*env.market.Zt.item()/env.reference_productivity
        for group in (0,1):
            idx,hrs=env._plans(1.,group,0.,effective)
            supply=np.dot(effective[idx],hrs)*env.households.h_max
            if 1e-5<labor[group]<supply-1e-5:
                assert abs(w[group]/floors[group]-1)<1e-6
            elif labor[group]<=1e-5:
                assert w[group]<=floors[group]*(1+1e-6)
            else: assert w[group]>=floors[group]*(1-1e-6)
        records.append(dict(ai_share_of_fixed_capital_budget=share,
            requested_hours=float(wanted.sum()),hired_hours=float(hours.sum()),
            unfilled_hours_share=float(1-hours.sum()/wanted.sum()),
            wages=w.tolist(),wage_floor=floors.tolist(),gdp=y,
            constant_capital_budget=env.capital+env.ai_capital,
            factor_income_relative_error=factor_error,max_numerical_derivative_error=max_derivative_error))
    env.capital,env.ai_capital=original_k,original_a
    return records


def main():
    if OUT.exists(): raise RuntimeError("Do not overwrite diagnostic evidence")
    pilot=read(HERE/"native_pilot_results/design.json")
    verify_sources(pilot)
    manifest=dict(description="Mechanism diagnosis; no model scores or provider calls used for design",
        seeds=[211,212],horizons=[18,60],cases=pilot["cases"],
        variants={k:dict(v,policy=asdict(v["policy"])) for k,v in VARIANTS.items()},
        static_ai_capital_shares=[0,.05,.10,.20,.40,.60,.80],
        no_pilot_parameter_changes=True,model_api_calls=0,
        diagnostic_source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        frozen_pilot_design_sha256=hashlib.sha256((HERE/"native_pilot_results/design.json").read_bytes()).hexdigest())
    write(OUT/"design.json",manifest)
    summary=[]
    for case in pilot["cases"]:
        for name,v in VARIANTS.items():
            env=build(case["seed"],case["scenario"],horizon=60)
            env.parameters=replace(env.parameters,ai_depreciation=v["delta"])
            diagnostics=instrument(env,v["floor"])
            for _ in range(60): env.step(v["policy"])
            if name=="original":
                old=read(HERE/"native_pilot_results/controls"/case["id"]/"keep_original.json")
                assert env.history[:18]==old["rows"],"Instrumentation changed the old experiment"
            item=dict(case=case["id"],variant=name,summary18=summarize(env.history,diagnostics,18),
                      summary60=summarize(env.history,diagnostics,60))
            write(OUT/"trajectories"/case["id"]/(name+".json"),dict(item,rows=env.history,diagnostics=diagnostics))
            summary.append(item)
        write(OUT/"static"/(case["id"]+".json"),static_checks(case))
        print(json.dumps(dict(completed_case=case["id"])),flush=True)
    verify_sources(pilot)
    write(OUT/"summary.json",dict(trajectories=summary,dynamic_runs=42,periods=2520,
        static_states=42,pilot_sources_unchanged=True,original_first18_exact_replay=True))


if __name__=="__main__": main()
