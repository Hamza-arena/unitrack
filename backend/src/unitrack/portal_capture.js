// Inspect the chosen university only. No form values, raw HTML or query
// strings leave this page. Discovery suggests academic navigation paths.
({roles, expected, marker, aliases={}, probe=false, checkedLanding=false}) => {
  const fail = error => ({error});
  if (location.href !== expected) return fail('This tab moved. Select the page again.');
  const visible = el => el.getClientRects().length > 0 &&
    getComputedStyle(el).visibility === 'visible' && !el.closest('[hidden],[aria-hidden=true]');
  const all = selector => Array.from(document.querySelectorAll(selector)).filter(visible);
  if (!document.body || document.readyState==='loading') return {loading:true};
  if (all('input[type=password],input[autocomplete=one-time-code],input[name*=captcha i],input[name=otp i],.g-recaptcha,.h-captcha,.cf-turnstile,iframe[src*=captcha i]').length ||
      /enter (?:the |your )?(?:otp|one.time (?:password|code)|captcha)|verify you are human|session (?:has )?expired/i.test(document.body.innerText))
    return probe ? {login:true} : fail('Login or verification required. Complete it yourself and reopen the data page.');
  const body = document.body.innerText;
  const ids = new Set();
  const pattern = /\b(?:student\s*(?:id|number|no\.?)|roll\s*(?:number|no\.?)|registration\s*(?:number|no\.?)|reg\.?\s*no\.?)\s*[:#-]?\s*([A-Z0-9][A-Z0-9./_-]{2,79})(?=\s|$|[),;])/gi;
  for(const match of body.matchAll(pattern)) {
    if (/\d/.test(match[1])) ids.add(match[1]);
  }
  if (ids.size > 1) return fail('Multiple student IDs detected. Choose your personal summary.');
  const student = [...ids][0] || '';
  if (marker && (student ? student !== marker : !checkedLanding && !body.split(/\s+/).includes(marker)))
    return fail('Your student identifier is missing. Check the account and selected pages.');
  if (all('[aria-busy=true],progress:not([value])').length) return {loading:true};

  const features = new Set();
  const names = {
    Assignments:/\b(assignments?|tasks?|homework|coursework)\b/i,
    Quizzes:/\b(quizzes|quiz|tests?)\b/i, Attendance:/\battendance\b/i,
    Grades:/\b(grades?|marks?|results?|transcript)\b/i,
    Timetable:/\b(timetable|time table|schedule)\b/i,
    Exams:/\b(exams?|examinations?)\b/i, Announcements:/\bannouncements?\b/i
  };
  for (const link of all('a,button,h1,h2,h3,[role=tab]')) {
    for (const [name, pattern] of Object.entries(names))
      if (pattern.test(link.innerText)) features.add(name);
  }
  const clean = text => text.replace(/\s+/g,' ').trim();
  const normal = text => clean(text.toLowerCase().replaceAll('%',' percent ').replace(/[^a-z0-9]+/g,' '));
  const labels = new Map(Object.entries(aliases).map(([canonical, label]) => [label,canonical]));
  const kinds = new Set();
  const tables = [];
  let size = 0;
  function add(rows) {
    if (rows.some(row => row.some(value => value.length > 512))) throw Error();
    size += JSON.stringify(rows).length;
    if (size > 1500000 || tables.length >= 12) throw Error();
    tables.push(rows);
  }
  for (const table of all('table')) {
    const rows = Array.from(table.rows).filter(visible);
    const cells = row => Array.from(row.cells).filter(visible);
    if (!rows.length) continue;
    const header = cells(rows[0]).map(cell =>
      labels.get(clean(cell.innerText.toLowerCase())) || normal(cell.innerText));
    const fields = header.map(h => Object.hasOwn(roles,h) ? roles[h] : null);
    // Many ERPs pair "Course Code" with a second "Course" (display name).
    if (fields.filter(f => f==='subject').length === 2 && !fields.includes('subject_name')
        && header.some(h => h.endsWith(' code'))) {
      const index = header.findIndex(h => ['course','subject','module'].includes(h));
      if (index >= 0) { fields[index]='subject_name'; header[index]='course name'; }
    }
    const has = role => fields.includes(role);
    const work = has('title') && has('deadline');
    const attendance = has('total') && (has('present') || has('absent'));
    if (!work && !attendance) continue;
    if (probe) {
      if (rows.length > 1) kinds.add(work ? 'work' : 'attendance');
      continue;
    }
    if (work && attendance) return fail('Use separate task and attendance tables.');
    if (!has('subject') && !has('subject_name')) return fail('A course name or code is required in each row.');
    if (rows.length === 1) return {loading:true};
    if (rows.length > 3001 || header.length > 100) return fail('Table too large. Filter to one semester.');
    const wanted = attendance ? ['subject','subject_name','total','present','absent','percentage']
                              : ['subject','subject_name','title','kind','status','external_id','deadline'];
    if (wanted.some(role => fields.filter(f => f===role).length > 1))
      return fail('More than one column matches a field. Choose a simpler summary table.');
    const result = [header.map((h,i) => wanted.includes(fields[i]) ? h : '')];
    for (const row of rows.slice(1)) {
      const cols = cells(row);
      if (cols.length !== header.length || cols.some(c => c.colSpan !== 1 || c.rowSpan !== 1))
        return fail('A table has merged or incomplete rows. Select a complete summary.');
      result.push(cols.map((c,i) => wanted.includes(fields[i]) ? clean(c.innerText) : ''));
    }
    add(result);
  }
  const cards = all('[data-work][data-course-ref]');
  if (probe) {
    if (cards.length) kinds.add('work');
    const links = [];
    for (const a of all('a[href]:not([download])')) {
      if (a.origin !== location.origin || a.search || a.hash || a.username || a.password) continue;
      const name = normal(a.innerText);
      const match = name.match(/^(?:my |view |student )?(tasks?|assignments?|quizzes|coursework|deadlines|attendance)(?: summary| report| list| records)?$/);
      if (!match || a.pathname === location.pathname) continue;
      links.push({kind:match[1]==='attendance'?'attendance':'work', path:a.pathname});
      if (links.length >= 12) break;
    }
    return {student, kinds:[...kinds], links, signedIn:/\b(?:sign out|log ?out)\b/i.test(body)};
  }
  if (cards.length) {
    const courses = new Map(all('[data-course][data-name]').map(el => [el.dataset.course,el.dataset.name]));
    const rows = [['id','course code','course name','title','type','status','deadline']];
    for (const card of cards) {
      const d = card.dataset;
      const due = clean(card.innerText).match(/Due:\s*(.+)$/i);
      if (!due || !d.title || !d.kind || !courses.has(d.courseRef))
        return fail('A course card has an incomplete task or deadline.');
      rows.push([d.work,d.courseRef,courses.get(d.courseRef),d.title,d.kind,d.status||'pending',due[1]]);
    }
    add(rows);
  }
  return {tables, features:[...features]};
}
