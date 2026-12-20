"""Offline diagnostics of frozen policy schedules. Never calls a model."""
import csv
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from governor_events_v2 import protocol, office
from governor_events_v2.interface_trial.structured_formula import history_formal as formal
from env_v6.law import Law

OUT=Path(__file__).resolve().parent
SOURCE=formal.DEFAULT

def read(p): return json.loads(p.read_text())
def write(name,obj): (OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
def csv_write(name,rows):
    with (OUT/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def saved_run(meta,cap=None,always_max=False,case=None):
    saved=read(SOURCE/'gpt'/meta['id']/'result.json')
    calls={c['quarter']:c for c in saved['calls']}
    missing=[]
    def respond(messages):
        q=json.loads(messages[1]['content'].split(protocol.DATA_MARKER,1)[1])['observation']['quarter']
        if q not in calls:
            missing.append(q)
            return '{"law":null,"note":"Diagnostic only: no saved later decision; keep the active law."}'
        call=calls[q]
        if call['law'] is None or (cap is None and not always_max): return call['reply']
        try: Law(call['law'])
        except ValueError: return call['reply']
        obj=json.loads(call['reply'])
        old=obj['law']['purchase']
        obj['law']['purchase']=(f'({old}) if staff == 1 else 50' if always_max else f'min({cap},({old}))')
        return json.dumps(obj,separators=(',',':'))
    result=protocol.conduct(case or formal.original.case_for(meta),respond)
    return result,missing

def summary_scores(rows):
    return dict(tasks=len(rows),consumption_equivalent_percent=100*math.expm1(sum(r['mean_utility_gain'] for r in rows)/len(rows)),
                dismissed=sum(not r['in_office'] for r in rows),missing_saved_later_decisions=sum(len(r['missing']) for r in rows))
