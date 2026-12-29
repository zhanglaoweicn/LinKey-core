import {it,expect} from "vitest"
import {fireEvent,render} from "@testing-library/react"
import {transformPoint} from "../components/homework/DiagramRenderer/TriangleMotion"
import {GeometryDiagram} from "../components/homework/DiagramRenderer/geometry"
const a={id:"A",x:1,y:1}, b={id:"B",x:3,y:3}, c={id:"C",x:4,y:2}
for(const [mode,x,y] of [["translate",6,4],["rotate",0,4],["reflect",2,4]] as const){
 it(mode+" preserves distances at endpoint",()=>{
   const end=transformPoint(c,a,b,mode,1)
   const origin=transformPoint(a,a,b,mode,1)
   expect(end.x).toBeCloseTo(x)
   expect(end.y).toBeCloseTo(y)
   expect(Math.hypot(end.x-origin.x,end.y-origin.y)).toBeCloseTo(Math.sqrt(10))
   expect(transformPoint(c,a,b,mode,0)).toEqual(c)
 })
}
it("resets when switching transformations",()=>{
 const ui=render(<GeometryDiagram spec={{kind:"geometry",points:[a,b,c].map(p=>({id:p.id,at:[p.x,p.y]})),segments:[{from:"A",to:"B"},{from:"B",to:"C"},{from:"C",to:"A"}]}}/>)
 fireEvent.click(ui.getByText("三角形变换实验"))
 fireEvent.click(ui.getByText("旋转"))
 fireEvent.click(ui.getByText("看终点"))
 expect(ui.getByText(/旋转 90°/)).toBeTruthy()
 fireEvent.click(ui.getByText("轴对称"))
 expect(ui.getByLabelText("变换进度")).toHaveValue("0")
})

it("supports signed angles, custom origins and vectors",()=>{
 expect(transformPoint(c,a,b,"translate",1,{vector:[-4,3]})).toEqual({...c,x:0,y:5})
 const q=transformPoint(c,a,b,"rotate",1,{center:[2,2],degrees:-90})
 expect(q.x).toBeCloseTo(2)
 expect(q.y).toBeCloseTo(0)
})
it("scales area by the square of the length ratio",()=>{
 const area=([p,q,r]:typeof a[])=>Math.abs((q.x-p.x)*(r.y-p.y)-(q.y-p.y)*(r.x-p.x))/2
 for(const factor of [0.5,2,3]){
  const pts=[a,b,c]
  const scaled=pts.map(p=>transformPoint(p,a,b,"scale",1,{factor,center:[-1,3]}))
  expect(area(scaled)/area(pts)).toBeCloseTo(factor**2)
 }
})
