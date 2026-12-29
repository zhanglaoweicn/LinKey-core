const {chromium}=require('playwright'),{spawn}=require('node:child_process');
const sleep=n=>new Promise(r=>setTimeout(r,n));
const base="http://127.0.0.1:48785";
(async()=>{
const proc=spawn(process.execPath,[".next-linkey-rc85/standalone/server.js"],{env:{...process.env,PORT:"48785",HOSTNAME:"127.0.0.1",DEEPTUTOR_API_BASE_URL:"http://127.0.0.1:48786",NEXT_TELEMETRY_DISABLED:"1"},windowsHide:true,stdio:"ignore"});
let browser;
try{
for(let i=0;i<30;i++){try{await fetch(base+"/tutor");break}catch{await sleep(300)}}
browser=await chromium.launch({channel:"msedge",headless:true,args:["--disable-background-networking"]});
for(const source of (process.argv.slice(2).length?process.argv.slice(2):["upload","paste","camera","drop","crop"]))for(const mode of ["对话解题","画图讲","视频课件"]){
const page=await browser.newPage({locale:"zh-CN",serviceWorkers:"block"});
await page.addInitScript(()=>{
 Object.defineProperty(navigator,"mediaDevices",{value:{enumerateDevices:async()=>[],addEventListener(){},removeEventListener(){},getUserMedia:async()=>{
 const c=document.createElement("canvas");c.width=720;c.height=480;
 const x=c.getContext("2d");function paint(){x.fillStyle="white";x.fillRect(0,0,720,480);x.fillStyle="black";x.font="40px Arial";x.fillText("24+18=?",80,80)}
 paint();setInterval(paint,100);return c.captureStream(10)
 }}});
});
const calls=new Set(),sent=[];
page.on("console",m=>{if(m.type()==="error"&&!m.text().includes("503"))console.log(m.text().slice(0,170))});page.on("pageerror",e=>console.log("error",e.message.slice(0,140)));
await page.routeWebSocket("**/*", ws=>ws.onMessage(body=>{
 if(typeof body==="string"&&body.includes("附图核对")){
  const msg=JSON.parse(body);if(source==="pdf"&&mode!=="视频课件"&&msg.attachments[0]?.base64!==JSON.parse(require("fs").readFileSync("../../../out/friends-rc85/pdf-fixture.json","utf8")).pages[1].data_url.split(",")[1])throw Error("wrong PDF bytes");sent.push(["socket",body.length,body.includes("base64"),msg.capability,msg.attachments?.length,msg.attachments?.[0]?.base64?.length,msg.content.includes("计算 24+18")]);
 }
}));
await page.route("**/*",async r=>{
 const req=r.request(),u=new URL(req.url()),p=u.pathname;
 if(u.origin===base&&!p.startsWith("/api/")&&req.method()==="GET")return r.continue();
 calls.add(p);
 let data=/partners|groups|registrations|resources|tools$|modules$/.test(p)?[]:{ok:true};
 if(p.endsWith("/pdf-pages")) data=JSON.parse(require("fs").readFileSync("../../../out/friends-rc85/pdf-fixture.json","utf8"));
 if(p.includes("read-job"))data=p.endsWith("read-job")?{ok:true,job_id:"local"}:{ok:true,status:"done",problems:[{id:"q1",question_text:"计算 24+18",bbox:[50,50,850,630],options:{}}]};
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
const b=await page.evaluate(()=>{const c=document.createElement("canvas");c.width=600;c.height=300;const x=c.getContext("2d");x.fillStyle="white";x.fillRect(0,0,600,300);x.fillStyle="black";x.font="40px Arial";x.fillText("24+18=?",80,80);return c.toDataURL().split(",")[1]});
await sleep(1600);if(await page.getByText("我要学习",{exact:true}).count())await page.getByText("我要学习",{exact:true}).first().click();await page.locator('[data-mode]').first().waitFor();
await page.getByText(mode,{exact:true}).first().click();
if(source==="pdf"||source==="docx"){
 await page.getByLabel("选择题目文件").setInputFiles("../../../out/friends-rc85/sample."+source);
 if(source==="pdf"){
   await page.getByLabel("选择题目页").selectOption("1");
   const expected=JSON.parse(require("fs").readFileSync("../../../out/friends-rc85/pdf-fixture.json","utf8")).pages[1].data_url;
   if(await page.getByAltText("待讲解题图").getAttribute("src")!==expected)throw Error("wrong page");
 }
}else if(source==="paste"||source==="drop"){
 await page.getByRole("textbox",{name:"题目或知识点"}).evaluate((el,[action,base64])=>{
 const dt=new DataTransfer();dt.items.add(new File([Uint8Array.from(atob(base64),v=>v.charCodeAt(0))],"p.png",{type:"image/png"}));
 el.dispatchEvent(action==="paste"?new ClipboardEvent("paste",{clipboardData:dt,bubbles:true,cancelable:true}):new DragEvent("drop",{dataTransfer:dt,bubbles:true,cancelable:true}));
 },[source,b]);
}else if(source==="camera"){
 await page.getByText("拍一道题",{exact:true}).click();
 await page.waitForFunction(()=>document.querySelector("video")?.readyState>=2,null,{timeout:8000});
 await page.getByText(/^(Capture|拍摄|拍照|拍一张)$/).last().click();
 await page.getByText(/^(Use photo|使用照片|使用这张照片|使用拍照|使用此照片)$/).last().click();
}else await page.getByLabel("选择题目文件").setInputFiles({name:"test.png",mimeType:"image/png",buffer:Buffer.from(b,"base64")});
await page.getByAltText("待讲解题图").waitFor();
await page.getByText(source==="crop"?"多道题？识别并框选":mode==="对话解题"?"开始讲解":mode==="画图讲"?"开始画图":"读题并核对",{exact:true}).click();
if(source==="crop"||mode==="视频课件"){await page.getByText("计算 24+18",{exact:false}).first().click();await page.getByText("确认选题 · "+mode).click()}
await page.waitForURL("**/tutor/chat**");
for(let i=0;i<18&&!sent.length;i++)await sleep(500);
console.log(source,mode,JSON.stringify(sent),await page.locator('[data-lk-main-send]').count());
if(sent.length!==1||sent[0][3]!==({"对话解题":"deep_solve","画图讲":"visualize","视频课件":"video_lesson"})[mode]||sent[0][4]!==1||!(sent[0][5]>0)||((source==="crop"||mode==="视频课件")&&!sent[0][6]))throw Error("wrong send");
}catch(err){if(await page.getByText("技术信息").count())await page.getByText("技术信息").first().click();console.log(String(err).slice(0,300),[...calls].slice(-6),(await page.locator("body").innerText()).slice(-260));process.exitCode=1;return}
finally{await page.close()}
}
}finally{await browser?.close();proc.kill()}
})().catch(e=>{console.error(e.message);process.exitCode=1});