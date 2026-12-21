"""Regression tests for post-lock reporting. Standard library only."""
import csv,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import evaluate
from repair import summary,out

class Reporting(unittest.TestCase):
    def test_correct_includes_rescues_and_missing_forecasts(self):
        t={'A':{'all':4},'B':{'all':1}}
        wrong={'A':{'all':1},'B':{'all':4}}
        rs=[]
        for i,(f,a) in enumerate([(t,'A'),(wrong,'A'),(None,'A'),(wrong,'B')]):
            s=evaluate.score(t,f,'all',a,False)
            rs.append(dict(s,model='model',case=str(i),goal='all',bad=False,switch=False,
                           near_kind=s['kind'],donor_kind=s['kind'],donor_loss=s['loss']))
        x=summary(rs)
        self.assertEqual((x['correct'],x['correct_and_agree'],x['rescued'],x['missing']),(3,1,1,1))
        self.assertEqual((x['loss'],x['share']),(.75,1))
    def test_skipped_not_first(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(evaluate,'D',Path(tmp)):
            out('items.csv',[{'case':'a'},{'case':'b','skipped':True}])
            with (Path(tmp)/'items.csv').open() as f:
                self.assertEqual([x['skipped'] for x in csv.DictReader(f)],['False','True'])

if __name__=='__main__':unittest.main()
