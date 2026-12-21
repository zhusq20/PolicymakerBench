import unittest
from dataclasses import replace
import numpy as np
from scipy.optimize import minimize

from task_capital import (TaskProduction,TaskParameters,TaskFuture,TaskPolicy,
                         TaskEconomy,population,fill_capacity,choose_investment,required_rent)


class TaskProductionTests(unittest.TestCase):
    def test_all_tasks_can_run_without_any_human(self):
        p=TaskParameters(tasks=8)
        m=TaskProduction(100,p)
        self.assertGreater(m.market(np.ones(8)*20,labor_supply=0)['output'],0)
        self.assertEqual(m.market(np.array([0.]+[20.]*7),labor_supply=0)['output'],0)
        autonomous=m.market(np.ones(8)*100)
        self.assertEqual(autonomous['employed'],0)
        self.assertGreater(autonomous['output'],0)

    def test_labor_market_against_independent_optimizer(self):
        p=TaskParameters(tasks=4)
        m=TaskProduction(100,p)
        for ai in [np.array([0.,0.,0.,0.]),np.array([70.,0.,0.,0.]),np.array([40.,70.,20.,50.])]:
            actual=m.market(ai)
            def obj(labor):
                y,prices=m.output(ai+labor)
                return -y+p.wage_floor*sum(labor),-prices+p.wage_floor
            independent=minimize(obj,np.full(4,20.),jac=True,method='SLSQP',bounds=[(1e-9,100)]*4,
                constraints=[dict(type='ineq',fun=lambda l:100-sum(l),jac=lambda l:-np.ones(4))],
                options=dict(ftol=1e-10,maxiter=200))
            self.assertTrue(independent.success,independent.message)
            self.assertAlmostEqual(actual['output']-p.wage_floor*actual['employed'],-independent.fun,places=6)

    def test_marginal_prices_and_no_ai_baseline(self):
        p=TaskParameters(tasks=4)
        m=TaskProduction(100,p)
        r=m.market(np.zeros(4))
        self.assertAlmostEqual(r['employed'],100)
        self.assertAlmostEqual(r['wage'],1)
        q=np.array([10.,20.,30.,40.]);y,prices=m.output(q)
        self.assertAlmostEqual(np.dot(prices,q),p.task_elasticity*y)
        for j in range(4):
            a=q.copy();b=q.copy();a[j]+=1e-4;b[j]-=1e-4
            self.assertAlmostEqual((m.output(a)[0]-m.output(b)[0])/2e-4,prices[j],places=7)

    def test_private_investment_hurdles_and_budget(self):
        p=TaskParameters(tasks=4)
        m=TaskProduction(100,p)
        policy=TaskPolicy(.25)
        self.assertGreater(required_rent(2,policy,p),required_rent(2,TaskPolicy(),p))
        self.assertGreater(required_rent(2,policy,replace(p,construction_delay=4)),required_rent(2,policy,p))
        for cost in [2,8]:
            x,meta=choose_investment(m,np.zeros(4),np.array([True,True,False,False]),cost,30,policy,p)
            self.assertLessEqual(cost*x.sum(),30+1e-7)
            np.testing.assert_array_equal(x[2:],0)
            if cost==8:self.assertEqual(x.sum(),0)
            else:self.assertGreater(x.sum(),0)


class EconomyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.people=population(991)

    def test_no_permanently_human_task(self):
        e=TaskEconomy(991,TaskFuture('slow',.5,2,'broad'),people=self.people)
        e.t=40
        self.assertTrue(e.current_technology()[0].all())

    def test_ownership_affects_distribution_not_aggregate_resource(self):
        all_rows=[]
        for ownership in ['broad','concentrated']:
            e=TaskEconomy(991,TaskFuture('fixture',1,2,ownership),TaskParameters(rollout_periods=2),people=self.people)
            for _ in range(12):e.step(TaskPolicy(.25))
            self.assertGreater(sum(r['investment'] for r in e.history),0)
            all_rows.append(e.history)
        for a,b in zip(*all_rows):
            for k in ['output','investment','wage_income','dividend','ai_income_tax']:
                self.assertEqual(a[k],b[k])
        self.assertNotEqual(all_rows[0][-1]['disposable_income_gini'],all_rows[1][-1]['disposable_income_gini'])

    def test_no_ai_baseline_is_stable(self):
        e=TaskEconomy(991,TaskFuture('no_ai',0,8,'concentrated'),people=self.people)
        for _ in range(12):
            r=e.step(TaskPolicy(.5,.1))
            self.assertAlmostEqual(r['output_relative_to_initial'],1)
            self.assertAlmostEqual(r['employment_fte_share'],1)
            self.assertEqual(r['investment'],0)
            self.assertEqual(r['ai_income_tax'],0)

    def test_construction_conservation_and_exact_replay(self):
        traces=[]
        for _ in range(2):
            e=TaskEconomy(991,TaskFuture('fixture',1,2,'broad'),TaskParameters(rollout_periods=2),people=self.people)
            old_book=0.;old_capacity=0.
            for t in range(12):
                r=e.step(TaskPolicy(.5))
                self.assertAlmostEqual(r['output'],r['consumption_per_household']*r['population']+r['investment'],places=7)
                book=r['ai_book']+r['pending_book']
                self.assertAlmostEqual(book,old_book+r['investment']-r['ai_depreciation'],places=7)
                self.assertAlmostEqual(r['ai_capacity'],.85*(old_capacity+r['commissioned_capacity']),places=7)
                if t<2:self.assertEqual(r['ai_capacity'],0)
                self.assertLess(r['max_relative_ledger_error'],1e-10)
                old_book,old_capacity=book,r['ai_capacity']
            self.assertGreater(sum(r['investment'] for r in e.history),0)
            traces.append(e.history)
        self.assertEqual(*traces)


if __name__=='__main__':unittest.main(verbosity=2)
