"""Matched native requests comparing an actual prior answer with a fixed acknowledgment."""

import argparse
from copy import deepcopy
from datetime import datetime
import fcntl
import hashlib
import json
from pathlib import Path
import re
import secrets
import time
import urllib.error
import urllib.request

from . import conversation_probe as c

p = c.p
OUT = p.HERE / "acknowledgment_results"
ARMS = ("acknowledgment", "original")


def destination(job):
    return OUT / "calls" / f"{job['order']:02d}"


def without_signature(body):
    result = deepcopy(body)
    for content in result["contents"]:
        for part in content["parts"]:
            part.pop("thoughtSignature", None)
    return result


def freeze():
    original = c.check()
    if (OUT/"lock.json").exists() or (OUT/"calls").exists():
        raise ValueError("Existing acknowledgment experiment must not be overwritten")
    config = original["config"]
    pairs, jobs, inputs, payloads, headers = [], [], {}, {}, {}
    for index, seed in enumerate((6550100,6550101),1):
        pair, namespace = f"pair{index}", secrets.token_hex(16)
        first = ARMS[index-1]
        pairs.append(dict(pair=pair,source_seed=seed,namespace=namespace,first=first))
        paths = [p.PILOT/"gemini"/str(seed)/f"q{q}/request.json" for q in (29,30)]
        messages = [p.read(path)["messages"] for path in paths]
        for path in paths:
            inputs[str(path.relative_to(p.ROOT))] = p.fingerprint(path)
        old,new = map(p.public_data,messages)
        update = p.make_update(old,new)
        assert p.apply_update(old,update)==new
        base = p.messages_for(messages[0],namespace)
        base[0]["content"] += c.UPDATE_RULE
        headers[pair] = p.proxy_headers(base,config["model"])
        body = dict(systemInstruction=dict(parts=[dict(text=base[0]["content"])]),
            contents=[dict(role="user",parts=[dict(text=base[1]["content"])])],
            generationConfig=dict(maxOutputTokens=4096,thinkingConfig=dict(includeThoughts=True,thinkingLevel="MEDIUM")))
        root = OUT/"payloads"/pair
        root.mkdir(parents=True,exist_ok=True)
        (root/"q29.json").write_bytes(c.payload_bytes(body))
        p.write(root/"update.json",dict(role="user",parts=[dict(text=p.UPDATE_MARKER+p.compact(update))]))
        for name in ("q29.json","update.json"):
            payloads[str((root/name).relative_to(OUT))] = p.fingerprint(root/name)
        for stage in (1,2):
            jobs.append(dict(order=len(jobs)+1,pair=pair,source_seed=seed,arm="shared",stage=stage,
                name="initial" if stage==1 else "repeat_initial",quarter=29,payload=f"payloads/{pair}/q29.json"))
        order = (first,next(a for a in ARMS if a!=first))
        for stage in (3,4):
            for arm in order:
                jobs.append(dict(order=len(jobs)+1,pair=pair,source_seed=seed,arm=arm,stage=stage,
                    name="new_quarter" if stage==3 else "repeat_new_quarter",quarter=30,
                    payload=f"payloads/{pair}/q30_{arm}.json"))
    lock = dict(created=p.now(),max_requests=12,automatic_retries=0,timeout_seconds=180,
        minimum_same_pair_gap_seconds=20,config=config,pairs=pairs,jobs=jobs,headers=headers,
        endpoint=original["endpoint"],input_sha256=inputs,payload_sha256=payloads,
        protected_sha256=original["protected_sha256"],source_sha256={
            str(Path(__file__).relative_to(p.ROOT)):p.fingerprint(Path(__file__)),
            str((p.HERE/"conversation_probe.py").relative_to(p.ROOT)):p.fingerprint(p.HERE/"conversation_probe.py")},
        primary="First q30 request per arm: actual prior final answer versus literal Chinese acknowledgment 收到. Both preserve model role and omit thoughtSignature. Pair1 acknowledgment first; pair2 original answer first.",
        construction="Both q30 variants derive from the same q29 repeat response. Strip thoughtSignature from the prior final answer for both arms. Keep that answer in original; replace its single text part by exactly 收到 in acknowledgment. Same user messages, model role, part boundary, headers and parameters. Freeze both payloads before either call; never feed q30 answers back.",
        order_caveat="The two arms share one namespace and cache history so all public text is identical; only the model-message text differs. The second q30 request may benefit from the first. Report first-served and second-served results separately; counterbalancing two paths does not eliminate all carryover.",
        scope="Synthetic-dialogue cache diagnostic only. The fixed model message 收到 is deliberately constructed, not the real preceding model output. Neither arm includes thoughtSignature or thought text. Do not advance simulation or use outputs in governance scoring.",
        stop="Stop on any failure, unresolved request, changed frozen data, more than 12 requests, unexpected alteration of the planned visible input, proxy insertion of a signature, or generation/session/account change. No retry, proxy changes, or bypass of server validation.")
    p.write(OUT/"lock.json",lock)
    check()
    print(json.dumps(dict(frozen=True,max_requests=12,pairs=2,quarters=[29,30])))


def check():
    c.check()
    lock = p.read(OUT/"lock.json")
    for field,root in (("input_sha256",p.ROOT),("protected_sha256",p.ROOT),
                       ("source_sha256",p.ROOT),("payload_sha256",OUT)):
        for name,digest in lock[field].items():
            assert p.fingerprint(root/name)==digest, "Frozen file changed: "+name
    assert len(lock["jobs"])==lock["max_requests"]==12
    assert len(list((OUT/"calls").glob("*/request.json")))<=12
    return lock


def model_variants(message):
    assert message["role"]=="model" and len(message["parts"])==1
    original=without_signature({"contents":[message]})["contents"][0]
    assert isinstance(original["parts"][0]["text"],str)
    assert original["parts"][0]["text"].strip() and original["parts"][0]["text"]!="收到"
    assert not original["parts"][0].get("thought",False)
    acknowledgment=deepcopy(original)
    acknowledgment["parts"][0]["text"]="收到"
    assert c.differences(acknowledgment,original)==[".parts[0].text"]
    return dict(acknowledgment=acknowledgment,original=original)


def materialize(job,lock):
    if job["quarter"]==29:
        return (OUT/job["payload"]).read_bytes()
    source_job=next(j for j in lock["jobs"] if j["pair"]==job["pair"] and j["stage"]==2)
    source=destination(source_job)/"answer.json"
    assert p.read(destination(source_job)/"verification.json")["passed"]
    variants=model_variants(p.read(source)["model_message"])
    bodies={}
    for arm in ARMS:
        body=p.read(OUT/f"payloads/{job['pair']}/q29.json")
        body["contents"].extend([variants[arm],p.read(OUT/f"payloads/{job['pair']}/update.json")])
        assert not any("thoughtSignature" in part for message in body["contents"] for part in message["parts"])
        bodies[arm]=body
    changed=c.differences(bodies["acknowledgment"],bodies["original"])
    assert changed==[".contents[1].parts[0].text"]
    provenance=dict(source_answer=str(source.relative_to(OUT)),source_answer_sha256=p.fingerprint(source),
        source_response_id=p.read(source)["response_id"],only_differing_fields=changed,
        fixed_acknowledgment="收到",both_omit_thought_signature=True,payload_sha256={})
    for arm,body in bodies.items():
        path=OUT/f"payloads/{job['pair']}/q30_{arm}.json"
        data=c.payload_bytes(body)
        if path.exists():
            assert path.read_bytes()==data
        else:
            assert job["stage"]==3
            path.write_bytes(data)
        provenance["payload_sha256"][arm]=hashlib.sha256(data).hexdigest()
    proof=OUT/f"payloads/{job['pair']}/q30_provenance.json"
    if proof.exists():
        assert p.read(proof)==provenance
    else:
        p.write(proof,provenance)
    return (OUT/job["payload"]).read_bytes()


def verify_call(job,lock,data,answer,log_path=None):
    for _ in range(20):
        files = [Path(log_path)] if log_path else sorted(c.LOGS.glob("v1beta-models-*.log"),key=lambda f:f.stat().st_mtime,reverse=True)[:40]
        for file in files:
            text = file.read_text(errors="replace")
            if answer["response_id"] not in text or "=== API RESPONSE 1 ===" not in text:
                continue
            incoming = text.split("=== REQUEST BODY ===",1)[1].split("===",1)[0].strip().encode()
            if incoming!=data:
                continue
            text,section,up,response = c.load_log(file)
            request,body = up["request"],json.loads(data)
            assert up["model"]==lock["config"]["model"]
            assert c.visible_model_message(response)==answer["model_message"]
            assert response["responseId"]==answer["response_id"] and response["usageMetadata"]==answer["usage"]
            assert "".join(x["text"] for x in request["systemInstruction"]["parts"])==body["systemInstruction"]["parts"][0]["text"]
            assert len(re.findall(r"=== API REQUEST \d+ ===",text))==1
            headers = {}
            for line in text.split("=== HEADERS ===",1)[1].split("===",1)[0].splitlines():
                key,sep,value=line.partition(":")
                if sep:
                    headers[key.lower()]=value.strip()
            assert headers["x-session-id"]==lock["headers"][job["pair"]]["X-Session-Id"]
            auth = re.search(r"auth_id=([^,\n]+)",section)
            assert auth
            record=p.read(destination(job)/"request.json")
            assert record["payload_sha256"]==hashlib.sha256(data).hexdigest()
            if job["stage"]>1:
                assert record["seconds_since_previous_completion"]>=20
            expected_roles=["user"] if job["quarter"]==29 else ["user","model","user"]
            assert [x["role"] for x in request["contents"]]==expected_roles
            assert not any(part.get("thought",False) for x in request["contents"] for part in x["parts"])
            assert request["generationConfig"]=={"thinkingConfig":{"includeThoughts":True,"thinkingLevel":"MEDIUM"}}
            signatures=sum("thoughtSignature" in part for x in request["contents"] for part in x["parts"])
            return dict(passed=request["contents"]==body["contents"] and signatures==0,log=str(file),
                upstream_roles=expected_roles,upstream_signature_fields=signatures,
                differing_content_fields=c.differences(body["contents"],request["contents"]),
                upstream_attempts=1,all_visible_text_verified=without_signature(request)["contents"]==without_signature(body)["contents"],
                upstream_usage_verified=True,saved_answer_verified=True,
                account_fingerprint=hashlib.sha256(auth.group(1).encode()).hexdigest(),
                session_id=request.get("sessionId"),generation_config=request["generationConfig"],
                request_sha256=c.digest(request),
                client_headers_sha256=c.digest({k:v for k,v in headers.items() if k!="content-length"}))
        time.sleep(.25)
    raise ValueError("Upstream log not found")


def report():
    lock=check()
    rows,verifications=[],{}
    for job in lock["jobs"]:
        dest=destination(job)
        if not (dest/"verification.json").exists():
            continue
        answer,v=p.read(dest/"answer.json"),p.read(dest/"verification.json")
        verifications[job["order"]]=v
        rows.append(dict(**job,**c.metrics(answer),transport_verified=v["passed"],
                         upstream_signature_fields=v["upstream_signature_fields"]))
    assert len({v["account_fingerprint"] for v in verifications.values()})<=1
    assert len({c.digest(v["generation_config"]) for v in verifications.values()})<=1
    for pair in lock["pairs"]:
        selected=[r for r in rows if r["pair"]==pair["pair"]]
        assert len({verifications[r["order"]]["session_id"] for r in selected})<=1
        assert len({verifications[r["order"]]["client_headers_sha256"] for r in selected if r["quarter"]==30})<=1
        for arm in ("shared",*ARMS):
            stream=[r for r in selected if r["arm"]==arm]
            if len(stream)==2:
                assert verifications[stream[0]["order"]]["request_sha256"]==verifications[stream[1]["order"]]["request_sha256"]
    primary={}
    for arm in ARMS:
        selected=[r for r in rows if r["arm"]==arm and r["stage"]==3]
        inputs,cached=sum(r["input"] for r in selected),sum(r["cached"] for r in selected)
        primary[arm]=dict(calls=len(selected),input=inputs,cached=cached,fraction=cached/inputs if inputs else None)
    result=dict(checked=p.now(),complete=len(rows)==12 and all(r["transport_verified"] for r in rows),
        requests_attempted=len(list((OUT/"calls").glob("*/request.json"))),verified_calls=len(rows),rows=rows,
        primary_new_quarter=primary,totals={k:sum(r[k] for r in rows) for k in ("input","output","cached","total")},
        shared_prefix_order_caveat=lock["order_caveat"],excluded_from_governance=True,original_experiment_still_paused=True)
    p.write(OUT/"summary.json",result)
    return result


def run():
    lock=check()
    key,last=p.proxy_key(),{}
    with (OUT/"running.lock").open("a") as handle:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for job in lock["jobs"]:
            check()
            dest=destination(job)
            if (dest/"answer.json").exists():
                assert p.read(dest/"verification.json")["passed"]
                materialize(job,lock)
                last[job["pair"]]=datetime.fromisoformat(p.read(dest/"answer.json")["completed"]).timestamp()
                continue
            if (dest/"request.json").exists():
                raise ValueError("Pending or failed call; no automatic retry")
            previous=last.get(job["pair"])
            if previous:
                time.sleep(max(0,previous+20-time.time()))
            data=materialize(job,lock)
            p.write(dest/"request.json",dict(job=job,started=p.now(),payload_sha256=hashlib.sha256(data).hexdigest(),
                seconds_since_previous_completion=time.time()-previous if previous else None))
            request=urllib.request.Request(lock["endpoint"],data=data,
                headers={"Authorization":"Bearer "+key,"Content-Type":"application/json",**lock["headers"][job["pair"]]})
            try:
                with urllib.request.urlopen(request,timeout=lock["timeout_seconds"]) as response:
                    raw=json.load(response)
                answer=dict(model_message=c.visible_model_message(raw),response_id=raw["responseId"],
                    model=raw["modelVersion"],finish_reason=raw["candidates"][0]["finishReason"],
                    usage=raw["usageMetadata"],completed=p.now())
                c.metrics(answer)
                p.write(dest/"answer.json",answer)
                last[job["pair"]]=datetime.fromisoformat(answer["completed"]).timestamp()
                verification=verify_call(job,lock,data,answer)
                p.write(dest/"verification.json",verification)
                assert verification["passed"], "Proxy changed acknowledgment treatment"
                report()
                print(json.dumps(dict(order=job["order"],pair=job["pair"],arm=job["arm"],stage=job["stage"],
                    upstream_signature_fields=verification["upstream_signature_fields"],**c.metrics(answer))),flush=True)
            except BaseException as exc:
                failure=dict(ended=p.now(),error_type=type(exc).__name__)
                if isinstance(exc,urllib.error.HTTPError):
                    failure["http_status"]=exc.code
                p.write(dest/"failure.json",failure)
                raise RuntimeError("Acknowledgment comparison stopped: "+type(exc).__name__) from None


def verify():
    lock=check()
    summary=report()
    assert summary["complete"]
    upstream={}
    for job in lock["jobs"]:
        dest=destination(job)
        answer,saved=p.read(dest/"answer.json"),p.read(dest/"verification.json")
        assert saved==verify_call(job,lock,materialize(job,lock),answer,saved["log"]) and saved["passed"]
        assert saved["upstream_signature_fields"]==0
        _,_,up,_=c.load_log(saved["log"])
        upstream[job["pair"],job["arm"],job["stage"]]=up
    comparisons,repeats=[],[]
    for pair in lock["pairs"]:
        name=pair["pair"]
        old=upstream[name,"shared",2]["request"]
        acknowledgment,original=[upstream[name,arm,3]["request"] for arm in ARMS]
        adjusted=deepcopy(original)
        adjusted["contents"][1]["parts"][0]["text"]="收到"
        assert {k:v for k,v in adjusted.items() if k!="labels"}=={k:v for k,v in acknowledgment.items() if k!="labels"}
        changed=c.differences(acknowledgment,original)
        assert ".contents[1].parts[0].text" in changed
        assert all(x==".contents[1].parts[0].text" or x.startswith(".labels.") for x in changed)
        assert acknowledgment["contents"][:1]==original["contents"][:1]==old["contents"]
        assert [x["role"] for x in acknowledgment["contents"]]==["user","model","user"]
        source_job=next(j for j in lock["jobs"] if j["pair"]==name and j["stage"]==2)
        variants=model_variants(p.read(destination(source_job)/"answer.json")["model_message"])
        assert original["contents"][1]==variants["original"]
        assert acknowledgment["contents"][1]==variants["acknowledgment"]
        old_public,new_public=[p.public_data(p.read(p.PILOT/"gemini"/str(pair["source_seed"])/f"q{q}/request.json")["messages"]) for q in (29,30)]
        delta_text=acknowledgment["contents"][-1]["parts"][0]["text"]
        assert delta_text.startswith(p.UPDATE_MARKER)
        assert p.apply_update(old_public,json.loads(delta_text[len(p.UPDATE_MARKER):]))==new_public
        comparisons.append(dict(pair=name,first=pair["first"],differing_upstream_fields=changed,
            all_upstream_fields_except_model_text_identical=adjusted==acknowledgment,
            proxy_label_differences=c.differences(acknowledgment.get("labels"),original.get("labels")),
            same_public_and_system_text=True,old_message_preserved=True,public_update_exact=True,
            fixed_acknowledgment_exact=True,both_signature_fields_absent=True,
            step_index_acknowledgment=acknowledgment.get("labels",{}).get("last_step_index"),
            step_index_original=original.get("labels",{}).get("last_step_index")))
        for arm in ("shared",*ARMS):
            stages=(1,2) if arm=="shared" else (3,4)
            a,b=[upstream[name,arm,s] for s in stages]
            assert a["request"]==b["request"]
            repeats.append(dict(pair=name,arm=arm,differing_fields=c.differences(a,b)))
    result=dict(passed=True,checked=p.now(),actual_requests=12,actual_upstream_attempts=12,unique_accounts=1,
        all_usage_verified=True,all_model_parameters_and_sessions_verified=True,
        fixed_acknowledgment_verified_at_upstream=True,both_arms_have_no_thought_signature=True,
        no_thought_text_in_requests=True,original_frozen_files_and_pause_unchanged=True,excluded_from_governance=True,
        comparisons=comparisons,repeats=repeats,order_caveat=lock["order_caveat"])
    p.write(OUT/"verification.json",result)
    print(json.dumps({k:v for k,v in result.items() if k!="repeats"},indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("freeze","run","report","verify"))
    args=parser.parse_args()
    {"freeze":freeze,"run":run,"report":report,"verify":verify}[args.action]()
