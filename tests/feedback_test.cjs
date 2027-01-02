// 의견 보내기(app/feedback.js)와 받는 창구(relay/worker.js) 시험: node tests/feedback_test.cjs
const path = require('path');
const { pathToFileURL } = require('url');
const F = require('../app/feedback.js');
let bad = 0; let n = 0;
const ok = (id, d, c, note) => { n += 1; if (!c) bad += 1; console.log(`${c ? '통과' : '실패'} ${id} ${d}${c ? '' : ` | ${JSON.stringify(note)}`}`); };

const HOME = ['', 'Users', 'hong'].join('/'); const MAIL = ['a', 'b.com'].join('@');      // 공개 검사에 걸리지 않게 이어 붙임
const row = { id: 'aaa111', kind: 'plugin', g: 1, k: '플러그인 mega-tools', name: '플러그인 mega-tools', title: '쓰지 않는 기능 7개가 매번 Claude에게 읽히고 있어요', n: 0, tok: 119850, ch: 2125, sure: '아마도', sure_why: '기록에서 한 번도 안 씀', ev: '기록 기간 안', todo: '한 번도 안 씀 — 끄세요', path: '' };
const file = { id: 'bbb222', kind: 'missing', g: 4, k: 'shop/CLAUDE.md', name: 'shop/CLAUDE.md', title: '없는 파일을 가리켜요', n: 0, tok: 0, sure: '확실', sure_why: '~/work/shop/docs/비밀.md 없음', ev: '', todo: '비밀.md 줄을 고치세요', problem: '원문: 비밀 규칙 문장', path: '~/work/shop/CLAUDE.md' };
const base = () => ({
  home: HOME, user: 'hong', projects: ['shop', 'gate-api', 'app'],
  plan: { now: '2026-12-30T10:43', scan: 's1', days: 51, rows: [row, file], skipped: { '형식 모를 기록': 0, '기록 줄': 0 }, odd: {}, targets: [] },
  diag: { plan_scan: 's1', days: 30, uses: { 'plugin:mega-tools': 0 } },
  gains: { days: 30, act: 100000, lost: 5000, causes: [
    { key: 'block|G', kind: 'block', title: 'Mega Gate', plugin: 'mega', off: true, s: 900, x: 800, n: 42, w: 40, last: '2026-12-20' },
    { key: 'hook|settings/우리 회사 검사', kind: 'hook', title: '', owner: 'settings/우리 회사 검사', s: 600, x: 60, n: 9, w: 9, last: '2026-12-29' },
    { key: 'block|H', kind: 'block', title: '회사 비밀 문구', plugin: null, s: 100, x: 100, n: 3, w: 3, last: '2026-12-29' }],
  changes: [{ id: 'c1', kind: 'off', name: 'mega', day: '2026-12-20', key: 'hook|plugin:mega', state: 'ok', before: { act: 9000, cause: 12, lost: 20, start: 7 }, after: { act: 9000, cause: 0.2, lost: 9, start: 6, n: 0 }, words: { cause: 'less', lost: 'less', start: 'less' } }] },
  err: '', now: Date.parse('2026-12-30T03:00:00Z') });
const all = (d) => F.auto(d);
const text = (xs) => JSON.stringify(xs);

{ const m = { 'layout:a|1': { id: 'x' }, 'layout:b|2': { id: 'y' }, 'row:a|1': { id: 'z' } }; const on = F.move(m, { 'a|1': 'a|9', 'c|3': 'c|4' }); const off = F.move(m, {}), none = F.move(m, undefined);
  ok('F00', '다시 분석해 열쇠가 바뀌면 틀림 의견도 새 열쇠로 옮김. 다른 의견은 그대로', on === true && off === false && none === false && JSON.stringify(m) === JSON.stringify({ 'layout:b|2': { id: 'y' }, 'row:a|1': { id: 'z' }, 'layout:a|9': { id: 'x' } }), [on, off, none, m]); }
ok('F01', '값이 서로 맞고 오류가 없으면 스스로 찾은 것이 없음', all(base()).length === 0, all(base()));
{ const d = base(); d.gains.causes[0].last = '2026-12-24'; d.gains.changes[0].after.n = 67;
  ok('F02', '끈 플러그인이 그 뒤에도 돈 것은 담지 않음(프로젝트 설정에서 켜 둔 것일 수 있어 앱의 잘못이라고 확인할 수 없음)', all(d).length === 0, all(d)); }
{ const d = base(); d.diag.uses['plugin:mega-tools'] = 5; ok('F03', '세는 것이 다른 두 값(검사는 skill만, 진단서는 도구까지)은 견주지 않음', all(d).length === 0, all(d)); }
{ const d = base(); d.gains.causes[1].x = 700; const a = all(d); const e = base(); e.gains.lost = 200000; const b = all(e); const f = base(); f.gains.lost = 500; const c = all(f);
  ok('F06', '있을 수 없는 시간(몫이 전체보다 큼, 잃은 시간이 일한 시간보다 김, 원인의 합이 잃은 시간보다 큼)을 찾음', [a, b, c].every((x) => x.length === 1 && x[0].kind === 'mismatch'), [a, b, c]); }
{ const d = base(); d.gains.changes[0].before.start = null; const x = all(d);
  ok('F07', '견줄 값이 없는데 줄었다고 함 → 한 건', x.length === 1 && /열 때 읽는 양/.test(text(x)), x);
  d.gains.changes[0].state = 'wait'; ok('F08', '아직 견주는 중인 것은 보지 않음', all(d).length === 0, all(d)); }
{ const d = base(); d.plan.odd = { assistant: 3, [`${HOME}/x y`]: 2 }; const x = all(d);
  ok('F09', '모양이 달라 앱이 건너뛴 기록 줄 → 종류와 줄 수만(이름 모양이 아닌 것은 뺌)', x.length === 1 && x[0].kind === 'error' && x[0].lines.join() === 'assistant 3줄', x);
  d.plan.odd = ['mode', 'last-prompt']; d.plan.skipped = { '기록 파일': 1, '형식 모를 기록': 1, '기록 줄': 2, '설정 파일': 1, '문서': 3 };
  ok('F09b', '옛 검사가 남긴 형식 이름, 권한이 없거나 깨진 파일의 수는 담지 않음', all(d).length === 0, all(d)); }
{ const d = base(); d.err = `2026-12-30T02:00:00.000Z 엔진 종료 코드 1\nTraceback (most recent call last):\n  File "${HOME}/work/shop/agent_doctor.py", line 12, in main\n    x = secret_line()\nKeyError: 'shop'\n`; const x = all(d);
  ok('F10', '검사 오류 → 단계·오류 문장·엔진 줄 번호, 집·사용자·프로젝트 이름과 코드 줄은 없음', x.length === 1 && x[0].kind === 'error' && /KeyError/.test(text(x)) && /agent_doctor\.py:12/.test(text(x)) && !/hong|shop|secret_line/.test(text(x)), x);
  { const y = base(); y.err = `2026-12-30T02:00:00.000Z 엔진 종료 코드 1\n오류: 점검 중 예상하지 못한 문제\nTraceback (most recent call last):\n  File "${HOME}/a/gains.py", line 3, in f\nValueError: x\n`; ok('F10b', '엔진이 붙인 "오류:"를 겹쳐 적지 않음', all(y).length === 1 && all(y)[0].lines.includes('오류: 점검 중 예상하지 못한 문제'), all(y));
    y.err = '2026-12-30T02:00:00.000Z 엔진 종료 코드 2\n오류: 설정 파일이 올바른 JSON이 아닙니다\n'; ok('F10c', '앱이 까닭을 알고 안내한 멈춤(설정이 깨짐 등)은 앱의 오류가 아니라 담지 않음', all(y).length === 0, all(y)); }
  d.now += 40 * 864e5; ok('F11', '오래된 오류(2주 넘음)는 보내지 않음', all(d).length === 0, all(d)); }
{ const d = base(); d.diag.review_error = `로그인이 필요합니다 ${MAIL}`; d.diag.measure_error = '시간이 다 됨'; ok('F12', '진단서 분석·실측 실패는 로그인·연결 때문일 수 있어 담지 않음', all(d).length === 0, all(d)); }

{ const x = F.wrong(base(), 'row:aaa111', 'num');
  ok('F13', '틀림(개선 항목): 앱이 한 말·숫자·기간·근거·확신과 고른 까닭', x.kind === 'wrong' && x.why === '숫자가 다름' && /쓰지 않는 기능 7개/.test(x.title) && ['한 번도 안 씀', '51일', '아마도', 'mega-tools'].every((w) => text(x).includes(w)), x); }
{ const x = F.wrong(base(), 'row:bbb222', 'cause');
  ok('F14', '틀림(파일 항목): 경로·문서의 글은 담지 않고, 누구나 쓰는 이름(CLAUDE.md 등)만 문서 종류로', x && !/비밀|shop|work/.test(text(x)) && /문서 종류: CLAUDE\.md/.test(text(x)) && /없는 파일을 가리켜요/.test(x.title), x);
  const d = base(); d.plan.rows[1] = { ...file, path: '~/work/shop/연봉표.md' }; const y = F.wrong(d, 'row:bbb222', 'num'); ok('F14b', '내가 지은 파일 이름은 확장자만', /문서 종류: \.md/.test(text(y)) && !/연봉/.test(text(y)), y); }
{ const a = F.wrong(base(), 'cause:block|G', 'cause'); const b = F.wrong(base(), 'cause:hook|settings/우리 회사 검사', 'fixed'); const c = F.wrong(base(), 'cause:block|H', 'num'); const e = F.wrong(base(), 'change:c1', 'num');
  ok('F15', '틀림(시간): 횟수·시간·마지막 날, 플러그인의 글은 담고 내 훅 이름과 주인을 모르는 글은 가림', /Mega Gate/.test(text(a)) && /42번/.test(text(a)) && !/우리 회사/.test(text(b)) && /600초/.test(text(b)) && !/비밀/.test(text(c)) && /12/.test(text(e)) && /0\.2/.test(text(e)), [a, b, c, e]); }
{ const d = base(); d.gains.changes.push({ id: 'c2', kind: 'mark', name: '우리 회사 검사', key: 'hook|settings/우리 회사 검사', day: '2026-12-20', state: 'ok', before: { lost: 1 }, after: { lost: 1 }, words: {} }); const x = F.wrong(d, 'change:c2', 'num');
  ok('F15b', '바꾼 것이 내 훅이면 그 이름을 담지 않음', x && !/우리 회사/.test(text(x)) && /12-20/.test(text(x)), x); }
{ const d = { ...base(), home: '/data/u1' }; const m = F.mask(d, '/data/u1/메모.md'); ok('F17b', '집 폴더가 흔한 자리가 아니어도 경로를 가림', m === '(경로)', m); }
{ const d = base(); d.layout = { version: 1, rules: { state: { name: '지금 상태가 규칙 문서에 있음', to: '상태 문서로 옮기기' } }, common: { items: [] }, projects: [{ name: 'shop', items: [{ key: 'state|ab', rule: 'state', path: `${HOME}/work/shop/CLAUDE.md`, sure: '권장', note: 'shop 비밀', lines: [{ n: 1, text: '비밀 문장' }, { n: 2, text: 'x' }] }] }] };
  const x = F.wrong(d, 'layout:state|ab', 'advice');
  ok('F30', '틀림(전체 구조): 기준 이름·번호·확신도·줄 수만. 문서의 글과 프로젝트 이름은 담지 않음', x && /지금 상태가 규칙 문서에 있음/.test(x.title) && /2줄/.test(text(x)) && /CLAUDE\.md/.test(text(x)) && !/비밀|shop|work/.test(text(x)) && F.wrong(d, 'layout:zzz', 'advice') === null && F.wrong(base(), 'layout:state|ab', 'advice') === null, x); }
ok('F16', '없는 항목이나 모르는 까닭이면 만들지 않음', F.wrong(base(), 'row:zzz', 'num') === null && F.wrong(base(), 'row:aaa111', 'zzz') === null && F.wrong(base(), 'etc', 'num') === null, 0);
{ const m = F.mask(base(), `shop 폴더 ${HOME}/work/x.md ~/work/y hong gate-api application ${MAIL} ghp_abcdefghijklmnopqrstuvwxyz0123456789`);
  ok('F17', '가리기: 경로·이름·프로젝트·메일·열쇠. 짧은 프로젝트 이름(app)은 낱말 속까지 건드리지 않음', !/shop|hong|gate-api|ghp_|work/.test(m) && !m.includes(MAIL) && /application/.test(m), m); }
{ const d = base(); d.gains.lost = 200000; const a = all(d)[0].id; const b = all(d)[0].id; d.gains.lost = 200001; ok('F18', '같은 내용은 같은 번호, 내용이 바뀌면 다른 번호(보낸 것을 되풀이하지 않게)', a === b && a !== all(d)[0].id, a); }

(async () => {
  const W = (await import(pathToFileURL(path.join(__dirname, '..', 'relay', 'worker.js')).href)).default;
  const JPG = '/9j/' + 'A'.repeat(400);
  const good = () => ({ v: 1, app: '0.21.0', os: 'macOS 27.3 · arm64', text: '@someone 순서가 보이면 좋겠습니다 ``` #1', items: [{ kind: 'wrong', title: '멈춘 원인', why: '원인이 다름', lines: ['42번 막음'] }], pictures: [JPG] });
  let log; let full = false; let deny = null;
  const env = { GITHUB_TOKEN: 'tok-secret', REPO: 'o/r', DAILY: '100' };
  globalThis.fetch = async (u, o = {}) => {
    log.push({ u: String(u), o });
    if (deny && String(u).includes(deny)) return new Response('{"message":"tok-secret nope"}', { status: 403 });
    if (!o.method) return new Response(JSON.stringify(full ? [{ created_at: new Date().toISOString() }] : []), { status: 200 });
    return new Response(JSON.stringify(String(u).endsWith('/issues') ? { number: 7 } : {}), { status: 201 });
  };
  const send = async (body, o = {}) => { log = []; const r = await W.fetch(new Request('https://x.dev/', { method: 'POST', headers: { 'content-type': 'application/json', ...(o.h || {}) }, body: typeof body === 'string' ? body : JSON.stringify(body) }), { ...env, ...(o.env || {}) }); return [r.status, await r.json()]; };
  const issue = () => { const c = log.find((x) => x.o.method === 'POST'); return c && JSON.parse(c.o.body); };
  { const [s, j] = await send(good()); const i = issue(); const put = log.find((x) => x.o.method === 'PUT');
    ok('W01', '글·사진·틀린 내용이 비공개 저장소의 한 건으로', s === 200 && j.ok && j.pictures === 1 && put.u.startsWith('https://api.github.com/repos/o/r/contents/pictures/') && JSON.parse(put.o.body).content === JPG && i.title.startsWith('[틀린 판단] 멈춘 원인') && i.labels.includes('틀린 판단') && i.body.includes('42번 막음') && i.body.includes('원인이 다름') && i.body.includes('?raw=true'), [s, j, i]);
    ok('W02', '보낸 글은 코드 칸 안에 그대로(사람 부르기·서식이 살아나지 않게), 칸을 닫는 글자가 있어도 칸이 더 김', /\n````+text\n@someone[^\n]*\n````+\n/.test(i.body), i.body);
    ok('W03', '답에 열쇠나 저장소 이름, 글 번호가 없음', !/tok-secret|o\/r|7/.test(JSON.stringify(j)), j); }
  { const g = good(); g.items = []; const [s] = await send(g); ok('W04', '의견만 있으면 [의견]', s === 200 && issue().title.startsWith('[의견] ') && issue().labels.join() === '의견', issue()); }
  { const g = good(); g.items.push({ kind: 'mismatch', title: '가', lines: [] }, { kind: 'error', title: '나', lines: [] }); await send(g); ok('W05', '종류마다 이름표', issue().labels.length === 3, issue().labels); }
  const no = [];
  for (const [name, b, h, want] of [['글 없음', { ...good(), text: ' ', items: [], pictures: [] }, 0, 400], ['JSON 아님', '{', 0, 400], ['모르는 판', { ...good(), v: 2 }, 0, 400], ['글이 김', { ...good(), text: 'x'.repeat(5001) }, 0, 400], ['사진 4장', { ...good(), pictures: [JPG, JPG, JPG, JPG] }, 0, 400], ['사진 아님', { ...good(), pictures: ['PHN2Zz4='] }, 0, 400], ['사진에 다른 글자', { ...good(), pictures: [`${JPG}","branch":"x`] }, 0, 400], ['항목이 많음', { ...good(), items: Array(41).fill({ kind: 'wrong', title: 'a', lines: [] }) }, 0, 400], ['모르는 종류', { ...good(), items: [{ kind: 'x', title: 'a', lines: [] }] }, 0, 400], ['줄이 글이 아님', { ...good(), items: [{ kind: 'wrong', title: 'a', lines: [{}] }] }, 0, 400], ['너무 큼', { ...good(), pictures: ['/9j/' + 'A'.repeat(4e6)] }, 0, 413], ['다른 형식', good(), { 'content-type': 'text/plain' }, 415]]) {
    const [s] = await send(b, h ? { h } : {}); if (s !== want || log.length) no.push([name, s, log.length]);
  }
  ok('W06', '맞지 않는 것은 GitHub에 닿기 전에 거절', !no.length, no);
  { const r = await W.fetch(new Request('https://x.dev/'), env); ok('W07', '글 보내기 말고는 받지 않음', r.status === 405, r.status); }
  { full = true; const [s] = await send(good()); full = false; ok('W08', '하루 한도를 넘으면 사진도 올리지 않고 거절', s === 429 && log.length === 1, [s, log.length]); }
  { const [s] = await send(good(), { env: { LIMIT: { limit: async () => ({ success: false }) } } }); ok('W09', '한 곳에서 잇달아 보내면 거절', s === 429 && !log.length, s); }
  { deny = '/contents/'; const [s, j] = await send(good()); deny = null; ok('W10', '사진만 못 올리면 글은 올리고 몇 장인지 바로 말함', s === 200 && j.pictures === 0 && /1장/.test(issue().body), [s, j]); }
  { deny = '/issues'; const [s, j] = await send(good()); deny = null; ok('W11', 'GitHub가 거절하면 실패라고 하고 까닭 글에 열쇠가 없음', s === 502 && !j.ok && !/tok-secret/.test(JSON.stringify(j)), [s, j]); }
  { const [s] = await send(good(), { env: { GITHUB_TOKEN: '' } }); ok('W12', '열쇠를 넣기 전이면 준비 안 됨', s === 503 && !log.length, s); }
  console.log(`${n - bad}/${n} 통과`); process.exit(bad ? 1 : 0);
})();
