const {chromium}=require("playwright"),{spawn}=require("node:child_process"),fs=require("node:fs");
const base="http://127.0.0.1:49012",root="../../../out/offline-r03/";
(async()=>{
const proc=spawn(process.execPath,[".next-linkey-rc93/standalone/server.js"],{env:{...process.env,HOSTNAME:"127.0.0.1",PORT:"49012",NEXT_TELEMETRY_DISABLED:"1"},windowsHide:true,stdio:"ignore"});
let b;
try{
for(let i=0;i<50;i++){try{await fetch(base+"/tutor");break}catch{await new Promise(r=>setTimeout(r,300))}}
b=await chromium.launch({channel:"msedge",headless:true,args:["--disable-background-networking"]});
const page=await b.newPage({});
page.on("pageerror",e=>console.log(e.message.slice(0,120)));page.setDefaultTimeout(8000);
const items=JSON.parse(fs.readFileSync(root+"catalog.json","utf8"));
await page.routeWebSocket("**/*",ws=>{});
let corrupt=false,submitted=0;
await page.route("**/*",async route=>{
 const u=new URL(route.request().url()),p=u.pathname;
 if(u.origin===base&&!p.startsWith("/api/")&&route.request().method()==="GET")return route.continue();
 let data={ok:true};
 if(p==='/api/settings')data={llm:{active_profile_id:""},catalog:{services:{llm:{profiles:[]}}}};
 if(p.endsWith('/agent-plan/apply')){submitted++; await new Promise(r=>setTimeout(r,500));data={ok:true};}
 if(p.endsWith("/system/features"))data={features:{tutor_experiments:true,knowledge_micro_lessons:true}};
 if(p.endsWith("/experiments"))data={figures:[]};
 if(p.endsWith("/offline-pilot"))data={items};
 const item=items.find(x=>p.endsWith("/offline-pilot/"+x.card_id));
 if(item)data={sha256:corrupt?"0".repeat(64):item.sha256,html:fs.readFileSync(root+item.card_id+".html","utf8")};
 if(p.includes("profiles"))data={profiles:[{id:"default",name:"测试"}],active_id:"default"};
 await route.fulfill({json:data});
});
await page.goto(base+"/tutor",{waitUntil:"domcontentloaded"});
await page.waitForTimeout(1900);if(await page.getByText("我要学习",{exact:true}).count()){await page.getByText("我要学习",{exact:true}).first().click();await page.waitForTimeout(1200);await page.goto(base+"/tutor",{waitUntil:"domcontentloaded"});await page.waitForTimeout(1200)}
await page.getByText('直接做离线实验').first().click();
let panel=page.getByLabel("离线探究");
await panel.getByRole("button",{name:items[0].title,exact:true}).first().click();
await panel.frameLocator('iframe').locator('#lknext').click();
console.log('offline navigation OK');
await page.goto(base+'/tutor/settings',{waitUntil:'domcontentloaded'});
await page.locator('#agentplan-key').fill('fixture-invalid-only');
await page.locator('#agentplan-key').press('Enter');
await page.getByText('正在验证密钥并保存模型配置，请稍候。').waitFor();
await page.getByText('回首页解题').click();
if(submitted!==1)throw Error('submit count');
console.log("onboarding OK");
await page.unrouteAll({behavior:"wait"});await page.goto('file:///D:/linktutor/out/friends-rc93/trial/geometry.html');
for(let i=0;i<4;i++)await page.locator('#next').click();
if(!await page.getByText(/因此AD/).isVisible())throw Error('proof');
console.log('proof OK');
}finally{await b?.close();proc.kill()}})()