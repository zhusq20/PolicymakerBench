"""Offline tests of additive attribution and non-repairing format diagnostics."""
import unittest
import numpy as np
from governor_us_10k.comparison.welfare_review import shapley,PARTS,clean_fence,metrics
from governor_us_10k.protocol import decode
from governor_us_10k.scenarios import scenario,initial
from governor_us_10k.office import initial_publication
from governor_us_10k.engine import quarter
from governor_us_10k.law import Law,CARETAKER

class DecompositionTests(unittest.TestCase):
    def test_negative_and_positive_components_sum_to_original_ce(self):
        delta=[-.08,.20,.003,-.001,.004]
        result=shapley(delta)
        self.assertAlmostEqual(sum(result.values()),100*np.expm1(sum(delta)),places=11)
        self.assertEqual(shapley([0]*5),dict.fromkeys(PARTS,0))
        order=[3,0,4,1,2]
        shuffled=list(shapley([delta[i] for i in order]).values())
        for j,i in enumerate(order):self.assertAlmostEqual(shuffled[j],list(result.values())[i],places=11)

    def test_less_total_consumption_can_raise_equal_weight_log_welfare(self):
        before=np.array([100.,900.]);after=np.array([200.,700.])
        level=np.log(after.mean()/before.mean())
        distribution=(np.log(after).mean()-np.log(after.mean()))-(np.log(before).mean()-np.log(before.mean()))
        delta=np.log(after).mean()-np.log(before).mean()
        self.assertLess(level,0);self.assertGreater(delta,0)
        self.assertAlmostEqual(level+distribution,delta)
        self.assertAlmostEqual(sum(shapley([level,distribution,0,0,0]).values()),100*np.expm1(delta))

    def test_individual_reconstruction_detects_corrupted_utility(self):
        case=scenario(6581100,'limited')
        row,ledger=quarter(case,initial(case),Law(CARETAKER),initial_publication(case),1)
        result=metrics(case,row,ledger)
        self.assertAlmostEqual(sum(result['components'].values()),row['utility'])
        ledger['utility'][0]+=.001
        with self.assertRaises(AssertionError):metrics(case,row,ledger)

    def test_fence_cleanup_does_not_complete_missing_law_fields(self):
        text='```json\n{"law":null,"note":"keep"}\n```'
        self.assertIsNone(decode(clean_fence(text)))
        partial='{"law":{"person":"100"},"note":"incomplete"}'
        self.assertEqual(clean_fence(partial),partial)
        self.assertEqual(clean_fence('bad ```json trailing'),'bad ```json trailing')

if __name__=='__main__':unittest.main()
