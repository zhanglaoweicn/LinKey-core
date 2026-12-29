const {chromium}=require('playwright'),assert=require("node:assert/strict");
(async()=>{const b=await chromium.launch({channel:"msedge",headless:true,args:["--disable-background-networking"]});try{
 for (const [id,control,answer] of [['044','half','4'],['045','second','4'],['055','switch','2']]){
 const p=await b.newPage({viewport:{width:840,height:840}});
 const errors=[];
 p.on("pageerror",e=>errors.push(e.message));
 await p.route(/^https?:/,r=>{errors.push("network");return r.abort()});
 await p.setContent('<iframe sandbox="allow-scripts" style="width:800px;height:810px"></iframe>');
 await p.locator('iframe').evaluate((f,html)=>f.srcdoc=html,require('node:fs').readFileSync('../../../out/offline-r02/physics-'+id+'.html','utf8'));
 const f=p.frameLocator('iframe');
 const text=()=>f.locator('#result').innerText({timeout:3000});
 const initial=await text();
 assert(initial.length);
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