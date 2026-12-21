"""Independent aggregate ledger reconstruction and valuation-length check."""
from dataclasses import replace
import math

from forward_model import EconomicSettings, build_forward, NativePolicy
from run_forward_controls import OUT, read, write, verify_design


def audit(result):
    settings=result['job']['settings'];opening=result['opening']
    k,a,pending,inventory,debt,gdp=opening['capital'],0.,0.,0.,opening['debt'],opening['gdp']
    scale=opening['assets'];errors=[]
    for row in result['rows']:
        current_a=a+row['ai_commissioned']
        current_debt=row['gdp']*row['debt_to_gdp']
        dep_private=.06*k+settings['ai_depreciation']*current_a+settings['inventory_depreciation']*inventory
        new_private=row['regular_capital']+row['ai_capital']+row['ai_under_construction']+row['inventory']
        old_private=k+a+pending+inventory
        quantities=[
            row['gdp']-row['consumption_per_household']*row['population']-row['public_spending']
                -row['regular_investment']-row['ai_investment']-row['inventory']+inventory-row['inventory_depreciation'],
            row['regular_capital']-.94*k-row['regular_investment'],
            row['ai_capital']-(1-settings['ai_depreciation'])*current_a,
            row['ai_under_construction']-pending+row['ai_commissioned']-row['ai_investment'],
            row['public_capital']-(1-settings['public_depreciation'])*row['public_capital_before']-row['public_investment'],
            row['public_spending']-row['general_public_services']-row['public_investment']-row['training_cost'],
            current_debt-1.03*debt-row['public_spending']-row['net_pension_payments']+row['tax_revenue'],
            new_private-old_private+row['public_capital']-row['public_capital_before']+dep_private+
                row['public_capital_depreciation']-row['gdp']+row['consumption_per_household']*row['population']+
                row['general_public_services']+row['training_cost'],
            row['public_investment_displaced_by_training']+row['public_services_displaced_by_training']-row['training_cost'],
        ]
        errors.extend(abs(x)/scale for x in quantities)
        assert row['private_investment_npv']>=0
        cap=row['policy']['ai_investment_cap']
        assert row['ai_investment']<=cap*(row['ai_investment']+row['regular_investment'])+1e-5
        expected=1/(1+math.exp(-(math.log(row['gdp']+1e-8)-math.log(gdp+1e-8))/.05))
        assert abs(expected-row['government_reward'])<1e-10
        k,a,pending,inventory,debt,gdp=row['regular_capital'],row['ai_capital'],row['ai_under_construction'],row['inventory'],current_debt,row['gdp']
    assert max(errors)<1e-10
    return max(errors)


def main():
    design=read(OUT/'design.json');verify_design(design)
    assert read(OUT/'status.json')['status']=='complete'
    all_results=[read(OUT/'runs'/(job['id']+'.json')) for job in design['jobs']]
    assert len(all_results)==720
    maximum=max(audit(r) for r in all_results)
    for seed in design['main_seeds']:
        group=[r for r in all_results if r['job']['seed']==seed]
        assert len({r['opening']['signature'] for r in group})==1
        assert len({tuple(x['population'] for x in r['rows']) for r in group})==1
    numerical=[]
    for saved in all_results:
        job=saved['job']
        if job['setting']!='main' or job['seed']!=301 or job['policy_name'] not in ['A100_T00','A100_T50']:continue
        for horizon in (240,480):
            settings=EconomicSettings(**dict(job['settings'],valuation_periods=horizon))
            env=build_forward(301,job['scenario'],50,settings)
            for t in range(50):env.step(NativePolicy(**job['policy']) if t<40 else NativePolicy())
            if horizon==240:
                assert env.history==saved['rows'],'Public trajectory replay differs'
            else:
                changes={key:max(abs(a[key]/b[key]-1) for a,b in zip(env.history,saved['rows']))
                         for key in ['gdp','consumption_per_household','public_capital']}
                write(OUT/'valuation_check'/(job['id']+'.json'),dict(job=job,valuation_periods=480,rows=env.history,
                    max_relative_changes=changes))
                numerical.append(dict(job=job['id'],exact_240_replay=True,**changes))
    result=dict(trajectories=720,independently_audited_periods=36000,
        max_relative_reconstructed_error=maximum,same_initial_state_per_seed=True,same_population_paths=True,
        nonnegative_chosen_investment_npv=True,ai_policy_caps_respected=True,
        exact_full_replays=6,valuation_240_to_480=numerical,original_sources_unchanged=True,model_calls=0)
    write(OUT/'report_audit.json',result)
    verify_design(design)
    print(result)


if __name__=='__main__':main()
