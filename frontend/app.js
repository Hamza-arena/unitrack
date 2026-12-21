const $ = selector => document.querySelector(selector);
const paths = {
  overview:'<rect x="3" y="3" width="7.2" height="7.2" rx="2"/><rect x="13.8" y="3" width="7.2" height="7.2" rx="2"/><rect x="3" y="13.8" width="7.2" height="7.2" rx="2"/><rect x="13.8" y="13.8" width="7.2" height="7.2" rx="2"/>',
  tasks:'<rect x="4" y="5" width="16" height="17" rx="3"/><rect x="8" y="2" width="8" height="5" rx="2" fill="white"/><path d="m8.5 14 2.5 2.5 5-5"/>',
  attendance:'<path d="M4 20V10m6 10V4m6 16v-7m5 7V7"/>',
  calendar:'<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18M7 14h1m3.5 0h1M16 14h1M7 17.5h1m3.5 0h1"/>',
  settings:'<circle cx="12" cy="12" r="3.4"/><path d="m10 2-.8 2.3-2 .9-2.3-.9-2 3.6L4.5 10v4l-1.6 2.1 2 3.6 2.3-.9 2 .9L10 22h4l.8-2.3 2-.9 2.3.9 2-3.6-1.6-2.1v-4l1.6-2.1-2-3.6-2.3.9-2-.9L14 2z"/>',
  search:'<circle cx="10.5" cy="10.5" r="7.4"/><path d="m16 16 5 5"/>',
  bell:'<path d="M18.6 10c0-4.3-2.7-7-6.6-7s-6.6 2.7-6.6 7C5.4 15 2 15 3.6 17.5h16.8C22 15 18.6 15 18.6 10ZM10 20.5q2 2 4 0"/>',
  clock:'<circle cx="12" cy="12" r="9"/><path d="M12 6.5V12l3.5 2"/>',
  db:'<ellipse cx="12" cy="5.6" rx="8" ry="3.3"/><path d="M4 5.6v12.8a8 3.3 0 0 0 16 0V5.6M4 12a8 3.3 0 0 0 16 0"/>',
  code:'<path d="m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16"/>',
  math:'<path d="M17 3h-1.5C13 3 12 4 11.5 7L9 17q-.7 4-5 3M6 10h9m0 4 6 6m0-6-6 6"/>',
  layers:'<path d="m12 2 10 5-10 5L2 7zM2 12l10 5 10-5M2 17l10 5 10-5"/>',
  cpu:'<rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"/>',
  refresh:'<path d="M20 10a8.25 8.25 0 0 0-14.6-3L3 10m0-6v6h6m-5 4a8.25 8.25 0 0 0 14.6 3l2.4-3m0 6v-6h-6"/>',
  arrow:'<path d="M4 12h16m-6-6 6 6-6 6"/>', next:'<path d="m9.5 6 6 6-6 6"/>',
  prev:'<path d="m14.5 6-6 6 6 6"/>', down:'<path d="m6 9 6 6 6-6"/>',
  close:'<path d="m6 6 12 12M6 18 18 6"/>', check:'<path d="m4 12 5 5L20 6"/>',
  logout:'<path d="M10 3H4v18h6M9 12h12m-5-5 5 5-5 5"/>',
  plus:'<path d="M4 12h16M12 4v16"/>', timer:'<circle cx="12" cy="14" r="8"/><path d="M12 6V2m-3 0h6m3 5 2-2m-8 9 3-4"/>',
  play:'<path d="m7 4 13 8-13 8z" fill="currentColor"/>',pause:'<path d="M8 5v14M16 5v14" stroke-width="4"/>',
  cap:'<path d="m2 9 10-5 10 5-10 5zM6 12v5q6 5 12 0v-5m4-3v7"/>',
  chart:'<path d="M3 3v18h18M7 15l4-5 4 3 6-8"/>',
  alert:'<path d="M10.3 4a2 2 0 0 1 3.4 0l8 14a2 2 0 0 1-1.7 3H4a2 2 0 0 1-1.7-3zM12 10v4m0 3v.2"/>',
  info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.4"/>'
};
const icon = (name,size=20) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none"
  stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]}</svg>`;
const esc = text => String(text).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const fmt = (date,options) => date.toLocaleDateString('en-US',options);
const fullDate = date => fmt(date,{weekday:'long',month:'long',day:'numeric',year:'numeric'});
const shortDate = date => fmt(date,{month:'short',day:'numeric'});
const time = date => date.toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit'});
const pad = value => String(value).padStart(2,'0');
const dateId = d => `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
const daysAfter = (date,n) => new Date(date.getFullYear(),date.getMonth(),date.getDate()+n);
const today = () => daysAfter(new Date(),0);
const relative = date => dateId(date)===dateId(today())?'Today':dateId(date)===dateId(daysAfter(today(),1))?'Tomorrow':shortDate(date);
const start = new Date();
let lastUpdate = start;
let courses = [
  {name:'Database Systems', code:'CS 301', icon:'db', hue:'violet', present:18,total:20},
  {name:'Data Structures', code:'CS 204', icon:'code', hue:'blue', present:19,total:22},
  {name:'Calculus II', code:'MA 202', icon:'math', hue:'orange', present:14,total:18},
  {name:'Software Engineering', code:'CS 310', icon:'layers', hue:'pink', present:21,total:22},
  {name:'Operating Systems', code:'CS 303', icon:'cpu', hue:'green', present:14,total:20}
];
let enrolled = {present:0,total:0};
const recomputeEnrolled = () => { enrolled = courses.reduce((sum,c)=>({present:sum.present+c.present,total:sum.total+c.total}),{present:0,total:0}); };
recomputeEnrolled();
const percentage = ({present,total}) => total ? +(present/total*100).toFixed(1) : 0;
let limit = 75;
const clampLimit = value => Math.min(99,Math.max(1,Math.round(value)||75));
// Mirrors backend calculator.py exactly: Short below the limit; Warning
// within 5 points above it OR with at most 1 safe absence left; Unknown
// when no classes have been held. can-miss/needed match the backend
// formulas floor(P/limit - T) and ceil((limit*T - 100*P)/(100 - limit)).
function standing({present,total}) {
  if(!total) return {status:'Unknown',advice:'No classes yet',number:0,needed:0};
  const delta = present*100 - total*limit;
  const number = Math.max(0,Math.floor(delta/limit));
  const needed = Math.max(0,Math.ceil(-delta/(100-limit)));
  const status = delta < 0 ? 'Short' : delta < 5*total || number <= 1 ? 'Warning' : 'Safe';
  const advice = delta < 0 ? `Attend ${needed} in a row` : number ? `Can miss ${number} more` : 'No more absences';
  return {status,advice,number,needed};
}
const statusClass = status => status==='Unknown' ? 'warning' : status.toLowerCase();
// Sample deadlines follow the local day. No portal or credential access.
function deadline(days,hour,minute=0) {
  const date = daysAfter(start,days);
  date.setHours(hour,minute,59,999);
  return date;
}
const late = deadline(0,23,59);
const soon = new Date(Math.min(start.getTime()+((3*60+25)*60000),start.getTime()+(late-start)*.56));
let tasks = [
  [0,'ER Diagram Design','Assignment',soon],
  [1,'Trees & Graphs','Quiz',late],
  [2,'Integration Techniques','Assignment',deadline(1,16)],
  [3,'Agile Methodologies','Quiz',deadline(2,11,30)],
  [4,'Process Scheduling','Assignment',deadline(4,20)],
  [3,'Requirements Analysis','Assignment',deadline(-1,19),true],
  [0,'Relational Algebra','Quiz',deadline(-2,16),true],
  [2,'Series & Sequences','Quiz',deadline(-4,11)],
  [1,'Linked Lists','Assignment',deadline(-5,10),true]
].map(([course,title,type,due,done=false],id)=>({course:courses[course],id,title,type,due,done}));
const state = t => t.done?'Submitted':t.missed||t.due < new Date()?'Missed':'Pending';
const findTask = id => tasks.find(t=>String(t.id)===String(id));
const pending = () => tasks.filter(t=>state(t)==='Pending').sort((a,b)=>a.due-b.due);
const upcoming = () => pending().filter(t=>t.due<daysAfter(today(),7));
const dueToday = () => pending().filter(t=>dateId(t.due)===dateId(today()));
function left(date) {
  const minutes = Math.max(1,Math.ceil((date-Date.now())/60000));
  if(minutes>=1440) return `${Math.floor(minutes/1440)}d ${Math.floor(minutes/60)%24}h left`;
  return `${minutes>=60?Math.floor(minutes/60)+'h ':''}${minutes%60}m left`;
}
const pages = {overview:'Overview',tasks:'Tasks',attendance:'Attendance',calendar:'Calendar',settings:'Settings'};
const prefs = {day:true,hours:true,newTask:true,warning:true,motion:true};
let view='overview', filter='All', group='Pending', period='Week', selected=today(), read=false;
let seconds=25*60, finish=0, duration=25, focusCourse=0;
let noticesEnabled = () => prefs.day||prefs.hours||prefs.newTask||prefs.warning;
const brand = `<img src="assets/mark.svg" alt="" width="39" height="39">UniTrack`;
const avatar = `<img class="avatar" src="assets/student.svg" alt="" width="40" height="40">`;
const control = (cmd,label,symbol,extra='') => `<button class="square ${extra}" data-cmd="${cmd}" aria-label="${label}" title="${label}">${icon(symbol)}</button>`;
function nav(mobile) {
  return Object.entries(pages).slice(0,mobile?5:4).map(([key,name])=>
    `<button data-go="${key}" ${view===key?'aria-current="page"':''}>${icon(key,mobile?22:18)}${key==='overview'&&mobile?'Home':name}</button>`).join('');
}
function header(){
  $('#header').innerHTML=`<div class="wrap bar"><button class="brand" data-go="overview">${brand}</button>
    <nav aria-label="Main">${nav(false)}</nav>
    <div class="actions">${control('search','Search','search')}${control('inbox','Notifications','bell',!read&&noticesEnabled()?'unread':'')}
      <button class="account" data-cmd="profile" aria-label="Profile and settings">${avatar}${icon('down',16)}</button>
    </div></div>`;
  $('#dock').innerHTML=nav(true);
}
const titleLink = (name,to,copy='View all') => `<div class="section-head"><h2>${name}</h2><button class="link" data-go="${to}">${copy} ${icon('arrow',17)}</button></div>`;
let dataSource = 'demo';
const refresh = () => `<button class="updated" data-cmd="sync" title="${dataSource==='backend'?'Refresh from backend':'Backend unreachable — showing demo data'}">${icon('refresh',15)} Last updated ${time(lastUpdate)} · ${dataSource==='backend'?'Backend':'Demo data'}</button>`;
const pageTitle = (title,caption,actions=refresh()) => `<div class="page-head"><div><h1>${title}</h1><p>${caption}</p></div>${actions}</div>`;
function courseIcon(c){
  return `<span class="course-icon ${c.hue}">${icon(c.icon,23)}</span>`;
}
function taskRow(t) {
  const status = state(t);
  const waiting = status==='Pending';
  const urgency = relative(t.due)==='Today'?'urgent':relative(t.due)==='Tomorrow'?'warning':'';
  return `<button class="task-row" data-cmd="task" data-id="${esc(t.id)}">
    ${courseIcon(t.course)}
    <span class="task-label"><strong>${esc(t.title)}</strong><small>${esc(t.course.name)} <em>·</em> ${esc(t.type)}</small></span>
    <span class="task-date"><span>${relative(t.due)}, ${time(t.due)}</span>
    ${waiting?`<small class="count ${urgency}">${icon('clock',13)}<span data-due="${esc(t.id)}">${left(t.due)}</span></small>`:`<small class="${t.done?'safe':'short'}">${status}</small>`}</span>
    ${icon('next',17)}</button>`;
}
function chips(values,active,key){
  return `<div class="chips">${values.map(([value,title])=>`<button data-cmd="${key}" data-id="${value}" aria-pressed="${value===active}">${title}</button>`).join('')}</div>`;
}
const empty = text => `<div class="empty">${icon('check',24)} ${text}</div>`;
function workList(){
  const items = view==='overview'?upcoming():tasks.filter(t=>state(t)===group).sort((a,b)=>group==='Pending'?a.due-b.due:b.due-a.due);
  const visible = items.filter(t=>filter==='All'||t.type===filter);
  return `${chips([['All',`All <b>${items.length}</b>`],['Assignment','Assignments'],['Quiz','Quizzes']],filter,'filter')}
    <div class="rows">${visible.map(t=>taskRow(t)).join('')||empty('No tasks in this selection.')}</div>`;
}
const tag = s => `<span class="tag ${statusClass(s)}">${s}</span>`;
function progress(c){
  return `<span class="track" style="--value:${percentage(c)}%;--target:${limit}%"><i></i></span>`;
}
function ring(c,label='Overall'){
  const val = percentage(c);
  return `<div class="ring ${statusClass(standing(c).status)}">
    <svg viewBox="0 0 120 120" aria-hidden="true">
      <circle cx="60" cy="60" r="52" class="base"/>
      <circle cx="60" cy="60" r="52" pathLength="100" class="sweep" stroke-dasharray="${val} 100"/>
    </svg>
    <div><strong>${val}<span>%</span></strong><small>${label}</small></div></div>`;
}
function attendanceSummary(){
  return `<div class="attendance-top">${ring(enrolled)}
    <div class="legend">
      ${[['Classes held',enrolled.total,'neutral'],['Present',enrolled.present,'safe'],['Absent',enrolled.total-enrolled.present,'short']].map(([name,n,h])=>`<div><i class="${h}"></i>${name}<b>${n}</b></div>`).join('')}
    </div></div>`;
}
function priorityAlert(){
  if(!prefs.warning)return '';
  const held=courses.filter(c=>c.total>0);
  if(!held.length)return '';
  const course=held.reduce((lowest,c)=>c.present*lowest.total<lowest.present*c.total?c:lowest);
  const {status,advice}=standing(course);
  if(status==='Safe')return '';
  return `<button class="priority ${statusClass(status)}" data-cmd="course" data-id="${courses.indexOf(course)}">
    ${icon('alert',19)}<span><strong>${esc(course.name)} · ${percentage(course)}%</strong>
    <small>${advice} · ${limit}% minimum</small></span>${icon('next',17)}</button>`;
}
function overview(){
  const hour = new Date().getHours();
  const count = dueToday().length;
  const greeting = hour<12?'morning':hour<17?'afternoon':'evening';
  return `<section class="hero">
    <div class="art">${campus()}</div>
    <div class="welcome">
      <div class="date">${icon('calendar',17)} ${fullDate(today())}</div>
      <h1>Good ${greeting}, Hamza!<svg class="rays" viewBox="0 0 37 37" aria-hidden="true"><path d="m5 16 2-12m7 16 12-11m-7 20 13-2" fill="none" stroke="#f3ad34" stroke-width="4.5" stroke-linecap="round"/></svg></h1>
      <p>You have <b>${count} ${count===1?'task':'tasks'} due today</b> and <b>${upcoming().length} this week</b>.</p>
      <div class="hero-actions"><button class="primary" data-cmd="plan">Today's plan ${icon('arrow',17)}</button>${refresh()}</div>
    </div></section>
    <div class="grid">
      ${priorityAlert()}
      <section class="card deadlines">${titleLink('Upcoming deadlines','tasks')}<div id="work">${workList()}</div></section>
      <section class="card summary">${titleLink('Attendance','attendance','View details')}
        ${attendanceSummary()}
        <div class="summary-head"><h3>By subject</h3><small>Minimum ${limit}%</small></div>
        <div class="breakdown">${courses.map((c,i)=>`<button class="summary-line ${statusClass(standing(c).status)}" data-cmd="course" data-id="${i}">
          <span>${esc(c.name)}</span>${progress(c)}<b>${percentage(c)}%</b>${tag(standing(c).status)}</button>`).join('')}</div>
      </section>
      <section class="card activity" id="activity">${activity()}</section>
      <section class="card focus">${focusPanel()}</section>
    </div>`;
}
function activity(){
  const weekly = period==='Week';
  const values = weekly?[1.5,3,2.25,1,3.75,2,2.5]:[12,18,14,16];
  const labels = weekly?values.map((_,i)=>fmt(daysAfter(today(),i-6),{weekday:'short'})):['Week 1','Week 2','Week 3','Week 4'];
  const total = values.reduce((sum,n)=>sum+n,0);
  return `<div class="section-head"><h2>Study activity</h2>${chips([['Week','Week'],['Month','Month']],period,'period')}</div>
    <div class="total"><strong>${total}h</strong> in the last ${weekly?'7 days':'4 weeks'}</div>
    <div class="bars">${values.map((n,i)=>`<div style="--size:${n/(weekly?4:20)*100}%"><span>${n}h</span><i></i><small>${labels[i]}</small></div>`).join('')}</div>`;
}
function focusPanel(){
  return `<div class="section-head"><h2>Focus timer</h2>${icon('timer',23)}</div>
    <div class="focus-detail">
    <div><button class="link" data-cmd="focus-options">${esc(courses[focusCourse]?.name||'No subject yet')} ${icon('down',15)}</button>
    <div id="counter">${timerText()}</div>
    <div class="buttons"><button class="primary" data-cmd="timer">${icon(finish?'pause':'play',15)} ${finish?'Pause':seconds===duration*60?'Start focus':'Resume'}</button>
    ${control('reset','Reset focus timer','refresh')}</div></div>
    <img src="assets/books.svg" alt=""></div>`;
}
function tasksPage(){
  return `${pageTitle('Assignments & quizzes','Deadlines and submissions across your courses.')}
    <section class="card full-tasks">
      ${chips(['Pending','Submitted','Missed'].map(s=>[s,`${s} <b>${tasks.filter(t=>state(t)===s).length}</b>`]),group,'group')}
      <div id="work">${workList()}</div>
    </section>`;
}
const courseOptions = selectedIndex => courses.map((c,i)=>`<option value="${i}" ${selectedIndex===i?'selected':''}>${esc(c.name)}</option>`).join('');
function calculator(i=0){
  if(!courses.length) return `<div class="calc"><h2>Leave calculator</h2><p>No subjects yet.</p></div>`;
  return `<div class="calc">
    <h2>Leave calculator</h2>
    <p>Try different numbers against your ${limit}% minimum.</p>
    <label>Subject<select class="calc-course">${courseOptions(i)}</select></label>
    <div class="pair">
    <label>Present<input class="present" type="number" inputmode="numeric" min="0" max="9999" value="${courses[i].present}"></label>
    <label>Total classes<input class="total" type="number" inputmode="numeric" min="1" max="9999" value="${courses[i].total}"></label></div>
    <output class="result" aria-live="polite">${result(courses[i])}</output></div>`;
}
function result(c) {
  const {present,total}=c;
  if(!Number.isInteger(total)||!Number.isInteger(present)||total<1||total>9999||present<0||present>total){
    return '<span class="short">Enter whole numbers. Total must be 1–9,999 and present must be between 0 and total.</span>';
  }
  const {status,number,needed}=standing(c);
  const text = status==='Short'?`Attend the next ${needed} ${needed===1?'class':'classes'} in a row.`:
    number===0?'Attend your next class.':`You can miss ${number} more ${number===1?'class':'classes'}.`;
  const projected = status==='Short' ? (present+needed)*100/(total+needed):present*100/(total+number);
  return `<span class="${statusClass(status)}">${percentage(c)}% now · ${status}</span>
    <strong>${text}</strong><small>${number===0?`One more absence would put you below ${limit}%.`:`That brings you to ${+projected.toFixed(1)}% attendance.`}</small>`;
}
function attendancePage(){
  return `${pageTitle('Attendance',`Your minimum is ${limit}% in each subject.`)}
    <div class="two-cols attendance-page">
      <div class="card course-list"><div class="section-head"><h2>Subject breakdown</h2><button class="link" data-go="settings">Edit limit ${icon('settings',16)}</button></div>
      ${courses.map((c,i)=>`<button data-cmd="course" data-id="${i}" class="course-row ${statusClass(standing(c).status)}">
          <span>${courseIcon(c)}<strong>${esc(c.name)}</strong>${tag(standing(c).status)}<b>${percentage(c)}%</b></span>
          ${progress(c)}
          <span><small>${c.present} present · ${c.total-c.present} absent · ${c.total} total</small><small>${standing(c).advice}</small></span></button>`).join('')}
      </div>
      <aside><section class="card"><h2>Overall attendance</h2>${attendanceSummary()}</section>
      <section class="card">${calculator()}</section></aside>
    </div>`;
}
const events = [
 {name:'Data Structures',detail:'Lecture · Room B-204',date:deadline(0,9)},
 {name:'Database Systems',detail:'Lab · Room C-102',date:deadline(0,13,30)},
 {name:'Software Engineering',detail:'Lecture · Room A-105',date:deadline(1,10)}
];
function agenda(day){
  const items = [...events,...tasks.map(t=>({name:t.title,date:t.due,detail:t.type+' · '+state(t),task:t}))];
  return `<div class="agenda">${items.filter(e=>dateId(day)===dateId(e.date)).sort((a,b)=>a.date-b.date).map(e=>{
    const element = e.task?'button':'div';
    return `<${element} class="event" ${e.task?`data-cmd="task" data-id="${esc(e.task.id)}"`:''}>
      <small>${time(e.date)}</small><span><strong>${esc(e.name)}</strong><small>${esc(e.detail)}</small></span>
      ${e.task?icon('next',16):''}</${element}>`;
  }).join('')||empty('No plans for this day.')}</div>`;
}
function calendarPage(){
  const first = new Date(selected.getFullYear(),selected.getMonth(),1);
  const monday = daysAfter(first,-((first.getDay()+6)%7));
  const dates = new Set([...events.map(e=>dateId(e.date)),...tasks.map(t=>dateId(t.due))]);
  return `${pageTitle('Calendar','Your classes, deadlines and study plans.',`<button class="primary" data-cmd="event">${icon('plus',18)} Add event</button>`)}
    <div class="two-cols"><section class="card">
      <div class="section-head"><h2>${fmt(first,{month:'long',year:'numeric'})}</h2>
      <div class="buttons">${control('prev','Previous month','prev')}<button class="link" data-cmd="today">Today</button>${control('next','Next month','next')}</div></div>
      <div class="month">${['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(d=>`<small>${d}</small>`).join('')}
      ${Array.from({length:42},(_,i)=>{
        const d=daysAfter(monday,i), id=dateId(d);
        return `<button class="${d.getMonth()!==first.getMonth()?'outside':''} ${id===dateId(today())?'today':''}" data-cmd="day" data-id="${id}" aria-label="${fullDate(d)}${dates.has(id)?', has events':''}" aria-pressed="${id===dateId(selected)}">${d.getDate()}${dates.has(id)?'<i></i>':''}</button>`;
      }).join('')}</div>
    </section><section class="card"><h2>${relative(selected)==='Today'?'Today’s plan':'Agenda · '+shortDate(selected)}</h2><p>${fullDate(selected)}</p>${agenda(selected)}</section></div>`;
}
const toggles = [
  ['day','1 day before','See deadlines in the next 24 hours.'],
  ['hours','3 hours before','Show a second reminder for urgent work.'],
  ['newTask','New assignments & quizzes','Show new coursework in Notifications.'],
  ['warning','Attendance alerts','Flag subjects within 5 points of the minimum or below it.'],
  ['motion','Motion effects','Animate the campus, charts and page transitions.']
];
const profile = `<div class="profile">${avatar}<div><h2>Hamza Khan</h2><p>BS Computer Science · Semester 5</p></div></div>`;
function settingsPage(){
  return `${pageTitle('Settings','These preferences apply to this demo session.','')}
    <div class="two-cols"><section class="card settings">
      <h2>Reminders</h2>
      ${toggles.map(([key,name,detail],i)=>`${i===4?'<h2>Display</h2>':''}
      <label class="setting"><span><strong>${name}</strong><small>${detail}</small></span>
      <input type="checkbox" role="switch" data-toggle="${key}" ${prefs[key]?'checked':''}></label>`).join('')}
      <h2>Attendance</h2>
      <form id="limit-form"><label>Minimum attendance (%)<input type="number" min="1" max="99" value="${limit}" required></label>
        <button class="primary">Save limit</button></form>
    </section><aside><section class="card">${profile}
      <p class="demo-note">${dataSource==='backend'?'Connected to the local UniTrack backend. Attendance, tasks and the limit are saved there. Lecture events and study activity are still sample data. Reminders appear in the app only.':'Backend unreachable — this preview uses sample LMS and ERP data. Changes reset when you reload. Reminders appear in the app only.'}</p>
      ${refresh()}<button class="logout" data-go="login">${icon('logout')} Log out</button>
    </section></aside></div>`;
}
function loginPage(){
  return `<section class="login card">
    <div class="art">${campus()}</div>
    <div class="brand">${brand}</div>
    <h1>Welcome back</h1><p>Sign in with your demo student account.</p>
    ${profile}<button class="primary" data-go="overview">Sign in as Hamza ${icon('arrow',18)}</button>
    <small>Sample data only. No password required.</small>
    </section>`;
}
const sheet=$('#sheet');
function modal(title,content){
  sheet.innerHTML=`<div class="section-head"><h2 id="sheet-title">${esc(title)}</h2>${control('close','Close','close')}</div>${content}`;
  if(!sheet.open) sheet.showModal();
  sheet.scrollTop=0;
}
function taskDetails(t){
  const status=state(t);
  modal(t.title,`<div class="detail">
    ${courseIcon(t.course)}<div><strong>${esc(t.course.name)}</strong><small>${esc(t.type)} · ${esc(t.course.code||'')}</small></div>${tag(status)}</div>
    <div class="note"><strong>${fullDate(t.due)}</strong>
    <p>Due at ${time(t.due)}${status==='Pending'?` · <span data-due="${esc(t.id)}">${left(t.due)}</span>`:''}</p></div>
    <p>${esc(t.description||['Draw an ER diagram for a library. Include keys and label the relationships.','Review binary trees, traversals and graph search.','Complete problems 1–10 from the integration worksheet.','Review sprint planning and team roles.','Compare round robin and shortest job first.'][t.id]||'Review this activity in your course history.')}</p>
    ${status==='Missed'?'':`<button class="primary wide" data-cmd="submit-task" data-id="${esc(t.id)}">${icon(t.done?'refresh':'check',18)} ${t.done?'Undo submission':'Mark as submitted'}</button>`}
    <small class="hint">${dataSource==='backend'?'Saved in UniTrack only. This does not send work to your LMS.':'Demo only. This does not send work to your LMS.'}</small>`);
}
function notifications(){
  const list = [];
  const freshQuiz = pending().filter(t=>t.type==='Quiz').sort((a,b)=>b.due-a.due)[0];
  if(prefs.newTask&&freshQuiz) list.push([freshQuiz.title,`New quiz · ${freshQuiz.course.name}`,'task',freshQuiz.id,'tasks']);
  for(const t of pending()){
    const hrs=(t.due-Date.now())/3600000;
    if((prefs.hours&&hrs<=3)||(prefs.day&&hrs<=24))list.push([t.title,`${t.type} · ${left(t.due)}`,'task',t.id,'clock']);
  }
  if(prefs.warning) courses.forEach((c,id)=>{
    if(standing(c).status!=='Safe')list.push([c.name,`${percentage(c)}% · ${standing(c).advice}`,'course',id,'alert']);
  });
  modal('Notifications',`${list.map(([name,about,cmd,id,symbol])=>menuItem(cmd,id,symbol,name,about)).join('')||empty('No new reminders.')}
    <button data-go="settings" class="link wide">Reminder settings ${icon('arrow',16)}</button>`);
  read=true;
  $('.unread')?.classList.remove('unread');
}
function menuItem(cmd,id,symbol,title,detail=''){
  return `<button class="menu-item" data-cmd="${cmd}" data-id="${esc(id)}">${icon(symbol)}<span><strong>${esc(title)}</strong>${detail?`<small>${esc(detail)}</small>`:''}</span>${icon('next',16)}</button>`;
}
function search(query){
  const entries=[
    ...tasks.map(t=>['task',t.id,'tasks',t.title,`${t.course.name} · ${t.type} · ${state(t)}`]),
    ...courses.map((c,i)=>['course',i,c.icon,c.name,'Attendance · '+c.code]),
    ...Object.entries(pages).map(([key,name])=>['page',key,key,name,''])
  ];
  $('#results').innerHTML=entries.filter(row=>row.slice(3).join(' ').toLowerCase().includes(query.trim().toLowerCase())).map(row=>menuItem(...row)).join('')||empty('No matches found.');
}
let toastTimeout;
function notify(msg){
  $('#toast').textContent=msg;
  $('#toast').classList.add('show');
  clearTimeout(toastTimeout);
  toastTimeout=setTimeout(()=>$('#toast').classList.remove('show'),2300);
}
function render(){
  const views = {overview,tasks:tasksPage,attendance:attendancePage,calendar:calendarPage,settings:settingsPage,login:loginPage};
  document.body.classList.toggle('signed-out',view==='login');
  document.title = `UniTrack · ${pages[view]||'Sign in'}`;
  header();
  $('#screen').className='wrap '+view;
  $('#screen').innerHTML=views[view]();
}
function navigate(page){
  sheet.close();
  $('#toast').classList.remove('show');
  if(page==='login') { finish=0; seconds=duration*60; }
  if(page==='calendar') selected=today();
  filter='All';
  group='Pending';
  view=page;
  render();
  window.scrollTo(0,0);
}
function timerText(){
  return `${pad(Math.floor(seconds/60))}:${pad(seconds%60)}`;
}
function paintTimer(){
  if($('.focus')) $('.focus').innerHTML=focusPanel();
}
function resetTimer(){finish=0;seconds=duration*60;paintTimer();}
let previousMinute = start.getMinutes();
let displayedDay = dateId(start);
function tick(){
  const now=new Date();
  if(dateId(now)!==displayedDay){
    displayedDay=dateId(now);
    if(['tasks','overview','calendar'].includes(view))render();
  }
  if(now.getMinutes()!==previousMinute){
    previousMinute=now.getMinutes();
    const hands=document.querySelectorAll('.clock-hand');
    hands[0]?.setAttribute('transform',`rotate(${now.getHours()*30+now.getMinutes()/2} 0 117)`);
    hands[1]?.setAttribute('transform',`rotate(${now.getMinutes()*6} 0 117)`);
  }
  if(finish){
    seconds=Math.max(0,Math.ceil((finish-Date.now())/1000));
    if(!seconds){
      notify('Focus session complete.');
      resetTimer();
    }
    if($('#counter')) $('#counter').textContent=timerText();
  }
  let expired=false;
  document.querySelectorAll('[data-due]').forEach(el=>{
    const task=findTask(el.dataset.due);
    if(!task) return;
    if(task.due<=new Date()){
      if(sheet.open && sheet.contains(el)) taskDetails(task);
      expired=true;
    }else el.textContent=left(task.due);
  });
  if(expired) render();
}
const commands = {
  profile(){
    modal('Account',profile+menuItem('page','settings','settings','Settings','Reminders, attendance and display')+menuItem('page','login','logout','Log out'));
  },
  page:navigate,
  close:()=>sheet.close(),
  plan(){
    const n=dueToday().length;
    modal("Today’s plan",`<p>${fullDate(today())} · ${n} pending</p>${agenda(today())}
      <button class="link wide" data-go="calendar">Open calendar ${icon('arrow',17)}</button>`);
  },
  inbox:notifications,
  search(){
    modal('Search UniTrack','<input id="query" aria-label="Search" placeholder="Search tasks, subjects or pages…" type="search"><div id="results"></div>');
    search('');
    $('#query').focus();
  },
  async sync(){
    document.querySelectorAll('.updated').forEach(el=>el.classList.add('spinning'));
    const ok = await loadFromBackend();
    render();
    notify(ok?'Updated from backend at '+time(lastUpdate)
      :dataSource==='backend'?'Could not reach the backend — showing last loaded data.'
      :'Backend unreachable — showing demo data.');
  },
  filter(id){filter=id; $('#work').innerHTML=workList();},
  group(id){group=id;filter='All';render();},
  period(id){period=id;$('#activity').innerHTML=activity();},
  task:id=>{const t=findTask(id); if(t) taskDetails(t);},
  async 'submit-task'(id){
    const task=findTask(id);
    if(!task) return;
    if(state(task)==='Missed') return taskDetails(task);
    const target=!task.done;
    task.done=target;
    task.missed=false;
    sheet.close();
    render();
    if(dataSource!=='backend'){
      notify(target?'Marked as submitted in this demo.':'Submission undone.');
      return;
    }
    try{
      await api(`/work-items/${encodeURIComponent(task.id)}/status`,{method:'POST',
        body:JSON.stringify({status:target?'submitted':'pending'})});
      notify(target?'Marked as submitted.':'Submission undone.');
    }catch{
      task.done=!target;
      render();
      notify('Could not save to the backend — change undone.');
    }
  },
  course(id){
    const c=courses[id];
    modal(c.name,`<div class="detail">${courseIcon(c)}<div><strong>${percentage(c)}% attendance</strong>
      <small>${c.total-c.present} absent · ${c.total} total</small></div>${tag(standing(c).status)}</div>${calculator(+id)}`);
  },
  prev(){selected=new Date(selected.getFullYear(),selected.getMonth()-1,1);render();},
  next(){selected=new Date(selected.getFullYear(),selected.getMonth()+1,1);render();},
  today(){selected=today();render();},
  day(id){selected=new Date(id+'T00:00:00');render();},
  event(){
    modal('New event',`<form id="new-event"><label>Event title<input name="title" required maxlength="70" pattern=".*[^ ].*" placeholder="Study session"></label>
      <label>Date<input name="date" type="date" required value="${dateId(selected)}"></label>
      <label>Time<input name="time" type="time" required value="15:00"></label>
      <button class="primary wide">Add to calendar</button></form>`);
  },
  timer(){
    if(finish){seconds=Math.max(1,Math.ceil((finish-Date.now())/1000));finish=0;}
    else finish=Date.now()+seconds*1000;
    paintTimer();
  },
  reset:resetTimer,
  'focus-options'(){
    modal('Focus session',`<form id="focus-form">
      <label>Subject<select name="course">${courseOptions(focusCourse)}</select></label>
      <label>Duration in minutes<input type="number" name="duration" value="${duration}" min="1" max="90" required></label>
      <button class="primary wide">Set and reset timer</button></form>`);
  }
};
document.addEventListener('click',e=>{
  const button=e.target.closest('button');
  if(!button)return;
  const {cmd,id,go}=button.dataset;
  if(go) navigate(go);
  else if(cmd) commands[cmd](id);
});
sheet.addEventListener('click',e=>{
  if(e.target!==sheet)return;
  const r=sheet.getBoundingClientRect();
  if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom) sheet.close();
});
document.addEventListener('keydown',e=>{
  if(view!=='login'&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){
    e.preventDefault();
    commands.search();
  }
});
document.addEventListener('input',e=>{
  if(e.target.id==='query') search(e.target.value);
  const calc=e.target.closest('.calc');
  if(!calc)return;
  const p=calc.querySelector('.present'), t=calc.querySelector('.total');
  if(e.target.matches('select')){
    const c=courses[e.target.value];
    p.value=c.present;t.value=c.total;
  }
  calc.querySelector('output').innerHTML=result({present:p.valueAsNumber,total:t.valueAsNumber});
});
document.addEventListener('change',e=>{
  const key=e.target.dataset.toggle;
  if(!key)return;
  prefs[key]=e.target.checked;
  document.body.classList.toggle('still',!prefs.motion);
  if(key!=='motion') read=false;
  header();
  if(key!=='motion'&&dataSource==='backend'){
    const offsets=[...(prefs.day?[86400]:[]),...(prefs.hours?[10800]:[])];
    api('/settings',{method:'POST',body:JSON.stringify({
      reminder_offsets_seconds:offsets,
      attendance_warnings_enabled:prefs.warning,
      new_item_alerts_enabled:prefs.newTask})})
      .catch(()=>notify('Could not save reminder settings to the backend.'));
  }
});
document.addEventListener('submit',e=>{
  e.preventDefault();
  const data=new FormData(e.target);
  if(e.target.id==='limit-form'){
    const previous=limit;
    limit=clampLimit(e.target.querySelector('input').valueAsNumber);
    read=false;
    header();
    if(dataSource!=='backend'){
      notify('Attendance limit set to '+limit+'% in this demo.');
    }else{
      api('/settings',{method:'POST',body:JSON.stringify({attendance_threshold:limit/100})})
        .then(()=>notify('Attendance limit set to '+limit+'%.'))
        .catch(()=>{limit=previous;header();render();
          notify('Could not save the limit to the backend — kept '+previous+'%.');});
    }
  }
  if(e.target.id==='new-event'){
    const date=new Date(data.get('date')+'T'+data.get('time'));
    selected=daysAfter(date,0);
    events.push({name:data.get('title').trim(),date,detail:'Personal event'});
    sheet.close();
    render();
    notify('Event added to this session.');
  }
  if(e.target.id==='focus-form'){
    duration=Number(data.get('duration'));
    focusCourse=Number(data.get('course'));
    sheet.close();
    resetTimer();
  }
});
// ---- Backend connection (same-origin; demo data stays as fallback) ----
async function api(path,options={}){
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),4000);
  try{
    const response=await fetch(path,{...options,signal:controller.signal,
      headers:{'Content-Type':'application/json',...(options.headers||{})}});
    if(!response.ok) throw new Error('HTTP '+response.status);
    return await response.json();
  }finally{ clearTimeout(timer); }
}
const courseStyles=[
  ['database','db','violet'],['data structures','code','blue'],
  ['calculus','math','orange'],['software','layers','pink'],
  ['operating','cpu','green'],['artificial intelligence','cpu','violet'],
  ['math','math','orange'],['programming','code','blue']
];
const styleCycle=[['db','violet'],['code','blue'],['math','orange'],['layers','pink'],['cpu','green']];
function courseStyle(name){
  const key=String(name).toLowerCase();
  const known=courseStyles.find(([needle])=>key.includes(needle));
  if(known) return {icon:known[1],hue:known[2]};
  const hash=[...key].reduce((sum,ch)=>sum+ch.charCodeAt(0),0);
  const [iconName,hue]=styleCycle[hash%styleCycle.length];
  return {icon:iconName,hue};
}
async function loadFromBackend(){
  try{
    const [subjectsData,attendanceData,assignmentsData,settings]=await Promise.all([
      api('/subjects'),api('/attendance'),api('/assignments'),api('/settings')]);
    const attendanceBySubject=new Map(attendanceData.subjects.map(row=>[row.subject_id,row]));
    const mappedCourses=subjectsData.subjects.map(subject=>{
      const row=attendanceBySubject.get(subject.id);
      return {id:subject.id,name:subject.name,code:subject.code||'',
        ...courseStyle(subject.name),
        present:row?row.present_classes:0,total:row?row.total_classes:0};
    });
    const courseById=new Map(mappedCourses.map(c=>[c.id,c]));
    const mappedTasks=assignmentsData.items.map(item=>({
      id:item.id,
      course:courseById.get(item.subject_id)||
        {id:item.subject_id,name:item.subject_name,code:'',...courseStyle(item.subject_name),present:0,total:0},
      title:item.title,
      type:item.kind==='quiz'?'Quiz':'Assignment',
      due:new Date(item.deadline_utc),
      done:item.status==='submitted',
      missed:item.status==='missed',
      description:item.description||''
    })).filter(t=>!Number.isNaN(t.due.getTime()));
    courses=mappedCourses;
    tasks=mappedTasks;
    recomputeEnrolled();
    focusCourse=Math.min(focusCourse,Math.max(0,courses.length-1));
    limit=clampLimit(settings.attendance_threshold*100);
    const offsets=settings.reminder_offsets_seconds||[];
    prefs.day=offsets.includes(86400);
    prefs.hours=offsets.includes(10800);
    if(typeof settings.attendance_warnings_enabled==='boolean')
      prefs.warning=settings.attendance_warnings_enabled;
    if(typeof settings.new_item_alerts_enabled==='boolean')
      prefs.newTask=settings.new_item_alerts_enabled;
    dataSource='backend';
    lastUpdate=new Date();
    return true;
  }catch{
    return false;
  }
}
render();
setInterval(tick,1000);
loadFromBackend().then(ok=>{ if(ok) render(); });
