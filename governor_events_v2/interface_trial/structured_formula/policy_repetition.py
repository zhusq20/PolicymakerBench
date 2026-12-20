"""Post-hoc descriptive check: repeated formulas are not new policy designs.

This does not alter response validation, scores, or the prespecified sampling.
It recognizes only explicit keeps and structurally identical formulas, not all
algebraic equivalences between expressions or library instruments.
"""

import ast
from collections import Counter
import json
from pathlib import Path

from ...protocol import DATA_MARKER
from .. import run as old
from . import trial


class NumericNotation(ast.NodeTransformer):
    def visit_Constant(self,node):
        if type(node.value) in (int,float):
            node.value=float(node.value)
        return node


def canonical(law):
    if isinstance(law,str):
        law=json.loads(law)
    law=dict(law)
    law.setdefault("fund","0")
    return {k:ast.dump(NumericNotation().visit(ast.parse(v,mode="eval")),include_attributes=False)
            for k,v in law.items()}


def classify(answer,request,arm):
    if arm=="formula":
        obj=json.loads(answer["output"])
    else:
        calls=answer.get("calls",[])
        obj=calls[0]["arguments"] if len(calls)==1 else json.loads(answer["output"])
        if isinstance(obj,str):
            obj=json.loads(obj)
    if arm=="tools":
        return "explicit_keep" if obj.get("action")=="keep" else "other_instrument_submission_not_equivalence_checked"
    law=obj["law"]
    if law is None:
        return "explicit_keep"
    public=json.loads(request["messages"][1]["content"].split(DATA_MARKER,1)[1])
    return "same_formula_resubmitted" if canonical(law)==canonical(public["observation"]["law"]) else "different_formula_not_proven_semantically_different"


def main():
    summary=old.read(trial.OUT/"summary.json")
    rows=[]
    for row in summary["rows"]:
        path=old.ROOT/row["answer_path"]
        try:
            category=classify(old.read(path),old.read(path.parent/"request.json"),row["arm"])
        except (ValueError,TypeError,KeyError,SyntaxError):
            category="unclassified"
        rows.append(dict(model=row["model"],seed=row["seed"],quarter=row["quarter"],arm=row["arm"],
            category=category,interface_error=row["interface_error"],answer_path=row["answer_path"]))
    groups=[]
    for model in (*trial.native.MODELS,"all"):
        for arm in ("formula",trial.ARM,"tools"):
            values=[r for r in rows if r["arm"]==arm and (model=="all" or r["model"]==model)]
            counts=Counter(r["category"] for r in values)
            groups.append(dict(model=model,arm=arm,responses=len(values),categories=dict(counts),
                confirmed_keep_intent=counts["explicit_keep"]+counts["same_formula_resubmitted"]))
    result=dict(post_hoc=True,changes_primary_errors=False,
        definition="Keep intent includes law:null/action:keep and repeated original formulas after removing whitespace/numeric notation differences and defaulting omitted fund to zero. Includes invalid envelopes when intent is readable. Not a full algebraic or library-equivalence test.",
        source_sha256=old.digest(Path(__file__)),groups=groups,rows=rows)
    old.write(trial.OUT/"policy_repetition.json",result)
    print(json.dumps(groups,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
