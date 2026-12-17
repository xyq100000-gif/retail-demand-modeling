// Optional local browser smoke test. See docs/verification.md for dependencies.
const { chromium } = require('playwright');
const path = require('node:path');
const fs = require('node:fs');
const { pathToFileURL } = require('node:url');
const root = path.resolve(__dirname, '..');
const url = () => pathToFileURL(path.join(root,'index.html')).href;
const qa = path.resolve(process.argv[2] || path.join(root,'runs','viewer-'+Date.now()));
if (fs.existsSync(qa)) throw Error('Choose a new output folder for the browser test');
fs.mkdirSync(qa,{recursive:true});
console.log('Browser check folder',qa);
async function go(fn) {
  const options={headless:true,args:['--disable-background-networking','--disable-gpu']};
  if(process.env.RETAIL_BROWSER_PATH)options.executablePath=process.env.RETAIL_BROWSER_PATH;
  else options.channel='msedge';
  const b=await chromium.launch(options);
  try { await fn(b) } finally { await b.close() }
}
const assert=require("node:assert/strict");
go(async b=>{
 const p=await b.newPage({viewport:{width:1360,height:1000},acceptDownloads:true});
 const errors=[],requests=[];
 p.on('pageerror',e=>errors.push(e.message));
 p.on('request',r=>{if(/^https?:/.test(r.url()))requests.push(r.url())});
 p.on('console',e=>{if(e.type()==='error')errors.push(e.text())});
 p.setDefaultTimeout(4500);
 const click=async (key,num)=>p.locator('button[data-key="'+key+'"][data-val="'+num+'"]').click();
 const nav=async t=>{await p.locator('nav a[href$="/'+t+'"]').click(); await p.waitForSelector('nav [aria-current][href$="/'+t+'"]')};
 const capture=async (lang,tab)=>{await p.screenshot({path:path.join(qa,'checked_'+lang+'_'+tab+'.png')})};
 await p.goto(url()); await p.locator("h1").waitFor();
 assert.equal(await p.locator(".big").textContent(),"8.03%");
 for (const ref of ['mean4','emp12']){
   await p.selectOption('#ref',ref);
   for (const k of [1,2,3,5,9]){
    await click("ratio",k);
    const expected=await p.evaluate(()=>{const get=p=>D.summary.find(s=>s.policy===p&&s.ratio===S.ratio).loss;return pct(1-get('boost_blend')/get(S.ref))});
    assert.equal(await p.locator(".big").textContent(),expected);
    assert.equal(await p.locator('.plot svg').getAttribute('aria-valuenow'),'51');
    await p.locator(".plot svg").press("Home");assert.equal(await p.locator('.plot svg').getAttribute('aria-valuenow'),'40');
    await p.locator(".plot svg").press("ArrowRight"); assert.equal(await p.locator('.plot svg').getAttribute('aria-valuenow'),'41');
    assert.equal(await p.locator('#main').getByText(/NaN|undefined/).count(),0);
   }
 }
 await click("ratio",3);
 await p.locator('details summary').first().click();
 assert.equal(await p.locator('details[open] tbody tr').count(),12);
 await nav('capacity');
 for(const lim of [90,100,110]){
  await click('ceiling',lim);
  for (const sc of ['within_band','poisson']){
    await click('scenario',sc);
    const expected=await p.evaluate(()=>{const loss=m=>D.cap.filter(z=>z.method===m&&z.percent===S.ceiling).reduce((s,z)=>s+z.loss,0);return pct(Math.abs(1-loss(S.scenario)/loss("proportional")))});
    assert.equal(await p.locator('.big').textContent(),expected);
  }
 }
 await nav('stores');
 for(const stage of ['archive','later','replay']){
  await click('stage',stage);
  console.log(stage,await p.locator('.stat').allTextContents());
  assert.equal(await p.locator('#main').getByText(/NaN|undefined/).count(),0);
 }
 await nav('plan');
 await p.click('#next');assert.match(await p.locator('#paginator').textContent(),/page 2/);
 await p.click('#prev');await p.fill('#search','P409');assert.equal(await p.locator('#items tbody tr').count(),1);
 await p.fill('#search','P10');
 assert.equal(await p.locator('#items tbody tr').first().locator('td').first().textContent(),'P10');
 await p.fill('#search','NOT_A_CODE');assert.equal(await p.locator('#items tbody tr').count(),0);
 await p.fill('#search','');await p.selectOption('#sort','diff');
 await p.click('#lang'); await p.waitForSelector("html[lang='zh-CN']");
 await p.fill('#capInput','0');await p.press('#capInput','Enter');
 assert.equal(await p.locator('#planTiles .stat').nth(1).textContent(),'0');
 await p.click('#reset');assert.equal(await p.locator('#planTiles .stat').nth(1).textContent(),'7,161');
 for(const r of [1,2,3,5,9]){
  await click("ratio",r);
  for(const m of ["within_band","proportional","allocated"]){
   await click("which",m);
   if(r===3&&m==='allocated'){
    const download=p.waitForEvent('download');await p.click('#csv');
    await (await download).saveAs(path.join(qa,'ui_download.csv'));
   }
  }
 }
 const allocations=await p.evaluate(()=>{
   const out=[];
   for(const k of D.ratios)for(const n of [0,1,34,2000,6857,7161,7501,8155,9011,9584]){
     const a=allocate(k,n);
     out.push([k,n,...['proportional','allocated','within_band'].map(m=>a.map(z=>z[m]))]);
   }
   return out;
 });
 fs.writeFileSync(path.join(qa,'ui_allocations.json'),JSON.stringify(allocations));
 for(const w of [320,390,768,1024,1440]){
   await p.setViewportSize({width:w,height:870});
   for(const lang of ['zh','en']){
    for(const tab of ['backtest','plan','capacity','stores','evidence']){
      await p.goto(url()+'#'+lang+'/'+tab);
      await p.waitForFunction(([l,t])=>document.documentElement.lang.startsWith(l)&&document.querySelector('nav a[aria-current]')?.href.endsWith(t),[lang,tab]);
      const overflow=await p.evaluate(()=>[document.body.scrollWidth>innerWidth,document.querySelector("nav").scrollWidth>document.querySelector("nav").clientWidth+1,document.body.innerText.match(/NaN|undefined|Infinity/)?.[0]||""]);
      assert.deepEqual(overflow,[false,false,""],w+lang+tab+JSON.stringify(overflow));
      if(w===390&&tab==='backtest')await capture(lang,tab);
    }
   }
 }
 assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
 console.log('Verified 50 bilingual viewport/tab combinations, 10 baseline comparisons, 6 capacity studies, 3 store panels, navigation and CSV export. No external requests or page errors.');
}).catch(e=>{console.error(e);process.exit(1)});
