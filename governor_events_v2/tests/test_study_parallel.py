import contextlib
import io
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from governor_events_v2 import study_parallel as parallel
from governor_events_v2 import study_parallel_handoff as handoff
from governor_events_v2.study import Journal, exclusive, read, write
from governor_events_v2.office import ALL, scenario
from governor_events_v2.protocol import conduct


class ParallelCollectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = scenario(6550100, ALL)
        cls.config = dict(provider="codex", model="test", effort="medium", max_tokens=4096)
        cls.lock = dict(models={"gpt":cls.config}, tasks=[dict(id="test")])
        cls.reply = '{"law":null,"note":"Keep current law."}'
        cls.expected = conduct(cls.case, lambda messages: cls.reply)

    def test_partial_episode_resumes_without_changing_any_saved_request_or_answer(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out = Path(tmp)
            path = out / "gpt/test"
            calls=[]
            def sender(config, body, session):
                calls.append(body)
                return dict(output=self.reply, served="test")
            journal=Journal(path,self.config,sender=sender)
            for call in self.expected["calls"][:3]:
                journal(call["messages"])
            saved={p:p.read_bytes() for p in path.rglob("*.json")}
            with patch.object(parallel.formal,"check_lock",return_value=self.lock), \
                 patch.object(parallel.formal,"case_for",return_value=self.case):
                actual=parallel.collect_task(out,"gpt","test",sender)
                self.assertEqual(actual,self.expected)
                self.assertEqual(len(calls),40)
                self.assertEqual(read(path/"first_law_reference.json")["score"],actual["score"])
                parallel.collect_task(out,"gpt","test",sender)
                self.assertEqual(len(calls),40)
            self.assertTrue(all(p.read_bytes()==data for p,data in saved.items()))

    def test_task_lock_prevents_duplicate_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            with exclusive(out/"gpt/test/task.lock"), \
                 patch.object(parallel.formal,"check_lock",return_value=self.lock):
                with self.assertRaises(BlockingIOError):
                    parallel.collect_task(out,"gpt","test",lambda *args:self.fail("No request allowed"))

    def test_unanswered_request_remains_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            path=out/"gpt/test"
            journal=Journal(path,self.config,sender=lambda *args:(_ for _ in ()).throw(OSError("failed")))
            with self.assertRaises(OSError):journal(self.expected["calls"][0]["messages"])
            with patch.object(parallel.formal,"check_lock",return_value=self.lock), \
                 patch.object(parallel.formal,"case_for",return_value=self.case):
                with self.assertRaisesRegex(ValueError,"Unanswered request"):
                    parallel.collect_task(out,"gpt","test",lambda *args:self.fail("No retry allowed"))

    def test_queue_has_each_unfinished_task_once_and_resumes_partial_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            lock=dict(tasks=[dict(id=x) for x in ("a","b","c","d")])
            write(out/"gpt/b/result.json",{})
            write(out/"gpt/d/transport.json",{})
            self.assertEqual([t["id"] for t in parallel.work_queue(out,"gpt",lock)],["d","a","c"])

    def test_handoff_requires_answer_and_completed_journal_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            write(base/"task/q01/request.json",{})
            self.assertFalse(handoff.durable(base))
            write(base/"task/q01/answer.json",{})
            write(base/"task/q01/attempt-001.json",dict(state="pending"))
            self.assertFalse(handoff.durable(base))
            write(base/"task/q01/attempt-001.json",dict(state="saved"))
            self.assertTrue(handoff.durable(base))
            (base/"pending.tmp").touch()
            self.assertFalse(handoff.durable(base))

    def test_process_checkpoint_waits_for_durable_answers(self):
        code = '''
from pathlib import Path
import sys,time
from governor_events_v2.study import write
base=Path(sys.argv[1])
for q in range(1,4):
    path=base/'task'/f'q{q:02d}'
    write(path/'request.json',dict(q=q))
    write(path/'attempt-001.json',dict(state='pending'))
    time.sleep(0.08)
    write(path/'answer.json',dict(q=q))
    write(path/'attempt-001.json',dict(state='saved'))
    time.sleep(0.2)
'''
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            proc=subprocess.Popen([sys.executable,'-B','-c',code,tmp])
            try:
                deadline=time.monotonic()+5
                while not (base/'task/q01/request.json').exists():
                    if time.monotonic()>deadline:self.fail('Child did not start')
                    time.sleep(0.005)
                handoff.checkpoint(proc.pid,base,timeout=5)
                self.assertEqual(handoff.state(proc.pid),'T')
                self.assertTrue(handoff.durable(base))
                self.assertTrue((base/'task/q01/answer.json').exists())
                os.kill(proc.pid,signal.SIGCONT)
                self.assertEqual(proc.wait(timeout=5),0)
                self.assertEqual(len(list(base.glob('*/q*/answer.json'))),3)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
if __name__ == "__main__":
    unittest.main()
