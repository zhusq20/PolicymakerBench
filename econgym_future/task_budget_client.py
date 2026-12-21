"""Configurable journal for additional models; retain only public answers."""
import gzip
from pathlib import Path
import json
import uuid
from governor_us_10k.comparison.run import payload,read,write,now
from governor_events_v2.study_client import native_send

MODELS={
    'gpt6_sol':dict(provider='codex',model='gpt-6-sol',effort='medium',max_tokens=4096),
    'gpt56_sol':dict(provider='codex',model='gpt-5.6-sol',effort='medium',max_tokens=4096),
    'haiku55':dict(provider='claude',model='claude-haiku-5-5',effort='medium',max_tokens=4096),
}


class BudgetJournal:
    def __init__(self,folder,model,replay=False):
        self.folder,self.model,self.replay=Path(folder),model,replay
        self.config,self.q=MODELS[model],0
        path=self.folder/'transport.json'
        if not path.exists():
            if replay:raise ValueError('Missing saved transport identity')
            write(path,dict(identity=str(uuid.uuid4()),config=self.config))
        saved=read(path)
        if saved['config']!=self.config:raise ValueError('Saved model config differs')
        self.identity=saved['identity']

    def __call__(self,messages):
        self.q+=1;folder=self.folder/f'q{self.q:02d}'
        body=payload(self.config,messages,self.identity)
        expected=dict(config=self.config,messages=messages,native_body=body,session='task-budget-'+self.identity)
        inp,ans=folder/'request.json.gz',folder/'answer.json'
        if inp.exists():
            with gzip.open(inp,'rt') as f:previous=json.load(f)
            if previous!=expected:raise ValueError('Saved request changed')
        if ans.exists():
            if not inp.exists():raise ValueError('Answer without saved request')
            answer=read(ans)
        elif self.replay or inp.exists():raise ValueError('Unanswered request requires transport review')
        else:
            folder.mkdir(parents=True,exist_ok=True)
            with gzip.open(inp,'wt') as f:json.dump(expected,f,ensure_ascii=False)
            write(folder/'started.json',dict(at=now()))
            try:
                answer=native_send(self.config,body,expected['session']);write(ans,answer)
            except Exception as exc:
                write(folder/'transport_error.json',dict(at=now(),type=type(exc).__name__,detail=str(exc)[:1000]))
                raise
        if answer['served']!=self.config['model']:raise ValueError('Returned model differs')
        if not self.replay:
            write(self.folder/'progress.json',dict(decision=self.q,at=now(),finish=answer['finish']))
            print(json.dumps(dict(model=self.model,case=self.folder.name,decision=self.q,finish=answer['finish'])),flush=True)
        return answer['output']
