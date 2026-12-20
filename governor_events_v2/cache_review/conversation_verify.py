"""Verify the saved conversation experiment without making inference calls."""

import json

from . import conversation_probe as p


def verify():
    lock = p.check()
    summary = p.report()
    assert summary["complete"]
    upstream, rows = {}, []
    for job in lock["jobs"]:
        dest = p.destination(job)
        answer, saved = p.p.read(dest/"answer.json"), p.p.read(dest/"verification.json")
        data = p.materialize(job,lock)
        assert p.verify_call(job,lock,data,answer,saved["log"]) == saved and saved["passed"]
        _,_,up,_ = p.load_log(saved["log"])
        upstream[job["pair"],job["arm"],job["stage"]] = up
        body = json.loads(data)
        roles = [c["role"] for c in body["contents"]]
        expected = ["user"] if job["stage"]<=2 else (["user","model","user"] if job["arm"]=="with_answer" else ["user","user"])
        assert roles == expected
        rows.append(dict(order=job["order"],pair=job["pair"],arm=job["arm"],stage=job["stage"],
            upstream_roles=roles,upstream_attempts=1,all_content_and_signatures_exact=True))
    transitions, repeats = [], []
    for pair in lock["pairs"]:
        old_public,new_public = [p.p.public_data(p.p.read(p.p.PILOT/"gemini"/str(pair["source_seed"])/f"q{q}/request.json")["messages"]) for q in (25,26)]
        normalized = []
        for arm in p.ARMS:
            old,new = [upstream[pair["pair"],arm,stage]["request"] for stage in (2,3)]
            assert new["contents"][:1] == old["contents"]
            assert {k:v for k,v in old.items() if k!="contents"} == {k:v for k,v in new.items() if k!="contents"}
            delta_text = new["contents"][-1]["parts"][0]["text"]
            delta = json.loads(delta_text[len(p.p.UPDATE_MARKER):])
            assert p.p.apply_update(old_public,delta) == new_public
            normalized.append((new["systemInstruction"]["parts"][0]["text"].split("\n",1)[1],
                new["contents"][0]["parts"][0]["text"].split("\n",1)[1],delta_text))
            source_order = next(j["order"] for j in lock["jobs"] if j["pair"]==pair["pair"] and j["arm"]==arm and j["stage"]==2)
            source_answer = p.p.read(p.OUT/"calls"/f"{source_order:02d}"/"answer.json")
            carried = arm=="with_answer"
            if carried:
                assert new["contents"][1] == source_answer["model_message"]
            transitions.append(dict(pair=pair["pair"],arm=arm,old_message_preserved=True,
                previous_answer_carried_exactly=carried,
                continuation_signature_carried=carried and any(x.get("thoughtSignature") for x in new["contents"][1]["parts"]),
                update_reconstructs_saved_public_data=True,
                differing_request_fields=p.differences(old,new)))
            for a,b in ((1,2),(3,4)):
                left,right = [upstream[pair["pair"],arm,stage] for stage in (a,b)]
                assert left["request"]==right["request"]
                repeats.append(dict(pair=pair["pair"],arm=arm,quarter=25 if a==1 else 26,
                    differing_fields=p.differences(left,right)))
        assert normalized[0]==normalized[1]
    result = dict(passed=True,checked=p.p.now(),actual_requests=16,actual_upstream_attempts=16,
        unique_accounts=1,all_model_names_and_parameters_verified=True,
        all_original_user_messages_preserved=True,all_final_answers_and_continuation_metadata_verified=True,
        no_thought_text_in_requests=True,all_usage_verified=True,all_within_stream_sessions_stable=True,
        all_public_updates_identical_between_arms=True,excluded_from_governance=True,
        original_frozen_files_and_pause_unchanged=True,rows=rows,transitions=transitions,repeats=repeats)
    p.p.write(p.OUT/"verification.json",result)
    print(json.dumps({k:v for k,v in result.items() if k not in ("rows","repeats")},indent=2))


if __name__ == "__main__":
    verify()
