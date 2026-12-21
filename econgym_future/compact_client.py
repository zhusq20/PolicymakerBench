"""Use the tested durable journal with three fixed model configurations."""
from pathlib import Path
import uuid
from task_budget_client import BudgetJournal
from governor_us_10k.comparison.run import read,write
from governor_events_v2.study_client import MODELS as ORIGINAL
from task_budget_client import MODELS as ADDITIONAL

MODELS={'gpt':ORIGINAL['gpt'],'haiku55':ADDITIONAL['haiku55'],'gemini':ORIGINAL['gemini']}


class CompactJournal(BudgetJournal):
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
