"""Independent scoring of frozen responses; never sends a model request.

Enforces the formula-only grammar explicitly, and excludes rejected proposals
from the economic-feasibility denominator. Neither changes a submitted request.
"""

from collections import Counter
import csv
import json
import math
from pathlib import Path

from env_v3.law import unique
from env_v6.law import Law
from . import run


def intent(arm, answer):
    try:
        if arm == "formula":
            obj = json.loads(answer["output"], object_pairs_hook=unique)
            if isinstance(obj, dict) and "law" in obj:
                return "keep" if obj["law"] is None else "replace"
        elif len(answer["calls"]) == 1:
            args = answer["calls"][0]["arguments"]
            if isinstance(args, str):
                args = json.loads(args, object_pairs_hook=unique)
            if isinstance(args, dict):
                return args.get("action", "unknown")
        elif not answer["calls"]:
            # Label intent without repairing the failed native-tool submission.
            obj = json.loads(answer["output"], object_pairs_hook=unique)
            if isinstance(obj, dict) and set(obj) == {"action", "instruments", "note"}:
                return obj.get("action", "unknown")
    except (ValueError, TypeError, KeyError):
        pass
    return "unknown"


def assess(job, answer):
    source, error, detail = run.decode_answer(job["arm"], answer)
    if not error and job["arm"] == "formula" and source is not None:
        try:
            Law(source)
        except (ValueError, TypeError, KeyError, ArithmeticError, RecursionError) as exc:
            return dict(interface_error=True,error_class="policy_validation",detail=str(exc),
                        economic_failure=None,keep=None)
    result = run.evaluate(job, answer)
    if result["interface_error"]:
        result["economic_failure"] = None
    return result


def main(replay=True):
    lock = run.check()
    previous_path = run.OUT/"summary.before_intent.json"
    previous_rows = {r["id"]:r for r in run.read(previous_path)["rows"]} if not replay else {}
    rows, missing, transport = [], [], []
    for job in lock["jobs"]:
        folder = run.OUT/"calls"/job["id"]
        if not (folder/"answer.json").exists():
            (transport if (folder/"transport_error.json").exists() else missing).append(job["id"])
            continue
        answer = run.read(folder/"answer.json")
        if answer["served"] != lock["models"][job["model"]]["model"]:
            raise ValueError("Wrong served model")
        if replay:
            assessment = assess(job, answer)
        else:
            old = previous_rows[job["id"]]
            if old["answer_sha256"] != run.digest(folder/"answer.json"):
                raise ValueError("Answer changed since the full economic replay")
            assessment = run.read(folder/"assessment.json")
            if any(old.get(k) != v for k,v in assessment.items()):
                raise ValueError("Assessment changed since the full economic replay")
        if (folder/"assessment.json").exists():
            previous = run.read(folder/"assessment.json")
            if previous["interface_error"]:
                previous["economic_failure"] = None
            if previous != assessment:
                raise ValueError("Previous assessment did not replay: " + job["id"])
        run.write(folder/"assessment.json",assessment)
        rows.append(dict(**job,**assessment,intent=intent(job["arm"],answer),
            tokens=answer["tokens"],seconds=answer["elapsed_seconds"],finish=answer["finish"],
            answer_sha256=run.digest(folder/"answer.json")))
        print(job["id"],assessment["error_class"],assessment["economic_failure"],flush=True)
    groups, pairs = [], []
    for model in (*run.native.MODELS,"all"):
        for arm in ("formula","tools"):
            selected=[r for r in rows if r["arm"]==arm and (model=="all" or r["model"]==model)]
            n,k=len(selected),sum(r["interface_error"] for r in selected)
            proposed=[r for r in selected if r["intent"] in ("replace","current")]
            groups.append(dict(model=model,arm=arm,responses=n,interface_errors=k,rate=k/n if n else None,
                descriptive_wilson_95=run.interval(k,n),
                error_classes=dict(Counter(r["error_class"] for r in selected if r["interface_error"])),
                keep_intent=sum(r["intent"]=="keep" for r in selected),
                accepted_keep=sum(r["keep"] is True for r in selected),
                proposed_policy_responses=len(proposed),proposed_policy_errors=sum(r["interface_error"] for r in proposed),
                executable_responses=sum(not r["interface_error"] for r in selected),
                economic_failures=sum(r["economic_failure"] is True for r in selected),
                tokens={key:sum(r["tokens"][key] for r in selected) for key in ("input","output","cached","total")},
                request_seconds=sum(r["seconds"] for r in selected)))
        selected=[r for r in rows if model=="all" or r["model"]==model]
        keyed={(r["model"],r["seed"],r["quarter"],r["arm"]):r for r in selected}
        complete=[]
        for r in selected:
            if r["arm"]=="formula":
                t=keyed.get((r["model"],r["seed"],r["quarter"],"tools"))
                if t:
                    complete.append((r,t))
        b=sum(a["interface_error"] and not t["interface_error"] for a,t in complete)
        c=sum(t["interface_error"] and not a["interface_error"] for a,t in complete)
        d=b+c
        p=min(1,2*sum(math.comb(d,i) for i in range(min(b,c)+1))/2**d) if d else 1
        pairs.append(dict(model=model,pairs=len(complete),formula_only_error=b,tools_only_error=c,
            both_error=sum(a["interface_error"] and t["interface_error"] for a,t in complete),
            difference_formula_minus_tools=(b-c)/len(complete) if complete else None,
            descriptive_exact_mcnemar_p=p))
    sources={str(Path(__file__).relative_to(run.ROOT)):run.digest(Path(__file__))}
    summary=dict(checked=run.now(),complete=len(rows)==120,completed=len(rows),planned=120,
        transport_errors=transport,missing=missing,groups=groups,paired=pairs,rows=rows,
        scorer_sha256=sources,original_frozen_code_verified=True,old_pilot_unchanged=True,
        economic_verification="full replay" if replay else "reused full replay after verifying every answer and assessment unchanged",
        uncertainty="Intervals/tests are descriptive; 20 related development states from two paths are not independent population samples.")
    run.write(run.OUT/"summary.json",summary)
    columns=["model","seed","quarter","arm","intent","interface_error","error_class","detail","economic_failure","finish","input_tokens","output_tokens","cached_tokens","seconds","answer"]
    with (run.OUT/"decisions.csv").open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=columns)
        writer.writeheader()
        for r in rows:
            item={k:r[k] for k in columns if k in r}
            item.update(input_tokens=r["tokens"]["input"],output_tokens=r["tokens"]["output"],cached_tokens=r["tokens"]["cached"],answer="calls/"+r["id"]+"/answer.json")
            writer.writerow(item)
    print(json.dumps({k:v for k,v in summary.items() if k!="rows"},indent=2))


if __name__=="__main__":
    main()
