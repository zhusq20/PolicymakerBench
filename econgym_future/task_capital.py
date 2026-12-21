"""Minimal task economy: every task can eventually be supplied by AI capital.

Uses EconGym's population sampler, not its total-wealth-as-productive-capital
mapping or pretrained saving policy. Units: one initial full-time effective
worker's annual wage. Fixed ordinary capital is a nonhuman scarce input.
"""
import contextlib
from dataclasses import dataclass, asdict
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import brentq

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
UPSTREAM=ROOT.parent/'EconGym-upstream'
sys.path.insert(0,str(UPSTREAM))
from env.env_core import EconomicSociety
from utils.config import load_config


@dataclass(frozen=True)
class TaskParameters:
    tasks:int=24
    task_elasticity:float=.64  # ordinary capital elasticity .36, inherited
    depreciation:float=.15
    discount:float=.03
    construction_delay:int=2
    retention_limit:float=.5
    wage_floor:float=.8
    rollout_periods:int=20
    initial_equipment_cost:float=8.


@dataclass(frozen=True)
class TaskFuture:
    name:str
    coverage_speed:float  # all positive speeds eventually cover ALL tasks
    final_equipment_cost:float
    ownership:str  # concentrated (sampled wealth shares) or broad (equal shares)


@dataclass(frozen=True)
class TaskPolicy:
    ai_income_tax:float=0.
    investment_limit_to_output:float|None=None

    def __post_init__(self):
        if not 0<=self.ai_income_tax<1:raise ValueError('Tax must lie in [0,1)')
        if self.investment_limit_to_output is not None and not 0<=self.investment_limit_to_output<=1:
            raise ValueError('Investment cap must lie in [0,1]')


def population(seed):
    np.random.seed(seed)
    with contextlib.chdir(UPSTREAM):
        cfg=load_config('technology').Environment
        env=EconomicSociety(cfg)
    h=env.households
    eligible=h.age.ravel()<env.main_gov.retire_age
    effective=np.maximum(h.e.ravel(),1e-8)
    effective/=effective[eligible].mean()
    return dict(age=h.age.ravel().copy(),eligible=eligible,ability=effective,wealth=h.at.ravel().copy())


def fill_capacity(base,weights,amount):
    """Allocate a fixed amount to the lowest capacity/weight task ratios."""
    base=np.asarray(base,dtype=float);weights=np.asarray(weights,dtype=float)
    if amount<=0:return np.zeros_like(base),float(np.min(base/weights))
    ratios=base/weights
    order=np.argsort(ratios,kind='stable')
    sw=0.;sb=0.;level=0.
    for j,idx in enumerate(order):
        sw+=weights[idx];sb+=base[idx]
        level=(amount+sb)/sw
        if j==len(order)-1 or level<=ratios[order[j+1]]:break
    allocation=np.maximum(level*weights-base,0.)
    # Preserve exact aggregate capacity to floating-point tolerance.
    allocation*=amount/allocation.sum()
    return allocation,float(level)


class TaskProduction:
    def __init__(self,labor_supply,parameters):
        self.labor_supply=float(labor_supply)
        self.p=parameters
        self.weights=np.full(parameters.tasks,1/parameters.tasks)
        self.baseline_output=self.labor_supply/parameters.task_elasticity

    def output(self,task_inputs):
        if np.any(task_inputs<=0):return 0.,np.zeros_like(task_inputs)
        aggregate=np.exp(np.dot(self.weights,np.log(task_inputs/self.weights)))
        y=self.baseline_output*(aggregate/self.labor_supply)**self.p.task_elasticity
        prices=self.p.task_elasticity*y*self.weights/task_inputs
        return float(y),prices

    def market(self,ai,labor_supply=None):
        available=self.labor_supply if labor_supply is None else float(labor_supply)
        def conditional(amount):
            labor,level=fill_capacity(ai,self.weights,amount)
            y,prices=self.output(ai+labor)
            wage=self.p.task_elasticity*y/level if level>0 else float('inf')
            return labor,y,prices,wage
        if available<=0:
            labor=np.zeros_like(ai);y,prices=self.output(ai)
            return dict(labor=labor,output=y,prices=prices,wage=0.,employed=0.)
        labor,y,prices,wage=conditional(available)
        if wage<self.p.wage_floor:
            _,_,_,first_wage=conditional(0.)
            if first_wage<=self.p.wage_floor:
                labor=np.zeros_like(ai);y,prices=self.output(ai);wage=self.p.wage_floor
            else:
                amount=brentq(lambda x:conditional(x)[3]-self.p.wage_floor,0.,available,xtol=1e-9)
                labor,y,prices,wage=conditional(amount)
        return dict(labor=labor,output=y,prices=prices,wage=float(wage),employed=float(labor.sum()))


def required_rent(cost,policy,p):
    # PV of project rentals after tax, with depreciation allowance. At break-even
    # the project has positive taxable income; all flows decay with capacity.
    annual_cost=cost*(1+p.discount)**(p.construction_delay-1)*(p.discount+p.depreciation)
    return (annual_cost-policy.ai_income_tax*p.depreciation*cost)/(1-policy.ai_income_tax)


def choose_investment(production,expected_ai,covered,cost,budget,policy,p):
    active=np.flatnonzero(covered)
    zeros=np.zeros_like(expected_ai)
    hurdle=required_rent(cost,policy,p)
    if len(active)==0 or budget<=1e-10:return zeros,dict(hurdle=hurdle,initial_rent=0.,final_rent=0.)
    first=production.market(expected_ai)
    initial=float(np.max(first['prices'][active]))
    if initial<=hurdle+1e-10:return zeros,dict(hurdle=hurdle,initial_rent=initial,final_rent=initial)
    def candidate(total):
        addition=np.zeros_like(expected_ai)
        addition[active]=fill_capacity(expected_ai[active],production.weights[active],total)[0]
        market=production.market(expected_ai+addition)
        return addition,float(np.max(market['prices'][active]))
    upper=budget/cost
    addition,last=candidate(upper)
    if last<hurdle:
        optimum=brentq(lambda quantity:candidate(quantity)[1]-hurdle,0.,upper,xtol=1e-9)
        addition,last=candidate(optimum)
    return addition,dict(hurdle=hurdle,initial_rent=initial,final_rent=last)


def gini(values):
    x=np.sort(np.maximum(np.asarray(values),0.))
    if x.sum()==0:return 0.
    return float(2*np.dot(np.arange(1,len(x)+1),x)/(len(x)*x.sum())-(len(x)+1)/len(x))


class TaskEconomy:
    def __init__(self,seed,future,parameters=TaskParameters(),people=None):
        self.seed,self.future,self.p=seed,future,parameters
        self.people=population(seed) if people is None else {k:v.copy() for k,v in people.items()}
        self.n=len(self.people['age'])
        self.labor_supply=float(self.people['ability'][self.people['eligible']].sum())
        self.production=TaskProduction(self.labor_supply,parameters)
        self.baseline_output=self.production.baseline_output
        if future.ownership=='broad':self.ownership=np.full(self.n,1/self.n)
        elif future.ownership=='concentrated':self.ownership=self.people['wealth']/self.people['wealth'].sum()
        else:raise ValueError('Unknown ownership regime')
        self.order=np.random.default_rng(seed+11001).permutation(parameters.tasks)
        self.ai=np.zeros(parameters.tasks)
        self.book=np.zeros(parameters.tasks)
        self.pipeline=[]
        self.history=[]
        self.t=0

    def current_technology(self):
        progress=min(1.,self.t/self.p.rollout_periods)
        coverage=min(1.,self.future.coverage_speed*self.t/self.p.rollout_periods)
        count=int(np.floor(coverage*self.p.tasks+1e-10))
        covered=np.zeros(self.p.tasks,dtype=bool);covered[self.order[:count]]=True
        # Geometric cost reduction has a constant percentage decline per period.
        cost=self.p.initial_equipment_cost*(self.future.final_equipment_cost/self.p.initial_equipment_cost)**progress
        return covered,float(cost)

    def step(self,policy):
        p=self.p
        old_book=float(self.book.sum()+sum(x['book'].sum() for x in self.pipeline))
        commissioned=np.zeros(p.tasks);commissioned_book=np.zeros(p.tasks)
        pending=[]
        for item in self.pipeline:
            if item['due']<=self.t:
                commissioned+=item['capacity'];commissioned_book+=item['book']
            else:pending.append(item)
        self.pipeline=pending
        self.ai+=commissioned;self.book+=commissioned_book
        covered,cost=self.current_technology()
        assert not np.any(self.ai[~covered]>1e-10),'Operating an uncovered task'
        market=self.production.market(self.ai)
        y,prices=market['output'],market['prices']
        wages=float(np.dot(prices,market['labor']))
        ai_rent=float(np.dot(prices,self.ai))
        ordinary_rent=(1-p.task_elasticity)*y
        depreciation=p.depreciation*self.book.sum()
        taxable=max(ai_rent-depreciation,0.)
        tax=policy.ai_income_tax*taxable
        after_tax_cash=ordinary_rent+ai_rent-tax
        funding=p.retention_limit*after_tax_cash
        if policy.investment_limit_to_output is not None:
            funding=min(funding,policy.investment_limit_to_output*y)
        expected=self.ai*(1-p.depreciation)**p.construction_delay
        for item in self.pipeline:
            if item['due']<=self.t+p.construction_delay:
                expected+=item['capacity']*(1-p.depreciation)**(self.t+p.construction_delay-item['due'])
        additions,valuation=choose_investment(self.production,expected,covered,cost,funding,policy,p)
        investment=float(additions.sum()*cost)
        dividend=after_tax_cash-investment
        assert dividend>=-1e-8
        self.ai*=1-p.depreciation;self.book*=1-p.depreciation
        if investment>1e-10:
            self.pipeline.append(dict(due=self.t+p.construction_delay,capacity=additions,book=additions*cost))
        # Mobile workers are hired by a shared exogenous lottery; skill affects
        # effective labor, with at most one full-time unit per working-age person.
        order=np.random.default_rng(self.seed*100003+self.t+19001).permutation(self.n)
        order=order[self.people['eligible'][order]]
        ability=self.people['ability'][order]
        before=np.cumsum(ability)-ability
        used=np.minimum(ability,np.maximum(0,market['employed']-before))
        hours=np.zeros(self.n);hours[order]=used/ability
        labor_income=np.zeros(self.n)
        if market['employed']>0: labor_income[order]=used*wages/market['employed']
        capital_dividends=self.ownership*dividend
        transfer=np.full(self.n,tax/self.n)
        disposable=labor_income+capital_dividends+transfer
        # Every household consumes available cash; only retained firm earnings
        # finance investment. No external borrowing or unbacked cash creation.
        consumption=disposable
        new_book=float(self.book.sum()+sum(x['book'].sum() for x in self.pipeline))
        errors=dict(factor_income=y-wages-ai_rent-ordinary_rent,
            government=tax-transfer.sum(),goods=y-consumption.sum()-investment,
            corporate_cash=ordinary_rent+ai_rent-tax-dividend-investment,
            capital_book=new_book-old_book+depreciation-investment,
            household_cash=float(np.max(np.abs(consumption-labor_income-capital_dividends-transfer))),
            effective_labor=float(np.dot(hours,self.people['ability'])-market['employed']))
        scale=max(y,old_book,1)
        assert max(abs(v) for v in errors.values())<1e-8*scale,errors
        sorted_income=np.sort(disposable);bottom=max(1,int(.5*self.n));top=max(1,int(.1*self.n))
        eligible=self.people['eligible'];workers=int(eligible.sum())
        row=dict(period=self.t+1,policy=asdict(policy),coverage=covered.mean(),equipment_cost=cost,
            output=y,output_relative_to_initial=y/self.baseline_output,
            consumption_per_household=float(consumption.mean()),disposable_income_gini=gini(disposable),
            bottom_half_income_share=float(sorted_income[:bottom].sum()/disposable.sum()),
            top_tenth_income_share=float(sorted_income[-top:].sum()/disposable.sum()),
            bottom_half_mean_consumption=float(sorted_income[:bottom].mean()),
            labor_income_share=wages/y,ai_gross_income_share=ai_rent/y,
            ordinary_capital_income_share=ordinary_rent/y,employment_fte_share=float(hours[eligible].sum()/workers),
            headcount_employment_share=float(np.mean(hours[eligible]>1e-8)),
            effective_labor_employment_share=market['employed']/self.labor_supply,
            wage_per_effective_worker=market['wage'],workers=workers,population=self.n,
            wage_income=wages,ai_rent=ai_rent,ordinary_rent=ordinary_rent,ai_depreciation=depreciation,
            ai_income_tax=tax,dividend=dividend,investment=investment,funding_limit=funding,
            ai_capacity=float(self.ai.sum()),ai_book=float(self.book.sum()),
            pending_capacity=float(sum(x['capacity'].sum() for x in self.pipeline)),
            pending_book=float(sum(x['book'].sum() for x in self.pipeline)),
            commissioned_capacity=float(commissioned.sum()),commissioned_book=float(commissioned_book.sum()),
            end_stock_human_free_output=self.production.market(self.ai,labor_supply=0)['output'],
            project_hurdle=valuation['hurdle'],project_initial_rent=valuation['initial_rent'],
            project_final_rent=valuation['final_rent'],ledger_errors=errors,
            max_relative_ledger_error=max(abs(v) for v in errors.values())/scale)
        self.history.append(row);self.t+=1
        return row
