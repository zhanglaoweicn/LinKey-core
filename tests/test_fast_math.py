import unittest
from fractions import Fraction
from types import SimpleNamespace
from deeptutor.services.quick_math import solve
from deeptutor.services.quick_geometry import solve_request,local_board


class FastMath(unittest.TestCase):
    def test_modes(self):
        for q, ans in [
          ("一次函数y=-2x+3，当x=-4时，求y的值","11"),
          ("求二次函数y=x²-4x+3的顶点坐标","(2, -1)"),
          ("二次函数y=-2x^2+x+1，求顶点坐标","(1/4, 9/8)"),
          ("数轴上点A(-3)和点B(5)，求AB的长度","8"),
          ("计算：1/3+1/4","7/12"),
          ("计算：5/6-1/3","1/2"),
          ("甲乙两车相距240千米，同时相向而行，速度分别为60千米/小时和40千米/小时，多少小时后相遇？","12/5 小时"),
          ("甲在乙后方60千米，两车同时同向行驶，速度分别为80千米/小时和60千米/小时，几小时后甲追上乙？","3 小时"),
        ]:
            with self.subTest(q=q):
                p=solve(q)
                self.assertEqual(p.answer,ans)
                page,board,name=solve_request(q,q,{},[],[])
                self.assertIn("<svg",page)
                self.assertNotIn("<script",page)
                self.assertEqual(board.splitlines()[0],f"**答案：{ans}**")
                context=SimpleNamespace(user_message=q,language="zh")
                self.assertEqual(local_board(context,q),board)
                context.attachments=["figure"]
                self.assertEqual(local_board(context,q),"")
                self.assertIsNone(solve_request(q,q,{"hint_only":True},[],[]))

    def test_ranges(self):
        for a in range(-9,10):
            if not a:continue
            for b in range(-9,10):
                for x in (-3,0,4):
                    self.assertEqual(solve(f"一次函数y={a}x{b:+},当x={x}时求y").answer,str(a*x+b))
                term=f"{b:+}x" if b else ""
                p=solve(f"求二次函数y={a}x²{term}+3的顶点")
                h,k=map(Fraction,p.answer[1:-1].split(", "))
                self.assertEqual(a*h*h+b*h+3,k)
                self.assertEqual(a*(h-1)**2+b*(h-1),a*(h+1)**2+b*(h+1))

    def test_rejects(self):
        for q in ["计算1/0+1/2","计算1/12+1/11","计算1/3-1/2","计算2/3+2/3",
                  "计算1/2+1/2，别给答案","求二次函数y=0x²+1的顶点","求二次函数y=x²+5的最小值",
                  "一次函数y=x+2,当x=1 2时求y","一次函数y=x,当x=1时求y<script>",
                  "数轴上点A(-2)和点B(3)，求中点",
                  "甲在乙后方60千米，两车同时同向行驶，速度分别为60千米/小时和80千米/小时，几小时后甲追上乙？"]:
            self.assertIsNone(solve(q),q)
