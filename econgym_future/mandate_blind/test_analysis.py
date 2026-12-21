"""Regression checks in memory with constructed answers only."""
import unittest
from unittest.mock import patch
import scoring as s
from scoring import D,load
from diagnostics import counts
class Tests(unittest.TestCase):
    def test_every_state(self):
        data=load('full/states.json')
        samples=[]
        for x in data:
            samples.append(dict(x,repeat=x['original'],forward='original',reverse='original',choose='original'))
        for x in samples:x['kind']=s.classify(x)
        summary=s.summarize(samples)
        self.assertEqual(summary['eligible'],428)
        self.assertAlmostEqual(summary['shares']['forecast'],summary['coverage'])
        self.assertEqual(summary['counts']['invalid_original'],3)
        self.assertAlmostEqual(sum(summary['shares'].values()),1)
        self.assertEqual(summary['counts']['unprobed'],0)
        self.assertTrue(s.intervals(samples)['forecast'][0]>.9)
    def test_unstable(self):
        x=dict(probe=True,valid=True,loss=2,original='a',repeat='b',forward='other',reverse='original',choose='original')
        self.assertEqual(s.classify(x),'unstable_choice')
        self.assertEqual(s.classify(x,False),'unstable_forecast')
        self.assertEqual(s.classify(x,False,False),'decision')
        self.assertEqual(s.classify(dict(x,forward=None)),'invalid_new')
    def test_tie_and_skip(self):
        x=dict(probe=True,valid=True,loss=2,original='a',repeat='a',forward='tie',reverse='tie',choose='original')
        self.assertEqual(s.classify(x),'unstable_forecast')
        self.assertEqual(s.classify(dict(x,probe=False)),'unprobed')
        self.assertEqual(s.classify(dict(x,loss=.1)),'small')
if __name__=='__main__':unittest.main()
