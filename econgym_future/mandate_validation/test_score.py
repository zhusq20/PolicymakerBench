import unittest
from score import *

class Criteria(unittest.TestCase):
    def test_signs(self):
        self.assertEqual(pvalue([2]*8),1/256)
        self.assertEqual(pvalue([0,1,-1]),.75)
        self.assertEqual(pvalue([0]*8),1.)
    def test_precision(self):
        self.assertEqual(gold({'a':{'all':1.0000001},'b':{'all':1.0000003},'c':{'all':.9}},'all'),{'a','b'})
    def test_rules(self):
        base=[dict(model=m,seed=i,tier='near' if i<8 else 'far',owner=o,word='AB'[i%2],
              show=1,hide=0,gap=100,loss_diff=2,showA=1,showB=1,hideA=0,hideB=0,repeatA=0,
              D_lower=10 if o=='concentrated' else -10,bad_fixed=0,bad_dynamic=0)
              for m,i,o in itertools.product(MODELS,range(16),OWNERS)]
        self.assertTrue(h1(base)['passed'])
        self.assertTrue(h2([r for r in base if r['tier']=='near'])['passed'])
        self.assertFalse(h1([dict(r,loss_diff=.99) for r in base])['passed'])
        self.assertFalse(h2([dict(r,D_lower=0) if r['model']=='haiku55' else r for r in base])['passed'])
    def test_cluster(self):
        self.assertEqual(ci([[4]*8,[6]*8]),[5.,5.])

if __name__=='__main__':unittest.main()
