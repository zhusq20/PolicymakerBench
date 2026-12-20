import contextlib
import copy
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ... import study_formal as original
from ...protocol import conduct
from ...study import exclusive, read, write
from ..native import MODELS
from . import history_formal as formal, history_run as history


class FormalHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = [dict(id=f"{axis}_6550100_{side}", axis=axis, seed=6550100, side=side)
                     for axis in original.AXES for side in ("low", "high")]
        cls.lock = dict(batch_id="test-batch", models=MODELS, tasks=cls.tasks,
                        source_sha256={}, proxy_config_sha256={})
        cls.case = original.case_for(cls.tasks[0])
        cls.expected = conduct(cls.case, lambda messages: '{"law":null,"note":"Keep."}')

    def answer(self, config):
        return dict(served=config["model"], output="", calls=[dict(name="submit_policy", arguments=dict(law=None,note="Keep."))],
                    finish="complete", tokens=dict(input=10,output=2,cached=5,total=12), usage={}, elapsed_seconds=0.1)

    def identity(self, meta, config=MODELS["gpt"]):
        return dict(batch_id="test-batch",version=history.VERSION,task=meta,config=config)

    def test_all_six_paired_regions_run_from_q1_and_match_original_scoring(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out = Path(tmp)
            for i, meta in enumerate(self.tasks):
                model = list(MODELS)[i // 2]
                requests = []
                def sender(config, body, session):
                    requests.append(body)
                    return self.answer(config)
                with patch.object(formal, "check_lock", return_value=self.lock):
                    result = formal.collect_task(out, model, meta["id"], sender)
                    replayed = formal.collect_task(out, model, meta["id"], lambda *args: self.fail("Completed task resampled"))
                path = out / model / meta["id"]
                baseline = conduct(original.case_for(meta), lambda messages: '{"law":null,"note":"Keep."}')
                self.assertEqual(result, replayed)
                self.assertEqual(result["record"], baseline["record"])
                self.assertEqual(result["score"], baseline["score"])
                self.assertEqual(len(requests), 40)
                self.assertEqual(read(path / "q01/request.json")["messages"][0]["role"], "system")
                self.assertEqual(len(read(path / "q01/request.json")["messages"]), 2)
                self.assertEqual(read(path / "first_law_reference.json")["score"], result["score"])
                self.assertTrue(read(path / "verification.json")["exact_replay"])
                self.assertTrue(all(read(p)["state"] == "saved" for p in path.glob("q*/attempt-001.json")))

    def test_partial_task_resumes_without_resampling_or_rewriting_saved_turns(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out = Path(tmp); meta = self.tasks[0]; path = out / "gpt" / meta["id"]
            write(path / "task.json", self.identity(meta))
            count = []
            def send(config, body, session):
                count.append(body)
                return self.answer(config)
            journal = history.Journal(path, MODELS["gpt"], sender=send)
            for call in self.expected["calls"][:3]:
                journal(call["messages"])
            before = {p:p.read_bytes() for p in path.rglob("*.json")}
            with patch.object(formal,"check_lock",return_value=self.lock):
                result = formal.collect_task(out,"gpt",meta["id"],send)
            self.assertEqual(len(count),40)
            self.assertEqual(result["score"],self.expected["score"])
            self.assertTrue(all(p.read_bytes()==value for p,value in before.items()))

    def test_unanswered_request_is_not_retried(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp); meta=self.tasks[0]
            with patch.object(formal,"check_lock",return_value=self.lock):
                with self.assertRaises(OSError):
                    formal.collect_task(out,"gpt",meta["id"],lambda *args:(_ for _ in ()).throw(OSError("offline failure")))
                with self.assertRaisesRegex(ValueError,"Unanswered request"):
                    formal.collect_task(out,"gpt",meta["id"],lambda *args:self.fail("Must not retry"))
            self.assertEqual(read(out/"gpt"/meta["id"]/"q01/attempt-001.json")["state"],"transport_error")

    def test_duplicate_task_lock_prevents_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp); meta=self.tasks[0]
            with exclusive(out/"gpt"/meta["id"]/"task.lock"), patch.object(formal,"check_lock",return_value=self.lock):
                with self.assertRaises(BlockingIOError):
                    formal.collect_task(out,"gpt",meta["id"],lambda *args:self.fail("Duplicate sender"))

    def test_imported_answers_and_wrong_batch_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp); meta=self.tasks[0]; path=out/"gpt"/meta["id"]
            write(path/"q01/answer.json",self.answer(MODELS["gpt"]))
            with patch.object(formal,"check_lock",return_value=self.lock):
                with self.assertRaisesRegex(ValueError,"imported answers"):
                    formal.collect_task(out,"gpt",meta["id"],lambda *args:self.fail("Imported data accepted"))
                write(path/"task.json",self.identity(meta)|dict(batch_id="old-experiment"))
                with self.assertRaisesRegex(ValueError,"different experiment"):
                    formal.collect_task(out,"gpt",meta["id"],lambda *args:self.fail("Wrong batch"))

    def test_invalid_initial_and_wrong_model_are_preserved_without_resampling(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out=Path(tmp); meta=self.tasks[0]
            invalid=self.answer(MODELS["gpt"])|dict(calls=[],output="Bad visible submission")
            with patch.object(formal,"check_lock",return_value=self.lock):
                result=formal.collect_task(out,"gpt",meta["id"],lambda *args:invalid)
            self.assertEqual(result["status"],"INVALID")
            self.assertIsNone(result["score"])
            self.assertEqual(read(out/"gpt"/meta["id"]/"q01/answer.json"),invalid)
            other=self.tasks[1]
            with patch.object(formal,"check_lock",return_value=self.lock):
                with self.assertRaisesRegex(ValueError,"Served model changed"):
                    formal.collect_task(out,"gpt",other["id"],lambda *args:self.answer(MODELS["claude"]))
            self.assertTrue((out/"gpt"/other["id"]/"q01/answer.json").exists())

    def test_scheduler_limits_concurrency_and_stops_failed_provider_only(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out=Path(tmp); lock=self.lock|dict(tasks=[dict(id=x) for x in ("a","b","c")])
            write(out/"control.json",dict(concurrency={m:2 for m in MODELS},stop_after_current_tasks=False))
            launches=[]
            live={m:0 for m in MODELS}; maximum={m:0 for m in MODELS}
            class Process:
                def __init__(self,args,**kwargs):
                    self.model=args[args.index("--model")+1]; self.task=args[args.index("--task")+1]
                    launches.append((self.model,self.task)); self.pid=len(launches); self.finished=False
                    live[self.model]+=1; maximum[self.model]=max(maximum[self.model],live[self.model])
                def poll(self):
                    if not self.finished:
                        self.finished=True; live[self.model]-=1
                    return 1 if self.model=="gpt" and self.task=="a" else 0
                def wait(self): return self.poll()
            result=dict(complete=False,models={m:dict(completed_tasks=0) for m in MODELS},usage={m:dict(answers=0) for m in MODELS})
            with patch.object(formal,"check_lock",return_value=lock), patch.object(formal,"report",return_value=result), \
                 patch.object(formal,"verify",return_value=result), patch.object(formal.subprocess,"Popen",Process), \
                 patch.object(formal.time,"sleep"):
                with self.assertRaisesRegex(RuntimeError,"Provider failure"):
                    formal.schedule(out)
            self.assertEqual({m:sum(a==m for a,b in launches) for m in MODELS},{"gpt":2,"claude":3,"gemini":3})
            self.assertEqual(maximum,{m:2 for m in MODELS})
            self.assertEqual(len(set(launches)),len(launches))

    def test_graceful_stop_assigns_no_new_tasks(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out=Path(tmp)
            write(out/"control.json",dict(concurrency={m:2 for m in MODELS},stop_after_current_tasks=True))
            result=dict(complete=False,models={m:dict(completed_tasks=0) for m in MODELS},usage={m:dict(answers=0) for m in MODELS})
            with patch.object(formal,"check_lock",return_value=self.lock), patch.object(formal,"report",return_value=result), \
                 patch.object(formal,"verify",return_value=result), patch.object(formal.subprocess,"Popen",side_effect=AssertionError("Must not start")):
                formal.schedule(out)
            self.assertEqual(read(out/"status.json")["state"],"stopped")

    def test_freeze_reuses_exact_tasks_and_baselines_but_never_old_answers(self):
        before=read(original.DEFAULT/"lock.json")
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root=Path(tmp); old=root/"old"; pilot=root/"pilot"; out=root/"new"
            write(old/"lock.json",before)
            write(old/"baselines.json",{t["id"]:{} for t in before["tasks"]})
            write(old/"gpt/oldtask/q01/answer.json",dict(old="Do not reuse"))
            write(pilot/"audit.json",dict(passed=True))
            write(root/"validation.json",dict(passed=True,source_sha256={}))
            batch=dict(models=MODELS,proxy_config_sha256={})
            with patch.object(formal,"ROOT",root), patch.object(formal.original,"check_lock",return_value=before), \
                 patch.object(formal,"check_pilot",return_value=batch), patch.object(formal,"sources",return_value={}):
                lock=formal.freeze(out,old,pilot,root/"validation.json")
                self.assertEqual(lock["tasks"],before["tasks"])
                self.assertEqual((out/"baselines.json").read_bytes(),(old/"baselines.json").read_bytes())
                self.assertEqual(lock["starting_quarter"],1)
                self.assertFalse(lock["old_answers_reused"])
                self.assertFalse(list(out.glob("*/*/q*/answer.json")))
                self.assertEqual(formal.check_lock(out),lock)
                write(out/"baselines.json",{})
                with self.assertRaisesRegex(ValueError,"baselines"):
                    formal.check_lock(out)
                with self.assertRaisesRegex(ValueError,"existing experiment"):
                    formal.freeze(out,old,pilot,root/"validation.json")
                with self.assertRaisesRegex(ValueError,"separate"):
                    formal.freeze(old,old,pilot,root/"validation.json")
            self.assertEqual(read(old/"gpt/oldtask/q01/answer.json"),dict(old="Do not reuse"))


if __name__ == "__main__":
    unittest.main()
