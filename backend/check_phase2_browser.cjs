const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const root=process.cwd();
const dir='docs/screenshots'; fs.mkdirSync(dir,{recursive:true});
const port=process.env.PAIR_PORT; let browser;
(async()=>{
  browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:false});
  const page=await browser.newPage({viewport:{width:1280,height:850},timezoneId:'Asia/Karachi',reducedMotion:'reduce'});
  page.setDefaultTimeout(12000); const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
  page.on('response',r=>{if(r.status()>=500)errors.push(r.url())});
  const q=s=>page.locator(s).first();
  const shot=async name=>{await page.waitForTimeout(250); await page.screenshot({path:`${dir}/${name}.png`,fullPage:true,animations:'disabled'});};
  const overflow=async name=>{const d=await page.evaluate(()=>({w:innerWidth,scroll:document.documentElement.scrollWidth})); assert.ok(d.scroll<=d.w+1,`${name} has horizontal overflow: ${JSON.stringify(d)}`);};
  await page.goto(`http://127.0.0.1:${port}`); await q('#signup-form').waitFor();
  await q('[name=display_name]').fill('Phase Two Student');
  await q('[name=email]').fill('phase2@example.com');
  await q('[name=password]').fill('TestOnly123!');
  await q('#signup-form button[type=submit]').click();
  await q('#portal-form-lms').waitFor();
  assert.equal(await page.locator('.portal-form').count(),1,'only the chosen first portal form is shown');
  await overflow('phase2-before-desktop'); await shot('phase2-before-desktop');
  await q('#portal-form-lms [name=username]').fill('student1');
  await q('#portal-form-lms [name=password]').fill('simulated-secret');
  await q('#portal-form-lms button[type=submit]').click(); await q('#portal-ack').waitFor();
  await q('[data-cmd=portal-confirm-and-add-second]').waitFor();
  assert.match(await q('.paired-review-next').innerText(),/ERP/i,
    'LMS review must offer the ERP attendance path');
  await q('[data-cmd=portal-confirm-and-add-second]').click();
  assert.equal(await page.locator('#portal-form-erp').count(),0,
    'the shortcut must still require review acknowledgement');
  await q('#portal-ack').check();
  await q('[data-cmd=portal-confirm]').click();
  await q('[data-cmd=add-second-portal]').waitFor();
  await q('[data-cmd=skip-second-portal]').click();
  await q('.portal-pair-gate').waitFor();
  assert.match(await q('.portal-pair-gate').innerText(),/ERP.*Missing/i,
    'dashboard output must remain locked until ERP is connected');
  assert.equal(await page.locator('.dashboard-heading').count(),0,
    'dashboard content must not render with only LMS connected');
  await shot('phase2-gated-single-portal');
  await q('.portal-pair-gate [data-cmd=add-second-portal]').click();
  await q('#portal-form-erp').waitFor();
  assert.equal(await page.locator('.portal-connection.connected').count(),1,
    'the confirmed LMS must stay connected while ERP is added');
  await shot('phase2-after-first');
  const pairText=await q('.portal-pair-confirm').innerText();
  assert.match(pairText,/lms\.superior\.edu\.pk/i);
  assert.match(pairText,/same university/i);
  await q('#portal-same-university').check();
  await q('#portal-form-erp [name=username]').fill('TEST-ERP-001');
  await q('#portal-form-erp [name=password]').fill('simulated-secret');
  await q('#portal-form-erp button[type=submit]').click(); await q('#portal-ack').waitFor();
  await q('#portal-ack').check(); await q('[data-cmd=portal-confirm]').click(); await q('#screen.overview').waitFor();
  assert.equal(await page.evaluate(()=>enrollment.origins.length),2);
  const combined=await page.evaluate(()=>({tasks:tasks.length,
    attendance:courses.filter(c=>Number(c.total)>0).length,
    text:document.querySelector('#screen')?.innerText||''}));
  assert.ok(combined.tasks>0,'combined dashboard must retain LMS tasks');
  assert.ok(combined.attendance>0,'combined dashboard must show ERP attendance');
  await overflow('phase2-after-desktop'); await shot('phase2-after-desktop');
  await page.setViewportSize({width:390,height:844}); await page.evaluate(()=>navigate('portal')); await q('.paired-portals,.portal-layout').waitFor();
  await overflow('phase2-mobile'); await shot('phase2-after-mobile');
  // Non-Superior path: after Skip for now, Portal Connection still exposes
  // the optional second action and can link the second address later.
  await page.setViewportSize({width:1280,height:850});
  await page.evaluate(async()=>{await commands.logout()});
  await page.waitForTimeout(300);
  if(await page.locator('#signup-form').count()===0){
    await page.locator('[data-go=signup]:visible').first().click();
    await q('#signup-form').waitFor();
  }
  await q('[name=display_name]').fill('Northgate Student');
  await q('[name=email]').fill('northgate@example.com');
  await q('[name=password]').fill('TestOnly123!');
  await q('#signup-form button[type=submit]').click();
  await q('[data-cmd=choose-portal][data-id=custom]').click(); await q('#portal-form').waitFor();
  await q('#portal-form [name=uni_name]').fill('Northgate University');
  await q('#portal-form [name=portal_url]').fill('https://lms.northgate.example/login');
  await q('#portal-form [name=username]').fill('student1');
  await q('#portal-form [name=password]').fill('simulated-secret');
  await q('#portal-form button[type=submit]').click(); await q('#portal-ack').waitFor();
  await q('#portal-ack').check(); await q('[data-cmd=portal-confirm]').click();
  await q('[data-cmd=add-second-portal]').waitFor();
  await q('[data-cmd=skip-second-portal]').click(); await q('#screen.overview').waitFor();
  await page.locator('[data-go=portal]:visible').first().click();
  await q('[data-cmd=add-second-portal]').waitFor();
  await q('[data-cmd=add-second-portal]').click(); await q('#portal-form').waitFor();
  const genericPairText=await q('.portal-pair-confirm').innerText();
  assert.match(genericPairText,/lms\.northgate\.example/i);
  await q('#portal-form [name=portal_url]').fill('https://erp.northgate.example/login');
  await q('#portal-same-university').check();
  await q('#portal-form [name=username]').fill('student1');
  await q('#portal-form [name=password]').fill('simulated-secret');
  await q('#portal-form button[type=submit]').click(); await q('#portal-ack').waitFor();
  await q('#portal-ack').check(); await q('[data-cmd=portal-confirm]').click(); await q('#screen.overview').waitFor();
  assert.equal(await page.evaluate(()=>enrollment.origins.length),2);
  assert.deepEqual(errors,[]); console.log('Hosted Phase 2 browser checks passed at 1280px and 390px');
})().catch(async e=>{console.error(e); process.exitCode=1;}).finally(()=>browser?.close());
