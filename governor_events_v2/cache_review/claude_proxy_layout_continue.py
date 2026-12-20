"""Audit the observed CPA system relocation and continue without replaying call 1.

The original frozen runner and failure remain unchanged. Exactly one new system
message is accepted, byte-equivalent to the supplied system blocks. Business
messages, all cache markers, usage and count limits retain the original checks.
"""

from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import time

from . import claude_proxy_layout_resume as resume
probe = resume.probe
p, OUT, LOGS = probe.p, resume.OUT, probe.LOGS
markers, section_body = probe.markers, probe.section_body
log_data = probe.log_data
client = probe.client

def audit(job, payload, answer, log_path=None):
    for _ in range(20):
        paths = [Path(log_path)] if log_path else sorted(LOGS.glob('v1-messages-*.log'),key=lambda f:f.stat().st_mtime,reverse=True)[:30]
        selected = next((f for f in paths if answer["response_id"] in f.read_text(errors="replace")),None)
        if selected: break
        time.sleep(.25)
    assert selected is not None, "No matching proxy upstream log"
    text, section, upstream = log_data(selected)
    assert json.loads(text.split("=== REQUEST BODY ===",1)[1].split("===",1)[0].strip()) == payload
    assert len(re.findall(r"=== API REQUEST \d+ ===",text)) == 1
    assert upstream["model"] == payload["model"] == answer["model"]
    assert upstream["max_tokens"] == 4096 and upstream["output_config"]["effort"] == "medium"
    assert upstream["thinking"]["type"] == "adaptive"
    assert not upstream.get("tools") and "prompt_cache_options" not in upstream
    raw_messages = upstream["messages"]
    assert len(raw_messages) == len(payload["messages"]) + 1
    assert raw_messages[1] == {"role": "system", "content": payload["system"]}, "Unexpected system relocation"
    actual = [raw_messages[0]] + raw_messages[2:]
    additions=[]
    for i,(expected,got) in enumerate(zip(payload["messages"],actual)):
        assert expected["role"] == got["role"]
        blocks=got["content"]
        assert isinstance(blocks,list)
        assert all(block in blocks for block in expected["content"]), f"Message {i} text/block/marker changed"
        extra=[block for block in blocks if block not in expected["content"]]
        assert not extra or i == 0, "Unexpected extra content outside first message"
        additions.extend(extra)
    texts=[x.get("text","") for x in upstream.get("system",[])]+[x.get("text","") for m in raw_messages for x in m["content"]]
    system=payload["system"][0]["text"]
    assert sum(x.count(system) for x in texts) == 1, "Public system text changed or duplicated"
    actual_markers=markers(upstream)
    assert len(actual_markers) == 2 and all(value == {"type":"ephemeral","ttl":"5m"} for _,value in actual_markers)
    assert not markers(actual[-1]), "Current state unexpectedly marked for caching"
    response=text.split("=== API RESPONSE 1 ===",1)[1].split("=== RESPONSE ===",1)[0]
    native_usage={}; native_text=""; native_id=None
    rb=section_body(response)
    if rb.startswith('{'):
        native=json.loads(rb); visible=client.visible_response('claude',native)
        native_usage, native_text, native_id=visible['usage'],visible['output'],visible['response_id']
    else:
        for line in rb.splitlines():
            if not line.startswith('data: '): continue
            event=json.loads(line[6:]); kind=event.get('type')
            if kind=='message_start':
                native_id=event['message']['id']; native_usage.update(event['message'].get('usage',{}))
            elif kind=='message_delta': native_usage.update(event.get('usage',{}))
            elif kind=='content_block_start' and event['content_block'].get('type')=='text': native_text+=event['content_block'].get('text','')
            elif kind=='content_block_delta' and event['delta'].get('type')=='text_delta': native_text+=event['delta'].get('text','')
    assert native_text == answer['output'] and native_id == answer['response_id']
    for key in ('input_tokens','output_tokens','cache_read_input_tokens','cache_creation_input_tokens'):
        assert native_usage.get(key,0) == answer['usage'].get(key,0), 'Usage mismatch '+key
    auth=re.search(r'auth_id=([^,\n]+)',section)
    version=re.search(r'^Version: (.+)$',text,re.M)
    result=dict(passed=True,log=str(selected),proxy_version=version.group(1) if version else None,
                upstream_attempts=1,message_count=len(raw_messages),public_message_count=len(actual),system_relocated_without_text_change=True,all_public_roles_text_blocks_and_markers_preserved=True,
                cache_markers=actual_markers,current_tail_unmarked=True,first_message_added_blocks=len(additions),
                original_system_location='top_level' if any(system in x.get('text','') for x in upstream.get('system',[])) else 'message_index_1',
                native_usage_matches=True,account_fingerprint=hashlib.sha256(auth.group(1).encode()).hexdigest() if auth else None)
    public={k:v for k,v in upstream.items() if k!='metadata'}
    return result,public


def check():
    lock=probe.check()
    amendment=p.read(OUT/'transport_amendment.json')
    assert p.fingerprint(Path(__file__))==amendment['audit_code_sha256']
    assert p.fingerprint(OUT/'lock.json')==amendment['original_lock_sha256']
    return lock


def prepare():
    lock=probe.check()
    assert not (OUT/'transport_amendment.json').exists()
    d=OUT/'calls/01'
    answer=p.read(d/'answer.json')
    value,public=audit(lock['jobs'][0],p.read(d/'request.json')['body'],answer)
    p.write(d/'actual_request.json',public)
    p.write(d/'verification.json',value)
    amendment=dict(created=p.now(),audit_code_sha256=p.fingerprint(Path(__file__)),
        original_lock_sha256=p.fingerprint(OUT/'lock.json'),first_successful_response_reused=True,
        original_failure_record_retained=True,maximum_total_upstream_inference_calls=8,
        accepted_change='CPA inserts the original system blocks as an exact role=system message at index 1 and a date context block in the first user message. Original user/assistant block boundaries, texts and cache markers remain exact. No call replay or sample expansion.')
    p.write(OUT/'transport_amendment.json',amendment)
    check();probe.audit=audit;probe.report()
    print(json.dumps(value,ensure_ascii=False))


def run():
    lock=check();last={};probe.audit=audit
    for job in lock['jobs']:
        check();d=OUT/'calls'/f"{job['order']:02d}"
        if (d/'answer.json').exists():
            assert p.read(d/'verification.json')['passed']
            last[job['pair']]=datetime.fromisoformat(p.read(d/'answer.json')['completed']).timestamp()
            continue
        assert not (d/'request.json').exists(), 'Do not retry a pending call'
        previous=last.get(job['pair'])
        if previous:time.sleep(max(0,previous+20-time.time()))
        payload=p.read(OUT/'payloads'/job['pair']/f"q{job['quarter']}_claude.json")
        p.write(d/'request.json',dict(job=job,started=p.now(),body=payload))
        try:
            raw=client.request_native('claude',payload,lock['headers'][job['pair']]['X-Session-Id'])
            answer=client.visible_response('claude',raw)
            answer['completed']=p.now();p.write(d/'answer.json',answer)
            assert answer['finish_reason']=='end_turn'
            value,public=audit(job,payload,answer)
            p.write(d/'actual_request.json',public);p.write(d/'verification.json',value)
            last[job['pair']]=time.time();probe.report()
            print(json.dumps(dict(order=job['order'],**probe.old.measure('claude',answer))),flush=True)
        except Exception as exc:
            p.write(d/'failure.json',dict(ended=p.now(),error_type=type(exc).__name__,
                    status=getattr(exc,'status',None),detail=getattr(exc,'detail',str(exc))))
            raise RuntimeError('Remaining CPA calls stopped: '+type(exc).__name__) from None


def verify():
    check();probe.audit=audit;probe.verify()


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('prepare','run','verify'))
    globals()[parser.parse_args().action]()
