// 규칙 지킴 화면: 지킴 현황 · 규칙 정리 · 막기 켜기 · 자동 확인. app.js보다 먼저 읽히고, app.js의 도구($·esc·nf·clOpen 등)는 부를 때 쓴다.
let KP = null;            // keep.py가 준 것
let kpSent = false;       // 막는 장치를 걸어 달라고 Claude Code를 열었나: 돌아오면 걸렸는지 본다
const KP_FEW = 3;         // 규칙마다 바로 보일 어긴 자리
const KP_WORD = { good: '지켜짐', mend: '나아짐', some: '가끔 어김', bad: '자주 어김', wait: '아직 모름', use: '횟수만 셈' };
const KP_VERB = { tell: ['알려 주기', '알려 줌', '알려 줬을'], ask: ['묻기', '물음', '물었을'], stop: ['막기', '막음', '막았을'] };
const KP_CUTDOWN = 10;     // 규칙을 넣은 뒤 이만큼(% 포인트) 넘게 줄어야 효과로 보인다
const KP_TOP = 2;         // 홈에서 이름을 말하는 규칙 수
const KP_LEAST = 5;       // 앞뒤에 이만큼은 지킬 일이 있어야 견준다
const KP_NEED = { bg: 'PostToolUse', ko: 'Stop' };      // 그 밖은 PreToolUse
const kpOk = (v) => !!v && Array.isArray(v.rules) && Array.isArray(v.tidy) && Array.isArray(v.wired);
const kpPct = (n) => { const all = n[0] + n[1]; return all ? Math.round((n[1] / all) * 100) : 0; };
const kpWired = (r) => KP.wired.includes(KP_NEED[r.kind] || 'PreToolUse');
const kpSeen = () => (KP ? KP.rules.filter((r) => r.state !== 'wait' && r.state !== 'use') : []);
const kpBad = () => kpSeen().filter((r) => r.state === 'bad' || r.state === 'some');
const kpFine = (r) => r.state === 'good' || r.state === 'mend';
const kpOf = (key) => (KP ? KP.rules.find((r) => r.key === key) || null : null);
const kpVerb = (r, i) => (KP_VERB[r.can] || KP_VERB.stop)[i];
const kpDo = (r) => kpVerb(r, 0);
function kpGain() {       // 규칙을 넣은 뒤 가장 크게 줄어든 것. 지금 지켜지는 규칙을 먼저 고른다
  const drop = (r) => kpPct(r.before) - kpPct(r.after);
  return kpSeen().filter((r) => r.before && r.after && !r.only && r.before[0] + r.before[1] >= KP_LEAST && r.after[0] + r.after[1] >= KP_LEAST && drop(r) >= KP_CUTDOWN)
    .sort((a, b) => kpFine(b) - kpFine(a) || drop(b) - drop(a))[0] || null;
}
const kpWhere = (r) => (r.dirs ? r.dirs.map((d) => d.split('/').pop()).join(', ') : '모든 프로젝트');
const kpFoul = (r) => (r.only ? `${nf(r.week[1])}번 어김` : `${nf(r.week[0] + r.week[1])}번 중 ${nf(r.week[1])}번 어김`);
const kpSpan = (r) => (r.added && Date.now() - new Date(r.added) < 7 * 864e5 ? '넣은 뒤' : '이번 주');
const kpDrop = (r) => `${kpPct(r.before)}% → ${kpPct(r.after)}% 어김(${nf(r.after[0] + r.after[1])}번 중 ${nf(r.after[1])}번)`;
const kpRun = (r) => `${rpDay(r.last)} 뒤로 ${r.only ? '어기지 않음' : `${nf(r.run)}번 모두 지킴`}`;      // 하면 안 되는 일은 지킨 횟수를 말하지 않는다
function kpTold(r) {      // 넣은 규칙의 결과 한 줄: 반복 요청·시간 분석이 규칙 관리와 같은 수를 말하게 한다. 아직 적으면 null
  if (!r || !r.after || r.state === 'wait' || r.state === 'use' || r.after[0] + r.after[1] < KP_LEAST) return null;
  const t = r.only ? `규칙을 넣은 뒤 ${r.after[1] ? `${nf(r.after[1])}번 어겼습니다` : '어기지 않았습니다'}.`
    : r.before && r.before[0] + r.before[1] >= KP_LEAST ? `규칙을 넣은 뒤 ${kpDrop(r)}.` : `규칙을 넣은 뒤 ${nf(r.after[0] + r.after[1])}번 중 ${nf(r.after[1])}번 어김.`;
  return [kpFine(r) ? 'good' : r.state === 'bad' ? 'bad' : '', `${t}${r.state === 'mend' ? ` ${kpRun(r)}.` : ''}`];
}
function kpHead() {      // 한 줄 결론. 홈과 규칙 관리가 같은 글을 쓴다
  const all = kpSeen();
  const good = all.filter(kpFine).length;
  if (!KP) return null;
  if (!KP.rules.length) return { t: '지켜지는지 셀 수 있는 규칙이 아직 없습니다', why: KP.lines ? `규칙 ${nf(KP.lines)}줄을 읽었지만, 대화 기록만으로 셀 수 있는 것은 없었습니다.` : '규칙 파일(CLAUDE.md)에 적은 규칙을 찾지 못했습니다.', good: null };
  if (!all.length) return { t: `규칙 ${nf(KP.rules.length)}개를 지켜보고 있습니다`, why: '지켜졌는지 말하기에는 기록이 아직 적습니다.', good: null };
  const wait = KP.rules.filter((r) => r.state === 'wait').length;
  return { t: good === all.length ? `이번 주 규칙 ${nf(all.length)}개가 모두 지켜지고 있습니다` : `이번 주 규칙 ${nf(all.length)}개 중 ${nf(good)}개가 지켜지고 있습니다`,
    why: `규칙 ${nf(KP.lines)}줄 가운데 대화 기록으로 셀 수 있는 것만 셉니다.${wait ? ` ${nf(wait)}개는 아직 기록이 적습니다.` : ''}`, good: good === all.length };
}
// 막는 장치를 Claude Code 설정에 거는 말. 거는 것은 한 번이고, 그 뒤 켜고 끄는 것은 앱에서 한다
const kpAsk = () => `내 규칙을 지키게 하는 장치를 ${KP.settings} 파일의 hooks에 더해 줘. 이미 있는 훅은 그대로 두고, 같은 사건에 같은 명령이 이미 있으면 또 넣지 마. 바꾸기 전에 바뀔 내용을 먼저 보여 줘.\n\n${JSON.stringify({ hooks: KP.hooks }, null, 2)}`;
const kpOpenHook = () => clOpen({ text: kpAsk(), cwd: S.home, went: () => { kpSent = true; } });
const kpSpot = (x) => `${tilde(x.file)} ${nf(x.line)}번째 줄`;
const KP_TIDY = {
  same: ['겹침', () => '두 곳에 같은 규칙이 있습니다. 하나만 있어도 똑같이 읽힙니다.', (x) => `${x.a.file} ${x.a.line}번째 줄과 ${x.b.file} ${x.b.line}번째 줄에 같은 뜻의 규칙이 있어. 한쪽만 남기고 다른 쪽을 빼 줘.`],
  clash: ['부딪힘', (x) => `한쪽은 ${x.what}을(를) 쓰지 말라고 하고, 한쪽은 쓰라고 합니다.`, (x) => `${x.a.file} ${x.a.line}번째 줄은 ${x.what}을(를) 쓰지 말라고 하고, ${x.b.file} ${x.b.line}번째 줄은 쓰라고 해. 어느 쪽이 맞는지 나에게 물은 뒤 맞게 고쳐 줘.`],
  idle: ['쓰인 적 없음', () => '최근 한 달 동안 이 규칙을 지킬 일이 한 번도 없었습니다. 앞으로 쓸 것이면 그대로 두세요.', (x) => `${x.a.file} ${x.a.line}번째 줄의 규칙이 최근 한 달 동안 쓰인 적이 없어. 빼도 되는지 까닭과 함께 알려 주고, 내가 좋다고 하면 빼 줘.`],
};
const kpTidyAsk = (x) => `규칙 파일을 정리하려고 해. ${KP_TIDY[x.kind][2](x)} 바꾸기 전에 바뀔 내용을 먼저 보여 줘.\n\n${[x.a, x.b].filter(Boolean).map((s) => `- ${s.text}`).join('\n')}`;
function kpBar(label, n, cls, only, max) {
  const w = only ? (max ? Math.round((n[1] / max) * 100) : 0) : kpPct(n);
  const t = only ? `${nf(n[1])}번` : n[0] + n[1] ? `${w}% 어김 (${nf(n[0] + n[1])}번 중 ${nf(n[1])}번)` : '기록 없음';
  return `<div class="kb ${cls}"><span>${esc(label)}</span><i><u style="width:${w}%"></u></i><span>${esc(t)}</span></div>`;
}
const kpHow = (r) => (r.can === 'ask' ? '물었는지는 기록만으로 알 수 없어 쓴 횟수만 셉니다. 켜면 쓰기 전에 Claude Code가 먼저 묻습니다. 권한 확인을 모두 끈 창에서는 묻지 않을 수 있습니다.' : r.can === 'tell' ? '오래 걸릴지는 미리 알 수 없어, 어긴 바로 뒤에 Claude에게 알려 줍니다.' : r.kind === 'ko' ? '다른 말로 답하면 한국어로 다시 쓰게 합니다. 그만큼 사용량이 조금 더 듭니다.' : '어기는 순간 막고, 까닭을 Claude에게 알려 줍니다.');
const kpDid = (r) => (r.caught ? ` ${r.added ? '규칙을 넣은 뒤로' : '지난 30일에'} 켜져 있었다면 ${nf(r.caught)}번 ${kpVerb(r, 2)} 것입니다.` : '');
const kpBasis = (r) => (r.stale ? '<p class="muted small">전에 세던 방법의 숫자입니다. 다시 검사하면 바뀝니다.</p>' : r.kind === 'bg' ? `<p class="muted small">1분 넘게 걸린 명령만 셉니다.${r.unsure ? ` 걸린 시간을 모르는 ${nf(r.unsure)}번은 뺐습니다.` : ''} 하위 에이전트가 돌린 명령은 세지 않습니다.</p>` : '');      // 무엇을 세지 않았는지
function kpCard(r) {
  const two = r.before && (r.only || r.before[0] + r.before[1]);
  const max = two ? Math.max(r.before[1], r.after[1], 1) : Math.max(...r.weeks.map((w) => w[1]), 1);
  const bars = two ? kpBar('넣기 전', r.before, 'was', r.only, max) + kpBar('넣은 뒤', r.after, 'now', r.only, max)
    : r.weeks.slice(-4).map((w, i, a) => kpBar(i === a.length - 1 ? '이번 주' : `${a.length - 1 - i}주 전`, w, i === a.length - 1 ? 'now' : 'was', r.only, max)).join('');
  const on = r.on && kpWired(r);
  const none = !two && !r.weeks.slice(-4).some((w) => w[1] || (!r.only && w[0]));      // 그릴 것이 없으면 빈 막대 대신 한 줄
  const calm = r.state === 'wait' && none;
  const line = r.kind === 'ask' ? '최근 4주 동안 쓴 적이 없습니다.' : r.state === 'good' ? '최근 4주 동안 한 번도 어기지 않았습니다.' : '최근 4주 동안 지킬 일이 거의 없어, 지켜지는지 아직 모릅니다.';
  const act = calm && !r.on ? '' : !r.can ? '<p class="muted small">글과 명령만 보고는 미리 알 수 없어, 세기만 합니다.</p>'
    : on ? `<p class="kon">${kpDo(r)} 켜짐${r.blocked ? ` · 지금까지 ${nf(r.blocked)}번 ${kpVerb(r, 1)}` : ''}</p>`
      : r.on ? '<p class="small bad">켰지만 아직 Claude Code 설정에 걸리지 않아 동작하지 않습니다.</p>'
        : kpFine(r) ? `<p class="muted small">${r.state === 'mend' ? '요즘은' : '잘'} 지켜지고 있어 지금은 ${r.can === 'tell' ? '알려 주지' : '막지'} 않아도 됩니다.</p>`
        : `<p class="muted small">${kpHow(r)}${kpDid(r)}</p>`;
  const btn = !r.can ? '' : on ? `<button class="btn g" data-kp="off">${kpDo(r)} 끄기</button>` : r.on ? '<button class="btn" data-kp="hook">Claude Code로 마저 걸기</button><button class="btn g" data-kp="off">취소</button>' : `<button class="btn${kpFine(r) || r.state === 'wait' ? ' g' : ''}" data-kp="on">${kpDo(r)} 켜기</button>`;
  return `<article class="rp kp" data-key="${esc(r.key)}"><h3>${esc(r.name)}${r.what ? ` <code>${esc(r.what)}</code>` : ''}<span class="tagk ${r.state}">${KP_WORD[r.state]}</span></h3><p>${esc(r.text)}</p>${none ? `<p class="muted small">${line}</p>` : `<div class="kbs">${bars}</div>`}${r.state === 'mend' ? `<p class="krun">${esc(kpRun(r))}</p>` : ''}${kpBasis(r)}${act}`
    + `<div class="row">${btn}${r.ex.length ? `<details><summary>${r.kind === 'ask' ? '쓴 곳' : '어긴 곳'} 보기</summary>${r.ex.slice(0, KP_FEW).map((x) => `<blockquote>${esc(x.text)} <span class="muted small">${esc(fmtNow(localStamp(x.at)))} · ${esc(x.project)}</span></blockquote>`).join('')}</details>` : ''}<button class="btn g" data-kp="file">규칙 파일 열기</button></div><p class="muted small">${esc(kpWhere(r))}에 적용 · ${esc(kpSpot(r))}</p></article>`;
}
function renderKeep() {
  const h = kpHead();
  $('#kp-top').innerHTML = !h ? '<div class="note">아직 센 것이 없습니다. 홈에서 <b>지금 검사</b>를 누르면 이 PC 안에서 셉니다. 사용량은 들지 않습니다.</div>' : `<div class="kh ${h.good === null ? '' : h.good ? 'good' : 'warn'}"><b>${esc(h.t)}</b><span>${esc(h.why)}</span></div>`;
  const rules = KP ? KP.rules : [];
  const hot = rules.filter((r) => !kpFine(r) && r.state !== 'wait' && !(r.state === 'use' && !r.caught)), last = { use: 1, wait: 2 }, rest = rules.filter((r) => !hot.includes(r)).sort((a, b) => (last[a.state] || 0) - (last[b.state] || 0));      // 결과가 있는 규칙부터
  $('#kp-list').innerHTML = hot.map(kpCard).join('') + (rest.length ? `<details class="krest"${hot.length ? '' : ' open'}><summary>지켜지거나 아직 모르는 규칙 ${nf(rest.length)}개</summary>${rest.map(kpCard).join('')}</details>` : '');
  const td = KP ? KP.tidy : [];
  $('#kp-tidy-box').hidden = !KP;
  $('#kp-tidy').innerHTML = td.length ? td.map((x, i) => `<article class="rp" data-i="${i}"><h3>${KP_TIDY[x.kind][0]}</h3><p>${esc(KP_TIDY[x.kind][1](x))}</p>${[x.a, x.b].filter(Boolean).map((s) => `<blockquote>${esc(s.text)} <span class="muted small">${esc(kpSpot(s))}</span></blockquote>`).join('')}<div class="row"><button class="btn g" data-tidy>Claude Code로 정리</button></div></article>`).join('')
    : '<p class="mm">겹치거나 부딪히거나 쓰인 적 없는 규칙이 없습니다.</p>';
}
const kpTop = () => kpBad().slice(0, KP_TOP);      // 홈 첫 칸에 이름을 말하는 어긴 규칙
const kpName = (r) => `${esc(r.name)}${r.what ? ` <code>${esc(r.what)}</code>` : ''}`;
function kpWin() {        // 홈: 나아지는 규칙. 위에서 어겼다고 말한 규칙은 되풀이하지 않는다
  const top = kpTop(), g = kpGain();
  const xs = kpSeen().filter((r) => r.state === 'mend').slice(0, KP_TOP).map((r) => `${kpName(r)}: ${esc(kpRun(r))}`);
  if (g && g.state !== 'mend' && !top.includes(g)) xs.push(`${kpName(g)}: ${esc(kpDrop(g))}`);
  return xs.length ? `<p class="kwin"><strong>나아지는 중</strong><br>${xs.join('<br>')}</p>` : '';
}
function renderHomeKeep() {      // 홈 첫 줄: 규칙이 지켜졌는지
  const h = S && S.plan ? kpHead() : null;
  const box = $('#h-kp');
  box.hidden = !h;
  if (!h) return;
  box.className = `kh ${h.good === null ? '' : h.good ? 'good' : 'warn'}`;
  const bad = kpTop();
  box.innerHTML = `<b>${esc(h.t)}</b><span>${bad.length ? bad.map((r) => `${kpName(r)}: ${esc(kpFoul(r))}`).join(' · ') : esc(h.why)}</span>${kpWin()}<button class="btn g" data-kpgo>규칙 관리 보기</button>`;
}
function kpTask() {      // 홈의 추천 작업에 넣을 것 하나. 몇 번 어겼는지는 바로 위 칸에서 말하므로 되풀이하지 않는다
  if (!KP) return null;
  const more = [['자세히', () => go('repeats')]];
  const half = KP.rules.find((r) => r.on && !kpWired(r));
  if (half) return { k: `kphook|${half.key}`, t: `“${half.name}” ${kpDo(half)}를 마저 켤까요?`, why: '켜기는 했지만 Claude Code 설정에 아직 걸리지 않아 동작하지 않습니다.', act: ['Claude Code로 마저 걸기', kpOpenHook], more };
  const r = kpBad().find((x) => x.can && !x.on);
  return r ? { k: `kp|${r.key}`, t: `“${r.name}” 규칙을 ${r.can === 'tell' ? '어기면 바로 알려 줄까요?' : '어기는 순간 막을까요?'}`, why: `${kpTop().includes(r) ? '' : `${kpSpan(r)} ${kpFoul(r)}. `}${r.can === 'stop' && r.kind !== 'ko' ? '막을 때마다 까닭을 Claude에게 알려 줍니다.' : kpHow(r)}${r.caught > r.week[1] ? kpDid(r) : ''}`, act: [`${kpDo(r)} 켜기`, () => kpTurnOn(r.key), true], more } : null;
}
async function kpCall(op, arg, msg) {
  lockBtns(true);
  if (msg) $('#kp-msg').textContent = msg;
  let r;
  try { r = await window.api.keep(op, arg); } catch (e) { r = { ok: false, error: String((e && e.message) || e) }; } finally { lockBtns(false); }
  if (r && r.ok && kpOk(r.view)) { KP = r.view; renderKeep(); renderDocs(); renderRepeats(); renderGains(); renderHome(); drawNav(); }
  return r || { ok: false };
}
const kpFail = (r) => (r.busy ? '검사나 진단이 실행 중입니다. 끝난 뒤 다시 누르세요.' : r.cancelled ? '멈췄습니다.' : `하지 못했습니다: ${r.error || '알 수 없는 오류'}`);
function kpSay(t) {       // 규칙 관리 화면에 적고, 다른 화면을 보고 있으면 거기서도 알린다
  $('#kp-msg').textContent = t;
  if (t && !$('#repeats').classList.contains('on')) toast2(t, 'repeats');
}
async function kpTurnOn(key) {      // 막기·알려 주기 켜기: 홈의 추천 작업과 규칙 관리가 함께 쓴다
  const x = await kpCall('on', key, '');
  if (!x.ok) { kpSay(kpFail(x)); return; }
  const r = kpOf(key);
  if (r && kpWired(r)) { kpSay(`“${r.name}” ${kpDo(r)}를 켰습니다. 지금부터 동작합니다.`); return; }
  $('#kp-msg').textContent = '처음 한 번은 Claude Code 설정에 장치를 걸어야 합니다. 그다음부터는 앱에서 바로 켜고 끕니다.';
  await kpOpenHook();
}
async function kpClick(e) {
  const b = e.target.closest('[data-kp]');
  if (!b) return;
  const key = b.closest('.kp').dataset.key;
  const r = KP.rules.find((x) => x.key === key);
  const op = b.dataset.kp;
  if (op === 'file') { const x = await window.api.openPath(r.file); if (!x.ok) $('#kp-msg').textContent = `파일을 열지 못했습니다: ${x.error || ''}`; return; }
  if (op === 'hook') { await kpOpenHook(); return; }
  if (op === 'on') { await kpTurnOn(key); return; }
  const x = await kpCall(op, key, '');
  kpSay(x.ok ? `“${r.name}” ${kpDo(r)}를 껐습니다.` : kpFail(x));
}
async function kpBack() {      // Claude Code에서 돌아오면 걸렸는지 본다(파일을 읽기만 함)
  if (!kpSent || locked) return;
  const r = await kpCall('quick');
  if (!r.ok) return;
  const left = [...KP.rules.filter((x) => x.on && !kpWired(x)), ...(dcPlaceOn() && !dcPlaceWired() ? ['place'] : [])];
  kpSay(left.length ? '아직 Claude Code 설정에서 찾지 못했습니다. 끝내고 돌아오면 다시 확인합니다.' : '장치가 걸린 것을 확인했습니다. 이제 켜 둔 것이 동작합니다.');
  if (!left.length) kpSent = false;
}
async function renderAuto(op) {      // 설정: 자동 확인
  const r = await window.api.auto(op || 'get').catch((e) => ({ ok: false, error: String((e && e.message) || e) }));
  const on = !!(r && r.on);
  $('#au-btn').textContent = on ? '끄기' : '켜기';
  $('#au-btn').dataset.op = on ? 'off' : 'on';
  $('#au-st').textContent = on ? '켜짐' : '꺼짐';
  $('#au-msg').textContent = r && r.ok === false ? `켜지 못했습니다: ${r.error || ''}` : op === 'on' && r.quiet ? '켰지만 macOS가 알림을 막았습니다. 시스템 설정 → 알림 → Agent Doctor에서 허용하세요. 허용하지 않아도 앱을 열면 홈에서 볼 수 있습니다.' : op === 'on' ? '켰습니다. macOS가 알림을 허용할지 물으면 "허용"을 누르세요.' : op === 'off' ? '껐습니다.' : '';
}
document.querySelector('#kp-list').addEventListener('click', kpClick);
document.querySelector('#kp-tidy').addEventListener('click', (e) => { if (e.target.closest('[data-tidy]')) clOpen({ text: kpTidyAsk(KP.tidy[+e.target.closest('[data-i]').dataset.i]), cwd: S.home }); });
document.querySelector('#au-btn').addEventListener('click', (e) => renderAuto(e.target.dataset.op));
window.addEventListener('focus', kpBack);
