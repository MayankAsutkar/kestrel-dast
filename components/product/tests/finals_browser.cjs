// Real Product assets, intercepted local records. No server, DNS, target or account needed.
'use strict';
const { chromium } = require('@playwright/test');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const ui = path.resolve(process.env.KESTREL_UI_ROOT || path.join(__dirname, '../ui'));
const out = path.resolve(process.env.KESTREL_UI_OUTPUT || path.join(__dirname, '../test-results/finals'));
const origin = 'https://kestrel.invalid';
const channel = process.env.KESTREL_UI_BROWSER || 'chrome';
const dimensions = [[1920,1080],[1536,864],[1366,768],[1280,720],[1024,768],[768,1024],[390,844],[360,800],
  ...[1.25,1.5,2].map(scale => [Math.floor(1366 / scale), Math.floor(768 / scale), scale])];
const at = '2026-05-01T12:00:00Z';
const names = ['access_control','business_logic','authentication','data_exposure','api_hygiene','injection','server_side'];
const keys = ['outcome','business_outcome','auth_outcome','exposure_outcome','hygiene_outcome','injection_outcome','server_outcome'];
const item = { method:'GET', path:'/items/{id}', evidence_ref:'ev-' + 'b'.repeat(32), classification:'shadow',
  observed_at:at, observed_fields:['name'], reachable:true, recommendation:'Reconcile with the approved registry.' };
const id = 'run-' + 'a'.repeat(32);
const revision = 'lab-rev-2';
const caseId = 'finding-payment';
const finding = { finding_id:caseId, title:'Cumulative refund above payment', category:'business_logic',
  severity:'critical', status:'open', lifecycle:'repeated', run_id:id, revision, evidence_refs:[item.evidence_ref],
  business_rule:'Total refund must stay within the payment.', owner_team:'Fixture review team',
  remediation:'Reconcile the cumulative payments.', potential_impact:'Synthetic example only.',
  history_count:2, first_run_id:'run-early', occurrences:[{id:3, run_id:id, revision, observed_at:at, lifecycle:'repeated', outcome:'violation'}] };
function run(state='completed') {
  const detail = { run_id:id, state, revision, target_ref:'tgt-synthetic-lab', timestamps:{T0:at},
    receipts:[], inventory:[item], metrics:{}, tests:[], findings:[], inferred_openapi:{openapi:'3.1.0',
      'x-inferred':true, paths:{[item.path]:{ get:{'x-evidence-refs':[item.evidence_ref]} }} } };
  if (state === 'completed') {
    detail.timestamps.completed_at = '2026-05-01T12:00:04Z';
    detail.verification = { financial_records:{alice:{ fare_minor:12000, paid_minor:12000, refunded_minor:15000 },
      bob:{fare_minor:12000,paid_minor:12000,refunded_minor:0} } };
    detail.rules = names.map((category,i) => {
      const outcome = i === 1 ? 'violation' : 'secure';
      detail.verification[keys[i]] = outcome;
      return { category, title:category.replaceAll('_',' '), business_rule:'Synthetic check', outcome, checks:[] };
    });
    detail.findings = [finding];
  } else Object.assign(detail, { accepted:false, execution_complete:false, audit_integrity:'unknown' });
  return { run_id:id, revision, status:state, detail };
}
const health = { ready:true, production_activation:false, peers:{ discovery:true,verification:true,warden:true } };
const records = {
  '/api/meta':{ product_mode:'lab', controller:{ compatible:true, reachable:true, ready:true, health:{ready:true} } },
  '/api/session':{ authenticated:true, run_ids:[], csrf_token:'synthetic' },
  '/api/lab/role':{ role:'operator' }, '/api/lab/health':health, '/api/lab/runs':[run()],
  '/api/lab/findings':[finding], '/api/challenge':{status:'unavailable'},
  '/api/lab/runs/run-early':{...run().detail, revision:'earlier',run_id:'run-early'},
  ['/api/lab/findings/'+caseId+'/history']:{items:[{id:2,revision:'earlier',run_id:'run-early',lifecycle:'new',outcome:'violation'}],next_before:null},
};
const errors = [], calls = {}, failures = [];
let sequence = 0, posts = 0, tested = 0, haltStatus = 200, live = false;
async function intercepted(route) {
  const u = new URL(route.request().url()), p = u.pathname;
  if (u.origin === origin && route.request().method() === 'GET') {
    if (Object.hasOwn(records,p)) {
      calls[p] = (calls[p] || 0) + 1;
      if (live && p === '/api/lab/runs') records[p][0].detail.metrics = { request_count:calls[p] };
      return route.fulfill({json:{schema_version:'1.0',request_id:'fixture',data:records[p]}});
    }
    if (p==='/' || /^\/(?:js\/[\w.-]+\.js|css\/[\w.-]+\.css|fonts\/[\w.-]+\.woff2|data\/(?:evaluation-summary|inventory-review)\.json|favicon\.svg)$/.test(p)) {
      return route.fulfill({path:path.join(ui,p==='/'?'index.html':p.slice(1))});
    }
  }
  if (u.origin === origin && p==='/api/lab/runs/'+id+'/halt' && route.request().method()==='POST') {
    posts++;
    if (haltStatus !== 200) return route.fulfill({status:haltStatus,json:{schema_version:'1.0',request_id:'fixture',
      error:{code:'halt_refused',message:'Refused',retryable:false}}});
    return route.fulfill({json:{schema_version:'1.0',request_id:'fixture',data:{status:'halted'}}});
  }
  errors.push('Unexpected request '+p);
  return route.abort();
}
async function create(browser,width,height,scale=1) {
  const context=await browser.newContext({viewport:{width,height}, deviceScaleFactor:scale, serviceWorkers:'block'});
  await context.route('**/*',intercepted);
  const page=await context.newPage();
  page.setDefaultTimeout(5500);
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',m=>{if (m.type()==='error') errors.push(m.text().slice(0,120));});
  return page;
}
async function render(page,route) {
  await page.goto(origin+'/?view='+(++sequence)+'#/'+route,{waitUntil:'domcontentloaded'});
  await page.locator('#content h1, #content .alert').first().waitFor();
  const title = await page.locator('#content h1').first().textContent({timeout:2500});
  assert.doesNotMatch(title,/Live lab unavailable|Page failed/);
}
async function layout(page,route,label) {
  await render(page,route);
  await page.evaluate(()=>document.fonts.ready);
  const issues=await page.evaluate(()=>{
    const issues=[];
    const root=document.documentElement;
    if(root.scrollWidth > root.clientWidth+1) issues.push('page width '+root.scrollWidth+' / '+root.clientWidth);
    for (const el of document.querySelectorAll('#content button, #content a, #content summary, #nav a, #content .metricTile, #content .heroCol, #content .tableWrap')) {
      if(!el.getClientRects().length) continue;
      if(el.classList.contains('tableWrap')) {
        if(el.scrollWidth>el.clientWidth && (el.tabIndex<0 || !el.getAttribute('aria-label'))) issues.push('unlabelled scroll region');
        continue;
      }
      if(el.scrollHeight>el.clientHeight+3 && getComputedStyle(el).overflowY==='hidden') issues.push('clipped '+el.textContent.slice(0,26));
      if(el.clientWidth && el.scrollWidth>el.clientWidth+3 && !el.closest('.tableWrap')) issues.push('overflow '+el.className+' '+el.textContent.slice(0,24));
      if(el.matches('a,button,summary') && !el.textContent.trim() && !el.getAttribute('aria-label')) issues.push('unnamed control');
    }
    return issues;
  });
  if (issues.length) failures.push([label,route,...issues]);
  if (['overview','reports','inventory','plan','finding?id='+caseId].includes(route)) {
    await page.screenshot({path:path.join(out,label+'-'+route.split('?')[0]+'.png'), fullPage:true, animations:'disabled'});
  }
  tested++;
}
// A run in progress changes on every read, so its page is rebuilt every second. Read the page in one step:
// a located element can be replaced before a second step uses it.
async function activeRun(page) {
  const rebuilt = async () => { for (const from=calls['/api/lab/runs']; calls['/api/lab/runs']<from+3;) await page.waitForTimeout(100); };
  const stop = page.locator('.haltBar button'), before = posts;
  live = true;
  records['/api/lab/runs']=[run('running'), {...run(), run_id:'run-early', detail:{...run().detail, run_id:'run-early'}}];
  records['/api/lab/role']={role:'operator'};
  haltStatus=409;
  await render(page,'overview');
  await stop.focus();
  await rebuilt();
  const [focused,x,y]=await page.evaluate(()=>{
    const el=document.querySelector('.haltBar button'), box=el.getBoundingClientRect();
    return [el===document.activeElement, box.x+box.width/2, box.y+box.height/2];
  });
  assert.ok(focused, 'the stop button keeps the keyboard');
  await page.mouse.move(x,y);
  await page.mouse.down();
  await page.waitForTimeout(1300);
  await page.mouse.up();
  const refused='This run is already stopping or has ended. Check its recorded state.';
  await page.locator('.haltBar').getByText(refused).waitFor();
  assert.equal(posts,before+1);
  await rebuilt();
  assert.ok((await page.locator('.haltBar').innerText()).includes(refused), 'a refused stop stays visible');
  assert.ok(await stop.isEnabled());
  errors.splice(errors.findIndex(e=>/409/.test(e)),1);
  haltStatus=200;
  await render(page,'finding?id='+caseId);
  await page.getByRole('button',{name:'Load older observations'}).click();
  await page.locator('a[href="#/reports?run=run-early"]').last().waitFor();
  await rebuilt();
  const log=page.locator('[data-card="Case history"]');
  assert.match(await log.innerText(),/2 of 2 recorded observations displayed/);
  assert.ok(await log.getByRole('button').isHidden(), 'nothing older is offered');
  await render(page,'inventory');
  await page.getByText('Review evidence and ownership').first().click();
  await rebuilt();
  assert.ok(await page.evaluate(()=>document.querySelector('#content details').open), 'opened details stay open');
  live = false;
}
async function mixedRecords(page) {
  const current = run(), d = current.detail;
  const seen = { ...item, path:'/api/me', classification:'active', observation_source:'direct',
    observed_at:'2026-05-02T12:00:00Z', owner_ref:'Identity team', owner_source:'sample',
    traffic:{source:'sample', window_days:90, requests_30d:2, requests_90d:9, last_seen_days_ago:3, opened_without_login:0} };
  const script = { ...item, observation_source:'script', reachable:null, observed_fields:[] };
  d.inventory = [script, seen];
  d.traffic = { source:'sample', window_days:90, only_in_traffic:[{method:'GET', path:'/log-only', requests_90d:1, requests_30d:0}] };
  d.inferred_openapi.paths[seen.path] = { get:{'x-evidence-refs':[seen.evidence_ref]} };
  d.release_checks = { status:'completed', run_id:id+'-ext',
    rules:[{ title:'Recorded access review', business_rule:'Recorded access review', outcome:'inconclusive',
      finding_id:'finding-optional', checks:[] }],
    receipts:[{receipt_id:'rcp-linked', started_ms:Date.parse(at), outcome:'completed'}] };
  d.extra_tests = {status:'none',rules:[],tests:[],suggested:[]};
  records['/api/lab/runs']=[current];
  await render(page,'inventory');
  const table = page.getByRole('table',{name:'Observed API endpoints'});
  const first = table.locator('tbody tr').first();
  assert.match(await first.innerText(), /api\/me/);
  await first.locator('summary').click();
  assert.match(await first.innerText(), /Identity team/);
  assert.match(await first.innerText(), /9 in 90 days/);
  await page.getByRole('heading',{name:'Seen only in sample traffic',exact:true}).waitFor();
  const filter = page.getByLabel('Filter API classification').first();
  await filter.selectOption('shadow');
  assert.equal(await table.locator('tbody tr').count(), 1);
  assert.match(await first.innerText(), /items/);
  await filter.selectOption('all');
  const search = page.getByLabel('Search API inventory').first();
  await search.fill('Identity team');
  assert.equal(await table.locator('tbody tr').count(), 1);
  await search.fill('');
  await page.getByLabel('Sort inventory').first().selectOption('last');
  assert.match(await first.innerText(), /api\/me/);
  const [download] = await Promise.all([page.waitForEvent('download'),
    page.getByRole('button',{name:'Download inferred OpenAPI JSON'}).click()]);
  const spec = JSON.parse(fs.readFileSync(await download.path(),'utf8'));
  assert.deepEqual(Object.keys(spec.paths).sort(),[seen.path,script.path]);
  assert.equal(spec.paths[seen.path].get['x-sample-owner'],'Identity team');
  assert.equal(spec.paths[seen.path].get['x-sample-traffic'].requests_90d,9);
  assert.equal(spec.paths[script.path].get['x-observation-source'],'script');
  assert.equal(spec.paths[script.path].get['x-reachable'],null);
  assert.equal(spec.paths[script.path].get['x-sample-traffic'],null);
  await render(page,'plan');
  assert.match(await page.locator('#content').innerText(), /Recorded access review/);
  for (const route of ['overview','scan','reports','retest','deployments','finding?id='+caseId]) {
    await render(page,route);
    const content = await page.locator('#content').innerText();
    assert.match(content, /violation/i, route);
    assert.doesNotMatch(content, /all (?:[0-9]+|reviewed) rules returned a secure|all rules secure/i, route);
    if (route==='scan') assert.match(content, /rcp-linked/);
    if (route==='reports') {
      assert.match(content, /Review required/i);
      const [file] = await Promise.all([page.waitForEvent('download'),
        page.getByRole('button',{name:'Download JSON'}).click()]);
      const report = JSON.parse(fs.readFileSync(await file.path(),'utf8'));
      assert.equal(report.verdict,'violation');
      assert.equal(report.review_required,true);
      assert.deepEqual(report.additional.map(part=>part.uncertain),[true,false]);
    }
  }
  records['/api/lab/runs']=[run()];
}
// A run that disagrees with its evidence keeps its violation and loses acceptance and resolutions.
async function conflictingRecords(page) {
  const older = { ...finding, finding_id:'finding-closed', title:'Closed earlier', category:'authentication',
    status:'resolved', lifecycle:'resolved', run_id:'run-early', retest_run_id:id, retest_revision:revision, retest_evidence_refs:['ev-closed'] };
  for (const [reason, change] of [
    [null, () => {}],
    ['Run ID mismatch', r => { r.detail.run_id = 'run-' + 'c'.repeat(32); }],
    ['Revision mismatch', r => { r.detail.revision = 'lab-rev-9'; }],
    ['Run status mismatch', r => { r.detail.state = 'incomplete'; }],
  ]) for (const secure of [false, true]) {
    const current = run(), d = current.detail;
    d.findings = secure ? [older] : [finding, older];
    if (secure) { d.rules[1].outcome = 'secure'; d.verification.business_outcome = 'secure'; }
    change(current);
    if (reason) d.accepted = true;
    records['/api/lab/runs'] = [current];
    records['/api/lab/findings'] = [finding, older];
    for (const route of ['overview','scan','deployments','warden','retest','inventory','graph','cost',
      'finding?id='+caseId,'finding?id='+older.finding_id,'reports']) {
      await render(page, route);
      const content = await page.locator('#content').innerText(), at = [reason, secure, route].join(' / ');
      assert.equal(/Run ID mismatch|Revision mismatch|Run status mismatch/.test(content), reason !== null, at);
      if (reason) assert.ok(content.includes(reason), at);
      if (route === 'overview') {
        assert.match(content, secure ? reason ? /inconclusive/i : /secure/i : /violation/i, at);
        assert.equal(/1 resolved by this run/.test(content), reason === null, at);
        assert.equal(/Sign-off withheld/.test(content), reason !== null, at);
      }
      if (route === 'retest') assert.equal(content.includes('Closed earlier'), reason === null, at);
      if (route.endsWith(older.finding_id)) assert.match(content,
        reason ? new RegExp('Retest evidence status\\s+inconclusive · ' + reason, 'i') : /Retest evidence status\s+secure/i, at);
      if (route !== 'reports') continue;
      assert.ok(content.includes('Run report · ' + revision) && content.includes(id), at);
      const [file] = await Promise.all([page.waitForEvent('download'),
        page.getByRole('button',{name:'Download JSON'}).click()]);
      const report = JSON.parse(fs.readFileSync(await file.path(),'utf8'));
      assert.equal(report.record_conflict, reason ?? undefined, at);
      assert.equal(report.verdict, secure ? reason ? 'inconclusive' : 'secure' : 'violation', at);
      assert.deepEqual([report.findings.length, report.resolved.length], [secure ? 0 : 1, reason ? 0 : 1], at);
      if (reason) assert.deepEqual([report.accepted, report.review_required], [false, true], at);
    }
  }
  records['/api/lab/runs']=[run()];
  records['/api/lab/findings']=[finding];
}
async function checks(page) {
  await page.setViewportSize({width:1440,height:900});
  await render(page,'overview');
  assert.equal(await page.locator('#nav').evaluate(nav => nav.scrollHeight <= nav.clientHeight),true);
  assert.match(await page.locator('#originBanner').innerText(),/LIVE LAB.*Production disabled/i);
  assert.match(await page.locator('#ctlPill').innerText(),/lab ready/i);
  await page.locator('#paletteButton').click();
  await page.keyboard.press('Shift+Tab');
  assert.equal(await page.evaluate(()=>!!document.activeElement.closest('#commandPalette')),true);
  await page.keyboard.press('Escape');
  assert.equal(await page.evaluate(()=>document.activeElement.id),'paletteButton');
  const nav = await page.locator('#nav a').evaluateAll(links=>links.map(a=>a.hash.slice(2)));
  assert.deepEqual(nav, ['overview','onboarding','inventory','graph','deployments','plan','scan','replay',
    'findings','warden','cost','reports','retest','evaluation','lab','challenge']);
  for(const dest of nav) {
    await page.locator('#nav a[href="#/'+dest+'"]').click();
    await page.locator('#content h1').first().waitFor();
    await page.locator('#nav a[aria-current=page][href="#/'+dest+'"]').waitFor();
  }
  await mixedRecords(page);
  await conflictingRecords(page);
  await render(page,'inventory');
  await page.getByRole('button',{name:'Compare synthetic registry records'}).click();
  await page.getByText('Complete fixture window').waitFor();
  const input = page.locator('input[type=file]');
  await input.setInputFiles({name:'sample.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({
    revision:'offline-test',endpoints:[{method:'GET',route_template:'/historical',first_seen:at,last_seen:at,
      sources:['traffic'],classification:'active',evidence_refs:['offline-1']}] }))});
  await page.getByText('/historical',{exact:true}).waitFor();
  const download=page.waitForEvent('download');
  await page.getByRole('button',{name:'Download inferred OpenAPI JSON'}).click();
  const downloaded = await download;
  const projection = JSON.parse(fs.readFileSync(await downloaded.path(),'utf8'));
  assert.deepEqual(Object.keys(projection.paths),[item.path]);
  const graph = 'graph';
  await render(page,graph);
  const node=page.getByRole('button',{name:'Inspect GET /items/{id}'});
  await node.focus();
  await page.keyboard.press('Enter');
  await page.locator('.graphNodeInspector').getByText(item.evidence_ref).waitFor();
  await render(page,'finding?id='+caseId);
  await page.getByRole('button',{name:'Load older observations'}).click();
  await page.locator('a[href="#/reports?run=run-early"]').last().click();
  await page.getByText('HISTORICAL SELECTION',{exact:true}).waitFor();
  await page.locator('h1').filter({hasText:'earlier'}).waitFor();
  assert.ok(calls['/api/lab/runs/run-early']>=2);
  records['/api/lab/health']={...health,peers:{...health.peers,warden:false}};
  records['/api/lab/runs']=[run('running')];
  records['/api/lab/role']={role:'viewer'};
  await render(page,'overview');
  assert.match(await page.locator('#ctlPill').innerText(),/degraded/i);
  const bar=page.locator('.haltBar');
  assert.match(await bar.innerText(),/read only/i);
  assert.equal(await bar.locator('button').count(),0);
  records['/api/lab/role']={role:'operator'};
  await render(page,'overview');
  assert.match(await page.locator('.integrity').innerText(),/pending/i);
  haltStatus=409;
  const refused=page.waitForEvent('console',m=>/409/.test(m.text()));
  await bar.locator('button').click();
  await bar.getByText('This run is already stopping or has ended. Check its recorded state.').waitFor();
  await refused;
  const logged=errors.findIndex(e=>/409/.test(e)); // Chrome logs every refused request.
  assert.ok(logged>=0);
  errors.splice(logged,1);
  haltStatus=200;
  await bar.locator('button').evaluate(el=>{el.click();el.click();});
  await bar.getByText(/Halt requested/).waitFor();
  assert.equal(posts,2);
  const stopped=run('halted');
  stopped.detail.stop={requested_at:at,acknowledged_at:at,final_receipt_count:1,in_flight:0,unfinished_checks:20};
  records['/api/lab/runs']=[stopped];
  await page.locator('#content[data-latest-status=halted]').waitFor();
  assert.match(await page.locator('.integrity').innerText(),/stop requested/i);
  assert.equal(await bar.count(),0);
  await activeRun(page);
  records['/api/lab/runs']=[];
  records['/api/lab/findings']=[];
  await render(page,'overview');
  await page.getByText('No deployment observed').waitFor();
  records['/api/lab/runs']=[{...run(),detail:null}];
  await page.goto(origin+'/?invalid#/overview');
  await page.getByText('Live lab unavailable',{exact:true}).waitFor();
}
(async()=>{
  fs.mkdirSync(out,{recursive:true});
  const browser=await chromium.launch({headless:true,...(channel==='chromium'?{}:{channel})});
  try {
    console.log('Browser',browser.version());
    const probe=await create(browser,1366,768);
    const elapsed=[], requests=[];
    for(let i=0;i<7;i++){
      const before=calls['/api/lab/runs']||0, start=performance.now();
      await render(probe,'overview');
      elapsed.push(Math.round(performance.now()-start));
      requests.push(calls['/api/lab/runs']-before);
    }
    console.log('Overview render (ms)',elapsed,'median',elapsed.slice().sort((a,b)=>a-b)[3], 'run list requests',requests);
    if(process.argv.includes('--measure')) return;
    assert.ok(requests.every(n=>n===1),'duplicate run list requests');
    const routes = await probe.locator('#nav a').evaluateAll(links=>links.map(a=>a.hash.slice(2)));
    assert.equal(routes.length,16);
    routes.push('finding?id='+caseId,'candidate');
    for(const [width,height,scale=1] of dimensions) {
      const page=await create(browser,width,height,scale);
      const label=width+'x'+height+'-'+Math.round(100*scale);
      for(const route of routes) await layout(page,route,label);
      console.log(label,routes.length,'routes',failures.filter(r=>r[0]===label).length,'layout failures');
      await page.context().close();
    }
    await checks(probe);
    console.log('Layouts:',tested,'Console/page/request errors:',errors.length,'Mismatches:',failures.length);
    assert.deepEqual(errors,[]);
    assert.deepEqual(failures,[]);
    console.log('PASS navigation, older history, permissions, halt, empty/error states, keyboard graph, offline inventory and OpenAPI');
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
