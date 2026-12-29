import unittest
from fractions import Fraction
from deeptutor.services.quick_geometry import solve,solve_request


class LocalGeometry(unittest.TestCase):
    def test_shapes(self):
        for text,expected in [
            ("正方形边长是9cm，求面积","81平方厘米"),
            ("一个正方形的边长为45分米，求周长","180分米"),
            ("三角形底7厘米，高3cm，求面积","10.5平方厘米"),
            ("平行四边形底边长12米，对应的高5米，面积是多少？","60平方米"),
            ("梯形上底3m，下底8米，高5米，求面积","27.5平方米"),
            ("圆的直径为5厘米，求面积","6.25π平方厘米"),
            ("圆半径1米，求面积","π平方米"),
            ("圆的半径为2毫米，求周长","4π毫米"),
            ("长方形长9米，宽8米，求周长","34米")
        ]:
            with self.subTest(text=text):
                html,msg,shape=solve(text)
                self.assertTrue(msg.endswith("= "+expected+"。"))
                self.assertIn(expected,html)
                self.assertNotIn("<script",html)
                self.assertIn(shape,text)

    def test_values(self):
        for a in range(1,61):
            for h in range(max(1,(a+4)//5),a+1):
                for shape, expected in (("三角形",Fraction(a*h,2)),("平行四边形",a*h)):
                    _,msg,_=solve(f"{shape}底{a}米，高{h}米，求面积")
                    self.assertEqual(Fraction(msg.split(" = ")[-1].split("平方")[0]),expected)
            _,msg,_=solve(f"圆直径{a}cm，求面积")
            self.assertEqual(Fraction(msg.split(" = ")[-1].split("π")[0] or "1"),Fraction(a*a,4))

    def test_unsupported(self):
        for text in ("圆半径2米，求面积，π取3.14","梯形上底2米，下底3厘米，高4米，求面积",
                     "三角形底6厘米，高4厘米，求周长","圆半径2米，求面积和周长",
                     "圆半径0米，求面积","正方形边长1 2米，求面积","平行四边形底8米，高4米，求面积<script>",
                     "三角形底10米，高2米，求面积。不要写答案","梯形上底3米，下底3米，高2米，求面积"):
            self.assertIsNone(solve(text),text)

    def test_routes(self):
        q="圆半径3米，求面积"
        raw="请用图示/动画讲清楚这道题：先读题。\n题目："+q
        self.assertIsNotNone(solve_request(raw,q,{},[],[]))
        for body,opts,files,kb in [(raw,{},[1],[]),(raw,{},[],["book"]),(raw,{"hint_only":True},[],[]),
            (raw,{"previous_errors":"错"},[],[]),("只求估算\n题目："+q,{},[],[])]:
            self.assertIsNone(solve_request(body,q,opts,files,kb))

    def test_video_board(self):
        from types import SimpleNamespace
        from deeptutor.services.quick_geometry import local_board
        q="梯形上底3厘米，下底8厘米，高5厘米，求面积"
        c=SimpleNamespace(language="zh", user_message="请把这道题做成一段简短讲解视频/课件：先提示思路。\n\n题目："+q)
        board=local_board(c,q)
        self.assertEqual(board.splitlines()[0],"**答案：27.5平方厘米**")
        self.assertIn("2. 代入数据：(3 + 8) × 5 ÷ 2",board)
        self.assertFalse(local_board(c,q.replace("3","5")))
        c.attachments=["photo"]
        self.assertFalse(local_board(c,q))
        c.attachments=[]
        c.config_overrides={"hint_only":True}
        self.assertFalse(local_board(c,q))
        c.config_overrides={}
        c.language="en"
        self.assertFalse(local_board(c,q))
