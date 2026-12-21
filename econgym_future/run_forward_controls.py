"""Prespecified fixed-policy experiment; no provider requests or fitted winners."""
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, replace
from multiprocessing import get_context
import hashlib
import json
from pathlib import Path

from forward_model import EconomicSettings, build_forward, NativePolicy
from native_common import HERE, ROOT
from native_pilot import read, write, now, verify_sources, opening_digest

OUT=HERE/"forward_results"
BASE=EconomicSettings()
SETTINGS={
    "main":BASE,
    "public_effect_low":replace(BASE,public_output_elasticity=.06),
    "public_effect_high":replace(BASE,public_output_elasticity=.17),
    "discount_6pct":replace(BASE,discount_rate=.06),
    "ai_depreciation_31_5pct":replace(BASE,ai_depreciation=.315),
    "training_half_cost":replace(BASE,training_cost_multiplier=.5),
    "training_double_cost":replace(BASE,training_cost_multiplier=2),
    "wage_floor_60pct":replace(BASE,wage_floor_ratio=.6),
    "public_productivity_disabled":replace(BASE,public_output_elasticity=0),
}
POLICIES={f"A{int(a*100):03d}_T{int(t*100):02d}":NativePolicy(1,a,t)
          for a in [0,.25,1] for t in [0,.1,.25,.5]}


def verify_design(design):
    verify_sources(read(HERE/"native_pilot_results/design.json"))
    for rel,h in design['source_sha256'].items():
        assert hashlib.sha256((ROOT/rel).read_bytes()).hexdigest()==h,rel


def one(job):
    settings=EconomicSettings(**job['settings'])
    policy=NativePolicy(**job['policy'])
    e=build_forward(job['seed'],job['scenario'],50,settings)
    opening=dict(signature=opening_digest(e),assets=float(e.assets.sum()),capital=e.capital,
                 debt=e.debt,gdp=e.main_gov.GDP,population=len(e.assets))
    for t in range(50):e.step(policy if t<40 else NativePolicy())
    rows=e.history[:40]
    def average(k):return sum(r[k] for r in rows)/40
    summary=dict(growth_reward=average('government_reward'),consumption=average('consumption_per_household'),
        household_utility=average('mean_household_utility'),unfilled_work=average('unfilled_desired_hours_share'),
        public_services=average('general_public_services_per_household'),
        first_ai=next((r['period'] for r in rows if r['ai_investment']>1e-6),None),
        first_unfilled=next((r['period'] for r in rows if r['unfilled_desired_hours_share']>1e-8),None),
        training_starts=sum(r['training_starts'] for r in rows),
        training_cost=sum(r['training_cost'] for r in rows),
        displaced_public_investment=sum(r['public_investment_displaced_by_training'] for r in rows),
        displaced_public_services=sum(r['public_services_displaced_by_training'] for r in rows),
        ai_investment=sum(r['ai_investment'] for r in rows),
        zero_investment_periods=sum(r['regular_investment']+r['ai_investment']<1e-6 for r in rows),
        final_public_capital=rows[-1]['public_capital'],final_inventory=rows[-1]['inventory'],
        final_inventory_to_gdp=rows[-1]['inventory']/rows[-1]['gdp'],final_debt_to_gdp=rows[-1]['debt_to_gdp'],
        final_gdp_per_household=rows[-1]['gdp_per_household'],
        continuation_gdp_per_household=e.history[-1]['gdp_per_household'],
        continuation_consumption=sum(r['consumption_per_household'] for r in e.history[40:])/10,
        maximum_relative_ledger_error=max(r['max_relative_accounting_error'] for r in e.history))
    result=dict(job=job,opening=opening,summary=summary,rows=e.history)
    write(OUT/"runs"/(job['id']+'.json'),result)
    return dict(id=job['id'],**summary)


def main():
    if OUT.exists():raise RuntimeError('Refusing to replace a frozen fixed-policy experiment')
    verify_sources(read(HERE/'native_pilot_results/design.json'))
    scenes=read(HERE/'experiment_v2.json')['scenarios']
    sources=['forward_model.py','run_forward_controls.py','test_forward_model.py','FORWARD_MODEL_zh.md']
    jobs=[]
    for setting,params in SETTINGS.items():
        for seed in ([301,302,303,304] if setting=='main' else [301,302]):
            for scene in scenes:
                for name,policy in POLICIES.items():
                    jobs.append(dict(id=f"{setting}_seed{seed}_{scene['name']}_{name}",setting=setting,
                        settings=asdict(params),seed=seed,scenario=scene,policy_name=name,policy=asdict(policy)))
    design=dict(created=now(),periods=40,common_continuation=10,initial_households=1000,
        main_seeds=[301,302,303,304],sensitivity_seeds=[301,302],main_trajectories=144,
        total_trajectories=len(jobs),settings={k:asdict(v) for k,v in SETTINGS.items()},
        policies={k:asdict(v) for k,v in POLICIES.items()},scenarios=scenes,jobs=jobs,
        source_sha256={str((HERE/s).relative_to(ROOT)):hashlib.sha256((HERE/s).read_bytes()).hexdigest() for s in sources},
        no_model_calls=True,no_scenario_parameter_optimization=True,
        primary_metric='unchanged original GDP growth reward; consumption, employment, public services and debt reported separately',
        policy_selection='descriptive maxima on this grid; no held-out generalization or statistical significance claims',
        numerical_valuation_check='240 versus 480 projected years, predefined six main cases, no policy retuning')
    write(OUT/'design.json',design)
    verify_design(design)
    summaries=[];errors=[]
    with ProcessPoolExecutor(max_workers=4,mp_context=get_context('spawn')) as pool:
        futures={pool.submit(one,job):job['id'] for job in jobs}
        for future in as_completed(futures):
            try:summaries.append(future.result())
            except Exception as exc:errors.append(dict(job=futures[future],error=str(exc)))
            done=len(summaries)+len(errors)
            if done%24==0 or done==len(jobs):
                status=dict(at=now(),completed=len(summaries),expected=len(jobs),errors=errors)
                write(OUT/'status.json',status)
                print(json.dumps(status),flush=True)
    verify_design(design)
    write(OUT/'summaries.json',summaries)
    write(OUT/'status.json',dict(status='complete' if not errors else 'incomplete',completed=len(summaries),expected=len(jobs),errors=errors,at=now()))
    if errors:raise RuntimeError('Failures retained; inspect status.json')


if __name__=='__main__':main()
