// Responsive student workspace. All figures are derived from the current account.
const sideIcons={overview:'home',tasks:'file',attendance:'tasks',chutti:'chutti',calendar:'calendar',portal:'portal',settings:'settings'};
const dockItems=[['overview','Home','home'],['tasks','Tasks','file'],['attendance','Attendance','tasks'],['chutti','Chutti','chutti'],['settings','Profile','user']];

function updateUnread(count){
  unreadCount=count;
  document.querySelectorAll('#header [data-cmd=inbox]').forEach(button=>button.classList.toggle('unread',count>0));
}

function header(){
  if(!currentUser||currentUser.must_change_password){
    $('#header').replaceChildren();
    $('#dock').replaceChildren();
    return;
  }
  const notification=control('inbox','Notifications','bell',unreadCount?'unread':'');
  const account=`<button class="account" data-cmd="profile" aria-label="Profile and settings">${avatar}
    <span><strong>${esc(currentUser.display_name||'Student')}</strong><small>${currentUser.role==='admin'?'Administrator':'Student'}</small></span></button>`;
  const mobileTitle=view==='chutti'?`<div><h1>Chutti Calculator</h1><p>Current ${pctLabel(enrolled)} · Required ${limit}%</p></div>
    ${control('allowance-help','How the calculator works','help')}`:
    ['attendance','tasks'].includes(view)?`<h1>Tasks & Attendance</h1>${notification}`:
    `<button class="brand" data-cmd="profile">${avatar}UniTrack</button>
      ${view==='overview'?control('sync','Refresh saved data','refresh','refresh-mobile updated'):notification}`;
  $('#header').innerHTML=`<div class="desktop-bar">
    <button class="brand" data-go="overview">${brand}</button>
    <div class="universal-search">${icon('search',18)}
      <input id="global-search" aria-label="Search UniTrack" autocomplete="off" type="search" placeholder="Search assignments, attendance, chutti tracker…" aria-controls="search-matches" aria-expanded="false">
      <div id="search-matches" hidden></div>
    </div><div class="actions">${notification}${account}</div></div>
    <nav class="sidebar" aria-label="Main">${Object.entries(pages).map(([key,name])=>
      `<button data-go="${key}" ${view===key?'aria-current="page"':''}>${icon(sideIcons[key],19)}${esc(name)}</button>`).join('')}</nav>
    <div class="mobile-bar ${view}">${mobileTitle}</div>`;
  $('#dock').innerHTML=dockItems.map(([key,name,symbol])=>
    `<button data-go="${key}" ${view===key?'aria-current="page"':''}>${icon(symbol,22)}${name}</button>`).join('');
}

function showMatches(input){
  const list=$('#search-matches');
  if(!list)return;
  list.hidden=!input;
  $('#global-search').setAttribute('aria-expanded',String(Boolean(input)));
  if(input)search(input.value,list);
}
document.addEventListener('input',e=>{if(e.target.id==='global-search')showMatches(e.target);});
document.addEventListener('focusin',e=>{
  if(e.target.id==='global-search')showMatches(e.target);
  else if(!e.target.closest('.universal-search'))showMatches(null);
});
document.addEventListener('click',e=>{if(e.target.id!=='global-search')showMatches(null);});
document.addEventListener('keydown',e=>{
  if(!e.target.closest('.universal-search'))return;
  if(e.key==='Escape'){showMatches(null);$('#global-search').blur();}
  if(e.target.id==='global-search'&&['Enter','ArrowDown'].includes(e.key)){
    e.preventDefault();
    const first=$('#search-matches button');
    if(e.key==='Enter')first?.click();else first?.focus();
  }
});

function trackerTabs(){
  const active=view==='attendance'?'attendance':filter==='Quiz'?'quiz':'tasks';
  return `<div class="tracker-tabs" aria-label="Tasks and attendance">${[['tasks','All Tasks'],['quiz','Quizzes'],['attendance','Attendance']].map(([key,label])=>
    `<button data-cmd="track" data-id="${key}" aria-pressed="${key===active}">${label}</button>`).join('')}</div>`;
}
function updateTrackerTabs(){
  const tabs=$('.tracker-tabs');
  if(tabs)tabs.outerHTML=trackerTabs();
}

function elapsedSync(stamp){
  const minutes=Math.max(0,Math.floor((Date.now()-Date.parse(stamp))/60000));
  if(minutes<1)return 'just now';
  if(minutes<60)return minutes+'m ago';
  if(minutes<1440)return Math.floor(minutes/60)+'h ago';
  return relative(new Date(stamp));
}
function lastPortalTime(){
  return Object.values(enrollment.imported_at||{}).filter(Boolean).sort((a,b)=>Date.parse(b)-Date.parse(a))[0];
}
function syncText(stamp=lastPortalTime()){
  return stamp?`Portal Synced · <span data-sync-at="${esc(stamp)}">${elapsedSync(stamp)}</span>`:
    enrollment.confirmed?'Portal connected':'Connect University Portal';
}
function portalStatus(){
  const connected=Object.values(superiorPortals).filter(p=>importedPortal(p.url));
  const stamp=lastPortalTime();
  const status=connected.length===2?'LMS and ERP connected':connected.length?connected[0].label+' connected':
    enrollment.confirmed?'University portal connected':'Connect a university portal';
  return `<button class="surface sync-card" data-go="portal">
    <h2>ERP &amp; LMS Portal Sync</h2>
    <span class="sync-detail"><span class="${enrollment.confirmed?'check-circle':'link-circle'}">${icon(enrollment.confirmed?'check':'link',14)}</span>
    <span>${status}<small>${stamp?'Last synced '+relative(new Date(stamp)).toLowerCase()+', '+calendarTime(new Date(stamp)):'Review your portal records'}</small></span>
    ${icon('next',17)}</span></button>`;
}

function superiorPairReady(){
  return importedPortal(superiorPortals.lms.url) && importedPortal(superiorPortals.erp.url);
}

function requiresSuperiorPair(){
  // Only the known Superior LMS/ERP pairing is gated. Other universities may
  // legitimately use one portal and keep the existing single-portal flow.
  return enrollment.university==='superior-university-pk' && !superiorPairReady();
}

function portalPairGate(){
  const lms=importedPortal(superiorPortals.lms.url);
  const erp=importedPortal(superiorPortals.erp.url);
  const next=erp?'lms':'erp';
  const label=next.toUpperCase();
  return `<section class="portal-pair-gate card" role="status" aria-labelledby="portal-pair-gate-title">
    <div class="portal-pair-lock">${icon('link',25)}</div>
    <div class="portal-pair-gate-copy">
      <p class="eyebrow">Superior University · two portals required</p>
      <h1 id="portal-pair-gate-title">Connect LMS and ERP to unlock your dashboard</h1>
      <p>UniTrack keeps assignments from LMS and attendance from ERP together for the same student. Dashboard output stays hidden until both sources are confirmed.</p>
      <div class="portal-pair-progress" aria-label="Portal connection progress">
        <span class="${lms?'done':''}">${icon(lms?'check':'tasks',15)} LMS · ${lms?'Connected':'Missing'}</span>
        <span class="${erp?'done':''}">${icon(erp?'check':'attendance',15)} ERP · ${erp?'Connected':'Missing'}</span>
      </div>
      <button class="primary" data-cmd="add-second-portal">${icon('link',17)} Connect ${label} now</button>
      <small>Your first portal remains connected. Each portal has its own login and review.</small>
    </div>
  </section>`;
}

function dial(value,content,style=''){
  // Rotate a circular gradient; the cap and the sweep use the same exact value.
  const amount=Math.max(0,Math.min(100,value||0));
  return `<div class="dial ${style}" style="--amount:${amount}"><span class="dial-paint" aria-hidden="true"></span>
    ${amount?'<i aria-hidden="true"></i>':''}<div>${content}</div></div>`;
}
function statusBadge(course,labels={}){
  const status=standing(course).status;
  return `<span class="flag ${statusClass(status)}">${labels[status]||status}</span>`;
}
function overallStatus(){
  // A safe aggregate must not hide a subject that is below the minimum.
  return courses.some(c=>standing(c).status==='Short')?'Short':standing(enrolled).status;
}
function overallStatusBadge(labels={}){
  const status=overallStatus();
  return `<span class="flag ${statusClass(status)}">${labels[status]||(status==='Short'?'At risk':status)}</span>`;
}
function allowanceTotal(){
  return courses.reduce((sum,c)=>sum+standing(c).number,0);
}
function bufferBadge(){
  return overallStatusBadge();
}
const lectures=n=>n===1?'Lecture':'Lectures';
const classWord=n=>n===1?'Class':'Classes';
function allowanceLabel(n){
  return enrolled.total?`${n} ${classWord(n)} Left`:'No classes yet';
}
function headingSummary(){
  if(!enrolled.total)return `Add attendance to track your ${limit}% goal.`;
  const short=courses.filter(c=>standing(c).status==='Short');
  if(short.length)return `${short.length} ${short.length===1?'subject is':'subjects are'} below your ${limit}% attendance goal.`;
  return `You're on track to meet your ${limit}% attendance goal.`;
}
function dashboardHeading(){
  return `<div class="dashboard-heading"><div><h1>Welcome back, ${esc(firstName())}! ${icon('bolt',24)}</h1><p>${headingSummary()}</p></div>
    <button class="sync-link" data-go="portal">${icon('refresh',17)}<span>${syncText()}</span></button></div>`;
}
function desktopHighlights(due,safe){
  return `<section class="highlights" aria-label="Overview">
    <button class="surface highlight" data-go="attendance"><div><h3>Overall Attendance</h3>
      <strong>${pctLabel(enrolled)}</strong><small>${enrolled.total?enrolled.present+' of '+enrolled.total+' classes attended':'No attendance recorded'}</small></div>
      ${dial(percentage(enrolled),'','mini')}</button>
    <button class="surface highlight" data-go="tasks"><div><h3>Upcoming Deadlines</h3><strong>${due.length} Due</strong>
      <div class="task-pills">${due.slice(0,3).map(t=>`<span>${esc(t.title)}</span>`).join('')||'<small>No pending tasks</small>'}</div></div></button>
    <button class="surface highlight" data-go="chutti"><div><h3>Chutti Buffer</h3><strong>${allowanceLabel(safe)}</strong>
      <small>Across recorded subjects</small></div>${bufferBadge()}</button>
  </section>`;
}
function mobileHighlights(due,safe){
  return `<section class="phone-summary" aria-label="Overview">
    <button class="dial-link" data-go="attendance" aria-label="Overall attendance ${pctLabel(enrolled)}">
      ${dial(percentage(enrolled),`<strong>${pctLabel(enrolled)}</strong>${overallStatusBadge({Safe:'On track',Unknown:'No classes'})}`)}
    </button>
    <div class="quick-stats">
      <button class="surface" data-go="tasks"><h3>Tasks ${icon('list',19)}</h3><strong>${due.length} Due</strong><small>Assignments &amp; quizzes</small></button>
      <button class="surface" data-go="chutti"><h3>Chutti ${icon('bolt',18)}</h3><strong>${enrolled.total?safe+' Safe':'—'}</strong><small>Classes left</small></button>
      <button class="surface" data-go="calendar"><h3>Calendar ${icon('calendar',17)}</h3><strong>${dueToday().length} Due</strong><small>Today’s plan</small></button>
      <button class="surface" data-cmd="metric" data-id="missed"><h3>Missed ${icon('clock',17)}</h3><strong>${tasks.filter(t=>state(t)==='Missed').length}</strong><small>Past deadlines</small></button>
    </div>
    <button class="surface signature" data-go="${enrolled.total?'chutti':'portal'}"><div><h2>Signature Chutti Widget</h2>
      <p>${enrolled.total?`${safe} ${classWord(safe)} Can Be Safely Missed`:'Add attendance to see your buffer'}</p>
      <small>${syncText()}</small></div>${bufferBadge()}</button>
  </section>`;
}
function deadlinePanel(due){
  return `<section class="surface deadline-panel"><button class="panel-link" data-go="tasks">
    <h2 class="desktop-only">Upcoming Deadlines &amp; Quizzes</h2><h2 class="phone-only">Upcoming Tasks</h2></button>
    ${due.slice(0,3).map(t=>`<button class="deadline-line" data-cmd="task" data-id="${esc(t.id)}">
      ${icon(t.type==='Quiz'?'tasks':'file',18)}<span>${esc(t.title)}</span>
      ${relative(t.due)==='Today'?`<small data-due="${esc(t.id)}">${left(t.due)}</small>`:`<small>${relative(t.due)}</small>`}</button>`).join('')||
      `<p class="quiet">No upcoming deadlines.</p><button class="link" data-cmd="manual">${icon('plus',16)} Add manually</button>`}
  </section>`;
}

// The portals supply running attendance totals, not a per-day attendance log.
// Plot scheduled work on a relative scale, with the recorded attendance as a guide.
function weekData(day=calendarToday()){
  const monday=daysAfter(day,-((day.getDay()+6)%7));
  const days=Array.from({length:7},(_,i)=>({date:daysAfter(monday,i),tasks:0,events:0}));
  const index=new Map(days.map(d=>[dateId(d.date),d]));
  for(const t of tasks){const d=index.get(karachiStamp(t.due).slice(0,10));if(d)d.tasks++;}
  for(const e of events){const d=index.get(karachiStamp(e.date).slice(0,10));if(d)d.events++;}
  const peak=Math.max(1,...days.map(d=>d.tasks+d.events));
  return days.map(d=>({...d,load:100*(d.tasks+d.events)/peak}));
}
function weeklyChart(){
  const days=weekData();
  const values=days.map(d=>100-d.load);
  // Each cubic stays between its two endpoints, even at 0% and 100%.
  const curve=values.reduce((path,y,i)=>i?
    path+` C${i*100-60} ${values[i-1]} ${i*100-40} ${y} ${i*100} ${y}`:`M0 ${y}`,'');
  return `<section class="surface weekly"><div class="section-head"><h2>Weekly Attendance &amp; Study Velocity</h2>
      ${control('chart-help','How to read the weekly chart','info')}</div>
    <div class="plot"><div class="axis">${[100,75,50,25,0].map(n=>`<small>${n}</small>`).join('')}</div>
      <div class="plot-area">
      <svg viewBox="0 0 600 100" preserveAspectRatio="none" aria-hidden="true">
        <defs><linearGradient id="lineInk"><stop stop-color="#4767ff"/><stop offset="1" stop-color="#a185ff"/></linearGradient>
          <linearGradient id="wash" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#987cff" stop-opacity=".33"/><stop offset="1" stop-color="#5776ff" stop-opacity=".025"/></linearGradient></defs>
        <path d="${curve} V100 H0 Z" fill="url(#wash)"/>
        ${enrolled.total?`<path d="M0 ${100-percentage(enrolled)}h600" class="att-guide" vector-effect="non-scaling-stroke"/>`:''}
        <path d="${curve}" fill="none" stroke="url(#lineInk)" stroke-width="2.6" vector-effect="non-scaling-stroke"/>
        <circle class="graph-beacon" r="3.5" fill="#fff" stroke="#536cf0" stroke-width="2" aria-hidden="true">
          <animateMotion dur="5.5s" repeatCount="indefinite" path="${curve}"/>
        </circle>
      </svg>
      ${days.map((d,i)=>`<button style="--x:${i*100/6}%;--point:${values[i]/100}" data-cmd="chart-day" data-id="${dateId(d.date)}"
        aria-label="${fullDate(d.date)}, ${d.tasks} tasks and ${d.events} events"><i></i>
        <span>${['Mon','Tue','Wed','Thu','Fri','Sat','Sun'][i]}</span><b>${d.tasks} tasks · ${d.events} events</b></button>`).join('')}
      </div></div></section>`;
}

// The simulator previews one subject at a time. It never changes a saved record.
let simulationCourse='',absences=1;
function resetSimulation(){simulationCourse='';absences=1;}
function selectedSubject(){
  return courses.find(c=>c.id===simulationCourse&&c.total)||courses.find(c=>c.total);
}
function scenario(course,misses){
  const projected={present:course.present,total:course.total+misses};
  return {...standing(projected),percentage:percentage(projected)};
}
function subjectBars(compact){
  const total=allowanceTotal(),selected=selectedSubject();
  const visible=compact?courses:courses.filter(c=>c.total);
  return `<div class="allowance-bars ${compact?'compact':''}">${visible.map((c)=>{
    const i=courses.indexOf(c);
    const stat=standing(c), width=total?100*stat.number/total:0;
    return `<button ${c.total?`data-cmd="simulate-subject" data-id="${i}" aria-pressed="${selected===c}"`:''} ${c.total?'':`disabled aria-label="${esc(c.name)} has no recorded attendance"`} title="${esc(c.name)}">
      <span class="bar-copy"><span>${esc(c.name)}</span>
      ${compact?`<small class="${stat.number?'':statusClass(stat.status)}">${stat.number} left${stat.number?'':' · '+stat.status.toLowerCase()}</small>`:
        `${statusBadge(c)}<strong>${stat.number}</strong>`}</span>
      <span class="allowance-track"><i style="width:${width}%"></i></span></button>`;
  }).join('')||`<p class="quiet">Record classes to see your subject allowances.</p>`}</div>`;
}
function simulator(compact){
  const c=selectedSubject();
  return `<div class="simulator ${compact?'compact':'surface'}">
    <label for="absences">${compact?'Simulate Next Absence':'Absence Simulator'}</label>
    ${c?`<output id="absence-count" for="absences"><span>${esc(c.name)}</span><b>+${absences}</b></output>`:''}
    <div class="range-row">
      <input type="range" min="0" max="${Math.max(5,absences,c?Math.min(50,standing(c).number+3):5)}" value="${absences}" id="absences" ${c?'':'disabled'}>
      ${compact?'':`<button data-cmd="fewer" aria-label="One fewer absence">${icon('minus',16)}</button><button data-cmd="more" aria-label="One more absence">${icon('plus',16)}</button>`}
    </div>
    ${compact?`<button class="primary" data-cmd="recovery">${c?'Calculate Recovery':'Add attendance'}</button>`:''}
  </div>`;
}
function recoveryText(){
  const c=selectedSubject();
  if(!c)return '<p>No recorded classes yet.</p>';
  const s=scenario(c,absences);
  const advice=s.needed?`Attend ${s.needed} consecutive ${s.needed===1?'class':'classes'} in ${esc(c.name)} to reach ${limit}%.`:
    s.number?`You could miss ${s.number} more ${classWord(s.number).toLowerCase()} in ${esc(c.name)} and stay at or above ${limit}%.`:
    `Attend your next class in ${esc(c.name)} to stay at or above ${limit}%.`;
  return `<p>${advice}</p><small>${s.percentage}% projected after ${absences} ${absences===1?'absence':'absences'}.</small>`;
}
function setAbsences(value){
  const range=$('#absences');
  if(!range)return;
  absences=Math.max(0,Math.min(Number(range.max),value));
  range.value=absences;
  range.style.setProperty('--position',100*absences/Number(range.max)+'%');
  const label=$('#absence-count b'),c=selectedSubject();
  if(label&&c)label.textContent='+'+absences;
  range.setAttribute('aria-valuetext',c?`${absences} ${absences===1?'absence':'absences'} in ${c.name}`:'No recorded classes');
  if($('.recovery-text'))$('.recovery-text').innerHTML=recoveryText();
  if($('[data-cmd=fewer]')){
    $('[data-cmd=fewer]').disabled=!c||absences===0;
    $('[data-cmd=more]').disabled=!c||absences===Number(range.max);
  }
}
function calculatorPanel(safe){
  return `<section class="surface calculator-panel">
    <div class="section-head"><h2><button data-go="chutti">Chutti Calculator</button></h2>
      <small>${bufferBadge()} <b>· ${pctLabel(enrolled)}</b> (Threshold: ${limit}%)</small></div>
    <h3>${enrolled.total?`Classes You Can Safely Miss: ${safe} ${lectures(safe)}`:'No attendance recorded yet'}</h3>
    ${subjectBars(true)}${simulator(true)}</section>`;
}
function chuttiPage(){
  const safe=allowanceTotal();
  return `<div class="desktop-only">${pageTitle('Chutti Calculator',`Current ${pctLabel(enrolled)} · Required ${limit}%`,control('allowance-help','How the calculator works','help'))}</div>
    <div class="chutti-layout">
      <section class="chutti-body">
        ${dial(percentage(enrolled),`<strong>${enrolled.total?safe:'—'}</strong><b>${enrolled.total?classWord(safe):'No classes'}<br>${enrolled.total?'Safe to Miss':'recorded'}</b>`,'chutti-dial')}
        ${subjectBars(false)}
        ${!enrolled.total?'<button class="link" data-cmd="manual">Add manually</button>':''}
      </section>
      <aside>${simulator(false)}
        <section class="surface recovery"><h2>Attendance Recovery</h2><div class="recovery-text" aria-live="polite">${recoveryText()}</div>
          ${selectedSubject()?'':'<button class="link" data-go="portal">Connect University Portal</button>'}</section>
        <section class="surface custom-calc">${calculator(Math.max(0,courses.indexOf(selectedSubject())))}</section>
      </aside>
    </div>`;
}
function subjectSafety(c,i){
  const status=standing(c);
  const tone=c.total?percentage(c)<limit-10?'risk':statusClass(status.status):'unknown';
  return `<button class="surface safety-row" data-cmd="course" data-id="${i}">
    <div><h3>${esc(c.name)}</h3><p>${c.total?`${c.present} of ${c.total} classes attended`:'No classes recorded'}</p>
      <div class="safety-labels">${statusBadge(c)}${c.total?`<small>${status.advice}</small>`:''}</div></div>
    ${dial(percentage(c),`<b>${pctLabel(c)}</b>`,'subject-dial '+tone)}
  </button>`;
}
function trackerPage(){
  // Show ERP records first, while keeping the original indexes for course details.
  const rows=courses.map((c,i)=>({c,i})).sort((a,b)=>Number(!!b.c.total)-Number(!!a.c.total))
    .map(({c,i})=>subjectSafety(c,i));
  return `${trackerTabs()}<div class="desktop-only">${pageTitle('Attendance Tracker',`Your minimum is ${limit}% in each subject.`,studyActions())}</div>
    <div class="tracker-grid"><section class="course-list"><h2>Subject Attendance</h2>
      ${rows.join('')||'<div class="surface no-rows">Add a subject to track attendance.</div>'}
      ${portalStatus()}
      <div class="phone-only">${studyActions()}</div>
    </section><aside>
      <div class="surface overall-panel"><h2>Overall Attendance</h2>
      ${dial(percentage(enrolled),`<strong>${pctLabel(enrolled)}</strong>${overallStatusBadge()}`)}
      <p>${enrolled.present} present · ${enrolled.total-enrolled.present} absent · ${enrolled.total} total</p>
      <button data-go="chutti" class="primary wide">Chutti Calculator ${icon('arrow',16)}</button></div>
      <div class="desktop-only">${portalStatus()}</div>
    </aside></div>`;
}
function safetyPanel(){
  return `<section class="surface safety-panel"><h2>Attendance Safety Indicators</h2>
    ${courses.map((c,i)=>`<button class="safety-line" data-cmd="course" data-id="${i}">
      <span>${esc(c.name)}</span><b>${pctLabel(c)}</b>${statusBadge(c)}</button>`).join('')||
      '<p class="quiet">Add attendance or import your ERP records.</p>'}
    <button class="link" data-go="attendance">Attendance Tracker ${icon('arrow',16)}</button>
    </section>`;
}
function syncPanel(){
  return `<section class="surface sync-panel"><h2>ERP Portal Sync Status</h2>
    ${Object.values(superiorPortals).map(p=>{
      const origin=portalOrigin(p.url),stamp=enrollment.imported_at?.[origin];
      return `<button class="sync-line" data-go="portal">${icon(p.symbol,17)}<span>${p.label} · ${p.detail}</span>
        <small${stamp?` data-sync-at="${esc(stamp)}"`:''}>${stamp?elapsedSync(stamp):origin?'Imported':'Connect'}</small>${icon('next',15)}</button>`;
    }).join('')}
    ${refresh()}</section>`;
}
function overview(){
  const due=pending(),safe=allowanceTotal();
  return `${dashboardHeading()}${desktopHighlights(due,safe)}${mobileHighlights(due,safe)}
    <div class="board">
      ${calculatorPanel(safe)}
      ${weeklyChart()}
      ${deadlinePanel(due)}
      ${safetyPanel()}
      ${syncPanel()}
      ${portalStatus()}
      <div class="surface shortcuts"><h2>Quick Actions</h2>
        <button data-cmd="plan">${icon('calendar',18)} Today’s plan</button>
        <button data-cmd="manual">${icon('plus',18)} Add manually</button>
        <button data-cmd="metric" data-id="today">${icon('clock',18)} Due today · ${dueToday().length}</button>
        <button data-cmd="metric" data-id="week">${icon('tasks',18)} Later this week · ${windowTasks('week').length}</button>
        <button data-cmd="metric" data-id="missed">${icon('alert',18)} Missed · ${tasks.filter(t=>state(t)==='Missed').length}</button>
        <button data-cmd="search">${icon('search',18)} Search</button>
      </div>
      <section class="surface focus">${focusPanel()}</section>
    </div>`;
}
const workspaceCommands={
  track(id){navigate(id==='attendance'?'attendance':'tasks',id);},
  'allowance-help'(){
    modal('How Chutti works',`<p>The total adds the remaining absences for each subject at your ${limit}% minimum. Each allowance belongs to that subject and cannot be transferred.</p>
      <p class="note">Select a subject, then adjust the simulator to see how many classes you would need to attend. The preview leaves your records unchanged.</p>
      <button class="link wide" data-go="settings">Change attendance target</button>`);
  },
  'chart-help'(){
    modal('Weekly Attendance & Study Velocity',`<p>The blue line shows scheduled work for this week in Pakistan time. Each deadline and calendar event counts once. The busiest day is 100%.</p>
      <p class="note">${enrolled.total?`The dashed line shows your current attendance of ${pctLabel(enrolled)}. The portal supplies totals only.`:'Add attendance records to see your current percentage.'}</p>
      <button class="link wide" data-go="calendar">Open calendar</button>`);
  },
  'chart-day'(id){navigate('calendar',id);},
  'simulate-subject'(id){
    if(!courses[id]?.total)return;
    simulationCourse=courses[id].id;
    absences=1;
    document.querySelectorAll('[data-cmd=simulate-subject]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.id===id));
    $('.simulator').outerHTML=simulator(view==='overview');
    setAbsences(1);
    if($('.custom-calc'))$('.custom-calc').innerHTML=calculator(Number(id));
  },
  more(){setAbsences(absences+1);},
  fewer(){setAbsences(absences-1);},
  recovery(){
    if(!selectedSubject())return manualMenu();
    modal('Attendance Recovery',`<div class="note">${recoveryText()}</div><button class="link wide" data-go="chutti">Open Chutti Calculator ${icon('arrow',16)}</button>`);
  }
};
