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
  hook: ['훅', '실행할 코드'],
  loose: ['읽히지 않음', 'Claude가 저절로 읽지 않는 문서'],
  note: ['안내·이력', '설명, 날짜, 경위'],
};
const DC_WHY = {          // 맞지 않는 까닭: [이름, 갈 곳]
  hist: ['이력', () => '이력 문서로 옮기고 규칙만 남기기'],
  both: ['전역에 있음', () => '전역 규칙에 이미 있으니 여기서 빼기'],
  down: ['프로젝트 규칙', (b) => `${b.more} 프로젝트의 규칙으로 옮기기`],
};
const DC_RULES = ['global', 'project', 'task'];
const dcOk = (v) => !!v && Array.isArray(v.docs) && Array.isArray(v.same) && typeof v.limit === 'number';
const dcRole = (d) => (d.role === 'loose' && d.pick ? d.pick : d.role);
const dcBad = (d) => !d.skip && !d.stale && (d.role === 'loose' ? d.pick !== 'note' : !!d.bad.length);      // 내용이 먼저
const dcNeed = (d) => dcBad(d) || (!d.skip && !d.stale && d.role !== 'loose' && d.long);
const dcName = (d) => { const p = d.path.split('/'); return p[p.length - 1] === 'SKILL.md' ? p.slice(-2).join('/') : p[p.length - 1]; };
const dcAt = (d) => (d.dir ? d.dir.split('/').pop() : '모든 프로젝트');
const dcSize = (d) => `${nf(d.lines)}줄, ${nf(d.chars)}자`;
function dcGroups() {      // 저장소마다 한 묶음. 규칙 문서에 맞지 않는 내용이 많은 것부터
  const m = new Map();
  (DC ? DC.docs : []).forEach((d, i) => { if (!dcBad(d)) return; const k = d.repo || ''; if (!m.has(k)) m.set(k, { key: k, name: k ? k.split('/').pop() : '모든 프로젝트', docs: [] }); m.get(k).docs.push([d, i]); });
  const sum = (g, f) => g.docs.reduce((n, [d]) => n + (f(d) ? d.bad.length : 0), 0);
  return [...m.values()].sort((a, b) => sum(b, (d) => DC_RULES.includes(d.role)) - sum(a, (d) => DC_RULES.includes(d.role)) || sum(b, () => 1) - sum(a, () => 1));
}
const dcSame = () => (DC ? DC.same.filter((x) => !x.skip) : []);
const dcOld = () => (DC ? (DC.stale || []).filter((x) => !x.skip) : []);
const dcPull = (x) => `git -C '${x.dir.replace(/'/g, "'\\''")}' pull --ff-only`;
const dcSkill = (d) => (d.path.match(/^(.*\/skills\/([^/]+))\//) || []).slice(1);      // [skill 폴더, 이름]
const dcLong = () => (DC ? DC.docs.map((d, i) => [d, i]).filter(([d]) => dcNeed(d) && !dcBad(d)) : []);
const dcPlaces = () => new Set([...dcGroups().map((g) => g.key), ...lyHot().map((p) => p.repo || '')]);
const dcSame1 = () => dcSame().length > 0 && !lyHot().some((p) => !p.key && lyLive(p).some((x) => x.rule === 'same-in-projects'));      // 전체 공통에서 이미 센 것은 빼고
const dcCount = () => dcPlaces().size + (dcSame1() ? 1 : 0) + (dcLong().length ? 1 : 0);      // 메뉴의 숫자: 문서 수가 아니라 할 일 수
const dcWhat = () => {      // 그 숫자가 무엇을 센 것인지
  const ps = dcPlaces(), top = ps.has(''), n = ps.size - (top ? 1 : 0);
  return [top && '전체 공통', n && `프로젝트 ${nf(n)}곳`, dcSame1() && '겹친 규칙', dcLong().length && '긴 문서'].filter(Boolean).join(', ');
};
const dcKinds = (docs) => Object.values(DC_WHY).map(([name], i) => [name, docs.reduce((n, d) => n + d.bad.filter((b) => b.why === Object.keys(DC_WHY)[i]).length, 0)]).filter((x) => x[1]);
const dcPlaceOn = () => !!(KP && KP.place && KP.place.limit);
const dcPlaceWired = () => ['PreToolUse', 'UserPromptSubmit'].every((e) => KP.wired.includes(e));

// 정리를 맡기는 말. 내용이 이 문서에 맞는지가 먼저, 옮기고 줄이는 것은 그다음
const DC_STEPS = (rule) => '1. 먼저 내용마다 이 문서에 있는 게 맞는지 판정해서 표로 보여 줘(내용, 판정, 까닭, 갈 곳). 아직 고치지 마.\n'
  + '   - 모든 프로젝트에서 지킬 것: 전역 규칙(~/.claude/CLAUDE.md)\n   - 이 프로젝트에서만 지킬 것: 프로젝트 규칙\n   - 특정 폴더나 작업에서만 지킬 것: .claude/rules의 paths 또는 skill\n   - 날짜, 지적받은 일, 바꾼 경위, 작업 내역: 규칙 문서가 아닌 이력 문서(지금도 통하는 짧은 까닭은 규칙 옆에 남김)\n   - 사용법과 긴 설명: 안내 문서\n'
  + '2. 내가 확인하면 그대로 옮겨 줘. 옮길 곳에 같은 뜻이 이미 있으면 하나만 남겨. 규칙과 이력이 한 줄에 섞였으면 규칙은 남기고 이력만 옮겨.\n'
  + `3. 마지막에 남은 문장을 짧게 다듬어 줘.${rule ? ` 규칙 문서의 목표는 ${nf(DC.limit)}자 이하지만, 지킬 규칙을 빼면서까지 줄이지는 마.` : ''}\n4. 끝나면 지운 규칙이 있는지 알려 줘.`;
function dcAsk(d) {
  const [name, what] = DC_ROLE[dcRole(d)];
  const found = d.bad.map((b) => `- ${b.line}번째 줄: ${DC_WHY[b.why][0]} — ${DC_WHY[b.why][1](b)}`).join('\n');
  return `${d.path} 문서를 정리하려고 해. 이 문서의 역할은 "${name}"(${what})이고, 적용 범위: ${dcAt(d)}.\n\n${DC_STEPS(DC_RULES.includes(dcRole(d)))}`
    + (found ? `\n\n앱이 먼저 찾은 것(틀릴 수 있으니 다시 봐 줘):\n${found}` : '') + lyReadAsk([d.path]);
}
function dcGroupAsk(g) {
  const docs = g.docs.map(([d]) => d).filter((d) => d.role !== 'loose');
  if (docs.length === 1) return dcAsk(docs[0]);
  const found = docs.map((d) => `- ${d.path} (${DC_ROLE[d.role][0]}: ${DC_ROLE[d.role][1]})\n${dcKinds([d]).map(([k]) => `  ${k}: ${d.bad.filter((b) => DC_WHY[b.why][0] === k).map((b) => b.line).join(', ')}번째 줄`).join('\n')}`).join('\n');
  return `${g.name}의 문서 ${docs.length}개를 정리하려고 해. 한 문서씩, 아래 순서대로 1~4를 되풀이해 줘. 한 문서가 끝나면 다음 문서로 갈지 물어봐 줘.\n\n${DC_STEPS(docs.some((d) => DC_RULES.includes(d.role)))}\n\n문서와 앱이 먼저 찾은 것(틀릴 수 있으니 다시 봐 줘):\n${found}${lyReadAsk(docs.map((d) => d.path))}`;
}
const dcSameAsk = (xs) => `여러 프로젝트에 똑같이 적힌 규칙이 있어. 전역 규칙(~/.claude/CLAUDE.md) 한 곳으로 모으는 게 맞는지 규칙마다 먼저 판정해서 표로 보여 줘. 아직 고치지 마. 프레임워크나 설치 도구가 넣은 파일이면 고쳐도 되돌아가니 그대로 두자고 해 줘. 내가 확인하면 전역 규칙에 한 번만 적고 나머지에서는 빼 줘.\n\n${xs.map((x) => `- ${x.text}\n${x.at.map((p) => `  ${p.path} ${p.line}번째 줄`).join('\n')}`).join('\n')}${lyReadAsk([...new Set(xs.flatMap((x) => x.at.map((p) => p.path)))])}`;
const dcLinkAsk = (d) => `${d.path} 문서를 Claude Code가 저절로 읽지 않고 있어. 이 문서를 "${DC_ROLE[d.pick][0]}"(${DC_ROLE[d.pick][1]})로 쓰려고 해. 내용이 그 역할에 맞는지 먼저 보고, 규칙 문서에서 @로 이어 읽게 할지 .claude/rules로 옮길지 까닭과 함께 보여 준 뒤, 내가 확인하면 바꿔 줘.`;
const dcBackAsk = (x) => `정리하기 전으로 되돌려 줘. 사본 ${x.copy} 의 내용을 ${x.path} 에 그대로 넣으면 돼. 지금 내용과 무엇이 다른지 먼저 보여 줘.`;
const dcHot = () => (DC && DC.done ? DC.done.docs.filter((x) => dcGone(x).length) : []);
const dcGoneN = () => dcHot().reduce((n, x) => n + dcGone(x).length, 0);
const dcLostAsk = () => `문서를 정리한 뒤 글자로는 찾지 못한 규칙이 ${nf(dcGoneN())}줄 있어. 말을 바꿔 적었을 수 있으니 줄마다 뜻이 지금 문서에 남아 있는지 찾아 줘. 아직 고치지 마.\n1. 줄마다 판정을 표로 보여 줘(정리 전의 글, 남음 또는 빠짐, 남아 있는 문서와 그 글).\n2. 빠진 것이 있으면 일부러 뺀 이력이나 설명인지, 다시 넣을 규칙인지 나누고, 어느 문서에 넣는 게 맞는지 알려 줘. 내가 확인하면 넣어 줘.\n3. 모두 남아 있으면 앱의 문서 관리에서 “결과 닫기”를 누르면 된다고 알려 줘.\n\n${dcHot().map((x) => `${x.path} (정리 전 사본: ${x.copy})\n${dcGone(x).map((l) => `- ${l.line}번째 줄: ${l.text}`).join('\n')}`).join('\n\n')}`;

function dcCard(d, i) {
  const [name, what] = DC_ROLE[dcRole(d)];
  const tip = (b) => (b ? DC_WHY[b.why][1](b) : '');
  const rows = (xs) => xs.map((b, n) => `<tr><td><span class="tagk ${b.why === 'hist' ? 'some' : 'use'}">${DC_WHY[b.why][0]}</span></td><td>${esc(b.text.replace(/\*\*/g, ''))} <span class="muted small">${nf(b.line)}번째 줄</span></td><td>${tip(b) === tip(xs[n - 1]) ? '' : esc(tip(b))}</td></tr>`).join('');
  const table = (xs) => `<table class="dct"><thead><tr><th>판정</th><th>내용</th><th>제안</th></tr></thead><tbody>${rows(xs)}</tbody></table>`;
  const long = d.long ? `<p class="small">${DC_RULES.includes(d.role) ? `상한 ${nf(DC.limit)}자를 넘습니다. ` : '500줄을 넘습니다. '}길이보다 먼저, 이 문서에 맞는 내용인지 보세요.</p>` : '';
  const pick = d.role === 'loose' ? `<p class="small">Claude Code가 저절로 읽지 않습니다. 어떤 문서인지 정해 주세요.</p><p class="row">${['global', 'project', 'task', 'note'].map((r) => `<button class="btn g" data-dc="role" data-r="${r}"${d.pick === r ? ' aria-pressed="true"' : ''}>${DC_ROLE[r][0]}</button>`).join('')}</p>` : '';
  const btn = d.skip || !dcNeed(d) ? '' : d.role !== 'loose' ? '<button class="btn" data-dc="tidy">Claude Code로 정리</button>' : d.pick ? '<button class="btn" data-dc="link">Claude Code로 연결</button>' : '';
  return `<article class="rp dc" data-i="${i}"><h3>${esc(dcName(d))}<span class="tagk ${d.role === 'loose' ? 'bad' : 'good'}">${name}</span></h3><p class="muted small">${esc(dcAt(d))}에 적용 · ${dcSize(d)} · ${esc(tilde(d.path))}</p>${d.role === 'loose' ? '' : `<p class="small">있어야 할 것: ${what}</p>`}${pick}${long}`
    + `${d.bad.length ? table(d.bad.slice(0, DC_FEW)) : ''}${d.bad.length > DC_FEW ? `<details><summary>나머지 ${nf(d.bad.length - DC_FEW)}줄 보기</summary>${table(d.bad.slice(DC_FEW))}</details>` : ''}<div class="row">${btn}<button class="btn g" data-dc="open">문서 열기</button>${dcNeed(d) ? '<button class="btn g" data-dc="skip">목록에서 빼기</button>' : ''}</div></article>`;
}
const dcGone = (x) => x.lost.filter((l) => l.must !== false && !l.near);      // 비슷한 줄도 없는 센 규칙만 알린다. 옛 자료에는 must가 없다
const dcQuote = (l) => `<blockquote>${esc(l.text)}</blockquote>`;
function dcDone() {      // 정리한 결과: 줄어든 양 → 뜻을 확인할 글(한 번에) → 문서마다의 결과
  const x = DC && DC.done;
  if (!x) return '';
  const fold = (t, xs) => (xs.length ? `<details><summary>${t} ${nf(xs.length)}줄</summary>${xs.join('')}</details>` : '');
  const sum = (k) => nf(x.docs.reduce((n, d) => n + d[k], 0));
  const card = (d, i) => {
    const gone = dcGone(d), near = d.lost.filter((l) => l.near), rest = d.lost.filter((l) => !l.near && !gone.includes(l));
    return `<article class="rp" data-i="${i}"><h3>${esc(d.path.split('/').slice(-2).join('/'))}</h3><p><b>${nf(d.before)}자 → ${nf(d.after)}자</b> · 남음 ${nf(d.kept)}줄, 옮김 ${nf(d.moved)}줄, 뺀 이력 ${nf(d.hist)}줄</p>`
      + fold('뜻을 확인할 글', gone.map(dcQuote)) + fold('말을 바꾼 것 같은 글', near.map((l) => `${dcQuote(l)}<p class="small">→ ${esc(l.near.text)} <span class="muted">${esc(l.near.path.split('/').slice(-2).join('/'))}</span></p>`)) + fold('설명처럼 보이는 빠진 글', rest.map(dcQuote))
      + '<div class="row"><button class="btn g" data-dd="back">Claude Code로 되돌리기</button></div></article>';
  };
  const n = dcGoneN(), hot = dcHot();
  return `<article class="rp"><h3>문서 ${nf(x.docs.length)}개를 정리했습니다</h3><p><b>${sum('before')}자 → ${sum('after')}자</b></p>`
    + (n ? `<p>뜻이 남아 있는지 확인할 글이 ${nf(n)}줄 있습니다(문서 ${nf(hot.length)}개). 같은 글자로는 찾지 못했지만, 말을 바꿔 적었을 수 있습니다.</p><details><summary>글 보기</summary>${hot.map((d) => `<p class="small"><b>${esc(d.path.split('/').slice(-2).join('/'))}</b></p>${dcGone(d).map(dcQuote).join('')}`).join('')}</details>`
      : '<p class="small">확인할 규칙이 없습니다.</p>')
    + `<div class="row">${n ? '<button class="btn" data-dd="lost">Claude Code로 한 번에 확인</button>' : ''}<button class="btn g" data-dd="done">결과 닫기</button></div></article>`
    + `<details class="krest"><summary>문서별 결과 ${nf(x.docs.length)}개</summary>${x.docs.map(card).join('')}</details>`;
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
function dcGroupCard(g) {      // 저장소 하나(또는 전역)에서 정리할 문서 묶음
  const work = g.docs.filter(([d]) => d.role !== 'loose');
  const loose = g.docs.length - work.length;
  const kinds = ['global', 'project', 'task', 'skill', 'agent', 'command', 'hook'].map((r) => [r, work.filter(([d]) => d.role === r)]).filter((x) => x[1].length);
  const sum = kinds.map(([r, xs]) => `${DC_ROLE[r][0]} ${nf(xs.length)}개에서 ${nf(xs.reduce((n, [d]) => n + d.bad.length, 0))}줄`).concat(loose ? `읽히지 않는 문서 ${nf(loose)}개` : []).join(' · ');
  return `<article class="rp dcg" data-g="${esc(g.key)}"><h3>${esc(g.name)}${dcKinds(work.map(([d]) => d)).map(([k, n]) => `<span class="tagk ${k === '이력' ? 'some' : 'use'}">${k} ${nf(n)}줄</span>`).join('')}</h3><p class="small">${sum}</p>`
    + `${work.length ? '<div class="row"><button class="btn" data-dg="tidy">Claude Code로 정리</button></div>' : ''}<details${g.docs.length === 1 || !work.length ? ' open' : ''}><summary>문서 ${nf(g.docs.length)}개 보기</summary>${g.docs.map(([d, i]) => dcCard(d, i)).join('')}</details></article>`;
}
function dcSameCard(xs) {
  return `<article class="rp dcs"><h3>여러 프로젝트에 겹친 규칙<span class="tagk use">${nf(xs.length)}줄</span></h3><p class="small">모든 프로젝트에서 지킬 것이면 전역 규칙 한 곳에만 두면 됩니다. 도구가 넣은 파일이라면 그대로 두고 목록에서 빼세요.</p>`
    + `<table class="dct"><thead><tr><th>내용</th><th>있는 곳</th></tr></thead><tbody>${xs.map((x) => `<tr><td class="w">${esc(x.text.replace(/\*\*/g, ''))}</td><td>${esc(x.more)}</td></tr>`).join('')}</tbody></table><div class="row"><button class="btn" data-dg="same">Claude Code로 모으기</button><button class="btn g" data-dg="sameskip">목록에서 빼기</button></div></article>`;
}
function dcOldCard(x) {      // 최신이 아닌 폴더: 정리보다 받는 것이 먼저
  return `<article class="rp dco" data-k="${esc(x.key)}"><h3>${esc(x.dir.split('/').pop())}<span class="tagk some">오래된 폴더</span></h3><p>받아 온 기록보다 커밋 ${nf(x.behind)}번 뒤처져 있고, 그사이 규칙·skill 같은 문서 ${nf(x.docs)}개가 바뀌었습니다. 이 폴더에서는 Claude도 옛 내용을 읽습니다.</p><p class="muted small">받은 뒤 다시 검사하세요. 그때까지 바뀐 문서는 정리할 것으로 세지 않습니다. · ${esc(tilde(x.dir))}</p><div class="row"><button class="btn" data-dg="pull">받는 명령 복사</button><button class="btn g" data-dg="oldskip">목록에서 빼기</button></div></article>`;
}
function dcLongSets() {      // 긴 문서: 같은 skill의 파일은 한 묶음 [{ name, docs }]
  const m = new Map();
  dcLong().forEach((x) => { const k = dcSkill(x[0])[0] || x[0].path; m.set(k, [...(m.get(k) || []), x]); });
  return [...m].map(([key, docs]) => ({ key, docs, name: `${dcAt(docs[0][0])} ${docs.length > 1 ? `${dcSkill(docs[0][0])[1]} skill(파일 ${nf(docs.length)}개)` : dcName(docs[0][0])}` }));
}
const dcSkillCard = (s) => `<article class="rp dck" data-k="${esc(s.key)}"><h3>${esc(dcSkill(s.docs[0][0])[1])} skill<span class="tagk use">파일 ${nf(s.docs.length)}개</span></h3><p class="small">500줄이 넘는 파일이 ${nf(s.docs.length)}개 있습니다. 받아서 쓰는 skill이라면 고치지 말고 목록에서 빼세요.</p><div class="row"><button class="btn g" data-dg="skillskip">목록에서 빼기</button></div><details><summary>파일 ${nf(s.docs.length)}개 보기</summary>${s.docs.map(([d, i]) => dcCard(d, i)).join('')}</details></article>`;
function renderDocs() {
  const n = dcCount();
  $('#dc-top').innerHTML = !DC ? '<div class="note">아직 본 것이 없습니다. 홈에서 <b>지금 검사</b>를 누르면 이 PC 안에서 봅니다. 사용량은 들지 않습니다.</div>'
    : `<div class="kh ${n ? 'warn' : 'good'}"><b>${n ? `정리할 곳이 ${nf(n)}가지 있습니다` : `문서 ${nf(DC.docs.length)}개에서 자리가 맞지 않는 내용을 찾지 못했습니다`}</b><span>${n ? `${dcWhat()}. 문서 ${nf(DC.docs.length)}개를 봤습니다. ` : ''}앱은 이력, 겹친 규칙처럼 분명한 것만 찾습니다. 뜻을 봐야 하는 판정은 정리할 때 Claude가 합니다.</span></div>`;
  $('#dc-place').innerHTML = dcPlace();
  $('#dc-done-box').hidden = !(DC && DC.done);
  $('#dc-done').innerHTML = dcDone();
  const all = DC ? DC.docs.map((d, i) => [d, i]) : [];
  const card = ([d, i]) => dcCard(d, i);
  const fold = (t, xs) => (xs.length ? `<details class="krest"><summary>${t} ${nf(xs.length)}개</summary>${xs.join('')}</details>` : '');
  const long = dcLongSets();
  const back = (x, t, what) => `<p class="row"><span>${esc(t)} <span class="muted small">${what}</span></span><button class="btn g" data-dg="unskip" data-k="${esc(x.key)}">되돌리기</button></p>`;
  const out = all.filter(([d]) => d.skip).map(([d, i]) => `<p class="row dc" data-i="${i}"><span>${esc(dcName(d))} <span class="muted small">${esc(tilde(d.path))}</span></span><button class="btn g" data-dc="unskip">되돌리기</button></p>`)
    .concat(DC ? DC.same.filter((x) => x.skip).map((x) => back(x, x.text, '겹친 규칙')).concat((DC.stale || []).filter((x) => x.skip).map((x) => back(x, tilde(x.dir), '오래된 폴더'))) : []);
  $('#dc-list').innerHTML = dcOld().map(dcOldCard).join('') + dcGroups().map(dcGroupCard).join('') + (dcSame().length ? dcSameCard(dcSame()) : '')
    + (long.length ? `<h3 class="ks">긴 문서</h3><p class="muted small">자리가 맞지 않는 내용은 찾지 못했고, 길기만 한 문서입니다. 위의 것을 먼저 정리하세요.</p><details class="krest dcl"><summary>${esc(long.slice(0, 3).map((s) => s.name).join(', '))}${long.length > 3 ? ` 외 ${nf(long.length - 3)}개` : ''}</summary>${long.map((s) => (s.docs.length > 1 ? dcSkillCard(s) : card(s.docs[0]))).join('')}</details>` : '')
    + fold('확인할 것이 없는 문서', all.filter(([d]) => !d.skip && !d.stale && !dcNeed(d)).map(card)) + fold('목록에서 뺀 것', out);
}
function dcPlaceTask() {      // 쌓인 것을 치우기 전에 더 쌓이는 것부터 막는다
  if (!KP || !KP.place) return null;
  const more = [['자세히', () => go('docs')]];
  if (!dcPlaceOn()) return { k: 'dcplaceoff', t: '“기억해줘”라고 할 때 저장할 곳부터 정하게 할까요?', why: '전역인지 프로젝트인지, 규칙인지 별도 문서인지 Claude가 먼저 정합니다. 규칙 문서에 이력이 쌓이는 것도 막습니다.', act: ['켜기', () => dcPlaceSet(DC_LIMIT), true], more };
  return dcPlaceWired() ? null : { k: 'dcplace', t: '저장 위치 확인을 마저 켤까요?', why: '켜기는 했지만 Claude Code 설정에 아직 걸리지 않아 동작하지 않습니다.', act: ['Claude Code로 마저 걸기', kpOpenHook], more };
}
function dcTask() {      // 홈의 추천 작업에 넣을 정리 하나
  if (!DC) return null;
  const lost = dcGoneN();
  if (lost) return { k: `dclost|${DC.done.at}`, t: `정리한 문서에서 뜻을 확인할 글이 ${nf(lost)}줄 있습니다`, why: '같은 글자로는 찾지 못했습니다. 말을 바꿔 적었는지 Claude가 한 번에 확인합니다.', act: ['확인하기', () => go('docs')], more: [] };
  const g = dcGroups().find((x) => x.docs.some(([d]) => !['hook', 'loose'].includes(d.role) && d.bad.length));
  if (!g) return null;
  const docs = g.docs.map(([d]) => d).filter((d) => d.role !== 'loose');
  return { k: `dc|${g.key}`, t: `${g.key ? `${g.name}의 ` : '전역 '}${docs.length === 1 ? dcName(docs[0]) : `문서 ${nf(docs.length)}개`}를 정리할까요?`, why: `자리가 맞지 않는 내용이 있습니다: ${dcKinds(docs).map(([k, n]) => `${k} ${nf(n)}줄`).join(', ')}. 내용마다 어디에 둘지 먼저 보여 주고, 확인한 뒤 옮깁니다.`, act: ['Claude Code로 정리', () => dcTidyGroup(g), true], more: [['자세히', () => go('docs')]] };
}
// 도는 동안 문서 관리의 단추를 잠그고, 방금 누른 단추에는 저장 중이라고 보인다. 끝나면 잠근 것만 되돌린다
let dcHit = null;
let dcHeld = [];
document.querySelector('#docs').addEventListener('click', (e) => { dcHit = e.target.closest('button'); setTimeout(() => { dcHit = null; }, 0); }, true);
function dcHold(on) {
  if (!on) { dcHeld.forEach(([b, t]) => { b.disabled = false; if (t !== null) { b.textContent = t; b.removeAttribute('aria-busy'); } }); dcHeld = []; return; }
  $$('#docs :is([data-ly], [data-lg], [data-dc]:not([data-dc=open]), [data-dg], [data-dd], [data-dp])').forEach((b) => {
    if (b.disabled) return;
    const hit = b === dcHit;
    dcHeld.push([b, hit ? b.textContent : null]);
    b.disabled = true;
    if (hit) { b.textContent = '저장 중'; b.setAttribute('aria-busy', 'true'); }
  });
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
async function dcTidyGroup(g) {
  const first = g.docs.map(([d]) => d).find((d) => d.role !== 'loose');
  const r = await dcCall('snap', first.path);      // 같은 저장소의 문서를 함께 남긴다
  if (!r.ok) { dcSay(kpFail(r)); return; }
  const now = dcGroups().find((x) => x.key === g.key) || g;
  const dirs = [...new Set(now.docs.map(([d]) => d.dir))];
  await clOpen({ text: dcGroupAsk(now), cwd: dirs.length === 1 ? dirs[0] || S.home : now.key || S.home, went: () => { dcSent = true; } });
}
async function dcSkip(op, keys, name) {
  const r = await dcCall(op, keys);
  dcSay(!r.ok ? kpFail(r) : op === 'skip' ? `${name} 목록에서 뺐습니다. 맨 아래 “목록에서 뺀 것”에서 되돌릴 수 있습니다.` : '목록에 되돌렸습니다.');
}
async function dcGroupClick(b) {
  const op = b.dataset.dg;
  if (op === 'tidy') await dcTidyGroup(dcGroups().find((g) => g.key === b.closest('.dcg').dataset.g));
  if (op === 'same') await clOpen({ text: dcSameAsk(dcSame()), cwd: S.home });
  if (op === 'sameskip') await dcSkip('skip', dcSame().map((x) => x.key), '겹친 규칙을');
  if (op === 'unskip') await dcSkip('unskip', [b.dataset.k]);
  const old = op === 'pull' || op === 'oldskip' ? dcOld().find((x) => x.key === b.closest('.dco').dataset.k) : null;
  if (op === 'pull') dcSay(await window.api.copy(dcPull(old)).catch(() => false) ? '복사했습니다. 터미널에 붙여 넣으세요. 받은 뒤 다시 검사하면 새 내용으로 봅니다.' : COPY_FAIL);
  if (op === 'oldskip') await dcSkip('skip', [old.key], '오래된 폴더를');
  if (op === 'skillskip') { const s = dcLongSets().find((x) => x.key === b.closest('.dck').dataset.k); await dcSkip('skip', s.docs.map(([d]) => d.path), `${dcSkill(s.docs[0][0])[1]} skill을`); }
}
async function dcClick(e) {
  const gb = e.target.closest('[data-dg]');
  if (gb) { await dcGroupClick(gb); return; }
  const b = e.target.closest('[data-dc]');
  if (!b) return;
  const d = DC.docs[+b.closest('.dc').dataset.i];
  const op = b.dataset.dc;
  if (op === 'open') { const x = await window.api.openPath(d.path); if (!x.ok) dcSay(`문서를 열지 못했습니다: ${x.error || ''}`); return; }
  if (op === 'skip' || op === 'unskip') { await dcSkip(op, [d.path], `${dcName(d)} 문서를`); return; }
  if (op === 'tidy') { await dcTidy(d); return; }
  if (op === 'link') { await clOpen({ text: dcLinkAsk(d), cwd: d.dir || S.home, went: () => { dcSent = true; } }); return; }
  const r = await dcCall('role', [d.path, b.dataset.r]);
  dcSay(r.ok ? `${dcName(d)}의 역할을 “${DC_ROLE[b.dataset.r][0]}”로 정했습니다.` : kpFail(r));
}
async function dcDoneClick(e) {
  const b = e.target.closest('[data-dd]');
  if (!b) return;
  if (b.dataset.dd === 'done') { const r = await dcCall('done'); if (!r.ok) dcSay(kpFail(r)); return; }
  await clOpen({ text: b.dataset.dd === 'lost' ? dcLostAsk() : dcBackAsk(DC.done.docs[+b.closest('.rp').dataset.i]), cwd: S.home, went: () => { dcSent = true; } });
}
async function dcPlaceClick(e) {
  const b = e.target.closest('[data-dp]');
  if (!b) return;
  const v = b.dataset.dp;
  if (v === 'hook') { await kpOpenHook(); return; }
  if (+v && !dcPlaceOn()) { DC_LIMIT = +v; renderDocs(); return; }      // 켜기 전에는 고르기만 한다
  await dcPlaceSet(v === 'on' ? DC_LIMIT : +v);
}
async function dcPlaceSet(n) {
  const r = await kpCall('place', n, '');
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
  const lost = dcGoneN();
  dcSay(lost ? `정리한 결과를 확인했습니다. 뜻이 남아 있는지 확인할 글이 ${nf(lost)}줄 있습니다.` : '정리한 결과를 확인했습니다. 사라진 규칙이 없습니다.');
}
document.querySelector('#dc-list').addEventListener('click', dcClick);
document.querySelector('#dc-done').addEventListener('click', dcDoneClick);
document.querySelector('#dc-place').addEventListener('click', dcPlaceClick);
window.addEventListener('focus', dcBack);
