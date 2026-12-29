const {chromium}=require('playwright'),assert=require("node:assert/strict");
(async()=>{const b=await chromium.launch({channel:"msedge",headless:true,args:["--disable-background-networking"]});try{
 for (const [id,control,answer] of [['044','half','4'],['045','second','4'],['055','switch','2']]){
 const p=await b.newPage({viewport:{width:840,height:840}});
 const errors=[];
 p.on("pageerror",e=>errors.push(e.message));
 await p.route(/^https?:/,r=>{errors.push("network");return r.abort()});
 await p.setContent('<iframe sandbox="allow-scripts" style="width:800px;height:810px"></iframe>');
 await p.locator('iframe').evaluate((f,html)=>f.srcdoc=html,require('node:fs').readFileSync('../../../out/offline-r03/physics-'+id+'.html','utf8'));
 p.setDefaultTimeout(3000);
 const f=p.frameLocator('iframe');
 const text=()=>f.locator('#result').innerText({timeout:3000});
 const initial=await text();
 assert(initial.length);
 for(const w of [1280,390,800]){
 await p.setViewportSize({width:w+24,height:850});
 await p.locator('iframe').evaluate((e,w)=>e.style.width=w+'px',w);
 await p.waitForTimeout(250);const dim=await f.locator('#bench').evaluate(e=>[e.offsetLeft,document.documentElement.scrollWidth,innerWidth]);
 console.log(id,w,dim);assert(dim[1]<=dim[2]);assert.equal(dim[0]>220,w>710);
 if(id==='045')await p.screenshot({path:'../../../out/offline-r03/demo'+w+'.jpg'});
 }
 await f.locator('#save').click();assert.equal(await f.locator('#book li').count(),1);
 await f.locator('#clear').click();
 for(const n of [1,2,0])await f.locator('#tabs button').nth(n).click();
 for(let j=0;j<2;j++)await f.locator('#fold').click();
 await f.locator('#'+control).click({timeout:3000});
 assert.notEqual(await text(),initial);
 await f.locator('#reset').click();assert.equal(await text(),initial);
 for(let i=0;i<4;i++)await f.locator('#lknext').click();
 for(const value of ['0',answer]){
 await f.locator('#lknumber').fill(value);await f.locator('#lkcheck').click();
 assert((await f.locator('#lkfeedback').innerText()).startsWith(value==='0'?'再想':'正确'))}
 assert.deepEqual(errors,[]);console.log(id,initial.slice(0,52),"OK");await p.close();
 }
}finally{await b.close()}})()