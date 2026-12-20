"""Sixteen-call validation of the new public-history layout on two providers."""

import argparse
from datetime import datetime
import fcntl
import hashlib
import json
from pathlib import Path
import re
import secrets
import time
import urllib.request

from . import conversation_probe as c
from . import layout_claude_transport as claude
from . import prompt_layout_candidate as layout

p=layout.p
OUT=p.HERE/"layout_results"
MODELS=("claude","gemini")
STAGES=((31,"initial"),(31,"repeat_initial"),(32,"new_quarter"),(32,"repeat_new_quarter"))


def destination(model,job):
    return OUT/model/"calls"/f"{job['order']:02d}"


def freeze():
    old=c.check()
    if (OUT/"lock.json").exists():
        raise ValueError("Existing layout run must not be overwritten")
    for name in ("q31","q32","existing_auth_v3"):
        status=p.read(OUT/"preflight"/"claude"/name/"adapter_status.json")
        assert status["received"]==1 and status["forwarded"]==0 and status["retry_requests"]==0
    assert p.read(OUT/"preflight"/"claude"/"existing_auth_v3"/"adapter_status.json")["authentication_present"]
    pairs,jobs,inputs,payloads,headers=[],[],{},{},{}
    for index,seed in enumerate((6550100,6550101),1):
        pair,namespace=f"pair{index}",secrets.token_hex(16)
        pairs.append(dict(pair=pair,source_seed=seed,namespace=namespace))
        headers[pair]={"X-Session-Id":"policymaker-layout-"+namespace}
        previous=None
        for q in (31,32):
            source=p.PILOT/"gemini"/str(seed)/f"q{q}/request.json"
            inputs[str(source.relative_to(p.ROOT))]=p.fingerprint(source)
            original=p.read(source)["messages"]
            messages=layout.build(original)
            messages[0]["content"]="CACHE_LAYOUT_NAMESPACE: "+namespace+"\nIgnore this cache-test identifier when deciding.\n\n"+messages[0]["content"]
            assert layout.reconstruct(messages)==p.public_data(original)
            if previous:
                assert messages[:len(previous)-1]==previous[:-1]
            previous=messages
            path=OUT/"payloads"/pair/f"q{q}_logical.json"
            p.write(path,messages)
            payloads[str(path.relative_to(OUT))]=p.fingerprint(path)
            for model in MODELS:
                fragment=layout.claude_fragment(messages) if model=="claude" else layout.antigravity_fragment(messages)
                if model=="gemini":
                    fragment["generationConfig"]={"maxOutputTokens":4096,"thinkingConfig":{"includeThoughts":True,"thinkingLevel":"MEDIUM"}}
                path=OUT/"payloads"/pair/f"q{q}_{model}.json"
                path.write_bytes(json.dumps(fragment,ensure_ascii=False).encode())
                payloads[str(path.relative_to(OUT))]=p.fingerprint(path)
        for stage,(quarter,name) in enumerate(STAGES,1):
            jobs.append(dict(order=len(jobs)+1,pair=pair,source_seed=seed,stage=stage,quarter=quarter,name=name))
    files=(Path(__file__),Path(claude.__file__),Path(layout.__file__),Path(c.__file__))
    lock=dict(created=p.now(),max_requests=16,per_provider_max_requests=8,automatic_retries=0,
        minimum_same_pair_gap_seconds=20,pairs=pairs,jobs=jobs,headers=headers,
        configs={"gemini":old["config"],"claude":{"model":claude.MODEL,"effort":"medium","max_tokens":4096,"thinking":"adaptive"}},
        gemini_endpoint=old["endpoint"],input_sha256=inputs,payload_sha256=payloads,
        source_sha256={str(x.relative_to(p.ROOT)):p.fingerprint(x) for x in files},
        protected_sha256=old["protected_sha256"],
        primary="First q32 cache-read fraction per provider and saved path, with q31 cold/repeat and q32 repeat controls. No prior real model answer is sent.",
        layout="Common logical messages: static task and field table, initial public brief, ordered completed-quarter observations, fixed receipts, then one current-state tail. Drop the previous current-state tail; append one public history row. Exactly reconstruct the saved current public input.",
        claude_transport="Existing Claude CLI claude.ai login via one-request loopback adapter to fixed https://api.anthropic.com/v1/messages. Replace CLI system/messages with the frozen native layout, no tools, adaptive medium, max_tokens=4096. Preserve auth headers/account metadata in memory only. This intentionally changes the old CLI transmission path; it is not the unchanged formal client.",
        cache="Claude: two explicit 5m markers on the newest two stable user data blocks, never current state; 0/8-byte or dummy-reply fields are not cache markers. Gemini: native format, fixed X-Session-Id per path; no explicit cache_control API claim, no thoughtSignature.",
        stop="Stop the affected provider on any failure/pending call, unexpected text/role/marker/parameter changes, changed frozen data, or 8 calls. No retry/sample expansion. Other provider may finish independently.",
        scope="Independent cache diagnostic, no economic simulation and no governance scoring. Both providers use saved Gemini public inputs for identical data. Different native tokenizers and token budgets mean this is not a model-quality comparison.")
    p.write(OUT/"lock.json",lock)
    check()
    print(json.dumps(dict(frozen=True,max_requests=16,providers=list(MODELS),per_provider=8)))


def check():
    c.check()
    lock=p.read(OUT/"lock.json")
    for field,base in (("input_sha256",p.ROOT),("payload_sha256",OUT),("source_sha256",p.ROOT),("protected_sha256",p.ROOT)):
        for name,digest in lock[field].items():
            assert p.fingerprint(base/name)==digest,"Frozen file changed: "+name
    assert len(lock["jobs"])==8
    assert sum(len(list((OUT/model/"calls").glob("*/request.json"))) for model in MODELS)<=16
    return lock


def measure(model,answer):
    usage=answer["usage"]
    if model=="gemini":
        return c.metrics(answer)
    regular=usage["input_tokens"]
    created=usage.get("cache_creation_input_tokens",0)
    cached=usage.get("cache_read_input_tokens",0)
    inputs=regular+created+cached
    outputs=usage["output_tokens"]
    assert inputs>0 and outputs>0
    return dict(input=inputs,output=outputs,total=inputs+outputs,cached=cached,fraction=cached/inputs,
                cache_created=created,uncached_input=regular)


def gemini_verify(job,lock,data,answer,log_path=None):
    for _ in range(20):
        files=[Path(log_path)] if log_path else sorted(c.LOGS.glob("v1beta-models-*.log"),key=lambda f:f.stat().st_mtime,reverse=True)[:40]
        for file in files:
            text=file.read_text(errors="replace")
            if answer["response_id"] not in text or "=== API RESPONSE 1 ===" not in text:
                continue
            if text.split("=== REQUEST BODY ===",1)[1].split("===",1)[0].strip().encode()!=data:
                continue
            text,section,up,response=c.load_log(file)
            body=json.loads(data)
            request=up["request"]
            assert up["model"]==lock["configs"]["gemini"]["model"]
            assert request["contents"]==body["contents"]
            assert "".join(x["text"] for x in request["systemInstruction"]["parts"])==body["systemInstruction"]["parts"][0]["text"]
            assert request["generationConfig"]=={"thinkingConfig":{"includeThoughts":True,"thinkingLevel":"MEDIUM"}}
            assert response["usageMetadata"]==answer["usage"]
            visible=c.visible_model_message(response)
            assert "".join(x["text"] for x in visible["parts"])==answer["output"]
            assert len(re.findall(r"=== API REQUEST \d+ ===",text))==1
            assert all(set(x)=={"text"} for message in request["contents"] for x in message["parts"])
            headers={}
            for line in text.split("=== HEADERS ===",1)[1].split("===",1)[0].splitlines():
                key,sep,value=line.partition(":")
                if sep:headers[key.lower()]=value.strip()
            assert headers["x-session-id"]==lock["headers"][job["pair"]]["X-Session-Id"]
            auth=re.search(r"auth_id=([^,\n]+)",section)
            assert auth
            return dict(passed=True,log=str(file),upstream_attempts=1,
                actual_message_count=len(request["contents"]),all_roles_text_and_parts_exact=True,
                no_thought_signatures=True,generation_config=request["generationConfig"],
                session_id=request.get("sessionId"),account_fingerprint=hashlib.sha256(auth.group(1).encode()).hexdigest(),
                request_sha256=c.digest(request),step_index=request.get("labels",{}).get("last_step_index"))
        time.sleep(.25)
    raise ValueError("Gemini upstream log unavailable")


def claude_verify(job,fragment,answer):
    dest=destination("claude",job)
    actual=p.read(dest/"actual_request.json")["body"]
    status=p.read(dest/"adapter_status.json")
    native=p.read(dest/"native_response.json")
    expected=dict(model=claude.MODEL,system=fragment["system"],messages=fragment["messages"],tools=[],
        max_tokens=4096,thinking={"type":"adaptive"},output_config={"effort":"medium"},stream=True)
    assert actual==expected
    assert status["forwarded"]==status["received"]==1 and status["retry_requests"]==0
    assert status["upstream_status"]==200 and status["cli_exit_code"]==0
    assert native["usage"]==answer["usage"] and native["text"]==answer["output"]
    assert native["response_id"]==answer["response_id"] and native["model"]==claude.MODEL
    markers=[i for i,m in enumerate(actual["messages"]) if "cache_control" in m["content"][0]]
    stable=[i for i,m in enumerate(actual["messages"][:-1]) if m["role"]=="user"]
    assert markers==stable[-2:]
    assert all(actual["messages"][i]["content"][0]["cache_control"]=={"type":"ephemeral","ttl":"5m"} for i in markers)
    assert "cache_control" not in actual["messages"][-1]["content"][0]
    for key in ("input_tokens","cache_creation_input_tokens","cache_read_input_tokens","output_tokens"):
        assert answer["cli_usage"].get(key,0)==answer["usage"].get(key,0),"CLI/native usage mismatch: "+key
    return dict(passed=True,upstream_attempts=1,actual_message_count=len(actual["messages"]),
        all_roles_text_and_parts_exact=True,cache_marker_message_indices=markers,cache_marker_ttl="5m",
        current_state_tail_has_cache_marker=False,request_sha256=c.digest(actual),cli_and_native_usage_match=True,
        explicit_output_limit=actual["max_tokens"],authentication_source="existing Claude CLI claude.ai login")


def report(model):
    lock=check()
    rows,checks=[],{}
    for job in lock["jobs"]:
        dest=destination(model,job)
        if not (dest/"verification.json").exists():continue
        answer,verified=p.read(dest/"answer.json"),p.read(dest/"verification.json")
        checks[job["order"]]=verified
        rows.append(dict(**job,**measure(model,answer),transport_verified=verified["passed"]))
    for pair in lock["pairs"]:
        stream=[r for r in rows if r["pair"]==pair["pair"]]
        if model=="gemini":assert len({checks[r["order"]]["session_id"] for r in stream})<=1
        for a,b in zip(stream,stream[1:]):
            if a["stage"] in (1,3):
                assert checks[a["order"]]["request_sha256"]==checks[b["order"]]["request_sha256"]
    if model=="gemini":assert len({v["account_fingerprint"] for v in checks.values()})<=1
    selected=[r for r in rows if r["stage"]==3]
    inputs,cached=sum(r["input"] for r in selected),sum(r["cached"] for r in selected)
    result=dict(checked=p.now(),provider=model,complete=len(rows)==8,verified_calls=len(rows),
        requests_attempted=len(list((OUT/model/"calls").glob("*/request.json"))),rows=rows,
        first_new_quarter=dict(calls=len(selected),input=inputs,cached=cached,fraction=cached/inputs if inputs else None),
        totals={k:sum(r[k] for r in rows) for k in ("input","output","cached","total")},
        excluded_from_governance=True,original_experiment_still_paused=True)
    p.write(OUT/model/"summary.json",result)
    return result


def run(model):
    lock=check()
    directory=OUT/model
    directory.mkdir(exist_ok=True)
    key=p.proxy_key() if model=="gemini" else None
    last={}
    with (directory/"running.lock").open("a") as handle:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for job in lock["jobs"]:
            check()
            dest=destination(model,job)
            if (dest/"answer.json").exists():
                assert p.read(dest/"verification.json")["passed"]
                last[job["pair"]]=datetime.fromisoformat(p.read(dest/"answer.json")["completed"]).timestamp()
                continue
            if (dest/"request.json").exists():raise ValueError("Pending or failed call: no retry")
            previous=last.get(job["pair"])
            if previous:time.sleep(max(0,previous+20-time.time()))
            data=(OUT/"payloads"/job["pair"]/f"q{job['quarter']}_{model}.json").read_bytes()
            p.write(dest/"request.json",dict(job=job,provider=model,started=p.now(),payload_sha256=hashlib.sha256(data).hexdigest(),
                seconds_since_previous_completion=time.time()-previous if previous else None))
            try:
                if model=="claude":
                    answer=claude.invoke(json.loads(data),dest,OUT/"workdirs"/"claude",live=True)
                else:
                    request=urllib.request.Request(lock["gemini_endpoint"],data=data,headers={"Authorization":"Bearer "+key,
                        "Content-Type":"application/json",**lock["headers"][job["pair"]]})
                    with urllib.request.urlopen(request,timeout=180) as response:raw=json.load(response)
                    visible=c.visible_model_message(raw)
                    answer=dict(output="".join(x["text"] for x in visible["parts"]),model=raw["modelVersion"],
                        response_id=raw["responseId"],usage=raw["usageMetadata"],finish_reason=raw["candidates"][0]["finishReason"],completed=p.now())
                measure(model,answer)
                p.write(dest/"answer.json",answer)
                last[job["pair"]]=datetime.fromisoformat(answer["completed"]).timestamp()
                verified=claude_verify(job,json.loads(data),answer) if model=="claude" else gemini_verify(job,lock,data,answer)
                p.write(dest/"verification.json",verified)
                report(model)
                print(json.dumps(dict(provider=model,order=job["order"],pair=job["pair"],stage=job["stage"],**measure(model,answer))),flush=True)
            except BaseException as exc:
                p.write(dest/"failure.json",dict(ended=p.now(),error_type=type(exc).__name__))
                raise RuntimeError(model+" layout experiment stopped: "+type(exc).__name__) from None


def verify():
    lock=check()
    summaries={model:report(model) for model in MODELS}
    assert all(s["complete"] for s in summaries.values())
    transitions=[]
    for model in MODELS:
        actual={}
        for job in lock["jobs"]:
            dest=destination(model,job)
            answer,saved=p.read(dest/"answer.json"),p.read(dest/"verification.json")
            data=(OUT/"payloads"/job["pair"]/f"q{job['quarter']}_{model}.json").read_bytes()
            value=claude_verify(job,json.loads(data),answer) if model=="claude" else gemini_verify(job,lock,data,answer,saved["log"])
            assert value==saved and saved["passed"]
            record=p.read(dest/"request.json")
            assert record["payload_sha256"]==hashlib.sha256(data).hexdigest()
            if job["stage"]>1:assert record["seconds_since_previous_completion"]>=20
            if model=="claude":actual[job["pair"],job["stage"]]=p.read(dest/"actual_request.json")["body"]
            else:actual[job["pair"],job["stage"]]=c.load_log(saved["log"])[2]["request"]
        for pair in lock["pairs"]:
            name=pair["pair"]
            for q in (31,32):
                messages=p.read(OUT/"payloads"/name/f"q{q}_logical.json")
                source=p.read(p.PILOT/"gemini"/str(pair["source_seed"])/f"q{q}/request.json")["messages"]
                assert layout.reconstruct(messages)==p.public_data(source)
            old,new=[actual[name,stage] for stage in (2,3)]
            if model=="claude":
                system_same=old["system"]==new["system"]
                def visible(value):return [(m["role"],m["content"][0]["text"]) for m in value["messages"]]
            else:
                system_same=old["systemInstruction"]==new["systemInstruction"]
                def visible(value):return [(m["role"],m["parts"][0]["text"]) for m in value["contents"]]
            before,after=visible(old),visible(new)
            assert system_same and after[:len(before)-1]==before[:-1]
            assert before[-1][1].startswith(layout.CURRENT) and after[-1][1].startswith(layout.CURRENT)
            assert sum(text.startswith(layout.CURRENT) for _,text in after)==1
            assert all(text=="收到" for role,text in after if role in ("assistant","model"))
            transitions.append(dict(provider=model,pair=name,old_messages=len(before),new_messages=len(after),
                stable_prefix_message_count=len(before)-1,stable_prefix_exact=True,system_unchanged=True,
                only_one_current_state_tail=True,all_acknowledgments_fixed=True))
    result=dict(passed=True,checked=p.now(),actual_requests=16,actual_upstream_attempts=16,
        actual_visible_layout_verified=True,claude_cache_markers_verified=True,
        all_public_inputs_reconstruct_exactly=True,no_real_prior_answers_or_thought_signatures=True,
        original_frozen_files_and_pause_unchanged=True,excluded_from_governance=True,
        transitions=transitions,provider_results={model:s["first_new_quarter"] for model,s in summaries.items()},
        totals={k:sum(s["totals"][k] for s in summaries.values()) for k in ("input","output","cached","total")})
    p.write(OUT/"verification.json",result)
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("freeze","run","report","verify"))
    parser.add_argument("--model",choices=MODELS)
    args=parser.parse_args()
    if args.action in ("run","report"):
        if not args.model:parser.error("--model is required")
        {"run":run,"report":report}[args.action](args.model)
    else:{"freeze":freeze,"verify":verify}[args.action]()
