import copy
from dataclasses import asdict
import json
import unittest
from task_capital import TaskEconomy,TaskFuture,TaskPolicy,TaskParameters,population
from task_model_protocol import parse_policy,observed,experiment,POLICIES


CASE=dict(id='test',seed=991,future=asdict(TaskFuture('test',1.,2.,'concentrated')))


class ProtocolTests(unittest.TestCase):
    def test_exact_action_set_and_rejection(self):
        for p in POLICIES.values():self.assertEqual(parse_policy(json.dumps(asdict(p)))[0],p)
        for text in ['{}','[]','{"ai_income_tax":true,"investment_limit_to_output":null}',
            '{"ai_income_tax":NaN,"investment_limit_to_output":null}',
            '{"ai_income_tax":0.3,"investment_limit_to_output":null}',
            '{"ai_income_tax":0,"investment_limit_to_output":false}',
            '{"ai_income_tax":0,"ai_income_tax":0.5,"investment_limit_to_output":null}',
            '{"ai_income_tax":0,"investment_limit_to_output":0.2}',
            '{"ai_income_tax":0,"investment_limit_to_output":null,"note":"x"}']:
            with self.assertRaises(ValueError,msg=text):parse_policy(text)
        self.assertFalse(parse_policy('```json\n{"ai_income_tax":0,"investment_limit_to_output":null}\n```')[1])

    def test_unobserved_future_does_not_change_opening(self):
        people=population(991);states=[]
        for speed,cost in [(1.,2.),(.5,6.)]:
            e=TaskEconomy(991,TaskFuture('secret_'+str(speed),speed,cost,'concentrated'),people=people)
            states.append(observed(e,TaskPolicy(),{}))
        self.assertEqual(*states)
        text=json.dumps(states)
        for hidden in ['coverage_speed','final_equipment_cost','secret_','rollout_periods','seed','case_id']:
            self.assertNotIn(hidden,text)

    def test_adapter_matches_direct_frozen_environment(self):
        result=experiment(CASE,'T25_limit10')
        e=TaskEconomy(991,TaskFuture(**CASE['future']))
        rows=[e.step(POLICIES['T25_limit10']) for _ in range(60)]
        self.assertEqual(rows,result['rows'])

    def test_invalid_keeps_previous_policy_and_replay(self):
        answers=[json.dumps(asdict(TaskPolicy(.25,.1))),'invalid']+[json.dumps(asdict(TaskPolicy()))]*4
        traces=[]
        for _ in range(2):
            remaining=iter(answers);traces.append(experiment(CASE,'fixture',lambda messages:next(remaining)))
        self.assertEqual(*traces)
        r=traces[0];self.assertEqual(r['invalid_decisions'],1)
        self.assertEqual(r['decisions'][0]['active_policy'],r['decisions'][1]['active_policy'])
        for row in r['rows'][:20]:self.assertEqual(row['policy'],asdict(TaskPolicy(.25,.1)))

    def test_messages_only_contain_completed_periods(self):
        requests=[]
        def answer(messages):
            requests.append(copy.deepcopy(messages))
            return json.dumps(asdict(TaskPolicy()))
        result=experiment(CASE,'fixture',answer)
        self.assertEqual(len(requests),6)
        for i,messages in enumerate(requests[1:],1):
            state=json.loads(messages[-1]['content'])
            self.assertEqual([r['period'] for r in state['realized_periods']],list(range(10*i-9,10*i+1)))
            self.assertEqual(state['current_observation']['decision_for_periods'],[10*i+1,10*i+10])
            self.assertNotIn('future',state)
        self.assertEqual(result['rows'],experiment(CASE,'T00_open')['rows'])


if __name__=='__main__':unittest.main(verbosity=2)
