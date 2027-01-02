// KESTREL finals | offline UI regression cases | run from the repository root.
// Requires Node 20+, Product's Playwright dev dependency and a local Chromium browser.
// node Kestrel_Merge_Check.cjs
// Optional: set KESTREL_UI_BROWSER to "chromium" or "msedge" for another installed browser.
// No server, credentials or target required. All page requests are intercepted.
// These are presentation tests. They do not assess detector accuracy or evidence quality.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const product = path.resolve('components/product');
const ui = path.join(product, 'ui');
const load = createRequire(path.join(product, 'package.json'));
const ruleNames = [
  ['access_control','outcome','Booking ownership'],
  ['business_logic','business_outcome','Refund integrity'],
  ['authentication','auth_outcome','Session validity'],
  ['data_exposure','exposure_outcome','Data minimization'],
  ['api_hygiene','hygiene_outcome','Ledger access'],
  ['injection','injection_outcome','Search validation'],
  ['server_side','server_outcome','Resource policy']
];
const origin = 'https://ui.invalid';
const browserChoice = process.env.KESTREL_UI_BROWSER || 'chrome';
const id = 'run-ui-only';
const revision = 'lab-bench-2';
function sample(mask = 0, status = 'completed', unsure = -1) {
  const detail = {run_id:id, revision, state:status, target_ref:'tgt-synthetic-lab',
    metrics:{}, timestamps:{T0:'2026-12-30T11:00:00Z'}, inventory:[], tests:[], receipts:[], findings:[]};
  if (status === 'completed') {
    detail.timestamps.completed_at='2026-12-30T11:00:04Z';
    detail.metrics.total_run_ms=4000;
    detail.verification={};
    detail.rules=ruleNames.map(([category, key, title], i) => {
      const outcome = i === unsure ? 'inconclusive' : (mask & (1 << i)) ? 'violation' : 'secure';
      detail.verification[key] = outcome;
      const finding_id = 'ui-' + i;
      if (outcome === 'violation') detail.findings.push({
        finding_id, category, title, status:'open', run_id:id, revision,
        severity:i === 1 ? 'critical' : 'high', owner_team:'Example review team',
        business_rule:title, potential_impact:'Synthetic example',
        evidence_refs:['ui-only-'+i], remediation:'Review the synthetic record'
      });
      return {category, title, business_rule:title, finding_id, outcome, checks:[]};
    });
  }
  return {
    '/api/meta':{ product_mode:'lab', controller:{ compatible:true, reachable:true, ready:true, health:{ready:true} } },
    '/api/session':{authenticated:true, run_ids:[id]},
    '/api/lab/runs':[{run_id:id,revision,status,detail}],
    '/api/lab/health':{ready:true,production_activation:false,peers:{}},
    '/api/lab/findings':detail.findings
  };
}
async function main() {
  if (!fs.existsSync(path.join(ui,'index.html'))) throw Error('Start in the KESTREL repository root.');
  let chromium;
  try { ({chromium}=load('@playwright/test')); }
  catch { ({chromium}=load('playwright')); }
  if (!['chrome','chromium','msedge'].includes(browserChoice)) throw Error('Choose chrome, msedge or chromium.');
  const browser=await chromium.launch({headless:true, ...(browserChoice==='chromium'?{}:{channel:browserChoice})});
  const fails=[];
  let groups=0;
  const check=(name,ok,description)=>{ groups++; console.log(ok?'PASS':'FAIL', name, description || ''); if(!ok) fails.push(name); };
  try {
    console.log('Offline Product UI checks / browser '+browser.version());
    const context=await browser.newContext({serviceWorkers:'block',viewport:{width:1366,height:768}});
    let records=sample(), sequence=0;
    const errors = [];
    await context.route('**/*',route=>{
      const request=route.request(), url=new URL(request.url());
      if (url.origin!==origin || request.method()!=='GET') return route.abort();
      const p=url.pathname;
      if (Object.hasOwn(records,p)) {
        return route.fulfill({json:{schema_version:'1.0',request_id:'ui-regression',data:records[p]}});
      }
      if (p==='/' || /^\/(?:js\/[\w.-]+\.js|css\/[\w.-]+\.css|fonts\/[\w.-]+\.woff2|data\/evaluation-summary\.json|favicon\.svg)$/.test(p)) {
        const file=path.join(ui,p==='/'?'index.html':p.slice(1));
        if (fs.existsSync(file)) return route.fulfill({path:file});
      }
      return route.fulfill({status:404,body:''});
    });
    const page=await context.newPage();
    page.setDefaultTimeout(5000);
    page.on('pageerror', e=>errors.push(e.message));
    async function render(route, data) {
      records=data;
      await page.goto(origin+'/?mock='+(++sequence)+'#/'+route,{waitUntil:'domcontentloaded'});
      await page.locator('#content[data-state="idle"], #content .alert').first().waitFor();
      const container=page.locator('#content');
      if(await container.locator('.alert').count()) throw Error('Page could not display the test fixture. Check the UI contract.');
      const content=(await container.innerText()).replace(/\s+/g,' ');
      const labels=(await container.locator('.statusHero .heroBadge').allInnerTexts()).map(t=>t.trim().toLowerCase());
      return {label:labels.at(-1)||'', content};
    }
    const good=await render('reports', sample());
    check('All seven secure',good.label==='secure','headline='+good.label);
    const secure=[],other=[];
    for(let mask=1;mask<128;mask++){
      const {label}=await render('reports',sample(mask));
      if(label==='secure') secure.push(mask);
      else if(label!=='violation') other.push(mask);
    }
    check('Every completed report with violations says violation',secure.length===0 && other.length===0,
      secure.length+' of 127 say secure, '+other.length+' other unexpected labels');
    const mainView=await render('overview',sample(2));
    check('Refund-only violation in Command Center',mainView.label==='violation','headline='+mainView.label);
    await render('retest',sample(2));
    const row=await page.locator('#content tbody tr').filter({hasText:revision}).last().innerText();
    check('Refund-only violation in Retest History',/\bviolation\b/i.test(row),row.replace(/\s+/g,' '));
    const uncertain=await render('reports',sample(0,'completed',2));
    check('One inconclusive rule prevents an all-clear',uncertain.label==='inconclusive' &&
      !/all 7 rules returned a secure/i.test(uncertain.content),'headline='+uncertain.label);
    for(const state of ['halted','incomplete']){
      const result=await render('reports',sample(0,state));
      check('Terminal state '+state, !['secure','in progress',''].includes(result.label)
        && result.content.toLowerCase().includes(state),'headline='+result.label);
    }
    // Extra cases combine the two branches' UI record shapes. No service runs here.
    // Optional groups that have no records are different from a returned uncertain result.
    function extended(field, verdict) {
      return {[field]:{status:'completed',rules:[{title:'Synthetic review',category:'ui_example',
        business_rule:'Synthetic review',outcome:verdict,checks:[],finding_id:'ui-optional'}]}};
    }
    async function reportCheck(name,patch,allowed,mask=0) {
      const data=sample(mask);
      const d=data['/api/lab/runs'][0].detail;
      patch(d);
      const result=await render('reports',data);
      const badClear= !allowed.includes('secure') && /all (?:\d+|reviewed) rules returned a secure/i.test(result.content);
      check(name,allowed.includes(result.label) && !badClear,
        'headline='+result.label+' | expected '+allowed.join(' or ')+(badClear?' | conflicting all-clear':''));
    }
    const uncertainLabels=['inconclusive','review required','incomplete'];
    await reportCheck('A missing mandatory record blocks a secure headline', d=>{
      d.rules.pop(); delete d.verification.server_outcome;
    },uncertainLabels);
    await reportCheck('A duplicate mandatory record blocks a secure headline', d=>{
      d.rules.push({...d.rules[0]});
    },uncertainLabels);
    await reportCheck('Explicit review state blocks a secure headline', d=>{
      d.accepted=false; d.review_required=true;
    },['review required','inconclusive']);
    const sections=['release_checks','extra_tests','follow_up_tests'];
    for (const field of sections) {
      await reportCheck('Uncertain record in '+field, d=>{
        Object.assign(d,extended(field,'inconclusive'));
      },uncertainLabels);
    }
    await reportCheck('All supplied records secure', d=>{
      for(const field of sections) Object.assign(d,extended(field,'secure'));
    },['secure']);
    await reportCheck('Confirmed violation stays visible alongside uncertainty', d=>{
      Object.assign(d,extended('follow_up_tests','inconclusive'));
    },['violation'],2);
    check('No uncaught page errors',errors.length===0,errors.slice(0,2).join(' / '));
    console.log('Passed groups:',groups-fails.length,'of',groups,'| Failed groups:',fails.length,'| All verdicts were supplied as synthetic UI inputs.');
    if(fails.length) process.exitCode=1;
  } finally { await browser.close(); }
}
main().catch(e=>{console.error(e.message);process.exitCode=2;});
