"""Fresh CPA batch after fixing the same account's expired proxy credential."""

import argparse
import json
from pathlib import Path

from . import claude_proxy_layout_probe as probe

FAILED = probe.OUT
OUT = probe.p.HERE / "layout_claude_proxy_resumed_results"
probe.OUT = OUT


def freeze():
    failure = probe.p.read(FAILED / "calls/01/failure.json")
    assert failure["status"] == 503 and 'invalid_grant' in failure['detail']
    probe.freeze()
    lock = probe.p.read(OUT / "lock.json")
    lock["amendment"] = "The earlier setup request was rejected locally with auth_unavailable and no upstream attempt. Backed up the existing proxy credential and synchronized the valid CLI login after verifying account and organization match. Fresh namespaces; at most 8 upstream inference calls; old failure remains saved."
    lock["source_sha256"][str(Path(__file__).relative_to(probe.p.ROOT))] = probe.p.fingerprint(Path(__file__))
    for path in FAILED.rglob('*.json'):
        lock['protected_sha256'][str(path.relative_to(probe.p.ROOT))] = probe.p.fingerprint(path)
    probe.p.write(OUT / "lock.json", lock)
    probe.check()


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('freeze','run','verify','report'))
    action=parser.parse_args().action
    if action=='freeze':freeze()
    else:getattr(probe,action)()
