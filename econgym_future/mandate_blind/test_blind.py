import unittest
from paths import rows_for,v,NAMES,np
from probe import parse,prompt
from scoring import classify
class Test(unittest.TestCase):
    def test_loss(self):
        t=np.arange(6**6*2).reshape((6,)*6+(2,))
        x=dict(model='gpt',case='c',goal='all',actions=NAMES[:],outcomes={'all':t[(0,1,2,3,4,5,0)]})
        c=dict(future=dict(ownership='broad'),seed=19001)
        rs=rows_for(x,c,t)
        self.assertEqual(sum(r['loss'] for r in rs),t[...,0].max()-x['outcomes']['all'])
        self.assertEqual(sum(r['probe'] for r in rs),3)
        self.assertEqual(rs[-1]['loss'],0)
    def test_prompts(self):
        c=next(iter(v.verify()['cases'].values()))
        x=dict(round=6,goal='all',plans={a:[a] for a in NAMES},original=NAMES[0],other=NAMES[1],
               flip=False,choice_flip=True)
        packet=dict(decision_for_periods=[51,60])
        a,b=[prompt(c,x,packet,u) for u in ['forward','reverse']]
        self.assertTrue('51-60 | 0.0 | null' in a and 'mandate' not in a and 'Return exactly' not in a)
        self.assertEqual(a.split('Schedule A')[0],b.split('Schedule A')[0])
        self.assertEqual(parse('{"all":"A","lower":"T"}',x,'forward'),parse('{"all":"B","lower":"T"}',x,'reverse'))
        self.assertEqual(parse('{"choice":"B"}',x,'choose'),'original')
        self.assertEqual(prompt(c,x,packet,'repeat'),v.text_for(c,'all','dynamic',packet,{}))
        with self.assertRaises(ValueError):parse('{"choice":"T"}',x,'choose')
    def test_kinds(self):
        x=dict(probe=True,valid=True,loss=1,original='a',repeat='a',forward='other',reverse='other',choose='original')
        self.assertEqual(classify(x),'decision')
        self.assertEqual(classify(dict(x,forward='original',reverse='original')),'forecast')
        self.assertEqual(classify(dict(x,choose='other')),'recovered')
        self.assertEqual(classify(dict(x,repeat='b')),'unstable_choice')
        self.assertEqual(classify(dict(x,reverse='tie')),'unstable_forecast')
if __name__=='__main__':unittest.main()
