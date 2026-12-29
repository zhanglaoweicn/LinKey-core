const {chromium}=require('playwright'),fs=require('node:fs'),{pathToFileURL}=require('node:url'),assert=require('node:assert/strict');
(async()=>{
 const dir=process.argv[2]||require('node:path').resolve(__dirname,'../../../../out/friends-rc88');
 const b=await chromium.launch({channel:'msedge',headless:true,args:['--disable-background-networking']});
 const times={},errors=[];
 try{
 for(const file of ['equation.html','median.html','lever/lesson.html']){
   const page=await b.newPage({viewport:{width:1080,height:720}});
   await page.route(/^https?:/,r=>r.abort());
   page.on('pageerror',e=>errors.push(e.message.slice(0,100)));
   const values=[];
   for(let i=0;i<7;i++){
     await page.goto(pathToFileURL(dir+'/'+file).href,{waitUntil:'domcontentloaded'});
     await page.waitForFunction(lesson=>lesson?window.__lkPlayerRef&&document.body.innerText.includes('力矩相等'):document.querySelector('details[open]'),file.includes('lever'));
     values.push(await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(Math.round(performance.now())))))));
   }
   times[file]=values;
   if(file==='median.html'){
    await page.check('#guide');
    assert(await page.locator('.guide').isVisible());
    await page.locator('summary').last().click();
    assert((await page.locator('body').innerText()).includes('÷ 2 = 5'));
   }
   if(file.includes('lever')){
     await page.evaluate(()=>window.__lkPlayerRef.play());
     await page.waitForFunction(()=>window.__lkPlayerRef.getCurrentFrame()>490,null,{timeout:30000});
     await page.waitForFunction(()=>document.body.innerText.includes('左端有下沉趋势'),null,{timeout:9000});
     await page.waitForFunction(()=>document.body.innerText.includes('6 cm')&&document.body.innerText.includes('两侧平衡'),null,{timeout:16000});
     times.endFrame=await page.evaluate(()=>window.__lkPlayerRef.getCurrentFrame());
   }
   await page.close();
 }
 assert.deepEqual(errors,[]);
 console.log(times);fs.writeFileSync(dir+'/browser.json',JSON.stringify(times,null,2))
 }finally{await b.close()}
})()