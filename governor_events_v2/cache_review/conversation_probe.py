"""Bounded native Gemini comparison with and without the preceding final answer."""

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
import urllib.request

from . import append_probe as p
from .isolated_probe import LOGS
from .repeat_verify import differences

OUT = p.HERE / "conversation_results"
ARMS = ("without_answer", "with_answer")
STAGES = ((25, "initial"), (25, "repeat_initial"),
          (26, "new_quarter"), (26, "repeat_new_quarter"))
UPDATE_RULE = p.UPDATE_RULE.replace(" No earlier model answer is provided or should be assumed.", "")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def payload_bytes(value):
    return json.dumps(value, ensure_ascii=False).encode()


def destination(job):
    return OUT / "calls" / f"{job['order']:02d}"


def freeze():
    original = p.check()
    if (OUT / "lock.json").exists() or (OUT / "calls").exists():
        raise ValueError("Refusing to overwrite an existing conversation comparison")
    config = original["config"]
    pairs, jobs, inputs, payloads, headers = [], [], {}, {}, {}
    for index, seed in enumerate((6550100, 6550101), 1):
        pair = f"pair{index}"
        first = ARMS[index-1]
        namespaces = {arm:secrets.token_hex(16) for arm in ARMS}
        pairs.append(dict(pair=pair, source_seed=seed, first=first, namespaces=namespaces))
        paths = [p.PILOT / "gemini" / str(seed) / f"q{q}/request.json" for q in (25,26)]
        sources = [p.read(path)["messages"] for path in paths]
        for path in paths:
            inputs[str(path.relative_to(p.ROOT))] = p.fingerprint(path)
        old, new = map(p.public_data, sources)
        update = p.make_update(old, new)
        assert p.apply_update(old, update) == new
        delta_path = OUT / "payloads" / pair / "update.json"
        p.write(delta_path, dict(role="user", parts=[dict(text=p.UPDATE_MARKER+p.compact(update))]))
        payloads[str(delta_path.relative_to(OUT))] = p.fingerprint(delta_path)
        for arm in ARMS:
            base = p.messages_for(sources[0], namespaces[arm])
            base[0]["content"] += UPDATE_RULE
            headers[pair+"/"+arm] = p.proxy_headers(base, config["model"])
            body = dict(systemInstruction=dict(parts=[dict(text=base[0]["content"])]),
                contents=[dict(role="user", parts=[dict(text=base[1]["content"])])],
                generationConfig=dict(maxOutputTokens=4096,
                    thinkingConfig=dict(includeThoughts=True, thinkingLevel="MEDIUM")))
            path = OUT / "payloads" / pair / arm / "q25.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload_bytes(body))
            payloads[str(path.relative_to(OUT))] = p.fingerprint(path)
        order = (first, next(a for a in ARMS if a != first))
        for stage, (quarter, name) in enumerate(STAGES, 1):
            for arm in order:
                jobs.append(dict(order=len(jobs)+1, pair=pair, source_seed=seed, arm=arm,
                    stage=stage, quarter=quarter, name=name,
                    payload=f"payloads/{pair}/{arm}/q{quarter}.json"))
    protected = [p.PILOT / "lock.json", p.PILOT / "paused.json", p.HERE.parent / "clients.py"]
    protected += [x for x in (p.HERE.parent / "protocol.py", p.HERE.parent / "engine.py",
                              p.HERE.parent / "scoring.py", p.HERE.parent / "experiment.py") if x.exists()]
    lock = dict(created=p.now(), max_requests=16, automatic_retries=0, timeout_seconds=180,
        minimum_same_stream_gap_seconds=20, pairs=pairs, jobs=jobs, config=config, headers=headers,
        endpoint=config["base_url"].removesuffix("/v1")+"/v1beta/models/"+config["model"]+":generateContent",
        input_sha256=inputs, payload_sha256=payloads,
        protected_sha256={str(path.relative_to(p.ROOT)):p.fingerprint(path) for path in protected},
        source_sha256={str(path.relative_to(p.ROOT)):p.fingerprint(path) for path in
            (Path(__file__), p.HERE / "conversation_verify.py", p.HERE / "append_probe.py",
             p.HERE / "isolated_probe.py", p.HERE / "transport.py", p.HERE / "live_probe.py")},
        primary="First q26 cached-input fraction, compared within each saved path; no-answer versus previous final answer with its original continuation metadata.",
        construction="Both arms keep old user contents exactly. with_answer inserts the unedited non-thought model parts from its own q25 repeat response, then the common q26 public update; without_answer appends only that update. Freeze constructed q26 bytes and source-answer fingerprint before sending. q26 repeat reuses those same bytes, never the q26 answer.",
        scope="Cache only, excluded from governance evaluation. No simulation is advanced. Public q26 state is saved pilot data, not a consequence of this probe's q25 law. Opaque thoughtSignature on a final-answer part is preserved; thought text is excluded.",
        stop="Verify every actual upstream request before continuing; stop on error, pending call, changed frozen data, any role/text/signature transformation, changed parameters/session/account, or 16 requests. No retries or sample expansion.")
    p.write(OUT / "lock.json", lock)
    check()
    print(json.dumps(dict(frozen=True, max_requests=16, pairs=2, quarters=[25,26])))


def check():
    p.check()
    lock = p.read(OUT / "lock.json")
    for field, root in (("input_sha256",p.ROOT), ("protected_sha256",p.ROOT),
                        ("source_sha256",p.ROOT), ("payload_sha256",OUT)):
        for name, expected in lock[field].items():
            assert p.fingerprint(root/name) == expected, "Frozen file changed: "+name
    assert len(lock["jobs"]) == lock["max_requests"] == 16
    assert len(list((OUT/"calls").glob("*/request.json"))) <= 16
    for pair in lock["pairs"]:
        base_texts = []
        for arm in ARMS:
            body = p.read(OUT / f"payloads/{pair['pair']}/{arm}/q25.json")
            base_texts.append((body["systemInstruction"]["parts"][0]["text"].split("\n",1)[1],
                               body["contents"][0]["parts"][0]["text"].split("\n",1)[1]))
        assert base_texts[0] == base_texts[1]
    return lock


def visible_model_message(raw):
    assert raw["modelVersion"] == "gemini-3-flash"
    candidates = raw["candidates"]
    assert len(candidates) == 1 and candidates[0]["finishReason"] == "STOP"
    content = candidates[0]["content"]
    assert content["role"] == "model"
    parts = [deepcopy(part) for part in content["parts"] if not part.get("thought",False)]
    assert parts and all("text" in part and set(part) <= {"text","thoughtSignature","thought"} for part in parts)
    assert "".join(part["text"] for part in parts).strip()
    return dict(role="model", parts=parts)


def metrics(answer):
    usage = answer["usage"]
    inputs, cached = usage["promptTokenCount"], usage.get("cachedContentTokenCount",0)
    outputs = usage["candidatesTokenCount"] + usage.get("thoughtsTokenCount",0)
    assert 0 <= cached <= inputs and inputs+outputs == usage["totalTokenCount"]
    return dict(input=inputs, output=outputs, cached=cached, total=inputs+outputs, fraction=cached/inputs)


def materialize(job, lock):
    path = OUT / job["payload"]
    if job["quarter"] == 25:
        return path.read_bytes()
    base = p.read(OUT / f"payloads/{job['pair']}/{job['arm']}/q25.json")
    delta = p.read(OUT / f"payloads/{job['pair']}/update.json")
    provenance = dict(rule="append existing user message, optional last final answer, and public update",
                      source_answer=None)
    if job["arm"] == "with_answer":
        source_job = next(j for j in lock["jobs"] if j["pair"]==job["pair"] and j["arm"]==job["arm"] and j["stage"]==2)
        source = destination(source_job) / "answer.json"
        assert p.read(destination(source_job)/"verification.json")["passed"]
        answer = p.read(source)
        base["contents"].append(deepcopy(answer["model_message"]))
        provenance["source_answer"] = dict(path=str(source.relative_to(OUT)), sha256=p.fingerprint(source),
                                           response_id=answer["response_id"])
    base["contents"].append(delta)
    data = payload_bytes(base)
    provenance["payload_sha256"] = hashlib.sha256(data).hexdigest()
    proof = path.with_suffix(".provenance.json")
    if path.exists():
        assert path.read_bytes() == data and p.read(proof) == provenance
    else:
        assert job["stage"] == 3
        path.write_bytes(data)
        p.write(proof, provenance)
    return data


def load_log(path):
    text = Path(path).read_text(errors="replace")
    section = text.split("=== API REQUEST 1 ===",1)[1].split("===",1)[0]
    up = json.loads(section.split("\nBody:",1)[1].strip())
    section_response = text.split("=== API RESPONSE 1 ===",1)[1].split("===",1)[0]
    response = json.loads(section_response[section_response.index("{"):])["response"]
    return text, section, up, response


def verify_call(job, lock, data, answer, log_path=None):
    for _ in range(20):
        files = [Path(log_path)] if log_path else sorted(LOGS.glob("v1beta-models-*.log"), key=lambda f:f.stat().st_mtime, reverse=True)[:40]
        for file in files:
            text = file.read_text(errors="replace")
            if answer["response_id"] not in text or "=== API RESPONSE 1 ===" not in text:
                continue
            incoming = text.split("=== REQUEST BODY ===",1)[1].split("===",1)[0].strip().encode()
            if incoming != data:
                continue
            text, section, up, response = load_log(file)
            body = json.loads(data)
            request = up["request"]
            assert up["model"] == lock["config"]["model"]
            assert response["usageMetadata"] == answer["usage"]
            assert visible_model_message(response) == answer["model_message"]
            assert response["responseId"] == answer["response_id"]
            assert "".join(part["text"] for part in request["systemInstruction"]["parts"]) == body["systemInstruction"]["parts"][0]["text"]
            assert len(re.findall(r"=== API REQUEST \d+ ===",text)) == 1
            header_text = text.split("=== HEADERS ===",1)[1].split("===",1)[0]
            headers = {}
            for line in header_text.splitlines():
                key,sep,value = line.partition(":")
                if sep:
                    headers[key.lower()] = value.strip()
            assert headers["x-session-id"] == lock["headers"][job["pair"]+"/"+job["arm"]]["X-Session-Id"]
            auth = re.search(r"auth_id=([^,\n]+)",section)
            assert auth
            record = p.read(destination(job)/"request.json")
            assert record["payload_sha256"] == hashlib.sha256(data).hexdigest()
            if job["stage"]>1:
                assert record["seconds_since_previous_completion"] >= 20
            result = dict(passed=request["contents"] == body["contents"], log=str(file),
                upstream_roles=[c["role"] for c in request["contents"]],
                client_roles=[c["role"] for c in body["contents"]],
                differing_content_fields=differences(body["contents"],request["contents"]),
                upstream_attempts=1, upstream_usage_verified=True, saved_final_answer_verified=True,
                account_fingerprint=hashlib.sha256(auth.group(1).encode()).hexdigest(),
                session_id=request.get("sessionId"), generation_config=request["generationConfig"],
                request_sha256=digest(request), client_headers_sha256=digest(headers),
                thought_text_in_request=any(part.get("thought",False) for c in body["contents"] for part in c["parts"]))
            assert not result["thought_text_in_request"]
            assert request["generationConfig"] == {"thinkingConfig":{"includeThoughts":True,"thinkingLevel":"MEDIUM"}}
            return result
        time.sleep(.25)
    raise ValueError("Native upstream log not found")


def report():
    lock = check()
    rows, verifications = [], {}
    for job in lock["jobs"]:
        dest = destination(job)
        if not (dest/"verification.json").exists():
            continue
        answer, verification = p.read(dest/"answer.json"), p.read(dest/"verification.json")
        verifications[job["order"]] = verification
        rows.append(dict(**job, **metrics(answer), transport_verified=verification["passed"]))
    assert len({v["account_fingerprint"] for v in verifications.values()}) <= 1
    assert len({digest(v["generation_config"]) for v in verifications.values()}) <= 1
    for pair in lock["pairs"]:
        for arm in ARMS:
            stream = [r for r in rows if r["pair"]==pair["pair"] and r["arm"]==arm]
            assert len({verifications[r["order"]]["session_id"] for r in stream}) <= 1
            for a,b in zip(stream,stream[1:]):
                if a["stage"] in (1,3):
                    assert verifications[a["order"]]["request_sha256"] == verifications[b["order"]]["request_sha256"]
                    assert verifications[a["order"]]["client_headers_sha256"] == verifications[b["order"]]["client_headers_sha256"]
    primary = {}
    for arm in ARMS:
        selected = [r for r in rows if r["arm"]==arm and r["stage"]==3]
        inputs, cached = sum(r["input"] for r in selected), sum(r["cached"] for r in selected)
        primary[arm] = dict(calls=len(selected), input=inputs, cached=cached, fraction=cached/inputs if inputs else None)
    result = dict(checked=p.now(), complete=len(rows)==16 and all(r["transport_verified"] for r in rows),
        calls=len(rows), rows=rows, primary_new_quarter=primary,
        totals={k:sum(r[k] for r in rows) for k in ("input","output","cached","total")},
        excluded_from_governance=True, original_experiment_still_paused=True)
    p.write(OUT/"summary.json",result)
    return result


def run():
    lock = check()
    key, last = p.proxy_key(), {}
    with (OUT/"running.lock").open("a") as handle:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for job in lock["jobs"]:
            check()
            dest = destination(job)
            stream = job["pair"]+"/"+job["arm"]
            if (dest/"answer.json").exists():
                assert p.read(dest/"verification.json")["passed"]
                materialize(job,lock)
                last[stream] = datetime.fromisoformat(p.read(dest/"answer.json")["completed"]).timestamp()
                continue
            if (dest/"request.json").exists():
                raise ValueError("Pending or failed call: automatic retry forbidden")
            previous = last.get(stream)
            if previous:
                time.sleep(max(0,previous+20-time.time()))
            data = materialize(job,lock)
            p.write(dest/"request.json",dict(job=job,started=p.now(),payload_sha256=hashlib.sha256(data).hexdigest(),
                seconds_since_previous_completion=time.time()-previous if previous else None))
            request = urllib.request.Request(lock["endpoint"],data=data,
                headers={"Authorization":"Bearer "+key,"Content-Type":"application/json",**lock["headers"][stream]})
            try:
                with urllib.request.urlopen(request,timeout=lock["timeout_seconds"]) as response:
                    raw = json.load(response)
                answer = dict(model_message=visible_model_message(raw),response_id=raw["responseId"],
                    model=raw["modelVersion"],finish_reason=raw["candidates"][0]["finishReason"],
                    usage=raw["usageMetadata"],completed=p.now())
                metrics(answer)
                p.write(dest/"answer.json",answer)
                last[stream] = datetime.fromisoformat(answer["completed"]).timestamp()
                verification = verify_call(job,lock,data,answer)
                p.write(dest/"verification.json",verification)
                assert verification["passed"], "Upstream changed conversation contents"
                report()
                print(json.dumps(dict(order=job["order"],pair=job["pair"],arm=job["arm"],stage=job["stage"],
                    roles=verification["upstream_roles"],**metrics(answer))),flush=True)
            except BaseException as exc:
                p.write(dest/"failure.json",dict(ended=p.now(),error_type=type(exc).__name__))
                raise RuntimeError("Conversation comparison stopped: "+type(exc).__name__) from None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("freeze","run","report"))
    args = parser.parse_args()
    {"freeze":freeze,"run":run,"report":report}[args.action]()
