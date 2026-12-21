/* Exercise the browser's day boundaries with the host clock outside Pakistan. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../../frontend/app.js'),'utf8');
const part=(from,to)=>app.slice(app.indexOf(from),app.indexOf(to));
process.env.TZ='America/Los_Angeles';
let now='2026-12-26T18:00:00Z'; // Saturday 23:00 PKT
class Clock extends Date{
  constructor(...args){super(...(args.length?args:[now]));}
  static now(){return Date.parse(now);}
}
const task=(due,done=false)=>({due:new Clock(due),done});
const tasks=[
  task('2026-12-26T17:59:59Z'),task('2026-12-26T18:59:59Z'),
  task('2026-12-26T19:00:00Z'),task('2026-12-27T18:59:59Z'),
  task('2026-12-27T19:00:00Z'),task('2026-12-26T18:30:00Z',true)
];
const context=vm.createContext({Date:Clock,tasks});
vm.runInContext(part('const fmt =','const start =')+
  part('const karachiClock=','function agenda(')+
  part('const state =','function left('),context);
function check(today,week){
  assert.deepEqual([...context.windowTasks('today')],today);
  assert.deepEqual([...context.windowTasks('week')],week);
}
check([tasks[1]],[tasks[2],tasks[3]]);
assert.equal(context.relative(tasks[2].due),'Tomorrow');
now='2026-12-26T19:00:01Z'; // Sunday
check([tasks[3]],[]);
assert.equal(context.relative(tasks[4].due),'Tomorrow');
now='2026-12-27T19:00:00Z'; // Monday
check([tasks[4]],[]);
console.log('Karachi deadline windows 3/3 passed');
