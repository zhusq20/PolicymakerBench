"""Descriptive association among stable, valid probes. Resample paths within cost strata."""
import csv,random
from scoring import D,save
rows=list(csv.DictReader((D/'comparisons.csv').open()))
blocks=[[0,0,0,0] for _ in range(16)]
for x in rows:
    if x['valid']!='True' or float(x['loss'])<=.1 or x['stable']!='True' or not x['choose']:continue
    j=0 if x['forward']=='original' else 2
    b=blocks[int(x['block'])]
    b[j]+=int(x['choose']=='original')
    b[j+1]+=1
def contrast(bs):
    a,n,b,m=map(sum,zip(*bs))
    return a/n-b/m if n and m else None
rng=random.Random(516021)
values=[contrast(rng.choices(blocks[:8],k=8)+rng.choices(blocks[8:],k=8)) for _ in range(20000)]
assert None not in values
values.sort()
report=dict(contrast=contrast(blocks),ci=[values[499],values[19499]],counts=list(map(sum,zip(*blocks))))
save('association.json',report)
print(report)
