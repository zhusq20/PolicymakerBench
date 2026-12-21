"""Pre-data cache fix. Construction book values are arrays like capacity."""
import sys,os
import paths
from scoring import D,load,sha,save

def signature(e):
    return (e.t,e.ai.tobytes(),e.book.tobytes(),
            tuple((x['due'],x['book'].tobytes(),x['capacity'].tobytes()) for x in e.pipeline))

if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1]=='lock':
        assert not (D/'cache_fix.json').exists() and not (D/'prepared.json').exists() and not list(paths.CACHE.glob('*.npy'))
        save('cache_fix.json',dict(at=paths.now(),script=sha('tree_cache.py'),design=sha('design.json'),
             reason='The first job raised TypeError before returning a subtree. Serialize pending book arrays exactly like capacity arrays. No change in simulations, sampling or criteria.'))
    else:
        fix=load('cache_fix.json')
        assert sha('tree_cache.py')==fix['script'] and sha('design.json')==fix['design']
        assert sys.argv[1] in ('prepare','resimulate')
        paths.signature=signature
        paths.prepare(sys.argv[1]=='resimulate')
