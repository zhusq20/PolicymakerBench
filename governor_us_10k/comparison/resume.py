"""Resume with three independent worker processes per provider, same request limits.

Process isolation avoids Python-thread contention during offline simulations;
public messages, generation settings, and per-provider concurrency stay unchanged.
"""
from concurrent.futures import ProcessPoolExecutor,as_completed
from multiprocessing import get_context
from pathlib import Path
import argparse
from governor_us_10k.comparison.run import read,write,run_one,now,digest
from governor_us_10k.release import ROOT,verify_sources

def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True)
    args=p.parse_args();out=args.out
    design=read(out/'design.json');verify_sources(design['source_sha256'])
    name=str(Path(__file__).resolve().relative_to(ROOT))
    if name not in design['source_sha256']:
        design['source_sha256'][name]=digest(__file__)
        design['continuation_execution']=dict(at=now(),workers='three isolated processes per provider',
            reason='Avoid GIL contention in concurrent offline economic replays; unchanged three concurrent requests per provider.',
            sampled_responses_reused=True,no_prompt_or_model_setting_changes=True)
        write(out/'design.json',design)
    verify_sources(design['source_sha256'])
    write(out/'status.json',dict(started=now(),status='running',phase='audit-corrected continuation'))
    pools={m:ProcessPoolExecutor(max_workers=3,mp_context=get_context('spawn')) for m in design['models']}
    done,errors=[],[]
    try:
        futures={pools[m].submit(run_one,out,m,t,design):(m,t['id']) for t in design['tasks'] for m in pools}
        for future in as_completed(futures):
            model,task=futures[future]
            try:done.append(future.result())
            except Exception as exc:
                errors.append(dict(model=model,task=task,error=str(exc)[:1000]))
                print(errors[-1],flush=True)
            write(out/'status.json',dict(updated=now(),status='running',phase='audit-corrected continuation',completed=len(done),errors=errors))
    finally:
        for pool in pools.values():pool.shutdown(wait=True)
    write(out/'status.json',dict(updated=now(),status='complete' if not errors else 'incomplete',completed=len(done),errors=errors))

if __name__=='__main__':main()
