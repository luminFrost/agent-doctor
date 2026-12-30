// 의견 보내기: 진단에서 틀렸거나 오류가 난 것을 근거와 함께 모은다. 보내는 일은 main.js, 받는 곳은 relay/worker.js.
// 담는 것은 여기 적은 값뿐이다. 파일 이름·경로·프로젝트 이름·규칙과 대화의 글은 담지 않는다.
const crypto = require('crypto');

const WHY = { num: '숫자가 다름', cause: '원인이 다름', fixed: '이미 고침', advice: '권하는 방법이 안 맞음', unclear: '무슨 말인지 모르겠음' };
const KEEP_DAYS = 14;        // 이보다 오래된 오류는 보내지 않는다
const DAY = 864e5;
const norm = (s) => String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, '-');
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
  const at = Date.parse(ls[0].split(' ')[0]);
  if (!at || d.now - at > KEEP_DAYS * DAY) return null;
  const last = ls.find((l) => l.startsWith('오류:')) || ls.filter((l) => /^\S/.test(l)).slice(1).pop() || '';
  const where = [...String(d.err).matchAll(/File "[^"]*\/([a-z_]+\.py)", line (\d+)/g)].map((m) => `${m[1]}:${m[2]}`).slice(-4);
  return item(d, 'error', /진단 엔진/.test(ls[0]) ? '진단서를 만들다 멈춤' : '검사하다 멈춤', [`난 때: ${ls[0].slice(0, 10)}`, `오류: ${last.replace(/^오류:\s*/, '')}`, where.length && `자리: ${where.join(' → ')}`]);
}

// 앱이 스스로 찾는 것: 서로 맞아야 하는 두 값이 어긋난 것, 오류, 못 읽은 기록
function auto(d) {
  const out = []; const p = d.plan || {}; const g = d.gains; const dg = d.diag || {};
  const add = (...a) => out.push(item(d, ...a));
  if (g) {
    for (const c of g.changes || []) {
      if (c.kind === 'off' && !c.edit && (c.after || {}).n > 0) {      // after.n은 끈 뒤에 연 창에서 돈 횟수. 이미 열려 있던 창에서 돈 것은 셈에서 뺀 것이라 어긋난 것이 아니다
        const later = (g.causes || []).filter((x) => x.last > c.day && (x.key === c.key || (x.plugin && norm(x.plugin) === norm(c.name))));
        if (later.length) add('mismatch', '끈 플러그인이 그 뒤에도 돎', [`플러그인: ${c.name}`, `끈 날(변경 내역): ${c.day}`, `끈 뒤 새로 연 창에서 돈 횟수: ${c.after.n}`, `마지막으로 돈 날(기록): ${later.map((x) => x.last).sort().pop()}`, c.old ? `끈 뒤 옛 창에서 일한 시간: ${c.old}초` : '']);
      }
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
  if (dg.plan_scan && dg.plan_scan === p.scan && p.days >= dg.days) {
    for (const r of p.rows || []) {
      const name = plugOf(r); const used = name && !r.n ? Number((dg.uses || {})[`plugin:${name}`] || 0) : 0;
      if (used) add('mismatch', '검사는 안 썼다고 하고 진단서는 썼다고 함', [`플러그인: ${name}`, `검사: ${p.days}일 동안 0번`, `진단서: ${dg.days}일 동안 ${used}번`]);
    }
  }
  const e = errItem(d); if (e) out.push(e);
  const sk = Object.entries(p.skipped || {}).filter(([, k]) => k);
  const odd = (p.odd || []).filter((t) => /^[a-z][a-z0-9_-]{1,40}$/i.test(t));
  if (sk.length) add('error', '읽지 못한 기록이 있음', [...sk.map(([k, c]) => `${k}: ${c}개`), odd.length && `모르는 형식: ${odd.join(', ')}`]);
  for (const [k, name] of [['review_error', '내용 분석'], ['measure_error', '실측']]) if (dg[k]) add('error', `진단서 ${name}이 실패함`, [`오류: ${dg[k]}`]);
  return out;
}

const KIND = { wait: '친 말이 명령이 끝나기를 기다림', block: '훅이 도구를 막음', rewrite: '훅이 답을 다시 쓰게 함', hook: '훅을 기다림' };
const ownerOf = (c) => { const o = String(c.owner || ''); return c.plugin || (o.startsWith('plugin:') ? o.slice(7) : ''); };
const COMMON = ['CLAUDE.md', 'CLAUDE.local.md', 'AGENTS.md', 'SKILL.md', 'MEMORY.md', 'README.md', 'CHANGELOG.md', 'settings.json', 'settings.local.json', '.mcp.json'];
const docKind = (p) => { const b = String(p || '').split('/').pop(); return COMMON.includes(b) ? b : (b.match(/\.[a-z0-9]{1,8}$/i) || [''])[0]; };      // 내가 지은 이름은 확장자만
const LV = ['조치 필요', '확인 권장', '확인 권장'];

// 사람이 "틀림"을 누른 것 하나: 앱이 한 말과 그 근거. 번호는 row:·cause:·change: 뒤에 붙는다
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
  return null;
}
module.exports = { WHY, mask, auto, wrong };
