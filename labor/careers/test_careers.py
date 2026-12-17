import unittest
from dataclasses import replace
from survey import load, official, CUTOFF, OCC
from fit import train, bucket
from validate import predict


class Holdout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base,cls.waves = load()
        cls.model = train(cls.base,cls.waves)

    def test_official(self):
        self.assertEqual(official(self.waves[2026]),[1942,1593,369,317,354,302])

    def test_training_isolation(self):
        early = {y:rr for y,rr in self.waves.items() if y<=CUTOFF}
        self.assertEqual(train(self.base,early),self.model)
        self.assertLess(max(r.lost for rr in early.values() for r in rr),CUTOFF)

    def test_unknown_destination(self):
        r = next(r for r in self.waves[2026] if r.paired and r.weeks>0)
        fake = replace(r,dest=r.dest%22+1,new=r.old/4,nominal=.15)
        self.assertEqual(predict(r,self.model,"model"),predict(fake,self.model,"model"))
        for p in predict(r,self.model,"model"):
            self.assertAlmostEqual(sum(p),1)
            self.assertGreater(min(p),0)

    def test_transition_support(self):
        self.assertEqual(len(self.model[1]),22*3*5)
        for p in self.model[1].values():
            self.assertEqual(len(p),len(OCC))
            self.assertAlmostEqual(sum(p),1)
        for p,m in self.model[3].values():
            self.assertAlmostEqual(sum(p),1)
            self.assertEqual(list(map(bucket,m)),list(range(6)))


if __name__=="__main__":
    unittest.main()
