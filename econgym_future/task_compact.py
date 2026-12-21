"""Deterministic public-history summaries and current-information rule controls."""
from dataclasses import asdict
import json
import math
from task_model_protocol import TASK,PUBLIC_FIELDS,parse_policy
from task_capital import TaskPolicy

VALUE_FIELDS=[k for k in PUBLIC_FIELDS if k not in ['period','coverage','equipment_cost']]
HISTORY_COLUMNS=['from','to','executed_tax','executed_investment_cap','accepted',
    'coverage_first','coverage_last','equipment_cost_first','equipment_cost_last',
    'employment_mean','employment_min','employment_last','consumption_mean',
    'bottom_half_consumption_mean','bottom_half_consumption_min','income_gini_mean',
    'effective_wage_mean','labor_income_share_mean','investment_sum','tax_sum','dividends_sum']
ADAPTIVE_CONTROLLERS=['ownership_rule','income_employment_guard']


def round_public(value):
    if isinstance(value,dict):return {k:round_public(v) for k,v in value.items()}
    if isinstance(value,list):return [round_public(v) for v in value]
    if type(value) is float:
        if not math.isfinite(value):raise ValueError('Nonfinite public value')
        return float(format(value,'.6g'))
    return value


def decode_history(messages):
    if len(messages)%2 or len(messages)<2:raise ValueError('Expected complete decision request')
    opening=json.loads(messages[1]['content'].split('\n\nCURRENT_OBSERVATION\n',1)[1])
    current=opening;blocks=[];feedback=dict(accepted=None,error=None)
    for i in range(3,len(messages),2):
        state=json.loads(messages[i]['content']);rows=state['realized_periods']
        if [r['period'] for r in rows]!=list(range(len(blocks)*10+1,len(blocks)*10+11)):
            raise ValueError('Nonconsecutive public history')
        blocks.append(dict(rows=rows,policy=state['executed_policy'],accepted=state['previous_submission_accepted']))
        current=state['current_observation']
        feedback=dict(accepted=state['previous_submission_accepted'],error=state['validation_error'])
    if current['decision_for_periods']!=[len(blocks)*10+1,len(blocks)*10+10]:
        raise ValueError('Observation/history time mismatch')
    return current,blocks,feedback


def compact_packet(messages):
    current,blocks,feedback=decode_history(messages)
    history=[]
    for block in blocks:
        rows=block['rows'];policy=block['policy']
        def avg(key):return sum(r[key] for r in rows)/len(rows)
        history.append([rows[0]['period'],rows[-1]['period'],policy['ai_income_tax'],policy['investment_limit_to_output'],block['accepted'],
            rows[0]['coverage'],rows[-1]['coverage'],rows[0]['equipment_cost'],rows[-1]['equipment_cost'],
            avg('employment_fte_share'),min(r['employment_fte_share'] for r in rows),rows[-1]['employment_fte_share'],
            avg('consumption_per_household'),avg('bottom_half_mean_consumption'),min(r['bottom_half_mean_consumption'] for r in rows),
            avg('disposable_income_gini'),avg('wage_per_effective_worker'),avg('labor_income_share'),
            sum(r['investment'] for r in rows),sum(r['ai_income_tax'] for r in rows),sum(r['dividend'] for r in rows)])
    owner=current['capital_ownership'];policy=current['previous_policy']
    latest=blocks[-1]['rows'][-1] if blocks else None
    result=dict(decision_for_periods=current['decision_for_periods'],
        population=[current['population'],current['working_age_households'],current['initial_effective_labor'],current['initial_output']],
        now=[current['currently_feasible_task_share'],current['current_equipment_purchase_cost'],
            current['installed_capacity_before_current_production'],current['installed_book_before_current_production']],
        construction=[[x['periods_until_available'],x['capacity'],x['historical_cost']] for x in current['paid_construction']],
        ownership=[owner['regime'],owner['gini'],owner['top_tenth_share']],
        previous_policy=[policy['ai_income_tax'],policy['investment_limit_to_output']],
        initial_no_ai_values=[current['initial_no_ai_reference'][k] for k in VALUE_FIELDS],
        latest=None if latest is None else [latest['period'],latest['coverage'],latest['equipment_cost']]+[latest[k] for k in VALUE_FIELDS],
        history=history,feedback=feedback)
    return round_public(result)


def compact_prompt():
    # All objectives, mechanisms, policy choices and fallback text stay verbatim.
    task=TASK.read_text();prefix,reading=task.split('## Reading observations\n',1)
    definitions=reading[reading.index('Employment is'):]
    layout=('## Reading observations\n\n'
        'Each request contains the current state and a deterministic summary of all completed ten-period blocks, not a raw transcript. '
        'Values are rounded to six significant digits. Within-block trajectories are not preserved exactly; minima retain employment and bottom-half consumption troughs. '
        'No future data or alternative-policy result is included. Executed policies, not rejected submissions, determine the economy. '
        'The latest completed-period row is retained. Current installed stocks include already paid equipment due before current production. '
        'This is not a forecast under your next policy. Array definitions:\n'
        'population=[households,working_age_households,initial_effective_labor,initial_output]; '
        'now=[currently_feasible_share,equipment_purchase_cost,installed_AI_capacity,installed_AI_book_cost]; '
        'construction rows=[periods_until_available,capacity,historical_cost]; '
        'ownership=[regime,gini,top_tenth_share]; previous_policy=[AI_income_tax,investment_cap]; '
        'initial_no_ai_values uses value_columns; latest=[completed_period,coverage,equipment_cost,...value_columns]. '
        'history rows use history_columns. feedback reports acceptance of your latest submission.\n'
        +json.dumps(dict(value_columns=VALUE_FIELDS,history_columns=HISTORY_COLUMNS),separators=(',',':'))+'\n\n')
    return prefix+layout+definitions


def compact_messages(messages):
    return [dict(messages[0]),dict(role='user',content=compact_prompt()+'\n\nCURRENT_STATE_AND_HISTORY_SUMMARY\n'
        +json.dumps(compact_packet(messages),separators=(',',':'),ensure_ascii=False))]


def adaptive_policy(packet,controller):
    """Rules consume exactly the public compact packet; no environment access."""
    if controller not in ADAPTIVE_CONTROLLERS:raise ValueError('Unknown rule')
    tax=.5 if packet['ownership'][0]=='concentrated' else 0.
    if controller=='ownership_rule':return TaskPolicy(tax,None)
    cap=packet['previous_policy'][1]
    if packet['history']:
        last=dict(zip(HISTORY_COLUMNS,packet['history'][-1]))
        base=packet['initial_no_ai_values'][VALUE_FIELDS.index('bottom_half_mean_consumption')]
        employment=last['employment_mean'];bottom=last['bottom_half_consumption_mean']
        if employment<.90 or bottom<.95*base:cap=.1
        elif employment>=.95 and bottom>=base:cap=None
    return TaskPolicy(tax,cap)


def rule_responder(controller):
    return lambda messages:json.dumps(asdict(adaptive_policy(compact_packet(messages),controller)))
