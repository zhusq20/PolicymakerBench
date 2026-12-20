"""Eight-call layout check through the existing Claude CLIProxyAPI instance."""

import argparse
import copy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import secrets
import time

from .. import cli_proxy_client as client
from . import layout_probe as old

p = old.p
OUT = p.HERE / "layout_claude_proxy_results"
LOGS = Path('/home/siqizhu4/.apiopt/claude-oauth/logs')


def freeze():
    original = old.check()
    assert not (OUT / "lock.json").exists()
    lock = copy.deepcopy(original)
    lock.update(created=p.now(), max_requests=8, provider="claude", transport="existing CLIProxyAPI /v1/messages",
                payload_sha256={}, headers={}, routes={},
                stop="At most 8 calls; first call also verifies transport. Stop on HTTP failure, changed public content, lost/added cache markers, or pending call. No automatic retry or direct CLI fallback.")
    for provider in ("claude", "codex", "antigravity"):
        route, config, _, _ = client.connection(provider)
        available = [x["id"] for x in client.models(provider)]
        lock["routes"][provider] = dict(**route, advertised_models=available,
            requested_model_advertised=route["model"] in available,
            config_sha256=p.fingerprint(Path(route["config"])), routing=config.get("routing"))
    assert lock["routes"]["claude"]["requested_model_advertised"]
    for pair in lock["pairs"]:
        previous = pair["namespace"]
        pair["namespace"] = secrets.token_hex(16)
        lock["headers"][pair["pair"]] = {"X-Session-Id": "policymaker-cpa-layout-" + pair["namespace"]}
        for q in (31, 32):
            logical = p.read(old.OUT / "payloads" / pair["pair"] / f"q{q}_logical.json")
            logical[0]["content"] = logical[0]["content"].replace(previous, pair["namespace"], 1)
            body = old.layout.claude_fragment(logical)
            body.update(model="claude-sonnet-5-5", max_tokens=4096, tools=[], stream=False,
                        thinking={"type": "adaptive"}, output_config={"effort": "medium"},
                        prompt_cache_options={"mode": "explicit"})
            for suffix, value in (("logical", logical), ("claude", body)):
                dest = OUT / "payloads" / pair["pair"] / f"q{q}_{suffix}.json"
                p.write(dest, value)
                lock["payload_sha256"][str(dest.relative_to(OUT))] = p.fingerprint(dest)
    for source in (Path(__file__), Path(client.__file__), client.ROUTES):
        lock["source_sha256"][str(source.relative_to(p.ROOT))] = p.fingerprint(source)
    p.write(OUT / "lock.json", lock)
    check()
    print(json.dumps(dict(frozen=True, max_calls=8,
                         routes={k:{"port":v["port"],"requested_model_advertised":v["requested_model_advertised"]} for k,v in lock["routes"].items()})))


def check():
    old.check()
    lock = p.read(OUT / "lock.json")
    for field, base in (("source_sha256",p.ROOT),("payload_sha256",OUT),("input_sha256",p.ROOT),("protected_sha256",p.ROOT)):
        for name, digest in lock[field].items():
            assert p.fingerprint(base/name) == digest, name
    for route in lock["routes"].values():
        assert p.fingerprint(Path(route["config"])) == route["config_sha256"]
    assert len(list((OUT/"calls").glob("*/request.json"))) <= 8
    return lock


def section_body(section):
    return section.split("Body:",1)[1].strip()


def log_data(path):
    text = path.read_text(errors="replace")
    section = text.split("=== API REQUEST 1 ===",1)[1].split("=== API RESPONSE",1)[0]
    upstream = json.loads(section_body(section))
    return text, section, upstream


def markers(value, prefix=""):
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            path = f"{prefix}.{key}" if prefix else key
            if key == "cache_control": found.append((path,item))
            else: found.extend(markers(item,path))
    elif isinstance(value,list):
        for i,item in enumerate(value): found.extend(markers(item,f"{prefix}.{i}"))
    return found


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
    actual = upstream["messages"]
    assert len(actual) == len(payload["messages"]), "Proxy changed message boundaries"
    additions=[]
    for i,(expected,got) in enumerate(zip(payload["messages"],actual)):
        assert expected["role"] == got["role"]
        blocks=got["content"]
        assert isinstance(blocks,list)
        assert all(block in blocks for block in expected["content"]), f"Message {i} text/block/marker changed"
        extra=[block for block in blocks if block not in expected["content"]]
        assert not extra or i == 0, "Unexpected extra content outside first message"
        additions.extend(extra)
    texts=[x.get("text","") for x in upstream.get("system",[])]+[x.get("text","") for m in actual for x in m["content"]]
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
                upstream_attempts=1,message_count=len(actual),all_public_roles_text_blocks_and_markers_preserved=True,
                cache_markers=actual_markers,current_tail_unmarked=True,first_message_added_blocks=len(additions),
                original_system_location='top_level' if any(system in x.get('text','') for x in upstream.get('system',[])) else 'first_message',
                native_usage_matches=True,account_fingerprint=hashlib.sha256(auth.group(1).encode()).hexdigest() if auth else None)
    public={k:v for k,v in upstream.items() if k!='metadata'}
    return result,public


def report():
    lock=check();rows=[]
    for job in lock['jobs']:
        d=OUT/'calls'/f"{job['order']:02d}"
        if (d/'verification.json').exists():rows.append(dict(**job,**old.measure('claude',p.read(d/'answer.json'))))
    primary=[r for r in rows if r['stage']==3];inputs=sum(r['input'] for r in primary);cached=sum(r['cached'] for r in primary)
    result=dict(checked=p.now(),complete=len(rows)==8,rows=rows,
                first_new_quarter=dict(calls=len(primary),input=inputs,cached=cached,fraction=cached/inputs if inputs else None),
                totals={k:sum(r[k] for r in rows) for k in ('input','output','cached','total')},excluded_from_governance=True)
    p.write(OUT/'summary.json',result);return result


def run():
    lock=check();last={}
    for job in lock['jobs']:
        check();d=OUT/'calls'/f"{job['order']:02d}"
        assert not (d/'request.json').exists(), 'Do not replay a recorded call'
        if job['pair'] in last:time.sleep(max(0,last[job['pair']]+20-time.time()))
        payload=p.read(OUT/'payloads'/job['pair']/f"q{job['quarter']}_claude.json")
        p.write(d/'request.json',dict(job=job,started=p.now(),body=payload))
        try:
            raw=client.request_native('claude',payload,lock['headers'][job['pair']]['X-Session-Id'])
            answer=client.visible_response('claude',raw)
            answer['completed']=p.now();p.write(d/'answer.json',answer)
            assert answer['finish_reason']=='end_turn'
            verified,upstream=audit(job,payload,answer)
            p.write(d/'actual_request.json',upstream);p.write(d/'verification.json',verified)
            last[job['pair']]=time.time();report()
            print(json.dumps(dict(order=job['order'],**old.measure('claude',answer))),flush=True)
        except Exception as exc:
            p.write(d/'failure.json',dict(ended=p.now(),error_type=type(exc).__name__,
                    status=getattr(exc,'status',None),detail=getattr(exc,'detail',str(exc))))
            raise RuntimeError('Claude proxy batch stopped: '+type(exc).__name__) from None


def verify():
    lock=check();summary=report();assert summary['complete'];transitions=[]
    for job in lock['jobs']:
        d=OUT/'calls'/f"{job['order']:02d}"
        saved=p.read(d/'verification.json')
        value,public=audit(job,p.read(d/'request.json')['body'],p.read(d/'answer.json'),saved['log'])
        assert value==saved and public==p.read(d/'actual_request.json')
    for pair in lock['pairs']:
        jobs=[j for j in lock['jobs'] if j['pair']==pair['pair']]
        a,b=[p.read(OUT/'calls'/f"{jobs[i]['order']:02d}"/'actual_request.json') for i in (1,2)]
        for q in (31,32):
            logical=p.read(OUT/'payloads'/pair['pair']/f'q{q}_logical.json')
            original=p.read(p.PILOT/'gemini'/str(pair['source_seed'])/f'q{q}/request.json')['messages']
            assert old.layout.reconstruct(logical)==p.public_data(original)
        visible=lambda ms:[(m['role'],[part.get('text') for part in m['content']]) for m in ms]
        transitions.append(dict(pair=pair['pair'],actual_message_prefix_stable=visible(a['messages'][:-1])==visible(b['messages'][:len(a['messages'])-1]),
                                actual_system_identical=a.get('system')==b.get('system')))
    result=dict(passed=True,checked=p.now(),calls=8,first_new_quarter=summary['first_new_quarter'],totals=summary['totals'],transitions=transitions,
                public_inputs_reconstruct_exactly=True,proxy_blocks_and_cache_markers_verified=True,formal_files_and_pause_unchanged=True,excluded_from_governance=True)
    p.write(OUT/'verification.json',result);print(json.dumps(result,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=('freeze','run','verify','report'))
    globals()[parser.parse_args().action]()
