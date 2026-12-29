// Offline component checks. Stub only the timeline and unused lesson imports.
const ts=require("typescript"),React=require("react"),render=require("react-dom/server").renderToStaticMarkup,fs=require("fs"),assert=require("assert");
let frame=0,kit;
const base=require("path").resolve(__dirname,"../../deeptutor/agents/video_lesson/remotion")+"/";
const rem={useCurrentFrame:()=>frame,Easing:{bezier:()=>x=>x},interpolate:(f,[a,b],[l,r])=>l+(r-l)*Math.min(1,Math.max(0,(f-a)/(b-a)))};
function read(name){
 let src=fs.readFileSync(base+name+".tsx","utf8").replace("function PhysicsMovie(","export function PhysicsMovie(");
 let js=ts.transpileModule(src,{compilerOptions:{target:7,module:1,jsx:4,esModuleInterop:true}}).outputText;
 let exp={};new Function("require","exports",js)(s=>s==="remotion"?rem:s==="./kit"?kit:s==="./china_outline.json"?JSON.parse(fs.readFileSync(base+"china_outline.json","utf8")):s.startsWith(".")?{}:require(s),exp);return exp;
}
kit=read("kit");
const {PhysicsMovie}=read("scene_spec");

for(const physicsDemo of ["lever","pulley","circuit"])for(const variant of [0,1]){
 for(frame of [0,105,140,260,295]){
 const html=render(React.createElement(PhysicsMovie,{scene:{frames:300,physicsDemo,variant}}));
 assert(!html.includes("NaN"));assert(html.includes('data-focus="'+(frame===105||frame===140?1:0)+'"'));
 if(frame===140&&variant&&physicsDemo==="pulley")assert(html.includes("2.4 m")&&html.includes("24 J"));
 }}
for(frame of [29,37,44]){
 const svg=render(React.createElement(kit.Geometry,{x:0,y:0,w:760,h:520,points:[{id:"A",x:0,y:0},{id:"B",x:3,y:2}],segments:[{from:"A",to:"B",style:"aux",label:"auxLabel"}],spokenStarts:{"segment:A-B":30}}));
 assert.equal(svg.includes("auxLabel"),frame===44);
 assert.equal(svg.includes('r="4" fill="#08796e"'),frame===37);
}
console.log("33 frame checks passed");
const F=read("figures");
const draw=(component,props,target,t=39)=>{
 frame=t;
 return render(React.createElement(component,{x:0,y:0,w:760,h:400,spotSpans:[[30,90,target]],...props}));
};
const map={routes:[{label:"路线示意",via:[[105,30],[111,32],[118,31]]}]};
assert(draw(F.ChinaMapFigure,map,"route:0").includes('stroke-dashoffset="0.5"'));
assert(!draw(F.ChinaMapFigure,map,"route:0").includes("路线示意"));
assert(draw(F.ChinaMapFigure,map,"route:0",55).includes("路线示意"));
assert(!draw(F.ChinaMapFigure,{routes:[{via:[[105,30],"未知地点",[118,31]]}]},"route:0").includes("data-route"));
const tree={branches:[{label:"人物",children:[{label:"林冲"}]}],drawWindow:[100,200]};
const html=draw(F.TreeFigure,tree,"node:1");
assert(html.includes("人物")&&html.includes("林冲"));
const line={start:1910,end:1920,events:[{year:1911,label:"辛亥革命"},{year:1919,label:"五四运动"}],drawWindow:[100,200]};
assert(draw(F.TimelineFigure,line,"event:1919").includes("五四运动"));
assert(draw(F.LabeledFigure,{w:1680,body:{x:70,y:60,w:620,h:360},parts:[{label:"细胞核",at:[380,220]}]},"part:0").includes("data-part-focus"));
const mol={atoms:[{x:0,y:0,element:"O"},{x:130,y:0,element:"O"}],bonds:[{from:0,to:1,order:2}]};
assert.equal(draw(kit.Particle,mol,"order:2").split("data-bond-focus").length,3);
assert(!draw(kit.Particle,mol,"order:2",120).includes("data-bond-focus"));
console.log("9 cross-subject checks passed");