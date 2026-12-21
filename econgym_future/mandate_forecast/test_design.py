import json, unittest
from evaluate import classify, score
from collect import plan, material, parse, render, v, POLICIES

class Tests(unittest.TestCase):
    def test_classes(self):
        for pred,choice,result in [('B','B','forecast_only'),('A','B','choice_only'),('B','C','both'),
                                   ('AB','B','ambiguous'),('B','A','rescued'),('A','A','correct')]:
            self.assertEqual(classify({'A'},set(pred),choice,False),result)
        self.assertEqual(classify({'A'},{'B'},'B',True),'invalid')
        t={'A':{'all':3},'B':{'all':1}}
        f={'A':{'all':0},'B':{'all':0}}
        self.assertEqual(score(t,f,'all','B',False)['mechanical'],1)

    def test_parse(self):
        data={key:[-12.34,0] for key in 'ABCDEF'}
        self.assertEqual(set(parse(json.dumps(data),POLICIES)),set(POLICIES))
        for bad in ['{}',json.dumps(dict(data,A=[0,False])),json.dumps(dict(data,F=[0,float('nan')])),
                    '{"A":[1,2],'+json.dumps(data)[1:]]:
            with self.assertRaises(ValueError):parse(bad,POLICIES)

    def test_material(self):
        p=plan()
        assert len(p['cases'])==32 and len(p['second'])==256
        dummy={a:dict(all=i,lower=-i) for i,a in enumerate(POLICIES)}
        for k,c in p['cases'].items():
            mat=material(c)
            assert len(set(mat[1]))==6
            text=render(mat,'both','predict')
            assert 'sole mandate' not in text and 'Return exactly one' not in text and k not in text
            assert 'The technology path is known.' in text and text.count(' | - | -')==6
            assert 'Return one JSON object' in text and text.count('Market(A)')>=1
            for arm in 'BSFO':
                x,y=[render(mat,g,arm,None if arm=='B' else dummy) for g in ['all','lower']]
                assert x.replace(v.PHRASES['A']['all'],v.PHRASES['A']['lower'])==y
                assert [s.split(' | ')[:3] for s in x.splitlines()[-6:]]==[s.split(' | ')[:3] for s in text.splitlines()[-6:]]
            assert render(mat,'all','O',dummy)==render(mat,'all','F',dummy)

if __name__=='__main__': unittest.main()
