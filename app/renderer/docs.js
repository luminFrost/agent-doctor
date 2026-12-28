// 문서 관리 화면: 저장 위치 확인 · 정리 결과 · 문서마다 역할과 맞지 않는 내용. app.js보다 먼저 읽히고, app.js의 도구는 부를 때 쓴다.
let DC = null;            // docs.py가 준 것
let dcSent = false;       // 정리하러 Claude Code를 열었나: 돌아오면 사본과 견준다
const DC_FEW = 5;         // 문서마다 바로 보일 내용
const DC_ROLE = {         // 역할: [이름, 있어야 할 것]
  global: ['전역 규칙', '모든 프로젝트에서 지킬 것과 하지 말 것'],
  project: ['프로젝트 규칙', '이 프로젝트에서만 지킬 것과 하지 말 것'],
  task: ['작업별 규칙', '특정 폴더나 작업에서만 지킬 것'],
  skill: ['skill', '한 가지 작업의 절차'],
  agent: ['agent', '그 agent의 역할과 지킬 것'],
  command: ['명령', '그 명령이 할 일'],
  hook: ['hook', '실행할 코드'],
  loose: ['읽히지 않음', 'Claude가 저절로 읽지 않는 문서'],
  note: ['안내·이력', '설명, 날짜, 까닭'],
};
const DC_WHY = {          // 맞지 않는 까닭: [이름, 갈 곳]
  hist: ['이력', () => '이력 문서로 옮기고 규칙만 남기기'],
  both: ['전역에 있음', () => '전역 규칙에 이미 있으니 여기서 빼기'],
  down: ['프로젝트 규칙', (b) => `${b.more} 프로젝트의 규칙으로 옮기기`],
  up: ['전역 후보', (b) => `${b.more}에 똑같이 있음. 전역 규칙 한 곳으로 모을지 보기`],
};
const DC_RULES = ['global', 'project', 'task'];
const dcOk = (v) => !!v && Array.isArray(v.docs) && typeof v.limit === 'number';
const dcRole = (d) => (d.role === 'loose' && d.pick ? d.pick : d.role);
const dcNeed = (d) => (d.role === 'loose' ? d.pick !== 'note' : !!d.bad.length || d.long);
const dcName = (d) => { const p = d.path.split('/'); return p[p.length - 1] === 'SKILL.md' ? p.slice(-2).join('/') : p[p.length - 1]; };
const dcAt = (d) => (d.dir ? d.dir.split('/').pop() : '모든 프로젝트');
const dcSize = (d) => `${nf(d.lines)}줄, ${nf(d.chars)}자`;
const dcTodo = () => (DC ? DC.docs.filter(dcNeed) : []);
const dcPlaceOn = () => !!(KP && KP.place && KP.place.limit);
const dcPlaceWired = () => ['PreToolUse', 'UserPromptSubmit'].every((e) => KP.wired.includes(e));

// 정리를 맡기는 말. 내용이 이 문서에 맞는지가 먼저, 옮기고 줄이는 것은 그다음
function dcAsk(d) {
  const [name, what] = DC_ROLE[dcRole(d)];
  const found = d.bad.map((b) => `- ${b.line}번째 줄: ${DC_WHY[b.why][0]} — ${DC_WHY[b.why][1](b)}`).join('\n');
  return `${d.path} 문서를 정리하려고 해. 이 문서의 역할은 "${name}"(${what})이고, 적용 범위: ${dcAt(d)}.\n\n`
    + '1. 먼저 내용마다 이 문서에 있는 게 맞는지 판정해서 표로 보여 줘(내용, 판정, 까닭, 갈 곳). 아직 고치지 마.\n'
    + '   - 모든 프로젝트에서 지킬 것: 전역 규칙(~/.claude/CLAUDE.md)\n   - 이 프로젝트에서만 지킬 것: 프로젝트 규칙\n   - 특정 폴더나 작업에서만 지킬 것: .claude/rules의 paths 또는 skill\n   - 날짜, 지적받은 일, 바꾼 까닭, 작업 내역: 규칙 문서가 아닌 이력 문서\n   - 사용법과 긴 설명: 안내 문서\n'
    + '2. 내가 확인하면 그대로 옮겨 줘. 옮길 곳에 같은 뜻이 이미 있으면 하나만 남겨. 규칙과 이력이 한 줄에 섞였으면 규칙은 남기고 이력만 옮겨.\n'
    + `3. 마지막에 남은 문장을 짧게 다듬어 줘.${DC_RULES.includes(dcRole(d)) ? ` 목표는 ${nf(DC.limit)}자 이하지만, 지킬 규칙을 빼면서까지 줄이지는 마.` : ''}\n4. 끝나면 지운 규칙이 있는지 알려 줘.`
    + (found ? `\n\n앱이 먼저 찾은 것(틀릴 수 있으니 다시 봐 줘):\n${found}` : '');
}
const dcLinkAsk = (d) => `${d.path} 문서를 Claude Code가 저절로 읽지 않고 있어. 이 문서를 "${DC_ROLE[d.pick][0]}"(${DC_ROLE[d.pick][1]})로 쓰려고 해. 내용이 그 역할에 맞는지 먼저 보고, 규칙 문서에서 @로 이어 읽게 할지 .claude/rules로 옮길지 까닭과 함께 보여 준 뒤, 내가 확인하면 바꿔 줘.`;
const dcBackAsk = (x) => `정리하기 전으로 되돌려 줘. 사본 ${x.copy} 의 내용을 ${x.path} 에 그대로 넣으면 돼. 지금 내용과 무엇이 다른지 먼저 보여 줘.`;
const dcLostAsk = (x) => `${x.path} 문서를 정리하면서 사라진 것 같은 규칙이 있어. 다른 문서에 있는지 먼저 찾아보고, 없으면 어느 문서에 다시 넣는 게 맞는지 보여 준 뒤 내가 확인하면 넣어 줘.\n\n${x.lost.map((l) => `- ${l.text}`).join('\n')}`;

function dcCard(d, i) {
  const [name, what] = DC_ROLE[dcRole(d)];
  const tip = (b) => (b ? DC_WHY[b.why][1](b) : '');
  const rows = (xs) => xs.map((b, n) => `<tr><td><span class="tagk ${b.why === 'hist' ? 'some' : 'use'}">${DC_WHY[b.why][0]}</span></td><td>${esc(b.text.replace(/\*\*/g, ''))} <span class="muted small">${nf(b.line)}번째 줄</span></td><td>${tip(b) === tip(xs[n - 1]) ? '' : esc(tip(b))}</td></tr>`).join('');
  const table = (xs) => `<table class="dct"><thead><tr><th>판정</th><th>내용</th><th>제안</th></tr></thead><tbody>${rows(xs)}</tbody></table>`;
  const long = d.long ? `<p class="small">${DC_RULES.includes(d.role) ? `상한 ${nf(DC.limit)}자를 넘습니다. ` : '500줄을 넘습니다. '}길이보다 먼저, 이 문서에 맞는 내용인지 보세요.</p>` : '';
  const pick = d.role === 'loose' ? `<p class="small">Claude Code가 저절로 읽지 않습니다. 어떤 문서인지 정해 주세요.</p><p class="row">${['global', 'project', 'task', 'note'].map((r) => `<button class="btn g" data-dc="role" data-r="${r}"${d.pick === r ? ' aria-pressed="true"' : ''}>${DC_ROLE[r][0]}</button>`).join('')}</p>` : '';
  const btn = !dcNeed(d) ? '' : d.role !== 'loose' ? '<button class="btn" data-dc="tidy">Claude Code로 정리</button>' : d.pick ? '<button class="btn" data-dc="link">Claude Code로 연결</button>' : '';
  return `<article class="rp dc" data-i="${i}"><h3>${esc(dcName(d))}<span class="tagk ${d.role === 'loose' ? 'bad' : 'good'}">${name}</span></h3><p class="muted small">${esc(dcAt(d))}에 적용 · ${dcSize(d)} · ${esc(tilde(d.path))}</p>${d.role === 'loose' ? '' : `<p class="small">있어야 할 것: ${what}</p>`}${pick}${long}`
    + `${d.bad.length ? table(d.bad.slice(0, DC_FEW)) : ''}${d.bad.length > DC_FEW ? `<details><summary>나머지 ${nf(d.bad.length - DC_FEW)}줄 보기</summary>${table(d.bad.slice(DC_FEW))}</details>` : ''}<div class="row">${btn}<button class="btn g" data-dc="open">문서 열기</button></div></article>`;
}
function dcDone() {      // 정리한 결과: 줄어든 양과 사라진 것 같은 규칙
  const x = DC && DC.done;
  return x ? x.docs.map((d, i) => `<article class="rp" data-i="${i}"><h3>${esc(d.path.split('/').slice(-2).join('/'))}</h3><p><b>${nf(d.before)}자 → ${nf(d.after)}자</b> · 남음 ${nf(d.kept)}줄, 옮김 ${nf(d.moved)}줄, 뺀 이력 ${nf(d.hist)}줄</p>${d.lost.length ? `<p class="small bad">다른 문서에서 찾지 못한 내용이 ${nf(d.lost.length)}줄 있습니다. 표현을 많이 바꾼 것일 수도 있으니 확인하세요.</p>${d.lost.map((l) => `<blockquote>${esc(l.text)}</blockquote>`).join('')}` : '<p class="small">사라진 규칙이 없습니다.</p>'}<div class="row">${d.lost.length ? '<button class="btn" data-dd="lost">Claude Code로 확인</button>' : ''}<button class="btn g" data-dd="back">Claude Code로 되돌리기</button></div></article>`).join('') + '<div class="row"><button class="btn g" data-dd="done">결과 닫기</button></div>' : '';
}
function dcPlace() {
  if (!KP || !KP.place) return '<div class="note">홈에서 <b>지금 검사</b>를 먼저 누르세요.</div>';
  const p = KP.place;
  const on = !!p.limit;
  const st = !on ? '' : dcPlaceWired() ? `<p class="kon">켜짐${p.said ? ` · 자리를 먼저 정하게 한 것 ${nf(p.said)}번` : ''}${p.blocked ? ` · 막음 ${nf(p.blocked)}번` : ''}</p>` : '<p class="small bad">켰지만 아직 Claude Code 설정에 걸리지 않아 동작하지 않습니다.</p>';
  return `<article class="rp"><h3>저장 위치 확인</h3><p>“기억해줘”, “적용해줘”라고 하면 Claude가 저장하기 전에 <b>전역인지 프로젝트인지, 규칙인지 별도 문서인지</b> 먼저 정하게 합니다. 규칙 문서에 이력을 적거나 상한을 넘겨 늘리면 막습니다.</p>${st}`
    + `<p class="row">상한 ${p.limits.map((n) => `<button class="btn g" data-dp="${n}" aria-pressed="${on ? p.limit === n : n === DC_LIMIT}">${nf(n)}자</button>`).join('')}</p><p class="muted small">상한은 규칙 문서에만 적용합니다. 터미널 명령으로 파일을 고치는 것은 막지 못합니다.</p>`
    + `<div class="row">${!on ? '<button class="btn" data-dp="on">켜기</button>' : `${dcPlaceWired() ? '' : '<button class="btn" data-dp="hook">Claude Code로 마저 걸기</button>'}<button class="btn g" data-dp="0">끄기</button>`}</div></article>`;
}
let DC_LIMIT = 1000;      // 켜기 전에 골라 둔 상한
function renderDocs() {
  const todo = dcTodo();
  $('#dc-top').innerHTML = !DC ? '<div class="note">아직 본 것이 없습니다. 홈에서 <b>지금 검사</b>를 누르면 이 PC 안에서 봅니다. 사용량은 들지 않습니다.</div>'
    : `<div class="kh ${todo.length ? 'warn' : 'good'}"><b>${todo.length ? `문서 ${nf(DC.docs.length)}개 중 ${nf(todo.length)}개를 확인하세요` : `문서 ${nf(DC.docs.length)}개에서 자리가 맞지 않는 내용을 찾지 못했습니다`}</b><span>앱은 이력, 겹친 규칙처럼 분명한 것만 찾습니다. 뜻을 봐야 하는 판정은 정리할 때 Claude가 합니다.</span></div>`;
  $('#dc-place').innerHTML = dcPlace();
  $('#dc-done-box').hidden = !(DC && DC.done);
  $('#dc-done').innerHTML = dcDone();
  const all = DC ? DC.docs.map((d, i) => [d, i]) : [];
  const card = ([d, i]) => dcCard(d, i);
  const rest = all.filter(([d]) => !dcNeed(d));
  $('#dc-list').innerHTML = all.filter(([d]) => dcNeed(d)).map(card).join('') + (rest.length ? `<details class="krest"><summary>확인할 것이 없는 문서 ${nf(rest.length)}개</summary>${rest.map(card).join('')}</details>` : '');
}
function dcTask() {      // 홈의 추천 작업에 넣을 것 하나
  const more = [['자세히', () => go('docs')]];
  if (dcPlaceOn() && !dcPlaceWired()) return { k: 'dcplace', t: '저장 위치 확인을 마저 켤까요?', why: '켜기는 했지만 Claude Code 설정에 아직 걸리지 않아 동작하지 않습니다.', act: ['Claude Code로 마저 걸기', kpOpenHook], more };
  if (!DC) return null;
  const lost = DC.done ? DC.done.docs.find((x) => x.lost.length) : null;
  if (lost) return { k: `dclost|${DC.done.at}`, t: '정리하면서 사라진 것 같은 규칙이 있습니다', why: `${lost.path.split('/').pop()}에서 ${nf(lost.lost.length)}줄을 다른 문서에서 찾지 못했습니다.`, act: ['확인하기', () => go('docs')], more: [] };
  const d = DC.docs.filter((x) => x.role !== 'hook' && x.bad.length).sort((a, b) => DC_RULES.includes(b.role) - DC_RULES.includes(a.role) || b.bad.length - a.bad.length)[0];
  if (!d) return null;
  const n = Object.keys(DC_WHY).map((w) => [DC_WHY[w][0], d.bad.filter((b) => b.why === w).length]).filter((x) => x[1]).map((x) => `${x[0]} ${nf(x[1])}줄`).join(', ');
  return { k: `dc|${d.path}`, t: `${d.dir ? `${dcAt(d)}의 ` : '전역 '}${dcName(d)}를 정리할까요?`, why: `자리가 맞지 않는 내용이 있습니다: ${n}. 내용마다 어디에 둘지 먼저 보여 주고, 확인한 뒤 옮깁니다.`, act: ['Claude Code로 정리', () => dcTidy(d), true], more };
}
async function dcCall(op, arg) {
  lockBtns(true);
  let r;
  try { r = await window.api.docs(op, arg); } catch (e) { r = { ok: false, error: String((e && e.message) || e) }; } finally { lockBtns(false); }
  if (r && r.ok && dcOk(r.view)) { DC = r.view; renderDocs(); renderHome(); drawNav(); }
  return r || { ok: false };
}
function dcSay(t) {
  $('#dc-msg').textContent = t;
  if (t && !$('#docs').classList.contains('on')) toast2(t, 'docs');
}
async function dcTidy(d) {      // 사본을 남긴 뒤에만 연다
  const r = await dcCall('snap', d.path);
  if (!r.ok) { dcSay(kpFail(r)); return; }
  await clOpen({ text: dcAsk(DC.docs.find((x) => x.path === d.path) || d), cwd: d.dir || S.home, went: () => { dcSent = true; } });
}
async function dcClick(e) {
  const b = e.target.closest('[data-dc]');
  if (!b) return;
  const d = DC.docs[+b.closest('.dc').dataset.i];
  const op = b.dataset.dc;
  if (op === 'open') { const x = await window.api.openPath(d.path); if (!x.ok) dcSay(`문서를 열지 못했습니다: ${x.error || ''}`); return; }
  if (op === 'tidy') { await dcTidy(d); return; }
  if (op === 'link') { await clOpen({ text: dcLinkAsk(d), cwd: d.dir || S.home, went: () => { dcSent = true; } }); return; }
  const r = await dcCall('role', [d.path, b.dataset.r]);
  dcSay(r.ok ? `${dcName(d)}의 역할을 “${DC_ROLE[b.dataset.r][0]}”로 정했습니다.` : kpFail(r));
}
async function dcDoneClick(e) {
  const b = e.target.closest('[data-dd]');
  if (!b) return;
  if (b.dataset.dd === 'done') { const r = await dcCall('done'); if (!r.ok) dcSay(kpFail(r)); return; }
  const x = DC.done.docs[+b.closest('.rp').dataset.i];
  await clOpen({ text: b.dataset.dd === 'lost' ? dcLostAsk(x) : dcBackAsk(x), cwd: S.home, went: () => { dcSent = true; } });
}
async function dcPlaceClick(e) {
  const b = e.target.closest('[data-dp]');
  if (!b) return;
  const v = b.dataset.dp;
  if (v === 'hook') { await kpOpenHook(); return; }
  if (+v && !dcPlaceOn()) { DC_LIMIT = +v; renderDocs(); return; }      // 켜기 전에는 고르기만 한다
  const r = await kpCall('place', v === 'on' ? DC_LIMIT : +v, '');
  if (!r.ok) { dcSay(kpFail(r)); return; }
  await dcCall('refresh');
  if (!dcPlaceOn()) { dcSay('저장 위치 확인을 껐습니다.'); return; }
  if (dcPlaceWired()) { dcSay(`저장 위치 확인을 켰습니다. 규칙 문서의 상한은 ${nf(KP.place.limit)}자입니다.`); return; }
  $('#dc-msg').textContent = '처음 한 번은 Claude Code 설정에 장치를 걸어야 합니다.';
  await kpOpenHook();
}
async function dcBack() {      // Claude Code에서 돌아오면 사본과 견준다(파일을 읽기만 함)
  if (!dcSent || locked) return;
  const r = await dcCall('refresh');
  if (!r.ok || !DC.done) return;
  dcSent = false;
  const lost = DC.done.docs.reduce((n, x) => n + x.lost.length, 0);
  dcSay(lost ? `정리한 결과를 확인했습니다. 다른 문서에서 찾지 못한 내용이 ${nf(lost)}줄 있습니다.` : '정리한 결과를 확인했습니다. 사라진 규칙이 없습니다.');
}
document.querySelector('#dc-list').addEventListener('click', dcClick);
document.querySelector('#dc-done').addEventListener('click', dcDoneClick);
document.querySelector('#dc-place').addEventListener('click', dcPlaceClick);
window.addEventListener('focus', dcBack);
