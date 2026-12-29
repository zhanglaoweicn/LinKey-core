const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
const b=await chromium.launch({channel:"msedge",headless:true,args:["--autoplay-policy=no-user-gesture-required"]});
try{
const p=await b.newPage({viewport:{width:900,height:720}});
p.setDefaultTimeout(15000);
const errors=[];
p.on("pageerror",e=>errors.push(e.message));
await p.route(/^https?:/,r=>r.abort());
const root="file:///D:/linktutor/out/friends-rc95/trial/";
await p.goto(root+'median.html');
assert(!await p.locator('#rectangle').isVisible());
await p.locator('#guide').click();
assert(await p.locator('#rectangle').isVisible());
await p.goto(root+'lesson.html');
await p.waitForFunction(()=>window.__lkPlayerRef?.play);
await p.evaluate(()=>window.__lkPlayerRef.play());
await p.waitForTimeout(850);
await p.evaluate(()=>window.__lkPlayerRef.pause());
assert(!await p.evaluate(()=>window.__lkPlayerRef.isPlaying()));
await p.evaluate(()=>window.__lkPlayerRef.play());
await p.locator('#lk-finish').waitFor({timeout:48000});
const frame=()=>p.evaluate(()=>window.__lkPlayerRef.getCurrentFrame());
const end=await frame();
await p.waitForTimeout(1000);
assert.equal(await frame(),end);
await p.locator('#lk-finish summary').click();console.log("end",end,await p.locator('#lk-recap').innerText());
await p.locator('#lk-last').click();await p.waitForTimeout(500);assert(await frame()>400&&await frame()<end);
await p.evaluate(end=>window.__lkPlayerRef.seekTo(end-12),end);
await p.locator('#lk-again').click();await p.waitForTimeout(500);assert(await frame()<110);
await p.evaluate(end=>window.__lkPlayerRef.seekTo(end-12),end);
await p.locator('#lk-return').click();
console.log('board',await p.locator('#lk-board').isVisible());
assert(!await p.locator('#lk-finish').isVisible());
await p.goto(root+'lesson.html?frame=30');
await p.waitForTimeout(500);
assert(!await p.locator('#lk-finish').isVisible());
assert.deepEqual(errors,[]);
console.log('median finish and replay OK')
}finally{await b.close()}
})()