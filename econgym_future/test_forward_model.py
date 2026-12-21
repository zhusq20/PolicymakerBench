import unittest
from dataclasses import replace
import numpy as np

from forward_model import build_forward, EconomicSettings, InvestmentForecast, NativePolicy
from native_common import build

SCENE=dict(name="replacement",capital_services=.1,routine_services=3,onset=4,ramp=12)


class CapitalBudgetTests(unittest.TestCase):
    def forecast(self,discount=.03,delay=2,z=2):
        return InvestmentForecast(100,0,[],0,np.array([10.,10.]),2,.5,z,2,.36,.6,.06,.15,delay,discount,240)

    def test_npv_gradient_and_global_feasible_grid(self):
        f=self.forecast()
        x=np.array([10.,20.]);value,gradient=f.value_gradient(x)
        for j in (0,1):
            up=x.copy();down=x.copy();up[j]+=.0001;down[j]-=.0001
            numeric=(f.value_gradient(up)[0]-f.value_gradient(down)[0])/.0002
            self.assertAlmostEqual(numeric,gradient[j],places=6)
        k,a,record=f.choose(50,.5)
        grid=max(f.value_gradient([i,j])[0] for i in np.linspace(0,50,101)
                 for j in np.linspace(0,50-i,51) if j<=i)
        self.assertGreaterEqual(record['expected_npv']+1e-7,grid)
        self.assertLessEqual(k+a,50+1e-7)
        self.assertLessEqual(a,k+1e-7)

    def test_timing_discount_and_negative_projects(self):
        short=self.forecast(delay=1).value_gradient([0,10])[0]
        long=self.forecast(delay=4).value_gradient([0,10])[0]
        self.assertGreater(short,long)
        self.assertGreater(self.forecast(discount=.03).value_gradient([10,10])[0],
                           self.forecast(discount=.08).value_gradient([10,10])[0])
        k,a,_=self.forecast(z=.001).choose(50,1)
        self.assertEqual((k,a),(0,0))

    def test_no_ai_cap_and_zero_capability(self):
        f=self.forecast()
        k,a,_=f.choose(50,0)
        self.assertEqual(a,0)
        f.phi=f.kappa=0
        f.base=f.output(f.k0,f.a0)[0]
        self.assertAlmostEqual(f.value_gradient([0,0])[1][1],-1)


class EconomyTests(unittest.TestCase):
    def test_initial_states_and_wage_reference(self):
        original=build(901,SCENE)
        e=build_forward(901,SCENE)
        for attr in ['at','age','e']:
            np.testing.assert_array_equal(getattr(original.households,attr),getattr(e.households,attr))
        self.assertEqual(e.debt,original.debt)
        self.assertEqual(e.capital,original.capital)
        e.step(NativePolicy())
        row=e.history[-1]
        np.testing.assert_allclose(np.array(row['wage_floor'])/np.array(row['wages']),.8,rtol=1e-8)
        self.assertGreater(row['inventory'],0)

    def test_training_crowds_out_real_services_and_capital(self):
        e=build_forward(901,SCENE)
        e.last_fill[e.routine & (e.households.age.ravel()<65)]=.5
        e.step(NativePolicy(1,1,.5))
        r=e.history[-1]
        self.assertGreater(r['training_cost'],0)
        self.assertAlmostEqual(r['public_investment_displaced_by_training']+
            r['public_services_displaced_by_training'],r['training_cost'],places=7)
        self.assertLess(r['public_capital'],r['public_capital_before'])
        labor=e.reference_labor
        y=e.production(labor)[0]
        e.public_capital*=.5
        self.assertAlmostEqual(e.production(labor)[0]/y,.5**.122,places=10)

    def test_no_hidden_future_information(self):
        scene=dict(SCENE,onset=99)
        a=build_forward(901,scene,horizon=3)
        for _ in range(3):a.step(NativePolicy())
        b=build_forward(901,dict(scene,capital_services=500,routine_services=1000),horizon=3)
        for _ in range(3):b.step(NativePolicy())
        self.assertEqual(a.history,b.history)

    def test_independent_inventory_and_public_ledgers(self):
        e=build_forward(902,SCENE,horizon=40)
        old_inventory=0.
        for _ in range(40):
            old_k,old_a=e.capital,e.ai_capital
            old_pipeline=sum(v for _,v in e.pipeline)
            old_debt=e.debt
            e.step(NativePolicy(1,1,.25));r=e.history[-1]
            self.assertAlmostEqual(r['gdp'],r['consumption_per_household']*r['population']+
                r['general_public_services']+r['training_cost']+r['public_investment']+
                r['regular_investment']+r['ai_investment']+e.inventory-old_inventory+
                r['inventory_depreciation'],delta=1e-5)
            self.assertAlmostEqual(e.assets.sum(),e.capital+e.ai_capital+
                sum(v for _,v in e.pipeline)+e.inventory+e.debt,delta=1e-5)
            self.assertAlmostEqual(e.capital,.94*old_k+r['regular_investment'],delta=1e-6)
            self.assertAlmostEqual(e.ai_capital,.85*(old_a+r['ai_commissioned']),delta=1e-6)
            self.assertAlmostEqual(e.public_capital,.96*r['public_capital_before']+r['public_investment'],delta=1e-6)
            self.assertAlmostEqual(e.debt,1.03*old_debt+r['public_spending']+
                r['net_pension_payments']-r['tax_revenue'],delta=1e-5)
            self.assertGreaterEqual(r['private_investment_npv'],0)
            self.assertLess(r['max_relative_accounting_error'],1e-10)
            old_inventory=e.inventory


if __name__=='__main__':unittest.main(verbosity=2)
