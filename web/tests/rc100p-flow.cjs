const {chromium}=require('playwright'),{spawn}=require('node:child_process');
const sleep=n=>new Promise(r=>setTimeout(r,n));
const base="http://127.0.0.1:48985";
(async()=>{
const version=Number(process.argv[2]), delay=Number(process.argv[3]||0);
if(![100].includes(version)) throw Error('expected RC100');
const root=require("node:path").resolve("../../..");
const rpc=spawn(root+"/out/LinKey-0.3.26-portable/runtime/python/python.exe",["-B",root+"/scripts/replay_read100p.py",String(version),String(delay)],{
  cwd:root,stdio:["pipe","pipe","inherit"],windowsHide:true,
  env:{...process.env,DEEPTUTOR_HOME:root+"/out/protected-rc100/media-home",PYTHONUTF8:"1"}
});
const output=require("node:readline").createInterface({input:rpc.stdout})[Symbol.asyncIterator]();
async function getReply(prefix){
 while(true){
  const {done,value}=await output.next();
  if(done)throw Error("ASGI replay stopped");
  if(value.startsWith(prefix))return value.slice(prefix.length);
 }
}
const proc=spawn(process.execPath,[root+"/out/protected-rc100/stage/runtime/web/server.js"],{env:{...process.env,PORT:"48985",HOSTNAME:"127.0.0.1",DEEPTUTOR_API_BASE_URL:"http://127.0.0.1:48986",NEXT_TELEMETRY_DISABLED:"1"},windowsHide:true,stdio:"ignore"});
let browser;
try{
await getReply("READY");
for(let i=0;i<30;i++){try{await fetch(base+"/tutor");break}catch{await sleep(300)}}
browser=await chromium.launch({channel:"msedge",headless:true,args:["--disable-background-networking"]});
const source="crop";
for(const mode of ["对话解题","画图讲","视频课件"]){
const page=await browser.newPage({locale:"zh-CN",serviceWorkers:"block"});
let dispatched=0, confirmed=0;const calls=new Set(),sent=[];
page.on("console",m=>{if(m.type()==="error"&&!m.text().includes("503"))console.log(m.text().slice(0,170))});page.on("pageerror",e=>console.log("error",e.message.slice(0,140)));
await page.routeWebSocket("**/*", ws=>ws.onMessage(body=>{
 if(typeof body==="string"&&body.includes("附图核对")){
  dispatched=performance.now();const msg=JSON.parse(body);
  require('fs').writeFileSync(root+'/out/protected-rc100/trial/'+msg.capability+'.jpg',Buffer.from(msg.attachments[0].base64.split(',').pop(),'base64'));sent.push(["socket",body.length,body.includes("base64"),msg.capability,msg.attachments?.length,msg.attachments?.[0]?.base64?.length,msg.content.includes("Mia usually walks")&&msg.content.includes("What did they do")&&!msg.content.includes("Why did Mia")&&msg.content.includes("carried books")]);
  const token="先找出文中到校后的动作";
  const frame={turn_id:"turn-demo",session_id:msg.session_id||"session-demo",timestamp:Date.now()/1000,protocol_version:"2.0",source:msg.capability,metadata:{},type:"content",stage:"reviewing",content:token,seq:1};
  if(mode==="视频课件")Object.assign(frame,{type:"progress",stage:"render_check",metadata:{phase:"media",first_line:token}});
  setTimeout(()=>ws.send(JSON.stringify(frame)),400);

 }
}));
await page.route("**/*",async r=>{
 const req=r.request(),u=new URL(req.url()),p=u.pathname;
 if(u.origin===base&&!p.startsWith("/api/")&&req.method()==="GET")return r.continue();
 calls.add(p);
 let data=/partners|groups|registrations|resources|tools$|modules$/.test(p)?[]:{ok:true};
 if(p.includes("read-job")){
   rpc.stdin.write(JSON.stringify({method:req.method(),path:p+u.search,body:req.postDataBuffer()?.toString("base64")||"",type:req.headers()["content-type"]||""})+"\n");
   data=JSON.parse(await getReply("RESULT "));
   if(!data.ok) throw Error("read task failed");
 }
 if(p.includes("profiles"))data={profiles:[{id:"default",name:"模拟",grade_band:"primary_high"}],active_id:"default"};
 if(p.includes("page-customization")||p.includes("task-board/events"))return r.fulfill({status:503,json:{}});if(p==="/api/settings")data={llm:{active_profile_id:"demo"}};
 const body=req.postData()||"";
 if(body.includes("附图核对")||body.includes("题干见附图")||body.includes("计算 24+18")){
   sent.push([p,body.length,body.includes("base64"),body.includes("video_lesson"),body.includes("visualize")]);
 }
 return r.fulfill({json:data});
});
page.setDefaultTimeout(9000);
try{
await page.goto(base+"/tutor",{waitUntil:"domcontentloaded"});
await sleep(1600);if(await page.getByText("我要学习",{exact:true}).count())await page.getByText("我要学习",{exact:true}).first().click();await page.locator('[data-mode]').first().waitFor();
await page.getByText(mode,{exact:true}).first().click();
await page.evaluate(()=>{
 const m=window.__testMetrics={};
 document.addEventListener("change",e=>{
   if(e.target.type==="file")m.change=performance.now();
 },true);
 document.addEventListener("load",e=>{
   if(!m.change || e.target.tagName!=="IMG")return;
   if(["正在处理的本地预览","待讲解题图"].includes(e.target.alt)){
      m.firstImage??=performance.now()-m.change;
      if(e.target.alt==="待讲解题图")m.ready=performance.now()-m.change;
   }
 },true);
});
const start=performance.now();
const sample="../../../out/friends-rc86/原创样题/05.jpg";
if(mode==="对话解题")await page.getByLabel("选择题目文件").setInputFiles(sample);
else await page.evaluate(({bytes,mode})=>{
 const data=new DataTransfer();
 data.items.add(new File([Uint8Array.from(atob(bytes),c=>c.charCodeAt(0))],"sample.jpg",{type:"image/jpeg"}));
 window.__testMetrics.change=performance.now();
 const target=document.querySelector(".lk-compose");
 if(mode==="画图讲")target.querySelector("textarea").dispatchEvent(new ClipboardEvent("paste",{bubbles:true,cancelable:true,clipboardData:data}));
 else target.dispatchEvent(new DragEvent("drop",{bubbles:true,cancelable:true,dataTransfer:data}));
},{bytes:require("fs").readFileSync(sample).toString("base64"),mode});
await page.getByAltText("待讲解题图").waitFor();
await page.waitForFunction(()=>window.__testMetrics.ready!==undefined);
const metrics=await page.evaluate(()=>window.__testMetrics);
const preview=performance.now();
await page.getByText("多道题？识别并框选",{exact:true}).click();
const target=page.getByText("What did they do",{exact:false}).first();
await page.getByText("Why did Mia",{exact:false}).first().waitFor();
await target.waitFor();
const listed=performance.now();
await target.click();
await page.getByText("本题含共用材料").waitFor();
confirmed=performance.now();await page.getByText("确认选题 · "+mode).click();
await page.waitForURL("**/tutor/chat**");
for(let i=0;i<900&&!sent.length;i++)await sleep(10);
await page.getByText("先找出文中到校后的动作",{exact:false}).first().waitFor({timeout:5000});
console.log("metric",JSON.stringify({version,delay,mode,...metrics,toList:listed-preview,toDispatch:dispatched-confirmed,toVisible:performance.now()-confirmed}));
console.log(version,delay,Math.round(preview-start),Math.round(listed-preview),Math.round(dispatched-confirmed),source,mode,JSON.stringify(sent),await page.locator('[data-lk-main-send]').count());
if(sent.length!==1||sent[0][3]!==({"对话解题":"deep_solve","画图讲":"visualize","视频课件":"video_lesson"})[mode]||sent[0][4]!==1||!(sent[0][5]>0)||((source==="crop"||mode==="视频课件")&&!sent[0][6]))throw Error("wrong send");
}catch(err){if(await page.getByText("技术信息").count())await page.getByText("技术信息").first().click();console.log(String(err).slice(0,300),[...calls].slice(-6),(await page.locator("body").innerText()).slice(0,450));process.exitCode=1;return}
finally{await page.close()}
}
}finally{await browser?.close();rpc.stdin.end();proc.kill()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
