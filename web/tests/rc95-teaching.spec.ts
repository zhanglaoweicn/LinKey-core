import {describe, expect, it} from "vitest";
import {combineQuestion} from "../components/solve/QuestionScope";
import {normalizeBox,safeCropMargin} from "../lib/problem-crop";

describe("RC95 teaching evidence",()=>{
  it.each([
    ["雨停了，屋檐还在滴水。小林把自己的伞递给了同桌。","2. 从哪个动作看出小林关心同学？","1. 故事发生在什么天气？"],
    ["甲图为洋葱鳞片叶内表皮细胞，乙图为口腔上皮细胞。","4. 哪个结构控制物质进出？","3. 甲图的最外层是什么？"]
  ])("材料与所选问题一并发送 %s",async (material,question,other)=>{
    const pages=[{image:"whole",n:1,problems:[{text:other},{text:"【材料】"+material+"【/材料】\n"+question}]}];
    const sent=await combineQuestion(pages,0,1,{omitPassageCard:true},question,"selected");
    expect(sent.text).toContain(material);
    expect(sent.text).toContain(question);
    expect(sent.text).not.toContain(other);
    expect(sent.image).toBe("selected");
  });
  it("六题双栏保留原框且不侵入邻题",()=>{
    const boxes=[17,516].flatMap(x=>[72,378,684].map(y=>({bbox:[x,y,x===17?260:348,164]})));
    for(const item of boxes){
      const [x,y,w,h]=normalizeBox(item.bbox,safeCropMargin(item,boxes))!;
      const [l,t,a,b]=item.bbox.map(v=>v/1000);
      expect(x<=l&&y<=t&&x+w>=l+a&&y+h>=t+b).toBe(true);
      for(const peer of boxes.filter(z=>z!==item)){
        const [u,v,c,d]=peer.bbox.map(n=>n/1000);
        expect(x+w<=u||y+h<=v||x>=u+c||y>=v+d).toBe(true);
      }
    }
  });
});
