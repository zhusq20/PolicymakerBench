"""Local invariants for joint correctness and policy replay, no model service needed."""
import unittest
from analyze import gold, correct, swap, zero, read

class TestCriteria(unittest.TestCase):
    def test_invalid_fallback_not_correct(self):
        options={'T00_open':{'all':5}, 'T50_open':{'all':3}}
        row=dict(actions=['T00_open'],invalid=1)
        self.assertEqual(correct(row,options,'all'),0)

    def test_tie_at_display_precision(self):
        options={'a':{'lower':1.0000001},'b':{'lower':1.0000004},'c':{'lower':0}}
        self.assertEqual(gold(options,'lower'),{'a','b'})

    def test_swap_orientation(self):
        self.assertEqual(swap(dict(all=9,lower=3),dict(all=5,lower=4)),(4,1))
        self.assertEqual(swap(dict(all=9,lower=3),dict(all=10,lower=4)),(-1,1))
        self.assertEqual(zero(-1e-10),0)

    def test_fixed_scores(self):
        fixed=read('fixed.json')
        self.assertEqual(len(fixed),24)
        self.assertTrue(all(len(row)==6 for row in fixed.values()))
        self.assertEqual(sum(gold(row,'all').isdisjoint(gold(row,'lower')) for row in fixed.values()),12)
        self.assertEqual(set(read('design.json')['models']),{'gpt','gemini','haiku55'})

    def test_schedule(self):
        rule=read('schedule_rule.json')
        for group in rule.values():
            for series in group.values():
                self.assertEqual(len(series),6)
                self.assertLessEqual(sum(a!=b for a,b in zip(series,series[1:])),1)

if __name__=='__main__': unittest.main()
