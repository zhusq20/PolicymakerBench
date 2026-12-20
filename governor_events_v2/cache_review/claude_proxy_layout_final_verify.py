"""Final offline audit; normalize tuple/list representation at JSON boundary."""

from datetime import datetime
import json

from . import claude_proxy_layout_continue as run


def main():
    lock=run.check();p,out=run.p,run.OUT
    summary=run.probe.report()
    assert summary['complete'] and len(summary['rows'])==8
    accounts=set();dates=[];actual={};ends={}
    for job in lock['jobs']:
        d=out/'calls'/f"{job['order']:02d}"
        record=p.read(d/'request.json');answer=p.read(d/'answer.json');saved=p.read(d/'verification.json')
        value,public=run.audit(job,record['body'],answer,saved['log'])
        assert json.loads(json.dumps(value))==saved and public==p.read(d/'actual_request.json')
        assert record['body']==p.read(out/'payloads'/job['pair']/f"q{job['quarter']}_claude.json")
        started=datetime.fromisoformat(record['started']).timestamp()
        if job['pair'] in ends:assert started-ends[job['pair']]>=20
        ends[job['pair']]=datetime.fromisoformat(answer['completed']).timestamp()
        accounts.add(saved['account_fingerprint'])
        dates.append(public['messages'][0]['content'][0])
        actual[job['pair'],job['stage']]=public
        text=run.Path(saved['log']).read_text(errors='replace')
        headers=text.split('=== HEADERS ===',1)[1].split('===',1)[0]
        incoming={k.lower():v.strip() for line in headers.splitlines() for k,sep,v in [line.partition(':')] if sep}
        assert incoming['x-session-id']==lock['headers'][job['pair']]['X-Session-Id']
    assert len(accounts)==1 and None not in accounts
    assert all(block==dates[0] for block in dates)
    transitions=[]
    visible=lambda ms:[(m['role'],[part.get('text') for part in m['content']]) for m in ms]
    for pair in lock['pairs']:
        name=pair['pair']
        for q in (31,32):
            logical=p.read(out/'payloads'/name/f'q{q}_logical.json')
            original=p.read(p.PILOT/'gemini'/str(pair['source_seed'])/f'q{q}/request.json')['messages']
            assert run.probe.old.layout.reconstruct(logical)==p.public_data(original)
        a,b=actual[name,2],actual[name,3]
        prefix_same=visible(a['messages'][:-1])==visible(b['messages'][:len(a['messages'])-1])
        assert prefix_same
        assert sum(part.get('text','').startswith(run.probe.old.layout.CURRENT) for m in b['messages'] for part in m['content'])==1
        assert all(m['content']==[{'type':'text','text':'收到'}] for m in b['messages'] if m['role']=='assistant')
        transitions.append(dict(pair=name,old_actual_messages=len(a['messages']),new_actual_messages=len(b['messages']),
                                stable_actual_message_prefix=len(a['messages'])-1,stable_prefix_exact=True,
                                proxy_top_level_system_identical=a.get('system')==b.get('system')))
    result=dict(checked=p.now(),passed=True,successful_upstream_calls=8,local_auth_setup_failures=1,
        first_new_quarter=summary['first_new_quarter'],totals=summary['totals'],transitions=transitions,
        business_text_roles_blocks_and_two_5m_markers_verified=True,proxy_date_block_identical_across_calls=True,
        original_system_relocated_verbatim=True,current_tail_has_no_cache_marker=True,one_upstream_account=True,
        supplied_session_header_verified=True,no_real_prior_answers_or_thought_signatures=True,
        native_usage_matches=True,minimum_same_pair_gap_seconds_verified=20,
        original_formal_files_and_pause_unchanged=True,excluded_from_governance=True,
        verification_note='Original code is preserved. The final audit normalizes Python tuples to JSON arrays before comparing saved marker paths; every field then matches. No network calls or sample retries during verification.')
    p.write(out/'verification.json',result)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
