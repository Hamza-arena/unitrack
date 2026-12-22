/* Run the same dashboard and simulator functions that are served to the browser. */
const assert = require('node:assert/strict');
const {test} = require('node:test');
const vm = require('node:vm');
const path = require('node:path');
const fs = require('node:fs');

const load = file => fs.readFileSync(path.join(__dirname, '../../frontend', file), 'utf8');
const app = load('app.js');
const workspace = load('workspace.js');
const part = (from, to) => app.slice(app.indexOf(from), app.indexOf(to));
const row = (present, total, id='sample') => Object.freeze({present,total,id,name:id});

function create(courses=[], settings={}) {
  const context = vm.createContext({courses, document:{addEventListener(){}}, events:[], ...settings});
  vm.runInContext(part('const esc =', 'const start =')+
    part('const percentage =', 'const state =')+
    part('const karachiClock=', 'function agenda(')+workspace, context);
  return context;
}
test('allowances belong to individual courses even if overall attendance is short', () => {
  const ctx = create([row(18,20),row(1,10),row(0,0)]);
  assert.equal(ctx.allowanceTotal(),4);
  assert.equal(ctx.standing(row(19,30)).number,0);
});
test('an empty account has no simulator subject and never displays an invented percentage', () => {
  const ctx = create([row(0,0)]);
  assert.equal(ctx.selectedSubject(),undefined);
  assert.equal(ctx.allowanceTotal(),0);
  assert.doesNotMatch(ctx.subjectBars(true),/data-cmd="simulate-subject"/);
  assert.equal(vm.runInContext('pctLabel(courses[0])',ctx),'—');
});
test('a strong overall average does not hide an individual shortfall', () => {
  const ctx=create([row(30,30),row(1,5)],{enrolled:row(31,35)});
  assert.equal(ctx.standing(ctx.enrolled).status,'Safe');
  assert.match(ctx.bufferBadge(),/At risk/);
});
test('previewing an absence never changes the record', () => {
  const course=row(15,20), ctx=create([course]);
  const projected=ctx.scenario(course,2);
  assert.equal(projected.percentage,68.2);
  assert.equal(projected.needed,6);
  assert.equal(ctx.scenario(course,0).needed,0);
  assert.equal(course.total,20);
});
test('a changed attendance minimum is used for both allowances and recovery', () => {
  const course=row(18,20), ctx=create([course]);
  vm.runInContext('limit=80',ctx);
  assert.equal(ctx.allowanceTotal(),2);
  assert.equal(ctx.scenario(course,3).needed,2);
  assert.equal(ctx.scenario(course,2).number,0);
});
test('enrollment uses the latest import even across two different timezone offsets', () => {
  const ctx=create([],{enrollment:{imported_at:{
    lms:'2026-12-27T21:00:00+05:00',erp:'2026-12-27T17:00:00Z',other:null
  }}});
  assert.equal(ctx.lastPortalTime(),'2026-12-27T17:00:00Z');
});
test('a subject missing attendance can precede the first recorded subject', () => {
  const ctx=create([row(0,0,'Missing'),row(1,3,'Lab <A>')]);
  const markup=ctx.subjectBars(false);
  assert.match(markup,/data-id="1" aria-pressed="true"/);
  assert.match(markup,/Lab &lt;A&gt;/);
  assert.doesNotMatch(markup,/Missing|<A>/);
});
test('weekly workload follows the Monday and Sunday boundaries in Pakistan', () => {
  const ctx=create([], {events:[{date:new Date('2026-12-21T05:00:00Z')}]});
  vm.runInContext(`tasks=['2026-12-20T18:59:59Z','2026-12-20T19:00:00Z',
           '2026-12-27T18:59:59Z','2026-12-27T19:00:00Z'].map(s=>({due:new Date(s)}));`,ctx);
  assert.deepEqual(Array.from(ctx.weekData(new Date(2026,11,27)),d=>d.load),[100,0,0,0,0,0,50]);
});
test('a week without tasks or events renders seven zero values', () => {
  const ctx=create();
  assert.deepEqual(Array.from(ctx.weekData(),d=>d.load),Array(7).fill(0));
});
