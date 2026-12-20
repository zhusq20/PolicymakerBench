"""Append 60 native-formula requests without changing the first 120 responses."""

import argparse
from collections import Counter
import csv
import json
import math
from pathlib import Path
import uuid

from env_v3.law import unique
from ...protocol import DATA_MARKER
from .. import native, run as previous, score as previous_score

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
ARM = "structured_formula"
TOOL_NAME = "submit_policy"


def formula_schema():
    law = dict(type="object", properties={
        name:dict(type="string") for name in ("purchase","employer","person","owner","fund")},
        required=["purchase","employer","person","owner"], additionalProperties=False)
    return dict(type="object", properties={
        "law":dict(anyOf=[law,dict(type="null")],description="Complete formula law, or null to keep the current law."),
        "note":dict(type="string",description="Public explanation, approximately 100-150 English words; no private deliberation.")},
        required=["law","note"], additionalProperties=False)


def messages_for(original):
    task, raw = original[1]["content"].split(DATA_MARKER,1)
    old = "Return only one JSON object with exactly two keys, `law` and `note`. Do not wrap it\nin Markdown."
    new = ("Call submit_policy exactly once, with exactly two arguments, `law` and `note`. "
           "Do not return a standalone JSON answer, Markdown, or text outside the call.")
    if task.count(old)!=1 or task.count("Example of the current additional law:")!=1:
        raise ValueError("Unexpected original formula task")
    updated = task.replace(old,new).replace("Example of the current additional law:",
        "Example arguments to submit_policy for the current additional law:")
    source_system = original[0]["content"]
    old_system = "Do not call tools or request trial simulations. Return only the specified JSON object, with an executable law and a short public explanation in English."
    new_system = "Call only submit_policy exactly once. Do not request trial simulations. Submit the specified formula law and a short public explanation in English as its arguments."
    if source_system.count(old_system)!=1:
        raise ValueError("Unexpected original formula system message")
    messages = [dict(role="system",content=source_system.replace(old_system,new_system)),
                dict(role="user",content=updated+DATA_MARKER+raw)]
    # All substantive task text is identical, not just a matching parsed field table.
    restored = updated.replace(new,old).replace(
        "Example arguments to submit_policy for the current additional law:","Example of the current additional law:")
    if restored!=task:
        raise ValueError("Formula instructions changed beyond submission format")
    return messages


def payload(config,messages,identity):
    # Reuse exactly the native invocation mode, output budget and layout of the
    # existing instrument arm; replace only the tool's description and arguments.
    body = native.payload(config,messages,identity,"tools")
    description = "Submit one complete policy using self-written formulas. No trial execution or additional model turn."
    if config["provider"]=="codex":
        declaration = body["tools"][0]
        declaration["parameters"]=formula_schema()
    elif config["provider"]=="claude":
        declaration = body["tools"][0]
        declaration["input_schema"]=formula_schema()
    else:
        declaration = body["tools"][0]["functionDeclarations"][0]
        declaration["parametersJsonSchema"]=formula_schema()
    declaration["description"]=description
    return body


def unwrap(answer):
    """Validate native envelope, then hand unchanged law/note to the old validator."""
    calls = answer.get("calls",[])
    if len(calls)!=1 or calls[0].get("name")!=TOOL_NAME or answer.get("output","").strip():
        raise ValueError("Expected one submit_policy call and no text answer")
    args = calls[0].get("arguments")
    if isinstance(args,str):
        args=json.loads(args,object_pairs_hook=unique)
    if not isinstance(args,dict) or set(args)!={"law","note"} or not isinstance(args["note"],str):
        raise ValueError("Expected law and public note")
    return dict(output=json.dumps(args,separators=(",",":")),calls=[])


def assess(job,answer):
    try:
        translated=unwrap(answer)
    except (ValueError,TypeError,KeyError,RecursionError) as exc:
        return dict(interface_error=True,error_class="format",detail=str(exc)[:400],economic_failure=None,keep=None)
    return previous_score.assess(dict(job,arm="formula"),translated)


def intent(answer):
    try:
        calls=answer.get("calls",[])
        args=calls[0].get("arguments") if len(calls)==1 else answer.get("output","") if not calls else None
        if isinstance(args,str):
            args=json.loads(args,object_pairs_hook=unique)
        if isinstance(args,dict) and "law" in args:
            return "keep" if args["law"] is None else "replace"
    except (ValueError,TypeError,KeyError):
        pass
    return "unknown"


def freeze():
    old=previous.check()
    baseline=previous.read(previous.OUT/"summary.json")
    if not baseline["complete"] or baseline["completed"]!=120:
        raise ValueError("First two arms must be complete")
    if OUT.exists():
        raise ValueError("Never overwrite an existing third arm")
    protected_files=list(previous.OUT.rglob("*"))+list(previous.HERE.glob("*.py"))+list(previous.HERE.glob("*.md"))
    protected={str(p.relative_to(previous.ROOT)):previous.digest(p) for p in protected_files if p.is_file()}
    jobs=[]
    batch=str(uuid.uuid4())
    for model,config in old["models"].items():
        if config!=native.MODELS[model]:
            raise ValueError("Model config changed")
        identities={seed:str(uuid.uuid4()) for seed in old["seeds"]}
        source_jobs=[j for j in old["jobs"] if j["model"]==model and j["arm"]=="formula"]
        for index,source_job in enumerate(source_jobs,1):
            saved=previous.read(previous.OUT/"payloads"/(source_job["id"]+".json"))
            original=saved["messages"]
            job=dict(model=model,seed=source_job["seed"],quarter=source_job["quarter"],arm=ARM,
                order=index,identity=identities[source_job["seed"]],batch=batch,previous_formula_id=source_job["id"])
            job["id"]=f"{model}/{job['seed']}/q{job['quarter']:02}"
            messages=messages_for(original)
            if messages[1]["content"].split(DATA_MARKER,1)[1]!=original[1]["content"].split(DATA_MARKER,1)[1]:
                raise ValueError("Public input differs")
            body=payload(config,messages,job["identity"])
            previous.write(OUT/"payloads"/(job["id"]+".json"),dict(job=job,config=config,messages=messages,native_body=body))
            jobs.append(job)
    sources={str(p.relative_to(previous.ROOT)):previous.digest(p) for p in HERE.glob("*.py")}
    lock=dict(created=previous.now(),batch=batch,models=old["models"],jobs=jobs,seeds=old["seeds"],quarters=old["quarters"],
        maximum_requests=60,automatic_retries=0,previous_requests=120,
        primary="Same first-response format/grammar/parameter/runtime error definition as the first two arms.",
        manipulation="Only formula submission changes: raw JSON law/note -> one native submit_policy(law,note) call. Formula grammar, fields, bounds and economic engine unchanged.",
        native_settings="Same native tools auto choice, no strict decoding, medium effort and 4096 output token limit as the old instrument arm.",
        inputs="Exactly the same complete public inputs, formula task and original state order for every model. Only submission instructions and tool schema change; fresh arm-specific cache identities.",
        comparison="Compare paired public states with preserved prior formula and library answers. Third arm collected later, not randomized/interleaved in time with original arms.",
        limitation="20 related development states per model; one sample per arm/state/model; batch-time and sampling variation remain. No full-term quality claim.",
        public_input_exact=True,formula_grammar_unchanged=True,source_sha256=sources,protected_previous_sha256=protected,
        payload_sha256={str(p.relative_to(OUT)):previous.digest(p) for p in (OUT/"payloads").rglob("*.json")})
    previous.write(OUT/"lock.json",lock)
    print(json.dumps(dict(frozen=True,new_requests=60,comparison_total=180)))


def check():
    previous.check()
    lock=previous.read(OUT/"lock.json")
    for group,root in (("source_sha256",previous.ROOT),("protected_previous_sha256",previous.ROOT),("payload_sha256",OUT)):
        for path,value in lock[group].items():
            if previous.digest(root/path)!=value:
                raise ValueError("Frozen file changed: "+path)
    return lock


def collect(model):
    lock=check()
    for job in (j for j in lock["jobs"] if j["model"]==model):
        check()
        folder=OUT/"calls"/job["id"]
        if (folder/"answer.json").exists():
            continue
        if (folder/"request.json").exists():
            raise ValueError("Unanswered request; no automatic retry")
        saved=previous.read(OUT/"payloads"/(job["id"]+".json"))
        previous.write(folder/"request.json",dict(started=previous.now(),**saved))
        try:
            answer=native.request(saved["config"],saved["native_body"],"structured-formula-"+job["identity"])
        except Exception as exc:
            previous.write(folder/"transport_error.json",dict(at=previous.now(),detail=str(exc)[:1800]))
            raise
        previous.write(folder/"answer.json",answer)
        if answer["served"]!=saved["config"]["model"]:
            raise ValueError("Served model changed; saved response and stopped")
        print(json.dumps(dict(job=job["id"],finish=answer["finish"],tokens=answer["tokens"]["total"],
            seconds=round(answer["elapsed_seconds"],2))),flush=True)


def paired(rows,first,second,model):
    selected=[r for r in rows if model=="all" or r["model"]==model]
    lookup={(r["model"],r["seed"],r["quarter"],r["arm"]):r for r in selected}
    pairs=[]
    for row in selected:
        if row["arm"]==first:
            other=lookup.get((row["model"],row["seed"],row["quarter"],second))
            if other:
                pairs.append((row,other))
    b=sum(a["interface_error"] and not c["interface_error"] for a,c in pairs)
    c=sum(c["interface_error"] and not a["interface_error"] for a,c in pairs)
    n=b+c
    p=min(1,2*sum(math.comb(n,i) for i in range(min(b,c)+1))/2**n) if n else 1
    return dict(model=model,first=first,second=second,pairs=len(pairs),first_only_error=b,second_only_error=c,
        both_error=sum(a["interface_error"] and c["interface_error"] for a,c in pairs),
        difference_first_minus_second=(b-c)/len(pairs) if pairs else None,descriptive_exact_mcnemar_p=p)


def score():
    lock=check()
    baseline=previous.read(previous.OUT/"summary.json")
    rows=[dict(r,answer_path=str((previous.OUT/"calls"/r["id"]/"answer.json").relative_to(previous.ROOT))) for r in baseline["rows"]]
    missing,transport=[],[]
    for job in lock["jobs"]:
        folder=OUT/"calls"/job["id"]
        if not (folder/"answer.json").exists():
            (transport if (folder/"transport_error.json").exists() else missing).append(job["id"])
            continue
        answer=previous.read(folder/"answer.json")
        if answer["served"]!=lock["models"][job["model"]]["model"]:
            raise ValueError("Wrong served model")
        assessment=assess(job,answer)
        if (folder/"assessment.json").exists() and previous.read(folder/"assessment.json")!=assessment:
            raise ValueError("Assessment does not replay")
        previous.write(folder/"assessment.json",assessment)
        rows.append(dict(**job,**assessment,intent=intent(answer),tokens=answer["tokens"],
            seconds=answer["elapsed_seconds"],finish=answer["finish"],answer_sha256=previous.digest(folder/"answer.json"),
            answer_path=str((folder/"answer.json").relative_to(previous.ROOT))))
        print(job["id"],assessment["error_class"],assessment["economic_failure"],flush=True)
    groups=[]
    for model in (*native.MODELS,"all"):
        for arm in ("formula",ARM,"tools"):
            selected=[r for r in rows if r["arm"]==arm and (model=="all" or r["model"]==model)]
            n,k=len(selected),sum(r["interface_error"] for r in selected)
            proposed=[r for r in selected if r["intent"] in ("replace","current")]
            groups.append(dict(model=model,arm=arm,responses=n,interface_errors=k,rate=k/n if n else None,
                error_classes=dict(Counter(r["error_class"] for r in selected if r["interface_error"])),
                descriptive_wilson_95=previous.interval(k,n),keep_intent=sum(r["intent"]=="keep" for r in selected),
                accepted_keep=sum(r["keep"] is True for r in selected),proposed_policy_responses=len(proposed),
                proposed_policy_errors=sum(r["interface_error"] for r in proposed),
                executable_responses=sum(not r["interface_error"] for r in selected),
                economic_failures=sum(r["economic_failure"] is True for r in selected),
                tokens={key:sum(r["tokens"][key] for r in selected) for key in ("input","output","cached","total")}))
    comparisons=[paired(rows,a,b,m) for m in (*native.MODELS,"all")
        for a,b in (("formula",ARM),(ARM,"tools"),("formula","tools"))]
    summary=dict(checked=previous.now(),new_responses=len(rows)-120,comparison_responses=len(rows),
        complete=len(rows)==180,transport_errors=transport,missing=missing,groups=groups,paired=comparisons,rows=rows,
        previous_batch_unchanged=True,original_pilot_unchanged=True,
        limitation=lock["limitation"],batch_time_caveat=lock["comparison"])
    previous.write(OUT/"summary.json",summary)
    columns=["model","seed","quarter","arm","intent","interface_error","error_class","detail","economic_failure","finish","input_tokens","output_tokens","cached_tokens","answer_path"]
    with (OUT/"decisions.csv").open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=columns)
        writer.writeheader()
        for r in rows:
            item={k:r[k] for k in columns if k in r}
            item.update(input_tokens=r["tokens"]["input"],output_tokens=r["tokens"]["output"],cached_tokens=r["tokens"]["cached"])
            writer.writerow(item)
    print(json.dumps({k:v for k,v in summary.items() if k!="rows"},indent=2))
    return summary


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("freeze","collect","score"))
    parser.add_argument("--model",choices=native.MODELS)
    args=parser.parse_args()
    if args.action=="freeze":
        freeze()
    elif args.action=="collect":
        if not args.model:
            parser.error("collect requires --model")
        collect(args.model)
    else:
        score()


if __name__=="__main__":
    main()
