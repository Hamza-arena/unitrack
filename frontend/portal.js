// Loaded by the local dashboard. Only portal.py supplies the browser binding.
const portalState = {tabs:[], message:'', error:'', busy:false, review:null,
  timezone:'Asia/Karachi', dateOrder:'auto', url:'', marker:'', schedule:null, aliases:{}, headers:[],
  origins:[], addingSecond:false, sameUniversity:false};

// portal.py returns the same records that the hosted API exposes, but it does
// not have an account token or an HTTP data endpoint. Keep the mapping here so
// the local import follows the normal dashboard data shape and all screens use
// the existing renderers/helpers from app.js.
function applyBackendData(data){
  if(!data || typeof data!=='object') return;
  const attendance=Array.isArray(data.attendance)?data.attendance:[];
  const attendanceBySubject=new Map(attendance.map(row=>[String(row.subject_id),row]));
  const rawSubjects=Array.isArray(data.subjects)?data.subjects:[];
  const rawAssignments=Array.isArray(data.assignments)?data.assignments:[];
  const subjects=[...rawSubjects];
  const known=new Set(subjects.map(row=>String(row.id)));
  attendance.forEach(row=>{
    const id=String(row.subject_id||'');
    if(id && !known.has(id)){
      subjects.push({id,name:row.subject_name||id,code:'',source:row.source||'portal'});
      known.add(id);
    }
  });
  rawAssignments.forEach(item=>{
    const id=String(item.subject_id||'');
    if(id && !known.has(id)){
      subjects.push({id,name:item.subject_name||id,code:'',source:item.source||'portal'});
      known.add(id);
    }
  });
  const mappedCourses=subjects.map(subject=>{
    const row=attendanceBySubject.get(String(subject.id));
    return {id:String(subject.id),name:subject.name||String(subject.id),code:subject.code||'',
      source:subject.source||'portal',...courseStyle(subject.name||subject.id),
      present:Number(row?.present_classes)||0,total:Number(row?.total_classes)||0};
  });
  const courseById=new Map(mappedCourses.map(course=>[String(course.id),course]));
  const mappedTasks=rawAssignments.map(item=>{
    const due=new Date(item.deadline_utc||item.deadline_local||item.deadline);
    if(Number.isNaN(due.getTime())) return null;
    const course=courseById.get(String(item.subject_id))||{
      id:String(item.subject_id||item.subject_name||'portal'),name:item.subject_name||'Portal task',code:'',
      ...courseStyle(item.subject_name||'Portal task'),present:0,total:0};
    return {id:item.id||item.external_id||`${course.id}-${item.title||'task'}`,course,
      title:item.title||'Untitled task',type:item.kind==='quiz'?'Quiz':'Assignment',due,
      done:item.status==='submitted'||item.stored_status==='submitted',
      missed:item.status==='missed',description:item.description||''};
  }).filter(Boolean);
  courses=mappedCourses;
  tasks=mappedTasks;
  recomputeEnrolled();
  if(data.last_updated_utc){
    const updated=new Date(data.last_updated_utc);
    if(!Number.isNaN(updated.getTime())) lastUpdate=updated;
  }
  if(typeof data.timezone==='string') portalState.timezone=data.timezone;
  if(typeof dataSource!=='undefined') dataSource='backend';
}

function portalRefresh(){
  const p=portalState;
  return `<button class="updated" data-cmd="${p.connected?'portal-sync':'portal-view'}" ${p.busy?'disabled':''}>
    ${icon('refresh',15)} ${p.connected?'Sync now':'University portal'}${p.last?' · '+shortDate(new Date(p.last))+' '+calendarTime(new Date(p.last)):''}</button>`;
}
function portalSummary(){
  const p=portalState;
  return `<section class="card"><h2>University portal ${esc(p.account||'')}</h2>
    <p class="demo-note">${esc(p.error||p.message||'Sign in to refresh your courses.')}</p>
    <button class="link wide" data-go="portal">Manage connection ${icon('arrow',17)}</button></section>`;
}
function portalResults(){
  const r=portalState.review;
  if(!r) return `<div class="portal-empty">${icon('cap',46)}
    <h2>${portalState.last?'Welcome back':'Your courses in one place'}</h2>
    <p>${portalState.last?'Sign in to refresh your courses. UniTrack opens your dashboard when your student ID and saved layout match.':'After sign-in, check your courses, tasks and attendance once. UniTrack can then refresh them on future sign-ins.'}</p></div>`;
  const table=(label,head,rows)=>rows.length?`<h3>${label} · ${rows.length}</h3>
    <div class="portal-scroll"><table><thead><tr>${head.map(h=>`<th>${esc(h)}</th>`).join('')}</tr></thead>
    <tbody>${rows.map(row=>`<tr>${row.map(cell=>`<td>${esc(cell)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`:'';
  return `<h2>Review before importing ${esc(portalState.account||'')}</h2>
    <p>${r.reused?'Using saved rules':'New parsing rules'} · ${esc(r.timezone)}</p>
    ${r.features.length?`<p class="note">Page labels detected · ${esc(r.features.join(', '))}. Only the rows below will be imported.</p>`:''}
    ${table('Courses',['Code','Name'],r.subjects)}
    ${table('Tasks',['Course','Title','Type','Status','Due'],r.tasks)}
    ${table('Attendance',['Course','Present','Total'],r.attendance)}
    ${r.notes.map(note=>`<p class="portal-warning">${esc(note)}</p>`).join('')}
    <p>Check the account, dates, task types and attendance against your portal. Later syncs update matching records, including local task statuses.</p>
    <button class="primary wide" data-cmd="portal-confirm">Confirm and import ${icon('check',17)}</button>`;
}
function localPortalPage(){
  const p=portalState;
  const caption=p.demo?'Offline demo · Changes last until you close this window.':
    'Local profile · '+esc(p.profile||'')+' · Only use your own account on a portal that permits this access.';
  return `${pageTitle('University portal',caption,p.connected?'<button class="link" data-go="overview">Open dashboard '+icon('arrow',16)+'</button>':'')}
    <div class="portal-feedback ${p.error?'portal-error':''}" role="status">${esc(p.signing?'Complete sign-in in the university window. UniTrack will return here automatically.':p.busy?'Working…':p.error||p.message)}${p.signing?'<button class="link" data-cmd="portal-cancel">Stop and choose pages manually</button>':''}</div>
    <div class="two-cols portal-columns">
    <section class="card">
      <h2>${p.connected?'University account':'Sign in with your university'}</h2>
      <p>Enter your password and any verification codes only on your university’s website. UniTrack reads visible student details, tasks and attendance after sign-in.</p>
      ${p.demo?'':`<label>University home address<input id="portal-url" type="url" value="${esc(p.url)}" placeholder="https://lms.example.edu" autocomplete="off"></label>`}
      ${p.connected?`<button class="link wide" data-cmd="portal-logout">End university session</button>
        ${p.origins.length>1?`<button class="primary wide" data-cmd="portal-login">Sync another linked portal ${icon('arrow',17)}</button>`:''}
        ${p.origins.length<2?`<button class="primary wide" data-cmd="portal-add-second">Add second portal (optional)</button>`:''}`:
        `${p.addingSecond?'':`<button class="primary wide" data-cmd="portal-login" ${p.busy?'disabled':''}>${p.demo?'Sign in to sample university':'Sign in & sync'} ${icon('arrow',17)}</button>`}
        ${p.origins.length===1?`<button class="link wide" data-cmd="portal-add-second">Add second portal (optional)</button>`:''}`}
      ${p.addingSecond?`<div class="portal-pair-confirm" role="group" aria-labelledby="portal-pair-title">
        <strong id="portal-pair-title">Confirm the linked university</strong>
        <ul>${p.origins.slice(0,2).map(origin=>`<li>${esc(origin)}</li>`).join('')}<li id="portal-pair-new">New portal address: enter it above</li></ul>
        <label><input id="portal-same-university" type="checkbox" ${p.sameUniversity?'checked':''}>
          I confirm these portal addresses belong to the same university.</label>
        <button class="primary wide" data-cmd="portal-login" ${p.busy?'disabled':''}>Connect second portal ${icon('arrow',17)}</button>
      </div>`:''}
      <details class="portal-aliases portal-manual" ${p.manual?'open':''}><summary>Manual setup &amp; column options</summary>
      <p>Use this if your portal needs a different date format or the data pages were not found.</p>
      <button class="link" data-cmd="portal-open">Open a portal tab ${icon('arrow',17)}</button>
      <div class="section-head"><h2>Choose pages</h2><button class="link" data-cmd="portal-tabs">${icon('refresh',16)} List tabs</button></div>
      ${p.tabs.length?p.tabs.map(t=>`<label class="portal-tab"><input type="checkbox" name="portal-tab" value="${esc(t.key)}" ${t.checked?'checked':''}> Tab ${esc(t.key)} · ${esc(t.origin)}</label>`).join(''):
        '<p>Use List tabs after login. Select only read-only pages from one portal. Sync will revisit those pages.</p>'}
      <div class="pair"><label>Portal time zone<input id="portal-zone" value="${esc(p.timezone)}"></label>
      <label>Date order<select id="portal-order">${[['auto','Detect'],['dmy','Day first'],['mdy','Month first']].map(([value,label])=>`<option value="${value}" ${value===p.dateOrder?'selected':''}>${label}</option>`).join('')}</select></label></div>
      <label>Visible student ID ${p.requiresMarker?'(required)':'(optional)'}<input id="portal-marker" autocomplete="off" value="${esc(p.marker)}" placeholder="${p.demo?'DEMO-01':'As shown on each page'}"></label>
      <small>Required for automatic sync. Use the same ID on every selected page and future sign-in. Never enter a password or OTP.</small>
      <details class="portal-aliases portal-fields" ${p.mappingOpen?'open':''}><summary>Custom column names</summary>
        <p>For unfamiliar layouts, enter the exact heading next to its meaning. Leave recognised fields blank. Rules are saved when you confirm.</p>
        <div class="pair">${p.headers.map(h=>`<label>${esc(h)}<input data-field="${esc(h)}" value="${esc(p.aliases[h]||'')}" maxlength="60" placeholder="Detect"></label>`).join('')}</div>
      </details>
      <button class="primary wide" data-cmd="portal-preview" ${p.tabs.length?'':'disabled'}>Scan selected tabs</button>
      </details>
    </section>
    <section class="card portal-results">
      ${p.connected?`<h2>Portal connected</h2>
        <p>Keep your university tabs open and signed in for updates. Closing UniTrack ends this browser session.</p>
        ${portalRefresh()}
        ${p.canSchedule?`<label class="setting"><span><strong>Sync every 30 minutes</strong><small>Stops if a page changes or your session expires.</small></span>
        <input id="portal-auto" type="checkbox" ${p.schedule?'checked':''}></label>`:'<p>To enable automatic sync, scan with a visible student ID.</p>'}
        <button class="primary wide" data-go="overview">View dashboard ${icon('arrow',17)}</button>`:portalResults()}
    </section></div>`;
}
function readPortalForm(){
  const p=portalState;
  if(!$('#portal-zone')) return;
  p.url=$('#portal-url')?.value||'';
  p.timezone=$('#portal-zone').value;
  p.dateOrder=$('#portal-order').value;
  p.marker=$('#portal-marker').value;
  p.manual=$('.portal-manual').open;
  p.mappingOpen=$('.portal-fields').open;
  p.aliases=Object.fromEntries([...document.querySelectorAll('[data-field]')].map(el=>[el.dataset.field,el.value]));
  const checked=new Set([...document.querySelectorAll('[name=portal-tab]:checked')].map(c=>c.value));
  p.tabs.forEach(t=>t.checked=checked.has(t.key));
}
function schedulePortal(enabled){
  clearInterval(portalState.schedule);
  portalState.schedule=enabled?setInterval(()=>portalAction('sync'),30*60*1000):null;
}
document.addEventListener('change',event=>{
  if(event.target.id==='portal-auto') schedulePortal(event.target.checked);
  if(event.target.id==='portal-same-university') portalState.sameUniversity=event.target.checked;
});
document.addEventListener('input',event=>{
  if(!event.target.closest('.portal-columns') || event.target.id==='portal-auto') return;
  readPortalForm();
  if(portalState.review){
    portalState.review=null;
    $('.portal-results').innerHTML=portalResults();
  }
});
async function portalAction(command){
  const p=portalState;
  if(p.busy) return;
  readPortalForm();
  p.busy=true;
  p.error=p.message='';
  if(command==='login'){
    schedulePortal(false);
    Object.assign(p,{connected:false,review:null,account:'',signing:true,manual:false,tabs:[]});
    render();
  }
  if(command==='preview'||command==='tabs') p.review=null;
  if(command==='preview'){ schedulePortal(false); p.connected=false; }
  const args={url:p.url,tabs:p.tabs.filter(t=>t.checked).map(t=>t.key),aliases:p.aliases,
    timezone:p.timezone,dateOrder:p.dateOrder,marker:p.marker};
  if(command==='login' && p.addingSecond){
    if(!p.sameUniversity){
      p.busy=false; p.error='Confirm that both portal addresses belong to the same university.';
      render(); return;
    }
    args.add_second=true;
    args.confirm_same_university=true;
  }
  if(view==='portal'){
    if(!p.signing) $('.portal-feedback').textContent=command==='sync'?'Refreshing portal pages…':'Working…';
    $('.portal-columns').inert=true;
  }
  try{
    const {dashboard,...result}=await window.uniTrackPortal(command,args);
    if(result.error) throw new Error(result.error);
    if(command==='logout'){
      schedulePortal(false);
      location.reload();
      return;
    }else if(command==='tabs'){
      p.tabs=result.tabs.map(t=>({...t,checked:result.tabs.length===1}));
      p.message=p.tabs.length?'Select the pages you want to scan.':'Open your portal and finish signing in first.';
    }else if(command==='preview'||result.preview){
      p.review=result.preview||result;
      p.fromLogin=!!result.preview;
      p.account=result.account||'';
      if(result.url) p.url=result.url;
      p.message='Preview ready. Check the rows and confirm to save.';
    }else{
      if(command!=='open') Object.assign(p,result);
      if(command==='open') p.message='After signing in, return here and click List tabs.';
      if(command==='login') p.addingSecond=false;
      if(result.import){
        p.review=null;
        const info=result.import;
        p.message=`Synced · ${info.items_created} new tasks · ${info.items_updated} updated · ${info.attendance_updated} attendance records`;
      }
      if(dashboard) applyBackendData(dashboard);
      if(result.import && (command==='login'||command==='confirm'&&p.fromLogin)){
        p.fromLogin=false;
        navigate('overview');
      }
    }
  }catch(error){
    p.error=error.message;
    if(command==='login') p.manual=true;
    if(['sync','confirm'].includes(command)){
      p.connected=false; p.review=null; schedulePortal(false);
      p.error+=' Previous records kept.';
    }
  }finally{
    p.busy=p.signing=false;
    render();
    if(view!=='portal' && (p.error||p.message)) notify(p.error||p.message);
  }
}
const portalCommands={
  'portal-view':()=>navigate('portal'),
  'portal-cancel':()=>window.uniTrackPortal('cancel'),
  'portal-add-second':()=>{portalState.addingSecond=true; portalState.sameUniversity=false; portalState.error=''; render();},
  ...Object.fromEntries(['login','logout','open','tabs','preview','confirm','sync'].map(key=>['portal-'+key,()=>portalAction(key)]))
};
function startPortal(){portalAction('status');}

// app.js uses these only when portal.py has installed its private binding.
// The normal hosted dashboard keeps using its account-scoped HTTP flow.
window.localPortalPage=localPortalPage;
window.portalCommands=portalCommands;
