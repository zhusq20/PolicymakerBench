"""Apply a documented audit-only correction after the original collection stops."""
import hashlib
import json
from pathlib import Path
import shutil
from governor_us_10k.comparison.run import read,write,now
from governor_us_10k.release import ROOT

OLD='    require(x["wage_tax"] + np.maximum(0, -x["transfer"]) <= .37 * x["payroll_household"] + 1, "combined wage tax cap")'
NEW='''    # The base tax uses already-rounded quarterly payroll; the extra tax uses
    # unrounded weekly pay and is rounded separately. Comparing their sum to
    # .37 * rounded payroll + 1 cent can reject a legal boundary policy by
    # 1.05 cents (maximum rounding envelope: 1.135 cents). Check each legally
    # permitted integer-cent component instead; no cash flow is changed.
    require(x["wage_tax"] == np.rint(c.base_tax * x["payroll_household"]).astype(np.int64), "base wage tax")
    extra_wage_tax_cap = np.rint((.37 - c.base_tax) * x["weekly_pay"] * c.weeks * 100).astype(np.int64)
    require(np.maximum(0, -x["transfer"]) <= extra_wage_tax_cap, "combined wage tax cap")'''

def candidate():
    source=(ROOT/'governor_us_10k/audit.py').read_text()
    if NEW in source:return source
    if OLD not in source:raise ValueError('Original audit line changed')
    return source.replace(OLD,NEW)

def apply(out):
    out=Path(out)
    status=read(out/'status.json')
    if status['status']=='running':raise ValueError('Wait for original collection to stop')
    p=ROOT/'governor_us_10k/audit.py'
    new=candidate()
    provenance=out/'audit_rounding_correction'
    provenance.mkdir(exist_ok=False)
    shutil.copy2(out/'design.json',provenance/'original_design.json')
    shutil.copy2(out/'status.json',provenance/'original_status.json')
    shutil.copy2(p,provenance/'original_audit.py')
    shutil.copy2(ROOT/'governor_us_10k/formal_design.json',provenance/'original_formal_design.json')
    p.write_text(new)
    design=read(out/'design.json')
    name=str(p.relative_to(ROOT))
    old_hash=design['source_sha256'][name]
    design['source_sha256'][name]=hashlib.sha256(p.read_bytes()).hexdigest()
    design['audit_correction']=dict(at=now(),file=name,old_sha256=old_hash,
        new_sha256=design['source_sha256'][name],
        cause='Independent rounding of payroll and two taxes produced a legal 1.05-cent difference at the 37% boundary; old check allowed only one cent.',
        effect='Audit-only. No change to population, shocks, economic engine, policy bounds, prompts, answers, or scoring. Existing answers reused; all trajectories replayed under corrected audit.',
        first_observed='GPT q1 for case01_limited, seed 6581100; two residents affected; 9 GPT cases initially interrupted.',
        disclosure='Correction discovered after model answers. Original source, design, status and answers preserved.')
    write(out/'design.json',design)
    release=read(ROOT/'governor_us_10k/formal_design.json')
    release['source_sha256'][name]=design['source_sha256'][name]
    release['audit_correction']=design['audit_correction']
    write(ROOT/'governor_us_10k/formal_design.json',release)
    for path in out.glob('*/*/verification.json'):
        path.rename(path.with_name('verification_before_audit_correction.json'))
    print('Applied audit-only correction; existing public answers retained.')

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--out',required=True)
    apply(p.parse_args().out)
