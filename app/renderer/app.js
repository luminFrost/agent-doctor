// AI 설정 진단 앱 화면. window.api(preload.js)로만 PC에 닿는다.
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const esc = (t) => String(t == null ? '' : t).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const PLAN_FORMAT = 1;  // 엔진의 결과 형식 번호(agent_doctor.py PLAN_FORMAT)와 같아야 화면이 읽는다
const OLD_MSG = '다른 판에서 만든 검사 결과라 보여 줄 수 없습니다. "지금 검사"로 다시 검사하세요.';
const SEV = (g) => (g === 0 ? 'red' : g <= 2 ? 'yellow' : 'gray');
const SEV_TXT = { red: ['r', '조치 필요'], yellow: ['y', '확인 권장'], gray: ['g', '참고'] };
const fmtTok = (t) => (t >= 1e4 ? `약 ${Math.round(t / 1e4).toLocaleString()}만 토큰` : t ? `약 ${Math.round(t).toLocaleString()} 토큰` : '');
let S = null;          // 앱 상태(main.js state())
let filter = 'all';

function go(s) {
  $$('.scr').forEach((e) => e.classList.toggle('on', e.id === s));
  $$('.side a').forEach((a) => a.classList.toggle('on', a.dataset.s === s));
}
$$('.side a').forEach((a) => (a.onclick = () => go(a.dataset.s)));
$$('[data-go]').forEach((a) => (a.onclick = () => go(a.dataset.go)));
$$('.tile').forEach((t) => (t.onclick = () => { setFilter(t.dataset.filter); go('result'); }));
$$('.tabs button').forEach((b) => (b.onclick = () => setFilter(b.dataset.f)));

function setFilter(f) {
  filter = f;
  $$('.tabs button').forEach((b) => b.classList.toggle('on', b.dataset.f === f));
  renderRows();
}

function toast(msg) {
  $('#toast').textContent = msg;
  setTimeout(() => { if ($('#toast').textContent === msg) $('#toast').textContent = ''; }, 4000);
}

async function load() {
  S = await window.api.state();
  if (S.plan && S.plan.format !== PLAN_FORMAT) { S.oldPlan = true; S.plan = null; }  // 예전 판 결과는 읽지 않는다(칸이 달라 화면이 깨짐)
  $('#nopy').hidden = !!S.python;
  $('#scan-btn').disabled = !S.python;
  $('#set-py').textContent = S.python || '찾지 못함 — 터미널에서 xcode-select --install';
  renderHome(); renderRows(); renderHistory(); renderIgnore(); renderSettings();
}

function counts(rows) {
  const c = { red: 0, yellow: 0, gray: 0, save: 0 };
  rows.forEach((r) => { c[SEV(r.g)] += 1; if (r.g === 1 || r.g === 2) c.save += r.tok || 0; });
  return c;
}

function renderHome() {
  const p = S.plan;
  const sh = $('#shield');
  if (!p) {
    $('#h-title').textContent = S.oldPlan ? '다시 검사가 필요합니다' : '아직 검사하지 않았습니다';
    $('#h-sub').textContent = S.oldPlan ? OLD_MSG : $('#h-sub').textContent;
    $('#see-btn').disabled = true;
    return;
  }
  $('#see-btn').disabled = false;
  const c = counts(p.rows);
  $('#t-red').textContent = c.red; $('#t-yel').textContent = c.yellow; $('#t-gray').textContent = c.gray;
  $('#t-yel-sub').textContent = c.save ? `안 쓰는데 매번 읽히는 것 · 너무 긴 규칙 — 고치면 ${p.days}일 ${fmtTok(c.save)} 절약(추정)` : '안 쓰는데 매번 읽히는 것 · 너무 긴 규칙';
  if (c.red) { sh.className = 'shield red'; $('#shield-t').textContent = '!'; $('#h-title').textContent = '조치가 필요한 곳이 있습니다'; }
  else if (c.yellow) { sh.className = 'shield yel'; $('#shield-t').textContent = '!'; $('#h-title').textContent = '확인을 권하는 곳이 있습니다'; }
  else if (!p.ntr) { sh.className = 'shield'; $('#shield-t').textContent = '?'; $('#h-title').textContent = '검사할 기록을 찾지 못했습니다'; }  // "고칠 곳 없음"이 아니다
  else { sh.className = 'shield ok'; $('#shield-t').textContent = '✓'; $('#h-title').textContent = '고칠 곳이 없습니다'; }
  $('#h-sub').textContent = `마지막 검사: ${p.now} · 대화 기록 ${p.ntr}개 · 점검 대상 ${(p.targets || []).filter((t) => t.included).length}곳`;
  if (!p.ntr) $('#h-sub').textContent = `찾아본 곳: ${p.projects_dir || '~/.claude/projects'} — 이 PC에서 Claude Code를 쓴 적이 없거나 기록 위치가 다르면 검사할 것이 없습니다.`;
  $('#h-ign').textContent = p.ignored ? `계속 무시(예외 목록)로 숨긴 항목 ${p.ignored}개` : '';
}

let current = null;  // 오른쪽에 보이는 항목
function renderRows() {
  const box = $('#rows');
  if (!S || !S.plan) { box.innerHTML = `<p class="muted" style="padding:16px">${S && S.oldPlan ? esc(OLD_MSG) : '아직 검사 결과가 없습니다. 홈에서 "지금 검사"를 누르세요.'}</p>`; return; }
  $('#r-when').textContent = `${S.plan.now} · ${S.plan.rows.length}건`;
  const ignored = new Set((S.ignore && S.ignore.ids) || []);
  const rows = S.plan.rows.filter((r) => !ignored.has(r.id) && (filter === 'all' || SEV(r.g) === filter));
  box.innerHTML = rows.map((r) => {
    const [cls] = SEV_TXT[SEV(r.g)];
    return `<div class="item${current === r.id ? ' on' : ''}" data-id="${esc(r.id)}" data-todo="${esc(r.todo_line)}">
      <div class="ic ${cls}">${r.g >= 3 ? 'i' : '!'}</div>
      <div><div class="t">${esc(r.title)}</div><div class="w">${esc(r.where_short)}</div><div class="s">해결 방법 보기 ›</div></div></div>`;
  }).join('') || '<p class="muted" style="padding:16px">이 묶음에는 항목이 없습니다.</p>';
  $$('#rows .item').forEach((it) => (it.onclick = () => showDetail(it.dataset.id)));
  if (!current || !rows.some((r) => r.id === current)) showDetail(rows.length ? rows[0].id : null);
}

function showDetail(id) {
  current = id;
  $$('#rows .item').forEach((x) => x.classList.toggle('on', x.dataset.id === id));
  const r = id && S.plan.rows.find((x) => x.id === id);
  $('#browser-btn').disabled = !r;
  if (!r) { $('#detail').innerHTML = '<p class="muted">왼쪽에서 항목을 고르면 해결 방법이 여기에 나옵니다.</p>'; return; }
  $('#detail').innerHTML = r.guide_html + '<div class="gbtns"><button class="greport">이 항목이 틀렸어요</button></div>';  // 엔진이 만든 안내(본문은 엔진에서 이스케이프됨)
  $('#detail .greport').onclick = () => window.api.reportProblem('항목이 틀렸어요', { id: r.id, title: r.title });
  $$('#detail .gcopy').forEach((b) => (b.onclick = async () => { await window.api.copy(b.getAttribute('data-copy')); b.textContent = '복사함'; toast('복사했습니다. 터미널이나 Claude Code에 붙여 넣으세요.'); }));
  $$('#detail .gopen').forEach((b) => (b.onclick = async () => { const x = await window.api.openPath(b.dataset.path); if (!x.ok) toast('열지 못했습니다: ' + (x.error || '')); }));
  $$('#detail .gfinder').forEach((b) => (b.onclick = () => window.api.showInFolder(b.dataset.path)));
  $$('#detail .gignore').forEach((b) => (b.onclick = async () => {
    S.ignore = await window.api.ignore(r.id, { name: r.title, todo: r.where_short }, true);
    current = null; renderRows(); renderIgnore(); toast('다음 검사부터 이 항목은 보이지 않습니다. 예외 목록에서 되돌릴 수 있습니다.');
  }));
  document.querySelector('.detail').scrollTop = 0;  // 다른 항목을 누르면 해결 방법 맨 위부터
}
$('#report-btn').onclick = () => S.lastDir && window.api.openReport(S.lastDir, 'fixplan.html');  // 전체 보고서(고칠 계획 한 장)
// AI에게 맡기기: 지금 보는 묶음(전체면 조치 필요·확인 권장)을 AI가 읽는 파일로 저장하고, 넘기는 법을 오른쪽에 보인다
const SCOPE_TXT = { act: '조치 필요·확인 권장', red: '조치 필요', yellow: '확인 권장', gray: '참고' };
$('#ai-btn').onclick = async () => {
  if (!S || !S.lastDir) return;
  const r = await window.api.aiReport(S.lastDir, filter);
  if (!r.ok) { if (!r.canceled) toast('저장하지 못했습니다: ' + (r.error || '')); return; }
  showAiHelp(r);
};
function showAiHelp(r) {
  current = null;
  $$('#rows .item').forEach((x) => x.classList.remove('on'));
  $('#browser-btn').disabled = true;
  const say = `${r.path} 파일을 읽고, 맨 위 "이 보고서를 받은 AI에게" 규칙대로 항목을 하나씩 확인하고 처리해 줘.`;
  $('#detail').innerHTML = `<div class="aihelp" data-path="${esc(r.path)}"><span class="gbadge y">AI에게 맡기기</span><h1 class="gt">보고서를 저장했습니다 (${r.count}개 항목)</h1>
    <div class="gmeta">${esc(SCOPE_TXT[r.scope] || '')} · <code>${esc(r.path)}</code></div>
    <div class="gbtns"><button class="gfinder" data-path="${esc(r.path)}">Finder에서 보기</button><button class="gopen" data-path="${esc(r.path)}">파일 열기</button></div>
    <div class="gsec"><h3>이 파일은 무엇인가요?</h3><p>AI가 읽고 항목을 하나씩 확인·처리하도록 쓴 보고서입니다. 항목마다 위치, 지금 내용, 확인 명령, 고치는 방법, 그대로 둬도 되는 경우가 들어 있습니다.</p>
      <p>AI는 <b>고치기 전에 바꿀 내용을 보여 주고 승인을 받도록</b> 적혀 있습니다. 끝나면 맨 아래 "처리 결과" 표를 채워 보여 줍니다.</p></div>
    <div class="gsec"><h3>AI에게 이렇게 넘기세요</h3><p class="gnote">아래 문장을 복사해 쓰는 AI에 붙여 넣으세요.</p>
      <div class="gcmd"><code class="wrap">${esc(say)}</code><button class="gcopy p" data-copy="${esc(say)}">복사</button></div>
      <ul class="aitools">
        <li><b>Claude Code · Codex · Gemini CLI (터미널)</b> — 터미널에서 <code>claude</code>(또는 <code>codex</code>, <code>gemini</code>)를 열고 문장을 붙여 넣습니다. 파일을 바꿀 때마다 허락을 묻습니다.</li>
        <li><b>Cursor</b> — 채팅 창에 문장을 붙여 넣습니다(파일을 채팅 창에 끌어다 놓아도 됩니다).</li>
        <li><b>ChatGPT · Gemini (웹)</b> — 파일을 첨부할 수 있지만, 웹 AI는 이 PC의 파일을 직접 보거나 고치지 못합니다. AI가 알려 주는 확인 명령을 터미널에서 돌려 결과를 붙여 넣어 주세요.</li>
      </ul></div>
    <div class="gsec warn"><h3>올리기 전에</h3><p>이 파일에는 이 PC의 파일 경로와 규칙 문장 일부가 들어 있습니다. 회사 밖 서비스(웹 AI 등)에 올리기 전에 회사 규정을 확인하세요.</p></div>
    <div class="gsec ok"><h3>다 끝나면</h3><p>"다시 검사"를 눌러 처리한 항목이 목록에서 사라졌는지 확인하세요.</p></div></div>`;
  $$('#detail .gcopy').forEach((b) => (b.onclick = async () => { await window.api.copy(b.getAttribute('data-copy')); b.textContent = '복사함'; toast('복사했습니다. 쓰는 AI에 붙여 넣으세요.'); }));
  $$('#detail .gopen').forEach((b) => (b.onclick = async () => { const x = await window.api.openPath(b.dataset.path); if (!x.ok) toast('열지 못했습니다: ' + (x.error || '')); }));
  $$('#detail .gfinder').forEach((b) => (b.onclick = () => window.api.showInFolder(b.dataset.path)));
  document.querySelector('.detail').scrollTop = 0;
  toast(`AI에게 맡길 보고서를 저장했습니다 (${r.count}개 항목)`);
}
$('#browser-btn').onclick = () => { const r = current && S.plan.rows.find((x) => x.id === current); if (r) window.api.openReport(S.lastDir, r.guide_page); };

function renderHistory() {
  const rs = S.reports || [];
  $('#hist').innerHTML = rs.slice().reverse().map((h, i, arr) => {
    const prev = arr[i + 1];
    const d = prev ? [['조치 필요', h.red - prev.red], ['확인 권장', h.yellow - prev.yellow], ['참고', h.gray - prev.gray]].filter((x) => x[1]).map((x) => `${x[0]} ${x[1] > 0 ? '+' : ''}${x[1]}`).join(' · ') || '변화 없음' : '첫 검사';
    return `<tr class="h"><td>${esc(h.now)}</td><td class="red">${h.red}</td><td class="yel">${h.yellow}</td><td>${h.gray}</td><td>${esc(d)}${h.ignored ? ` · 계속 무시 ${h.ignored}` : ''}</td><td></td></tr>`;
  }).join('') || '<tr><td colspan="6" class="muted">아직 기록이 없습니다.</td></tr>';
}

function renderIgnore() {
  const it = (S.ignore && S.ignore.items) || [];
  $('#ign').innerHTML = it.map((x) => `<tr class="i" data-id="${esc(x.id)}"><td>${esc(x.name)}</td><td>${esc(x.todo)}</td><td>${esc(x.added)}</td><td class="act"><button>되돌리기</button></td></tr>`).join('') || '<tr><td colspan="4" class="muted">예외 목록이 비어 있습니다.</td></tr>';
  $$('#ign tr.i button').forEach((b) => (b.onclick = async () => { S.ignore = await window.api.ignore(b.closest('tr').dataset.id, null, false); renderIgnore(); renderRows(); }));
}

function renderSettings() {
  $('#upd-ver').textContent = S.version || '';
  const c = S.config || {};
  $('#set-vague').checked = !!(c.checks && c.checks.vague && c.checks.vague.enabled);
  $('#set-inc').value = (c.targets_include || []).join('\n');
  $('#set-exc').value = (c.targets_exclude || []).join('\n');
}
let releasePage = '';
let installCmd = '';
$('#upd-btn').onclick = async () => {
  $('#upd-btn').disabled = true;
  $('#upd-msg').textContent = '확인하는 중…';
  const r = await window.api.checkUpdate();
  $('#upd-btn').disabled = false;
  releasePage = r.page;
  installCmd = r.cmd || '';
  $('#upd-copy').hidden = !(r.state === 'new' && installCmd);
  $('#upd-open').hidden = r.state === 'latest';
  $('#upd-msg').textContent = r.state === 'latest' ? `최신입니다 (${r.cur})` : r.state === 'new' ? `새 판 ${r.latest}이(가) 있습니다 — "설치 명령 복사"를 누르고 터미널(Spotlight에서 "터미널")에 붙여 넣어 Enter를 누르세요. 앱이 닫히고 새 판으로 다시 열립니다` : `확인하지 못했습니다(인터넷·회사망 문제일 수 있음: ${r.error}). Release 페이지에서 직접 확인할 수 있습니다`;
};
$('#report-problem').onclick = () => window.api.reportProblem('문제');
$('#s-report').onclick = () => window.api.reportProblem('문제');
$('#upd-open').onclick = () => window.api.openRelease(releasePage);
$('#upd-copy').onclick = async () => { await window.api.copy(installCmd); $('#upd-copy').textContent = '복사했습니다'; setTimeout(() => { $('#upd-copy').textContent = '설치 명령 복사'; }, 2000); };
$('#set-save').onclick = async () => {
  const lines = (s) => s.split('\n').map((x) => x.trim()).filter(Boolean);
  const c = S.config || {};
  c.checks = c.checks || {};
  c.checks.vague = { ...(c.checks.vague || {}), enabled: $('#set-vague').checked };
  c.targets_include = lines($('#set-inc').value);
  c.targets_exclude = lines($('#set-exc').value);
  S.config = await window.api.config(c);
  $('#set-msg').textContent = '저장했습니다. 다음 검사부터 적용됩니다.';
};

const STAGES = ['targets', 'transcripts', 'check', 'render'];
window.api.onProgress((p) => {
  const i = STAGES.indexOf(p.stage);
  $$('#scan tr[data-st]').forEach((tr, k) => { tr.lastElementChild.textContent = k < i ? '✓ 끝남' : k === i ? '진행 중' : '대기'; });
  let pct = i >= 0 ? (i / STAGES.length) * 100 : 100;
  if (p.stage === 'transcripts' && p.total) { pct = 25 + (p.done / p.total) * 25; $('#s-msg').textContent = `대화 기록을 읽는 중 (${p.done} / ${p.total})`; }
  else if (p.stage === 'check') $('#s-msg').textContent = `파일 ${p.files}개를 점검하는 중`;
  else if (p.stage === 'render') $('#s-msg').textContent = '고칠 계획을 만드는 중';
  else if (p.stage === 'done') pct = 100;
  $('#prog-bar').style.width = pct + '%';
});

const SCAN_BTNS = ['#scan-btn', '#rescan', '#scan-start'];
async function scan() {
  SCAN_BTNS.forEach((b) => { $(b).disabled = true; });  // 검사는 한 번에 하나
  go('scan');
  $('#prog-bar').style.width = '2%';
  $('#s-msg').textContent = '검사를 시작했습니다…';
  $$('#scan tr[data-st]').forEach((tr) => (tr.lastElementChild.textContent = '대기'));
  $('#s-err').hidden = true;
  const r = await window.api.scan();
  SCAN_BTNS.forEach((b) => { $(b).disabled = b === '#scan-btn' && !S.python; });
  if (!r.ok && r.cancelled) { $('#s-msg').textContent = '검사를 멈췄습니다. 다시 하려면 홈에서 "지금 검사"를 누르세요.'; return; }
  if (!r.ok) {
    $('#s-msg').textContent = '검사하지 못했습니다: ' + r.error;
    if (r.errFile) { $('#s-err-path').textContent = r.errFile; $('#s-err').hidden = false; $('#s-err-open').onclick = () => window.api.showInFolder(r.errFile); }
    return;
  }
  await load();
  setFilter('all');
  go('result');
}
$('#scan-btn').onclick = scan;
$('#rescan').onclick = scan;
$('#scan-start').onclick = scan;
$('#cancel-btn').onclick = () => window.api.cancel();

load();
