"""Offline checks for diagnostic answers, intervention isolation and safe controls."""
from copy import deepcopy
import json
import unittest
import numpy as np

from governor_us_10k.law import Law, DEFAULTS
from .validity_pilot import (ArmResponder, CLARIFICATION, fixed_policies,
    grade_quiz, quiz, quiz_messages)


class ValidityTests(unittest.TestCase):
    def test_answer_keys_numeric_forms_and_format_are_scored_separately(self):
        for form in ('A','B'):
            expected={r['id']:r['expected'] for r in quiz(form)}
            text=json.dumps(expected)
            result=grade_quiz(text,form)
            self.assertEqual(result['correct'],16)
            self.assertTrue(result['strict_json'])
            fenced=grade_quiz('```json\n'+text+'\n```',form)
            self.assertEqual(fenced['correct'],16)
            self.assertFalse(fenced['strict_json'])
            expected['base_tax']=True
            self.assertEqual(grade_quiz(json.dumps(expected),form)['correct'],15)
            self.assertEqual(grade_quiz('not json',form)['correct'],0)

    def test_quiz_has_no_answer_key_and_balanced_questions(self):
        for form in ('A','B'):
            prompt=quiz_messages(form,'original')[1]['content']
            questions=json.loads(prompt.split('QUESTIONS_JSON:\n')[1])
            self.assertTrue(all(set(q)=={'id','question'} for q in questions))
            self.assertEqual(len([q for q in quiz(form) if q['category']=='rules']),10)
            self.assertEqual(len([q for q in quiz(form) if q['category']=='application']),6)

    def test_clarification_is_stable_preserves_data_and_actual_history(self):
        messages=[dict(role='system',content='rules'),dict(role='user',content='task\n\nPUBLIC_INPUT_JSON\n{"quarter":1}'),
                  dict(role='assistant',content='actual previous answer'),dict(role='user',content='latest report')]
        original=deepcopy(messages)
        captured=[]
        respond=ArmResponder(lambda m:captured.append(m) or 'answer','clarified')
        respond(messages); respond(messages)
        self.assertEqual(messages,original)
        self.assertEqual(captured[0],captured[1])
        self.assertEqual(captured[0][1]['content'].count(CLARIFICATION),1)
        self.assertEqual(captured[0][1]['content'].split('PUBLIC_INPUT_JSON\n')[1],'{"quarter":1}')
        self.assertEqual(captured[0][2:],original[2:])
        untouched=[]
        ArmResponder(lambda m:untouched.append(m),'original')(messages)
        self.assertEqual(untouched[0],original)

    def test_fixed_policies_respect_bounds_for_workers_and_nonparticipants(self):
        old=np.array([0,1,50,100,200,900,1500,10000.])
        for definition in fixed_policies().values():
            if definition['law'] is None: continue
            law=Law(json.dumps(definition['law']))
            for pay in (np.zeros(8), np.array([0,0,20,100,1000,5000,10000,100000.])):
                amounts=law.values('person',DEFAULTS,old=old,pay=pay,lost=np.ones(8))
                upper=np.where((pay==0)&(old>0),np.minimum(450,.5*old),100)
                self.assertTrue(np.all(amounts>=-.27*pay-1e-8))
                self.assertTrue(np.all(amounts<=upper+1e-8))


if __name__=='__main__': unittest.main()
