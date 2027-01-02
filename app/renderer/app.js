// AI 설정 진단 앱 화면. window.api(preload.js)로만 PC에 닿는다.
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const esc = (t) => String(t == null ? '' : t).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const PLAN_FORMAT = window.Verdict.PLAN_FORMAT;  // 엔진의 결과 형식 번호(agent_doctor.py PLAN_FORMAT)와 같아야 화면이 읽는다
const OLD_MSG = '다른 버전에서 만든 검사 결과라 보여 줄 수 없습니다. "지금 검사"로 다시 검사하세요.';
const SEV = (g) => (g === 0 ? 'red' : g <= 2 ? 'yellow' : 'gray');
const SEV_TXT = { red: ['r', '조치 필요'], yellow: ['y', '확인 권장'], gray: ['g', '참고'] };
const fmtTok = (t) => (t >= 1e4 ? `약 ${Math.round(t / 1e4).toLocaleString()}만 토큰` : t ? `약 ${Math.round(t).toLocaleString()} 토큰` : '');
// 검사 시각 "2026-12-21T08:08" → "12월 21일 오전 8:08"(올해가 아니면 연도도). 엔진이 쓰는 시각은 이 PC 현지 시각
const fmtNow = (s) => {
  const m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(s || '');
  if (!m) return s || '';
  const h = +m[4];
  return `${+m[1] !== new Date().getFullYear() ? `${m[1]}년 ` : ''}${+m[2]}월 ${+m[3]}일 ${h < 12 ? '오전' : '오후'} ${h % 12 || 12}:${m[5]}`;
};
const nf = (n) => Number(n || 0).toLocaleString('ko-KR');
let S = null;          // 앱 상태(main.js state())
let GN = null;         // 잃은 시간(gains.py view)
let RP = null;         // 다시 말한 것(repeats.py view)
let SP = null;         // 지난번에 끝나지 않은 분석(main.js stopped)
let SN = [];           // 마지막 검사 뒤 바뀐 것(since.js)
let WK = null;         // 이번 주 한 일(worklog.py report)
let filter = 'all';

// 이 PC의 앱 안에만 남기는 작은 기억(뺀 프로젝트, 고친 보고 글). 못 읽거나 못 써도 화면은 그대로
const keepGet = (k, d) => { try { const v = JSON.parse(localStorage.getItem(k)); return v === null ? d : v; } catch { return d; } };
const keepSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* 다음에 다시 고른다 */ } };
const keepNames = (k) => { const v = keepGet(k, []); return Array.isArray(v) ? v.filter((x) => typeof x === 'string') : []; };
const FLASH_MS = 4000;
function flash(b, ok) {   // 단추 글을 잠깐 바꿨다가 되돌린다
  if (!b.dataset.label) b.dataset.label = b.textContent;
  b.textContent = ok ? '복사했습니다' : '복사 다시';
  setTimeout(() => { b.textContent = b.dataset.label; }, FLASH_MS);
}
const oldNote = (at) => (S && S.plan && at && localStamp(at) < String(S.plan.now).slice(0, 16) ? '<div class="note"><b>마지막 검사 전에 모은 것입니다.</b> 마지막 검사 때 새로 모으지 못했습니다(도중에 멈췄거나 실패). 홈에서 <b>다시 검사</b>를 누르면 새로 모읍니다.</div>' : '');
let scanning = false;
let scanStop = false;   // 모으는 일과 일 사이에 누른 멈추기도 놓치지 않게  // "지금 검사"가 도는 동안(메뉴 "검사 중"은 이때만)
const CHECKS = ['check', 'result', 'plugs', 'history', 'ignore'];   // 메뉴 "점검" 아래에 모은 화면
function go(s) {
  hideTip();
  if (!locked) ['#pl-msg', '#gn-msg', '#rp-msg', '#kp-msg', '#dc-msg', '#au-msg', '#wk-msg', '#inv-msg'].forEach((q) => { $(q).textContent = ''; });   // 지난 화면의 "복사했습니다"가 남지 않게
  $$('.scr').forEach((e) => e.classList.toggle('on', e.id === s));
  if (s === 'home') $('#note2').hidden = true;
  if (s === 'feedback') fbLoad();
  const chk = CHECKS.includes(s);
  $('#ctabs').hidden = !chk;
  $('#stat').hidden = !(chk || s === 'home') || s === 'result';   // 진단서·분석의 진행은 홈과 점검에서
  $$('.side a, #ctabs a').forEach((a) => { const on = a.dataset.s === s || (chk && a.dataset.s === 'check' && !a.closest('#ctabs')); a.classList.toggle('on', on); if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
  $('.main').scrollTop = 0;
  drawNav();
}
function drawNav() {
  $('.side a[data-s=scan]').hidden = !scanning;
  const v = S && S.plan ? verdictNow() : null;
  const n = v ? v.red + v.yellow : 0;
  $('#nav-n').hidden = !n;
  $('#nav-n').textContent = nf(n);
  $('#nav-n').className = v && v.red ? 'c hot' : 'c';
  const gn = gnTodo().length;
  $('#nav-gn').hidden = !gn;
  $('#nav-gn').textContent = nf(gn);
  const rp = rpOpen().length + kpBad().filter((r) => r.can && !(r.on && kpWired(r))).length;
  $('#nav-rp').hidden = !rp;
  $('#nav-rp').textContent = nf(rp);
  const dc = dcCount();
  $('#nav-dc').hidden = !dc;
  $('#nav-dc').textContent = nf(dc);
  const h = ignoredIds().length;
  $('#nav-ig').hidden = !h;
  $('#nav-ig').textContent = nf(h);
}
$$('.side a, #ctabs a').forEach((a) => a.addEventListener('click', (e) => { e.preventDefault(); go(a.dataset.s); }));
$$('[data-go]').forEach((a) => (a.onclick = () => go(a.dataset.go)));
$$('.tabs button').forEach((b) => (b.onclick = () => setFilter(b.dataset.f)));

function setFilter(f) {
  filter = f;
  $$('.tabs button').forEach((b) => b.classList.toggle('on', b.dataset.f === f));
  const sc = $('#ai-scope');
  if (sc) sc.textContent = f === 'all' ? '전체 탭에서는 조치 필요·확인 권장만 담습니다(참고 제외)' : '';
  renderRows();
}

// 다른 화면을 보고 있을 때 뜨는 짧은 알림(누르면 홈의 결론으로)
function toast2(msg, to) {      // to: 누르면 갈 화면(없으면 홈)
  const b = $('#note2');
  b.textContent = `${msg} — ${to ? '자세히' : '결과 보기'} ›`;
  b.hidden = false;
  b.onclick = () => { b.hidden = true; go(to || 'home'); };
}
const COPY_FAIL = '복사하지 못했습니다 — 글을 직접 골라 복사하세요.';
function toast(msg) {
  if ($('#result').classList.contains('zero')) return void toast2(msg);   // 안내를 보일 오른쪽 칸이 없다
  $('#toast').textContent = msg;
  setTimeout(() => { if ($('#toast').textContent === msg) $('#toast').textContent = ''; }, 4000);
}

async function load() {
  await fbLoad(true);      // 카드가 그려질 때 이미 표시한 것을 알게
  [S, RP, GN, WK, SN, SP, KP, DC, LY] = await Promise.all([window.api.state(), ...['repeatsView', 'gainsView', 'workView', 'since', 'stopped', 'keepView', 'docsView', 'layoutView'].map((k) => window.api[k]().catch(() => null))]);   // 한꺼번에 읽어 첫 화면이 늦지 않게
  if (!RP || !Array.isArray(RP.groups)) RP = null;
  if (!GN || !Array.isArray(GN.causes) || !Array.isArray(GN.changes)) GN = null;
  if (!WK || !Array.isArray(WK.weeks) || !WK.weeks.every((w) => Array.isArray(w.projects) && Array.isArray(w.talks) && Array.isArray(w.no_me))) WK = null;
  if (!kpOk(KP)) KP = null;
  if (!dcOk(DC)) DC = null;
  if (!lyOk(LY)) LY = null;
  if (!Array.isArray(SN)) SN = [];
  if (!SP || !STOP_NAME[SP.kind]) SP = null;
  if (S.plan && S.plan.format !== PLAN_FORMAT) { S.oldPlan = true; S.plan = null; }  // 예전 버전 결과는 읽지 않는다(칸이 달라 화면이 깨짐)
  $('#nopy').hidden = !!S.python;
  drawLock();
  $('#set-py').textContent = S.python || '찾지 못함 — 터미널에서 xcode-select --install';
  renderHome(); renderRows(); renderHistory(); renderTrend(); renderPlugs(); renderIgnore(); renderSettings(); renderAuto(); renderRepeats(); renderKeep(); renderDocs(); renderLayout(); renderGains(); renderWork(); drawNav();
}

// ---------- 용어 설명: 홈 "더 보기"의 목록 하나가 원본이고, 점선 낱말을 누르면 그 자리에서 보인다
const WORDS = Object.fromEntries($$('#h-gloss [data-w]').map((li) => [li.dataset.w, li.textContent.replace(/^\S+ — /, '')]));
const word = (k) => `<button type="button" class="w" data-w="${k}" aria-expanded="false">${k}</button>`;
function markWords(el) {   // 글 속 낱말마다 처음 한 번만 점선 낱말로(명령·단추·링크 안은 빼고)
  Object.keys(WORDS).forEach((k) => {
    if (el.querySelector(`button.w[data-w="${k}"]`)) return;
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      const i = n.nodeValue.indexOf(k);
      if (i < 0 || n.parentElement.closest('button, code, pre, a, mark, .gcode, .gcmd, .gmeta, summary')) continue;
      const rest = n.splitText(i);
      rest.nodeValue = rest.nodeValue.slice(k.length);
      const t = document.createElement('template');
      t.innerHTML = word(k);
      rest.parentNode.insertBefore(t.content, rest);
      break;
    }
  });
}
function hideTip() { $('#tip').hidden = true; $$('button.w[aria-expanded=true]').forEach((x) => x.setAttribute('aria-expanded', 'false')); }
const TIP_W = 270;
document.addEventListener('click', (e) => {
  const b = e.target.closest && e.target.closest('button.w');
  const open = b && b.getAttribute('aria-expanded') === 'true';
  hideTip();
  if (!b || open) return;
  e.stopPropagation();
  b.setAttribute('aria-expanded', 'true');
  const t = $('#tip');
  t.textContent = `${b.dataset.w}: ${WORDS[b.dataset.w]}`;
  t.hidden = false;
  const r = b.getBoundingClientRect();
  t.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - TIP_W - 8))}px`;
  const below = r.bottom + 6;
  t.style.top = `${below + t.offsetHeight > window.innerHeight ? r.top - t.offsetHeight - 6 : below}px`;
}, true);
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('#tip').hidden) { hideTip(); e.stopImmediatePropagation(); } }, true);   // 풀이가 떠 있으면 그것만 닫는다
document.addEventListener('scroll', hideTip, true);

// ---------- 검사 결과 요약: 결론 한 줄 · 할 일 셋 · 숫자 셋. 나머지는 "더 보기"
const MAX_TODO = 3;
let allTasks = false;  // 목록에 없는 할 일(읽지 못한 파일 등)이 넘칠 때 그 자리에서 모두 펼침
const today = (s) => fmtNow(s).replace(new RegExp(`^${new Date().getMonth() + 1}월 ${new Date().getDate()}일`), '오늘');
const LEVEL_CLS = { red: 'bad', yel: 'mid', rev: 'mid', opt: 'good', ok: 'good', none: '' };
const lineHtml = (mark, cls, x, btn) => `<li><i class="${cls}">${mark}</i><div><b>${esc(x.t)}</b>${x.why ? `<span>${esc(x.why)}</span>` : ''}</div>${btn || ''}</li>`;
function openRow(id) { setFilter('all'); go('result'); showDetail(id); const el = document.querySelector(`#rows .item[data-id="${id}"]`); if (el) el.scrollIntoView({ block: 'nearest' }); }
async function openFile(p) { const x = await window.api.openPath(p); if (!x.ok) $('#dg-msg').textContent = '파일을 열지 못했습니다: ' + (x.error || ''); }
const SN_MAX = 4;
const FIX_MAX = 3;   // 고친 것은 홈에 셋까지 이름으로
const STOP_NAME = { measure: '실측', review: '내용 분석', repeats: '반복 요청 분석', layout: '규칙 뜻 분석' };
const localIso = (z) => { const d = new Date(z); return Number.isNaN(+d) ? '' : new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
const snText = (x) => ({ on: `${x.name} 플러그인을 켬`, off: `${x.name} 플러그인을 끔`, new: `새로 생김: ${x.name}`, gone: `없어짐: ${x.name}`, edit: `내용이 바뀜: ${x.name}`, hooks: `훅이 바뀜: ${x.name}`, plug: `프로젝트의 켠 플러그인이 바뀜: ${x.name}` }[x.t] || x.name);
// 열 때 읽는 양: 검사 기록의 추이와 같은 최근 값으로, 어느 때의 값인지와 처음 값을 함께. 추이가 없으면 진단서의 값
function startNow(start, days) {
  const man = (v) => `${(v / 1e4).toFixed(1)}만`;
  const t = GN && GN.trend, has = t ? t.rows.filter((x) => x.start) : [];
  const when = (x) => (t.by === 'month' ? `${+x.at.split('-')[1]}월` : x.at === wkMonday() ? '이번 주' : `${gnDay(x.at)} 주`);
  if (!has.length) return [start === null ? '확인 못 함' : man(start), `열 때 읽는 토큰${start === null ? '' : `(최근 ${nf(days)}일)`}`];
  const a = has[0], b = has[has.length - 1];
  return [man(b.start), `열 때 읽는 토큰(${when(b)})`, a === b ? '' : `${when(a)}에는 ${man(a.start)}`];
}
function renderHome() { renderCheck(); renderNow(); renderHomeKeep(); }   // 홈의 한 가지는 점검 결론에서 나온다
function renderCheck() {
  const p = S.plan;
  const d = S.diag;
  const v = p ? verdictNow() : null;
  const c = S.change;
  const fx = (c && c.fixed) || [];
  $('#h-change').innerHTML = fx.length ? `<b>지난 검사(${esc(fmtNow(c.from))}) 뒤 ${nf(fx.length)}가지를 고쳤습니다</b><ul>${fx.slice(0, FIX_MAX).map((x) => `<li>${esc(x.t)}${x.why ? ` <span class="muted small">${esc(x.why)}</span>` : ''}</li>`).join('')}${fx.length > FIX_MAX ? `<li>그 밖에 ${nf(fx.length - FIX_MAX)}가지</li>` : ''}</ul><span class="small">${esc(c.text)}</span>` : esc(changeText(c));
  $('#h-change').className = 'chg' + (c && c.better ? ' good' : '');
  $('#dg-old').hidden = !dgNote();
  $('#dg-old-t').textContent = dgNote();
  $('#dg-old b').textContent = d ? '진단서를 다시 만들어야 합니다' : '진단서가 아직 없습니다';
  $('#dg-remake').textContent = $('#dg-make').textContent = d ? '진단서 다시 만들기' : '진단서 만들기';
  $('#h-oldver').hidden = !p || p.version === S.version;  // 업데이트 전에 만든 결과면 다시 검사하라고
  $('#h-oldver').textContent = p ? `이 결과는 ${p.version ? `예전 버전(${p.version})` : '예전 버전'}에서 만든 것입니다. 지금 버전(${S.version}) 기준으로 보려면 "다시 검사"를 누르세요.` : '';
  $('#h-title').className = 'v ' + (v ? LEVEL_CLS[v.level] : '');
  $('#h-title').textContent = v ? v.badge : S.oldPlan ? '다시 검사가 필요합니다' : '아직 검사 결과가 없습니다';
  const days = (dgNow() && (d.summary || {}).days) || (p && p.days);
  const base = !p ? '' : dgNow() ? ` · 최근 ${days}일 · 세션 ${nf(d.sessions)}개` : `${days ? ` · 최근 ${days}일` : ''} · 대화 기록 ${nf(p.ntr)}개`;
  $('#h-sub').textContent = p ? `${v.partial ? '설정 검사만으로 낸 결론입니다 · ' : ''}${today(p.now)} 검사${base}` : '홈에서 "지금 검사"를 누르세요';
  const say = !v ? (S.oldPlan ? OLD_MSG : '')
    : !p.ntr ? `찾아본 곳: ${p.projects_dir || '~/.claude/projects'} — 이 PC에서 Claude Code를 쓴 적이 없거나 기록 위치가 다르면 검사할 것이 없습니다.`
      : v.tasks.length && v.level !== 'rev' ? '' : v.level === 'ok' && !v.partial ? '' : v.text;   // 할 일이 까닭을 말하면 되풀이하지 않는다
  $('#h-text').hidden = !say;
  $('#h-text').textContent = say;
  // 할 일
  const all = v ? v.tasks : [];
  const list = allTasks ? all : all.slice(0, MAX_TODO);
  const btn = (x, i) => {
    const cls = i ? 'btn g' : 'btn';
    return x.id !== undefined ? `<button class="${cls}" data-id="${esc(x.id)}">해결 방법</button>` : x.open ? `<button class="${cls}" data-open="${esc(x.open)}">파일 열기</button>` : x.dg ? `<button class="${cls}" data-dg="${x.dg}">진단서에서 보기</button>` : '';
  };
  $('#dg-todo').innerHTML = list.map((x, i) => lineHtml(i + 1, '', x, btn(x, i))).join('');
  const left = all.slice(list.length);
  const rowsLeft = left.filter((x) => x.id !== undefined).length;
  const etc = left.length - rowsLeft;
  $('#h-rest').innerHTML = (rowsLeft ? `<button class="btn g" data-rows>나머지 ${nf(rowsLeft)}건 보기 ›</button>` : '') + (etc ? `<button class="btn g" data-all>나머지 할 일 ${nf(etc)}개 더 보기</button>` : '');
  $('#h-rest').hidden = !left.length;
  // 확인한 것(개선 항목이 없을 때)
  const ck = v && v.level === 'ok' ? v.checks : [];
  const MARK = { '✓': 'ok', '?': 'unk', '!': 'unk', '·': 'inf' };
  $('#h-checks').hidden = !ck.length;
  $('#h-checks').innerHTML = ck.map((x) => lineHtml(x.m, MARK[x.m], x, x.go ? '<button class="btn g" data-gray>참고 보기</button>' : '')).join('');
  $('#h-stop').hidden = !SP;
  $('#h-stop-t').textContent = SP ? `${fmtNow(localIso(SP.at))}에 시작한 ${STOP_NAME[SP.kind]} 도중에 앱이 꺼졌습니다. 이 분석의 결과는 남지 않았습니다. 그때까지 쓴 사용량은 들었을 수 있습니다.` : '';
  const nx = p ? window.Verdict.nextCheck(p, Date.now()) : null;
  $('#h-next').hidden = !nx || !(nx.due || v.level === 'ok');
  $('#h-next').textContent = nx ? nx.text : '';
  // 숫자 셋
  const n = v && v.level !== 'ok' && v.nums;
  $('#h-nums').hidden = !n;
  $('#h-nums').innerHTML = n ? [startNow(n.start, (d && (d.summary || {}).days) || 30), [`${nf(n.blocks)}번`, '켜 둔 훅이 막은 횟수'], [n.idle === null ? '확인 못 함' : `${nf(n.idle)}개`, '안 쓰는 플러그인']].map(([a, b, c]) => `<div><b>${a}</b><span>${b}</span>${c ? `<i>${esc(c)}</i>` : ''}</div>`).join('') : '';
  // 단추
  $('#dg-open').hidden = !d;
  $('#dg-open').textContent = diagOld() ? '옛 진단서 열기' : '진단서 열기';
  $('#h-rep').hidden = !p;
  if (!p) $('#rep-box').hidden = true;
  $('#h-line').textContent = '보고용 글 복사';
  $('#h-share').hidden = !d;
  $('#ck-scan').hidden = !p;
  renderMore();
  ['#h-sub', '#dg-todo', '#h-checks', '#h-nums'].forEach((q) => markWords($(q)));
}
$('#check').addEventListener('click', (e) => {
  const b = e.target.closest('#dg-todo button, #h-rest button, #h-checks button');
  if (!b || b.classList.contains('w')) return;
  const x = b.dataset;
  if (x.id !== undefined) { const r = S.plan.rows.find((y) => String(y.id) === x.id); if (r) openRow(r.id); }
  else if (x.open) openFile(x.open);
  else if (x.dg) window.api.diagOpen(x.dg);
  else if ('rows' in x) { setFilter('all'); go('result'); }
  else if ('gray' in x) { setFilter('gray'); go('result'); }
  else if ('all' in x) { allTasks = true; renderHome(); }
});
// ---------- 홈: 이미 얻은 것 하나 · 지금 할 일 하나 · 작은 줄 둘
const LATER_MS = 7 * 864e5;     // "나중에"로 미룬 일은 이만큼 지나면 다시 나온다
const homeLater = () => { const v = keepGet('homeLater', {}); return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; };
const isLater = (k) => { const t = homeLater()[k]; const ago = Date.now() - t; return typeof t === 'number' && ago >= 0 && ago < LATER_MS; };
const onlyOf = () => (((dgNow() || {}).summary || {}).only || []).filter((x) => x && x.name && Array.isArray(x.projects) && x.projects.length);   // 계정에서 껐는데 다시 켠 프로젝트가 있는 플러그인
const onlyKey = (x) => `only|${x.id || x.name}|${x.projects.join('|')}`;
const onlyAt = (x) => x.projects.map(rpBase).join(', ');
const onlyAsk = (x) => `${x.id || x.name} 플러그인을 계정에서는 이미 껐는데 ${x.projects.length > 1 ? `다음 프로젝트 설정에는 아직 켜져 있어: ${x.projects.join(', ')}` : '이 프로젝트 설정에는 아직 켜져 있어'}. ${x.projects.length > 1 ? '이 프로젝트들' : '이 프로젝트'}의 .claude/settings.json과 .claude/settings.local.json 가운데 켜 둔 곳을 찾아 이 플러그인만 꺼 줘. 계정 설정은 바꾸지 마. 바꾸기 전에 어느 파일을 어떻게 바꿀지와 되돌리는 방법을 먼저 보여 줘.`;
const josaRo = (t) => { const c = t.charCodeAt(t.length - 1) - 0xac00; return c >= 0 && c < 11172 && c % 28 && c % 28 !== 8 ? '으로' : '로'; };
// 이미 끈 플러그인마다 그것이 만들던 막힘과 기다림. 큰 것부터
function gnGone() {
  const m = new Map();
  (GN ? GN.causes : []).filter((c) => c.off && !c.keep).forEach((c) => {
    const n = c.plugin || String(c.owner || '').replace(/^plugin:/, '');
    if (!n) return;
    const k = plNorm(n);
    const x = m.get(k) || { name: n, block: 0, wait: 0, other: 0, s: 0 };
    x[c.kind === 'block' ? 'block' : c.kind === 'hook' ? 'wait' : 'other'] += c.x;      // 다른 것과 겹친 시간은 뺀다
    x.s += c.x;
    m.set(k, x);
  });
  return [...m.values()].map((x) => ({ ...x, change: GN.changes.find((c) => c.kind === 'off' && plNorm(c.name) === plNorm(x.name)) || null })).sort((a, b) => b.s - a.s);
}
const goneWhat = (x) => [x.block >= GN_NONE ? `막힘 ${gnMin(x.block)}` : '', x.wait >= GN_NONE ? `기다림 ${gnMin(x.wait)}` : '', x.other >= GN_NONE ? `다시 쓰기 ${gnMin(x.other)}` : ''].filter(Boolean).join(', ');
const gnWaits = (c) => !!c && c.state === 'wait' && !c.edit;
const GN_WAIT = (c) => `효과 확인 중(남은 시간 ${gnMin(c.left)})`;   // 까닭과 할 일은 변경 내역 맨 위에 한 번만
const GN_OPEN = 'claude --continue';      // 그 폴더의 가장 최근 대화를 이어서 연다
const gnOldS = (c) => (c && c.ran && c.state === 'wait' && c.old >= GN_NONE ? c.old : 0);      // 끈 뒤에도 실제로 돈 창에서 일한 시간. 돈 기록이 없으면 다시 열라고 하지 않는다
const gnReopen = '<button class="btn" data-reopen>다시 여는 명령 복사</button>';
async function gnReopenCopy(b) {
  const ok = await window.api.copy(GN_OPEN).catch(() => false);
  b.textContent = ok ? '복사했습니다' : '복사하지 못했습니다';
  toast2(ok ? '옛 창을 닫은 뒤, 같은 폴더의 터미널에 붙여 넣으세요. 그 폴더의 가장 최근 대화가 이어집니다.' : COPY_FAIL);
}
const goneState = (c) => (!c ? '끈 날을 알 수 없어 앞뒤를 견주지는 못합니다.' : c.state === 'wait' ? `${gnOldS(c) ? '새로 연 Claude Code 창에서' : 'Claude와'} ${gnMin(c.left)} 더 일하고 다시 검사하면 결과가 나옵니다.` : c.state === 'ok' ? '바꾼 날의 앞뒤를 견줄 수 있습니다.' : '앞뒤를 견줄 기록은 모자랍니다.');
function homeWin() {
  const b = gnBetter()[0];
  if (b) return { better: true, name: b.name, t: `고친 뒤 좋아졌습니다: ${gnChange(b)}`, why: b.key ? `10시간 일할 때 이 원인으로 잃는 시간이 ${gnRate(b.before.cause)}에서 ${gnRate(b.after.cause)}${josaRo(gnRate(b.after.cause))} 줄었습니다.` : `세션을 열 때 읽는 양이 ${gnTok(b.before.start)}에서 ${gnTok(b.after.start)}${josaRo(gnTok(b.after.start))} 줄었습니다.` };
  const x = gnGone()[0];
  if (!x || x.s < GN_HOME) return null;
  const wait = gnWaits(x.change);
  if (wait) return { wait, name: x.name, t: `효과 확인 중: ${x.name} 끔`, old: gnOldS(x.change), why: gnOldS(x.change) ? `끈 뒤에도 옛 창에서 이 플러그인이 돌고 있어, 거기서 일한 ${gnMin(x.change.old)}은 세지 않았습니다. 그 창을 닫고 같은 폴더에서 다시 열면 대화가 이어집니다. ${gnMin(x.change.left)} 더 일하고 다시 검사하면 결과가 나옵니다.` : goneState(x.change) };      // 까닭과 숫자는 시간 분석에
  const most = !GN.causes.some((c) => !c.off && c.x > x.s);
  return { wait, name: x.name, t: `${most ? '가장 큰 원인을' : '시간을 잃게 하던 것을'} 이미 끄셨습니다: ${x.name}`, why: `최근 ${nf(GN.days)}일에 ${goneWhat(x)}${/분$|시간$/.test(goneWhat(x)) ? '을' : '를'} 만들던 플러그인입니다. ${goneState(x.change)}` };
}
const rowAsk = (r) => { const t = document.createElement('template'); t.innerHTML = r.guide_html || ''; const b = t.content.querySelector('.gask .gcopy'); return b ? b.getAttribute('data-copy') : ''; };
const placeOf = (name) => { const t = ((S.plan || {}).targets || []).find((x) => x.included && x.name === name && x.top); return t ? t.top : ''; };   // 프로젝트 이름 → 폴더
const rowPlace = (r) => placeOf(project(r)) || S.home;
// 할 만한 일을 급한 순서로. 홈에는 맨 앞 하나만 나온다
function homeTasks() {
  const v = verdictNow();
  if (!v) return [];
  const out = [];
  const add = (k, t, why, act, more) => out.push({ k, t, why: why || '', act, more: more || [] });
  const rescan = ['다시 검사', scan, true];   // true: 검사·진단이 도는 동안 잠근다
  if (!S.plan.ntr) { add(`norec|${S.plan.now}`, '대화 기록을 찾지 못했습니다', `찾아본 곳: ${S.plan.projects_dir || '~/.claude/projects'}. Claude Code를 쓴 뒤 다시 검사하세요.`, rescan); return out; }
  if (SN.length) add('since', '바뀐 것이 있습니다. 나아졌는지 볼까요?', `${SN.slice(0, SN_MAX).map(snText).join(' · ')}${SN.length > SN_MAX ? ` · 그 밖에 ${nf(SN.length - SN_MAX)}가지` : ''}`, rescan);
  const fromRow = (x) => {
    const r = S.plan.rows.find((y) => y.id === x.id);
    const ask = r && rowAsk(r);
    const see = ['해결 방법 보기', () => openRow(x.id)];
    const hot = r && r.g === 0;   // 급한 것도 제목은 무엇이 문제인지
    add(`row|${x.id}`, hot ? r.title : x.t, hot ? `${r.where_short || ''}${r.fails ? ` · 최근 기록에서 ${nf(r.fails)}번 실패` : ''}` : x.why, ask ? ['Claude Code로 고치기', () => clOpen({ text: ask, cwd: rowPlace(r) })] : see, ask ? [see] : []);
  };
  const isRed = (x) => x.id !== undefined && S.plan.rows.some((r) => r.id === x.id && r.g === 0);
  const hot = v.tasks.filter((x) => x.open || isRed(x) || (x.id === undefined && !x.dg));
  hot.forEach((x) => (x.id !== undefined ? fromRow(x) : x.open ? add(`file|${x.open}`, x.t, x.why, ['파일 열기', () => openFile(x.open)]) : add('unread', x.t, x.why, rescan)));
  const pt = dcPlaceTask();
  if (pt) out.push(pt);
  const kt = kpTask();
  if (kt) out.push(kt);
  const dt = dcTask();
  if (dt) out.push(dt);
  const lt = dt ? null : lyTask();
  if (lt) out.push(lt);
  if (S.plan.version !== S.version) add(`ver|${S.version}`, '새 버전으로 다시 검사할까요?', '지금 결과는 예전 버전에서 만든 것입니다.', rescan);
  if (!dgNow()) add(`diag|${S.plan.now}`, S.diag ? '진단서를 다시 만들까요?' : '진단서를 마저 만들까요?', '지난번에 만들지 못했습니다. 있어야 안 쓰는 플러그인과 끈 효과까지 알 수 있습니다.', [S.diag ? '진단서 다시 만들기' : '진단서 만들기', () => diagRun('base'), true]);
  const kept = keepNames('homeKeep');
  onlyOf().filter((x) => !kept.includes(onlyKey(x))).forEach((x) => add(onlyKey(x), `${onlyAt(x)}에서도 ${x.name} 플러그인을 끌까요?`, '계정에서는 이미 껐고, 여기에만 켜져 있습니다. 일부러 켠 것이라면 그대로 두세요.', ['Claude Code로 끄기', () => clOpen({ text: onlyAsk(x), cwd: x.projects[0] })], [['일부러 켠 것', () => { keepSet('homeKeep', kept.concat(onlyKey(x))); renderHome(); }]]));
  gnTodo().filter((c) => c.x >= GN_HOME).slice(0, 1).forEach((c) => add(`gain|${c.key}`, `최대 ${gnMin(c.x)}을 아낄 수 있습니다`, `최근 ${nf(GN.days)}일에 시간을 잃은 까닭: ${gnName(c)}`, ['Claude Code로 줄이기', () => clOpen({ text: gnAsk(c), cwd: S.home })], [['자세히', () => go('time')], ['그대로 두기', async () => { await gnCall('keep', c.key, '그대로 두기로 했습니다.'); toast2($('#gn-msg').textContent); }]]));
  const g = rpOpen();
  const hints = RP && !RP.at ? RP.hints.length : 0;
  if (g.length) add('repeats', `되풀이한 말 ${nf(g.length)}가지를 규칙으로 넣을까요?`, `“${g[0].title}” ${nf(g[0].n)}번${g.length > 1 ? ' 등' : ''}. 규칙으로 넣으면 또 말하지 않아도 됩니다.`, ['보러 가기', () => go('repeats')]);
  else if (hints >= 2) add('hints', '되풀이한 말을 규칙으로 만들어 볼까요?', `최근 친 말 ${nf(RP.asks)}개 가운데 다시 시킨 말처럼 보이는 것이 ${nf(hints)}개 있습니다(어림).`, ['보러 가기', () => go('repeats')]);
  v.tasks.filter((x) => !hot.includes(x) && !(x.dg && window.Verdict.optional(x.t)) && !(x.dg && onlyOf().some((o) => x.t.startsWith(o.name)))).forEach((x) => (x.id !== undefined ? fromRow(x) : add(`dg|${x.t}`, x.t, x.why, ['진단서에서 보기', () => window.api.diagOpen(x.dg)])));
  const nx = window.Verdict.nextCheck(S.plan, Date.now());
  if (nx.due) add(`due|${S.plan.now}`, '다시 검사할 때가 됐습니다', nx.text, rescan);
  return out;
}
let homeOne = null;
function renderNow() {
  const p = S.plan;
  const v = p ? verdictNow() : null;
  $('#h-hi').hidden = !!p;
  $('#h-hi-t').textContent = S.oldPlan ? '다시 검사가 필요합니다' : '한 번 말한 것이 지켜지게 합니다';
  $('#h-hi-s').textContent = S.oldPlan ? OLD_MSG : '보통 1분 안팎 걸립니다(기록이 아주 많으면 몇 분)';
  $('#h-steps').hidden = !!S.oldPlan;
  const did = (v && S.change && S.change.fixed) || [];
  const w0 = v && p.ntr ? homeWin() : null;
  const w = w0 && (!did.length || w0.better || ((S.change.off || []).some((n) => plNorm(n) === plNorm(w0.name)))) ? w0 : null;   // 방금 한 일이 있으면, 전부터 있던 자랑보다 그것을 먼저
  const fx = w ? did.filter((x) => !x.t.startsWith(`${w.name} `)) : [];   // 위에서 말한 플러그인은 되풀이하지 않는다
  $('#h-win').hidden = !w;
  $('#h-win').classList.toggle('wait', !!(w && w.wait));
  $('#h-win').innerHTML = w ? `<b>${esc(w.t)}</b><span>${esc(w.why)}${fx.length ? ` 또 지난 검사 뒤 ${nf(fx.length)}가지를 고치셨습니다: ${esc(fx.slice(0, FIX_MAX).map((x) => x.t.replace(/^고침: /, '')).join(' · '))}${fx.length > FIX_MAX ? ` · 그 밖에 ${nf(fx.length - FIX_MAX)}가지` : ''}` : ''}</span> ${w.old ? `${gnReopen} ` : ''}<button class="btn g" data-win>시간 분석 보기</button>` : '';
  $('#h-change').hidden = !(v && S.change) || !!w;   // 알릴 것은 한 칸에
  const all = homeTasks();
  const now = all.filter((x) => !isLater(x.k));
  homeOne = now[0] || null;
  $('#h-now').hidden = !v;
  const put = all.length - now.length;
  const calm = !!v && !homeOne;
  $('#h-lab').textContent = calm ? '현재 상태' : '추천 작업';
  $('#h-one').classList.toggle('calm', calm);
  if (calm && w && !w.better) $('#h-now').after($('#h-win')); else $('#h-now').before($('#h-win'), $('#h-change'));   // 할 일이 없다는 결론이 먼저, 확인 중인 것은 그다음
  const picks = calm ? v.tasks.filter((x) => x.dg && window.Verdict.optional(x.t)).length : 0;
  $('#h-one').innerHTML = !v ? '' : homeOne
    ? `<h2>${esc(homeOne.t)}</h2>${homeOne.why ? `<p>${esc(homeOne.why)}</p>` : ''}<div class="row"><button class="btn" data-act="-1"${homeOne.act[2] ? ` data-lock${locked ? ' disabled' : ''}` : ''}>${esc(homeOne.act[0])}</button>${homeOne.more.map((x, i) => `<button class="btn g" data-act="${i}">${esc(x[0])}</button>`).join('')}<button class="btn g" data-later>나중에</button></div>`
    : `<h2>지금 할 일이 없습니다</h2><p>급한 것 ${nf(v.red)}건, 확인할 것 ${nf(v.yellow)}건입니다.${put ? ` 나중에 하기로 한 일이 ${nf(put)}가지 있습니다.` : ''}${picks ? ` 골라서 할 정리 ${nf(picks)}가지는 검사 결과에 있습니다.` : ''}${put || (w && w.wait) ? '' : ` ${esc(window.Verdict.nextCheck(p, Date.now()).text)}`}</p>${put ? '<div class="row"><button class="btn g" data-unlater>미룬 일 다시 보기</button></div>' : ''}`;
  renderHomeWork();
  $('#h-ck').hidden = !v;
  $('#h-ck').innerHTML = v ? lineHtml(v.level === 'red' ? '!' : '✓', v.level === 'red' ? 'unk' : 'ok', { t: `검사 결과: ${v.level === 'ok' ? '급한 것 없음' : v.badge}`, why: `${today(p.now)} 검사` }, '<button class="btn g" data-ck>보기</button>') : '';
  $('#scan-btn').textContent = p || S.oldPlan ? '다시 검사' : '지금 검사';
  $('#scan-btn').className = p ? 'btn g' : 'btn';
}
$('#home').addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  const x = b.dataset;
  if ('win' in x) go('time');
  else if ('kpgo' in x) go('repeats');
  else if ('ck' in x) go('check');
  else if ('unlater' in x) { keepSet('homeLater', {}); renderHome(); }
  else if (homeOne && 'later' in x) { keepSet('homeLater', { ...homeLater(), [homeOne.k]: Date.now() }); renderHome(); }
  else if (homeOne && 'act' in x) (+x.act < 0 ? homeOne.act : homeOne.more[+x.act])[1]();
});

// ---------- Claude Code 열기: 맡길 말을 채운 채로 연다. 못 여는 PC에서는 복사
let clPaste = false;    // 글이 길어 채우지 못한다: 복사하고 열어 사람이 붙여 넣는다
let clReq = null;
let clAway = false;    // Claude Code를 열고 온 뒤인가
async function clOpen(req) {
  clReq = { ...req, cwd: req.cwd || S.home };
  const can = await window.api.claudeLink({ cwd: clReq.cwd, text: clReq.text }).catch(() => false);
  clPaste = can === 'paste';
  $('#cl-h').textContent = can && !clPaste ? 'Claude Code 실행 확인' : 'Claude Code에 붙여 넣기';
  $('#cl-at').textContent = clReq.cwd === S.home ? '홈 폴더' : tilde(clReq.cwd);
  $('#cl-text').textContent = clReq.text;
  $('#cl-how').hidden = !can;
  $('#cl-in').innerHTML = clPaste ? '글이 길어 채워 둘 수 없습니다. 누르면 <b>글을 복사하고</b> 위 폴더에서 Claude Code를 엽니다. 열리면 <b>⌘V로 붙여 넣고 Enter</b>를 누르세요.' : '이 말이 채워진 채로 열리고, <b>Enter를 눌러야</b> 시작합니다. “외부 링크에서 온 말”이라는 안내가 보이는 것이 정상입니다.';
  $('#cl-no').hidden = can;
  $('#cl-no').textContent = can ? '' : '이 Mac에서는 아직 앱이 Claude Code를 바로 열 수 없습니다. 말을 복사해, 위 폴더에서 연 Claude Code에 붙여 넣으세요. 터미널에서 claude를 열어 말을 한 번 건네면 그다음부터는 바로 열릴 수 있습니다.';
  $('#cl-go').hidden = !can;
  $('#cl-go').textContent = clPaste ? '복사하고 Claude Code 열기' : 'Claude Code 열기';
  $('#cl-copy').className = can ? 'btn g' : 'btn';
  clSay('');
  $('#note2').hidden = true;      // 앞서 연 알림이 남아 이번에 열린 것처럼 보이지 않게
  $('#cl-sheet').hidden = false;
  $(can ? '#cl-go' : '#cl-copy').focus();
}
const clGone = () => { clAway = true; if (clReq.went) clReq.went(); };
const clSay = (t, bad) => { $('#cl-msg').textContent = t; $('#cl-msg').className = bad ? 'cl-bad' : 'muted'; };
const clClose = () => { $('#cl-sheet').hidden = true; };
$('#cl-x').onclick = clClose;
$('#cl-copy').onclick = async () => { const ok = await window.api.copy(clReq.text).catch(() => false); if (ok) clGone(); clSay(ok ? '복사했습니다. Claude Code에 붙여 넣으세요.' : COPY_FAIL, !ok); };
$('#cl-go').onclick = async () => {
  if (clPaste && !(await window.api.copy(clReq.text).catch(() => false))) { clSay(COPY_FAIL, true); return; }   // 복사하지 못했으면 빈 채로 열지 않는다
  const r = await window.api.claudeOpen({ cwd: clReq.cwd, text: clReq.text }).catch((e) => ({ ok: false, error: String((e && e.message) || e) }));
  if (!r || !r.ok) { clSay(`Claude Code를 열지 못했습니다(${(r && r.error) || '까닭을 모름'}). ${clPaste ? '글은 복사했으니' : '“글만 복사”를 누른 뒤'}, 위 폴더에서 직접 연 Claude Code에 ⌘V로 붙여 넣으세요.`, true); if (clPaste) clGone(); return; }      // 복사했으면 직접 붙여 넣을 수 있으니 맡긴 것으로 본다
  clGone();
  clClose();
  if (clPaste) toast2('복사했습니다. 열린 Claude Code에 ⌘V로 붙여 넣으세요');
};
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('#cl-sheet').hidden) { clClose(); e.stopImmediatePropagation(); } }, true);
window.addEventListener('focus', async () => {   // 돌아오면 바뀐 것이 있는지 본다(파일을 읽기만 함)
  if (!clAway || locked || !S || !S.plan) return;
  const was = JSON.stringify(SN);
  const xs = await window.api.since().catch(() => null);
  if (!Array.isArray(xs) || JSON.stringify(xs) === was) return;
  SN = xs;
  if (!SN.length) { renderHome(); return; }
  keepSet('homeLater', { ...homeLater(), since: 0 });
  renderHome();
  if (!$('#home').classList.contains('on')) toast2('Claude Code에서 바뀐 것이 있습니다');
});

$('#h-rep').onclick = () => { const on = $('#rep-box').hidden; $('#rep-box').hidden = !on; $('#h-rep').setAttribute('aria-expanded', String(on)); };

const ignoredIds = () => (S.ignore && S.ignore.ids) || [];
const shown = (rows) => rows.filter((r) => !ignoredIds().includes(r.id));   // 방금 숨긴 것은 건수와 결론에서도 바로 뺀다
const diagOld = () => !!(S && S.plan && S.diag && window.Verdict.stale(S.plan, S.diag));   // 진단서가 지금 검사보다 오래됨
const dgNow = () => (S && S.diag && !diagOld() ? S.diag : null);                             // 지금 검사와 함께 쓸 수 있는 진단서
const dgNote = () => (S && S.plan && !dgNow() ? (S.diag ? `진단서는 이 검사로 다시 만들지 못했습니다(멈췄거나 실패). 지금 있는 진단서는 ${fmtNow(localStamp(S.diag.at))}에 만든 옛것이라 결론에 넣지 않았습니다.` : '진단서는 아직 만들지 않았습니다(멈췄거나 실패). 결론은 설정 검사만으로 낸 것입니다.') : '');
const verdictNow = () => (S && S.plan ? window.Verdict.verdict(S.plan, S.diag, ignoredIds()) : null);
// 지난 검사와 견준 말(main.js가 두 결과로 계산) — 글만 만든다
const changeText = (c) => (c ? `지난 검사(${fmtNow(c.from)})보다: ${c.text}` : '');

let current = null;  // 오른쪽에 보이는 항목
let grayOpen = false;
const openGroups = new Set();  // 펼친 묶음
const project = (r) => (r.name || '').split(' / ')[0];
const groupKey = (r) => `${SEV(r.g)}|${project(r)}|${r.title}`;
function itemHtml(r) {
  const [cls] = SEV_TXT[SEV(r.g)];
  return `<div class="item${current === r.id ? ' on' : ''}" data-id="${esc(r.id)}" data-k="${esc(groupKey(r))}" data-todo="${esc(r.todo_line)}">
      <div class="ic ${cls}">${r.g >= 3 ? 'i' : '!'}</div>
      <div><div class="t">${esc(r.title)}</div><div class="w">${esc(r.where_short)}</div><div class="s">해결 방법 보기 ›</div></div></div>`;
}
// 고칠 항목이 없으면 결론만 크게: 빈 오른쪽 칸·누를 수 없는 단추·건수 탭을 없앤다
function zeroView(on) {
  $('#result').classList.toggle('zero', on);
  ['#result .detail', '#result .lhead .tabs', '#ai-btn', '#ai-scope'].forEach((q) => { $(q).hidden = on; });
}
function renderRows() {
  const box = $('#rows');
  $('#report-btn').disabled = !(S && S.plan && S.lastDir);  // 결과가 없으면 눌러도 아무 일도 없으므로 끈다
  $('#report-btn').title = $('#report-btn').disabled ? '먼저 검사하세요' : '';
  $('#report-btn').textContent = $('#report-btn').disabled ? '해결 계획 열기(먼저 검사하세요)' : '해결 계획 열기';  // 마우스를 올리지 않아도 보이게
  zeroView(false);
  if (!S || !S.plan) { $('#ai-btn').disabled = true; $('#ai-btn').textContent = 'AI에게 넘길 지시서(먼저 검사하세요)'; box.innerHTML = `<p class="muted" style="padding:16px">${scanning ? '검사하는 중입니다. 끝나면 여기에 나옵니다.' : S && S.oldPlan ? esc(OLD_MSG) : '아직 검사 결과가 없습니다. 홈에서 "지금 검사"를 누르세요.'}</p>`; return; }
  const all0 = shown(S.plan.rows);
  $('#r-when').textContent = `${fmtNow(S.plan.now)} 검사`;
  const v = verdictNow();
  const c = S.change;
  const cnt = { all: all0.length, red: v.red, yellow: v.yellow, gray: v.gray };
  $$('.tabs button').forEach((b) => { b.textContent = `${{ all: '전체', red: '조치 필요', yellow: '확인 권장', gray: '참고' }[b.dataset.f]} ${nf(cnt[b.dataset.f])}`; });
  $('#r-ign').hidden = !v.hidden;
  const byAi = ((S.ignore && S.ignore.items) || []).filter((x) => x.by === 'ai' && ignoredIds().includes(x.id)).length;
  $('#r-ign').textContent = `숨김 항목 ${nf(v.hidden)}건은 빼고 셌습니다${byAi ? `(AI가 확인하고 그대로 두기로 한 ${nf(byAi)}건 포함)` : ''}`;
  $('#r-top').hidden = false;
  $('#r-top').className = `rtop ${v.level}`;
  $('#r-top').innerHTML = `<b>${esc(v.badge)}</b><div>${esc(v.text)}</div>${dgNote() ? `<div class="note small">${esc(dgNote())} 다시 만들려면 검사 결과의 요약에서 "진단서 다시 만들기"를 누르세요. <button class="btn g" data-home>요약으로 이동 ›</button></div>` : ''}${c ? `<div class="chg${c.better ? ' good' : ''}">${esc(changeText(c))}</div>` : ''}${v.level === 'ok' ? '' : '<button class="btn g" data-home>요약으로 이동 ›</button>'}`;
  $$('#r-top [data-home]').forEach((b) => (b.onclick = () => go('check')));
  zeroView(filter === 'all' && !grayOpen && !(v.red + v.yellow));
  const nAi = all0.filter((r) => (filter === 'all' ? r.g <= 2 : SEV(r.g) === filter)).length;   // 지시서에 담길 항목 수
  $('#ai-btn').disabled = !nAi;
  $('#ai-btn').textContent = nAi ? 'AI 지시서 만들기' : 'AI에게 넘길 항목이 없습니다';
  const fold = filter === 'all' && !grayOpen && !(v.red + v.yellow) && v.gray > 0;   // 조치·확인할 것이 없으면 참고는 접어 둔다
  if (fold) {
    box.innerHTML = `<div class="fold"><b>참고 ${nf(v.gray)}건</b><p class="muted">고치지 않아도 됩니다. 궁금할 때만 보세요.</p><button class="btn g" id="gray-open">그래도 보기</button></div>`;
    $('#gray-open').onclick = () => { grayOpen = true; renderRows(); };
    showDetail(null);
    return;
  }
  const rows0 = all0.filter((r) => filter === 'all' || SEV(r.g) === filter);
  // 진단서 개선안과 겹치는 항목(안 쓰는 플러그인)은 진단서가 있으면 따로 묶고 숫자를 뺀다(두 곳 숫자가 어긋나 보이지 않게, 사람 결정 2026-12-23)
  const over = dgNow() ? rows0.filter((r) => r.kind === 'plugin') : [];
  const rows = rows0.filter((r) => !over.includes(r));
  const groups = new Map();  // 같은 묶음·같은 프로젝트·같은 문제 → 한 줄(엔진이 정한 순서에서 처음 나온 자리)
  rows.forEach((r) => { const k = groupKey(r); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(r); });
  box.innerHTML = [...groups.entries()].map(([k, rs]) => {
    if (rs.length === 1) return itemHtml(rs[0]);
    const [cls] = SEV_TXT[SEV(rs[0].g)];
    return `<div class="grp${openGroups.has(k) ? ' open' : ''}" data-k="${esc(k)}"><div class="ghead"><div class="ic ${cls}">${rs[0].g >= 3 ? 'i' : '!'}</div>
      <div><div class="t">${esc(rs[0].title)}</div><div class="w">${esc(project(rs[0]))} <span class="cnt">${nf(rs.length)}건</span></div></div><span class="chev">›</span></div>
      <div class="gbody">${rs.map(itemHtml).join('')}</div></div>`;
  }).join('') + (over.length ? `<div class="dgover${openGroups.has('dgover') ? ' open' : ''}" data-k="dgover"><div class="ghead"><div class="ic g">◇</div>
      <div><div class="t">진단서에서 다룸 — 켜 두고 안 쓰는 플러그인</div><div class="w">효과와 해결 방법은 진단서 개선안에 있습니다 <button class="btn g dgopen">진단서 개선안 보기 ›</button></div></div><span class="chev">›</span></div>
      <div class="gbody">${over.map((r) => itemHtml(Object.assign({}, r, { where_short: String(r.where_short || '').split(' · ')[0] }))).join('')}</div></div>` : '')
    || `<p class="muted" style="padding:16px">${filter === 'all' ? '목록에 보일 항목이 없습니다.' : `"${SEV_TXT[filter][1]}"에 해당하는 항목이 없습니다.`}</p>`;
  $$('#rows .item').forEach((it) => (it.onclick = () => showDetail(it.dataset.id)));
  $$('#rows .dgopen').forEach((b) => (b.onclick = (e) => { e.stopPropagation(); window.api.diagOpen('concl'); }));
  $$('#rows .dgover .ghead').forEach((h) => (h.onclick = () => { const g = h.parentElement; if (g.classList.toggle('open')) { openGroups.add('dgover'); showDetail(g.querySelector('.item').dataset.id); } else openGroups.delete('dgover'); }));
  $$('#rows .grp .ghead').forEach((h) => (h.onclick = () => {
    const g = h.parentElement;
    const k = g.dataset.k;
    if (g.classList.toggle('open')) { openGroups.add(k); showDetail(g.querySelector('.item').dataset.id); } else openGroups.delete(k);
  }));
  if (!current || !rows0.some((r) => r.id === current)) showDetail(rows.length ? rows[0].id : (over.length ? over[0].id : null));
}

// 진단서에서 다루는 항목: 엔진 안내에서 토큰 어림을 빼고 진단서 개선안을 가리킨다(목록 상한 때문에 그만큼 줄지 않을 수 있어 진단서 실측으로 봄)
function overGuide(r) {
  const tmp = document.createElement('div');
  tmp.innerHTML = r.guide_html;
  const walk = document.createTreeWalker(tmp, NodeFilter.SHOW_TEXT);
  const re = /\s*[(（](?:약 )+[\d,.]+만? ?토큰[^)）]*[)）]|\s*·\s*\d+일 (?:약 )*[\d,.]+만? ?토큰/g;   // 옛 결과의 "약 약"도
  for (let n = walk.nextNode(); n; n = walk.nextNode()) n.nodeValue = n.nodeValue.replace(re, '');
  tmp.querySelectorAll('[data-copy]').forEach((b) => b.setAttribute('data-copy', b.getAttribute('data-copy').replace(re, '')));   // 복사되는 글도 화면과 같게
  return '<div class="note small">효과(얼마나 줄어드는지)와 해결 방법은 진단서 개선안에 있습니다. <button class="btn g dgopen2">진단서 개선안 보기 ›</button></div>' + tmp.innerHTML;
}
function showDetail(id) {
  current = id;
  $$('#rows .item').forEach((x) => x.classList.toggle('on', x.dataset.id === id));
  const el = id && document.querySelector(`#rows .item[data-id="${id}"]`);
  const g = el && el.closest('.grp, .dgover');
  if (g && !g.classList.contains('open')) { g.classList.add('open'); openGroups.add(g.dataset.k); }  // 고른 항목이 접힌 묶음 안이면 펼친다
  const r = id && S.plan.rows.find((x) => x.id === id);
  const ovr_ = !!(r && dgNow() && r.kind === 'plugin');   // 진단서에서 다루는 항목: 엔진 안내 페이지엔 토큰 어림이 남아 있어 크게 보기는 끄고 진단서 개선안으로
  $('#browser-btn').disabled = !r || ovr_;
  $('#browser-btn').title = ovr_ ? '이 항목은 진단서 개선안에서 다룹니다 — "진단서 개선안 보기"를 누르세요' : '';
  if (!r) { $('#detail').innerHTML = shown(S.plan.rows).length ? '<p class="muted">왼쪽에서 항목을 고르면 해결 방법이 여기에 나옵니다.</p>' : ''; return; }
  $('#detail').innerHTML = (ovr_ ? overGuide(r) : r.guide_html) + `<div class="gbtns">${fbBtn(`row:${r.id}`)}</div>`;  // 엔진이 만든 안내(본문은 엔진에서 이스케이프됨)
  markWords($('#detail'));
  $$('#detail .dgopen2').forEach((b) => (b.onclick = () => window.api.diagOpen('concl')));
  $$('#detail .gcopy').forEach((b) => (b.onclick = async () => { const ok = await window.api.copy(b.getAttribute('data-copy')).catch(() => false); flash(b, ok); toast(ok ? '복사했습니다. 터미널이나 Claude Code에 붙여 넣으세요.' : COPY_FAIL); }));
  $$('#detail .gask .gcopy').forEach((b) => { b.textContent = 'Claude Code로 고치기'; b.onclick = () => clOpen({ text: b.getAttribute('data-copy'), cwd: rowPlace(r) }); const n = b.closest('.gask').nextElementSibling; if (n && n.matches('p.gnote')) n.textContent = '이 항목 하나만 맡깁니다. 바뀔 내용을 먼저 보여 준 뒤 좋다고 하면 고칩니다.'; });
  $$('#detail .gopen').forEach((b) => (b.onclick = async () => { const x = await window.api.openPath(b.dataset.path); if (!x.ok) toast('열지 못했습니다: ' + (x.error || '')); }));
  $$('#detail .gfinder').forEach((b) => (b.onclick = () => window.api.showInFolder(b.dataset.path)));
  $$('#detail .gignore').forEach((b) => (b.onclick = async () => {
    S.ignore = await window.api.ignore(r.id, { name: r.title, todo: r.where_short, sig: r.sig, size: r.size }, true);
    current = null; renderHome(); drawNav(); renderRows(); renderIgnore(); toast('숨겼습니다. 다음 검사에도 나오지 않습니다. "숨김 항목"에서 되돌릴 수 있습니다.');
  }));
  document.querySelector('.detail').scrollTop = 0;  // 다른 항목을 누르면 해결 방법 맨 위부터
}
$('#report-btn').onclick = () => S.lastDir && window.api.openReport(S.lastDir, 'fixplan.html');  // 전체 보고서(해결 계획 한 장)
// AI에게 넘길 지시서: 지금 보는 묶음(전체면 조치 필요·확인 권장)을 AI가 읽는 파일로 다운로드 폴더에 만들고, 넘기는 법을 오른쪽에 보인다
const SCOPE_TXT = { act: '조치 필요·확인 권장', red: '조치 필요', yellow: '확인 권장', gray: '참고' };
$('#ai-btn').onclick = async () => {
  if (!S || !S.lastDir) return;
  const r = await window.api.aiReport(S.lastDir, filter);
  if (!r.ok) { if (!r.canceled) toast('저장하지 못했습니다: ' + (r.error || '')); return; }
  showAiHelp(r);
};
let lastAi = null;
document.addEventListener('click', async (ev) => {  // "다른 곳에 저장…": 만든 지시서를 고른 곳에도 두고, 붙여 넣을 문장도 그 위치로
  const b = ev.target.closest && ev.target.closest('.gsaveas');
  if (!b || !lastAi) return;
  const r2 = await window.api.aiSaveAs(b.dataset.path);
  if (!r2.ok) { if (!r2.canceled) toast('저장하지 못했습니다: ' + (r2.error || '')); return; }
  showAiHelp({ ...lastAi, path: r2.path });
});
function showAiHelp(r) {
  current = null;
  $$('#rows .item').forEach((x) => x.classList.remove('on'));
  $('#browser-btn').disabled = true;
  const say = `${r.path} 파일을 읽고, 맨 위 "이 지시서를 받은 AI에게" 규칙대로 해 줘. 먼저 모두 확인하고, 물어볼 것은 한 번에 모아 쉬운 말로 물어봐 줘.`;
  lastAi = r;
  $('#detail').innerHTML = `<div class="aihelp" data-path="${esc(r.path)}"><span class="gbadge y">AI에게 넘길 지시서</span><h1 class="gt">지시서를 만들었습니다 (${r.count}개 항목)</h1>
    <div class="gmeta">${esc(SCOPE_TXT[r.scope] || '')} · <code>${esc(r.path)}</code></div>
    <p class="gnote">앱은 AI를 직접 부르지 않습니다. Claude Code를 쓰시면 아래 파란 단추로 바로 넘길 수 있습니다. 다른 AI를 쓰시면 아래 문장을 복사해 붙여 넣으세요.</p>
    <div class="gbtns gask"><button class="gcopy" id="ai-go">Claude Code로 넘기기</button></div>
    <div class="gbtns"><button class="gfinder" data-path="${esc(r.path)}">Finder에서 보기</button><button class="gopen" data-path="${esc(r.path)}">파일 열기</button><button class="gsaveas" data-path="${esc(r.path)}">다른 곳에 저장…</button></div>
    <div class="gsec"><h3>진행 순서</h3><p>AI가 읽는 글이라 직접 읽지 않으셔도 됩니다.</p>
      <ol><li>AI가 모두 확인한 뒤 <b>바꿀 것과 정해 주실 것을 한 번에</b> 물어봅니다. 그 전에는 아무것도 바꾸지 않습니다.</li><li><b>"추천대로"</b>라고 답하면 끝까지 합니다. 빼고 싶은 것은 그때 말하면 됩니다.</li><li>끝나면 좋아진 것과 더 하실 일을 짧게 알려 줍니다.</li></ol></div>
    <div class="gsec"><h3>다른 AI 사용 방법</h3><p class="gnote">아래 문장을 복사해 쓰는 AI에 붙여 넣으세요.</p>
      <div class="gcmd"><code class="wrap">${esc(say)}</code><button class="gcopy p" data-copy="${esc(say)}">복사</button></div>
      <ul class="aitools">
        <li><b>Claude Code · Codex · Gemini CLI (터미널)</b> — 터미널에서 <code>claude</code>(또는 <code>codex</code>, <code>gemini</code>)를 열고 문장을 붙여 넣습니다. 파일을 바꿀 때마다 허락을 묻습니다.</li>
        <li><b>Cursor</b> — 채팅 창에 문장을 붙여 넣습니다(파일을 채팅 창에 끌어다 놓아도 됩니다).</li>
        <li><b>ChatGPT · Gemini (웹)</b> — 파일을 첨부할 수 있지만, 웹 AI는 이 PC의 파일을 직접 보거나 고치지 못합니다. AI가 알려 주는 확인 명령을 터미널에서 돌려 결과를 붙여 넣어 주세요.</li>
      </ul></div>
    <div class="gsec warn"><h3>전송 전 확인</h3><p>이 파일에는 이 PC의 파일 경로와 규칙 문장 일부가 들어 있습니다. 회사 밖 서비스(웹 AI 등)에 올리기 전에 회사 규정을 확인하세요.</p></div>
    <div class="gsec ok"><h3>완료 후</h3><p>앱에서 "다시 검사"를 누르세요. 고친 것은 목록에서 사라지고, AI가 그대로 두기로 한 것도 내용이 달라질 때까지 다시 나오지 않습니다.</p></div></div>`;
  $$('#detail .gcopy').forEach((b) => (b.onclick = async () => { const ok = await window.api.copy(b.getAttribute('data-copy')).catch(() => false); flash(b, ok); toast(ok ? '복사했습니다. 쓰는 AI에 붙여 넣으세요.' : COPY_FAIL); }));
  $('#ai-go').onclick = () => clOpen({ text: say, cwd: S.home });
  $$('#detail .gopen').forEach((b) => (b.onclick = async () => { const x = await window.api.openPath(b.dataset.path); if (!x.ok) toast('열지 못했습니다: ' + (x.error || '')); }));
  $$('#detail .gfinder').forEach((b) => (b.onclick = () => window.api.showInFolder(b.dataset.path)));
  document.querySelector('.detail').scrollTop = 0;
  toast(`AI에게 넘길 지시서를 만들었습니다 (${r.count}개 항목)`);
}
$('#browser-btn').onclick = () => { const r = current && S.plan.rows.find((x) => x.id === current); if (r) window.api.openReport(S.lastDir, r.guide_page); };

function renderHistory() {
  const rs = S.reports || [];
  $('#hist').innerHTML = rs.slice().reverse().map((h) => {
    const d = h.change ? h.change.text : '첫 검사';
    return `<tr class="h"><td>${esc(fmtNow(h.now))}</td><td class="${h.red ? 'red' : ''}">${h.red}</td><td class="${h.yellow ? 'yel' : ''}">${h.yellow}</td><td>${h.gray}</td><td>${esc(d)}${h.ignored ? ` · 숨김 항목 ${h.ignored}` : ''}</td><td></td></tr>`;
  }).join('') || '<tr><td colspan="6" class="muted">아직 기록이 없습니다.</td></tr>';
}

// 변화 추이: 주(길면 달)마다 열 때 읽는 양과 잃은 시간. 견줄 것이 둘은 있어야 보인다
const TR_H = 90;
function trChart(rows, key, by, txt) {
  const max = Math.max(...rows.map((x) => x[key] || 0), 1);
  return `<div class="trc">${rows.map((x) => { const v = x[key]; const d = x.at.split('-'); return `<div class="${v === null ? 'no' : ''}">${v === null ? '–' : esc(txt(v))}${v === null ? '' : `<i style="height:${Math.max(2, Math.round((v / max) * TR_H))}px"></i>`}${by === 'month' ? `${+d[1]}월` : `${+d[1]}/${+d[2]}`}</div>`; }).join('')}</div>`;
}
function renderTrend() {
  const t = GN && GN.trend;
  const blocks = !t ? [] : [['start', '세션을 열 때 읽는 양', (v) => `${(v / 1e4).toFixed(1)}만`], ['lost', '10시간 일할 때 잃은 시간', (v) => `${nf(Math.round(v))}분`]].map(([k, name, txt]) => {
    const has = t.rows.filter((x) => x[k] !== null);
    if (has.length < 2) return '';
    if (k === 'start') return `<div class="trb"><p><b>${name}: 최근 ${txt(has[has.length - 1][k])} 토큰</b></p>${trChart(t.rows, k, t.by, txt)}</div>`;      // 폴더가 섞여 있어 늘고 줄었다고 하지 않는다
    const [a, b] = [has[0][k], has[has.length - 1][k]];
    const pc = a ? Math.round((Math.abs(b - a) / a) * 100) : 0;
    const say = pc <= 10 ? '처음과 비슷합니다' : `처음보다 ${pc}% ${b < a ? '줄었습니다' : '늘었습니다'}`;
    return `<div class="trb"><p><b>${name}: ${say}</b></p>${trChart(t.rows, k, t.by, txt)}</div>`;
  }).filter(Boolean);
  $('#tr').hidden = !blocks.length;
  const ev = blocks.length ? t.rows.flatMap((x) => x.changes.map((c) => `<li>${esc(gnDay(x.at))}${t.by === 'month' ? '부터 한 달' : ' 주'}: ${esc(gnChange(c))}</li>`)) : [];
  $('#tr-body').innerHTML = blocks.join('') + (ev.length ? `<p class="muted">변경 내역</p><ul>${ev.join('')}</ul>` : '') + (blocks.length ? `<p class="muted small">${t.by === 'month' ? '달' : '주'}마다 묶은 값입니다. “–”는 기록이 적어 값을 내지 않은 때입니다. 어떤 프로젝트에서 일했는지에 따라서도 달라집니다.</p>` : '');
}

// 플러그인 한눈에 보기
const plNorm = (s) => String(s).replace(/[^a-zA-Z0-9_-]/g, '_');
function plRows() {
  const L = (GN && GN.listing) || {};
  return ((S.plan && S.plan.plugtable) || []).map((p) => {
    const w = GN ? GN.causes.find((c) => c.kind === 'hook' && plNorm(String(c.owner).replace(/^plugin:/, '')) === plNorm(p.name) && String(c.owner).startsWith('plugin:')) : null;
    return { ...p, chars: L[p.name] || 0, share: L['*'] ? (L[p.name] || 0) / L['*'] : null, wait: w ? w.s : 0 };
  });
}
function renderPlugs() {
  const has = S.plan && Array.isArray(S.plan.plugtable);
  const rs = plRows();
  const on = rs.filter((p) => p.on).sort((a, b) => a.used - b.used || (b.share || 0) - (a.share || 0) || b.wait - a.wait);
  const off = rs.filter((p) => !p.on);
  const idle = on.filter((p) => !p.used);
  $('#pl-top').innerHTML = `<div class="note">${!has ? '아직 볼 것이 없습니다. 홈에서 <b>지금 검사</b>를 누르면 나옵니다.' : !rs.length ? '깔아 둔 플러그인이 없습니다.' : !on.length ? '켜 둔 플러그인이 없습니다.' : `<b>켜 둔 ${nf(on.length)}개 중 ${idle.length ? `${nf(idle.length)}개는 최근 ${nf(S.plan.days)}일 동안 부른 기록이 없습니다.</b> 안 부른 것부터 보여 줍니다. 저절로 도는 훅으로 일하는 플러그인도 있으니, 하는 일을 보고 정하세요.` : `안 쓰는 것이 없습니다.</b> 모두 최근 ${nf(S.plan.days)}일 안에 불렀습니다.`}`}</div>`;
  const card = (p) => `<article class="pg" data-id="${esc(p.id)}"><h3>${esc(p.name)}</h3><p class="muted">${esc(p.what || '만든 곳의 설명이 없습니다')}</p>`
    + (p.on ? `<div class="num"><span>부른 횟수(${nf(S.plan.days)}일)<b>${nf(p.used)}번</b></span><span>목록에서 차지하는 몫(최근 세션)<b>${p.share === null ? '확인 못 함' : p.share > 0 && p.share < 0.01 ? '1% 미만' : `${Math.round(p.share * 100)}%`}</b></span><span>저절로 도는 훅<b>${p.hooks ? `${nf(p.hooks)}개` : '없음'}</b></span><span>훅을 기다린 시간<b>${!p.hooks ? '없음' : !GN ? '확인 못 함' : p.wait < 60 ? '1분 미만' : gnMin(p.wait)}</b></span></div>` : '')
    + `<button class="btn g" data-on="${p.on ? 0 : 1}">${p.on ? '끄기' : '켜기'} 명령 복사</button>${p.on ? ' <button class="btn g" data-on="1">되돌리기 명령 복사</button>' : ''}</article>`;
  $('#pl-list').innerHTML = on.map(card).join('') + (off.length ? `<h3>꺼진 플러그인</h3>${off.map(card).join('')}` : '');
  $('#pl-how').hidden = !on.length;
}
$('#pl-list').onclick = async (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  const on = +b.dataset.on;
  const done = await window.api.copy(gnCmd({ id: b.closest('[data-id]').dataset.id }, on)).catch(() => false);
  $('#pl-msg').textContent = done ? `복사했습니다. 터미널에 붙여 넣으세요. ${on ? '' : '함께 들어 있는 skill과 훅도 꺼집니다. '}새로 여는 대화부터 바뀝니다.` : COPY_FAIL;
};

function renderIgnore() {
  const it = (S.ignore && S.ignore.items) || [];
  $('#ign').innerHTML = it.map((x) => `<tr class="i" data-id="${esc(x.id)}"><td>${esc(x.name)}</td><td>${esc(x.todo)}${x.by === 'ai' ? `<div class="muted small">AI가 확인하고 그대로 둠${x.why ? `: ${esc(x.why)}` : ''}</div>` : ''}</td><td>${esc(x.added)}</td><td class="act"><button>되돌리기</button></td></tr>`).join('') || '<tr><td colspan="4" class="muted">숨김 항목이 없습니다.</td></tr>';
  const hid = RP ? RP.groups.filter((g) => g.hidden).length : 0;
  const kept = GN ? GN.causes.filter((c) => c.keep).length : 0;
  $('#ign-etc').hidden = !(hid || kept);
  $('#ign-etc').textContent = `다른 화면에서 숨긴 것은 그 화면 아래에서 되돌립니다: ${[hid ? `규칙 관리 ${nf(hid)}개` : '', kept ? `시간 분석의 “그대로 두기” ${nf(kept)}개` : ''].filter(Boolean).join(', ')}`;
  $$('#ign tr.i button').forEach((b) => (b.onclick = async () => { S.ignore = await window.api.ignore(b.closest('tr').dataset.id, null, false); renderHome(); drawNav(); renderIgnore(); renderRows(); }));
}

const tilde = (p) => (S && S.home && (p === S.home || p.startsWith(S.home + '/')) ? '~' + p.slice(S.home.length) : p);
function renderSettings() {
  $('#upd-ver').textContent = S.version || '';
  const c = S.config || {};
  $('#set-vague').checked = !!(c.checks && c.checks.vague && c.checks.vague.enabled);
  const list = (sel, key) => {
    const xs = c[key] || [];
    $(sel).innerHTML = xs.map((x, i) => `<li class="f"><span>${esc(tilde(x))}</span><button class="frm" data-i="${i}">빼기</button></li>`).join('') || '<li class="none">없음</li>';
    $$(`${sel} .frm`).forEach((b) => (b.onclick = () => { c[key] = xs.filter((_, j) => j !== +b.dataset.i); saveConfig(c); }));
  };
  list('#inc-list', 'targets_include');
  list('#exc-list', 'targets_exclude');
}
async function saveConfig(c) {  // 고치는 즉시 저장(저장 버튼 없음)
  S.config = await window.api.config(c);
  renderSettings();
  $('#set-msg').textContent = '저장했습니다. 다음 검사부터 적용됩니다.';
}
$('#set-vague').onchange = () => {
  const c = S.config || {};
  c.checks = c.checks || {};
  c.checks.vague = { ...(c.checks.vague || {}), enabled: $('#set-vague').checked };
  saveConfig(c);
};
const addFolder = (key, title) => async () => {
  const p = await window.api.pickFolder(title);
  if (!p) return;
  const c = S.config || {};
  c[key] = (c[key] || []).filter((x) => x !== p).concat([p]);
  saveConfig(c);
};
$('#inc-add').onclick = addFolder('targets_include', '검사에 넣을 프로젝트 폴더 고르기');
$('#exc-add').onclick = addFolder('targets_exclude', '검사하지 않을 폴더 고르기');
let releasePage = '';
let installCmd = '';
$('#upd-btn').onclick = async () => {
  $('#upd-btn').disabled = true;
  $('#upd-msg').textContent = '확인하는 중…';
  const r = await window.api.checkUpdate();
  $('#upd-btn').disabled = false;
  releasePage = r.page;
  installCmd = r.cmd || '';
  $('#upd-now').hidden = !(r.state === 'new' && r.self);  // 스스로 바꿀 수 있으면 버튼 하나로
  $('#upd-copy').hidden = !(r.state === 'new' && !r.self && installCmd);  // 못 하면(개발 중·설치 파일 안에서 연 앱) 설치 명령
  $('#upd-open').hidden = r.state === 'latest';
  $('#upd-msg').textContent = r.state === 'latest' ? `최신입니다 (${r.cur})`
    : r.state === 'new' && r.self ? `새 버전 ${r.latest}이(가) 있습니다 — "지금 업데이트"를 누르면 받아서 바꾸고 다시 엽니다(검사 기록·설정은 그대로)`
    : r.state === 'new' ? `새 버전 ${r.latest}이(가) 있습니다 — ${COPY_HOW}`
    : `확인하지 못했습니다(인터넷·회사망 문제일 수 있음: ${r.error}). Release 페이지에서 직접 확인할 수 있습니다`;
};
const COPY_HOW = '"설치 명령 복사"를 누르고 터미널(Spotlight에서 "터미널")에 붙여 넣어 Enter를 누르세요. 앱이 닫히고 새 버전으로 다시 열립니다';
window.api.onUpdateProgress((m) => { $('#upd-msg').textContent = m; });
$('#upd-now').onclick = async () => {
  $('#upd-now').disabled = true;
  $('#upd-btn').disabled = true;
  const r = await window.api.doUpdate(!scanning);
  if (r.ok) return;  // 곧 새 버전으로 다시 열린다
  $('#upd-now').disabled = false;
  $('#upd-btn').disabled = false;
  if (r.busy) { $('#upd-msg').textContent = `${r.error}.`; return; }  // 고장이 아니라 바쁜 것: 단추를 그대로 둔다
  $('#upd-now').hidden = true;
  $('#upd-copy').hidden = !installCmd;
  $('#upd-msg').textContent = `업데이트하지 못했습니다: ${r.error}. 깔린 앱은 그대로입니다. 대신 ${COPY_HOW}`;
};
$('#s-report').onclick = () => fbOpen();
$('#upd-open').onclick = () => window.api.openRelease(releasePage);
$('#upd-copy').onclick = async () => { const ok = await window.api.copy(installCmd).catch(() => false); $('#upd-copy').textContent = ok ? '복사했습니다' : '복사하지 못했습니다 — 글을 직접 골라 복사하세요'; if (!ok) toast(COPY_FAIL); setTimeout(() => { $('#upd-copy').textContent = '설치 명령 복사'; }, ok ? 2000 : 5000); };

const STAGES = ['targets', 'transcripts', 'check', 'render'];
const PROT_MSG = (f) => `${f.join('·')} 폴더에서 Claude Code를 쓴 프로젝트가 있어, macOS가 "Agent Doctor이(가) … 폴더의 파일에 접근하려고 합니다"라고 물을 수 있습니다. "허용"을 누르면 그 프로젝트도 검사합니다(읽기만 하고 파일은 바꾸지 않음). "허용 안 함"을 누르면 그 프로젝트는 검사하지 못합니다.`;
window.api.onProgress((p) => {
  if (p.stage === 'protected') { $('#s-prot').textContent = PROT_MSG(p.folders || []); $('#s-prot').hidden = false; return; }  // 허용 창보다 먼저 이유를 보인다
  const i = STAGES.indexOf(p.stage);
  const last = p.stage === 'done' ? STAGES.length : i;   // 다 끝났다는 소식이면 네 단계 모두 끝남(진단서 줄은 따로)
  $$('#scan tr[data-st]').forEach((tr, k) => { tr.lastElementChild.textContent = k < last ? '✓ 끝남' : k === last && k < STAGES.length ? '진행 중' : '대기'; });
  let pct = i >= 0 ? (i / STAGES.length) * 100 : 100;
  const part = p.total ? Math.min(1, p.done / p.total) : 0;  // 단계 안에서 얼마나 했나
  if (p.stage === 'transcripts' && p.total) { pct = 25 + part * 25; $('#s-msg').textContent = `대화 기록을 읽는 중 (${nf(p.done)} / ${nf(p.total)})`; }
  else if (p.stage === 'check' && p.total) { pct = 50 + part * 25; $('#s-msg').textContent = `여러 곳에 같은 내용이 있는지 보는 중 (${nf(p.done)} / ${nf(p.total)}줄)`; }
  else if (p.stage === 'check') $('#s-msg').textContent = `파일 ${nf(p.files)}개를 점검하는 중`;
  else if (p.stage === 'render' && p.total) { pct = 75 + part * 25; $('#s-msg').textContent = `해결 계획을 만드는 중 — ${p.step || ''} 찾기 (${nf(p.done)} / ${nf(p.total)})`; }
  else if (p.stage === 'render') $('#s-msg').textContent = '해결 계획을 만드는 중';
  else if (p.stage === 'done') pct = 100;
  $('#prog-bar').style.width = pct + '%';
});

// 검사·진단은 한 번에 하나: 도는 동안 아래 단추를 모두 여기서만 잠그고 푼다(사람 결정 2026-12-24)
const LOCK_BTNS = ['#h-stop-b', '#sz-tidy', '#ck-scan', '#wk-again', '#scan-btn', '#rescan', '#scan-start', '#dg-make', '#dg-remake', '#dg-m-plan', '#dg-r-plan', '#dg-yes', '#h-share', '#rp-plan', '#rp-yes', '#ly-plan', '#ly-yes'];
let locked = false;
let planOk = false;  // 지금 보이는 계획을 실행할 수 있나
function drawLock() {
  $('#cancel-btn').disabled = !locked;   // 멈추기는 검사나 진단서 만들기가 도는 동안만
  LOCK_BTNS.forEach((b) => { $(b).disabled = locked || ((b === '#scan-btn' || b === '#dg-remake' || b === '#dg-make') && !(S && S.python)) || (b === '#dg-yes' && !planOk) || (b === '#rp-yes' && !rpOk) || (b === '#ly-yes' && !lyOkRun); });
  $$('#h-one [data-lock]').forEach((b) => { b.disabled = locked || !(S && S.python); });
  $('#rp-cancel').hidden = !rpBusy;
  $('#ly-cancel').hidden = !lyRunning;
  dcHold(locked);
}
function lockBtns(on) { locked = on; drawLock(); }
async function scan() {
  lockBtns(true);
  closePlan();  // 열어 둔 계획은 닫고 동의도 지운다(검사 중에 체크를 바꿔 화면과 다른 동의로 보내지 않게)
  $('#s-done').hidden = true;
  scanning = true;
  renderRows();
  try { await scanSteps(); } finally { scanning = false; lockBtns(false); drawNav(); renderRows(); }  // 오류가 나도 단추가 잠긴 채 남지 않게
}
const GATHER_STOP = '설정 검사는 끝났고, 그 뒤는 멈췄습니다. 작업 기록, 시간 분석, 규칙 관리에는 전에 모은 것이 남아 있을 수 있습니다.';
const DIAG_STOP = '설정 검사는 끝났고, 진단서 만들기는 멈췄습니다.';   // 홈과 검사 화면이 같은 말을 하게
async function scanSteps() {
  scanStop = false;
  go('scan');
  $('#prog-bar').style.width = '2%';
  $('#dg-msg').textContent = '';   // 지난 실행의 "멈췄습니다"가 새 결과 옆에 남지 않게
  $('#s-msg').textContent = '검사를 시작했습니다…';
  $$('#scan tr[data-st]').forEach((tr) => (tr.lastElementChild.textContent = '대기'));
  $('#s-err').hidden = true;
  $('#s-prot').hidden = true;
  let r;
  try { r = await window.api.scan(); } catch (e) { r = { ok: false, error: String((e && e.message) || e) }; }
  if (!r.ok && r.busy) { $('#s-msg').textContent = '다른 검사나 진단이 실행 중입니다. 끝난 뒤 "지금 검사"를 다시 누르세요.'; return; }
  if (!r.ok && r.cancelled) { $('#s-msg').textContent = $('#dg-msg').textContent = '검사를 멈췄습니다. 보이는 결과는 그 전 검사의 것입니다. 다시 하려면 검사 버튼을 누르세요.'; return; }
  if (!r.ok) {
    $('#s-msg').textContent = '검사하지 못했습니다: ' + r.error;
    if (r.errFile) { $('#s-err-path').textContent = r.errFile; $('#s-err').hidden = false; $('#s-err-open').onclick = () => window.api.showInFolder(r.errFile); }
    return;
  }
  // 이 PC 안에서만 모은다: 이번 주 한 일·잃은 시간·다시 말한 것. 진단서보다 먼저 해서, 진단서에서 멈춰도 옛 자료가 남지 않게
  const gather = $('#scan tr[data-st=gain]');
  gather.lastElementChild.textContent = '진행 중';
  $('#s-msg').textContent = '설정 검사를 마쳤습니다. 한 일과 잃은 시간을 모으는 중…';
  let stopped = false;
  for (const f of [() => window.api.work(), () => window.api.gains('refresh'), () => window.api.repeats('refresh', 'scan'), () => window.api.keep('refresh'), () => window.api.docs('refresh'), () => window.api.layout('refresh')]) {   // 못 해도 검사 결과는 그대로
    const x = await f().catch(() => null);
    if (scanStop || (x && x.cancelled)) { stopped = true; break; }
  }
  gather.lastElementChild.textContent = stopped ? '멈춤' : '✓ 끝남';
  // 이어서 진단서(결론·개선안)도 만든다. 브라우저는 열지 않고 홈에 결론을 보인다
  const row = $('#scan tr[data-st=diag]');
  let d;
  if (stopped) d = { ok: false, cancelled: true };
  else {
    row.lastElementChild.textContent = '진행 중';
    $('#s-msg').textContent = '진단서(결론·개선안)를 만드는 중…';
    try { d = await window.api.diagRun('base', { open: false }); } catch (e) { d = { ok: false, error: String((e && e.message) || e) }; }
  }
  row.lastElementChild.textContent = d && d.ok ? '✓ 끝남' : '못 함';
  const why = stopped ? GATHER_STOP : DIAG_STOP;
  if (!(d && d.ok)) $('#dg-msg').textContent = d && d.cancelled ? why : `진단서는 만들지 못했습니다: ${(d && d.error) || '알 수 없음'}`;
  allTasks = false;
  current = null;   // 열려 있던 해결 방법도 새 결과로 다시 그린다(옛 줄 수가 남지 않게)
  await load();
  setFilter('all');
  $('#prog-bar').style.width = '100%';
  $('#s-msg').textContent = `검사를 마쳤습니다(${S.plan ? fmtNow(S.plan.now) : ''}).${d && d.ok ? '' : d && d.cancelled ? ` ${why}` : ' 진단서는 만들지 못했습니다 — 까닭은 검사 결과에 있습니다.'}`;
  $('#s-done').hidden = false;
  if ($('#scan').classList.contains('on')) go('home');   // 그사이 다른 화면을 보고 있으면 끌고 가지 않는다
  else toast2('검사가 끝났습니다');
}
$('#scan-btn').onclick = scan;
$('#h-stop-x').onclick = async () => { SP = await window.api.stopped('close').catch(() => SP); renderHome(); };
$('#h-stop-b').onclick = async () => { const k = SP && SP.kind; $('#h-stop-x').click(); if (k === 'repeats') { go('repeats'); rpPlan(); } else if (k === 'layout') { go('docs'); lyPlan(); } else if (k) diagPlan(k); };   // 계획만 보인다. 보내는 것은 동의한 뒤
// 저장 공간
const mb = (n) => (n >= 1e6 ? `${nf(Math.round(n / 1e6))}MB` : '1MB 미만');
async function renderStorage(op) {
  const r = await window.api.storage(op).catch(() => null);
  if (!r || r.busy || r.reports === undefined) { $('#sz-msg').textContent = r && r.busy ? '검사나 분석이 끝난 뒤에 다시 눌러 주세요.' : '용량을 재지 못했습니다.'; return; }
  $('#sz-text').textContent = `모두 ${mb(r.reports + r.diags + r.cache)} — 검사 기록 ${mb(r.reports)} · 진단서 ${mb(r.diags)} · 임시 파일 ${mb(r.cache)}`;
  $('#sz-tidy').hidden = r.extra < 1e6;
  $('#sz-none').hidden = r.extra >= 1e6;
  $('#sz-tidy').textContent = `지금 정리(${mb(r.extra)} 줄어듦)`;
  $('#sz-msg').textContent = op ? (r.ok ? '정리했습니다.' : `${nf(r.failed)}개는 지우지 못했습니다. 앱을 다시 연 뒤 눌러 주세요.`) : '';
}
$('#sz-tidy').onclick = () => renderStorage('tidy');
$('.side a[data-s=settings]').addEventListener('click', () => renderStorage());
// 동료에게 보낼 설치 안내
$('#inv-copy').onclick = async () => {
  const text = `Claude Code를 쓰신다면 "AI 설정 진단" 앱을 써 보세요. 막히고 기다리느라 잃은 시간, 되풀이해 말한 것, 이번 주 한 일을 정리해 보여 줍니다.

준비물: Apple 칩(M1 이후) Mac, macOS 13 이상, 이 Mac에서 Claude Code를 써 온 기록

설치하는 법
1. 돋보기(Spotlight)에서 "터미널"을 찾아 엽니다.
2. 아래 한 줄을 붙여 넣고 Enter를 누릅니다.

${S.installCmd}

3. 앱이 열리면 "지금 검사"를 누릅니다. 보통 1분 안팎입니다.

Claude Code 대화 기록과 설정, 프로젝트 문서를 읽기만 합니다. 파일을 바꾸지 않고, 검사한 내용은 Mac 밖으로 보내지 않습니다. 내 말이나 문서를 Claude에게 보내는 추가 분석은 무엇을 보내는지 보고 동의할 때만 합니다.
자세한 설명: ${S.homeUrl}`;
  const ok = await window.api.copy(text).catch(() => false);
  $('#inv-msg').textContent = ok ? '복사했습니다.' : COPY_FAIL;
};
$('#rescan').onclick = scan;
$('#ck-scan').onclick = scan;
$('#scan-start').onclick = scan;
$('#cancel-btn').onclick = () => { scanStop = true; return window.api.cancel(); };

// ---------- 진단서
let dgTimer = null;
function renderMore() {   // 홈 "더 보기": 효과 표·추가 분석·진단서 만든 때
  const d = S.diag;
  const sm = (dgNow() || {}).summary || {};   // 옛 진단서의 결론·효과는 새 검사 옆에 두지 않는다
  $('#h-more-diag').hidden = !S.plan && !d;   // 처음에는 개인정보와 용어 설명만
  $('#dg-one-t').hidden = !sm.one;
  $('#dg-one').textContent = sm.one || '';
  $('#dg-eff').innerHTML = (sm.eff || []).map((e) => `<div class="er"><b>${esc(e.k)}</b><span>${esc(e.v)}</span><span class="src">${esc(e.src || '')}</span>${e.d ? `<div class="muted small">${esc(e.d)}</div>` : ''}</div>`).join('');
  $('#dg-last').textContent = d ? `마지막 진단서: ${fmtNow(localStamp(d.at))} · 사람 세션 ${nf(d.sessions)}개 · 최근 ${(d.summary || {}).days || d.days || 30}일 기록${diagOld() ? ' · 이 검사보다 오래됨' : ''}` : '아직 만들지 않았습니다.';
  const at = (x) => fmtNow(String(x || '').replace(' ', 'T'));
  const lastTry = (t) => (t ? ` · 마지막 시도(${at(t.at)})는 실패: ${t.error}` : '');
  $('#dg-m-at').textContent = d && d.measure_at ? (d.measure_error ? `실측: ${at(d.measure_at)} — 하지 못함(${d.measure_error})` : `실측: ${at(d.measure_at)}에 잰 값이 진단서에 들어 있습니다${lastTry(d.measure_last_try)}`) : '';
  const rc = d && d.review_recheck;
  const stale = rc && rc.now < rc.total ? ` · 받은 뒤 문서가 바뀜(인용 ${rc.total}개 중 ${rc.now}개만 지금 파일에 있음) — 다시 분석 권함` : '';
  $('#dg-r-at').textContent = d && d.review_at ? `내용 분석: ${at(d.review_at)}${d.review_error ? ` — 받지 못함(${d.review_error})` : ` — 제안 ${nf(d.review_n)}개`}${stale}${lastTry(d.review_last_try)}` : '';
}
const localStamp = (iso) => { const t = new Date(iso); if (isNaN(t)) return ''; const p = (n) => String(n).padStart(2, '0'); return `${t.getFullYear()}-${p(t.getMonth() + 1)}-${p(t.getDate())}T${p(t.getHours())}:${p(t.getMinutes())}`; };
$('#h-line').onclick = async () => {
  const ok = await window.api.copy(window.Verdict.reportLine(S.plan, verdictNow(), S.change, S.diag, ignoredIds())).catch(() => false);
  flash($('#h-line'), ok);
};
function dgBusy(on, msg) {
  $('#s-lock').hidden = !on;
  lockBtns(on);
  $('#dg-cancel').hidden = !on;
  clearInterval(dgTimer);
  if (on) $('#dg-msg').scrollIntoView({ block: 'nearest' });
  if (on) { const t0 = Date.now(); const tick = () => { $('#dg-msg').textContent = `${msg} ${Math.round((Date.now() - t0) / 1000)}초`; }; tick(); dgTimer = setInterval(tick, 1000); }
}
async function diagRun(kind) {
  $('#dg-plan').hidden = true;
  $('#dg-err').hidden = true;
  dgBusy(true, kind === 'review' ? '내용 분석 중(Claude 답을 기다림, 보통 2~3분)…' : kind === 'measure' ? '실측 중(Claude를 차례로 실행)…' : '진단서를 만드는 중…');
  let r;
  try { r = await window.api.diagRun(kind); } catch (e) { r = { ok: false, error: String((e && e.message) || e) }; } finally { dgBusy(false); }  // 오류가 나도 단추가 잠긴 채 남지 않게
  if (r.busy) { $('#dg-msg').textContent = '이미 검사나 진단이 실행 중입니다. 끝난 뒤 다시 누르세요.'; return; }
  if (r.cancelled) { $('#dg-msg').textContent = '멈췄습니다. 만들던 진단서는 남기지 않았습니다.'; return; }
  if (r.planChanged) { await diagPlan(kind, '계획을 본 뒤 보낼 내용이 바뀌어 보내지 않았습니다. 아래 새 계획을 확인하세요.'); return; }
  if (r.expired) { $('#dg-msg').textContent = r.error; return; }
  if (!r.ok) {
    $('#dg-msg').textContent = '진단서를 만들지 못했습니다: ' + r.error;
    if (r.errFile) { $('#dg-err-path').textContent = r.errFile; $('#dg-err').hidden = false; $('#dg-err-open').onclick = () => window.api.showInFolder(r.errFile); }
    return;
  }
  await load();
  const failed = kind === 'review' ? (r.review_error || (r.review_last_try && r.review_last_try.error)) : kind === 'measure' ? (r.measure_error || (r.measure_last_try && r.measure_last_try.error)) : null;
  $('#dg-msg').textContent = failed
    ? `진단서를 만들었지만 ${kind === 'review' ? '내용 분석' : '실측'}은 실패했습니다: ${failed}. 터미널에서 claude를 한 번 실행해 로그인돼 있는지 확인한 뒤 다시 시도하세요. 앞서 받은 결과가 있으면 진단서에 그대로 남아 있습니다.`
    : `진단서를 만들었습니다(${r.secs}초). 브라우저로 열었습니다 — 다시 보려면 "진단서 열기".`;
  $('#dg-msg').dataset.dir = r.dir.split('/').pop();
}
let planKind = '';  // 지금 보이는 계획(measure·review)
let planExclude = keepNames('planExclude');  // 사람이 뺀 문서: 다음에 열어도 뺀 채(모르고 보내지 않게)
function planRows(kind, p) {
  const tok = (t) => (t >= 1e4 ? `약 ${Math.round(t / 1e4).toLocaleString()}만 토큰` : `약 ${Math.round(t).toLocaleString()} 토큰`);
  const rows = kind === 'measure'
    ? [['무엇을', `${(p.target_names || []).join(', ') || '대상 없음'}을(를) 끈 설정과 지금 설정을 번갈아 실행해 첫 답 전에 읽는 양을 잽니다`],
      ['실행', `Claude ${nf(p.runs || 0)}번 · 몇 분 걸릴 수 있습니다`],
      ['사용량', p.est_tokens ? `최대 ${tok(p.est_tokens)}(어림 — 빈 폴더에서 돌려 실제는 더 적음)` : '어림 없음'],
      ['밖으로', p.out || ''], ['안 바뀜', (p.keep || []).join(' · ')], ['결과', p.result || '']]
    : [['보내는 것', `내 문서 ${nf(p.docs || 0)}개 · 문서 약 ${nf(p.doc_chars || 0)}자(지시문을 더해 약 ${nf(p.chars || 0)}자) — Claude(Anthropic)로 갑니다, Claude Code를 쓸 때와 같은 길`],
      ['실행', 'Claude 1번 · 보통 2~3분'], ['사용량', p.est_tokens ? `${tok(p.est_tokens)}(어림 — 기본으로 읽는 양 + 보내는 글 + 답, 실제로 잰 값 아님)` : '어림 없음'], ['받는 것', '합치기·옮기기·줄이기 제안. 근거 인용이 파일에 없는 제안은 버립니다'],
      ...((p.too_big || []).length ? [['빠지는 것', `너무 커서 보내지 않는 문서 ${(p.too_big || []).length}개`]] : [])];
  return rows.map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(v)}</td></tr>`).join('');
}
async function diagPlan(kind, note) {
  $('#dg-plan').hidden = true;
  dgBusy(true, '계획을 세우는 중…');
  let p;
  try { p = await window.api.diagPlan(kind, { exclude: planExclude }); } catch (e) { p = { ok: false, error: String((e && e.message) || e) }; } finally { dgBusy(false); }
  $('#dg-msg').textContent = '';
  $('#dg-plan-note').textContent = note || '';   // 까닭은 창 안에(창 뒤에 가리지 않게)
  $('#dg-plan-note').hidden = !note;
  if (p.busy) { $('#dg-msg').textContent = '이미 검사나 진단이 실행 중입니다.'; return; }
  if (p.cancelled) return;
  if (!p.ok) { $('#dg-msg').textContent = `${note ? note.replace(/ 아래.*$/, '') + ' ' : ''}계획을 세우지 못했습니다: ${p.error}`; return; }
  let t = p.text.replace(/ 동의하면 --yes를 붙여 다시 실행하세요\.?/, '');
  if (p.empty) t = kind === 'measure' ? '지금은 잴 것이 없습니다 — 켜 둔 플러그인 중에 끄기를 권할 만큼 목록이 큰 것이 없습니다. 효과는 플러그인을 끄기 전에 잴 수 있습니다. 이미 끈 것을 재려면 /plugin에서 다시 켜고 재야 합니다.' : planExclude.length ? '보낼 문서를 모두 뺐습니다 — 보낼 문서를 하나 이상 체크하세요.' : '보낼 문서가 없습니다 — 내용 분석할 지시 문서·기억을 찾지 못했습니다.';
  else if (!p.claude) t = `${p.claude_error || 'claude 명령을 찾지 못했습니다'} — 그래서 지금은 실행할 수 없습니다.`;
  $('#dg-plan-h').textContent = kind === 'measure' ? '절감 효과 실측 — 계획' : '내 문서 내용 분석 — 계획';
  $('#dg-plan-rows').innerHTML = p.empty ? '' : planRows(kind, p);
  $('#dg-plan-t').textContent = t;
  const docs = kind === 'review' ? (p.doc_list || []).concat((p.excluded || []).map((x) => ({ path: x.path, label: x.label, chars: null, off: true }))).sort((a, b) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0)) : [];   // 체크를 꺼도 줄 자리가 바뀌지 않게
  $('#dg-plan-docs').hidden = !docs.length;
  $('#dg-plan-list').innerHTML = docs.map((d) => `<li><label><input type="checkbox" data-path="${esc(d.path)}"${d.off ? '' : ' checked'}> <code>${esc(d.label)}</code> <span class="muted small">${d.chars == null ? '보내지 않음' : nf(d.chars) + '자'}</span></label></li>`).join('');
  $$('#dg-plan-list input').forEach((c) => (c.onchange = () => {
    planExclude = $$('#dg-plan-list input').filter((x) => !x.checked).map((x) => x.dataset.path);
    keepSet('planExclude', planExclude);
    diagPlan(kind, '');
  }));
  $('#dg-yes').textContent = kind === 'measure' ? `동의하고 실행(${nf(p.runs || 0)}번)` : '동의하고 보내기';
  $('#dg-yes').hidden = !!p.empty;   // 실행할 것이 없으면 닫기만
  $('#dg-no').textContent = p.empty ? '닫기' : '취소';
  planKind = kind;
  planOk = !!p.canRun;
  drawLock();
  $('#dg-yes').onclick = () => { $('#dg-plan').hidden = true; diagRun(kind); };
  $('#dg-plan').hidden = false;
}
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && $('#share-sheet').hidden && !$('#dg-plan').hidden) $('#dg-no').click(); });   // Esc는 취소(동의도 지움). 공유하기 시트가 위에 떠 있으면 그것만 닫힘
$('#dg-make').onclick = $('#dg-remake').onclick = () => diagRun('base');
$('#dg-open').onclick = () => window.api.diagOpen();
// ---------- 공유하기(공유용 진단서)
const SHARE_LAB = [['prompts', '당신이 Claude에게 친 글', '곳'], ['commands', '막힌 명령의 원문', '줄'], ['hooks', '훅 명령 원문(스크립트 파일 이름만 남김)', '개'], ['quotes', '문서·기억 인용과 Claude 제안 글', '곳'], ['paths', '사용자 이름이 든 경로(→ ~/…)', '곳'], ['sessions', '세션 번호(→ 세션 1, 2…)', '개']];
function shareShow(r) {
  if (r && r.busy) { $('#share-msg').textContent = '검사나 진단이 실행 중입니다 — 끝난 뒤 다시 누르세요.'; return; }
  if (!r || !r.ok) { $('#share-msg').textContent = (r && r.error) || '공유용 파일을 찾지 못했습니다'; return; }
  const h = r.hidden || {};
  const li = SHARE_LAB.filter(([k]) => h[k]).map(([k, t, u]) => `<li>${esc(t)} ${nf(h[k])}${u}</li>`).join('');
  $('#share-hidden').innerHTML = li || '<li>가릴 것이 없었습니다</li>';
  $('#share-h').textContent = `진단서 공유하기 — ${r.file}`;
  $('#share-at').textContent = r.at ? `만든 때: ${fmtNow(localStamp(r.at))}${r.stale ? ' — 지금 검사보다 오래된 진단서입니다. 보내기 전에 검사 결과에서 "진단서 다시 만들기"를 누르세요.' : ''}` : '';
  $('#share-at').className = r.stale ? 'note' : 'muted small';
}
async function openShare() {
  $('#share-msg').textContent = '';
  $('#share-sheet').hidden = false;
  shareShow(await window.api.diagShare('info'));
}
$('#h-share').onclick = openShare;
$('#share-close').onclick = () => { $('#share-sheet').hidden = true; };
$('#share-open').onclick = async () => shareShow(await window.api.diagShare('open'));
$('#share-reveal').onclick = async () => shareShow(await window.api.diagShare('reveal'));
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('#share-sheet').hidden) $('#share-sheet').hidden = true; });
$('#dg-cancel').onclick = () => window.api.diagCancel();
$('#dg-m-plan').onclick = () => diagPlan('measure');
$('#dg-r-plan').onclick = () => diagPlan('review');
function renderClaude(c) {
  const how = { env: '환경 변수 AD_CLAUDE', pick: '직접 고름', shell: '로그인 셸에서 찾음', engine: '자동 — 진단할 때 흔한 자리에서 찾음', later: '자동 — 진단할 때 찾음' }[c.how] || '';
  $('#claude-at').textContent = c.path ? `${c.path} (${how}${c.missing ? ' — 그 파일이 지금 없습니다' : c.notRunnable ? ' — 그 파일은 실행할 수 없습니다' : ''})` : how;
}
$('#claude-pick').onclick = async () => renderClaude(await window.api.claudePick());
$('#claude-auto').onclick = async () => renderClaude(await window.api.claudeAuto());
$$('.side a[data-s=settings]').forEach((a) => a.addEventListener('click', async () => renderClaude(await window.api.claudeInfo())));
function closePlan() { $('#dg-plan').hidden = true; $('#rp-sheet').hidden = true; $('#ly-sheet').hidden = true; planOk = false; rpOk = false; lyOkRun = false; drawLock(); window.api.diagPlanClear(); }
$('#dg-no').onclick = closePlan;

// ---------- 잃은 시간: 원인마다 아낄 수 있는 시간과 줄이는 법 → 바꾼 뒤 앞뒤 견주기
const GN_SMALL = 300;         // 이보다 짧은 원인은 할 일로 권하지 않는다(초)
const GN_NONE = 60;           // 이보다 짧으면 적지도 않는다(초)
const GN_HOME = 600;          // 홈에 보일 만한 크기(초)
const gnMin = (s) => { const m = Math.round(s / 60); return m < 1 ? '1분 미만' : m < 60 ? `${m}분` : `${Math.floor(m / 60)}시간${m % 60 ? ` ${m % 60}분` : ''}`; };
const gnOwner = (c) => { const o = String(c.owner || ''); return o.startsWith('plugin:') ? `${o.slice(7)} 플러그인의 훅` : o.startsWith('settings:') ? `${o.slice(9)} 앱이 내 설정에 넣은 훅` : o.startsWith('settings/') ? `내 설정에 넣은 “${o.slice(9)}” 훅` : { settings: '내 설정에 넣은 훅', shared: '여러 곳에 똑같이 등록된 훅', app: 'Claude 앱 안의 훅', unknown: '지금 설정에 없는 훅(예전 것)' }[o] || '훅'; };
const gnName = (c) => (c.kind === 'wait' ? '친 말이 명령이 끝나기를 기다림' : c.kind === 'block' ? `훅이 도구를 막음${c.title ? `: “${c.title}”` : ''}` : c.kind === 'rewrite' ? `훅이 답을 다시 쓰게 함${c.title ? `: “${c.title}”` : ''}` : `${gnOwner(c)}을 기다림`);
const gnCan = (c) => !c.off && !c.ruled && !c.done && !['app', 'unknown'].includes(c.owner);   // 지금 손댈 수 있는 원인
const gnOpen = () => (GN ? GN.causes.filter((c) => gnCan(c) && !c.keep && c.x >= GN_SMALL) : []);
const gnTodo = () => gnOpen().filter((c) => !c.marked);
const gnWhy = (c) => (c.kind === 'wait' ? `명령이 도는 동안 말을 친 때가 ${nf(c.n)}번 있었고, 한 번에 평균 ${nf(Math.max(1, Math.round(c.s / Math.max(1, c.n))))}초 기다렸습니다. 명령이 오래 돌 때 Ctrl+B를 누르면(tmux에서는 두 번) 명령은 뒤에서 계속 돌고, 친 말을 바로 받습니다.` : c.kind === 'block' ? `${nf(c.n)}번 막았습니다.${c.w ? ` 막힌 뒤 다시 하거나 다른 일로 넘어가기까지 한 번에 평균 ${nf(Math.max(1, Math.round(c.s / c.w)))}초 걸렸습니다${c.w < c.n ? `(이어서 한 일이 없는 ${nf(c.n - c.w)}번은 빼고 셈)` : ''}.` : ''}${c.plugin ? ` 이 글은 ${c.plugin} 플러그인에 들어 있습니다.` : ''}`
  : c.kind === 'rewrite' ? `${nf(c.n)}번 다시 쓰게 했습니다.` : `${nf(c.n)}번 돌았습니다. 훅이 돈 시간은 모두 ${gnMin(c.s)}이고, 다른 훅과 함께 돈 시간을 빼면 ${gnMin(c.x)}입니다.`);
const gnLose = (c) => (c.kind === 'wait' ? '잃는 것: 뒤로 보낸 명령의 결과가 있어야 할 수 있는 일이면, 끝날 때까지 기다리는 것은 같습니다.' : c.kind === 'hook' ? '잃는 것: 그 훅이 해 주던 일(기록, 검사, 알림 등)이 함께 멈춥니다. 필요 없는 것만 끄세요.' : '잃는 것: 막힌 덕에 실수를 피한 때도 있을 수 있습니다. 필요한 검사라면 그대로 두세요.');
const gnAsk = (c) => {
  if (c.kind === 'wait') return `명령이 도는 동안 친 말이 최근 ${GN.days}일 동안 ${nf(c.n)}번 기다려서 약 ${gnMin(c.x)}을 썼어. ~/.claude/CLAUDE.md에 다음 규칙 한 줄을 넣어 줘. 같은 뜻의 규칙이 이미 있으면 새로 넣지 말고 알려 줘. 바꾸기 전에 바뀔 내용을 먼저 보여 줘.\n\n- 1분 넘게 걸릴 명령은 뒤에서 돌리고(run_in_background), 그동안 다른 일을 이어 간다.`;
  const what = c.kind === 'block' ? `Claude Code의 훅이 “${c.title || '이유 없음'}”이라는 글로 도구를 최근 ${GN.days}일 동안 ${nf(c.n)}번 막아서 약 ${gnMin(c.x)}을 썼어.${c.plugin ? ` 이 글은 ${c.plugin} 플러그인에 들어 있어.` : ''}`
    : c.kind === 'rewrite' ? `Claude Code의 훅${c.title ? ` “${c.title}”` : ''}이 답을 끝낼 때 최근 ${GN.days}일 동안 ${nf(c.n)}번 다시 쓰게 해서 약 ${gnMin(c.x)}을 썼어.`
      : `Claude Code에서 ${gnOwner(c)}이 최근 ${GN.days}일 동안 ${nf(c.n)}번 돌아서 약 ${gnMin(c.x)}을 기다렸어.`;
  return `${what}\n1. 어느 훅인지, 무엇을 지키려고 있는 것인지 찾아 줘.\n2. ${c.kind === 'hook' ? '오래 걸리거나 나에게 필요 없는 훅만' : '이 훅만'} 끄거나 덜 자주 돌게 하는 방법과, 그러면 잃는 것을 쉬운 말로 알려 줘.\n3. 바꾸기 전에 바뀔 내용과 되돌리는 방법을 먼저 보여 주고, 내가 좋다고 하면 바꿔 줘.`;
};
const GN_WORD = { less: ['good', '줄었습니다'], more: ['bad', '늘었습니다'], same: ['', '비슷합니다'] };
const gnDrop = (c) => (c.key ? c.before.cause - c.after.cause : 0);
const gnBetter = () => (GN ? GN.changes.filter((c) => c.state === 'ok' && c.kind !== 'on' && c.words[c.key ? 'cause' : 'start'] === 'less').sort((a, b) => gnDrop(b) - gnDrop(a)) : []);      // 홈에는 맨 앞 하나만: 가장 많이 줄어든 것
// 플러그인을 통째로 끄고 켜는 명령(이름과 켠 곳을 아는 것만)
const gnCmd = (c, on) => `claude plugin ${on ? 'enable' : 'disable'} ${/^[\w.@-]+$/.test(c.id) ? c.id : `'${c.id.replace(/'/g, "'\\''")}'`} --scope user`;
const gnCmds = (c) => (c.kind === 'hook' && c.id ? `<details><summary>플러그인 전체 끄기</summary><p class="muted">이 플러그인의 skill과 다른 기능도 함께 꺼집니다. 터미널에서 실행하세요. 앱이 대신 실행하지 않습니다.</p>${[[0, '끄기'], [1, '되돌리기']].map(([on, t]) => `<div class="gcmd"><code>${esc(gnCmd(c, on))}</code><button class="btn g" data-op="cmd" data-on="${on}">${t} 명령 복사</button></div>`).join('')}</details>` : '');
const gnTok = (n) => (n >= 1e4 ? `${(n / 1e4).toFixed(1)}만 토큰` : `${nf(n)} 토큰`);   // 앞뒤 차이가 반올림에 묻히지 않게
const gnRate = (m) => (m === null || m === undefined ? '모름' : `${nf(m)}분`);
const gnChange = (c) => (c.edit ? `내 설정에 넣은 “${c.name}” 훅을 ${c.edit === 'off' ? '뺌' : '고침'}` : c.auto ? '규칙 넣음: 오래 걸리는 명령은 뒤에서 돌리기' : c.kind === 'off' ? `${c.name} 플러그인 끔` : c.kind === 'on' ? `${c.name} 플러그인 켬` : gnName(c.key.startsWith('hook|') ? { kind: 'hook', owner: c.name } : { kind: c.key.split('|')[0], title: c.name }));
const dayOnly = (s) => s.replace(/ (?:오전|오후) .*/, '');      // 시각만 뗀다(지난해 날짜에는 앞에 해가 붙는다)
const gnDay = (d) => dayOnly(fmtNow(`${d}T00:00`));
const gnOld = (c) => (c && c.old >= GN_NONE ? (c.ran ? ` 끈 뒤에도 옛 창에서 돌던 ${gnMin(c.old)}은 셈에서 뺐습니다.` : ` 바꾸기 전에 연 창에서 일한 ${gnMin(c.old)}은 셈에서 뺐습니다.`) : '');
// 고치거나 뺀 훅: 한 번에 걸린 시간의 앞뒤. 몇 번 돌지 않았으면 줄었다고 하지 않는다
const GN_RUNS = 5;            // 엔진(gains.py EDIT_RUNS)과 같게
const gnTook = (c) => `한 번에 평균 ${window.Verdict.secs(c.was)}에서 ${window.Verdict.secs(c.took)}${josaRo(window.Verdict.secs(c.took))}`;
const gnEdit = (c) => (c.edit === 'off' ? ['good', `설정에서 빠진 것을 확인했습니다. 한 번에 평균 ${window.Verdict.secs(c.was)}씩 걸리던 것을 이제 기다리지 않습니다.`]
  : c.quick === 'less' ? ['good', `${gnTook(c)} 줄었습니다(고친 뒤 ${nf(c.runs)}번 돈 값).`]
    : c.quick ? ['bad', `${gnTook(c)}, ${c.quick === 'more' ? '오히려 늘었습니다' : '비슷합니다'}(고친 뒤 ${nf(c.runs)}번 돈 값). 아래에서 다시 줄여 보세요.`]
      : ['', `고친 것을 확인했습니다. 고치기 전에는 한 번에 평균 ${window.Verdict.secs(c.was)} 걸렸습니다. ${c.runs ? `고친 뒤 ${nf(c.runs)}번 돌았고, ` : ''}${GN_RUNS}번 넘게 돈 뒤 다시 검사하면 앞뒤를 견줘 드립니다.`]);
const GN_NOSTART = '열 때 읽는 양은 같은 폴더에서 연 대화가 모자라 견주지 않았습니다. ';
const gnMade = (x) => { const at = onlyOf().find((o) => plNorm(o.name) === plNorm(x.name)); return `최근 ${nf(GN.days)}일에 만들던 것: ${goneWhat(x) || gnMin(x.s)}.${at ? ` ${onlyAt(at)}에는 아직 켜져 있습니다.` : ''}`; };
function gnFree(c) {      // 규칙은 어겼는데 잃은 시간은 없는 까닭. 넣은 뒤 기다린 기록이 하나라도 있으면 말하지 않는다
  const r = c.auto ? kpOf('bg|') : null, w = GN.causes.find((x) => x.key === 'wait|');
  return r && r.after && r.after[1] && !c.after.n && !(w && w.last >= c.day) ? `어긴 ${nf(r.after[1])}번은 명령이 도는 동안 말을 치지 않으셔서 잃은 시간으로 세지 않았습니다. ` : '';
}
function gnOffs(cs) {      // 같은 날 끈 플러그인: 앞뒤 값과 설명이 거의 같아 한 칸에
  const timed = cs.filter((c) => c.key && (c.before.cause || c.after.cause)), rest = cs.filter((c) => !timed.includes(c)), st = cs.find((c) => c.before.start && c.after.start);
  const row = (name, b, a, w) => `<tr><th>${esc(name)}</th><td>${b}</td><td>${a}</td><td class="${(GN_WORD[w] || [''])[0]}">${(GN_WORD[w] || ['', '-'])[1]}</td></tr>`;
  const rows = timed.map((c) => row(`${c.name}: 잃은 시간(10시간 일할 때)`, gnRate(c.before.cause), gnRate(c.after.cause), c.words.cause)).concat(st ? [row('열 때 읽는 양(모두 함께)', gnTok(st.before.start), gnTok(st.after.start), st.words.start)] : []);
  const made = gnGone().filter((x) => x.s >= GN_NONE && cs.includes(x.change)), old = Math.max(0, ...cs.filter((c) => c.ran).map((c) => c.old)), more = Math.max(0, cs[0].others - cs.length + 1);
  return `<article class="rp"><h3>플러그인 ${nf(cs.length)}개 끔<span class="muted">${esc(gnDay(cs[0].day))}</span></h3>${made.map((x) => `<p>${esc(x.name)}: ${esc(gnMade(x))}</p>`).join('')}`
    + `${rows.length ? `<table><thead><tr><th></th><th>바꾸기 전</th><th>바꾼 뒤</th><th></th></tr></thead><tbody>${rows.join('')}</tbody></table>` : ''}${rest.length ? `<p class="small">시간을 잃게 하던 것은 아님: ${rest.map((c) => esc(c.name)).join(', ')}</p>` : ''}`
    + `<div class="st">${st ? '' : GN_NOSTART}바꾼 날의 앞뒤 2주를 견줬습니다. 하는 일이 달라서 바뀐 몫도 섞여 있을 수 있습니다.${old >= GN_NONE ? ` 끈 뒤에도 옛 창에서 돌던 ${gnMin(old)}은 셈에서 뺐습니다.` : ''}${more ? ` 가까운 때 바꾼 것이 ${nf(more)}가지 더 있어, 어느 것 덕인지는 나누지 못합니다.` : ''}</div><div class="row">${fbBtn(`change:${(timed[0] || cs[0]).id}`)}</div></article>`;
}
function gnCard(c) {
  if (c.edit) { const [cls, txt] = gnEdit(c); return `<article class="rp" data-id="${esc(c.id)}"><h3>${esc(gnChange(c))}<span class="muted">${esc(gnDay(c.day))}</span></h3><div class="st ${cls}">${esc(txt)}</div><div class="row">${fbBtn(`change:${c.id}`)}</div></article>`; }
  const rows = [];
  const row = (name, b, a, w) => rows.push(`<tr><th>${name}</th><td>${b}</td><td>${a}</td><td class="${(GN_WORD[w] || [''])[0]}">${(GN_WORD[w] || ['', '-'])[1]}</td></tr>`);
  if (c.state === 'ok') {
    if (c.key) row('이 원인으로 잃은 시간(10시간 일할 때)', gnRate(c.before.cause), gnRate(c.after.cause), c.words.cause);
    row('잃은 시간 모두(10시간 일할 때)', gnRate(c.before.lost), gnRate(c.after.lost), c.words.lost);
    if (c.kind !== 'mark' && c.before.start && c.after.start) row('열 때 읽는 양', gnTok(c.before.start), gnTok(c.after.start), c.words.start);
  }
  const kept = c.auto ? kpTold(kpOf('bg|')) : null;      // 규칙이 지켜지는지는 이미 셌다: 기다릴 것은 아낀 시간뿐
  const say = c.state === 'wait' ? (kept ? `아낀 시간은 ${GN_WAIT(c)}` : GN_WAIT(c))
    : c.state === 'no_before' ? '바꾸기 전 2주의 기록이 모자라 견줄 수 없습니다.' : c.state === 'no_after' ? '바꾼 뒤 2주 동안 일한 시간이 모자라 견줄 수 없습니다.'
      : `${gnFree(c)}${c.kind !== 'mark' && !c.before.start ? GN_NOSTART : ''}바꾼 날의 앞뒤 2주를 견줬습니다(일한 시간 ${gnMin(c.before.act)}, ${gnMin(c.after.act)}). 하는 일이 달라서 바뀐 몫도 섞여 있을 수 있습니다.`;
  const made = gnGone().find((x) => x.change === c && x.s >= GN_NONE);
  return `<article class="rp" data-id="${esc(c.id)}"><h3>${esc(gnChange(c))}<span class="muted">${esc(gnDay(c.day))}</span></h3>${made && c.state === 'ok' ? `<p>${esc(gnMade(made))}</p>` : ''}${rows.length ? `<table><thead><tr><th></th><th>바꾸기 전</th><th>바꾼 뒤</th><th></th></tr></thead><tbody>${rows.join('')}</tbody></table>` : ''}${kept ? `<div class="st ${kept[0]}">${esc(kept[1])}</div>` : ''}<div class="st">${esc(say + (c.state === 'wait' ? '' : gnOld(c)))}${c.others && c.state !== 'wait' ? ` 가까운 때 바꾼 것이 ${nf(c.others)}가지 더 있어, 어느 것 덕인지는 나누지 못합니다.` : ''}</div>${c.kind === 'mark' && !c.auto || c.state === 'ok' ? `<div class="row">${c.kind === 'mark' && !c.auto ? '<button class="btn g" data-op="unmark">표시 삭제</button>' : ''}${c.state === 'ok' ? fbBtn(`change:${c.id}`) : ''}</div>` : ''}</article>`;
}
function renderGains() {
  const cs = gnOpen();
  const top = $('#gn-top');
  if (!GN) top.innerHTML = '<div class="note">아직 잰 것이 없습니다. 홈에서 <b>지금 검사</b>를 누르면 이 PC 안에서 잽니다.</div>';
  else if (!GN.act) top.innerHTML = '<div class="note">최근 기록에 Claude와 일한 시간이 없어 잴 것이 없습니다.</div>';
  else {
    const pc = (GN.lost / GN.act) * 100, mended = GN.causes.filter((c) => c.done && !c.keep), past = gnGone().reduce((a, x) => a + x.s, 0) + mended.reduce((a, c) => a + c.x, 0);
    top.innerHTML = `<div class="note"><b>${GN.lost < GN_NONE ? '잃은 시간이 거의 없습니다.' : `최근 ${nf(GN.days)}일 동안 ${gnMin(GN.lost)}을 잃었습니다.`}</b> Claude와 일한 ${gnMin(GN.act)}의 ${pc < 1 ? '1% 미만' : `약 ${Math.round(pc)}%`}입니다.${past >= GN_NONE ? `<br>그중 적어도 ${gnMin(past)}은 이미 ${mended.length ? '끄거나 고친 것이' : '끈 플러그인이'} 만들던 것입니다.` : ''}${GN.lost >= GN_NONE ? '<br>모두 아낄 수 있다는 뜻은 아닙니다. 필요한 검사도 섞여 있으니 큰 것부터 보세요.' : ''}</div>`;
  }
  top.innerHTML = oldNote(GN && GN.at) + top.innerHTML;
  $('#gn-list').innerHTML = cs.map((c, i) => `<article class="rp" data-key="${esc(c.key)}"><h3>${esc(gnName(c))}<span class="muted">최대 ${gnMin(c.x)} 아낌</span></h3><p>${esc(gnWhy(c))}</p><p class="muted">${esc(gnLose(c))}</p>${gnCmds(c)}`
    + (c.marked ? `<div class="st">${esc(gnDay(c.marked))}에 바꿨다고 표시했습니다. 위 “변경 내역”에서 앞뒤를 견줍니다.</div>` : '')
    + `<div class="row"><button class="btn${i || c.marked ? ' g' : ''}" data-op="ask">Claude Code로 줄이기</button>${c.marked ? '' : '<button class="btn g" data-op="mark">변경 완료</button>'}<button class="btn g" data-op="keep">그대로 두기</button>${fbBtn(`cause:${c.key}`)}</div></article>`).join('');
  const rest = GN ? GN.causes.filter((c) => !c.keep && !cs.includes(c) && !c.off && !c.ruled && !c.done && c.x >= GN_NONE) : [];
  $('#gn-small').hidden = !rest.length;
  $('#gn-small').textContent = rest.length ? `작거나 여기서 바꿀 수 없는 것: ${rest.map((c) => `${gnName(c)} ${gnMin(c.x)}`).join(' · ')}` : '';
  const kp = GN ? GN.causes.filter((c) => c.keep) : [];
  $('#gn-keep').hidden = !kp.length;
  $('#gn-keep-list').innerHTML = kp.map((c) => `<li>${esc(gnName(c))} ${gnMin(c.x)} <button class="btn g" data-key="${esc(c.key)}">되돌리기</button></li>`).join('');
  const rules = rpShown().filter((g) => g.added);   // 규칙으로 넣은 말도 고친 것
  const again = rules.filter((g) => g.after).length;
  const ch = GN ? GN.changes : [];
  const gone = gnGone().filter((x) => x.s >= GN_NONE);
  $('#gn-off').innerHTML = gone.filter((x) => !(x.change && x.change.state === 'ok')).map((x) => { const at = onlyOf().find((o) => plNorm(o.name) === plNorm(x.name)); return `<article class="rp"><h3>${esc(x.name)} 플러그인<span class="muted">${x.change ? `${esc(gnDay(x.change.day))}에 끔` : '꺼 둠'}</span></h3><p>최근 ${nf(GN.days)}일에 만들던 것: ${esc(goneWhat(x) || gnMin(x.s))}</p><div class="st">${esc(gnWaits(x.change) ? GN_WAIT(x.change) : goneState(x.change))}${at ? ` ${esc(onlyAt(at))}에는 아직 켜져 있습니다.` : ''}</div></article>`; }).join('');
  $('#gn-more').hidden = !cs.length;
  $('#gn-after').hidden = !GN && !rules.length;
  const quiet = ch.filter((c) => c.kind === 'off' && c.state !== 'ok');      // 끈 것 가운데 아직 견줄 것이 없는 것은 한 칸에
  const rest2 = quiet.filter((c) => !gone.some((x) => x.change === c));
  const waits = ch.filter(gnWaits), oldS = Math.max(0, ...waits.map(gnOldS)), early = Math.max(0, ...waits.filter((c) => !c.ran).map((c) => c.old || 0));
  $('#gn-wait').hidden = !waits.length;
  $('#gn-wait').innerHTML = waits.length ? `효과 확인 중인 것은 남은 시간만큼 Claude와 더 일하고 다시 검사하면 앞뒤를 알려 드립니다. 바꾼 다음 날부터 일한 시간만 셉니다.${oldS >= GN_NONE ? ` 끈 플러그인이 아직 도는 옛 창이 있어, 거기서 일한 ${gnMin(oldS)}은 셈에서 뺐습니다. 그 창은 닫고 새로 여세요.` : ''}${early >= GN_NONE ? ` 바꾸기 전에 연 창은 바뀐 규칙이나 목록을 읽었는지 알 수 없어, 거기서 일한 ${gnMin(early)}은 셈에서 뺐습니다.` : ''}${waits.some((c) => c.others) ? ' 가까운 때 바꾼 것이 여럿이면 어느 것 덕인지는 나누지 못합니다.' : ''}${oldS >= GN_NONE ? `<br>${gnReopen}` : ''}` : '';
  const offDay = (c) => ch.filter((x) => x.kind === 'off' && !x.edit && x.state === 'ok' && c.kind === 'off' && !c.edit && x.day === c.day);
  $('#gn-changes').innerHTML = ch.filter((c) => !quiet.includes(c)).map((c) => { const same = offDay(c); return same.length < 2 ? gnCard(c) : same[0] === c ? gnOffs(same) : ''; }).join('') + (rest2.length ? `<article class="rp"><h3>기타 꺼진 플러그인 ${nf(rest2.length)}개</h3><p>${rest2.map((c) => `${esc(c.name)} <span class="muted">${esc(gnDay(c.day))}</span>`).join(' · ')}</p><div class="st">시간을 잃게 하던 것은 아닙니다. ${esc(gnWaits(rest2[0]) ? `열 때 읽는 양의 ${GN_WAIT(rest2[0])}` : goneState(rest2[0]))}</div></article>` : '') + (rules.length ? `<article class="rp"><h3>적용한 규칙 ${nf(rules.length)}개</h3><div class="st${again ? ' bad' : ''}">${again ? `그중 ${nf(again)}개는 넣은 뒤에도 다시 말했습니다.` : '같은 말을 또 하지 않아도 되게 넣은 것입니다.'}</div><div class="row"><button class="btn g" data-op="rules">규칙 관리 보기</button></div></article>` : '')
    || (gone.length ? '' : '<div class="note">아직 바꾼 것이 없습니다. 아래에서 하나를 바꾼 뒤 <b>변경 완료</b>를 누르거나 플러그인을 끄고 다시 검사하면, 바꾼 날의 앞뒤를 견줘 드립니다.</div>');
}
async function gnCall(op, arg, done) {
  lockBtns(true);
  $('#gn-msg').textContent = '다시 재는 중…';
  let r;
  try { r = await window.api.gains(op, arg); } catch (e) { r = { ok: false, error: String((e && e.message) || e) }; } finally { lockBtns(false); }
  if (r && r.ok && r.view) GN = r.view;
  $('#gn-msg').textContent = r && r.ok ? done : rpFail(r || {});
  renderGains(); renderHome(); drawNav();
}
$('#gn-list').addEventListener('click', async (e) => {
  const b = e.target.closest('[data-op]');
  if (!b) return;
  const c = GN.causes.find((x) => x.key === b.closest('.rp').dataset.key);
  if (b.dataset.op === 'mark') return void gnCall('mark', c.key, '오늘 바꿨다고 표시했습니다. 내일부터 일한 시간으로 앞뒤를 견줍니다.');
  if (b.dataset.op === 'keep') return void gnCall('keep', c.key, '그대로 두기로 했습니다. 아래 “유지 항목”에서 되돌릴 수 있습니다.');
  if (b.dataset.op === 'cmd') { const done = await window.api.copy(gnCmd(c, +b.dataset.on)).catch(() => false); $('#gn-msg').textContent = done ? '복사했습니다. 터미널에 붙여 넣으세요. 끈 뒤 다시 검사하면 앞뒤를 견줘 드립니다.' : COPY_FAIL; return; }
  await clOpen({ text: gnAsk(c), cwd: S.home });
  $('#gn-msg').textContent = c.kind === 'wait' || String(c.owner).startsWith('settings/') ? '고친 뒤 홈에서 “다시 검사”를 누르면 앱이 알아봅니다.' : '바꾼 뒤 “변경 완료”를 누르면 정말 줄었는지 견줍니다.';
});
$('#gn-keep-list').addEventListener('click', (e) => { const b = e.target.closest('[data-key]'); if (b) gnCall('unkeep', b.dataset.key, '되돌렸습니다.'); });
$('#gn-changes').addEventListener('click', (e) => { if (e.target.closest('[data-op=rules]')) { go('repeats'); return; } const b = e.target.closest('[data-op=unmark]'); if (b) gnCall('unmark', b.closest('.rp').dataset.id, '표시를 지웠습니다.'); });

// ---------- 이번 주 한 일: 끝낸 것(PR·커밋) → 고쳐서 붙여 넣을 보고 글
const WK_FEW = 8;             // 이보다 많으면 접어 둔다
let wkId = 'this';
const WKM = window.week;
// 주마다 사람이 뺀 일과 고친 글: { 그 주 첫날: { out: 뺀 일, on: 고른 커밋 없는 일, text: 고친 글(안 고쳤으면 null), seen: 고칠 때 있던 일, head } }
const WK_KEEP = 4;            // 지난 주 것은 이만큼만 남긴다
const wkAll = (() => { const v = keepGet('wkReport', {}); return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; })();
function wkSt(w) {   // 같은 주는 늘 같은 것을 돌려준다(고친 것이 옛 사본에 남지 않게)
  const x = wkAll[w.first] && typeof wkAll[w.first] === 'object' ? wkAll[w.first] : (wkAll[w.first] = {});
  if (!Array.isArray(x.out)) x.out = [];
  if (!Array.isArray(x.seen)) x.seen = [];
  if (!Array.isArray(x.on)) x.on = [];
  if (typeof x.text !== 'string') x.text = null;
  if (typeof x.head !== 'string') x.head = '';
  return x;
}
const wkSave = () => { Object.keys(wkAll).sort().slice(0, -WK_KEEP).forEach((k) => delete wkAll[k]); keepSet('wkReport', wkAll); };
const wkWeek = (id) => (WK ? WK.weeks.find((w) => w.id === (id || wkId)) : null);
const wkMonday = () => { const d = new Date(); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const wkFresh = () => { const w = wkWeek('this'); return !!w && w.first === wkMonday(); };   // 지난주에 모은 것을 "이번 주"라고 하지 않는다
const wkSpan = (w) => (w.first === w.last ? gnDay(w.first) : `${gnDay(w.first)}~${gnDay(w.last)}`);
const wkSum = (w) => { const n = (k) => w.projects.reduce((a, p) => a + p[k].length, 0); return { done: n('done'), rel: n('rel'), doing: n('doing') }; };
const wkHead = (w) => { const s = wkSum(w); return [s.done ? `끝낸 일 ${nf(s.done)}건` : '', s.rel ? `내보낸 버전 ${nf(s.rel)}개` : ''].filter(Boolean).join(', '); };
function renderHomeWork() {
  const f = wkFresh();
  const w = f ? [wkWeek('this'), wkWeek('last')].find((x) => x && wkHead(x)) : null;   // 월요일 아침처럼 아직 없으면 지난주 것
  const tk = !w && f ? [wkWeek('this'), wkWeek('last')].find((x) => x && x.talks.length) : null;   // 커밋 없이 일하는 사람에게도 길을 알린다
  $('#h-wk').hidden = !w && !tk;
  $('#h-wk').innerHTML = w ? lineHtml('✓', 'ok', { t: `${w.id === 'this' ? '이번 주' : '지난주'} ${wkHead(w)}`, why: `${w.projects.filter((p) => p.done.length || p.rel.length).map((p) => p.name).slice(0, 3).join(', ')} · 주간 보고에 붙여 넣을 글로 만들어 두었습니다` }, `<span class="two"><button class="btn g" data-wkcopy="${w.id}">글 복사</button><button class="btn g" data-wk="${w.id}">보기</button></span>`)
    : tk ? lineHtml('✓', '', { t: `${tk.id === 'this' ? '이번 주' : '지난주'} 커밋 없는 작업 ${nf(tk.talks.length)}건`, why: '끝낸 것을 고르면 주간 보고에 붙여 넣을 글이 됩니다' }, `<button class="btn g" data-wk="${tk.id}">고르기</button>`) : '';
}
['#h-win', '#gn-wait'].forEach((q) => $(q).addEventListener('click', (e) => { const b = e.target.closest('[data-reopen]'); if (b) gnReopenCopy(b); }));
$('#h-wk').addEventListener('click', async (e) => { const c = e.target.closest('[data-wkcopy]'); if (c) { flash(c, await window.api.copy(wkText(wkWeek(c.dataset.wkcopy))).catch(() => false)); return; } const b = e.target.closest('[data-wk]'); if (b) { wkId = b.dataset.wk; renderWork(); go('work'); } });
const wkTitle = (w) => `${wkSpan(w)} 작업 기록`;
function wkText(w) {   // 고친 글이 있으면 그 글, 없으면 고른 일로 새로 만든 글
  const st = wkSt(w);
  if (st.text === null) return WKM.build(wkTitle(w), WKM.items(w).filter((x) => WKM.on(st, x)));
  if (st.text.includes('[그 밖에 한 일]')) st.text = st.text.replace('[그 밖에 한 일]', `[${WKM.ETC}]`);   // 0.18.1까지 쓰던 묶음 이름
  if (st.head && st.head !== wkTitle(w) && st.text.startsWith(`${st.head}\n`)) st.text = wkTitle(w) + st.text.slice(st.head.length);   // 하루가 지나면 날짜만 바꾼다
  st.head = wkTitle(w);
  return st.text;
}
const wkNew = (w) => { const st = wkSt(w); return st.text === null ? [] : WKM.items(w).filter((x) => !x.opt && !st.seen.includes(x.id) && !st.out.includes(x.id)); };
function wkDraw(w) {   // 글과 그 위 안내만(고친 글은 그대로)
  $('#wk-text').value = wkText(w);
  const n = wkNew(w).length;
  $('#wk-kept').hidden = wkSt(w).text === null;
  $('#wk-kept-t').textContent = `고친 글을 그대로 두었습니다.${n ? ` 그 뒤 새로 나온 일이 ${nf(n)}건 있습니다.` : ''}`;
  $('#wk-add').hidden = !n;
}
function wkPick(ids, on) {   // 일을 넣고 뺀다. 고친 글이면 그 줄만 더하거나 지운다
  const w = wkWeek();
  const st = wkSt(w);
  let left = 0;
  for (const x of WKM.items(w).filter((y) => ids.includes(y.id) && WKM.on(st, y) !== on)) {
    st.on = on && x.opt ? st.on.concat(x.id) : st.on.filter((k) => k !== x.id);
    st.out = on ? st.out.filter((k) => k !== x.id) : st.out.concat(x.id);
    if (st.text === null) continue;
    if (on) st.text = WKM.put(st.text, x);
    else if (st.seen.includes(x.id)) { const r = WKM.cut(st.text, x); st.text = r.text; left += !r.ok; }
    st.seen = [...new Set(st.seen.concat(x.id))];
  }
  $('#wk-msg').textContent = left ? `${nf(left)}건은 글에서 고치신 줄이라 지우지 않았습니다. 필요 없으면 위 글에서 지우세요.` : '';
  wkSave(); renderWork();
}
const wkUl = (xs, name) => { const li = (a) => `<ul>${a.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>`; return li(xs.slice(0, WK_FEW)) + (xs.length > WK_FEW ? `<details><summary>${name} ${nf(xs.length - WK_FEW)}건 더 보기</summary>${li(xs.slice(WK_FEW))}</details>` : ''); };
const wkBox = (key, xs, st) => `<label><input type="checkbox" data-key="${esc(key)}"${xs.every((x) => WKM.on(st, x)) ? ' checked' : ''}> 모두 넣기</label>`;
const wkPicks = (xs, st, more) => { const li = (a) => `<ul class="pick">${a.map((x) => `<li><label><input type="checkbox" data-id="${esc(x.id)}"${WKM.on(st, x) ? ' checked' : ''}> <span>${x.ask ? `“${esc(x.line.slice(2))}”` : esc(x.line.slice(2))}${esc(more(x))}</span></label></li>`).join('')}</ul>`; return li(xs.slice(0, WK_FEW)) + (xs.length > WK_FEW ? `<details><summary>${nf(xs.length - WK_FEW)}건 더 보기</summary>${li(xs.slice(WK_FEW))}</details>` : ''); };
function renderWork() {
  const w = wkWeek();
  $$('#wk-tabs button').forEach((b) => { const on = b.dataset.w === wkId; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });
  $('#wk-again').textContent = WK ? '새로고침' : '작업 수집';
  if (!w) {
    $('#wk-top').innerHTML = '<div class="note">아직 모은 것이 없습니다. <b>작업 수집</b>을 누르면 이 PC 안에서 모읍니다.</div>';
    $('#wk-list').innerHTML = ''; $('#wk-out').hidden = true; $('#wk-pick').hidden = true;
    return;
  }
  const none = !w.projects.length && !w.talks.length;
  const all = WKM.items(w), st = wkSt(w);
  const etc = w.act - w.projects.reduce((a, p) => a + p.act, 0) - w.talks.reduce((a, x) => a + x.act - (x.dup || 0), 0);   // 어느 칸에도 안 들어간 시간
  $('#wk-top').innerHTML = `<div class="note"><b>${esc(wkSpan(w))}: ${none ? '모을 것이 없습니다.' : esc(wkHead(w) || '아직 끝낸 PR·커밋이 없습니다')}</b>${w.act >= GN_NONE ? `<br>Claude와 일한 시간 ${gnMin(w.act)}${etc >= GN_NONE && etc < w.act ? `(그중 ${gnMin(etc)}은 5분이 안 되는 대화이거나 끝낸 일이 없는 곳이라 아래에 나오지 않습니다)` : ''}` : ''} · ${esc(fmtNow(localStamp(WK.at)))}에 모음${wkFresh() ? '' : '<br><b>지난주 이전에 모은 것입니다.</b> “새로고침”을 누르세요.'}${w.no_me.length ? `<br>git 이메일 설정이 없어 내 커밋을 가리지 못한 저장소: ${esc(w.no_me.join(', '))}` : ''}</div>`;
  $('#wk-list').innerHTML = w.projects.map((p) => `<article class="rp wk"><h3>${esc(p.name)}<span class="muted">${p.done.length ? `끝낸 일 ${nf(p.done.length)}건` : '끝낸 일 없음'}${p.act >= GN_NONE ? ` · ${gnMin(p.act)}` : ''}</span></h3>`
    + (p.done.length ? wkPicks(all.filter((x) => x.key === p.key && x.rel === undefined), st, (x) => ` · ${x.n ? `#${x.n} · ` : ''}${gnDay(x.day)}`) : '')
    + (p.rel.length ? `<div class="st">내보낸 버전: ${esc(p.rel.slice().reverse().join(', '))}</div>` : '')
    + (p.doing.length ? `<details><summary>기본 브랜치에 없는 커밋 ${nf(p.doing.length)}개</summary><p class="muted">하는 중이거나, 다른 커밋으로 합쳤거나, 쓰지 않기로 한 것입니다. 보고 글에는 넣지 않습니다.</p>${wkUl(p.doing.map((x) => x.t), '커밋')}</details>` : '')
    + (p.done.length || p.rel.length ? wkBox(p.key, all.filter((x) => x.key === p.key), st) : '') + '</article>').join('')
    + (w.talks.length ? `<article class="rp wk"><h3>커밋 없는 작업<span class="muted">끝냈는지 확인하세요</span></h3><p class="muted small">끝낸 일인지는 앱이 알 수 없어 고르신 것만 글에 넣습니다. “ ”로 묶은 것은 제목이 없는 대화에서 처음 시키신 말입니다.</p>${wkPicks(all.filter((x) => x.opt), st, (x) => `${x.repo ? ` · ${x.repo}` : ''} · ${gnMin(x.act)}`)}${wkBox('talks', all.filter((x) => x.opt), st)}</article>` : '');
  wkDraw(w);
  $('#wk-out').hidden = none;
  $('#wk-pick').hidden = none;
  const picked = all.filter((x) => WKM.on(st, x)).length;
  $('#wk-pick-t').textContent = `작업 선택(${nf(all.length)}개 중 ${nf(picked)}개 선택)`;
  if (!picked) $('#wk-pick').open = true;   // 아직 고른 것이 없으면 글보다 목록이 필요하다
}
$('#wk-tabs').addEventListener('click', (e) => { const b = e.target.closest('[data-w]'); if (b) { wkId = b.dataset.w; $('#wk-msg').textContent = ''; renderWork(); } });
$('#wk-list').addEventListener('change', (e) => {
  const { id, key } = e.target.dataset;
  if (id) wkPick([id], e.target.checked); else if (key) wkPick(WKM.items(wkWeek()).filter((x) => x.key === key).map((x) => x.id), e.target.checked);
});
$('#wk-text').addEventListener('input', () => {
  const w = wkWeek();
  const st = wkSt(w);
  if (st.text === null) st.seen = WKM.items(w).filter((x) => WKM.on(st, x)).map((x) => x.id);
  st.text = $('#wk-text').value;
  st.head = wkTitle(w);
  wkSave();
  $('#wk-kept').hidden = false;
  $('#wk-kept-t').textContent = '고친 글은 저절로 남습니다. 다시 모으거나 앱을 다시 열어도 그대로입니다.';
});
$('#wk-add').onclick = () => { const w = wkWeek(); const st = wkSt(w); const xs = wkNew(w); st.text = xs.reduce(WKM.put, st.text); st.seen = st.seen.concat(xs.map((x) => x.id)); wkSave(); wkDraw(w); $('#wk-msg').textContent = '새로 나온 일을 글에 넣었습니다.'; };
$('#wk-reset').onclick = () => { const w = wkWeek(); const st = wkSt(w); st.text = null; st.seen = []; wkSave(); wkDraw(w); $('#wk-msg').textContent = '고친 것을 지우고 글을 새로 만들었습니다.'; };
$('#wk-again').onclick = async () => {
  lockBtns(true);
  $('#wk-msg').textContent = '모으는 중…';
  let r;
  try { r = await window.api.work(); } catch (e) { r = { ok: false, error: String((e && e.message) || e) }; } finally { lockBtns(false); }
  if (r && r.ok && r.view) WK = r.view;
  $('#wk-msg').textContent = r && r.ok ? '모았습니다.' : rpFail(r || {});
  renderWork(); renderHome();
};
$('#wk-copy').onclick = async () => { const ok = await window.api.copy($('#wk-text').value).catch(() => false); $('#wk-msg').textContent = ok ? '복사했습니다. 보고할 곳에 붙여 넣으세요.' : COPY_FAIL; $('#wk-copy').textContent = ok ? '복사했습니다' : '글 복사'; setTimeout(() => { $('#wk-copy').textContent = '글 복사'; }, 3000); };

// ---------- 다시 말한 것: 되풀이한 지적 → 규칙 한 줄 → 넣은 뒤 지켜지는지
let rpOk = false;      // 지금 보이는 계획으로 보낼 수 있나
let rpBusy = false;
let lyExclude = keepNames('lyExclude');    // 규칙 뜻 분석에서 뺀 프로젝트(layout.js가 쓴다)
let rpExclude = keepNames('rpExclude');    // 사람이 뺀 프로젝트: 창을 닫거나 앱을 다시 열어도 뺀 채(모르고 보내지 않게)
let rpNoRules = keepGet('rpNoRules', false) === true;   // 규칙은 빼고 보내기: 이것도 다음에 열어도 그대로
const rpShown = () => (RP ? RP.groups.filter((g) => !g.hidden) : []);
const rpHave = (g) => (!g.added && KP ? KP.rules.find((r) => (r.same || []).includes(g.key) && kpFine(r)) || null : null);      // 넣은 적은 없지만 같은 규칙이 이미 있고 지켜진다
const rpOpen = () => rpShown().filter((g) => (!g.added && !rpHave(g)) || g.after);   // 아직 할 일이 남은 묶음
const rpWhere = (g) => (g.scope === 'project' ? '그 프로젝트의 CLAUDE.md' : '~/.claude/CLAUDE.md');
const rpLike = (g) => (g.like && !g.like.gone && !g.added ? g.like : null);   // 이미 있는 비슷한 규칙(지금도 그 줄에 있는 것만)
const rpBase = (f) => f.split('/').pop();
const rpSpot = (k) => `${k.project || '모든 프로젝트'} · ${rpBase(k.file)} ${nf(k.line)}번째 줄`;
const rpSwap = (g) => `${g.like.file} 파일 ${g.like.line}번째 줄의 규칙이 잘 지켜지지 않아 더 분명하게 바꾸려고 해. 새로 넣지 말고 그 줄을 아래 "바꿀 글"로 바꿔 줘. 두 글의 뜻이 다르거나 빠지는 내용이 있으면 바꾸지 말고 알려 줘. 바꾸기 전에 바뀔 내용을 먼저 보여 줘.\n\n지금 글: ${g.like.text}\n바꿀 글: ${g.rule}`;
const rpAsk = (g) => rpLike(g) ? rpSwap(g) : `${rpWhere(g)}에 다음 규칙 한 줄을 넣어 줘. 같은 뜻의 규칙이 이미 있으면 새로 넣지 말고 알려 줘. 바꾸기 전에 바뀔 내용을 먼저 보여 줘.\n\n- ${g.rule}`;
// 고른 규칙을 한 번에 넣는다. 처음에는 새 규칙만 골라 두고, 있던 규칙을 바꾸는 것은 사람이 고를 때만
let rpPick = (() => { const v = keepGet('rpPick', {}); return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; })();
let rpSent = null;     // 넣어 달라고 연 묶음의 key들: 돌아오면 몇 개가 들어갔는지 본다
let rpSentN = -1;      // 마지막으로 알린 수(같은 말을 되풀이해 알리지 않게)
const rpOn = (g) => !g.added && (typeof rpPick[g.key] === 'boolean' ? rpPick[g.key] : !rpLike(g) && !rpHave(g));
const rpChosen = () => rpShown().filter(rpOn);
const rpFrom = (g) => (g.scope === 'project' ? ((g.said || [])[0] || {}).project || '' : '');
const rpInto = (g) => (g.scope !== 'project' ? '~/.claude/CLAUDE.md' : placeOf(rpFrom(g)) ? `${placeOf(rpFrom(g))}/CLAUDE.md` : `${rpFrom(g)} 프로젝트의 CLAUDE.md`);
function rpAskAll(gs) {
  if (gs.length === 1) return rpAsk(gs[0]);
  const add = gs.filter((g) => !rpLike(g));
  const part = [...new Set(add.map(rpInto))].map((f) => `${f}에 넣을 규칙:\n${add.filter((g) => rpInto(g) === f).map((g) => `- ${g.rule}`).join('\n')}`)
    .concat(gs.filter(rpLike).map((g) => `${g.like.file} 파일 ${g.like.line}번째 줄을 바꿀 규칙(두 글의 뜻이 다르거나 빠지는 내용이 있으면 바꾸지 말고 알려 줘):\n지금 글: ${g.like.text}\n바꿀 글: ${g.rule}`));
  return `아래 규칙 ${nf(gs.length)}개를 넣거나 바꿔 줘. 규칙마다 같은 뜻의 규칙이 이미 있으면 새로 넣지 말고 알려 줘. 문장은 아래 그대로 써 줘. 바꾸기 전에 바뀔 내용을 한 번에 먼저 보여 줘.\n\n${part.join('\n\n')}`;
}
const rpCwd = (gs) => { const at = [...new Set(gs.map((g) => placeOf(rpFrom(g))))]; return (at.length === 1 && at[0]) || S.home; };   // 모두 한 프로젝트 것이면 그 폴더
const rpNoLike = (g) => (g.like && g.like.gone ? '비슷하던 규칙 줄이 바뀌었거나 없어졌습니다. 이 문장은 아직 규칙 파일에 없습니다.'
  : g.unliked ? '비슷한 규칙이 아니라고 하신 것입니다.'
    : g.compared ? '이미 있는 규칙과 견줘 보았지만 비슷한 규칙을 찾지 못했습니다.'
      : '이 문장은 규칙 파일에서 찾지 못했습니다. 뜻이 비슷한 규칙이 이미 있는지는 앱이 알지 못해, 맡길 말에 먼저 확인해 달라고 적어 두었습니다.');
const rpKept = (g) => (g.added && KP ? kpTold(KP.rules.find((r) => (r.said || []).includes(g.key))) : null);      // 이 규칙을 이미 셌으면 규칙 관리와 같은 결과
const rpGood = (r) => `이미 있는 규칙이고 지켜지고 있습니다${r.state === 'mend' ? `(${kpRun(r)})` : ''}.${r.dirs ? ` 지금은 ${kpWhere(r)}에만 적용됩니다. 모든 프로젝트에 적용하려면 체크해서 넣으세요.` : ' 또 넣지 않아도 됩니다.'}`;
const rpState = (g) => (rpHave(g) ? ['good', rpGood(rpHave(g))] : rpLike(g) ? ['', '또 넣기보다 지금 줄을 이 문장으로 바꾸는 편이 낫습니다. 규칙을 넣기 전에 한 말뿐이라면 그대로 두셔도 됩니다.']
  : !g.added ? ['', `${rpNoLike(g)} 넣을 곳: ${rpWhere(g)}`]
  : g.after ? ['bad', `규칙을 넣은 뒤에도 ${nf(g.after)}번 다시 말했습니다. 규칙을 더 분명하게 고치거나 훅으로 막는 것을 생각해 보세요.${rpKept(g) ? ` ${rpKept(g)[1]}` : ''}`]
    : rpKept(g) ? rpKept(g)
    : g.near && !g.checked ? ['', '확인 전 · 문장을 조금 다듬어 넣은 것으로 봤습니다.']
    : g.checked ? ['good', `규칙을 넣은 뒤 친 말 ${nf(g.checked)}개에서는 다시 나오지 않았습니다.`]
      : ['', '확인 전']);
const rpReach = (g) => (g.only === null ? '모든 프로젝트에 적용' : Array.isArray(g.only) && g.only.length ? `${g.only.join(', ')}에서만 적용` : '');   // 옛 자료에는 없다
const rpDay = (iso) => dayOnly(fmtNow(localStamp(iso)));
const rpQuote = (a) => `<blockquote>${esc(a.text)} <span class="muted small">${esc(rpDay(a.at))} · ${esc(a.project)}</span></blockquote>`;
function renderRepeats() {
  const gs = rpShown();
  const top = $('#rp-top');
  if (!RP) top.innerHTML = '<div class="note">아직 모은 말이 없습니다. 홈에서 <b>지금 검사</b>를 누르면 이 PC 안에서 모읍니다.</div>';
  else if (!RP.at) {
    const h = RP.hints;
    top.innerHTML = `<div class="note"><b>최근 친 말 ${nf(RP.asks)}개 가운데 다시 시킨 말처럼 보이는 것이 ${nf(h.length)}개입니다.</b><br>낱말로 찾은 어림이라 빠지거나 잘못 든 것이 있습니다. 뜻이 같은 것끼리 정확히 묶고 규칙으로 만들려면 친 말을 Claude에게 한 번 보내야 합니다.</div>`
      + h.slice(0, 3).map(rpQuote).join('') + (h.length > 3 ? `<details><summary>나머지 ${nf(h.length - 3)}개 보기</summary>${h.slice(3).map(rpQuote).join('')}</details>` : '');
  } else {
    top.innerHTML = `<div class="note">${gs.length ? `<b>되풀이해 말한 것 ${nf(gs.length)}가지${gs.some((g) => g.added && !g.after) ? `, 그중 ${nf(gs.filter((g) => g.added && !g.after).length)}가지는 규칙으로 넣음` : ''}</b>` : '<b>되풀이해 말한 것을 찾지 못했습니다.</b>'} · ${esc(fmtNow(localStamp(RP.at)))}에 분석함${RP.new ? ` · 아직 보내지 않은 말 ${nf(RP.new)}개` : ''}</div>`;
  }
  top.innerHTML = oldNote(RP && RP.made) + top.innerHTML;
  const todo = gs.filter((g) => !g.added || g.after), fresh = gs.filter((g) => !g.added), kept = gs.filter((g) => g.added && !g.after), sel = rpChosen();
  $('#rp-steps').hidden = !RP;
  $$('#rp-steps li').forEach((li, i) => { const on = i === (!RP || !RP.at ? 0 : fresh.length ? 1 : gs.length ? 2 : 0); li.classList.toggle('on', on); if (on) li.setAttribute('aria-current', 'step'); else li.removeAttribute('aria-current'); });
  const card = (g) => {
    const [cls, txt] = rpState(g);
    const k = rpLike(g);
    const said = g.said.slice().reverse();
    const rule = `<div class="rule">${esc(g.near ? g.near.text : g.rule)}${g.near ? ` <span class="muted small">${esc(rpSpot(g.near))}</span>` : ''}</div>`, st = `<div class="st ${cls}">${esc(txt)}</div>`;
    const btns = `<div class="row">${g.after ? '<button class="btn" data-op="ask">Claude Code로 넣기</button>' : ''}<button class="btn g" data-op="rule">규칙만 복사</button>${g.file || k ? '<button class="btn g" data-op="file">규칙 파일 열기</button>' : ''}${k || g.near ? '<button class="btn g" data-op="unlike">다른 규칙으로 표시</button>' : g.unliked && !g.added ? '<button class="btn g" data-op="like">비슷한 규칙 다시 보기</button>' : ''}<button class="btn g" data-op="hide">숨기기</button></div>`;
    const n = `<span class="muted">${nf(g.n)}번${g.added && rpReach(g) ? ` · ${esc(rpReach(g))}` : ''}</span>`;
    if (g.added && !g.after) return `<article class="rp" data-key="${esc(g.key)}"><h3>${esc(g.title)}${n}</h3>${st}<details><summary>규칙·요청 내용 보기</summary>${rule}${said.map(rpQuote).join('')}${btns}</details></article>`;
    return `<article class="rp" data-key="${esc(g.key)}"><h3>${g.added ? esc(g.title) : `<label><input type="checkbox" data-pick${rpOn(g) ? ' checked' : ''}> ${esc(g.title)}</label>`}${n}</h3>${said.slice(0, 2).map(rpQuote).join('')}`
      + (said.length > 2 ? `<details><summary>나머지 ${nf(said.length - 2)}개 보기</summary>${said.slice(2).map(rpQuote).join('')}</details>` : '')
      + (k ? `<div class="like"><b>비슷한 규칙이 이미 있습니다</b> <span class="muted small">${esc(rpSpot(k))}</span><blockquote>${esc(k.text)}</blockquote></div><p class="small">이렇게 더 분명하게 바꿔 보세요</p>` : '')
      + rule + st + btns + '</article>';
  };
  $('#rp-list').innerHTML = todo.map(card).join('')
    + (fresh.length ? `<div id="rp-bar"><span>${sel.length ? `<b>${nf(sel.length)}개 고름.</b> 넣기 전에 바뀔 내용을 Claude Code가 먼저 보여 줍니다.` : '넣을 규칙을 위에서 체크하세요.'}</span><button class="btn g" data-all="${sel.length < fresh.length ? 1 : 0}">${sel.length < fresh.length ? '모두 고르기' : '모두 풀기'}</button><button class="btn" id="rp-put"${sel.length ? '' : ' disabled'}>${sel.length === 1 && rpLike(sel[0]) ? 'Claude Code로 바꾸기' : sel.length ? `고른 규칙 ${nf(sel.length)}개 Claude Code로 넣기` : 'Claude Code로 넣기'}</button></div>` : '')
    + (kept.length ? `<h3>적용한 규칙 ${nf(kept.length)}개</h3>${kept.some((g) => !g.checked && !rpKept(g)) ? '<p class="mm">며칠 쓴 뒤 새 요청을 분석하면 규칙이 지켜지는지 알 수 있습니다.</p>' : ''}${kept.map(card).join('')}` : '');
  const hid = RP ? RP.groups.filter((g) => g.hidden) : [];
  $('#rp-hidden').hidden = !hid.length;
  $('#rp-hidden-list').innerHTML = hid.map((g) => `<li>${esc(g.title)} <button class="btn g" data-key="${esc(g.key)}">되돌리기</button></li>`).join('');
  $('#rp-plan').hidden = $('#rp-first').hidden = !RP || !RP.new;
  $('#rp-plan').textContent = RP && RP.at ? '새 요청 분석하기' : '분석하기';
}
async function rpCall(op, arg, msg) {
  rpBusy = true; lockBtns(true);
  if (msg) $('#rp-msg').textContent = msg;
  try { return await window.api.repeats(op, arg); } catch (e) { return { ok: false, error: String((e && e.message) || e) }; } finally { rpBusy = false; lockBtns(false); }
}
const rpFail = (r) => (r.busy ? '검사나 진단이 실행 중입니다. 끝난 뒤 다시 누르세요.' : r.cancelled ? '멈췄습니다. 묶음은 바뀌지 않았습니다.' : r.error || '알 수 없는 오류');
function rpTake(r) { if (r && r.ok && r.view) RP = r.view; renderRepeats(); renderGains(); renderHome(); drawNav(); }
async function rpPlan(note) {
  $('#rp-sheet').hidden = true;
  const p = await rpCall('plan', { exclude: rpExclude, rules: !rpNoRules }, '보낼 것을 세는 중…');
  $('#rp-msg').textContent = p.ok ? '' : rpFail(p);
  if (!p.ok) return;
  rpOk = !!p.canRun;
  const why = !p.n ? '보낼 말이 없습니다. 프로젝트를 하나 이상 체크하세요.' : !p.claude ? `${p.claude_error} 그래서 지금은 보낼 수 없습니다.` : note || (p.projects.some((x) => rpExclude.includes(x.name)) ? '체크를 끈 프로젝트는 다음에 열어도 뺀 채로 둡니다. 보내려면 체크를 켜세요.' : '');
  $('#rp-note').hidden = !why;
  $('#rp-note').textContent = why;
  $('#rp-rows').innerHTML = [['보내는 것', `내가 Claude Code에 친 말 ${nf(p.n)}개${p.rules ? `와 내 규칙 파일의 규칙 ${nf(p.rules)}줄(이미 있는 규칙과 견주려고)` : ''}. 설명을 더해 약 ${nf(p.chars)}자입니다. Claude Code를 쓸 때와 같은 길로 Claude(Anthropic)에 갑니다`],
    ['안 보내는 것', `Claude의 답, ${p.rules ? '규칙 줄 말고 다른 ' : ''}파일 내용, 붙여 넣은 글, 프로젝트 이름(${p.rules ? '친 말과 규칙 줄' : '친 말'} 속에 적은 것은 남습니다). 키·비밀번호·이메일·전화번호처럼 보이는 글자는 가리지만 다 막지는 못하니 아래에서 확인하세요`],
    ['사용량', `${fmtTok(p.est_tokens)}(어림). Claude를 한 번 부릅니다`], ['받는 것', '되풀이한 말의 묶음과 규칙 한 줄. 파일은 바꾸지 않습니다'],
    ...(p.later ? [['다음에', `너무 많아 오래된 말 ${nf(p.later)}개는 이번에 보내지 않습니다`]] : []),
    ...(p.rules && p.rules < p.rules_found ? [['못 견주는 규칙', `너무 많아 규칙 ${nf(p.rules_found - p.rules)}줄은 보내지 않습니다`]] : [])].map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(v)}</td></tr>`).join('');
  $('#rp-projects').innerHTML = p.projects.map((x) => `<li><label><input type="checkbox" data-p="${esc(x.name)}"${rpExclude.includes(x.name) ? '' : ' checked'}> ${esc(x.name)} <span class="muted small">${nf(x.n)}개</span></label></li>`).join('');
  $$('#rp-projects input').forEach((c) => (c.onchange = () => { const here = p.projects.map((x) => x.name); rpExclude = rpExclude.filter((x) => !here.includes(x)).concat($$('#rp-projects input').filter((x) => !x.checked).map((x) => x.dataset.p)); keepSet('rpExclude', rpExclude); rpPlan(); }));
  $('#rp-norules-l').hidden = !p.rules_found;
  $('#rp-norules').checked = rpNoRules;
  $('#rp-text').textContent = p.text;
  drawLock();
  $('#rp-sheet').hidden = false;
}
const rpFound = (v) => { const n = ((v && v.groups) || []).filter((g) => !g.hidden && !g.added).length; return n ? `묶었습니다. 규칙으로 넣을 것이 ${nf(n)}가지 있습니다. 골라서 넣으세요.` : '묶었습니다. 새로 넣을 규칙은 없습니다.'; };
// Claude Code에서 돌아오면 고른 규칙이 들어갔는지 규칙 파일을 다시 읽는다(보내는 것 없음)
async function rpBack() {
  if (!rpSent || locked || rpBusy) return;
  const r = await rpCall('refresh');
  if (!r.ok) { if (!r.busy) $('#rp-msg').textContent = `들어갔는지 확인하지 못했습니다: ${rpFail(r)}`; return; }
  rpTake(r);
  const gs = rpShown().filter((g) => rpSent.includes(g.key));
  const n = gs.filter((g) => g.added).length;
  if (n === rpSentN && n < gs.length) return;
  rpSentN = n;
  $('#rp-msg').textContent = !gs.length ? '' : n === gs.length ? `규칙 ${nf(n)}개가 들어간 것을 확인했습니다. 새로 여는 Claude Code 창부터 이 규칙을 읽습니다.`
    : `${n ? `${nf(gs.length)}개 가운데 ${nf(n)}개가 들어갔습니다. 나머지는` : '고른 규칙은'} 아직 규칙 파일에서 찾지 못했습니다. Claude Code에서 끝내고 돌아오면 다시 확인합니다. 문장을 많이 바꿔 넣었다면 앱이 알아보지 못하니 “숨기기”를 누르세요.`;
  if (n === gs.length) rpSent = null;
}
window.addEventListener('focus', rpBack);
async function rpRun() {
  $('#rp-sheet').hidden = true;
  rpOk = false;
  const r = await rpCall('run', null, 'Claude가 뜻이 같은 말을 묶는 중입니다. 몇 분 걸릴 수 있습니다…');
  if (r.planChanged) { await rpPlan('그사이 보낼 글이 바뀌어 보내지 않았습니다. 바뀐 내용을 다시 확인하세요.'); return; }
  $('#rp-msg').textContent = r.ok ? rpFound(r.view) : `묶지 못했습니다: ${rpFail(r)}`;
  if (r.ok) rpTake(r);
}
$('#rp-plan').onclick = () => rpPlan();
$('#rp-norules').onchange = (e) => { rpNoRules = e.target.checked; keepSet('rpNoRules', rpNoRules); rpPlan(); };
$('#rp-yes').onclick = rpRun;
$('#rp-no').onclick = closePlan;
$('#rp-cancel').onclick = () => window.api.diagCancel();
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('#rp-sheet').hidden) $('#rp-no').click(); });
$('#rp-list').addEventListener('change', (e) => {
  if (!('pick' in e.target.dataset)) return;
  const key = e.target.closest('.rp').dataset.key;
  rpPick = { ...rpPick, [key]: e.target.checked }; keepSet('rpPick', rpPick); renderRepeats();
  const again = $$('#rp-list .rp').find((x) => x.dataset.key === key); if (again) again.querySelector('[data-pick]').focus();   // 다시 그려도 키보드 자리는 그대로
});
$('#rp-list').addEventListener('click', async (e) => {
  const bar = e.target.closest('#rp-bar button');
  if (bar && bar.id !== 'rp-put') { rpShown().filter((g) => !g.added).forEach((g) => { rpPick[g.key] = bar.dataset.all === '1'; }); keepSet('rpPick', rpPick); renderRepeats(); $('#rp-bar [data-all]').focus(); return; }
  if (bar) { const gs = rpChosen(); const keys = gs.map((g) => g.key); await clOpen({ text: rpAskAll(gs), cwd: rpCwd(gs), went: () => { rpSent = keys; rpSentN = -1; $('#rp-msg').textContent = 'Claude Code에서 넣고 돌아오면 들어갔는지 확인해 알려 드립니다.'; } }); return; }
  const b = e.target.closest('[data-op]');
  if (!b) return;
  const g = RP.groups.find((x) => x.key === b.closest('.rp').dataset.key);
  const op = b.dataset.op;
  if (op === 'hide') { const r = await rpCall('hide', g.key); $('#rp-msg').textContent = r.ok ? '숨겼습니다. 아래 "숨김 항목"에서 되돌릴 수 있습니다.' : rpFail(r); rpTake(r); return; }
  if (op === 'unlike' || op === 'like') { const r = await rpCall(op, g.key); $('#rp-msg').textContent = !r.ok ? rpFail(r) : op === 'unlike' ? '비슷한 규칙에서 뺐습니다.' : '되돌렸습니다.'; rpTake(r); return; }
  if (op === 'file') { const x = await window.api.openPath(g.file || g.like.file); if (!x.ok) $('#rp-msg').textContent = '파일을 열지 못했습니다: ' + (x.error || ''); return; }
  if (op === 'ask') { await clOpen({ text: rpAsk(g), cwd: (g.scope === 'project' && placeOf(((g.said || [])[0] || {}).project)) || S.home }); $('#rp-msg').textContent = '넣거나 바꾼 뒤 다시 검사하면 지켜지는지 세기 시작합니다.'; return; }
  const ok = await window.api.copy(`- ${g.rule}`).catch(() => false);
  $('#rp-msg').textContent = !ok ? COPY_FAIL : rpLike(g) ? `복사했습니다. ${rpSpot(g.like)}을 이 글로 바꾸세요.` : `복사했습니다. ${rpWhere(g)}에 붙여 넣으세요.`;
});
$('#rp-hidden-list').addEventListener('click', async (e) => { const b = e.target.closest('[data-key]'); if (b) rpTake(await rpCall('show', b.dataset.key)); });

load();
