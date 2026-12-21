// The campus is built in layers so clouds, birds and the clock move independently.
function campus() {
  let seed = 812;
  const rand = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  const repeat = (count, draw) => Array.from({length: count}, (_, i) => draw(i)).join('');
  const use = (id, x, y, scale = 1) => `<use href="#${id}" transform="translate(${x} ${y}) scale(${scale})"/>`;
  function ridge(top, color, amp, offset) {
    const height = x => top + amp * Math.sin(x/66+offset) + Math.sin(x/29+offset)*9 + Math.cos(x/13)*3;
    const line = repeat(170, i => `L${i*5} ${height(i*5) - rand()*4}`);
    const trees = repeat(170, i => {
      const x=i*5, y=height(x)+3;
      return `M${x-3} ${y}l3 -${4+rand()*9}L${x+3} ${y}Z`;
    });
    return `<path fill="${color}" d="M0 285${line}V285Z ${trees}"/>`;
  }
  function leaves(x,y,r,tone) {
    const colors = [
      ['#76ac83','#92c282','#b5d989'], ['#388c73','#5fa477','#93c56c'],
      ['#1c7163','#318c70','#66ac74'], ['#0f524c','#12655a','#27816a'],
      ['#d18f4d','#eca958','#ffd06f']
    ][tone];
    return `<g transform="translate(${x} ${y}) scale(${r / 30})">
      <circle cy="4" r="29" fill="${colors[0]}"/>
      ${repeat(18,i=>{
        const a=i*0.349, cx=22*Math.cos(a), cy=22*Math.sin(a), k=rand()*6+7;
        return `<circle cx="${cx}" cy="${cy}" r="${k}" fill="${colors[cy+cx*.35<-5?1:0]}"/>`;
      })}
      <path d="M-30 -5Q-36 -19 -22 -21Q-20 -32 -9 -29Q2 -39 16 -28Q23 -27 25 -16Q17 -19 16 -13Q5 -16 4 -6Q0 -12 -8 -5Q-12 3 -22 0Q-28 2 -31 7Z" fill="${colors[1]}"/>
      ${repeat(45,()=> {
        const a=rand()*6.28, rr=rand()*31, cx=rr*Math.cos(a), cy=rr*Math.sin(a);
        return `<path d="M${cx} ${cy}q-1 -4 4 -4q1 3 -4 4" fill="${colors[cy+cx*.4<-8?2:1]}" opacity=".64"/>`;
      })}
    </g>`;
  }
  function oak(x,y,s,t) {
    return `<g transform="translate(${x} ${y}) scale(${s})">
      ${leaves(0,-72,32,t)}${leaves(23,-54,23,t)}${leaves(-19,-52,26,t)}
      <path fill="#26564a" d="M-6 1 -3 -35 -27 -58 -3 -42 1 -78 3 -44 28 -63 5 -36 7 2Z"/>
      ${leaves(-16,-76,19,t)}${leaves(16,-70,14,t)}
    </g>`;
  }
  function hall(x,width,y) {
    return `<g transform="translate(${x} ${y})">
      <rect width="${width}" height="92" fill="url(#stone)"/>
      <path d="M-5 0 12 -27H${width-11}L${width+5} 0" fill="url(#slate)"/>
      <path d="M11 -27H${width-11}" stroke="#215f60" stroke-width="3"/>
      <path d="M-6 -1H${width+6}" stroke="#184b4b" stroke-width="5"/>
      <path d="M0 4H${width}M0 45H${width}" stroke="#c6996e" stroke-width="3"/>
      <path d="M0 40H${width}" stroke="#fff2c8" stroke-width="4"/>
      ${repeat(Math.floor(width/22),i=>use('windowArch',i*22+6,11)+use('windowArch',i*22+6,54))}
      ${repeat(Math.floor((width-26)/43),i=>use('attic',i*43+17,-21))}
    </g>`;
  }
  const now = new Date();
  return `<svg class="campus" viewBox="0 0 820 270" preserveAspectRatio="none" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <linearGradient id="sky" x2="0" y2="1"><stop stop-color="#a4dfd7"/><stop offset=".48" stop-color="#f4f4ce"/><stop offset="1" stop-color="#ffce8a"/></linearGradient>
      <radialGradient id="glow"><stop stop-color="#ffda82"/><stop offset="1" stop-color="#ffe1a0" stop-opacity="0"/></radialGradient>
      <linearGradient id="stone" x2=".92" y2=".3"><stop stop-color="#ffefc5"/><stop offset=".55" stop-color="#f7cf9f"/><stop offset="1" stop-color="#eab383"/></linearGradient>
      <linearGradient id="roof" x2="0" y2="1"><stop stop-color="#16494b"/><stop offset="1" stop-color="#3c8479"/></linearGradient>
      <pattern id="slate" width="7" height="32" patternUnits="userSpaceOnUse"><rect width="7" height="32" fill="#2b6966"/><path d="M1 0V32" stroke="#54897a" stroke-width="1"/></pattern>
      <g id="cloud" fill="#fffbe1"><path d="M-5 0Q1 -4 32 -6Q39 -17 58 -15Q65 -38 86 -34Q111 -32 115 -15Q138 -18 145 -6Q172 -5 177 0Z"/><path d="M-30 6H42L14 9H-35ZM135 5H213L182 7H133Z"/></g>
      <g id="windowArch">
        <path d="M0 24V6A6 6 0 0 1 12 6V24Z" fill="#285556" stroke="#fff1cd" stroke-width="3"/>
        <path d="M2 22V7Q2 2 7 2V22" fill="#57817a"/>
        <path d="M6 1V24M0 9H12M0 16H12" stroke="#efc692" stroke-width="1.3"/>
        <path d="M-2 25H14" stroke="#b68867" stroke-width="2"/>
      </g>
      <g id="attic"><path fill="#ffdfa8" d="M0 12V4L6 -2 12 4V12"/><path d="M-2 5 6 -2 14 5" stroke="#17494c" stroke-width="3" fill="none"/><path fill="#234d51" d="M3 6h6v6H3z"/></g>
      <g id="column"><path fill="#b68564" d="M4 0H13V58H4Z"/><path fill="#fff0c6" d="M1 0H9V58H1Z"/><path stroke="#fff5d7" stroke-width="5" d="M-2 2H13M-2 57H13"/><path stroke="#dbad7e" stroke-width="2" d="M0 6H11M0 53H11"/></g>
      <g id="cypress"><path fill="currentColor" d="M0 0Q-13 0 -8 -29Q-6 -55 0 -72Q4 -68 10 -26Q14 -2 0 0"/><path fill="#153d44" opacity=".28" d="M0 -65Q15 -4 7 -2L0 0Z"/></g>
      <g id="lamp"><path d="M0 0V-43M-3 0H3M-4 -43H4" stroke="#153f40" stroke-width="3"/><path d="M-4 -43 -6 -55H6L4 -43Z" fill="#fff6be" stroke="#193a3b" stroke-width="1.5"/><path fill="#153f40" d="M-8 -54 0 -63 8 -54Z"/><circle cy="-62" r="1.8" fill="#153f40"/></g>
      <g id="bird"><path d="M0 0Q7 0 10 6Q12 1 20 -2Q14 2 10 10Q6 3 0 0" fill="#285556"/></g>
    </defs>
    <path fill="url(#sky)" d="M0 0H820V270H0z"/>
    <circle cx="354" cy="112" r="155" fill="url(#glow)"/><circle cx="354" cy="112" r="42" fill="#fffbe1"/>
    <g class="clouds" opacity=".85">${use('cloud',145,95,.86)}${use('cloud',358,112,.43)}${use('cloud',590,89,1.16)}${use('cloud',-5,66,1.3)}${use('cloud',460,56,.32)}</g>
    <g class="birds">${use('bird',277,54,.7)}${use('bird',307,40,.95)}${use('bird',325,64,.55)}${use('bird',644,35,.6)}${use('bird',672,50,.83)}</g>
    <path fill="#a1cbb0" d="M0 182 150 90 234 148 328 116 348 123 421 86 467 122 520 130 633 115 715 71 830 142V270H0Z"/>
    ${ridge(153,'#77b5a0',23,3)}${ridge(177,'#539881',21,1)}
    <g color="#4a8e71">${repeat(18,i=>use('cypress',260+i*31,214,.7+rand()*.84))}</g>
    ${hall(302,133,174)}${hall(635,156,166)}
    ${hall(389,134,147)}${hall(573,134,147)}
    <g transform="translate(548 0)">
      <path d="M0 55V9" stroke="#29534a" stroke-width="2"/>
      <path class="flag" fill="#e86f38" d="M1 11C11 5 19 20 35 11Q29 16 31 22C19 30 10 17 1 23Z"/>
      <path fill="#a87a57" d="M-19 99V63H19V99Z"/>
      <path fill="#ffdfac" d="M-17 99V64H13V99Z"/>
      ${use('windowArch',-13,69,.62)}${use('windowArch',-3,69,.62)}${use('windowArch',7,69,.62)}
      <path fill="url(#roof)" d="M-25 64Q-17 60 -14 51Q-12 42 -4 38L0 28 4 38Q13 42 14 51Q17 60 25 64Z"/>
      <path d="M-17 60Q-10 54 -10 47L-3 40" stroke="#95b596" stroke-width="2" fill="none"/>
      <path d="M-23 64H23M-26 90H26" stroke="#124347" stroke-width="4"/>
      <path d="M-24 94H24V160H-24Z" fill="#c58b62"/>
      <path d="M-24 94H17V160H-24Z" fill="url(#stone)"/>
      <path d="M-29 96H29M-29 136H29" stroke="#ffedbd" stroke-width="4"/>
      <path d="M-28 99H28M-28 139H28" stroke="#ab8061" stroke-width="2"/>
      <circle cy="117" r="16" fill="#255556"/><circle cy="117" r="13" fill="#fff4cf"/>
      ${repeat(12,i=>`<path d="M0 105v2" transform="rotate(${i*30} 0 117)" stroke="#285000"/>`)}
      <path class="clock-hand" d="M0 117v-7" stroke="#16484c" stroke-width="2" transform="rotate(${now.getHours()*30+now.getMinutes()/2} 0 117)"/>
      <path class="clock-hand" d="M0 117v-10" stroke="#16484c" stroke-width="1.6" transform="rotate(${now.getMinutes()*6} 0 117)"/>
      <path d="M-71 169 0 132 71 169V228H-71Z" fill="#a06f52"/>
      <path d="M-71 175V170H71V176Z" fill="#755947"/>
      ${use('windowArch',-15,180,2.5)}
      ${[-62,-42,-26,16,32,52].map(x=>use('column',x,169)).join('')}
      <path d="M-78 166 0 129 78 166V172H-78Z" fill="#ffedbd"/>
      <path fill="#d69c6a" d="M-56 163 0 137 56 163Z"/>
      <path d="M-80 165 0 128 80 165" stroke="#194947" stroke-width="5" fill="none"/>
      <circle cy="153" r="8" fill="#ffedbd"/><circle cy="153" r="5" fill="#b67753"/>
      ${repeat(5,i=>`<rect x="${-68-i*5}" y="${224+i*4}" width="${136+i*10}" height="4" fill="#e3b384" stroke="#fff2c5" stroke-width="1.4"/>`)}
    </g>
    <path fill="#9cba68" d="M0 232Q252 218 458 234L548 248 650 229H820V280H0Z"/>
    <path fill="#ffdda5" d="M480 244H616L690 270H352Z"/>
    <g color="#206c5a">${[348,372,456,642,721,734].map(x=>use('cypress',x,232,1+rand()*.52)).join('')}</g>
    ${oak(251,224,.84,0)}${oak(327,235,1.25,1)}${oak(405,231,.7,4)}${oak(678,231,1.15,1)}${oak(771,244,1.5,2)}
    ${use('lamp',436,247,.93)}${use('lamp',660,247,.93)}
    ${[48,148,205,272,321,378,418,460,626,687,737,813].map((x,i)=>leaves(x,258,22+rand()*29,i%3+1)).join('')}
    ${[110,198,259,325,367,715,764,813].map(x=>leaves(x,282,39,3)).join('')}
    ${leaves(807,15,76,2)}${leaves(733,-15,44,1)}${leaves(814,82,33,3)}
    <path d="M831 32Q763 47 720 13M796 40Q778 52 760 55" stroke="#245743" stroke-width="5" fill="none"/>
    ${leaves(762,5,32,2)}
  </svg>`;
}
