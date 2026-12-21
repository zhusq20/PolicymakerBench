"""Regression: valid boundary policy must audit, extra unauthorized cents must fail."""
from copy import deepcopy
import unittest
import numpy as np
from governor_us_10k.scenarios import scenario,initial
from governor_us_10k.office import initial_publication
from governor_us_10k.engine import quarter
from governor_us_10k.law import Law,policy
from governor_us_10k.comparison.repair_rounding import candidate

class RoundingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        namespace={};exec(compile(candidate(),'audit_rounding_candidate','exec'),namespace)
        cls.corrected=staticmethod(namespace['audit'])

    def fixture(self):
        case=scenario(6581100,'limited')
        row,ledger=quarter(case,initial(case),Law(policy(person='-0.27*pay').source),initial_publication(case),1)
        return case,row,ledger

    def test_legal_boundary_with_three_roundings_passes(self):
        case,row,x=self.fixture()
        gap=x['wage_tax']+np.maximum(0,-x['transfer'])-.37*x['payroll_household']
        self.assertGreater(gap.max(),1)
        self.assertLess(gap.max(),1.1350001)
        self.assertEqual(self.corrected(case,row,x)['cash_residual_cents'],0)

    def test_audit_still_rejects_one_cent_above_legal_component(self):
        case,row,x=self.fixture()
        i=int(np.flatnonzero(x['payroll_household']>0)[0])
        # Keep cash and budget identities consistent so the statutory check,
        # not a broken cash identity, must catch the unauthorized extra cent.
        x['transfer'][i]-=1;x['closing']['households']['cash'][i]-=1
        row['budget']['revenue']+=1;row['budget']['closing_debt']-=1
        with self.assertRaisesRegex(ArithmeticError,'combined wage tax cap'):
            self.corrected(case,row,x)

if __name__=='__main__':unittest.main()
