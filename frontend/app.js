
// ---- Live motion (existing style, reduced-motion respected) ----
(() => {
  const style = document.createElement('style');
  style.textContent = `
    button{transition:transform .16s ease,background-color .16s ease,color .16s ease,box-shadow .16s ease}
    button:active{transform:scale(.97)}
    .card{transition:transform .22s ease,box-shadow .22s ease}
    @media(hover:hover){.card:hover{transform:translateY(-2px);box-shadow:0 14px 34px #123e3614}
      .task-row:hover,.menu-item:hover,.summary-line:hover{transform:translateX(3px)}}
    .task-row,.menu-item,.summary-line,.course-row{transition:transform .18s ease,background-color .18s ease}
    #screen>*{animation:ut-enter .3s ease both}
    #screen>.grid>*,#screen>.two-cols>*{animation:ut-enter .34s ease both}
    #screen>.grid>*:nth-child(2),#screen>.two-cols>*:nth-child(2){animation-delay:.05s}
    #screen>.grid>*:nth-child(3){animation-delay:.1s}
    #screen>.grid>*:nth-child(4){animation-delay:.15s}
    #screen>.grid>*:nth-child(5){animation-delay:.2s}
    @keyframes ut-enter{from{opacity:0;transform:translateY(9px)}to{opacity:1;transform:none}}
    .login.card{animation:ut-enter .38s ease both}
    .login form label,.login .primary{animation:ut-enter .34s ease both}
    .login form label:nth-of-type(2){animation-delay:.06s}
    .login form label:nth-of-type(3){animation-delay:.12s}
    input:not([type=checkbox]),select{transition:border-color .16s ease,box-shadow .16s ease}
    input:not([type=checkbox]):focus,select:focus{outline:none;border-color:var(--green,#079478);box-shadow:0 0 0 3px #07947826}
    .primary[disabled]{opacity:.65;pointer-events:none}
    .primary.loading:after{content:'';width:15px;height:15px;border-radius:50%;flex:none;
      border:2px solid #ffffff55;border-top-color:#fff;animation:ut-spin .7s linear infinite}
    @keyframes ut-spin{to{transform:rotate(1turn)}}
    .track i{transition:width .6s ease}
    .ring .sweep{transition:stroke-dasharray .7s ease}
    .bars i{transition:height .5s ease}
    #toast{transition:opacity .25s ease,transform .25s ease}
    dialog[open]{animation:ut-enter .22s ease both}
    .auth-error{color:#b83b33;font-weight:620;min-height:20px}
    @media(prefers-reduced-motion:reduce){
      *,*:before,*:after{animation:none!important;transition:none!important}
    }
    body.still *,body.still *:before,body.still *:after{animation:none!important;transition:none!important}
  `;
  document.head.append(style);
})();
const $ = selector => document.querySelector(selector);
const paths = {
  home:'<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>',
  portal:'<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',
  chutti:'<path d="M6 3v3m12-3v3M3 10h18"/><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M8 14h1m3 0h1m3 0h.3M8 17h1m3 0h1"/>',
  help:'<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 4 2c-1 .7-1.5 1-1.5 2.5M12 17h.01"/>',
  minus:'<path d="M5 12h14"/>',
  list:'<path d="M8 6h13M8 12h13M8 18h13M3 6h.2M3 12h.2M3 18h.2"/>',
  file:'<path d="M13 2H5a1 1 0 0 0-1 1v18a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1V9zM13 2v7h7M8 13h8m-8 4h5"/>',
  bolt:'<path fill="#ffa419" stroke="none" d="M15 1 3 14h8l-2 9L22 9h-9z"/>',
  user:'<circle cx="12" cy="7" r="4"/><path d="M4 21v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2"/>',
  mail:'<rect x="2" y="4" width="20" height="16" rx="3"/><path d="m3 6 9 7 9-7"/>',
  lock:'<rect x="4" y="10" width="16" height="12" rx="3"/><path d="M7 10V7a5 5 0 0 1 10 0v3m-5 5v2"/>',
  eye:'<path d="M2 12q10-16 20 0-10 16-20 0Z"/><circle cx="12" cy="12" r="3"/>',
  hidden:'<path d="m3 3 18 18M2 12q2-4 5-5m4-3q6-1 11 8l-2 3M2 12q6 10 14 7"/>',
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
  info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.4"/>',
  sun:'<circle cx="12" cy="12" r="4.5"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3M4.5 4.5l2 2m11 11 2 2m0-15-2 2m-11 11-2 2"/>',
  moon:'<path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z"/>',
  link:'<path d="M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1.7 1.7M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>'
};
const icon = (name,size=20) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none"
  stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]}</svg>`;
const esc = text => String(text).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const fmt = (date,options) => date.toLocaleDateString('en-US',options);
const fullDate = date => fmt(date,{weekday:'long',month:'long',day:'numeric',year:'numeric'});
const shortDate = date => fmt(date,{month:'short',day:'numeric'});
const pad = value => String(value).padStart(2,'0');
const dateId = d => `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
const daysAfter = (date,n) => new Date(date.getFullYear(),date.getMonth(),date.getDate()+n);
const today = () => daysAfter(new Date(),0);
const localDay = date => new Date(karachiStamp(date).slice(0,10)+'T00:00:00');
function relative(date){
  const day=localDay(date), now=calendarToday();
  return +day===+now?'Today':+day===+daysAfter(now,1)?'Tomorrow':shortDate(day);
}
const start = new Date();
let lastUpdate = null;
let courses = [];
let enrolled = {present:0,total:0};
const recomputeEnrolled = () => { enrolled = courses.reduce((sum,c)=>({present:sum.present+c.present,total:sum.total+c.total}),{present:0,total:0}); };
recomputeEnrolled();
const percentage = ({present,total}) => total ? +(present/total*100).toFixed(1) : 0;
const pctLabel = c => c.total ? `${percentage(c)}%` : '—';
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
const statusClass = status => status.toLowerCase();
let tasks = [];
const state = t => t.done?'Submitted':t.missed||t.due < new Date()?'Missed':'Pending';
const findTask = id => tasks.find(t=>String(t.id)===String(id));
const pending = () => tasks.filter(t=>state(t)==='Pending').sort((a,b)=>a.due-b.due);
function windowTasks(range,now=new Date()){
  const day=localDay(now), sunday=daysAfter(day,(7-day.getDay())%7);
  return pending().filter(task=>{
    const due=localDay(task.due);
    return range==='today'?+due===+day:due>day&&due<=sunday;
  });
}
const dueToday = () => windowTasks('today');
function left(date) {
  const minutes = Math.max(1,Math.ceil((date-Date.now())/60000));
  if(minutes>=1440) return `${Math.floor(minutes/1440)}d ${Math.floor(minutes/60)%24}h left`;
  if(minutes<60){const secs=Math.max(0,Math.ceil((date-Date.now())/1000));return `${Math.floor(secs/60)}m ${pad(secs%60)}s left`;}
  return `${Math.floor(minutes/60)}h ${minutes%60}m left`;
}
const pages = {overview:'Dashboard',tasks:'LMS Assignments',attendance:'Attendance Tracker',chutti:'Chutti Calculator',calendar:'Calendar & Events',portal:'Portal Connection',settings:'Settings'};
const prefs = {day:true,hours:true,newTask:true,warning:true,motion:true,currentOnly:true};
let view='signup', filter='All', group='Pending', selected=today(), unreadCount=0;
let taskWindow='', taskCourse='';
let authToken = sessionStorage.getItem('unitrack-token') || '';
let currentUser = null;
let authError = '';
let demoLogin = null;
let enrollment = {};
let adminData = null;
const adminSearch = {q:'',role:'',status:'',sort:'newest',limit:10,offset:0,total:0};
let adminSearchTimer = null;
let portalReview = null;
let portalError = '';
let portalBusy = false;
let portalStep = 0;
let portalErrorCode = '';
let portalForm = {uni_name:'',portal_url:''};
let portalMode = 'paired';
let activePortal='';
let portalPairOffer=false;
let portalPairing=false;
let portalEdit='';
// Set only when the user chooses the review-page shortcut.  The current
// preview is still confirmed first; this flag merely continues to the
// independent second-portal form after a successful import.
let continueToSecondPortal=false;
const superiorPortals = {
  lms:{label:'LMS',detail:'Assignments & quizzes',symbol:'tasks',url:'https://lms.superior.edu.pk/local/mycustomlogin/index.php'},
  erp:{label:'ERP',detail:'Attendance',symbol:'attendance',url:'https://erp.superior.edu.pk/web/login'}
};
function portalOrigin(url){
  return (enrollment.origins||[]).find(origin=>new URL(origin).origin===new URL(url).origin);
}
const importedPortal=url=>Boolean(portalOrigin(url));
function portalChoices(selected){
  if(enrollment.university && enrollment.university!=='superior-university-pk') return '';
  const options={...superiorPortals,custom:{label:'Other',detail:'Enter a portal link',symbol:'link'}};
  return `<aside class="portal-options">
    <div class="portal-heading">${icon('cap',24)} Superior University</div>
    <div class="portal-buttons">${Object.entries(options).map(([id,p])=>{
      const origin=p.url&&portalOrigin(p.url), stamp=enrollment.imported_at?.[origin];
      const status=origin?`Imported${stamp?' · '+relative(new Date(stamp))+' '+calendarTime(new Date(stamp)):''}`:p.detail;
      return `<button data-cmd="choose-portal" data-id="${id}" aria-pressed="${p===selected||(!selected&&!p.url)}" ${portalBusy?'disabled':''}>
        <span class="portal-symbol">${icon(p.symbol,22)}</span>
        <span><strong>${p.label} ${origin?icon('check',16):''}</strong><small>${esc(status)}</small></span>${icon('next',16)}</button>`;
    }).join('')}</div>
    <p>Review LMS tasks and ERP attendance separately. Both appear on one dashboard.</p>
    <small>Live imports are unverified. Use only accounts you own and have permission to import on this device.</small>
  </aside>`;
}
function portalCredentialField(portalId,label,name,type,placeholder){
  const inputId=`field-${portalId}-${name}`;
  return `<div class="form-field"><label for="${inputId}">${label}</label>
    <div class="field-box">${icon(type==='password'?'lock':'user',18)}
      <input id="${inputId}" name="${name}" type="${type}" required
        autocomplete="off" spellcheck="false" placeholder="${placeholder}">
      ${type==='password'?`<button type="button" class="square" data-cmd="reveal" data-id="${inputId}" aria-label="Show password">${icon('eye',18)}</button>`:''}
    </div></div>`;
}
function portalPairConfirmHtml(){
  const origins=(enrollment.origins||[]).slice(0,2);
  return `<div class="portal-pair-confirm" role="group" aria-labelledby="portal-pair-title">
    <strong id="portal-pair-title">Confirm the linked university</strong>
    <ul>${origins.map(origin=>`<li>${esc(origin)}</li>`).join('')}
      <li id="portal-pair-new">New portal address: enter it above</li></ul>
    <label><input id="portal-same-university" name="confirm_same_university" type="checkbox" value="true" required>
      I confirm these portal addresses belong to the same university.</label>
  </div>`;
}
function pairedPortalCard(id,portal,withForm=true){
  const origin=portalOrigin(portal.url);
  const imported=Boolean(origin);
  const stamp=origin&&enrollment.imported_at?.[origin];
  const title=portal.label==='LMS'?'Assignments & quizzes':'Attendance';
  return `<section class="card portal-connection ${imported?'connected':''}">
    <div class="portal-card-head"><span class="portal-symbol">${icon(portal.symbol,22)}</span>
      <div><h2>${portal.label} · ${title}</h2><p class="portal-host">${icon('lock',14)} ${esc(new URL(portal.url).host)}</p></div>
      ${imported?'<span class="tag safe">Connected</span>':''}</div>
    ${imported?`<p class="portal-imported">${icon('check',15)} Last import ${stamp?esc(karachiStamp(new Date(stamp)).replace('T',' '))+' PKT':'saved'}</p>`:''}
    ${id==='erp'?'<p class="erp-help">Login ID baray haroof mein likho. Uppercase letters matter, so enter it exactly as issued. Only recorded classes are included. Future terms stay hidden.</p>':''}
    ${withForm?`<form id="portal-form-${id}" class="portal-form" data-portal-id="${id}">
      <input type="hidden" name="uni_name" value="Superior University">
      <input type="hidden" name="portal_url" value="${portal.url}">
      ${portalCredentialField(id,'Portal username / email','username','text','Your student ID or email')}
      ${portalCredentialField(id,'Portal password','password','password','Your portal password')}
      ${portalPairing&&activePortal===id&&!imported?portalPairConfirmHtml():''}
      ${activePortal===id?portalErrorHtml()+portalProgressHtml():''}
      <button class="primary wide" type="submit" ${portalBusy?'disabled':''}>${portalBusy&&activePortal===id?'Connecting…':(imported?'Update ':'Connect ')+portal.label} ${icon('arrow',17)}</button>
    </form>
    <small class="hint">Confirm your preview before importing. Your portal password is never saved.</small>`:
    `<button class="link wide" data-cmd="edit-portal" data-id="${id}">${icon('refresh',16)} Update ${portal.label}</button>`}
  </section>`;
}
function pairedPortalPage(){
  const lmsImported=importedPortal(superiorPortals.lms.url);
  const erpImported=importedPortal(superiorPortals.erp.url);
  const connected=[lmsImported?'lms':'',erpImported?'erp':''].filter(Boolean);
  const other=connected.includes('lms')?'erp':'lms';
  const selected=activePortal==='erp'?'erp':activePortal==='lms'?'lms':(other||'lms');
  const cards=[pairedPortalCard('lms',superiorPortals.lms),pairedPortalCard('erp',superiorPortals.erp)];
  let portalCards='';
  if(!connected.length) portalCards=cards[selected==='erp'?1:0];
  else if(connected.length===1 && portalEdit) portalCards=pairedPortalCard(portalEdit,superiorPortals[portalEdit]);
  else if(connected.length===1 && portalPairing) portalCards=pairedPortalCard(connected[0],superiorPortals[connected[0]],false)+cards[other==='erp'?1:0];
  else if(connected.length===1) portalCards=pairedPortalCard(connected[0],superiorPortals[connected[0]],false);
  else portalCards=cards.join('');
  const chooser=!connected.length?`<div class="paired-choose"><strong>Choose your first portal</strong>
    <div class="paired-actions"><button class="secondary" data-cmd="choose-portal" data-id="lms">${icon('tasks',16)} LMS</button>
    <button class="secondary" data-cmd="choose-portal" data-id="erp">${icon('attendance',16)} ERP</button></div></div>`:'';
  const second=connected.length===1&&!portalPairing?`<section class="card paired-next"><h2>Add second portal (optional)</h2>
    <p>Your ${connected[0].toUpperCase()} connection is safe. Add ${other.toUpperCase()} later with its own session, review and sync time.</p>
    <div class="paired-actions"><button class="primary" data-cmd="add-second-portal">${icon('link',17)} Add second portal</button>
    <button class="link" data-cmd="skip-second-portal">Skip for now</button></div></section>`:'';
  const secureNotice=!window.isSecureContext?'<p class="network-note">This is a plain HTTP connection. Use 127.0.0.1 on this PC or HTTPS before entering a portal password.</p>':'';
  return `<div class="portal-title"><div><h1>Connect university portals</h1>
      <p>Connect one portal first. Add the second only if your university uses it. Connecting the other portal will not log you out.</p></div>
      <button class="link" data-go="overview">${courses.length||tasks.length?'Back to dashboard':'Skip for now — open empty dashboard'} ${icon('arrow',16)}</button></div>
    ${secureNotice}<div class="paired-intro"><span>${icon('cap',22)}</span><div><strong>Superior University</strong>
      <small>LMS adds assignments and quizzes. ERP adds attendance. Each portal has its own login.</small></div></div>
    ${chooser}<div class="paired-portals">${portalCards}</div>${second}
    <section class="card paired-other"><div><h2>Other ways to add records</h2>
      <p>Only import records you have permission to store. Live portal access is unverified.</p></div>
      <div class="paired-actions"><button class="primary" data-cmd="choose-portal" data-id="custom">${icon('link',17)} Use another portal</button>
      <button class="link" data-cmd="manual">${icon('plus',17)} Add manually</button></div></section>`;
}
const PORTAL_STEPS = ['Logging in to your portal','Reading subjects, tasks and attendance','Preparing your review'];
const PORTAL_ERRORS = {
  captcha_or_otp:['CAPTCHA / OTP stop','Your portal asked for a CAPTCHA or OTP, so UniTrack stopped — it never bypasses that. Import manually for this university instead.'],
  portal_login_failed:['Login failed','The portal did not accept that username / password. Check them and try again. Nothing was imported.'],
  portal_layout_changed:['Portal layout changed','UniTrack could not read the portal. Your saved records are unchanged. Check the details below or add records manually.'],
  portal_validation_failed:['Numbers did not validate','The data read from the portal did not pass checks, so nothing was imported.'],
  portal_rate_limited:['Portal asked to slow down','Wait a few minutes and try again. Nothing was imported.'],
  review_not_usable:['Review expired','That review can no longer be used. Connect again to get a fresh review.'],
};
function portalErrorHtml(){
  if(!portalError) return '';
  const [title,help] = PORTAL_ERRORS[portalErrorCode] || ['Could not connect', portalError];
  const shownHelp=/nothing was imported/i.test(help)?help:`${help} Nothing was imported.`;
  return `<div class="portal-alert" role="alert"><strong>${esc(title)}</strong><p>${esc(shownHelp)}</p>${portalErrorCode&&PORTAL_ERRORS[portalErrorCode]?`<small>${esc(portalError)}</small>`:''}
    <button class="link wide" type="button" data-cmd="manual">Add manually</button></div>`;
}
function portalProgressHtml(){
  if(!portalBusy) return '';
  return `<div class="portal-progress" role="status" aria-live="polite"><div class="portal-bar"><span></span></div><ol>${PORTAL_STEPS.map((t,i)=>`<li class="${i<portalStep?'done':i===portalStep?'active':''}">${i<portalStep?'✓ ':''}${esc(t)}${i===portalStep?'…':''}</li>`).join('')}</ol><small>Keep this screen open. Your password is used for this one login only and is never saved.</small></div>`;
}
const firstName = () => (currentUser?.display_name || 'Student').split(' ')[0];
let seconds=25*60, finish=0, duration=25, focusCourse=0;
const brand = `<img src="assets/mark.svg" alt="" width="39" height="39">UniTrack`;
const avatar = `<img class="avatar" src="assets/student.svg" alt="" width="40" height="40">`;
const control = (cmd,label,symbol,extra='') => `<button class="square ${extra}" data-cmd="${cmd}" aria-label="${label}" title="${label}">${icon(symbol)}</button>`;
let dataSource = 'backend';
const refresh = () => `<button class="updated" data-cmd="sync" title="Refresh saved UniTrack data">${icon('refresh',15)} ${lastUpdate?'Updated '+relative(lastUpdate).toLowerCase()+' · '+calendarTime(lastUpdate):'Refresh'}</button>`;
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
    <span class="task-date"><span>${relative(t.due)}, ${calendarTime(t.due)}</span>
    ${waiting?`<small class="count ${urgency}">${icon('clock',13)}<span data-due="${esc(t.id)}">${left(t.due)}</span></small>`:`<small class="${t.done?'safe':'short'}">${status}</small>`}</span>
    ${icon('next',17)}</button>`;
}
function chips(values,active,key){
  return `<div class="chips">${values.map(([value,title])=>`<button data-cmd="${key}" data-id="${value}" aria-pressed="${value===active}">${title}</button>`).join('')}</div>`;
}
const empty = text => `<div class="empty">${icon('check',24)} ${text}</div>`;
function workList(){
  let items=taskWindow?windowTasks(taskWindow):
    tasks.filter(t=>state(t)===group).sort((a,b)=>group==='Pending'?a.due-b.due:b.due-a.due);
  if(taskCourse)items=items.filter(t=>t.course.id===taskCourse);
  const visible=items.filter(t=>filter==='All'||t.type===filter);
  return `${chips([['All',`All <b>${items.length}</b>`],['Assignment','Assignments'],['Quiz','Quizzes']],filter,'filter')}
    <div class="rows">${visible.map(t=>taskRow(t)).join('')||empty('No tasks in this selection.')}</div>`;
}
const tag = s => `<span class="tag ${statusClass(s)}">${s}</span>`;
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
  return `${trackerTabs()}${pageTitle('Assignments & quizzes','Deadlines in Pakistan time (PKT).',studyActions())}
    <section class="card full-tasks">
      ${chips(['Pending','Submitted','Missed'].map(s=>[s,`${s} <b>${tasks.filter(t=>state(t)===s).length}</b>`]),group,'group')}
      <div class="task-tools">
        <select aria-label="Filter by subject" id="task-course"><option value="">All subjects</option>${courses.map(c=>`<option value="${esc(c.id)}" ${taskCourse===c.id?'selected':''}>${esc(c.name)}</option>`).join('')}</select>
        ${group==='Pending'?`<select aria-label="Filter by date" id="task-window"><option value="">All dates</option>
          <option value="today" ${taskWindow==='today'?'selected':''}>Due today</option>
          <option value="week" ${taskWindow==='week'?'selected':''}>Later this week</option></select>`:''}
      </div>
      <div id="work">${workList()}</div>
    </section>`;
}
const studyActions=()=>`<div class="study-actions">${refresh()}<button class="link" data-cmd="manual">${icon('plus',17)} Add manually</button></div>`;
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
  if(total===0&&present===0) return '<small>No classes recorded. Enter a total to try a scenario.</small>';
  if(!Number.isInteger(total)||!Number.isInteger(present)||total<1||total>9999||present<0||present>total){
    return '<span class="short">Enter whole numbers. Total must be 1–9,999 and present must be between 0 and total.</span>';
  }
  const {status,number,needed}=standing(c);
  const text = status==='Short'?`Attend the next ${needed} ${needed===1?'class':'classes'} in a row.`:
    number===0?'Attend your next class.':`You can miss ${number} more ${number===1?'class':'classes'}.`;
  const projected = status==='Short' ? (present+needed)*100/(total+needed):present*100/(total+number);
  return `<span class="${statusClass(status)}">${percentage(c)}% now · ${status}</span>
    <strong>${text}</strong><small>${status==='Warning' && number===0?`One more absence would put you below ${limit}%.`:`That brings you to ${+projected.toFixed(1)}% attendance.`}</small>`;
}
function attendancePage(){
  return trackerPage();
}
const events = [];
const karachiClock=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Karachi',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
const karachiStamp=date=>karachiClock.format(date).replace(' ','T');
const calendarToday=()=>new Date(karachiStamp(new Date()).slice(0,10)+'T00:00:00');
const calendarTime=date=>date.toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit',timeZone:'Asia/Karachi'});
function agenda(day){
  const items = [...events,...tasks.map(t=>({name:t.title,date:t.due,detail:t.type+' · '+state(t),task:t}))];
  return `<div class="agenda">${items.filter(e=>dateId(day)===karachiStamp(e.date).slice(0,10)).sort((a,b)=>a.date-b.date).map(e=>{
    return `<button class="event" data-cmd="${e.task?'task':'event'}" data-id="${esc(e.task?.id||e.id)}">
      <small>${calendarTime(e.date)}</small><span><strong>${esc(e.name)}</strong><small>${esc(e.detail||'Personal event')}</small></span>
      ${icon('next',16)}</button>`;
  }).join('')||empty('No plans for this day.')}</div>`;
}
function calendarPage(){
  const first = new Date(selected.getFullYear(),selected.getMonth(),1);
  const monday = daysAfter(first,-((first.getDay()+6)%7));
  const dates = new Set([...events.map(e=>e.date),...tasks.map(t=>t.due)].map(d=>karachiStamp(d).slice(0,10)));
  const today=calendarToday;
  return `${pageTitle('Calendar','Deadlines and study plans · Asia/Karachi',`<button class="primary" data-cmd="event">${icon('plus',18)} Add event</button>`)}
    <div class="two-cols"><section class="card">
      <div class="section-head"><h2>${fmt(first,{month:'long',year:'numeric'})}</h2>
      <div class="buttons">${control('prev','Previous month','prev')}<button class="link" data-cmd="today">Today</button>${control('next','Next month','next')}</div></div>
      <div class="month">${['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(d=>`<small>${d}</small>`).join('')}
      ${Array.from({length:42},(_,i)=>{
        const d=daysAfter(monday,i), id=dateId(d);
        return `<button class="${d.getMonth()!==first.getMonth()?'outside':''} ${id===dateId(today())?'today':''}" data-cmd="day" data-id="${id}" aria-label="${fullDate(d)}${dates.has(id)?', has events':''}" aria-pressed="${id===dateId(selected)}">${d.getDate()}${dates.has(id)?'<i></i>':''}</button>`;
      }).join('')}</div>
    </section><section class="card"><h2>${dateId(selected)===dateId(today())?'Today’s plan':'Agenda · '+shortDate(selected)}</h2><p>${fullDate(selected)}</p>${agenda(selected)}</section></div>`;
}
const toggles = [
  ['currentOnly','Current courses only','Show current LMS courses and matching attendance. Manual subjects stay visible.'],
  ['day','1 day before','See deadlines in the next 24 hours.'],
  ['hours','3 hours before','Show a second reminder for urgent work.'],
  ['newTask','New assignments & quizzes','Show new coursework in Notifications.'],
  ['warning','Attendance alerts','Flag subjects within 5 points of the minimum or below it.'],
  ['motion','Motion effects','Animate charts and page transitions.']
];
const profileHtml = () => `<div class="profile">${avatar}<div><h2>${esc(currentUser?.display_name||'Student')}</h2><p>${esc(currentUser?.email||'Your UniTrack account')}${currentUser?.role==='admin'?' · Admin':''}</p></div></div>`;
function settingsPage(){
  return `${pageTitle('Settings','Reminders, attendance limit and display preferences.','')}
    <div class="two-cols"><section class="card settings">
      <h2>Courses</h2>
      ${toggles.map(([key,name,detail],i)=>`${i===1?'<h2>Reminders</h2>':''}${key==='motion'?`<h2>Display</h2>
        <button class="link theme-choice" data-cmd="theme">${icon('moon',17)} Toggle dark mode</button>`:''}
      <label class="setting"><span><strong>${name}</strong><small>${detail}</small></span>
      <input type="checkbox" role="switch" data-toggle="${key}" ${prefs[key]?'checked':''}></label>`).join('')}
      <h2>Attendance</h2>
      <form id="limit-form"><label>Minimum attendance (%)<input type="number" min="1" max="99" value="${limit}" required></label>
        <button class="primary">Save limit</button></form>
    </section><aside><section class="card">${profileHtml()}
      <p class="demo-note">Reminders appear in UniTrack. Open Portals to review new coursework and attendance.</p>
      ${refresh()}
      <button class="link wide" data-go="portal">${icon('link',16)} Connect University Portal</button>
      <div class="phone-only"><button class="link wide" data-go="calendar">${icon('calendar',16)} Calendar &amp; Events</button></div>
      ${currentUser?.role==='admin'?`<button class="link wide" data-go="admin">Admin portal ${icon('arrow',16)}</button>`:''}
      <button class="logout" data-cmd="logout">${icon('logout')} Log out</button>
    </section></aside></div>`;
}
function authCard(title, caption, formId, fields, submitLabel, footer){
  return `<section class="auth-shell">
    <div class="login">
      <div class="brand">${brand}</div>
      ${control('theme','Toggle dark mode',document.documentElement.dataset.theme==='dark'?'sun':'moon','auth-theme')}
      <h1>${title}</h1><p>${caption}</p>
      <form id="${formId}">
        ${fields}
        <p class="auth-error" role="alert">${esc(authError)}</p>
        <button class="primary" type="submit">${submitLabel} ${icon('arrow',18)}</button>
      </form>
      ${footer}
    </div>
  </section>`;
}
function fieldBox(label,name,type,input){
  const password=type==='password';
  return `<div class="form-field"><label for="field-${name}">${label}</label>
    <div class="field-box">${icon(password?'lock':type==='email'?'mail':'user',18)}
      ${input}
      ${password?`<button type="button" class="square" data-cmd="reveal" data-id="${name}" aria-label="Show password">${icon('eye',18)}</button>`:''}
    </div></div>`;
}
function authField(label,name,type,attrs=''){
  return fieldBox(label,name,type,`<input id="field-${name}" name="${name}" type="${type}" required ${attrs}>`);
}
function loginPage(){
  return authCard('Welcome back','Sign in with your UniTrack email account.','login-form',
    authField('Email','email','email','autocomplete="email" placeholder="you@example.com"')+
    authField('Password','password','password','autocomplete="current-password" placeholder="Your password"'),
    'Sign in',
    `<button class="link wide" data-go="signup">New here? Create account ${icon('arrow',16)}</button>
     ${demoLogin?`<p class="demo-note">Local demo only<br>${esc(demoLogin.email)} · ${esc(demoLogin.password)}</p>`:''}`);
}
function signupPage(){
  return authCard('Create your account','Choose a password just for UniTrack. You can link your university accounts next.','signup-form',
    authField('Name','display_name','text','autocomplete="name" placeholder="Your name" maxlength="80"')+
    authField('Email','email','email','autocomplete="email" placeholder="you@example.com"')+
    authField('Password','password','password','autocomplete="new-password" minlength="8" placeholder="At least 8 characters"'),
    'Create account & connect portal',
    `<button class="link wide" data-go="login">Already have an account? Sign in ${icon('arrow',16)}</button>`);
}
function changePasswordPage(){
  return authCard('Change password','Set a new password before using UniTrack.','change-password-form',
    authField('Current password','current_password','password','autocomplete="current-password"')+
    authField('New password','new_password','password','autocomplete="new-password" minlength="8" placeholder="At least 8 characters"'),
    'Change password','<small>Other signed-in sessions will be signed out.</small>');
}
function adminAccountsList(){
  const users = adminData?.users || [];
  const searching = adminSearch.q||adminSearch.role||adminSearch.status;
  if(!users.length) return empty(searching?'No accounts match your search.':'No accounts yet.');
  return users.map((u,i)=>`<div class="menu-item" style="animation:enter .28s ease-out both;animation-delay:${i*35}ms;flex-wrap:wrap">${icon(u.role==='admin'?'settings':'cap')}
          <span style="min-width:170px"><strong>${esc(u.display_name)}</strong>
          <small>${esc(u.email)} · ${esc(u.role)} · ${u.data.subjects} subjects · ${u.data.work_items} tasks</small></span>
          <span style="flex:none;white-space:nowrap" class="tag ${u.status==='active'?'safe':'short'}">${u.status==='active'?'Active':'Disabled'}</span>
          <button class="link" data-cmd="admin-reset" data-id="${esc(u.id)}">Reset university</button>
          <button class="link" data-cmd="admin-view" data-id="${esc(u.id)}">View data</button>
          ${u.id===currentUser?.id?'':`<button class="link" data-cmd="${u.status==='active'?'admin-disable':'admin-enable'}" data-id="${esc(u.id)}">${u.status==='active'?'Disable':'Enable'}</button>`}
        </div>`).join('');
}
function adminPager(){
  const {total,limit,offset} = adminSearch;
  if(total<=limit) return '';
  const from = offset+1, to = Math.min(offset+limit,total);
  return `<div class="buttons" style="justify-content:space-between;margin-top:14px">
    <button class="link" data-cmd="admin-prev" ${offset===0?'disabled':''}>${icon('arrow',15)} Previous</button>
    <small>Showing ${from}–${to} of ${total}</small>
    <button class="link" data-cmd="admin-next" ${to>=total?'disabled':''}>Next ${icon('arrow',15)}</button></div>`;
}
function adminPage(){
  const audit = adminData?.audit || [];
  const s = adminSearch;
  const option = (value,label,current)=>`<option value="${value}" ${value===current?'selected':''}>${label}</option>`;
  return `${pageTitle('Admin portal','All accounts, their data counts and the audit log.',
      `<button class="updated" data-cmd="admin-refresh">${icon('refresh',15)} Refresh</button>`)}
    <div class="two-cols">
      <section class="card"><h2 id="admin-accounts-title">Accounts (${s.total})</h2>
        <div style="display:grid;gap:10px;margin:14px 0 6px">
          <input id="admin-q" type="search" aria-label="Search accounts by email or name"
            placeholder="Search by email or name…" value="${esc(s.q)}" autocomplete="off">
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(104px,1fr));gap:10px">
            <select id="admin-role" aria-label="Filter by role">
              ${option('','All roles',s.role)}${option('user','Students',s.role)}${option('admin','Admins',s.role)}
            </select>
            <select id="admin-status" aria-label="Filter by status">
              ${option('','All status',s.status)}${option('active','Active',s.status)}${option('disabled','Disabled',s.status)}
            </select>
            <select id="admin-sort" aria-label="Sort accounts">
              ${option('newest','Newest first',s.sort)}${option('email','Email A–Z',s.sort)}${option('name','Name A–Z',s.sort)}${option('data','Most data',s.sort)}
            </select>
          </div>
          <button class="link" data-cmd="admin-clear" style="justify-self:start">Clear search ${icon('close',14)}</button>
        </div>
        <div id="admin-accounts">${adminAccountsList()}</div>
        <div id="admin-pager">${adminPager()}</div>
      </section>
      <section class="card"><h2>Audit log</h2>
        ${audit.slice(0,20).map(a=>`<div class="menu-item">${icon('info')}
          <span><strong>${esc(a.event)}</strong>
          <small>${esc(a.at_utc)} · ${esc(a.actor)}</small></span></div>`).join('')
          ||empty('No audit entries yet.')}
      </section>
    </div>`;
}

function portalPage(){
  const r=portalReview;
  if(!r){
    if(portalMode==='paired' && (!enrollment.university || enrollment.university==='superior-university-pk')){
      return pairedPortalPage();
    }
    if(portalPairOffer && enrollment.confirmed && !portalPairing){
      return `<div class="portal-title"><div><h1>University portal</h1>
        <p>Your first portal is connected. You can add another address without logging out.</p></div>
        <button class="link" data-go="overview">Back to dashboard ${icon('arrow',16)}</button></div>
        <section class="card paired-next"><h2>Add second portal (optional)</h2>
          <p>Your existing records stay unchanged. The second portal gets its own login, review and last-sync time.</p>
          <div class="paired-actions"><button class="primary" data-cmd="add-second-portal">${icon('link',17)} Add second portal</button>
          <button class="link" data-cmd="skip-second-portal">Skip for now</button></div></section>`;
    }
    const selected=Object.values(superiorPortals).find(p=>p.url===portalForm.portal_url);
    const choices=portalChoices(selected);
    const saved=selected&&enrollment.imported_at?.[portalOrigin(selected.url)];
    return `<div class="portal-title"><h1>University portal</h1>
      <button class="link" data-go="overview">${courses.length||tasks.length?'Back to dashboard':'Skip for now — open empty dashboard'} ${icon('arrow',16)}</button></div>
      <div class="portal-layout ${choices?'':'single'}">${choices}
      <section class="card" id="connect-card">
        <h2>${selected?selected.label+' · '+selected.detail:'Connect your university portal'}</h2>
        ${selected?`<p class="portal-host">${icon('lock',15)} ${esc(new URL(selected.url).host)}</p>`:''}
        ${saved?`<p>Last import ${esc(karachiStamp(new Date(saved)).replace('T',' '))} PKT</p>`:''}
        ${enrollment.university&&!choices?`<p>Linked to ${esc(enrollment.origins?.length?enrollment.origins.map(o=>new URL(o).host).join(', '):enrollment.university)}</p>`:''}
        ${enrollment.university&&!enrollment.confirmed?'<button class="link" data-cmd="change-university">Change university</button>':''}
        ${!window.isSecureContext?'<p class="network-note">This connection uses plain HTTP. Open UniTrack on the host PC at 127.0.0.1 or use HTTPS before entering a portal password.</p>':''}
        <form id="portal-form">
          ${portalPairing?'<input type="hidden" name="pair_with_existing" value="true"><input type="hidden" name="add_second" value="true">':''}
          ${selected?`<input type="hidden" name="uni_name" value="Superior University"><input type="hidden" name="portal_url" value="${selected.url}">`:
            `<label>University name<input name="uni_name" value="${esc(portalForm.uni_name)}" required placeholder="Your university" autocomplete="organization"></label>
            <label>Portal link<input name="portal_url" value="${esc(portalForm.portal_url)}" type="url" required placeholder="https://portal.your-university.edu.pk"></label>`}
          ${selected===superiorPortals.erp?'<p class="erp-help">Enter your ERP ID exactly as issued. Uppercase letters matter. Only recorded classes are imported, excluding future terms.</p>':''}
          ${portalPairing?portalPairConfirmHtml():''}
          ${portalBusy?'':fieldBox('Portal username / email','username','text',
            '<input id="field-username" name="username" type="text" required autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="Your student ID or email">')+
            fieldBox('Portal password','password','password',
            '<input id="field-password" name="password" type="password" required autocomplete="off" placeholder="Your portal password">')}
          ${portalErrorHtml()}${portalProgressHtml()}
          <button class="primary wide" type="submit" ${portalBusy?'disabled':''}>${portalBusy?'Reading your portal…':'Connect & preview'} ${icon('arrow',17)}</button>
        </form>
        ${!portalError?`<button class="link wide" data-cmd="manual">${icon('plus',16)} Add manually</button>`:''}
        <small class="hint">Your portal password is never saved by UniTrack. CAPTCHA or OTP stops the import. ${choices?'':'Only import your own records with permission. '}${enrollment.confirmed?'Ask an admin to reset your university before switching.':''}</small>
      </section></div>`;
  }
  const names=new Map(r.subjects.map(s=>[s.external_id,s.name]));
  const subjName=id=>names.get(id)||id;
  const quizzes=r.work_items.filter(i=>i.kind==='quiz').length;
  const splitTasks=r.builtin_adapter&&r.counts.work_items>0;
  const warnings=r.warnings||[];
  const canContinueToSecond=portalMode==='paired'&&!r.manual&&(enrollment.origins||[]).length<2;
  const currentPortalLabel=activePortal==='erp'?'ERP':'LMS';
  const nextPortalLabel=currentPortalLabel==='LMS'?'ERP':'LMS';
  return `<section class="portal-hero"><h1>Review before import</h1>
    <p>Check these numbers against your ${r.manual?'file':'portal'}. Nothing is saved until you confirm.</p>
    ${r.portal_origin?`<strong>${esc(portalForm.uni_name)} · ${esc(new URL(r.portal_origin).host)}</strong>`:''}
    <div class="badge-line">
      ${r.manual?'<span class="tag pending">Manual import · Asia/Karachi</span>':`
      <span class="tag safe">Adapter v${esc(r.adapter_version)}</span>
      ${r.regenerated?'<span class="tag warning">Design change detected — adapter regenerated</span>':''}
      ${r.builtin_adapter?'<span class="tag safe">Built-in adapter</span>':r.reused_existing?'<span class="tag safe">Existing adapter reused</span>':''}
      <span class="tag pending">${esc((r.pages_crawled||[]).length)} pages read</span>`}
    </div></section>
  <div class="stat-tiles">
    <div class="stat-tile"><strong>${r.counts.subjects}</strong><small>Subjects</small></div>
    ${splitTasks?`<div class="stat-tile"><strong>${r.counts.work_items-quizzes}</strong><small>Assignments</small></div>
      <div class="stat-tile"><strong>${quizzes}</strong><small>Quizzes</small></div>`:
      `<div class="stat-tile"><strong>${r.counts.work_items}</strong><small>Tasks & quizzes</small></div>
      <div class="stat-tile"><strong>${r.counts.attendance}</strong><small>Attendance rows</small></div>`}
  </div>
  ${warnings.length?`<div class="import-notes"><p>${icon('alert',16)} ${esc(warnings[0])}</p>
    ${warnings.length>1?`<details><summary>Read ${warnings.length-1} more import notes</summary>
      ${warnings.slice(1).map(w=>`<p>${esc(w)}</p>`).join('')}</details>`:''}</div>`:''}
  ${canContinueToSecond?`<section class="card paired-review-next" role="status">
    <div><h2>Need attendance from ERP too?</h2>
      <p>Superior keeps ${currentPortalLabel==='LMS'?'assignments and quizzes in LMS':'attendance in ERP'}. Confirm this ${currentPortalLabel} review, then UniTrack will open the ${nextPortalLabel} login for the same student. The first portal stays connected.</p></div>
    <button class="secondary" data-cmd="portal-confirm-and-add-second" ${portalBusy?'disabled':''}>${icon('link',17)} Confirm ${currentPortalLabel} and add ${nextPortalLabel}</button>
  </section>`:''}
  <section class="card review-subjects"><h2>Subjects found</h2><div class="subject-grid">
    ${r.subjects.map(s=>`<div class="menu-item">${icon('layers')}<span><strong>${esc(s.name)}</strong>
      <small>${esc([s.code||s.external_id,s.teacher].filter(Boolean).join(' · '))}</small></span></div>`).join('')}</div></section>
  <div class="two-cols review-columns">
    <section class="card"><h2>Tasks found</h2>
      ${splitTasks?chips([['all','All'],['assignment','Assignments'],['quiz','Quizzes']],'all','review-kind'):''}
      <div class="review-list" id="review-work">
      ${r.work_items.map(i=>`<div class="menu-item" data-kind="${esc(i.kind)}">${icon('tasks')}<span><strong>${esc(i.title)}</strong>
        <small>${esc(subjName(i.subject_external_id))} · ${esc(i.kind)} · ${esc(i.status)} · due ${esc(String(i.deadline_local||i.deadline).slice(0,16).replace('T',' '))}</small></span></div>`).join('')||empty('No tasks found.')}
    </div></section>
    <section class="card"><h2>Attendance found</h2><div class="review-list">
      ${r.attendance.map(a=>{const pct=a.total_classes?Math.round(a.present_classes/a.total_classes*1000)/10:0;
        return `<div class="menu-item">${icon('attendance')}<span><strong>${esc(subjName(a.subject_external_id))}</strong>
        <small>${a.present_classes} present · ${a.absent_classes} absent · ${a.total_classes} total</small></span>
        ${a.total_classes?`<span class="tag ${pct>=limit?'safe':'short'}">${pct}%</span>`:tag('Unknown')}</div>`;}).join('')||empty('No attendance found.')}
    </div>
    <label class="ack"><input type="checkbox" id="portal-ack"><span>I checked these subjects, tasks and attendance against my ${r.manual?'file':'portal'}.</span></label>
    <div class="review-actions">
      ${portalErrorHtml()}
      <button class="primary wide" data-cmd="portal-confirm" ${portalBusy?'disabled':''}>${icon('check',17)} ${portalBusy?'Importing…':'Confirm import'}</button>
      <button class="link wide" data-cmd="portal-reject" ${portalBusy?'disabled':''}>Numbers look wrong — discard</button>
    </div></section>
  </div>`;
}

const sheet=$('#sheet');
sheet.addEventListener('close',()=>{ if(!sheet.open) sheet.replaceChildren(); });
const manualCourses=()=>courses.filter(c=>c.source==='manual');
const formAlert='<p role="alert" class="short" hidden></p>';
const post=(path,body)=>api(path,{method:'POST',body:JSON.stringify(body)});
function showFieldError(form,error){
  const alert=form.querySelector('[role=alert]');
  alert.hidden=false;
  alert.textContent=error.message;
  form.elements.namedItem(error.field)?.focus();
}
function manualMenu(){
  const haveCourses=manualCourses().length;
  modal('Add manually',`<p>${haveCourses?'Choose a manual subject for tasks and attendance.':'Start with a subject, then add its tasks and attendance.'} Portal imports stay separate.</p>
    ${menuItem('entry','subject','layers','Add subject','Name, course code and teacher')}
    ${haveCourses?menuItem('entry','task','tasks','Add assignment or quiz','Deadline in Asia/Karachi')+
      menuItem('entry','attendance','attendance','Update attendance','Classes held and attended'):''}
    ${menuItem('upload','','plus','Import CSV or JSON','Review every row before saving')}`);
}
function uploadForm(){
  modal('Import CSV or JSON',`<form id="upload">
    <p>Include a subject row for each course. Use the same external IDs to update earlier imports. Give deadlines a time zone, for example +05:00 for Karachi.</p>
    <button type="button" data-cmd="template" class="link wide">Download CSV template ${icon('arrow',16)}</button>
    <label>File (1 MB or 5,000 rows maximum)<input name="file" type="file" accept=".csv,.json" required></label>
    ${formAlert}<button class="primary wide" type="submit">Review file</button>
    <button type="button" class="link wide" data-cmd="manual">Back</button></form>`);
}
async function previewFile(form){
  const file=form.elements.file.files[0];
  const format=file.name.split('.').pop().toLowerCase();
  try{
    if(file.size>1000000) throw new Error('Choose a file of 1 MB or less.');
    const content=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
    const {review}=await post('/manual/import',{format,content});
    portalReview=review;portalError='';portalErrorCode='';
    navigate('portal');
  }catch(error){ showFieldError(form,error); }
}
function entryForm(kind){
  const select=`<label>Subject<select name="subject_id" required>${manualCourses().map(c=>
    `<option value="${esc(c.id)}">${esc(c.name)} ${esc(c.code)}</option>`).join('')}</select></label>`;
  const [title,fields]={
    subject:['Add subject',`<label>Subject name<input name="name" maxlength="150" required></label>
      <label>Code (optional)<input name="code" maxlength="40"></label>
      <label>Teacher (optional)<input name="teacher" maxlength="100"></label>`],
    task:['Add assignment or quiz',select+`<label>Title<input name="title" maxlength="200" required></label>
      <label>Type<select name="kind"><option value="assignment">Assignment</option><option value="quiz">Quiz</option></select></label>
      <label>Deadline (Asia/Karachi)<input name="deadline" type="datetime-local" required></label>`],
    attendance:['Update attendance',select+`<div class="pair">
      <label>Total classes<input name="total_classes" type="number" min="0" max="9999" required></label>
      <label>Present<input name="present_classes" type="number" min="0" max="9999" required></label></div>
      <p>Enter the running totals for this subject.</p>`]
  }[kind];
  modal(title,`<form id="entry" data-kind="${kind}">${fields}${formAlert}
    <button class="primary wide" type="submit">Save</button>
    <button type="button" class="link wide" data-cmd="manual">Back</button></form>`);
  if(kind==='attendance'){
    const form=$('#entry');
    const populate=()=>{
      const c=courses.find(c=>c.id===form.elements.subject_id.value);
      form.elements.total_classes.value=c.total;
      form.elements.present_classes.value=c.present;
    };
    form.elements.subject_id.onchange=populate;
    populate();
  }
}
async function saveEntry(form,data){
  const kind=form.dataset.kind;
  const route={subject:'/subjects',task:'/work-items',attendance:'/attendance'}[kind];
  if(kind==='attendance'){
    data.total_classes=Number(data.total_classes);
    data.present_classes=Number(data.present_classes);
  }
  if(kind==='task') data.deadline+='+05:00';
  if(data.allow_duplicate) data.allow_duplicate=true;
  try{
    await post(route,data);
    await loadFromBackend();
    navigate('overview');
    if(kind==='subject') manualMenu();
    else notify('Saved to your dashboard.');
  }catch(error){
    if(error.field==='duplicate'&&!form.elements.allow_duplicate)
      form.querySelector('[role=alert]').insertAdjacentHTML('afterend',
        '<label class="ack"><input type="checkbox" name="allow_duplicate" required> Save a separate subject anyway</label>');
    showFieldError(form,error);
  }
}
function modal(title,content){
  sheet.innerHTML=`<div class="section-head"><h2 id="sheet-title">${esc(title)}</h2>${control('close','Close','close')}</div>${content}`;
  if(!sheet.open) sheet.showModal();
  sheet.scrollTop=0;
}
function taskDetails(t){
  const status=state(t);
  modal(t.title,`<div class="detail">
    ${courseIcon(t.course)}<div><strong>${esc(t.course.name)}</strong><small>${esc(t.type)} · ${esc(t.course.code||'')}</small></div>${tag(status)}</div>
    <div class="note"><strong>${fullDate(localDay(t.due))}</strong>
    <p>Due at ${calendarTime(t.due)} PKT${status==='Pending'?` · <span data-due="${esc(t.id)}">${left(t.due)}</span>`:''}</p></div>
    ${t.description?`<p>${esc(t.description)}</p>`:''}
    ${status==='Missed'?'':`<button class="primary wide" data-cmd="submit-task" data-id="${esc(t.id)}">${icon(t.done?'refresh':'check',18)} ${t.done?'Undo submission':'Mark as submitted'}</button>`}
    <small class="hint">Saved in UniTrack only. This does not send work to your LMS.</small>`);
}
async function refreshUnread(){
  const owner=currentUser;
  if(!owner||owner.must_change_password) return;
  try{
    const data=await api('/notifications/due');
    if(owner===currentUser) updateUnread(data.unread_count);
  }catch{}
}
async function notifications(){
  const owner=currentUser;
  try{
    const {notifications:list,unread_count}=await api('/notifications/due');
    if(owner!==currentUser) return;
    const symbols={deadline_reminder:'clock',deadline_missed:'alert',new_item:'tasks',attendance_warning:'attendance'};
    modal('Notifications',`<div id="inbox-list">${list.map(n=>{
      const index=courses.findIndex(c=>c.id===n.subject_id);
      const target=n.work_item_id?['task',n.work_item_id]:index<0?['page','attendance']:['course',index];
      return menuItem(...target,symbols[n.kind],n.title,n.body);
    }).join('')||empty('No new reminders.')}</div>
      ${unread_count>list.length?'<button class="link wide" data-cmd="inbox">Show more</button>':''}
      <button data-go="settings" class="link wide">Reminder settings ${icon('arrow',16)}</button>`);
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    if(!sheet.open||!$('#inbox-list')||document.hidden||owner!==currentUser) return;
    const result=list.length?await post('/notifications/mark-sent',{keys:list.map(n=>n.dedupe_key)}):{unread_count:0};
    if(owner===currentUser) updateUnread(result.unread_count);
  }catch(error){ notify(error.message); }
}
function menuItem(cmd,id,symbol,title,detail=''){
  return `<button class="menu-item" data-cmd="${cmd}" data-id="${esc(id)}">${icon(symbol)}<span><strong>${esc(title)}</strong>${detail?`<small>${esc(detail)}</small>`:''}</span>${icon('next',16)}</button>`;
}
function search(query,target=$('#results')){
  const entries=[
    ...tasks.map(t=>['task',t.id,'tasks',t.title,`${t.course.name} · ${t.type} · ${state(t)}`]),
    ...courses.map((c,i)=>['course',i,c.icon,c.name,'Attendance · '+c.code]),
    ...Object.entries(pages).map(([key,name])=>['page',key,sideIcons[key],name,''])
  ];
  target.innerHTML=entries.filter(row=>row.slice(3).join(' ').toLowerCase().includes(query.trim().toLowerCase())).map(row=>menuItem(...row)).join('')||empty('No matches found.');
}
let toastTimeout;
function notify(msg){
  $('#toast').textContent=msg;
  $('#toast').classList.add('show');
  clearTimeout(toastTimeout);
  toastTimeout=setTimeout(()=>$('#toast').classList.remove('show'),2300);
}
function skeleton(){
  $('#screen').className='wrap page-in';
  $('#screen').innerHTML='<div class="skeleton" aria-label="Loading"><div class="sk sk-hero"></div><div class="sk sk-row"></div><div class="sk sk-row"></div></div>';
}
function render(){
  const views = {overview,chutti:chuttiPage,tasks:tasksPage,attendance:attendancePage,calendar:calendarPage,settings:settingsPage,
    portal:typeof window.uniTrackPortal==='function'&&window.localPortalPage?window.localPortalPage:portalPage,
    login:loginPage,signup:signupPage,'change-password':changePasswordPage,admin:adminPage};
  const outputViews=new Set(['overview','tasks','attendance','chutti','calendar']);
  const lockedOutput=typeof requiresSuperiorPair==='function'&&requiresSuperiorPair()&&outputViews.has(view);
  document.body.classList.toggle('signed-out',['login','signup','change-password'].includes(view));
  document.title = `UniTrack · ${pages[view]||({admin:'Admin portal',signup:'Create account','change-password':'Change password'})[view]||'Sign in'}`;
  header();
  $('#screen').className='wrap page-in '+view;
  const screenBody=lockedOutput?portalPairGate():views[view]();
  $('#screen').innerHTML=(loadError&&currentUser?`<div class="load-error" role="alert">${icon('alert',17)}
    <span>Couldn’t load your latest data. Check your connection.</span><button class="link" data-cmd="sync">Retry</button></div>`:'')+screenBody;
  setAbsences(absences);
}
function navigate(page,metric=''){
  const publicPages=['login','signup'];
  if(!currentUser && !publicPages.includes(page)) page='login';
  if(currentUser?.must_change_password && page!=='change-password') page='change-password';
  if(page==='admin' && currentUser?.role!=='admin') page='overview';
  authError='';
  sheet.close();
  $('#toast').classList.remove('show');
  if(page==='login') { finish=0; seconds=duration*60; }
  if(page==='admin') loadAdmin();
  if(page==='calendar') selected=/^\d{4}-\d{2}-\d{2}$/.test(metric)?new Date(metric+'T00:00:00'):calendarToday();
  filter=metric==='quiz'?'Quiz':'All';
  if(view!==page)resetSimulation();
  taskCourse='';
  taskWindow=['today','week'].includes(metric)?metric:'';
  group=metric==='missed'?'Missed':'Pending';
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
function endSession(){
  authToken=''; currentUser=null; adminData=null;
  sessionStorage.removeItem('unitrack-token');
  clearTimeout(adminSearchTimer);
  Object.assign(adminSearch,{q:'',role:'',status:'',sort:'newest',offset:0,total:0});
  courses=[]; tasks=[]; recomputeEnrolled(); events.length=0;
  portalReview=null; unreadCount=0; enrollment={}; portalBusy=false;
  portalError=''; portalErrorCode=''; portalForm={uni_name:'',portal_url:''};
  portalMode='paired';
  activePortal='';
  portalPairOffer=false; portalPairing=false; portalEdit=''; continueToSecondPortal=false;
  resetSimulation();
  lastUpdate=null; loadError=false; limit=75; focusCourse=0; duration=25;
  sheet.replaceChildren();
  navigate('login');
}
let previousMinute = start.getMinutes();
let displayedDay = karachiStamp(start).slice(0,10);
function tick(){
  const now=new Date();
  if(karachiStamp(now).slice(0,10)!==displayedDay){
    displayedDay=karachiStamp(now).slice(0,10);
    if(['tasks','overview','calendar'].includes(view))render();
  }
  if(now.getMinutes()!==previousMinute){
    previousMinute=now.getMinutes();
    if(!document.hidden) refreshUnread();
    document.querySelectorAll('[data-sync-at]').forEach(el=>el.textContent=elapsedSync(el.dataset.syncAt));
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
  ...workspaceCommands,
  retry:boot,
  reveal(name){
    const input=$('#'+(name.startsWith('field-')?name:'field-'+name)),button=input?.nextElementSibling;
    if(!input||!button)return;
    const hide=input.type==='text';
    input.type=hide?'password':'text';
    button.innerHTML=icon(hide?'eye':'hidden',18);
    button.setAttribute('aria-label',hide?'Show password':'Hide password');
  },
  'choose-portal'(id){
    if(portalBusy) return;
    portalMode=id==='custom'?'custom':'paired';
    portalEdit='';
    if(id!=='custom') activePortal=id;
    portalForm=id==='custom'?{uni_name:'',portal_url:''}:{uni_name:'Superior University',portal_url:superiorPortals[id].url};
    portalError='';portalErrorCode='';render();
    if(matchMedia('(min-width: 801px)').matches) $('#portal-form input:not([type=hidden])')?.focus({preventScroll:true});
  },
  'edit-portal'(id){
    if(portalBusy || !superiorPortals[id]) return;
    portalMode='paired'; portalEdit=id; activePortal=id;
    portalForm={uni_name:'Superior University',portal_url:superiorPortals[id].url};
    portalError=''; portalErrorCode=''; render();
    if(matchMedia('(min-width: 801px)').matches) $('#portal-form input:not([type=hidden])')?.focus({preventScroll:true});
  },
  'add-second-portal'(){
    if(portalBusy) return;
    portalPairing=true; portalPairOffer=false; portalError=''; portalErrorCode='';
    portalEdit='';
    if(enrollment.university==='superior-university-pk'){
      portalMode='paired';
      const lms=importedPortal(superiorPortals.lms.url), erp=importedPortal(superiorPortals.erp.url);
      activePortal=lms&&!erp?'erp':erp&&!lms?'lms':activePortal||'lms';
      portalForm={uni_name:'Superior University',portal_url:superiorPortals[activePortal].url};
    }else{
      portalMode='custom'; portalForm={uni_name:enrollment.university||'',portal_url:''};
    }
    if(view==='portal') render();
    else navigate('portal');
    if(matchMedia('(min-width: 801px)').matches) $('#portal-form input:not([type=hidden])')?.focus({preventScroll:true});
  },
  'skip-second-portal'(){
    // Skipping only closes the prompt. Keep the offer in account state so
    // reopening Portal Connection later still lets a non-Superior student
    // add the second address without starting over.
    portalPairing=false; navigate('overview');
  },
  'portal-confirm-and-add-second'(){
    if(portalBusy || !portalReview) return;
    if(!$('#portal-ack')?.checked){
      notify('Please tick the check box after verifying the numbers.');
      return;
    }
    // Reuse the normal confirmation path so acknowledgement, server-side
    // review validation and the no-data-on-failure guarantees stay identical.
    continueToSecondPortal=true;
    commands['portal-confirm']();
  },
  'review-kind'(id){
    document.querySelectorAll('[data-cmd=review-kind]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.id===id));
    document.querySelectorAll('#review-work [data-kind]').forEach(row=>row.hidden=id!=='all'&&row.dataset.kind!==id);
    $('#review-work').scrollTop=0;
  },
  manual:manualMenu,
  entry:entryForm,
  upload:uploadForm,
  async template(){
    try{
      const {csv}=await api('/manual/template');
      const a=document.createElement('a');
      a.download='unitrack-template.csv';
      a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
      a.click(); setTimeout(()=>URL.revokeObjectURL(a.href),10000);
    }catch(error){ showFieldError($('#upload'),error); }
  },
  'change-university'(){
    modal('Change university?',`<p>Unlink ${esc(enrollment.university)} so you can enter the correct university. No portal data has been imported. Your manual entries will stay.</p>
      <button class="primary wide" data-cmd="confirm-reset">Change university</button>
      <button class="link wide" data-cmd="close">Cancel</button>`);
  },
  'admin-reset'(id){
    const target=adminData.users.find(u=>u.id===id);
    if(!target) return;
    modal('Reset university?',`<p>Unlink the portal for ${esc(target.email)} and archive its imported records. They will leave the dashboard. Manual subjects will stay. This action is logged.</p>
      <button class="primary wide" data-cmd="confirm-reset" data-id="${esc(id)}">Reset university</button>
      <button class="link wide" data-cmd="close">Cancel</button>`);
  },
  async 'confirm-reset'(id){
    try{
      await api(id?`/admin/users/${encodeURIComponent(id)}/reset-university`:'/portal/change-university',
        {method:'POST',body:JSON.stringify({confirm:true})});
      if(!id||id===currentUser.id){
        portalForm={uni_name:'',portal_url:''};
        enrollment={}; portalReview=null; portalError=''; portalErrorCode='';
        portalPairOffer=false; portalPairing=false; portalEdit='';
        await loadFromBackend();
      }
      if(id) await loadAdmin();
      sheet.close(); render(); notify('University unlinked.');
    }catch(error){ sheet.close(); notify(error.message); }
  },
  theme(){
    const next=document.documentElement.dataset.theme==='dark'?'light':'dark';
    document.documentElement.dataset.theme=next;
    try{localStorage.setItem('unitrack-theme',next);}catch{}
    if($('.auth-theme')) $('.auth-theme').innerHTML=icon(next==='dark'?'sun':'moon');
    header(); notify(next==='dark'?'Dark mode on.':'Light mode on.');
  },
  async 'portal-confirm'(){
    if(!portalReview||portalBusy) return;
    const owner=currentUser;
    if(!$('#portal-ack')?.checked){ notify('Please tick the check box after verifying the numbers.'); return; }
    const continueAfterImport=continueToSecondPortal;
    continueToSecondPortal=false;
    portalBusy=true; render();
    try{
      await api('/portal/scrape/confirm',{method:'POST',body:JSON.stringify(
        {review_id:portalReview.review_id,acknowledge_extracted:true})});
      if(owner!==currentUser) return;
      const manual=portalReview.manual;
      const addingSecond=portalPairing;
      portalReview=null; portalError=''; portalErrorCode='';
      portalPairing=false;
      portalEdit='';
      const loaded=await loadFromBackend();
      if(owner!==currentUser) return;
      const other=Object.entries(superiorPortals).find(([,p])=>!importedPortal(p.url));
      if(loaded&&!manual&&enrollment.confirmed&&!addingSecond){
        portalBusy=false;
        if(continueAfterImport){
          // This opens the existing paired flow; it never reuses the LMS
          // credentials and cannot erase the confirmed LMS import.
          commands['add-second-portal']();
          notify('LMS import saved. Connect ERP for attendance.');
        }else{
          portalPairOffer=true;
          navigate('portal');
          notify('Import saved. Add second portal (optional), or skip for now.');
        }
      }else{
        portalPairOffer=false;
        navigate('overview');
        notify(loaded?'Reviewed data imported.':'Import saved. Refresh to load your dashboard.');
      }
    }catch(error){
      if(owner!==currentUser) return;
      portalError=error.message; portalErrorCode=error.code||'';
    }
    portalBusy=false; if(view==='portal'&&portalReview) render();
  },
  async 'portal-reject'(){
    if(!portalReview) return;
    try{ await api('/portal/scrape/reject',{method:'POST',
      body:JSON.stringify({review_id:portalReview.review_id})}); }catch{}
    portalReview=null; portalError=''; portalErrorCode='';
    render(); notify('Review discarded — nothing imported.');
  },
  profile(){
    modal('Account',profileHtml()+menuItem('page','settings','settings','Settings','Reminders, attendance and display')
      +menuItem('page','calendar','calendar','Calendar & events','Deadlines and personal events')
      +menuItem('search','','search','Search UniTrack')
      +menuItem('page','portal','link','University portal','Connect and import your data')
      +(currentUser?.role==='admin'?menuItem('page','admin','settings','Admin portal','Accounts and audit log'):'')
      +menuItem('logout','','logout','Log out'));
  },
  async logout(){
    try{ await api('/auth/logout',{method:'POST',body:'{}'}); }catch{}
    endSession();
    notify('Signed out.');
  },
  async 'admin-refresh'(){ await loadAdmin(); render(); },
  async 'admin-clear'(){
    Object.assign(adminSearch,{q:'',role:'',status:'',sort:'newest',offset:0});
    await loadAdmin(); render();
  },
  async 'admin-prev'(){
    adminSearch.offset = Math.max(0,adminSearch.offset-adminSearch.limit);
    await loadAdmin(true);
  },
  async 'admin-next'(){
    adminSearch.offset += adminSearch.limit;
    await loadAdmin(true);
  },
  async 'admin-disable'(id){ await adminSetStatus(id,'disable'); },
  async 'admin-view'(id){
    const owner=currentUser;
    try{
      const data=await api(`/admin/users/${encodeURIComponent(id)}/data`);
      if(currentUser!==owner||view!=='admin') return;
      const names=new Map(data.subjects.map(s=>[s.id,s.name]));
      const rows=(title,list)=>`<h3>${title} (${list.length})</h3>${list.map(([label,text])=>
        `<div class="menu-item"><span><strong>${esc(label)}</strong><small>${esc(text)}</small></span></div>`).join('')||empty('No records.')}`;
      modal('Student data · Read-only',`<p>${esc(data.user.display_name)} · ${esc(data.user.email)}</p>
        <p>${data.counts.subjects} subjects · ${data.counts.work_items} tasks · ${data.counts.attendance} attendance records</p>
        ${rows('Subjects',data.subjects.map(s=>[s.name,s.code||'']))}
        ${rows('Tasks',data.work_items.map(t=>[t.title,`${names.get(t.subject_id)} · ${t.kind} · ${t.status} · ${karachiStamp(new Date(t.deadline_utc)).replace('T',' ')} Asia/Karachi`]))}
        ${rows('Attendance',data.attendance.map(a=>[names.get(a.subject_id),`${a.present_classes} present out of ${a.total_classes}`]))}`);
      await loadAdmin();
    }catch(error){ notify(error.message); }
  },
  async 'admin-enable'(id){ await adminSetStatus(id,'enable'); },
  page:navigate,
  close:()=>sheet.close(),
  plan(){
    const n=dueToday().length;
    modal("Today’s plan",`<p>${fullDate(calendarToday())} · ${n} pending · Asia/Karachi</p>${agenda(calendarToday())}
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
    if(!currentUser)return;
    render();
    notify(ok?'Saved UniTrack data refreshed.'
      :dataSource==='backend'?'Could not reach the backend — showing last loaded data.'
      :'Backend unreachable — no data was changed.');
  },
  filter(id){filter=id; $('#work').innerHTML=workList();updateTrackerTabs();},
  metric(id){navigate(id==='attendance'?'attendance':'tasks',id);},
  group(id){group=id;taskWindow='';render();},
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
      notify('Backend unreachable — change not saved.'); task.done=!target; render();
      return;
    }
    try{
      await api(`/work-items/${encodeURIComponent(task.id)}/status`,{method:'POST',
        body:JSON.stringify({status:target?'submitted':'pending'})});
      await loadFromBackend(); render();
      notify(target?'Marked as submitted.':'Submission undone.');
      refreshUnread();
    }catch{
      task.done=!target;
      render();
      notify('Could not save to the backend — change undone.');
    }
  },
  course(id){
    const c=courses[id];
    modal(c.name,`<div class="detail">${courseIcon(c)}<div><strong>${c.total?percentage(c)+'% attendance':'No classes recorded yet'}</strong>
      <small>${c.total-c.present} absent · ${c.total} total</small></div>${tag(standing(c).status)}</div>${calculator(+id)}`);
  },
  prev(){selected=new Date(selected.getFullYear(),selected.getMonth()-1,1);render();},
  next(){selected=new Date(selected.getFullYear(),selected.getMonth()+1,1);render();},
  today(){selected=calendarToday();render();},
  day(id){selected=new Date(id+'T00:00:00');render();},
  event(id){
    const event=events.find(e=>e.id===id);
    const [day,hour]=event?karachiStamp(event.date).split('T'):[dateId(selected),'15:00'];
    modal(event?'Edit event':'New event',`<form id="new-event" data-id="${esc(id||'')}">
      <label>Event title<input name="title" required maxlength="70" value="${esc(event?.name||'')}" placeholder="Study session"></label>
      <label>Date<input name="date" type="date" required value="${day}"></label>
      <label>Time (Asia/Karachi)<input name="time" type="time" required value="${hour}"></label>
      <label>Details (optional)<input name="detail" maxlength="500" value="${esc(event?.detail||'')}"></label>
      ${formAlert}<button type="submit" class="primary wide">${event?'Save changes':'Add to calendar'}</button>
      ${event?`<button type="button" class="link wide short" data-cmd="delete-event" data-id="${esc(id)}">Delete event</button>`:''}</form>`);
  },
  async 'delete-event'(id){
    if(!window.confirm('Delete this calendar event?')) return;
    try{
      await api('/events/'+encodeURIComponent(id),{method:'DELETE'});
      await loadFromBackend();sheet.close();render();notify('Event deleted.');
    }catch(error){ showFieldError($('#new-event'),error); }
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
  },
  ...(typeof window.uniTrackPortal==='function'?(window.portalCommands||{}):{})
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
  if(currentUser&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){
    e.preventDefault();
    commands.search();
  }
});
document.addEventListener('input',e=>{
  if(e.target.name==='portal_url'){
    const preview=$('#portal-pair-new');
    if(preview) preview.textContent='New portal address: '+(e.target.value.trim()||'enter it above');
  }
  if(e.target.id==='absences')setAbsences(Number(e.target.value));
  if(e.target.id==='admin-q'){
    adminSearch.q = e.target.value.trim();
    adminSearch.offset = 0;
    clearTimeout(adminSearchTimer);
    adminSearchTimer = setTimeout(()=>loadAdmin(true),300);
    return;
  }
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
  if(['task-course','task-window'].includes(e.target.id)){
    if(e.target.id==='task-course')taskCourse=e.target.value;
    else taskWindow=e.target.value;
    $('#work').innerHTML=workList();
    return;
  }
  const adminField = {'admin-role':'role','admin-status':'status',
                      'admin-sort':'sort'}[e.target.id];
  if(adminField){
    adminSearch[adminField] = e.target.value;
    adminSearch.offset = 0;
    loadAdmin(true);
    return;
  }
  const key=e.target.dataset.toggle;
  if(!key)return;
  prefs[key]=e.target.checked;
  if(key==='motion'){
    try{localStorage.setItem('unitrack-motion',String(prefs.motion));}catch{}
  }
  document.body.classList.toggle('still',!prefs.motion);
  header();
  if(key!=='motion'&&dataSource==='backend'){
    const owner=currentUser;
    const offsets=[...(prefs.day?[86400]:[]),...(prefs.hours?[10800]:[])];
    api('/settings',{method:'POST',body:JSON.stringify({
      reminder_offsets_seconds:offsets,
      attendance_warnings_enabled:prefs.warning,
      new_item_alerts_enabled:prefs.newTask,
      current_courses_only:prefs.currentOnly})})
      .then(async()=>{await loadFromBackend();render();refreshUnread();})
      .catch(()=>{
        if(owner!==currentUser)return;
        prefs[key]=!e.target.checked;render();
        notify('Could not save this setting. Please try again.');
      });
  }
});
document.addEventListener('submit',e=>{
  e.preventDefault();
  const data=new FormData(e.target);
  if(e.target.id==='limit-form'){
    const previous=limit;
    limit=clampLimit(e.target.querySelector('input').valueAsNumber);
    header();
    if(dataSource!=='backend'){
      notify('Backend unreachable — limit not saved.'); limit=previous; render();
    }else{
      api('/settings',{method:'POST',body:JSON.stringify({attendance_threshold:limit/100})})
        .then(()=>{ refreshUnread(); notify('Attendance limit set to '+limit+'%.'); })
        .catch(()=>{limit=previous;header();render();
          notify('Could not save the limit to the backend — kept '+previous+'%.');});
    }
  }
  if(e.target.id==='new-event'){
    const form=e.target,id=form.dataset.id,button=form.querySelector('[type=submit]');
    const starts_at=data.get('date')+'T'+data.get('time')+'+05:00';
    button.disabled=true;
    api(id?'/events/'+encodeURIComponent(id):'/events',{method:id?'PUT':'POST',
      body:JSON.stringify({title:data.get('title'),detail:data.get('detail'),starts_at})})
      .then(async()=>{
        selected=new Date(data.get('date')+'T00:00:00');
        await loadFromBackend(); sheet.close(); render(); notify('Calendar saved.');
      }).catch(error=>showFieldError(form,error)).finally(()=>{button.disabled=false;});
  }
  if(e.target.id==='focus-form'){
    duration=Number(data.get('duration'));
    focusCourse=Number(data.get('course'));
    sheet.close();
    resetTimer();
  }
});
// ---- Same-origin backend connection ----
async function api(path,options={}){
  const token=authToken;
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),options.timeout||4000);
  try{
    const response=await fetch(path,{...options,signal:controller.signal,
      headers:{'Content-Type':'application/json',
        ...(authToken?{Authorization:'Bearer '+authToken}:{}),
        ...(options.headers||{})}});
    const payload=await response.json().catch(()=>({}));
    if(token!==authToken) throw new Error('Account changed.');
    if(!response.ok){
      if(authToken&&(response.status===401||response.status===403&&payload.error==='this account has been disabled')){
        endSession();
        notify('Session ended. Please sign in again.');
      }
      const err=new Error(payload.error||('HTTP '+response.status));
      err.code=payload.code||''; err.field=payload.field; err.status=response.status; throw err;
    }
    return payload;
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
let loadError=false;
async function loadFromBackend(){
  if(!authToken||!currentUser||currentUser.must_change_password) return false;
  const owner=currentUser;
  try{
    const [subjectsData,attendanceData,assignmentsData,settings,link,inbox,calendar]=await Promise.all([
      api('/subjects'),api('/attendance'),api('/assignments'),api('/settings'),
      api('/portal/enrollment'),api('/notifications/due'),api('/events')]);
    if(owner!==currentUser) return false;
    unreadCount=inbox.unread_count;
    events.splice(0,events.length,...calendar.events.map(e=>({
      id:e.id,name:e.title,date:new Date(e.starts_at),detail:e.detail})));
    enrollment=link;
    if(link.confirmed && (link.origins||[]).length<2) portalPairOffer=true;
    if((link.origins||[]).length>=2) portalPairOffer=false;
    if(link.university==='superior-university-pk'&&!portalForm.portal_url){
      const next=Object.values(superiorPortals).find(p=>!importedPortal(p.url))||superiorPortals.lms;
      portalForm={uni_name:'Superior University',portal_url:next.url};
    }
    const attendanceBySubject=new Map(attendanceData.subjects.map(row=>[row.subject_id,row]));
    const mappedCourses=subjectsData.subjects.map(subject=>{
      const row=attendanceBySubject.get(subject.id);
      return {id:subject.id,name:subject.name,code:subject.code||'',source:subject.source,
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
    if(typeof settings.current_courses_only==='boolean')
      prefs.currentOnly=settings.current_courses_only;
    dataSource='backend';
    lastUpdate=link.last_updated_utc?new Date(link.last_updated_utc):null;
    loadError=false;
    return true;
  }catch{
    if(owner===currentUser) loadError=true;
    return false;
  }
}
function adminUsersPath(){
  const s = adminSearch;
  const params = new URLSearchParams({sort:s.sort,limit:s.limit,offset:s.offset});
  if(s.q) params.set('q',s.q);
  if(s.role) params.set('role',s.role);
  if(s.status) params.set('status',s.status);
  return '/admin/users?'+params;
}
function paintAdminAccounts(){
  // Update only the list so the search box keeps focus while typing.
  const list = $('#admin-accounts'), pager = $('#admin-pager'),
        title = $('#admin-accounts-title');
  if(!list) { render(); return; }
  list.innerHTML = adminAccountsList();
  if(pager) pager.innerHTML = adminPager();
  if(title) title.textContent = `Accounts (${adminSearch.total})`;
}
async function loadAdmin(paintOnly=false){
  if(currentUser?.role!=='admin') return;
  try{
    const [users,audit]=await Promise.all([api(adminUsersPath()),api('/admin/audit')]);
    adminData={users:users.users,audit:audit.audit};
    adminSearch.total = users.total ?? users.users.length;
    if(view==='admin') paintOnly ? paintAdminAccounts() : render();
  }catch(error){ notify(error.message); }
}
async function adminSetStatus(id,action){
  try{
    await api(`/admin/users/${encodeURIComponent(id)}/${action}`,
      {method:'POST',body:'{}'});
    notify(action==='disable'?'Account disabled.':'Account enabled.');
    await loadAdmin();
    render();
  }catch(error){ notify(error.message); }
}
async function afterAuth(payload,isSignup=false){
  authToken=payload.token||authToken;
  currentUser=payload.user;
  sessionStorage.setItem('unitrack-token',authToken);
  authError='';
  if(currentUser.must_change_password){ view='change-password'; render(); return; }
  skeleton();
  await loadFromBackend();
  if(!currentUser) return;
  view=(isSignup||(!courses.length&&!tasks.length))?'portal':'overview';
  if(loadError)view='overview';
  render();
}
document.addEventListener('submit',async e=>{
  if(['entry','upload'].includes(e.target.id)){
    const form=e.target,button=form.querySelector('[type=submit]');
    button.disabled=true;
    try{
      if(form.id==='entry') await saveEntry(form,Object.fromEntries(new FormData(form)));
      else await previewFile(form);
    }
    finally{ button.disabled=false; }
    return;
  }
  if(e.target.matches('.portal-form') || e.target.id==='portal-form'){
    e.preventDefault();
    if(portalBusy)return;
    activePortal=e.target.dataset.portalId||'custom';
    const data=Object.fromEntries(new FormData(e.target).entries());
    e.target.elements.password.value='';
    e.target.elements.username.value='';
    portalForm={uni_name:data.uni_name||'',portal_url:data.portal_url||''};
    const owner=currentUser;
    data.uni_id=(data.uni_name||'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-+|-+$/g,'');
    if(portalPairing){
      data.pair_with_existing='true';
      data.add_second='true';
      if(data.confirm_same_university!=='true'){
        portalError='Confirm that both portal addresses belong to the same university.';
        portalErrorCode=''; render(); return;
      }
    }
    if(!data.uni_id||!data.portal_url?.trim()||!data.username?.trim()||!data.password){
      portalError=!data.uni_id?'Enter your university name.':!data.portal_url?.trim()?'Enter the portal link.':!data.username?.trim()?'Enter your portal username / email.':'Enter your portal password.';
      portalErrorCode=''; render(); return;
    }
    portalBusy=true; portalError=''; portalErrorCode=''; portalStep=0; render();
    const stepTimer=setInterval(()=>{ if(owner===currentUser&&portalStep<2){portalStep++; if(view==='portal'&&!portalReview) render();} },6000);
    try{
      const payload=await api('/portal/scrape',{method:'POST',timeout:120000,body:JSON.stringify(data)});
      if(owner!==currentUser) return;
      if(payload.route==='manual'){
        portalError=payload.message; portalErrorCode=payload.code;
      }else{
        portalStep=2; portalReview=payload.review;
        $('#toast').classList.remove('show');
        window.scrollTo(0,0);
      }
    }catch(error){
      if(owner!==currentUser) return;
      portalError=error.name==='AbortError'?'The portal took too long to answer. Nothing was imported — try again.':error.message;
      portalErrorCode=error.code||'';
    }finally{ clearInterval(stepTimer); data.password='';data.username='';if(owner===currentUser)portalBusy=false; }
    if(view!=='portal'){
      notify(portalReview?'Portal preview ready. Open Portals to review.':'Open Portals to check the import.');
      return;
    }
    render();
    if(view==='portal'&&portalError) $('.portal-alert')?.scrollIntoView({block:'center'});
    return;
  }
  if(!['login-form','signup-form','change-password-form'].includes(e.target.id)) return;
  e.preventDefault();
  const data=Object.fromEntries(new FormData(e.target).entries());
  const button=e.target.querySelector('button[type=submit]');
  button.disabled=true; button.classList.add('loading');
  try{
    if(e.target.id==='login-form')
      await afterAuth(await api('/auth/login',{method:'POST',body:JSON.stringify(data)}));
    else if(e.target.id==='signup-form')
      await afterAuth(await api('/auth/signup',{method:'POST',body:JSON.stringify(data)}),true);
    else{
      const payload=await api('/auth/change-password',{method:'POST',body:JSON.stringify(data)});
      currentUser=payload.user; authError='';
      notify('Password changed.');
      view='overview'; render();
      if(await loadFromBackend()) render();
    }
  }catch(error){
    authError=error.message;
    button.disabled=false; button.classList.remove('loading');
    e.target.querySelector('.auth-error').textContent=authError;
    e.target.querySelectorAll('input[autocomplete$="-password"]').forEach(input=>{
      input.value=''; input.type='password';
      input.nextElementSibling.innerHTML=icon('eye',18);
      input.nextElementSibling.setAttribute('aria-label','Show password');
    });
  }
});
async function boot(){
  if(typeof window.uniTrackPortal==='function'){
    currentUser={display_name:'Local profile',email:'Local browser profile'};
    view='portal';
    render();
    startPortal();
    return;
  }
  try{prefs.motion=localStorage.getItem('unitrack-motion')!=='false';}catch{}
  document.body.classList.toggle('still',!prefs.motion);
  try{
    const health=await api('/health');
    if(health.demo===true) demoLogin=health.demo_login;
  }catch{}
  if(!authToken){view=demoLogin?'login':'signup';render();return;}
  skeleton();
  try{
    await afterAuth(await api('/auth/me'));
  }catch{
    if(authToken){
      $('#screen').innerHTML=`<div class="load-error" role="alert">Couldn’t reach UniTrack. <button class="link" data-cmd="retry">Retry</button></div>`;
    }
  }
}
boot();
setInterval(tick,1000);

/* PWA: installable shell + install prompt. Registration only works in a
   secure context (HTTPS or localhost); on plain-HTTP LAN it silently
   no-ops and the app still runs in the browser tab. */
let deferredInstallPrompt = null;
window.addEventListener('beforeinstallprompt', (event) => {
  event.preventDefault();
  deferredInstallPrompt = event;
  notify('UniTrack install ho sakta hai — browser menu se "Install app" chuno.');
});
window.addEventListener('appinstalled', () => {
  deferredInstallPrompt = null;
  notify('UniTrack install ho gaya.');
});
if ('serviceWorker' in navigator && window.isSecureContext) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  });
}
