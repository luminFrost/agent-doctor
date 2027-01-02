// 의견 보내기: 진단에서 틀렸거나 오류가 난 것을 근거와 함께 모은다. 보내는 일은 main.js, 받는 곳은 relay/worker.js.
// 담는 것은 여기 적은 값뿐이다. 파일 이름·경로·프로젝트 이름·규칙과 대화의 글은 담지 않는다.
const crypto = require('crypto');

const WHY = { num: '숫자가 다름', cause: '원인이 다름', fixed: '이미 고침', advice: '권하는 방법이 안 맞음', unclear: '무슨 말인지 모르겠음' };
const KEEP_DAYS = 14;        // 이보다 오래된 오류는 보내지 않는다
const DAY = 864e5;
const plugOf = (r) => (r.kind === 'plugin' ? String(r.name || '').replace(/^플러그인 /, '') : '');

function mask(d, t) {
  let s = String(t == null ? '' : t);
  s = s.replace(/\b(?:gh[a-z]_|github_pat_|sk-|xox[a-z]-)[\w-]{8,}/g, '(가림)').replace(/[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g, '(메일)');
  if (d.home) s = s.split(d.home).join('~');
  s = s.replace(/(?:~|\/(?:Users|home|private|var|tmp|Volumes|opt))\/[^\s"'`,)]+/g, '(경로)');
  const names = [d.user, ...(d.projects || [])].filter((x) => x && String(x).length > 1).sort((a, b) => b.length - a.length);
  for (const x of names) s = s.replace(new RegExp(`(?<![\\p{L}\\p{N}_])${String(x).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![A-Za-z0-9_])`, 'gu'), '(이름)');
  return s;
}
function item(d, kind, title, lines, why) {
  const x = { kind, title: mask(d, title).slice(0, 120), lines: lines.filter(Boolean).map((l) => mask(d, l).slice(0, 300)) };
  if (why) x.why = why;
  x.id = crypto.createHash('sha1').update(JSON.stringify(x)).digest('hex').slice(0, 12);
  return x;
}

// 오류 전문에서 보낼 것만: 언제, 어느 단계, 오류 문장, 앱 엔진의 어느 줄. 코드 줄은 뺀다
function errItem(d) {
  const ls = String(d.err || '').split('\n');
  if (!/^Traceback \(most recent call last\)/m.test(String(d.err))) return null;      // 앱이 까닭을 알고 안내한 멈춤(깨진 설정 등)은 앱의 오류가 아니다
  const at = Date.parse(ls[0].split(' ')[0]);
  if (!at || d.now - at > KEEP_DAYS * DAY) return null;
  const last = ls.find((l) => l.startsWith('오류:')) || ls.filter((l) => /^\S/.test(l)).slice(1).pop() || '';
  const where = [...String(d.err).matchAll(/File "[^"]*\/([a-z_]+\.py)", line (\d+)/g)].map((m) => `${m[1]}:${m[2]}`).slice(-4);
  return item(d, 'error', /진단 엔진/.test(ls[0]) ? '진단서를 만들다 멈춤' : '검사하다 멈춤', [`난 때: ${ls[0].slice(0, 10)}`, `오류: ${last.replace(/^오류:\s*/, '')}`, where.length && `자리: ${where.join(' → ')}`]);
}

// 앱이 스스로 찾는 것: 앱의 잘못이라고 여기 있는 값만으로 확인되는 것만. 사용자의 설정·권한·로그인·연결 때문일 수 있는 것은 담지 않는다
function auto(d) {
  const out = []; const p = d.plan || {}; const g = d.gains;
  const add = (...a) => out.push(item(d, ...a));
  if (g) {
    for (const c of g.changes || []) {
      const w = c.words || {};
      const none = c.state === 'ok' ? [['cause', '이 원인으로 잃은 시간'], ['lost', '잃은 시간 모두'], ['start', '열 때 읽는 양']].filter(([k]) => w[k] && (((c.before || {})[k] ?? null) === null || ((c.after || {})[k] ?? null) === null)) : [];
      if (none.length) add('mismatch', '견줄 값이 없는데 결론을 냄', none.map(([k, name]) => `${name}: 결론 ${w[k]}, 앞 ${c.before[k] ?? '없음'}, 뒤 ${c.after[k] ?? '없음'}`));
    }
    const over = (g.causes || []).filter((c) => c.x > c.s + 1);
    if (over.length) add('mismatch', '한 원인의 몫이 그 원인의 전체 시간보다 큼', over.map((c) => `${c.kind}: 전체 ${c.s}초, 몫 ${c.x}초`));
    const sum = (g.causes || []).reduce((a, c) => a + c.x, 0);
    if (g.lost > g.act + 1) add('mismatch', '잃은 시간이 일한 시간보다 긺', [`일한 시간 ${g.act}초`, `잃은 시간 ${g.lost}초`]);
    else if (sum > g.lost + 60 + (g.causes || []).length) add('mismatch', '원인마다의 몫을 더하면 잃은 시간보다 큼', [`몫의 합 ${sum}초`, `잃은 시간 ${g.lost}초`]);
  }
  const e = errItem(d); if (e) out.push(e);
  const odd = Object.entries(p.odd || {}).filter(([t]) => /^[a-z][a-z0-9_-]{1,40}$/i.test(t));      // 옛 검사가 남긴 목록은 번호가 열쇠라 여기서 빠진다(확인되지 않은 것)
  if (odd.length) add('error', '모양이 달라 앱이 건너뛴 기록 줄이 있음', odd.map(([t, k]) => `${t} ${k}줄`));
  return out;
}

const KIND = { wait: '친 말이 명령이 끝나기를 기다림', block: '훅이 도구를 막음', rewrite: '훅이 답을 다시 쓰게 함', hook: '훅을 기다림' };
const ownerOf = (c) => { const o = String(c.owner || ''); return c.plugin || (o.startsWith('plugin:') ? o.slice(7) : ''); };
const COMMON = ['CLAUDE.md', 'CLAUDE.local.md', 'AGENTS.md', 'SKILL.md', 'MEMORY.md', 'README.md', 'CHANGELOG.md', 'settings.json', 'settings.local.json', '.mcp.json'];
const docKind = (p) => { const b = String(p || '').split('/').pop(); return COMMON.includes(b) ? b : (b.match(/\.[a-z0-9]{1,8}$/i) || [''])[0]; };      // 내가 지은 이름은 확장자만
const LV = ['조치 필요', '확인 권장', '확인 권장'];

// 사람이 "틀림"을 누른 것 하나: 앱이 한 말과 그 근거. 번호는 row:·cause:·change:·layout: 뒤에 붙는다
function wrong(d, key, why) {
  if (!Object.hasOwn(WHY, why)) return null;
  const i = String(key).indexOf(':'); const [t, id] = [String(key).slice(0, i), String(key).slice(i + 1)];
  const g = d.gains || {}; const p = d.plan || {};
  if (t === 'row') {
    const r = (p.rows || []).find((x) => x.id === id);
    if (!r) return null;
    const plug = plugOf(r);
    return item(d, 'wrong', r.title, [`항목: ${r.kind} · ${LV[r.g] || '참고'} · ${r.id}`, plug && `플러그인: ${plug}`, plug && `앱의 판단: ${r.todo}`, !plug && docKind(r.path) && `문서 종류: ${docKind(r.path)}`, plug ? `잰 값: 쓴 횟수 ${r.n ?? '-'}, 글자 ${r.ch ?? '-'}, 토큰 어림 ${Math.round(r.tok || 0)}` : `잰 값: 센 수 ${r.n ?? '-'}, 글자 ${r.ch ?? '-'}, 실패한 횟수 ${r.fails ?? '-'}`, `본 기간: ${p.days}일`, r.sure && `확신: ${r.sure}${plug && r.sure_why ? `(${r.sure_why})` : ''}`], WHY[why]);
  }
  if (t === 'cause') {
    const c = (g.causes || []).find((x) => x.key === id);
    if (!c) return null;
    const own = ownerOf(c);
    return item(d, 'wrong', `잃은 시간: ${KIND[c.kind] || c.kind}`, [own ? `플러그인: ${own}` : `주인: ${String(c.owner || '모름').split(/[:/]/)[0]}`, own && c.title && `훅의 글: ${c.title}`, `앱의 판단: ${g.days}일 동안 ${c.n}번, 걸린 시간 ${c.s}초, 줄일 수 있는 시간 ${c.x}초`, `근거: 이어서 한 일이 있는 ${c.w}번으로 셈, 마지막 ${c.last}`, c.off && '꺼 둔 플러그인으로 봄'], WHY[why]);
  }
  if (t === 'change') {
    const c = (g.changes || []).find((x) => x.id === id);
    if (!c) return null;
    const pub = ['off', 'on'].includes(c.kind) || String(c.key || '').startsWith('hook|plugin:');
    const v = (s) => (s ? `잃은 시간 ${s.lost ?? '-'}분, 이 원인 ${s.cause ?? '-'}분, 열 때 ${s.start ?? '-'}, 일한 시간 ${s.act ?? '-'}초` : '-');
    return item(d, 'wrong', `변경 효과: ${{ off: '플러그인 끔', on: '플러그인 켬' }[c.kind] || '원인을 바꿈'}`, [pub && `플러그인: ${c.name}`, `바꾼 날: ${c.day} · 상태: ${c.state}${c.edit ? ` · 훅 ${c.edit}, 한 번에 ${c.was}초 → ${c.took ?? '-'}초(${c.runs}번)` : ''}`, `앞: ${v(c.before)}`, `뒤: ${v(c.after)}`, `앱의 결론: ${JSON.stringify(c.words || {})}`], WHY[why]);
  }
  if (t === 'layout') {      // 전체 구조의 제안. 문서의 글은 담지 않는다
    const l = d.layout || {};
    const x = [l.common, ...(l.projects || [])].flatMap((s) => (s && s.items) || []).find((y) => y.key === id);
    const r = x && (l.rules || {})[x.rule];
    if (!r) return null;
    return item(d, 'wrong', `전체 구조: ${r.name}`, [`기준: ${x.rule} · 기준표 ${l.version} · ${x.sure}`, `앱의 제안: ${r.to}`, docKind(x.path) && `문서 종류: ${docKind(x.path)}`, `찾은 줄: ${x.lines.length}줄`], WHY[why]);
  }
  return null;
}
// 다시 분석해 열쇠가 바뀐 제안: 틀림 의견도 새 열쇠로 옮겨야 되돌릴 때 함께 지워진다. 옮긴 것이 있나
function move(marks, moved) {
  let any = false;
  for (const [from, to] of Object.entries(moved || {})) {
    const a = `layout:${from}`;
    if (Object.hasOwn(marks, a)) { marks[`layout:${to}`] = marks[a]; delete marks[a]; any = true; }
  }
  return any;
}

module.exports = { WHY, mask, auto, wrong, move };
