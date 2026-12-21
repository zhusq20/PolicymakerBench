"""Independent normalized aggregate recursion. Inputs only path, tax and cap."""
from math import prod
def root(f,hi):
    lo=0.
    for _ in range(52):
        x=(lo+hi)/2
        if f(x)>0:lo=x
        else:hi=x
    return (lo+hi)/2
def fill(a,h):
    s=sorted(a)
    total=h
    for i,x in enumerate(s,1):
        total+=x
        u=total/i
        if i==len(s) or u<=s[i]:break
    return [max(u,x) for x in a],u
def market(a):
    def prices(h):
        s,u=fill(a,h)
        if not u:return float('inf'),0,None
        y=prod(24*x for x in s)**(.64/24)/.64
        return .64*y/(24*u),y,[.64*y/(24*x) for x in s]
    w,y,p=prices(1.)
    if w<.8:
        h=0 if prices(0)[0]<=.8 else root(lambda x:prices(x)[0]-.8,1.)
        _,y,p=prices(h)
    return y,p
def gain(span,cost,r,cap):
    empty=[0.]*24
    a=empty
    b=0.
    queue=[(empty,0.),(empty,0.)]
    consumption=0.
    for t in range(60):
        arr,book=queue.pop(0)
        a=[x+y for x,y in zip(a,arr)]
        b+=book
        y,p=market(a)
        rent=sum(x*z for x,z in zip(a,p))
        cash=.36*y+rent-r*max(0,rent-.15*b)
        c=8*(cost/8)**min(1,t/20)
        maxq=min(.5*cash,.1*y if cap else y)/c
        n=min(24,24*t//span)
        e=[.85**2*x+.85*z for x,z in zip(a,queue[0][0])]
        H=c*(1.03*.18-.15*r)/(1-r)
        def trial(q):return fill(e[:n],q)[0]+e[n:]
        def diff(q):return max(market(trial(q))[1][:n])-H
        if n and diff(0)>0:
            q=maxq if diff(maxq)>=0 else root(diff,maxq)
            order=[x-z for x,z in zip(trial(q),e)]
        else:q,order=0.,empty
        queue.append((order,c*q))
        consumption+=y-c*q
        a=[.85*x for x in a]
        b*=.85
    return 100*(.64*consumption/60-1)
