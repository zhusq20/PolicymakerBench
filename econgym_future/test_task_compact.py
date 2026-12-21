import copy
from dataclasses import asdict
import json
import unittest
from task_model_protocol import experiment,TASK
from task_compact import (compact_packet,compact_messages,compact_prompt,decode_history,round_public,
    HISTORY_COLUMNS,VALUE_FIELDS,adaptive_policy,rule_responder)
from task_capital import TaskFuture,TaskPolicy
from compact_client import CompactJournal,MODELS
from unittest.mock import patch
from pathlib import Path
import tempfile

CASE=dict(id='fixture',seed=991,future=asdict(TaskFuture('hidden_future_name',1.,2.,'concentrated')))


class CompactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.messages=[]
        def respond(messages):
            cls.messages.append(copy.deepcopy(messages));return json.dumps(asdict(TaskPolicy(.25,None)))
        cls.full=experiment(CASE,'fixture',respond)

    def test_rules_and_objective_are_verbatim(self):
        self.assertEqual(TASK.read_text().split('## Reading observations')[0],compact_prompt().split('## Reading observations')[0])
        self.assertEqual(TASK.read_text().split('Employment is',1)[1],compact_prompt().split('Employment is',1)[1])

    def test_public_state_and_latest_retained(self):
        for source in self.messages:
            current,blocks,feedback=decode_history(source);p=compact_packet(source)
            self.assertEqual(p['population'],round_public([current['population'],current['working_age_households'],current['initial_effective_labor'],current['initial_output']]))
            self.assertEqual(p['now'],round_public([current['currently_feasible_task_share'],current['current_equipment_purchase_cost'],current['installed_capacity_before_current_production'],current['installed_book_before_current_production']]))
            self.assertEqual(p['initial_no_ai_values'],round_public([current['initial_no_ai_reference'][k] for k in VALUE_FIELDS]))
            self.assertEqual(p['feedback'],feedback)
            self.assertEqual(p['decision_for_periods'],[10*len(blocks)+1,10*len(blocks)+10])
            if blocks:
                row=blocks[-1]['rows'][-1]
                self.assertEqual(p['latest'],round_public([row['period'],row['coverage'],row['equipment_cost']]+[row[k] for k in VALUE_FIELDS]))

    def test_aggregates_and_hidden_trough(self):
        source=copy.deepcopy(self.messages[1]);state=json.loads(source[-1]['content'])
        state['realized_periods'][4]['employment_fte_share']=.11
        state['realized_periods'][4]['bottom_half_mean_consumption']=.001
        source[-1]['content']=json.dumps(state)
        h=dict(zip(HISTORY_COLUMNS,compact_packet(source)['history'][0]));rows=state['realized_periods']
        self.assertEqual(h['employment_min'],.11);self.assertEqual(h['bottom_half_consumption_min'],.001)
        for column,key in [('employment_mean','employment_fte_share'),('consumption_mean','consumption_per_household'),('bottom_half_consumption_mean','bottom_half_mean_consumption')]:
            self.assertEqual(h[column],round_public(sum(r[key] for r in rows)/10))
        self.assertEqual(h['investment_sum'],round_public(sum(r['investment'] for r in rows)))
        self.assertEqual(h['executed_tax'],.25)

    def test_no_future_or_invented_observation(self):
        for source in self.messages:
            p=compact_packet(source);text=json.dumps(p)
            for forbidden in ['coverage_speed','final_equipment_cost','hidden_future_name','case_id','seed']:
                self.assertNotIn(forbidden,text)
            for h in p['history']:self.assertLess(h[1],p['decision_for_periods'][0])
        broken=copy.deepcopy(self.messages[1]);value=json.loads(broken[-1]['content']);value['realized_periods'][0]['period']=999
        broken[-1]['content']=json.dumps(value)
        with self.assertRaises(ValueError):compact_packet(broken)

    def test_identical_actions_produce_identical_economy(self):
        def respond(source):
            out=compact_messages(source);self.assertEqual(len(out),2)
            return json.dumps(asdict(TaskPolicy(.25,None)))
        self.assertEqual(self.full,experiment(CASE,'fixture',respond))

    def test_rejection_feedback_and_policy_history(self):
        source=copy.deepcopy(self.messages[1]);value=json.loads(source[-1]['content'])
        value['previous_submission_accepted']=False;value['validation_error']='fixture invalid JSON'
        source[-1]['content']=json.dumps(value)
        p=compact_packet(source)
        self.assertFalse(p['feedback']['accepted']);self.assertFalse(p['history'][0][4])
        self.assertEqual(p['previous_policy'],[.25,None])

    def test_adaptive_rules_and_hysteresis(self):
        p=compact_packet(self.messages[1]);column={k:i for i,k in enumerate(HISTORY_COLUMNS)}
        base=p['initial_no_ai_values'][VALUE_FIELDS.index('bottom_half_mean_consumption')]
        self.assertEqual(adaptive_policy(p,'ownership_rule'),TaskPolicy(.5,None))
        p['ownership'][0]='broad';self.assertEqual(adaptive_policy(p,'ownership_rule'),TaskPolicy(0,None))
        p['history'][-1][column['employment_mean']]=.89
        self.assertEqual(adaptive_policy(p,'income_employment_guard'),TaskPolicy(0,.1))
        p['previous_policy']=[0,.1];p['history'][-1][column['employment_mean']]=.93
        p['history'][-1][column['bottom_half_consumption_mean']]=1.1*base
        self.assertEqual(adaptive_policy(p,'income_employment_guard').investment_limit_to_output,.1)
        p['history'][-1][column['employment_mean']]=.96
        self.assertIsNone(adaptive_policy(p,'income_employment_guard').investment_limit_to_output)
        p['history'][-1][column['bottom_half_consumption_mean']]=.94*base
        self.assertEqual(adaptive_policy(p,'income_employment_guard').investment_limit_to_output,.1)

    def test_rules_exactly_replay(self):
        for controller in ['ownership_rule','income_employment_guard']:
            self.assertEqual(experiment(CASE,controller,rule_responder(controller)),experiment(CASE,controller,rule_responder(controller)))

    def test_model_journal_config_and_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            for model,config in MODELS.items():
                def fake(cfg,body,session):
                    self.assertEqual(cfg,config)
                    if config['provider']=='antigravity':
                        self.assertEqual(body['generationConfig']['maxOutputTokens'],4096)
                        self.assertEqual(body['generationConfig']['thinkingConfig']['thinkingLevel'],'MEDIUM')
                    else:self.assertEqual(body['model'],config['model'])
                    return dict(served=config['model'],output='{"ai_income_tax":0,"investment_limit_to_output":null}',finish='completed')
                with patch('task_budget_client.native_send',side_effect=fake) as sender:
                    out=CompactJournal(Path(folder)/model,model)(compact_messages(self.messages[0]))
                    self.assertEqual(sender.call_count,1)
                with patch('task_budget_client.native_send',side_effect=AssertionError('no request')):
                    self.assertEqual(CompactJournal(Path(folder)/model,model,replay=True)(compact_messages(self.messages[0])),out)


if __name__=='__main__':unittest.main(verbosity=2)
