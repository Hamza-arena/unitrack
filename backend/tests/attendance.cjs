/* Run the calculator functions shipped to the browser without a DOM. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const app = fs.readFileSync(path.join(__dirname,'../../frontend/app.js'),'utf8');
const part = (from,to) => app.slice(app.indexOf(from), app.indexOf(to));
const context = vm.createContext({});
vm.runInContext(part('const percentage =','const state =') +
  part('function result(c)', 'function attendancePage()'), context);
for(const [limit,present,status,miss,needed] of [
  [75,18,'Safe',4,0],[75,15,'Warning',0,0],[75,10,'Short',0,20],
  [80,18,'Safe',2,0],[80,16,'Warning',0,0],[80,10,'Short',0,30],
]){
  vm.runInContext(`limit=${limit}`,context);
  const row = {present,total:20};
  const value = context.standing(row);
  assert.equal(value.status,status);
  assert.equal(value.number,miss);
  assert.equal(value.needed,needed);
  const text = context.result(row);
  if(needed) assert.ok(text.includes(`Attend the next ${needed} classes in a row.`));
  if(miss) assert.ok(text.includes(`You can miss ${miss} more classes.`));
  const projected = +((present+needed)*100/(20+needed+miss)).toFixed(1);
  assert.ok(text.includes(status==='Warning' ?
    `One more absence would put you below ${limit}%.` :
    `That brings you to ${projected}% attendance.`));
}
assert.equal(vm.runInContext('clampLimit(100)',context),99);
assert.match(context.result({present:0,total:0}),/No classes recorded/);
assert.equal(context.standing({present:0,total:0}).status,'Unknown');
console.log('Attendance matrix 6/6 + threshold cap and unrecorded classes passed');
