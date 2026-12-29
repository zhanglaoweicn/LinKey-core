import unittest
from types import SimpleNamespace
from fractions import Fraction
from deeptutor.services.quick_math import solve, equation, percent
from deeptutor.services.quick_geometry import solve_request, local_board


class FirstStep(unittest.TestCase):
    def test_shared(self):
        for q,answer,fn in [("解方程：3x+5=20","x = 5",equation),
                            ("解一元一次方程-x-3=7","x = -10",equation),
                            ("200增加15%后是多少？","230",percent),
                            ("200减少15%后是多少","170",percent),
                            ("30的25%是多少","15/2",percent)]:
            fn.cache_clear()
            page,board,_=solve_request(q,q,{},[],[])
            self.assertIn("<details open",page)
            self.assertIn("**答案："+answer+"**",board)
            self.assertEqual(local_board(SimpleNamespace(user_message=q,language="zh"),q),board)
            self.assertEqual(fn.cache_info().hits,1)
            self.assertEqual(fn.cache_info().misses,1)
            for opts,files in [({"hint_only":True},[]),({},["photo"])]:
                self.assertIsNone(solve_request(q,q,opts,files,[]))

    def test_numeric(self):
        for a in range(-9,10):
            if not a: continue
            for b in [-99,-1,1,99]:
                for c in [-999,0,999]:
                    x=Fraction(solve(f"解方程{a}x{b:+}={c}").answer[4:])
                    self.assertEqual(x*a+b,c)
        for r in range(1,100):
            for op,target in [("增加",100+r),("减少",100-r)]:
                self.assertEqual(solve(f"100{op}{r}%后是多少").answer,str(target))

    def test_reject(self):
        for q in ["解方程0x+3=8","解方程2x+3=4x","解方程2x+3=4，别给答案",
                  "2 0的10%是多少","20增加10%是多少","30减少110%后是多少","30的10%后是多少"]:
            self.assertIsNone(solve(q))
