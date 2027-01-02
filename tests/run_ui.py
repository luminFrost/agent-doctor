#!/usr/bin/env python3
"""화면 시험(빠름): 앱 화면(app/renderer)을 헤드리스 Chrome에서 가짜 응답(window.api)으로 눌러 본다.
앱 창·클립보드·claude를 쓰지 않는다. 앱 전체를 잇는 확인은 tests/app_e2e.py.
  python3 tests/run_ui.py"""
import html, json, os, re, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import repeats
HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(os.path.dirname(HERE), 'app', 'renderer')
CHROME = os.environ.get('CHROME') or '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'

STUB = r'''
const calls = [], gate = {}; let progress;
const hold = (k) => new Promise((ok, no) => { gate[k] = { ok, no }; });
const DOCS = ['/h/CLAUDE.md', '/h/a.md', '/h/b.md'];
const plan = (kind, o) => { const ex = (o && o.exclude) || []; return { ok: true, kind, text: '계획 글', claude: '/c/claude', canRun: true, docs: 3 - ex.length, chars: 100, doc_chars: 50, est_tokens: 28100, runs: 2, target_names: ['x'],
  doc_list: DOCS.filter((d) => !ex.includes(d)).map((d) => ({ path: d, label: d, chars: 5 })), excluded: ex.map((d) => ({ path: d, label: d })) }; };
const over = {};
const base = { claudeLink: async () => true, claudeOpen: async () => ({ ok: true }), since: async () => [], state: async () => ({ python: '/usr/bin/python3', plan: null, diag: { at: '2026-12-24T00:00:00Z', dir: '/d/x', sessions: 3, days: 30, summary: { one: '결론' } }, config: {}, history: [], ignore: [] }), diagPlan: async (k, o) => plan(k, o) };
window.api = new Proxy({}, { get: (_t, k) => (...a) => { if (k === 'onProgress') { progress = a[0]; return undefined; } calls.push([k, ...a]); if (over[k]) return over[k](...a); if (base[k]) return base[k](...a); return k.startsWith('on') ? undefined : Promise.resolve({}); } });
'''
TEST = r'''
const out = []; const ok = (id, desc, pass, note) => out.push({ id, desc, ok: !!pass, note: JSON.stringify(note === undefined ? '' : note) });
const tick = (n = 5) => new Promise((r) => setTimeout(r, n));
// 사진 읽기는 가상 시간 밖에서 돈다: 끝날 때까지 쉬지 않고 돌아 가상 시간이 먼저 다 지나가지 않게 한다
const real = async (p) => { let end = false; p.then(() => { end = true; }, () => { end = true; }); while (!end) { for (let i = 0, x = 0; i < 1e6; i += 1) x += i; await new Promise((r) => { const c = new MessageChannel(); c.port1.onmessage = r; c.port2.postMessage(0); }); } return p; };
const task = (k) => homeTasks().find((x) => x.k.startsWith(k)) || null;
const dis = (q) => document.querySelector(q).disabled;
const ALL = ['#scan-btn', '#rescan', '#dg-remake', '#scan-start', '#dg-make', '#dg-m-plan', '#dg-r-plan', '#h-share'];
const locks = () => ALL.map(dis);
const press = async (q) => { document.querySelector(q).click(); await tick(); };
const every = (v) => locks().every((x) => x === v);
const boxes = () => [...document.querySelectorAll('#dg-plan-list input')].map((c) => [c.dataset.path, c.checked]);
const exOf = () => { const c = calls.filter((x) => x[0] === 'diagPlan' && x[1] === 'review').pop(); return JSON.stringify(((c || [])[2] || {}).exclude || []); };
(async () => {
  try {
    await tick(50);
    ok('U00', '전제: 처음엔 단추가 모두 풀려 있음', every(false), locks());
    // 지금 검사: 검사 단계·진단서 단계 내내 잠김
    over.scan = () => hold('scan'); over.diagRun = () => hold('run');
    const p1 = scan(); await tick();
    const a1 = locks(); const cancel1 = document.querySelector('#dg-cancel').hidden;
    gate.scan.ok({ ok: true }); await tick();
    const a2 = locks(); await load(); const a2b = locks();
    gate.run.ok({ ok: true }); await p1; await tick();
    ok('U01', '"지금 검사"의 검사 단계와 진단서 단계 모두 단추(공유하기 포함)가 잠기고, 그사이 화면을 다시 그려도 잠긴 채, 끝나면 모두 풀림', !!gate.run && a1.every(Boolean) && a2.every(Boolean) && a2b.every(Boolean) && every(false) && cancel1, { a1, a2, a2b, end: locks() });
    const bad = [];
    for (const [name, f] of [['검사 실패', () => ({ ok: false, error: 'x' })], ['검사 멈춤', () => ({ ok: false, cancelled: true })], ['연결 오류', () => Promise.reject(new Error('끊김'))]]) {
      over.scan = async () => f(); try { await scan(); } catch { /* 아래에서 단추로 본다 */ } await tick(); if (!every(false)) bad.push([name, locks()]); const m = document.querySelector('#s-msg').textContent; if (!/못했습니다|멈췄습니다/.test(m)) bad.push([name, m]); dgBusy(false);
    }
    over.scan = async () => ({ ok: true }); over.diagRun = () => Promise.reject(new Error('끊김')); await scan().catch(() => {}); await tick(); if (!every(false)) bad.push(['진단서 오류', locks()]); dgBusy(false);
    const st = base.state; base.state = () => Promise.reject(new Error('끊김')); await scan().catch(() => {}); base.state = st; await tick(); if (!every(false)) bad.push(['화면 다시 읽기 오류', locks()]); dgBusy(false);
    ok('U02', '검사가 실패·멈춤·연결 오류로 끝나거나 진단서를 못 만들어도 단추가 모두 풀림', !bad.length, bad);
    // claude 안내: 홈에서 미리 묻지 않음
    ok('U03', '홈을 열 때 claude를 미리 찾지 않고(claudeCheck 안 부름) 안내도 없음', !calls.some((c) => c[0] === 'claudeCheck') && !document.querySelector('#dg-claude'), calls.map((c) => c[0]).join(','));
    over.diagPlan = async (k, o) => ({ ...plan(k, o), claude: null, claude_error: '까닭과 고치는 길(엔진이 준 글)', canRun: false });
    await diagPlan('review');
    const t4 = document.querySelector('#dg-plan-t').textContent;
    const y4 = dis('#dg-yes'); over.scan = async () => ({ ok: false, error: 'x' }); await scan(); const y4b = dis('#dg-yes');
    ok('U04', 'claude를 못 찾으면 "계획 보기"를 누를 때 엔진이 준 까닭·고치는 길을 보이고(글은 C61), 실행 단추는 잠기고 검사가 끝나도 풀리지 않음', t4.includes('까닭과 고치는 길(엔진이 준 글)') && y4 && y4b, { t4, y4, y4b });
    delete over.diagPlan; document.querySelector('#dg-no').click();
    // 뺀 문서 유지
    const drop = async () => { await diagPlan('review'); const c = document.querySelectorAll('#dg-plan-list input')[1]; c.checked = false; c.onchange(); await tick(); };
    const kept = [];
    for (const [name, r] of [['시간 지남', { ok: false, expired: true, error: '시간이 지나' }], ['claude 실패', { ok: true, dir: '/d/y', secs: 1, review_error: '로그인' }], ['지난 결과가 있는 실패', { ok: true, dir: '/d/y', secs: 1, review_last_try: { error: '로그인' } }], ['멈추기', { ok: false, cancelled: true }], ['바쁨', { ok: false, busy: true }], ['엔진 오류', { ok: false, error: 'x' }]]) {
      await drop(); const pre = exOf();
      over.diagRun = async () => r; await diagRun('review'); await diagPlan('measure'); document.querySelector('#dg-no').click(); over.diagRun = async () => ({ ok: true, dir: '/d/z', secs: 1 }); await diagPlan('measure'); await diagRun('measure'); await diagRun('base'); document.querySelector('#dg-r-plan').click(); await tick();
      const b = boxes().find((x) => x[0] === '/h/a.md');
      if (pre !== '["/h/a.md"]' || exOf() !== '["/h/a.md"]' || !b || b[1] !== false) kept.push([name, pre, exOf(), b]);
      document.querySelector('#dg-no').click();
    }
    ok('U05', '보내지 않은 채 끝나면(시간 지남·claude 실패·멈추기·바쁨·엔진 오류) 계획을 다시 열어도 사람이 뺀 문서는 빠진 채(실측 계획을 열었다 취소하거나, 실측·진단서 만들기를 마쳐도)', !kept.length, kept);
    await drop(); document.querySelector('#dg-no').click(); await diagPlan('review'); const c6 = exOf();
    await drop(); over.diagRun = async () => ({ ok: true, dir: '/d/y', secs: 1 }); await diagRun('review'); await diagPlan('review'); const s6 = exOf();
    ok('U06', '취소하거나 내용 분석을 다 받아도 뺀 문서는 다음 계획에서 빠진 채이고 이 PC에 남음(모르고 보내지 않게)', c6 === '["/h/a.md"]' && s6 === c6 && localStorage.getItem('planExclude') === c6, { c6, s6 });
    // 계획을 연 채 검사를 시작하면 계획을 닫고 동의도 지움(검사 중 체크를 바꿔 잠금이 풀리거나, 화면과 다른 동의로 보내지 않게)
    await drop(); over.scan = () => hold('scan'); calls.length = 0; const p9 = scan(); await tick();
    const h9 = document.querySelector('#dg-plan').hidden, clr9 = calls.some((c) => c[0] === 'diagPlanClear'), l9 = locks();
    gate.scan.ok({ ok: false, busy: true }); await p9; await tick();
    const m9 = document.querySelector('#s-msg').textContent; await diagPlan('review'); const e9 = exOf(); document.querySelector('#dg-no').click();
    ok('U09', '계획을 연 채 "지금 검사"를 누르면 계획이 닫히고 동의도 지워지며(뺀 문서는 유지) 잠금이 유지됨, 다른 작업이 도는 중이면 "undefined"가 아니라 끝난 뒤 다시 누르라고 함', h9 && clr9 && l9.every(Boolean) && m9.includes('끝난 뒤') && !m9.includes('undefined') && e9 === '["/h/a.md"]', { h9, clr9, l9, m9, e9 });
    const rv = planRows('review', plan('review')).replace(/<[^>]+>/g, ' ');
    ok('U07', '내용 분석 사용량은 "약 … (어림 — 기본으로 읽는 양 + 보내는 글 + 답, 실제로 잰 값 아님)", "최대"라고 하지 않음', rv.includes('약 3만 토큰') && rv.includes('기본으로 읽는 양') && rv.includes('실제로 잰 값 아님') && !rv.includes('최대'), rv);
    shareShow({ ok: true, file: 'f', projects: { n: 5, examples: ['a'] }, hidden: { hooks: 4 } });
    const sheet = document.querySelector('#share-sheet').textContent;
    ok('U08', '공유하기: 가린 것에 훅 명령 원문, 포함 항목에 프로젝트·폴더 이름, 프로젝트 이름 가리기 체크는 없음(0.8.0에서 뺌 — 사람 결정 2026-12-24)', sheet.includes('훅 명령 원문') && /포함 항목[\s\S]*프로젝트·폴더 이름/.test(sheet) && !document.querySelector('#share-hide') && !sheet.includes('이름도 가리기'), sheet);
    // Esc는 맨 위에 보이는 것만 닫음: 공유하기 시트를 닫을 때 뒤의 계획·뺀 문서는 그대로
    const esc = () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    const st10 = () => [document.querySelector('#dg-plan').hidden, document.querySelector('#share-sheet').hidden, planExclude.length, calls.some((c) => c[0] === 'diagPlanClear')];
    go('home'); await drop(); calls.length = 0;
    document.querySelector('#share-sheet').hidden = false; const p10 = st10(); esc(); const a10 = st10();
    esc(); const b10 = st10();
    ok('U10', '계획을 연 채 Esc: 공유하기 시트가 떠 있으면 시트만 닫히고(뒤의 계획·뺀 문서·동의는 그대로), 한 번 더 누르면 계획이 닫힘(그때 동의를 지우고, 뺀 문서는 남김)', JSON.stringify([p10, a10, b10]) === JSON.stringify([[false, false, 1, false], [false, true, 1, false], [true, true, 1, true]]), [p10, a10, b10]);
    // ---- 실사용 후기 1회차(0.8.1)
    const R = (id, g, kind = 'missing') => ({ id, g, kind, k: 'f' + id, title: '제목' + id, name: 'p / x', where_short: 'p · x', todo_line: '', guide_html: `<h1>안내${id}</h1>`, guide_page: '' });
    const P = (rows, o = {}) => ({ format: 1, version: '0.8.1', now: '2026-12-24T23:05', ntr: 5, days: 16, rows, plugins: [], unread: [], targets: [], ...o });
    const D = (sm) => ({ at: '2026-12-24T00:00:00Z', dir: '/d/x', sessions: 3, days: 30, summary: { one: '결론 글', badge: '크게 정리할 플러그인 없음', todo: [], eff: [], days: 16, ...sm } });
    const show = async (plan, sm, o = {}) => { base.state = async () => ({ python: '/p', version: '0.8.1', plan, lastDir: '/r', diag: { ...D(sm), plan_now: plan && plan.now }, reports: [], config: {}, ignore: { ids: [], items: [] }, ...o }); current = null; await load(); setFilter('all'); };
    const tx = (q) => document.querySelector(q).textContent; const vis = (q) => !document.querySelector(q).hidden;
    await show(P([R(1, 0)]), {});
    ok('U11', '조치 필요가 있으면 홈의 결론이 하나(빨강)뿐이고 "개선 항목이 없습니다·모두 괜찮습니다"라는 말이 어디에도 없음', tx('#h-title') === '개선 항목 1건, 급합니다' && document.querySelectorAll('#home .v').length === 1 && !/개선 항목이 없|모두 괜찮/.test(tx('#home')), tx('#home').slice(0, 300));
    document.querySelector('#dg-todo button').click();
    ok('U12', '할 일의 "해결 방법"을 누르면 그 항목의 해결 방법이 바로 열림', document.querySelector('#result').classList.contains('on') && current === 1 && /안내1/.test(tx('#detail')), [current, tx('#detail')]);
    await show(P([], { unread: ['~/q/.claude/settings.json'] }), {});
    ok('U13', '읽지 못한 설정 파일이 있으면 초록이 아니고 파일 이름이 홈에 보임', !document.querySelector('#h-title').className.includes('good') && tx('#dg-todo').includes('~/q/.claude/settings.json'), tx('#home').slice(0, 300));
    await show(P([]), {});
    ok('U14', '0건: 목록 화면이 "모두 괜찮습니다 · 이대로 쓰시면 됩니다"부터 말하고, 지시서 단추는 잠기고, 홈에는 할 일 대신 확인한 것(✓)', /모두 괜찮습니다/.test(tx('#r-top')) && /이대로 쓰시면/.test(tx('#r-top')) && dis('#ai-btn') && /없습니다/.test(tx('#ai-btn')) && /모두 괜찮습니다/.test(tx('#h-title')) && !document.querySelector('#dg-todo li') && document.querySelectorAll('#h-checks li').length >= 3, tx('#result').slice(0, 300));
    await show(P([R(1, 3)]), {});
    const a15 = dis('#ai-btn'); setFilter('gray'); const b15 = dis('#ai-btn');
    ok('U15', '참고만 있으면 전체 탭에서는 지시서 단추가 잠기고(담을 것이 없음) 참고 탭에서는 풀림', a15 && !b15, [a15, b15]);
    await show(P([]), {}, { change: { text: 'mega 끔 · 개선 항목 3건 → 0건', better: true, from: '2026-12-23T10:00' }, reports: [{ now: '2026-12-23T10:00', red: 3, yellow: 0, gray: 0, change: null }, { now: '2026-12-24T23:05', red: 0, yellow: 0, gray: 0, change: { text: 'mega 끔 · 개선 항목 3건 → 0건' } }] });
    ok('U16', '전후 한 줄이 홈·개선 항목·지난 검사 세 곳에 같은 말로, 첫 검사는 "첫 검사"', ['#h-change', '#r-top', '#hist'].every((q) => tx(q).includes('mega 끔 · 개선 항목 3건 → 0건')) && tx('#hist').includes('첫 검사') && /최근 16일 · 세션 3개/.test(tx('#h-sub')), [tx('#h-change'), tx('#hist'), tx('#h-sub')]);
    // 검사 끝: 화면을 끌고 가지 않음 · 끝난 글 · 단계 · 멈추기
    await show(P([R(1, 0)]), {});
    go('result'); showDetail(1); const old17 = tx('#detail');
    base.state = async () => ({ python: '/p', version: '0.8.1', plan: P([{ ...R(1, 0), guide_html: '<h1>새 안내</h1>' }]), lastDir: '/r', diag: { ...D({}), plan_now: P([]).now }, reports: [], config: {}, ignore: { ids: [], items: [] } });
    ok('U17', '전제: 옛 해결 방법이 열려 있음', old17.includes('안내1'), old17);
    over.scan = () => hold('scan'); over.diagRun = async () => ({ ok: true });
    const p18 = scan(); await tick(); const c18 = dis('#cancel-btn'); go('settings'); gate.scan.ok({ ok: true }); await p18; await tick();
    ok('U18', '검사 중 다른 화면으로 가면 끝나도 그 화면에 있고 알림만 뜸, 검사 화면은 "검사를 마쳤습니다"와 결과 보기, 멈추기는 도는 동안만 눌림', document.querySelector('#settings').classList.contains('on') && vis('#note2') && /검사를 마쳤습니다/.test(tx('#s-msg')) && vis('#s-done') && !c18 && dis('#cancel-btn'), [tx('#s-msg'), c18, dis('#cancel-btn')]);
    document.querySelector('#note2').click();
    ok('U19', '알림을 누르면 홈(결론)으로, 열려 있던 해결 방법은 새 결과로 다시 그려짐', document.querySelector('#home').classList.contains('on') && tx('#detail').includes('새 안내') && !vis('#note2'), tx('#detail'));
    progress({ stage: 'done' }); const t20 = [...document.querySelectorAll('#scan tr[data-st]')].map((x) => x.lastElementChild.textContent);
    ok('U20', '검사가 끝났다는 소식이 오면 앞 네 단계는 "끝남"(대기로 돌아가지 않음)', t20.slice(0, 4).every((x) => x.includes('끝남')), t20);
    // 앱 시험(0.8.1)에서 나온 것
    base.state = async () => ({ python: '/p', version: '0.8.1', plan: P([R(1, 0)]), lastDir: '/r', diag: { ...D({}), plan_now: P([]).now }, reports: [], config: {}, ignore: { ids: [], items: [] } });
    await load(); const a21 = dis('#cancel-btn'); dgBusy(true, '만드는 중'); const b21 = dis('#cancel-btn'); dgBusy(false); const c21 = dis('#cancel-btn');
    ok('U21', '검사 화면의 멈추기는 진단서만 만드는 중에도 눌리고, 아무것도 안 돌 때만 잠김', a21 && !b21 && c21, [a21, b21, c21]);
    await show({ ...P([R(1, 0)]), format: undefined }, {});
    ok('U22', '예전 버전 결과면 홈 결론이 빈칸이 아니라 "다시 검사가 필요합니다"', /다시 검사가 필요/.test(tx('#h-title')) && tx('#h-text').length > 0 && !document.querySelector('#dg-todo li'), [tx('#h-title'), tx('#h-text')]);
    // 실사용 후기 2회차(0.8.2)
    await show(P([R(1, 1)]), {}); const c23 = document.querySelector('#h-title').className, z23 = document.querySelector('#nav-n').className;
    await show(P([R(1, 0)]), {});
    ok('U23', '확인 권장만이면 결론과 메뉴 건수가 빨강이 아니고, 조치 필요가 있으면 둘 다 빨강', / mid$/.test(c23) && / bad$/.test(document.querySelector('#h-title').className) && z23 === 'c' && document.querySelector('#nav-n').className === 'c hot', [c23, z23]);
    await show(P([R(1, 1), { ...R(2, 1), kind: 'plugin' }]), { badge: '정리 권장', todo: ['a 끄기'] });
    ok('U24', '개선 항목 수가 메뉴·결론·탭에서 같음', tx('#nav-n') === '2' && /개선 항목 2건/.test(tx('#h-title')) && tx('.tabs [data-f=all]') === '전체 2' && tx('.tabs [data-f=yellow]') === '확인 권장 2' && tx('.tabs [data-f=red]') === '조치 필요 0', [tx('#nav-n'), tx('#h-title'), tx('.tabs')]);
    let opened = ''; over.openPath = async (p) => { opened = p; return { ok: true }; };
    await show({ ...P([]), unread: ['~/p/.claude/settings.json'], unread_why: { '~/p/.claude/settings.json': '3번째 줄 근처가 깨짐' } }, {});
    const o25 = document.querySelector('#dg-todo [data-open]'); if (o25) { o25.click(); await tick(); }
    ok('U25', '깨진 설정 파일은 어디가 깨졌는지 보이고 "파일 열기"로 그 파일을 엶', /3번째 줄/.test(tx('#dg-todo')) && opened === '~/p/.claude/settings.json', [tx('#dg-todo'), opened]);
    await show(P([R(1, 0)]), {}); document.querySelector('#dg-msg').textContent = '멈췄습니다.';
    over.scan = async () => ({ ok: true }); over.diagRun = async () => ({ ok: true }); await scan();
    ok('U26', '다시 검사가 끝나면 지난번 "멈췄습니다"가 남지 않음', !/멈췄/.test(tx('#dg-msg')), tx('#dg-msg'));
    over.diagRun = async () => ({ ok: false, cancelled: true }); await scan();
    const s27 = tx('#s-msg'), h27 = tx('#dg-msg'); over.scan = async () => ({ ok: false, cancelled: true }); await scan();
    ok('U27', '멈춘 뒤 홈과 검사 화면이 같은 말을 함(진단서만 멈춤 · 검사를 멈춤)', h27.length > 5 && s27.includes(h27) && !/못했습니다/.test(s27) && tx('#s-msg') === tx('#dg-msg') && /멈췄습니다/.test(tx('#dg-msg')), [s27, h27, tx('#s-msg'), tx('#dg-msg')]);
    planExclude = [];
    const plan28 = (ex) => ({ ok: true, text: 't', claude: '/c', canRun: true, docs: 3, doc_list: ['/b', '/a', '/c'].filter((x) => !ex.includes(x)).map((x) => ({ path: x, label: x, chars: 5 })), excluded: ex.map((x) => ({ path: x, label: x })) });
    over.diagPlan = async (k, o) => plan28((o && o.exclude) || []); await diagPlan('review', '보낼 내용이 바뀌어 보내지 않았습니다.');
    const ord = () => [...document.querySelectorAll('#dg-plan-list input')].map((x) => x.dataset.path).join(); const o28 = ord(), n28 = vis('#dg-plan-note') && tx('#dg-plan-note');
    const b28 = document.querySelector('#dg-plan-list input'); b28.checked = false; b28.onchange(); await tick(); await tick();
    ok('U28', '새 계획이 뜬 까닭은 계획 창 안에 보이고, 체크를 꺼도 문서 줄 순서가 그대로', /바뀌어/.test(n28 || '') && document.querySelector('#dg-plan').contains(document.querySelector('#dg-plan-note')) && o28 === '/a,/b,/c' && ord() === o28 && !document.querySelector('#dg-plan-list input').checked, [n28, o28, ord()]);
    document.querySelector('#dg-no').click(); go('scan'); dgBusy(true, 'x'); const l29 = vis('#s-lock'); dgBusy(false);
    ok('U29', '진단서·내용 분석이 도는 동안 검사 화면에 버튼이 잠긴 까닭이 보이고 끝나면 사라짐', l29 && !vis('#s-lock'), l29);
    let cp = ''; over.copy = async (t) => { cp = t; return true; };
    await show(P([]), { eff: [{ k: '끈 효과', v: 'mega를 꺼서: −41%', src: '실측' }] }, { change: { text: 'mega 끔', better: true, from: '2026-12-23T10:00' } }); const b30 = vis('#rep-box'); document.querySelector('#h-rep').click(); const a30 = vis('#rep-box'); await document.querySelector('#h-line').onclick();
    ok('U30', '공유를 누르면 두 가지가 나오고, 보고용 글에 결론·지난 검사와 견준 말·효과, 개선 항목이 없으면 홈에 다시 열 때', !b30 && a30 && /모두 괜찮습니다|개선 항목이 없습니다/.test(cp) && /mega 끔/.test(cp) && /−41%\(실측\)/.test(cp) && /복사했습니다/.test(tx('#h-line')) && /다음에 열 때|일 전입니다/.test(tx('#h-next')), [cp, tx('#h-next')]);
    // ---- 실사용 후기 3회차(0.8.3)
    const PL = R(7, 1); PL.kind = 'plugin';
    await show(P([R(1, 0), PL]), { one: '옛 결론', todo: ['옛 할 일'], eff: [{ k: '사용량', v: '옛 효과', src: '계산' }] }, { diag: { ...D({ one: '옛 결론', todo: ['옛 할 일'], eff: [{ k: '사용량', v: '옛 효과', src: '계산' }] }), plan_now: '2020-01-01T00:00' } });
    ok('U31', '검사보다 오래된 진단서: 홈에서 옛 결론·할 일·효과를 숨기고 오래됐다고 밝히며 다시 만들기를 권함, 결과 화면 맨 위에도 적고 플러그인 묶음의 "진단서 개선안 보기"는 없음', !/옛 할 일|옛 결론|옛 효과/.test(tx('#home')) && vis('#dg-old') && vis('#dg-remake') && /진단서 다시 만들기/.test(tx('#dg-old')) && /설정 검사만으로/.test(tx('#h-sub')) && /옛 진단서 열기/.test(tx('#dg-open')) && /진단서/.test(tx('#r-top')) && /다시 만들/.test(tx('#r-top')) && !document.querySelector('.dgopen'), [tx('#dg-old'), tx('#r-top')]);
    await show(P([R(1, 0), PL]), { one: '새 결론' });
    ok('U32', '같은 검사로 만든 진단서면 알림이 없고 진단서의 결론과 묶음이 보임', document.querySelector('#dg-old').hidden && /새 결론/.test(tx('#dg-one')) && !!document.querySelector('.dgopen') && !/다시 만들려면/.test(tx('#r-top')), tx('#r-top'));
    over.diagPlan = async () => ({ ok: true, kind: 'measure', text: 'x', claude: '/c', canRun: false, empty: true, runs: 0, target_names: [] });
    await diagPlan('measure', '');
    const e1 = [document.querySelector('#dg-yes').hidden, tx('#dg-no'), tx('#dg-plan-t')];
    delete over.diagPlan; await diagPlan('measure', '');
    ok('U33', '잴 것이 없으면 실행 단추 없이 닫기만 있고 끄기 전에 재라고 알림, 잴 것이 있으면 실행 단추가 다시 보임', e1[0] && e1[1] === '닫기' && /끄기 전에/.test(e1[2]) && !document.querySelector('#dg-yes').hidden && tx('#dg-no') === '취소', e1);
    over.diagShare = async () => ({ ok: true, file: 's.html', hidden: {}, at: '2026-12-20T00:00:00Z', stale: true });
    await openShare(); const s1 = tx('#share-at');
    over.diagShare = async () => ({ ok: true, file: 's.html', hidden: {}, at: '2026-12-20T00:00:00Z', stale: false });
    await openShare();
    ok('U34', '공유하기 창에 만든 때가 있고, 오래된 진단서면 다시 만들라고 알림', /만든 때/.test(s1) && /오래된/.test(s1) && /만든 때/.test(tx('#share-at')) && !/오래된/.test(tx('#share-at')), s1);
    // ---- 0.9.0(새 홈)
    await show(null, {}, { diag: null });
    ok('U35', '처음: 할 일은 "지금 검사" 하나, 세 걸음 안내, 진단서·보고 단추와 숫자·메뉴 건수는 없음', /지켜지게 합니다/.test(tx('#h-hi-t')) && /밖으로 보내지 않습니다/.test(tx('#h-steps')) && /동의할 때만/.test(tx('#h-steps')) && /바꾸지 않습니다/.test(tx('#h-steps')) && !vis('#h-kp') && document.querySelectorAll('#h-steps li').length === 3 && vis('#h-hi') && vis('#h-steps') && !vis('#h-now') && !vis('#h-ck') && tx('#scan-btn') === '지금 검사' && !vis('#dg-open') && !vis('#h-rep') && !vis('#h-nums') && !vis('#nav-n') && !vis('#nav-ig'), tx('#home').slice(0, 200));
    await show(P([R(1, 0), R(2, 0), R(3, 2), R(4, 2), R(5, 3)]), { start: 20000, start_word: '가벼움', blocks: 64 });
    const li36 = [...document.querySelectorAll('#dg-todo li')], more36 = tx('#h-rest');
    ok('U36', '할 일은 셋까지, 첫째 단추만 파랑, 나머지는 "나머지 1건 보기"(결론의 건수와 맞음), 숫자 셋, 다시 검사', li36.length === 3 && document.querySelectorAll('#dg-todo .btn:not(.g)').length === 1 && /나머지 1건 보기/.test(more36) && /개선 항목 4건, 그중 2건/.test(tx('#h-title')) && /2\.0만/.test(tx('#h-nums')) && /64번/.test(tx('#h-nums')) && /0개/.test(tx('#h-nums')) && tx('#scan-btn') === '다시 검사' && !vis('#h-hi') && !vis('#h-checks'), [li36.length, more36, tx('#h-nums')]);
    document.querySelector('#h-rest button').click();
    ok('U37', '"나머지 보기"는 목록으로', document.querySelector('#result').classList.contains('on') && filter === 'all', filter);
    go('home'); const w38 = document.querySelector('#h-nums .w'); w38.click(); const t38 = tx('#tip'), v38 = vis('#tip'), x38 = w38.getAttribute('aria-expanded');
    document.querySelector('#share-sheet').hidden = false; document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    ok('U38', '점선 낱말은 단추(키보드로도 눌림)이고 누르면 풀이가 그 자리에, Esc는 풀이만 닫음', w38.tagName === 'BUTTON' && v38 && x38 === 'true' && t38.length > 10 && !vis('#tip') && !document.querySelector('#share-sheet').hidden, [t38, v38]);
    document.querySelector('#share-sheet').hidden = true;
    go('result'); showDetail(1); const d38 = document.querySelector('#detail'); d38.innerHTML = '<p>훅이 훅을 부릅니다 <code>훅</code></p>'; markWords(d38);
    ok('U39', '해결 방법 글에도 낱말마다 처음 한 번만 풀이가 붙고 명령·코드 안은 건드리지 않음', d38.querySelectorAll('.w').length === 1 && !d38.querySelector('code .w') && d38.textContent === '훅이 훅을 부릅니다 훅', d38.innerHTML);
    go('home'); const b45 = [...document.querySelectorAll('#dg-todo button[data-id]')].map((b) => b.dataset.id), got45 = b45.map((id) => { go('home'); document.querySelector(`#dg-todo button[data-id="${id}"]`).click(); return String(current); });
    ok('U45', '할 일마다 "해결 방법"은 바로 그 항목을 엶(셋 모두)', b45.length === 3 && new Set(b45).size === 3 && JSON.stringify(b45) === JSON.stringify(got45), [b45, got45]);
    go('result'); setFilter('all'); current = null; renderRows(); const w44 = document.querySelector('#rows .item .w'); w44.click();
    ok('U44', '목록 줄의 둘째 줄을 눌러도 그 항목이 열리고(풀이가 뜨지 않음), 점선이 붙지 않음, 숫자 칸은 "켜 둔 훅"이 막은 횟수', !!current && !vis('#tip') && getComputedStyle(w44).borderBottomStyle !== 'dotted' && /켜 둔 훅이 막은/.test(tx('#h-nums')), [current, tx('#tip'), getComputedStyle(w44).borderBottomStyle]);
    go('home'); const s40 = vis('.side a[data-s=scan]'); over.scan = () => hold('scan'); over.diagRun = async () => ({ ok: true }); const p40 = scan(); await tick(); const m40 = vis('.side a[data-s=scan]'); gate.scan.ok({ ok: true }); await p40; await tick();
    ok('U40', '메뉴 "검사 중"은 검사하는 동안에만 보이고, 끝나면 홈(결론)으로 옴', !s40 && m40 && !vis('.side a[data-s=scan]') && document.querySelector('#home').classList.contains('on'), [s40, m40]);
    await show(P([R(1, 0), R(2, 1)], { ignored_ids: [9], ignored: 1 }), {}, { ignore: { ids: [1, 9], items: [{ id: 1 }, { id: 9 }] } });
    ok('U41', '숨김 항목: 메뉴에 건수(보임), 탭 아래에 "2건은 빼고 셌습니다", 결론의 건수에서도 빠짐', vis('#nav-ig') && vis('#nav-n') && tx('#nav-ig') === '2' && /숨김 항목 2건은 빼고/.test(tx('#r-ign')) && vis('#r-ign') && /개선 항목 1건/.test(tx('#h-title')) && tx('#nav-n') === '1', [tx('#nav-ig'), tx('#r-ign'), tx('#h-title')]);
    await show(P([R(1, 0), R(2, 1)], { ignored_ids: [9, 8], ignored: 2 }), {}, { ignore: { ids: [9, 8], items: [{ id: 9, name: '가', todo: 'p' }, { id: 8, name: '나', todo: 'q', by: 'ai', why: '지난 <b>기록</b>' }] } }); go('ignore'); renderIgnore();
    ok('U110', 'AI가 그대로 두기로 한 것은 개선 항목 화면과 숨김 항목에서 사람이 숨긴 것과 구별되고, 이유는 글자 그대로', /2건은 빼고 셌습니다\(AI가 확인하고 그대로 두기로 한 1건 포함\)/.test(tx('#r-ign')) && /AI가 확인하고 그대로 둠: 지난 <b>기록<\/b>/.test(tx('#ign')) && !document.querySelector('#ign b') && (tx('#ign').match(/AI가 확인하고/g) || []).length === 1, [tx('#r-ign'), tx('#ign')]);
    showAiHelp({ path: '/d/r.md', count: 3, scope: 'act' });
    ok('U111', '지시서를 만든 뒤 화면: 한 번에 묻고 "추천대로"면 끝까지 한다고 알리고, 붙여 넣기이 지시서의 제목과 맞음', /한 번에/.test(tx('#detail')) && /추천대로/.test(tx('#detail')) && /이 지시서를 받은 AI에게/.test(document.querySelector('#detail .gcopy.p').dataset.copy) && !/하나씩/.test(document.querySelector('#detail .gcopy.p').dataset.copy), tx('#detail').slice(0, 300));
    go('home');
    await show(P([]), { todo: ['실리지만 안 부른 것 2개 정리(선택) — 이름은 진단서에'] }); let da = ''; over.diagOpen = async (a) => { da = a; return true; };
    document.querySelector('#dg-todo button').click();
    ok('U42', '진단서의 선택 할 일은 단추로 진단서의 그 자리를 열고, 확인한 것도 함께 보임', da === 'concl' && vis('#h-checks'), da);
    await show(P([R(1, 1)], { unread: ['~/a', '~/b', '~/c', '~/d'] }), {}); const n43 = document.querySelectorAll('#dg-todo li').length; const b43 = document.querySelector('#h-rest [data-all]'); if (b43) b43.click();
    ok('U43', '목록에 없는 할 일(읽지 못한 파일 등)이 셋을 넘으면 그 자리에서 펼쳐 모두 볼 수 있음', n43 === 3 && document.querySelectorAll('#dg-todo li').length === 5, [n43, tx('#h-rest')]);
    {   // 다시 말한 것(0.10.0)
    const said = (t, n) => ({ id: 'a' + n, at: `2026-12-0${n}T01:00:00+00:00`, project: 'shop', text: t });
    const RV = { at: null, asks: 40, new: 40, hints: [said('왜 영어로 답해? <b>굵게</b>', 1), said('또 영어로 답하는데?', 2), said('무슨 말이야?', 3), said('아니 다시', 4)], groups: [] };
    const G1 = { key: 'k1', title: '영어로 답함', rule: '사람에게 보이는 답은 한국어로 쓴다', scope: 'account', hidden: false, n: 3, said: [said('왜 영어로 답해?', 1), said('또 영어로', 2), said('계속 영어네', 3)], added: null, file: null, after: 0, checked: 0 };
    const G2 = { ...G1, key: 'k2', title: '확인을 빠뜨림', rule: 'PR을 올리면 병합되는지 확인한다', n: 2, scope: 'project' };
    const RPLAN = { ok: true, canRun: true, claude: '/c/claude', n: 40, later: 0, chars: 5000, est_tokens: 28000, text: '보낼 글 <그대로>', projects: [{ name: 'shop', n: 30 }, { name: 'secret', n: 10 }] };
    let rv = null; const rops = () => calls.filter((c) => c[0] === 'repeats').map((c) => c.slice(1));
    const $t = (q) => document.querySelector(q).textContent;
    const vis = (q) => { const e = document.querySelector(q); return !!e && e.checkVisibility(); };
    over.repeatsView = async () => rv;
    await load(); go('repeats');
    ok('U47', '다시 말한 것: 모은 적이 없으면 "지금 검사"를 하라고 하고 보낼 단추·홈 줄·메뉴 수가 없음', /지금 검사/.test($t('#rp-top')) && !vis('#rp-plan') && !task('repeats') && !task('hints') && document.querySelector('#nav-rp').hidden, $t('#rp-top'));
    rv = RV; await load(); go('repeats');
    ok('U48', '묶기 전: "어림"이라 밝히고 후보를 보이며(셋 뒤는 접음), 친 말 속 태그는 글자로 보임', /4개/.test($t('#rp-top')) && /어림/.test($t('#rp-top')) && document.querySelectorAll('#rp-top > blockquote').length === 3 && !document.querySelector('#rp-top blockquote b') && $t('#rp-top').includes('<b>굵게</b>') && vis('#rp-plan'), $t('#rp-top'));
    go('home');
    ok('U49', '홈의 할 일에 들고 누르면 그 화면으로', /4개 있습니다\(어림\)/.test((task('hints') || {}).why) && (task('hints').act[1](), document.querySelector('#repeats').classList.contains('on')), task('hints'));
    calls.length = 0; over.repeats = async (op) => (op === 'plan' ? RPLAN : { ok: true, view: rv });
    document.querySelector('#rp-plan').click(); await tick();
    const sh = $t('#rp-sheet');
    ok('U50', '보내기 전 창: 몇 개를 보내는지·안 보내는 것·사용량·보낼 글 그대로가 보이고, 아직 보내지 않음', vis('#rp-sheet') && /40개/.test(sh) && /안 보내는 것/.test(sh) && /약 3만 토큰/.test(sh) && $t('#rp-text') === '보낼 글 <그대로>' && rops().every((c) => c[0] === 'plan') && !dis('#rp-yes'), { sh, r: rops() });
    document.querySelector('#rp-projects input[data-p=secret]').click(); await tick();
    ok('U51', '프로젝트 체크를 끄면 뺀 채로 계획을 다시 세우고 체크도 꺼진 채', JSON.stringify(rops().pop()) === '["plan",{"exclude":["secret"],"rules":true}]' && !document.querySelector('#rp-projects input[data-p=secret]').checked && vis('#rp-sheet'), rops());
    calls.length = 0; document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })); await tick();
    ok('U52', 'Esc는 닫고 동의를 지우며 보내지 않음', !vis('#rp-sheet') && calls.some((c) => c[0] === 'diagPlanClear') && !rops().length && dis('#rp-yes'), calls);
    over.repeats = async (op) => (op === 'plan' ? { ...RPLAN, canRun: false, claude: null, claude_error: 'claude 명령을 찾지 못했습니다.' } : { ok: true, view: rv });
    document.querySelector('#rp-plan').click(); await tick();
    ok('U53', 'claude가 없으면 까닭을 말하고 보내기를 잠금', /찾지 못했습니다/.test($t('#rp-note')) && dis('#rp-yes')); document.querySelector('#rp-no').click();
    over.repeats = (op) => (op === 'plan' ? Promise.resolve(RPLAN) : hold('rp'));
    document.querySelector('#rp-plan').click(); await tick(); calls.length = 0; document.querySelector('#rp-yes').click(); await tick();
    const mid = [every(true), vis('#rp-cancel'), dis('#rp-plan')];
    gate.rp.ok({ ok: true, view: { ...RV, at: '2026-12-05T00:00:00+00:00', new: 0, hints: [], groups: [G1, G2] } }); await tick();
    const cards = [...document.querySelectorAll('.rp')];
    ok('U54', '동의하면 한 번 보내고, 도는 동안 다른 단추를 잠그고 멈추기를 보이며, 끝나면 묶음마다 횟수·친 말·규칙이 보임', mid.every(Boolean) && rops().length === 1 && rops()[0][0] === 'run' && cards.length === 2 && /3번/.test(cards[0].textContent) && cards[0].querySelector('.rule').textContent === G1.rule && /규칙 파일에서 찾지 못했습니다/.test(cards[0].textContent) && /비슷한 규칙이 이미 있는지는 앱이 알지 못해/.test(cards[0].textContent) && every(false) && !vis('#rp-cancel') && $t('#nav-rp') === '2', { mid, r: rops(), n: cards.length });
    calls.length = 0; over.copy = async () => true; rpPick = { k2: false }; renderRepeats(); await press('#rp-put'); document.querySelector('#cl-copy').click(); clClose(); [...document.querySelectorAll('.rp')][1].querySelector('[data-op=rule]').click(); await tick();
    const cp = calls.filter((c) => c[0] === 'copy').map((c) => c[1]);
    ok('U55', '복사: 맡길 말에는 넣을 파일·"바꾸기 전에 보여 줘"·규칙이 들고, 규칙만 복사는 그 한 줄', cp.length === 2 && cp[0].includes('~/.claude/CLAUDE.md') && cp[0].includes('바꾸기 전에') && cp[0].includes(G1.rule) && cp[1] === `- ${G2.rule}`, cp);
    const st = async (x) => { rv = { ...RV, at: '2026-12-05T00:00:00+00:00', groups: [{ ...G1, added: '2026-12-06T00:00:00+00:00', file: '/h/CLAUDE.md', ...x }] }; await load(); return [$t('#rp-list .rp .st'), document.querySelector('#nav-rp').hidden, !!document.querySelector('#rp-list .rp [data-op=ask]'), $t('#rp-list h3 .muted')]; };
    const s1 = await st({}), s2 = await st({ checked: 12 }), s3 = await st({ checked: 12, after: 2 });
    ok('U56', '규칙을 넣은 뒤: 확인 전에는 지켜진다고 하지 않고, 확인한 수와 함께 말하며, 또 말했으면 할 일로 남음', /확인 전/.test(s1[0]) && !/나오지 않았/.test(s1[0]) && /12개에서는 다시 나오지 않았/.test(s2[0]) && s2[1] && !s2[2] && s1[3] === '3번' && s3[2] && /2번 다시 말했습니다/.test(s3[0]) && !s3[1], { s1, s2, s3 });
    over.repeats = async () => ({ ok: false, planChanged: true, error: 'x' });
    await rpRun(); const noPlan = !vis('#rp-sheet');
    over.repeats = async (op) => (op === 'plan' ? RPLAN : { ok: false, planChanged: true });
    await rpRun();
    ok('U57', '보내려는 사이 말이 바뀌면 까닭과 함께 새 계획을 보임(저절로 보내지 않음)', noPlan && vis('#rp-sheet') && /보내지 않았습니다/.test($t('#rp-note')), $t('#rp-note'));
    document.querySelector('#rp-no').click();
    rv = { ...RV, at: '2026-12-05T00:00:00+00:00', new: 0, hints: [], groups: [{ ...G1, hidden: true }] }; await load(); go('repeats');
    ok('U58', '숨긴 묶음은 목록·메뉴 수·홈에서 빠지고 "숨긴 것"에서 되돌림', !document.querySelector('.rp') && document.querySelector('#nav-rp').hidden && !task('repeats') && !task('hints') && !document.querySelector('#rp-hidden').hidden && !!document.querySelector('#rp-hidden-list button'));
    // 규칙이 있는데 또 말한 것(0.16.0)
    const LK = { file: '/h/w/shop/CLAUDE.md', line: 2, text: '문서는 <b>결론부터</b> 쓴다', project: 'shop', gone: false };
    const GL = { ...G1, title: '결론부터', rule: '첫 줄에 결론 한 문장을 쓴다', like: LK, compared: true, unliked: false };
    rv = { ...RV, at: '2026-12-05T00:00:00+00:00', new: 1, hints: [], groups: [GL, { ...G2, like: null, compared: true, unliked: false }] }; await load(); go('repeats');
    rpPick = {}; renderRepeats(); const lc = [...document.querySelectorAll('#rp-list .rp')], t111 = lc[0].textContent;
    ok('U112', '비슷한 규칙이 있으면 어디 몇째 줄인지·지금 글·바꿀 글을 보이고(태그는 글자로), 찾지 못했으면 견준 결과라고 말함', /비슷한 규칙이 이미 있습니다/.test(t111) && /shop · CLAUDE\.md 2번째 줄/.test(t111) && t111.includes('<b>결론부터</b>') && !lc[0].querySelector('.like b b') && lc[0].querySelector('.rule').textContent === GL.rule && !lc[0].querySelector('[data-pick]').checked && lc[1].querySelector('[data-pick]').checked && /다른 규칙으로 표시/.test(t111) && /비슷한 규칙을 찾지 못했습니다/.test(lc[1].textContent) && !/알지 못해/.test(lc[1].textContent), [t111, lc[1].textContent]);
    calls.length = 0; over.copy = async () => true; over.openPath = async () => ({ ok: true }); rpPick = { k1: true, k2: false }; renderRepeats(); const p113 = $t('#rp-put'); await press('#rp-put'); document.querySelector('#cl-copy').click(); clClose(); document.querySelector('#rp-list [data-op=file]').click(); await tick();
    const a113 = (calls.find((c) => c[0] === 'copy') || [])[1] || '';
    ok('U113', '바꿔 달라는 말: 새로 넣지 말고 그 파일 그 줄을, 지금 글과 바꿀 글을 적고 먼저 보여 달라고 함. 파일 열기는 그 규칙의 파일', a113.includes('/h/w/shop/CLAUDE.md') && a113.includes('2번째 줄') && a113.includes(LK.text) && a113.includes(GL.rule) && /새로 넣지 말고/.test(a113) && /먼저 보여/.test(a113) && p113 === 'Claude Code로 바꾸기' && (calls.find((c) => c[0] === 'openPath') || [])[1] === LK.file, a113);
    calls.length = 0; over.repeats = async (op) => ({ ok: true, view: { ...rv, groups: [{ ...GL, like: op === 'unlike' ? null : LK, unliked: op === 'unlike' }] } }); document.querySelector('#rp-list [data-op=unlike]').click(); await tick();
    const u114 = $t('#rp-list .rp'), k114 = rops(); document.querySelector('#rp-list [data-op=like]').click(); await tick();
    ok('U114', '"이 규칙이 아님"을 누르면 그 규칙을 떼고, 되돌릴 수 있음', JSON.stringify(k114) === '[["unlike","k1"]]' && !/비슷한 규칙이 이미 있습니다/.test(u114) && /아니라고 하신/.test(u114) && /비슷한 규칙이 이미 있습니다/.test($t('#rp-list .rp')), [k114, u114]);
    rv = { ...rv, groups: [{ ...GL, like: { ...LK, gone: true } }] }; await load(); const g115 = $t('#rp-list .rp');
    ok('U115', '그 규칙 줄이 바뀌었거나 없어졌으면 그렇게 말하고, 없는 줄을 바꾸라고 하지 않음', /바뀌었거나 없어졌습니다/.test(g115) && !/Claude Code로 바꾸기/.test(g115) && !/이미 있습니다/.test(g115), g115);
    const RL = { ...RPLAN, rules: 12, rules_found: 12, rules_chars: 900, text: '규칙 든 글' }; calls.length = 0;
    over.repeats = async (op, arg) => (arg.rules ? RL : { ...RL, rules: 0, rules_chars: 0, text: '규칙 뺀 글' }); document.querySelector('#rp-plan').click(); await tick();
    const w116 = $t('#rp-rows'), c116 = document.querySelector('#rp-norules'), v116 = vis('#rp-norules') && !c116.checked; c116.click(); await tick();
    const r116 = rops(), t116 = [$t('#rp-text'), $t('#rp-rows'), document.querySelector('#rp-norules').checked && localStorage.getItem('rpNoRules') === 'true']; document.querySelector('#rp-no').click(); document.querySelector('#rp-plan').click(); await tick(); const k116 = [document.querySelector('#rp-norules').checked, $t('#rp-text')];
    ok('U116', '보내기 전에 규칙 12줄도 간다고 말하고, "규칙은 빼고 보내기"를 켜면 뺀 글로 다시 보이며 다음에 열어도 뺀 채', v116 && /규칙 12줄/.test(w116) && r116.length === 2 && r116[1][1].rules === false && t116[0] === '규칙 뺀 글' && !/규칙 12줄/.test(t116[1]) && t116[2] && k116[0] && k116[1] === '규칙 뺀 글', [w116, r116, t116, k116]);
    document.querySelector('#rp-norules').click(); await tick(); over.repeats = async () => ({ ...RL, rules: 0, rules_found: 0 }); await rpPlan(); const n117 = vis('#rp-norules-l');
    over.repeats = async () => ({ ...RL, rules: 5 }); await rpPlan();
    ok('U117', '보낼 규칙이 없으면 고르기를 보이지 않고, 너무 많아 다 못 보내면 몇 줄을 못 보내는지 말함', !n117 && /7줄/.test($t('#rp-rows')), $t('#rp-rows')); document.querySelector('#rp-no').click(); delete over.openPath;
    {   // 골라서 한 번에 넣기(0.18.0)
    const tk = S.plan; S.plan = { ...S.plan, targets: [{ included: true, name: 'shop', top: '/h/w/shop' }] }; const g3 = { ...G1, key: 'k3', title: '바로 하기', rule: '고치라고 한 일은 바로 시작한다' }, AD = { added: '2026-12-06T00:00:00+00:00', file: '/h/CLAUDE.md' };
    RP = rv = { ...RV, at: '2026-12-05T00:00:00+00:00', made: '2030-01-01T00:00:00+00:00', new: 0, hints: [], groups: [G1, G2, { ...GL, key: 'k4' }, { ...g3, key: 'k5', title: '이미 넣음', ...AD }] }; rpPick = {}; rpSent = null; localStorage.removeItem('rpPick'); go('repeats'); renderRepeats();
    const box = (k) => document.querySelector(`#rp-list [data-key=${k}] [data-pick]`), step = () => $t('#rp-steps .on');
    const a142 = [box('k1').checked, box('k2').checked, box('k4').checked, !!box('k5'), $t('#rp-put'), step(), $t('#rp-list > h3')];
    ok('U142', '새 규칙은 골라 두고, 있던 규칙을 바꾸는 것은 골라 두지 않음. 이미 넣은 것은 아래에 따로 짧게', a142.join() === 'true,true,false,false,고른 규칙 2개 Claude Code로 넣기,적용,적용한 규칙 1개' && !!document.querySelector('[data-key=k5] details:not([open]) .rule') && !document.querySelector('[data-key=k1] details .rule'), a142);
    box('k1').click(); const b143 = [$t('#rp-put'), document.activeElement === box('k1'), localStorage.getItem('rpPick')]; box('k2').click(); const c143 = [document.querySelector('#rp-put').disabled, $t('#rp-bar')]; await press('#rp-bar [data-all]'); const d143 = [$t('#rp-put'), $t('#rp-bar [data-all]')]; await press('#rp-bar [data-all]'); const e143 = document.querySelector('#rp-put').disabled; await press('#rp-bar [data-all]');
    ok('U143', '체크를 바꾸면 수가 바뀌고(키보드 자리는 그대로, 다음에도 기억), 하나도 없으면 넣기를 잠그고, 모두 고르기·풀기가 됨', b143[0] === '고른 규칙 1개 Claude Code로 넣기' && b143[1] && JSON.parse(b143[2]).k1 === false && c143[0] && /체크하세요/.test(c143[1]) && d143.join() === '고른 규칙 3개 Claude Code로 넣기,모두 풀기' && e143, [b143, c143, d143, e143]);
    calls.length = 0; await press('#rp-put'); const t144 = $t('#cl-text'), w144 = $t('#cl-at');
    ok('U144', '한 번에 넣어 달라는 말: 규칙마다 넣을 파일(프로젝트 것은 그 폴더)·바꿀 줄이 있고, 이미 있으면 넣지 말고 먼저 보여 달라고 함. 엔진이 앱이 만든 글로 알아봄', /^아래 규칙 3개/.test(t144) && t144.includes('~/.claude/CLAUDE.md에 넣을 규칙:\n- ' + G1.rule) && t144.includes('/h/w/shop/CLAUDE.md에 넣을 규칙:\n- ' + G2.rule) && t144.includes('CLAUDE.md 파일 2번째 줄을 바꿀 규칙') && t144.includes('지금 글: ' + LK.text) && t144.includes('바꿀 글: ' + GL.rule) && /새로 넣지 말고/.test(t144) && /먼저 보여/.test(t144) && w144 === '홈 폴더' && new RegExp(APP_SAID_SRC, 's').test(t144) && rpAskAll([G1]) === rpAsk(G1) && rpCwd([G2]) === '/h/w/shop' && rpCwd([G2, G1]) === S.home, [t144, w144]);
    let back = rv.groups, n145 = 0; over.repeats = async (op) => { n145++; return { ok: true, view: { ...rv, groups: back } }; }; const focus = async () => { window.dispatchEvent(new Event('focus')); await tick(); };
    clClose(); await focus(); const a145 = n145; await press('#rp-bar [data-all]'); await press('#rp-bar [data-all]'); await press('#rp-put'); await press('#cl-go'); const m0 = $t('#rp-msg'); await focus(); const m1 = $t('#rp-msg'); $('#rp-msg').textContent = ''; await focus(); const m1b = $t('#rp-msg');
    back = rv.groups.map((g) => (g.key === 'k1' ? { ...g, ...AD } : g)); await focus(); const m2 = $t('#rp-msg'), l2 = document.querySelectorAll('#rp-list [data-pick]').length; back = rv.groups.map((g) => ({ ...g, ...AD })); await focus(); const m3 = $t('#rp-msg'), s3 = step(), n3 = n145; await focus();
    ok('U145', '열지 않았으면 다시 읽지 않고, 열고 돌아오면 몇 개가 들어갔는지 알려 줌(같은 말을 되풀이하지 않음). 모두 들어가면 더 읽지 않음', a145 === 0 && /돌아오면/.test(m0) && /아직 규칙 파일에서 찾지 못했습니다/.test(m1) && m1b === '' && /3개 가운데 1개가 들어갔습니다/.test(m2) && l2 === 2 && /규칙 3개가 들어간 것을 확인/.test(m3) && s3 === '확인' && n3 === 4 && n145 === 4 && !document.querySelector('#rp-bar'), [a145, m0, m1, m1b, m2, l2, m3, s3, n3, n145]);
    rpSent = ['k1']; rpSentN = -1; back = rv.groups; over.repeats = async () => ({ ok: false, busy: true }); $('#rp-msg').textContent = 'x'; await focus(); const a146 = [$t('#rp-msg'), !!rpSent]; over.repeats = async () => ({ ok: false, error: '까닭' }); await focus(); const b146 = $t('#rp-msg'); lockBtns(true); n145 = 0; over.repeats = async () => { n145++; return { ok: true, view: rv }; }; await focus(); lockBtns(false); rpSent = null; clAway = false;
    ok('U146', '검사 중이면 끼어들지 않고 다음에 다시 보며, 읽지 못하면 까닭을 말함', a146.join() === 'x,true' && /까닭/.test(b146) && n145 === 0, [a146, b146, n145]);
    S.plan = tk; rpPick = {}; localStorage.removeItem('rpPick'); }
    delete over.repeats; over.copy = async () => true; rv = null;
    // 잃은 시간(0.11.0)
    const C = (key, x) => ({ key, kind: key.split('|')[0], title: '', owner: null, s: 0, x: 0, n: 1, last: '2026-12-20', keep: false, marked: null, ...x });
    const GV = { at: '2026-12-20T00:00:00+00:00', days: 30, from_day: '2026-11-20', act: 220800, lost: 11880, changes: [], causes: [
      C('block|사실 <b>먼저</b>', { title: '사실 <b>먼저</b>', s: 6300, x: 6240, n: 388, plugin: 'gate' }), C('hook|plugin:gate', { owner: 'plugin:gate', s: 4620, x: 3240, n: 27000, off: false }),
      C('hook|plugin:old', { owner: 'plugin:old', s: 900, x: 900, off: true }), C('hook|unknown', { owner: 'unknown', s: 600, x: 600 }), C('rewrite|한국어', { title: '한국어', s: 200, x: 170, n: 23 })] };
    let gv = null; over.gainsView = async () => gv; rv = null; delete over.repeats;
    const gops = () => calls.filter((c) => c[0] === 'gains').map((c) => c.slice(1));
    const gcards = () => [...document.querySelectorAll('#gn-list .rp')];
    await load(); go('time');
    ok('U60', '잃은 시간: 잰 적이 없으면 "지금 검사"를 하라고 하고 홈 줄·메뉴 수·고친 뒤 칸이 없음', /지금 검사/.test($t('#gn-top')) && !gcards().length && !task('gain') && !vis('#h-win') && document.querySelector('#nav-gn').hidden && !vis('#gn-after'), $t('#gn-top'));
    gv = GV; await load(); go('time');
    ok('U61', '전체 시간·비율과 큰 원인부터: 아낄 시간·횟수·잃는 것을 함께 말하고, 기록 속 태그는 글자로 보임', /3시간 18분/.test($t('#gn-top')) && /약 5%/.test($t('#gn-top')) && gcards().length === 2 && /최대 1시간 44분/.test(gcards()[0].textContent) && /388번/.test(gcards()[0].textContent) && /잃는 것/.test(gcards()[0].textContent) && !gcards()[0].querySelector('h3 b') && /최대 54분/.test(gcards()[1].textContent), gcards().map((x) => x.textContent));
    ok('U62', '이미 끈 원인은 "변경 내역"에, 바꿀 수 없거나 작은 원인은 작은 글로. 둘 다 할 일로 세지 않음', $t('#nav-gn') === '2' && !/old/.test($t('#gn-small')) && /old 플러그인/.test($t('#gn-off')) && /기다림 15분/.test($t('#gn-off')) && /예전 것/.test($t('#gn-small')) && /한국어/.test($t('#gn-small')), $t('#gn-small'));
    go('home');
    ok('U63', '홈의 할 일: 가장 큰 원인 하나와 아낄 시간, 자세히를 누르면 그 화면으로', /최대 1시간 44분/.test((task('gain') || {}).t) && homeTasks().filter((x) => x.k.startsWith('gain')).length === 1 && (task('gain').more[0][1](), document.querySelector('#time').classList.contains('on')), task('gain'));
    calls.length = 0; over.copy = async () => true; gcards()[0].querySelector('[data-op=ask]').click(); await tick(); document.querySelector('#cl-copy').click(); await tick();
    const ga = (calls.find((c) => c[0] === 'copy') || [])[1] || '';
    over.copy = async () => false; document.querySelector('#cl-copy').click(); await tick(); const m64 = $t('#cl-msg'); clClose();
    ok('U64', '맡길 말: 무엇을 지키는 훅인지·잃는 것·되돌리는 방법을 묻고, 허락 뒤에만 바꾸게 하며, 복사가 실패하면 실패라고 함', ga.includes('388번') && ga.includes('무엇을 지키려고') && ga.includes('잃는 것') && ga.includes('되돌리는 방법') && ga.includes('내가 좋다고 하면') && m64.includes('복사하지 못했습니다'), ga);
    calls.length = 0; over.gains = () => hold('gn'); gcards()[0].querySelector('[data-op=mark]').click(); await tick(); const gm = every(true);
    const S0 = (cause, lost, start) => ({ act: 40000, lost, cause, n: 1, start });
    const M = { id: 'm1', kind: 'mark', name: '사실', key: 'block|사실', day: '2026-12-12', state: 'wait', before: S0(19.5, 41, 31000), after: S0(null, null, null), left: 10800, others: 0, words: {} };
    gate.gn.ok({ ok: true, view: { ...GV, changes: [M], causes: GV.causes.map((c, i) => (i ? c : { ...c, marked: '2026-12-12' })) } }); await tick();
    ok('U65', '"바꿨습니다": 도는 동안 단추를 잠그고, 표시한 뒤 할 일 수에서 빠지며, 뒤가 모자라면 좋아졌다고 하지 않고 얼마나 더 일해야 하는지 알림', gm && every(false) && JSON.stringify(gops()) === JSON.stringify([['mark', GV.causes[0].key]]) && $t('#nav-gn') === '1' && !gcards()[0].querySelector('[data-op=mark]') && /효과 확인 중\(남은 시간 3시간\)/.test($t('#gn-changes')) && /더 일하고 다시 검사하면/.test($t('#gn-wait')) && !/줄었습니다/.test($t('#gn-changes')), $t('#gn-changes'));
    const gch = async (...cs) => { gv = { ...GV, changes: cs }; await load(); return [$t('#gn-changes'), $t('#h-win')]; };
    const OKM = { ...M, state: 'ok', after: S0(1.2, 20, 26000), left: 0, others: 1, words: { cause: 'less', lost: 'less', start: 'less' } };
    const g1 = await gch(OKM), g2 = await gch({ ...OKM, after: S0(30, 60, 1), words: { cause: 'more', lost: 'more', start: 'same' } }), g3 = await gch({ ...OKM, kind: 'off', name: 'big', key: null, words: { cause: null, lost: 'same', start: 'less' } }), g4 = await gch({ ...OKM, state: 'no_before', words: {} }, { ...OKM, id: 'x', state: 'no_after', words: {} }), g5 = await gch({ ...OKM, kind: 'on', name: 'big', key: null });
    ok('U66', '바꾼 뒤: 앞뒤 값과 줄었음·늘었음을 그대로 말하고, 함께 바꾼 것이 있으면 나누지 못한다고 함', /19.5분/.test(g1[0]) && /1.2분/.test(g1[0]) && /줄었습니다/.test(g1[0]) && /1가지 더 있어/.test(g1[0]) && /고친 뒤 좋아졌습니다/.test(g1[1]) && /늘었습니다/.test(g2[0]) && !/좋아졌습니다/.test(g2[1]), { g1, g2 });
    ok('U67', '끈 플러그인은 열 때 읽는 양으로(반올림에 묻히지 않게), 기록이 모자라면 견주지 않으며, 켠 것은 홈에서 자랑하지 않음', /big 플러그인 끔/.test(g3[0]) && /3.1만 토큰/.test(g3[0]) && /2.6만 토큰/.test(g3[0]) && /열 때 읽는 양이 3.1만/.test(g3[1]) && /바꾸기 전 2주의 기록이 모자라/.test(g4[0]) && /바꾼 뒤 2주 동안/.test(g4[0]) && !/줄었습니다/.test(g4[0]) && !/좋아졌습니다/.test(g5[1]), { g3, g4, g5 });
    const g6 = await gch({ ...OKM, id: 's', name: '작은 것', before: S0(4, 41, 31000), after: S0(1, 20, 26000) }, OKM);
    ok('U210', '좋아진 것이 여럿이면 홈에는 가장 많이 줄어든 것을 보임', /19.5분에서 1.2분/.test(g6[1]) && !/4분에서 1분/.test(g6[1]), g6[1]);
    gv = { ...GV, causes: GV.causes.map((c, i) => (i ? c : { ...c, keep: true })) }; rv = { ...RV, at: '2026-12-05T00:00:00+00:00', hints: [], groups: [{ ...G1, added: '2026-12-06T00:00:00+00:00', file: '/h/CLAUDE.md', checked: 12 }] }; await load(); go('time');
    calls.length = 0; over.gains = async () => ({ ok: false, error: '까닭' });
    const kp = [gcards().length, $t('#nav-gn'), vis('#gn-keep')]; document.querySelector('#gn-keep-list button').click(); await tick();
    ok('U68', '그대로 두기로 한 것은 할 일·메뉴 수에서 빠지고 되돌릴 수 있으며, 실패하면 까닭을 말함', kp[0] === 1 && kp[1] === '1' && kp[2] && JSON.stringify(gops()) === JSON.stringify([['unkeep', GV.causes[0].key]]) && /까닭/.test($t('#gn-msg')) && gcards().length === 1, { kp, o: gops() });
    const t69 = $t('#gn-changes'), n69 = document.querySelectorAll('#gn-changes .rp').length; await press('#gn-changes [data-op=rules]'); const on69 = document.querySelector('#repeats').classList.contains('on');
    const g69 = rv.groups[0]; rv = { ...rv, groups: [g69, { ...g69, key: 'k8', after: 2 }, { ...g69, key: 'k9', hidden: true }] }; await load(); go('time'); const u69 = $t('#gn-changes');
    ok('U69', '규칙으로 넣은 말은 한 칸에 몇 개인지만(넣은 뒤에도 말한 것이 있으면 그 수도), 누르면 규칙 화면으로', n69 === 1 && /적용한 규칙 1개/.test(t69) && !/영어로 답함/.test(t69) && on69 && /적용한 규칙 2개/.test(u69) && /그중 1개는 넣은 뒤에도 다시/.test(u69), [t69, n69, on69, u69]);
    // 고친 훅(0.18.1)
    { const HK = 'hook|settings/느린', H = (o) => C(HK, { owner: 'settings/느린', s: 1260, x: 660, n: 655, ...o }), E = (o) => ({ ...M, id: 'e1', key: HK, name: '<i>느린</i>', day: '2026-12-27', edit: 'fix', was: 1.92, runs: 0, took: null, quick: null, done: true, ...o });
      const see = async (h, ...cs) => { gv = { ...GV, causes: [C('wait|', { kind: 'wait', s: 100, x: 100 }), H(h)], changes: cs }; rv = null; await load(); go('time'); return [gcards().length, !!task('gain'), $t('#gn-changes'), $t('#gn-top'), $t('#gn-small'), document.querySelector('#nav-gn').hidden]; };
      const a = await see({}), b = await see({ done: true }, E({ runs: 3, took: 0.06 })), c = await see({ done: true }, E({ runs: 12, took: 0.06, quick: 'less' }));
      ok('U147', '고친 훅은 더 권하지 않고 변경 내역에: 몇 번 돌지 않았으면 줄었다고 하지 않고, 충분히 돌면 한 번에 걸린 시간의 앞뒤를 말함', a[0] === 1 && a[1] && b[0] === 0 && !b[1] && b[5] && !/느린/.test(b[4]) && /“<i>느린<\/i>” 훅을 고침/.test(b[2]) && !/줄었습니다/.test(b[2]) && /1\.9초 걸렸습니다/.test(b[2]) && /3번 돌았고, 5번 넘게/.test(b[2]) && /적어도 11분은 이미 끄거나 고친/.test(b[3]) && /1\.9초에서 0\.06초로 줄었습니다/.test(c[2]) && /12번 돈 값/.test(c[2]) && !/표시 삭제/.test(c[2]), [a, b, c]);
      const d = await see({}, E({ runs: 9, took: 1.9, quick: 'same', done: false })), e = await see({ done: true }, E({ edit: 'off' }));
      ok('U148', '고쳤는데 비슷하면 그렇다고 하고 다시 줄일 것으로. 설정에서 뺀 훅은 뺐다고 함', d[0] === 1 && d[1] && /비슷합니다/.test(d[2]) && !/줄었습니다/.test(d[2]) && e[0] === 0 && /훅을 뺌/.test(e[2]) && /이제 기다리지 않습니다/.test(e[2]), [d, e]);
      await see({}); over.claudeLink = async () => true; await press('#gn-list [data-op=ask]'); const f = $t('#gn-msg'); clClose(); delete over.claudeLink;
      ok('U149', '내 설정의 훅을 맡기면 단추를 또 누르라고 하지 않고 다시 검사하라고 함', /다시 검사/.test(f) && !/바꿨습니다/.test(f), f); }
    gv = { ...GV, act: 0, lost: 0, causes: [] }; await load(); const z1 = $t('#gn-top'); gv = { ...GV, lost: 20, causes: [] }; await load();
    ok('U70', '일한 기록이 없으면 0%라 하지 않고, 거의 없으면 없다고 함', /잴 것이 없습니다/.test(z1) && !/NaN|%/.test(z1) && /거의 없습니다/.test($t('#gn-top')) && /1% 미만/.test($t('#gn-top')) && !task('gain'), { z1, z: $t('#gn-top') });
    delete over.gains; gv = null; rv = null;
    // 이번 주 한 일
    let kv = null; over.workView = async () => kv; await load(); go('work');
    ok('U72', '한 일: 모은 적이 없으면 모으라고 하고 보고 글·고를 목록·홈 줄이 없음', /아직 모은 것이 없습니다/.test($t('#wk-top')) && !vis('#wk-out') && document.querySelector('#h-wk').hidden && document.querySelector('#wk-pick').hidden && $t('#wk-again') === '작업 수집', $t('#wk-top'));
    const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`, ago = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return iso(d); };
    const off = (new Date().getDay() + 6) % 7, D1 = (t, n) => ({ t, n, day: ago(0) });
    const PJ = (o) => ({ key: 'k1', name: 'shop', act: 7200, me: true, done: [], doing: [], rel: [], ...o });
    const WT = { id: 'this', first: ago(off), last: ago(0), act: 9000, no_me: ['nomail'], projects: [PJ({ done: [D1('나중 <b>일</b>', 12), D1('먼저 한 일', null)], rel: ['v2', 'v1'], doing: [{ t: '남은 커밋', day: ago(0) }] }), PJ({ key: 'k2', name: 'secret', done: [D1('비밀 일', 3)] })], talks: [{ t: '기획서 정리', act: 1800 }] };
    const WL = { id: 'last', first: ago(off + 7), last: ago(off + 1), act: 0, no_me: [], projects: [PJ({ done: [D1('지난주 일', 1)] })], talks: [] };
    const KV = { at: new Date().toISOString(), weeks: [WT, WL] }; kv = KV; await load(); go('work');
    const txt = () => document.querySelector('#wk-text').value;
    ok('U73', '끝낸 일·내보낸 버전·시간을 보이고, 글은 먼저 한 것부터, 일한 시간·기본 브랜치에 없는 커밋은 글에 넣지 않으며 태그는 글자로', /끝낸 일 3건, 내보낸 버전 2개/.test($t('#wk-top')) && /2시간 30분/.test($t('#wk-top')) && /nomail/.test($t('#wk-top')) && txt().includes('[shop]\n- 먼저 한 일\n- 나중 <b>일</b>\n- 내보낸 버전: v1, v2') && !/시간|남은 커밋|기획서/.test(txt()) && !document.querySelector('#wk-list li b') && /남은 커밋/.test($t('#wk-list')), txt());
    // 커밋 없는 작업(0.16.0): 고른 것만 글에
    const KT = { ...WT, first: ago(off), talks: [{ t: '기획서 정리', act: 1800 }, { t: '<b>한 장</b>으로 줄여 줘', ask: true, act: 900 }, { t: '방식 비교', repo: 'shop', act: 780, dup: 780 }] };
    const keep118 = localStorage.getItem('wkReport'); delete wkAll[ago(off)]; kv = { ...KV, weeks: [KT, WL] }; await load(); go('work');
    const ob = (t) => [...document.querySelectorAll('#wk-list input[data-id]')].find((e) => e.dataset.id === `talks|${t}`), l118 = $t('#wk-list'), n118 = KT.talks.map((x) => ob(x.t).checked), t118 = txt();
    ok('U118', '커밋 없는 작업은 체크가 꺼진 채 후보로 보이고(제목 없는 것은 시킨 말로, 저장소 이름과 함께, 태그는 글자로) 글에는 없음', n118.every((x) => !x) && !/기획서|한 장|방식 비교/.test(t118) && /끝냈는지 확인하세요/.test(l118) && l118.includes('“<b>한 장</b>으로 줄여 줘”') && /방식 비교 · shop/.test(l118) && !document.querySelector('#wk-list input[data-key=talks]').checked, [n118, t118, l118]);
    ob('기획서 정리').click(); const p119 = txt(); document.querySelector('#wk-text').value = `${txt()}\n- 내가 쓴 줄`; document.querySelector('#wk-text').dispatchEvent(new Event('input', { bubbles: true })); await load();
    const q119 = [txt(), ob('기획서 정리').checked, ob('방식 비교').checked, vis('#wk-add')]; ob('방식 비교').click(); const r119 = txt(); ob('기획서 정리').click(); const s119 = txt();
    ok('U119', '고르면 글에 들어가고, 글을 고친 뒤에도 고르고 빼는 대로 그 줄만 바뀌며, 고르지 않은 후보를 "새로 나온 일"이라 하지 않음', /\[기타 작업\]\n- 기획서 정리$/.test(p119) && q119[0].includes('내가 쓴 줄') && q119[1] && !q119[2] && !q119[3] && r119.includes('- 방식 비교') && r119.includes('내가 쓴 줄') && !s119.includes('기획서') && s119.includes('- 방식 비교') && s119.includes('내가 쓴 줄'), [p119, q119, r119, s119]);
    delete wkAll[ago(off)]; kv = { ...KV, weeks: [{ ...KT, projects: [] }, { ...WL, projects: [] }] }; await load(); const h120 = $t('#h-wk'), v120 = vis('#h-wk') || !document.querySelector('#h-wk').hidden; document.querySelector('#h-wk [data-wk]').click(); const e120 = [txt(), vis('#wk-out')]; document.querySelector('#wk-list input[data-key=talks]').click(); const f120 = txt();
    ok('U120', '커밋이 하나도 없는 사람: 홈에서 고르러 가는 길이 있고, "모두 넣기"로 글이 됨', v120 && /이번 주 커밋 없는 작업 3건/.test(h120) && e120[0] === '' && e120[1] && /기획서 정리/.test(f120) && /방식 비교/.test(f120), [h120, e120, f120]);
    delete wkAll[ago(off)]; if (keep118 === null) localStorage.removeItem('wkReport'); kv = KV; await load(); go('work');
    const cb = document.querySelector('#wk-list input[data-key=k2]'); cb.checked = false; cb.dispatchEvent(new Event('change', { bubbles: true }));
    const t74 = txt(); document.querySelector('#wk-tabs [data-w=last]').click(); const l74 = txt(); document.querySelector('#wk-tabs [data-w=this]').click();
    ok('U74', '뺀 저장소는 글에서 빠지고 주를 바꿔도 빠진 채, 지난주를 고르면 지난주 글', !/secret|비밀/.test(t74) && /먼저 한 일/.test(t74) && /지난주 일/.test(l74) && !/먼저 한 일/.test(l74) && !/secret/.test(txt()), { t74, l74 });
    calls.length = 0; document.querySelector('#wk-text').value = '고친 글'; over.copy = async () => true; document.querySelector('#wk-copy').click(); await tick(); const c75 = (calls.find((c) => c[0] === 'copy') || [])[1], m75 = $t('#wk-msg'); over.copy = async () => false; document.querySelector('#wk-copy').click(); await tick();
    ok('U75', '사람이 고친 글 그대로 복사하고, 실패하면 실패라고 함', c75 === '고친 글' && /복사했습니다/.test(m75) && /복사하지 못했습니다/.test($t('#wk-msg')), [c75, m75, $t('#wk-msg')]);
    const st76 = base.state; await show(P([R(1, 1)]), {}); go('home'); calls.length = 0; over.copy = async () => true; const o76 = $t('#h-wk'); document.querySelector('#h-wk [data-wkcopy]').click(); await tick(); const c76 = (calls.find((c) => c[0] === 'copy') || [])[1];
    ok('U76', '홈의 한 일은 한 줄이고, 거기서 바로 보고 글 전체를 복사함', /이번 주 끝낸 일 3건, 내보낸 버전 2개/.test(o76) && c76 === txt() && /먼저 한 일/.test(c76), { o76, c76 });
    go('work'); const w76 = [document.querySelector('#wk-out').compareDocumentPosition(document.querySelector('#wk-pick')) & Node.DOCUMENT_POSITION_FOLLOWING, vis('#wk-pick'), $t('#wk-pick-t')];
    ok('U121', '한 일: 보고 글이 먼저, 작업 선택은 아래에 몇 개 넣었는지와 함께', !!w76[0] && w76[1] && /^작업 선택\(\d개 중 \d개 선택\)$/.test(w76[2]), w76); base.state = st76;
    kv = { ...KV, weeks: [{ ...WT, projects: [], talks: [] }, WL] }; await load(); const a77 = $t('#h-wk'); document.querySelector('#h-wk [data-wk]').click(); const g77 = [txt(), document.querySelector('#work').classList.contains('on')];
    kv = { ...KV, weeks: [{ ...WT, first: ago(off + 7), last: ago(off + 3) }, WL] }; await load(); document.querySelector('#wk-tabs [data-w=this]').click();
    ok('U77', '이번 주에 아직 없으면 홈은 지난주 것을 지난주라고 말하고 그 글을 엶, 지난주에 모은 것을 "이번 주"라고 하지 않음', /지난주 끝낸 일 1건/.test(a77) && /지난주 일/.test(g77[0]) && g77[1] && document.querySelector('#h-wk').hidden && /새로고침/.test($t('#wk-top')), { a77, g77, t: $t('#wk-top') });
    over.work = () => hold('wk'); document.querySelector('#wk-again').click(); await tick(); const k78 = every(true) && dis('#wk-again'); gate.wk.ok({ ok: false, error: '까닭' }); await tick();
    ok('U78', '모으는 동안 단추를 잠그고, 실패하면 까닭을 말하며 앞의 결과는 남김', k78 && every(false) && !dis('#wk-again') && /까닭/.test($t('#wk-msg')) && /먼저 한 일/.test(txt()), $t('#wk-msg'));
    delete over.work; kv = null;
    // 바뀐 것 · 끄기 명령 · 명령에 막힌 말
    let sv = []; over.since = async () => sv; await show(P([R(1, 1)]), {}); const n81 = !!task('since');
    sv = [{ t: 'on', name: 'design-pack' }, { t: 'edit', name: '<b>shop</b>의 CLAUDE.md' }, { t: 'hooks', name: '계정의 settings.json' }, { t: 'gone', name: 'x' }, { t: 'new', name: 'y' }, { t: 'off', name: 'z' }]; await load(); go('home'); const t81 = tx('#h-one'), l81 = !document.querySelector('#h-one b, #h-one shop');
    ok('U81', '마지막 검사 뒤 바뀐 것: 없으면 안 보이고, 있으면 넷까지와 나머지 수, 이름 속 태그는 글자로', !n81 && vis('#h-one') && /design-pack 플러그인을 켬/.test(t81) && /내용이 바뀜: <b>shop/.test(t81) && /훅이 바뀜/.test(t81) && /그 밖에 2가지/.test(t81) && l81, t81);
    over.scan = () => hold('scan'); document.querySelector('#h-one [data-act]').click(); await tick(); const k82 = every(true) && dis('#h-one [data-act]'); gate.scan.ok({ ok: false, cancelled: true }); await tick();
    await show(null, {}); const e82 = vis('#h-now'); await show(P([R(1, 1)]), {}); const f82 = dis('#h-one [data-act]'); delete over.since;
    ok('U82', '"다시 검사"로 바로 검사하고 도는 동안 잠김, 검사한 적이 없으면 보이지 않음', k82 && !f82 && !e82, { k82, e82, f82 });
    gv = { ...GV, causes: [{ key: 'hook|plugin:gate', kind: 'hook', owner: 'plugin:gate', id: "ga'te@team", s: 900, x: 900, n: 9, last: '', keep: false, marked: null, off: false }, { key: 'wait|', kind: 'wait', title: '', owner: null, s: 791, x: 791, n: 3, last: '', keep: false, marked: null }] }; await load(); go('time');
    calls.length = 0; over.copy = async () => true; document.querySelectorAll('#gn-list [data-op=cmd]').forEach((b) => b.click()); await tick(); const c83 = calls.filter((c) => c[0] === 'copy').map((c) => c[1]);
    ok('U83', '플러그인 원인에는 끄기·되돌리기 명령(이름을 안전하게 감쌈)과 함께 꺼지는 것, 다른 원인에는 없음', JSON.stringify(c83) === JSON.stringify(["claude plugin disable 'ga'\\''te@team' --scope user", "claude plugin enable 'ga'\\''te@team' --scope user"]) && /다른 기능도 함께 꺼집니다/.test(gcards()[0].textContent) && !gcards()[1].querySelector('[data-op=cmd]'), c83);
    calls.length = 0; gcards()[1].querySelector('[data-op=ask]').click(); await tick(); document.querySelector('#cl-copy').click(); clClose(); await tick(); const a84 = (calls.find((c) => c[0] === 'copy') || [])[1] || '';
    ok('U84', '명령에 막힌 말: Ctrl+B를 알려 주고, 맡길 말은 규칙 한 줄(먼저 보여 달라고)', /Ctrl\+B/.test(gcards()[1].textContent) && /3번/.test(gcards()[1].textContent) && /264초/.test(gcards()[1].textContent) && a84.includes('run_in_background') && a84.includes('먼저 보여') && !/undefined|훅/.test(gcards()[1].textContent + a84), [gcards()[1].textContent, a84]);
    gv = null; await load();
    // 플러그인 · 추이
    const PT = [{ id: 'a@m', name: 'a', on: true, what: '<b>일</b>', skills: 1, agents: 0, hooks: 2, used: 0 }, { id: 'b@m', name: 'b', on: true, what: '', skills: 1, agents: 0, hooks: 0, used: 7 }, { id: 'c@m', name: 'c', on: false, what: 'c일' }];
    const TR = { by: 'week', rows: [{ at: '2026-11-02', start: 50000, lost: 40, changes: [] }, { at: '2026-11-09', start: null, lost: null, changes: [{ kind: 'off', name: 'big', key: null }] }, { at: '2026-11-16', start: 30000, lost: 41, changes: [] }] };
    gv = { ...GV, listing: { '*': 1000, a: 4, b: 600 }, trend: TR, causes: [{ key: 'hook|plugin:a', kind: 'hook', owner: 'plugin:a', id: 'a@m', s: 600, x: 600, n: 9, last: '', keep: false, marked: null }] };
    await show({ ...P([R(1, 1)]), plugtable: PT }, {}); go('plugs'); const c85 = [...document.querySelectorAll('#pl-list .pg')].map((e) => e.textContent), t85 = tx('#pl-top');
    ok('U85', '플러그인: 안 부른 것 먼저, 하는 일은 글자로, 부른 횟수·목록의 몫·기다린 시간, 꺼 둔 것은 따로', /켜 둔 2개 중 1개는/.test(t85) && c85.length === 3 && /^a<b>일<\/b>/.test(c85[0]) && /0번/.test(c85[0]) && /1% 미만/.test(c85[0]) && /10분/.test(c85[0]) && /7번/.test(c85[1]) && /60%/.test(c85[1]) && /설명이 없습니다/.test(c85[1]) && !/번/.test(c85[2]), [t85, c85]);
    calls.length = 0; over.copy = async () => true; document.querySelectorAll('#pl-list button').forEach((b) => b.click()); await tick(); const c86 = calls.filter((c) => c[0] === 'copy').map((c) => c[1]);
    ok('U86', '켠 것에는 끄기·되돌리기, 꺼 둔 것에는 켜기 명령만', JSON.stringify(c86) === JSON.stringify(['disable a@m', 'enable a@m', 'disable b@m', 'enable b@m', 'enable c@m'].map((x) => `claude plugin ${x} --scope user`)), c86);
    go('history'); const t87 = tx('#tr');
    ok('U87', '변화 추이: 줄었는지·비슷한지, 모자란 주는 –, 그사이 바꾼 것', vis('#tr') && /읽는 양: 최근 [\d.]+만 토큰/.test(t87) && !/읽는 양: 처음/.test(t87) && /잃은 시간: 처음과 비슷합니다/.test(t87) && /–11\/9/.test(t87) && /big 플러그인 끔/.test(t87) && document.querySelectorAll('#tr .trc').length === 2, t87);
    gv = { ...GV, trend: { by: 'week', rows: TR.rows.slice(0, 2) } }; await load(); const h88 = document.querySelector('#tr').hidden; gv = null; await show(P([R(1, 1)]), {});
    ok('U88', '견줄 때가 하나뿐이면 추이를 보이지 않고, 옛 검사 결과에는 다시 검사하라고 안내', h88 && document.querySelector('#tr').hidden && /지금 검사/.test(tx('#pl-top')) && !document.querySelector('#pl-list').children.length, [h88, tx('#pl-top')]);
    // 끝나지 않은 분석 · 용량 · 설치 안내
    let pv = { kind: 'review', at: '2026-12-01T06:00:00Z' }; over.stopped = async (op) => { if (op === 'close') pv = null; return pv; };
    await show(P([R(1, 1)]), {}); go('home'); const t89 = tx('#h-stop'), v89 = vis('#h-stop'); calls.length = 0;
    document.querySelector('#h-stop-b').click(); await tick(); await tick(); const c89 = calls.map((c) => c[0]);
    ok('U89', '끝나지 않은 분석: 무엇이 언제였는지 알리고, 다시 보기는 계획만 열며(보내지 않음) 알림은 사라짐', v89 && /내용 분석 도중에/.test(t89) && /12월 1일/.test(t89) && c89.includes('diagPlan') && !c89.includes('diagRun') && !vis('#h-stop'), [t89, c89]);
    document.querySelector('#dg-no').click(); pv = { kind: '이상한 값', at: 'x' }; await load(); const x90 = vis('#h-stop'); pv = null; await load();
    let sz = { ok: true, reports: 211e6, diags: 9e6, cache: 460e6, extra: 130e6, keep: 3 }; over.storage = async (op) => { calls.push(['storage', op]); if (op === 'tidy') sz = { ...sz, reports: 81e6, cache: 0, extra: 0 }; return sz; };
    document.querySelector('.side a[data-s=settings]').click(); await tick(); const a90 = tx('#sz-text'), b90 = vis('#sz-tidy') ? tx('#sz-tidy') : ''; document.querySelector('#sz-tidy').click(); await tick(); await tick();
    ok('U90', '용량: 모두·종류별, 줄어드는 양을 단추에, 정리한 뒤 다시 잰 값, 덜어 낼 것이 없으면 단추 없음. 모르는 분석 표시는 무시', !x90 && /모두 680MB/.test(a90) && /211MB/.test(a90) && /130MB 줄어듦/.test(b90) && /모두 90MB/.test(tx('#sz-text')) && /정리했습니다/.test(tx('#sz-msg')) && !vis('#sz-tidy'), [x90, a90, b90, tx('#sz-text')]);
    over.storage = async () => ({ ok: false, busy: true }); document.querySelector('.side a[data-s=settings]').click(); await tick(); const m91 = tx('#sz-msg');
    over.storage = async () => ({ ...sz, ok: false, failed: 2, extra: 5e6 }); await renderStorage('tidy'); const n91 = tx('#sz-msg'); delete over.storage; delete over.stopped;
    ok('U91', '정리하지 못하면 까닭과 할 일을 알림', /끝난 뒤에 다시/.test(m91) && /2개는 지우지 못했습니다/.test(n91), [m91, n91]);
    over.state = async () => ({ python: '/p', plan: null, diag: null, config: {}, history: [], ignore: {}, installCmd: 'curl x | bash', homeUrl: 'https://h' }); await load(); calls.length = 0; over.copy = async () => true; document.querySelector('#inv-copy').click(); await tick(); const c92 = (calls.find((c) => c[0] === 'copy') || [])[1] || ''; over.copy = async () => false; document.querySelector('#inv-copy').click(); await tick(); const f92 = tx('#inv-msg');
    ok('U92', '설치 안내: 준비물·순서·설치 명령·무엇을 하지 않는지·주소, 복사가 실패하면 실패라고', /curl x \| bash/.test(c92) && /https:\/\/h/.test(c92) && /준비물/.test(c92) && /대화 기록과 설정, 프로젝트 문서를 읽기만/.test(c92) && /밖으로 보내지 않습니다/.test(c92) && !/undefined/.test(c92) && /복사하지 못했습니다/.test(f92), [c92, f92]);
    over.copy = async () => true; delete over.state; await show(P([R(1, 1)]), {});
    calls.length = 0; const st80 = base.state; base.state = () => hold('st'); const p80 = load(); await tick(); const c80 = calls.map((c) => c[0]); base.state = st80; gate.st.ok(await st80()); await p80;
    ok('U80', '첫 화면이 늦지 않게 저장된 결과를 한꺼번에 읽음(하나를 기다리는 동안 나머지도 읽기 시작)', ['state', 'repeatsView', 'gainsView', 'workView'].every((k) => c80.includes(k)), c80);
    delete over.repeats; calls.length = 0; over.scan = async () => ({ ok: true }); over.diagRun = async () => ({ ok: true });
    await scan(); const o1 = calls.map((c) => c[0]).filter((k) => ['work', 'gains', 'repeats', 'diagRun'].includes(k)).join(), r1 = rops(), r0 = gops(), w1 = calls.filter((c) => c[0] === 'work').length; calls.length = 0; over.scan = async () => ({ ok: false, cancelled: true }); await scan();
    ok('U59', '"지금 검사"는 진단서보다 먼저 모으고(보내지 않음), 검사에서 멈추면 모으지도 않음', o1 === 'work,gains,repeats,diagRun' && JSON.stringify(r1) === '[["refresh","scan"]]' && !rops().length, r1);
    ok('U71', '잃은 시간도 "지금 검사"가 끝날 때만 재고, 멈추면 재지 않음', JSON.stringify(r0) === '[["refresh"]]' && !gops().length, r0);
    ok('U79', '이번 주 한 일도 "지금 검사"가 끝날 때만 모으고, 멈추면 모으지 않음', w1 === 1 && !calls.some((c) => c[0] === 'work'), w1);
    // 0.15.1
    over.scan = async () => ({ ok: true }); over.gains = async () => ({ ok: false, cancelled: true }); calls.length = 0; await scan(); const k93 = calls.map((c) => c[0]);
    ok('U93', '모으다 멈추면 나머지와 진단서를 하지 않고, 전에 모은 것이 남아 있을 수 있다고 말함', !k93.includes('repeats') && !k93.includes('diagRun') && /전에 모은 것이 남아/.test(tx('#s-msg')) && /전에 모은 것이 남아/.test(tx('#dg-msg')), [k93, tx('#s-msg')]);
    over.gains = async () => { document.querySelector('#cancel-btn').click(); return { ok: true }; }; calls.length = 0; await scan(); const k94 = calls.map((c) => c[0]); delete over.gains;
    ok('U94', '모으는 일과 일 사이에 멈춰도 놓치지 않음', !k94.includes('repeats') && !k94.includes('diagRun'), k94);
    gv = { ...GV, at: '2026-12-01T00:00:00+00:00', causes: [{ ...GV.causes[0], n: 10, w: 4, s: 400, x: 400 }, { ...GV.causes[0], key: 'block|z', title: 'z', n: 3, w: 0, s: 0, x: 700 }] }; rv = { ...RV, at: '2026-12-01T00:00:00+00:00', made: '2026-12-01T00:00:00+00:00', groups: [G1, { ...G2, added: '2026-12-01T00:00:00+00:00', checked: 5 }] };
    await show(P([R(1, 1)]), {}); go('time'); const t95 = gcards()[0].textContent, z95 = gcards()[1].textContent;
    ok('U95', '막힘 평균은 뒤에 시간이 흐른 것만으로 나누고, 뺀 횟수를 말하며, 하나도 없으면 평균을 말하지 않음', /평균 100초/.test(t95) && /6번은 빼고/.test(t95) && /3번 막았습니다/.test(z95) && !/평균|NaN|undefined/.test(z95), [t95, z95]);
    const o96 = [tx('#gn-top'), tx('#rp-top')]; ok('U96', '검사보다 먼저 모은 것이면 두 화면이 그렇다고 밝힘, 되풀이는 규칙으로 넣은 수도 말함', o96.every((x) => /마지막 검사 전에 모은 것/.test(x)) && /2가지, 그중 1가지는 규칙으로 넣음/.test(o96[1]), o96);
    rv = { ...rv, made: '2030-01-01T00:00:00+00:00' }; await load(); ok('U97', '새로 모았으면 그 말이 없음', !/마지막 검사 전에/.test(tx('#rp-top')), tx('#rp-top'));
    over.copy = async () => true; go('time'); gcards()[0].querySelector('[data-op=ask]').click(); await tick(); clClose(); const m98 = tx('#gn-msg'); go('home'); go('time');
    ok('U98', '다른 화면에 다녀오면 지난 안내가 남지 않음', /정말 줄었는지/.test(m98) && !tx('#gn-msg'), m98);
    gv = null; rv = null;
    // 보고 글: 일마다 넣고 빼기, 고친 글 지키기
    localStorage.removeItem('wkReport'); Object.keys(wkAll).forEach((k) => delete wkAll[k]); kv = KV; await load(); go('work');
    const pick = (t, on) => { const c = [...document.querySelectorAll('#wk-list input[data-id]')].find((x) => x.closest('li').textContent.includes(t)); c.checked = on; c.dispatchEvent(new Event('change', { bubbles: true })); };
    const type = (v) => { const a = document.querySelector('#wk-text'); a.value = v; a.dispatchEvent(new Event('input', { bubbles: true })); };
    const l100 = [...document.querySelectorAll('#wk-list .rp')][0].textContent; pick('먼저 한 일', false); const t100 = txt(), k100 = (localStorage.getItem('wkReport') || '').includes('먼저 한 일'); pick('먼저 한 일', true);
    ok('U100', '일마다 넣고 뺄 수 있고, 목록도 글처럼 먼저 한 것부터', l100.indexOf('먼저 한 일') < l100.indexOf('나중') && !/먼저 한 일/.test(t100) && k100 && /나중/.test(t100) && /먼저 한 일/.test(txt()), [l100, t100]);
    type(txt().replace('- 먼저 한 일', '- 먼저 한 일(고침)')); pick('비밀 일', false); const t101 = txt(); await load(); const l101 = txt(); pick('먼저 한 일', false);
    ok('U101', '고친 줄은 다른 일을 빼거나 다시 그려도 그대로이고, 고친 줄의 체크를 끄면 지우지 않고 알림', /\(고침\)/.test(t101) && !/비밀/.test(t101) && l101 === t101 && txt() === t101 && /고치신 줄/.test(tx('#wk-msg')), [t101, tx('#wk-msg')]);
    const st102 = JSON.parse(localStorage.getItem('wkReport')); kv = { ...KV, weeks: [{ ...WT, projects: [PJ({ done: [D1('새 일', 13), ...WT.projects[0].done], rel: ['v3', 'v2', 'v1'] })] }, WL] }; await load(); const n102 = tx('#wk-kept'), b102 = txt(); document.querySelector('#wk-add').click();
    ok('U102', '다시 모아 새 일이 나오면 몇 건인지 알리고, 누르면 고친 글에 그것만 더함', !!st102[WT.first].text && /새로 나온 일이 2건/.test(n102) && b102 === t101 && /\(고침\)[\s\S]*- 새 일\n- 내보낸 버전: v1, v2, v3/.test(txt()) && !vis('#wk-add'), [n102, txt()]);
    document.querySelector('#wk-reset').click();
    ok('U103', '고친 것을 지우면 글을 새로 만듦(뺀 것은 뺀 채)', !/고침/.test(txt()) && /새 일/.test(txt()) && !vis('#wk-kept'), txt());
    kv = null; await load();
    // 할 일 하나 · 이미 얻은 것 · Claude Code 열기(0.17.0)
    ['homeLater', 'homeKeep'].forEach((k) => localStorage.removeItem(k)); gv = null; rv = null; over.since = async () => [];
    const PN = (rows, o) => ({ ...P(rows, o), scan: 's1' }); const TG = [{ name: 'shop', top: '/h/w/shop', included: true }];
    const SM = { start: 1, blocks: 0, start_word: '가벼움' }; const VS = { version: '0.8.1', home: '/h' };
    const OL = [{ name: 'mega', id: 'mega@m', uses: 0, projects: ['/h/w/shop'] }];
    const h2 = () => (document.querySelector('#h-one h2') || {}).textContent;
    await show(PN([], { targets: TG }), { ...SM, only: OL, todo: ['<i>진단서</i> 일 — 까닭', 'big 켜 둘지 검토 — 쓰는 것', 'mega를 shop에서도 끌지 정하기(선택) — x'] }, VS); go('home');
    const a122 = [h2(), tx('#h-one'), document.querySelectorAll('#h-one .btn:not(.g)').length]; calls.length = 0; await press('#h-one [data-act="-1"]'); const b122 = [vis('#cl-sheet'), tx('#cl-at'), tx('#cl-text')]; await press('#cl-go'); const c122 = calls.filter((c) => c[0] === 'claudeOpen').map((c) => c[1]);
    ok('U122', '한 프로젝트에만 켜진 플러그인: 그 프로젝트 이름을 말하고, 누르면 그 폴더와 보낼 말을 먼저 보인 뒤 그대로 엶(계정 설정은 바꾸지 말라고, 바꾸기 전에 보여 달라고)', a122[0] === 'shop에서도 mega 플러그인을 끌까요?' && /계정에서는 이미 껐고/.test(a122[1]) && a122[2] === 1 && b122[0] && b122[1] === '/h/w/shop'.replace('/h', '~') && c122.length === 1 && c122[0].cwd === '/h/w/shop' && c122[0].text === b122[2] && /mega@m/.test(b122[2]) && /계정 설정은 바꾸지 마/.test(b122[2]) && /먼저 보여/.test(b122[2]) && !vis('#cl-sheet'), [a122, b122, c122]);
    await press('#h-one [data-act="0"]'); const a123 = h2(); await load(); const b123 = h2(); await press('#h-one [data-later]'); const c123 = [h2(), tx('#h-one'), !!document.querySelector('#h-one [data-act]')]; await press('#h-one [data-unlater]'); const d123 = h2();
    ok('U123', '"일부러 켠 것"은 다시 열어도 묻지 않고, 다음 할 일이 나오며, "나중에"로 모두 미루면 할 일이 없다고 하되 미룬 것을 되돌릴 수 있음', a123 === '<i>진단서</i> 일' && b123 === a123 && c123[0] === '지금 할 일이 없습니다' && /나중에 하기로 한 일이 1가지/.test(c123[1]) && !c123[2] && d123 === '<i>진단서</i> 일', [a123, b123, c123, d123]);
    keepSet('homeLater', { [task('dg').k]: Date.now() - 8 * 864e5 }); renderHome(); const a124 = h2(); keepSet('homeLater', { [task('dg').k]: Date.now() + 864e5 }); renderHome(); const b124 = h2(); localStorage.removeItem('homeLater');
    ok('U124', '미룬 일은 이레가 지나면 다시 나오고, 시계가 어긋난 값은 믿지 않음', a124 === '<i>진단서</i> 일' && b124 === a124, [a124, b124]);
    const ASK = (i) => `<div class="gbtns gask"><button class="gcopy p" data-copy="맡길 말 ${i}">Claude에게 맡길 말 복사</button></div><p class="gnote">Claude Code에 붙여 넣으면</p>`; const RA = (i, g) => ({ ...R(i, g), name: 'shop / x', guide_html: ASK(i) });
    localStorage.removeItem('homeKeep'); gv = { ...GV }; over.since = async () => [{ t: 'plug', name: 'a' }]; const ord = []; const step = () => { const x = homeTasks().find((y) => !isLater(y.k)); if (x) { ord.push(x.k.split('|')[0]); keepSet('homeLater', { ...homeLater(), [x.k]: Date.now() }); } return !!x; };
    await show(PN([RA(1, 1), RA(2, 0)], { targets: TG, unread: ['~/a.json'], version: '0.8.0' }), { ...SM, only: OL }, VS); while (step() && ord.length < 20);
    ok('U125', '할 일의 순서: 바뀐 것 확인 → 급한 것 → 읽지 못한 파일 → 새 버전 → 한 프로젝트에만 켜진 것 → 시간을 가장 많이 잃게 한 것 → 급하지 않은 것', ord.join() === 'since,row,file,ver,only,gain,row', ord); localStorage.removeItem('homeLater'); over.since = async () => [];
    await show(PN([RA(2, 0)], { targets: TG }), SM, VS); go('home'); await press('#h-one [data-act="-1"]'); const a126 = [tx('#cl-at'), tx('#cl-text')]; clClose(); await press('#h-one [data-act="0"]'); const b126 = [document.querySelector('#result').classList.contains('on'), tx('#detail .gask') + tx('#detail .gask + .gnote')]; await press('#detail .gask .gcopy'); const c126 = tx('#cl-text') + tx('#cl-at'); clClose();
    ok('U126', '급한 것도 홈과 해결 방법에서 그 프로젝트 폴더로 맡기고, 해결 방법을 볼 수 있음', a126.join() === '~/w/shop,맡길 말 2' && b126[0] && /Claude Code로 고치기/.test(b126[1]) && !/붙여 넣/.test(b126[1]) && c126 === '맡길 말 2~/w/shop', [a126, b126, c126]);
    const FX0 = { text: 'x', better: true, from: '2026-12-20T10:00', off: ['mega'], fixed: [{ t: 'mega 플러그인을 끔' }, { t: '고침: <b>긴 규칙</b>' }] }; const BK = 'block|x'; const DONE = { ...GV, causes: [C(BK, { title: 'x', s: 6420, x: 6400, plugin: 'mega', off: true }), C('hook|plugin:mega', { owner: 'plugin:mega', s: 4920, x: 4000, off: true }), C('wait|', { kind: 'wait', s: 860, x: 860 })], changes: [{ ...M, kind: 'off', name: 'mega', key: null, day: '2026-12-26' }] };
    gv = DONE; await show(PN([], { targets: TG }), { ...SM, only: OL }, VS); go('home'); const a127 = tx('#h-win'); go('time'); const b127 = [tx('#gn-off'), tx('#gn-top'), tx('#gn-small'), document.querySelector('#gn-after').compareDocumentPosition(document.querySelector('#gn-list')) & Node.DOCUMENT_POSITION_FOLLOWING, tx('#gn-changes')];
    { const y = new Date().getFullYear(), at = (d) => new Date(`${d}T12:00:00`).toISOString();      // 언제 돌려도 같은 뜻이 되게 올해를 기준으로
      const got = [gnDay(`${y}-03-05`), gnDay(`${y - 1}-12-31`), rpDay(at(`${y}-03-05`)), rpDay(at(`${y - 1}-12-31`)), wkSpan({ first: `${y - 1}-12-28`, last: `${y}-01-03` })];
      ok('U271', '날짜만 보이는 곳: 지난해 날짜에도 며칠인지가 빠지지 않고, 올해 날짜에는 해를 붙이지 않음', JSON.stringify(got) === JSON.stringify(['3월 5일', `${y - 1}년 12월 31일`, '3월 5일', `${y - 1}년 12월 31일`, `${y - 1}년 12월 28일~1월 3일`]), got); }
    ok('U127', '이미 끈 가장 큰 원인: 홈에는 남은 시간과 할 일만 한 줄로, 까닭과 숫자는 시간 분석에. 아직 줄었다고 하지 않음. 시간 화면에는 변경 내역이 먼저, 아직 켜진 프로젝트도 말함', /효과 확인 중: mega 끔/.test(a127) && /3시간 더 일하고 다시 검사하면 결과가 나옵니다/.test(a127) && !/막힘|셈에서|가장 크던/.test(a127) && a127.length < 90 && /막힘 1시간 47분, 기다림 1시간 7분/.test(b127[0]) && !/줄었습니다/.test(a127) && /12월 26일에 끔/.test(b127[0]) && /shop에는 아직 켜져/.test(b127[0]) && /적어도 2시간 53분은 이미 끈/.test(b127[1]) && !/mega/.test(b127[2]) && !!b127[3] && !/mega/.test(b127[4]), [a127, b127]);
    gv = { ...DONE, changes: DONE.changes.map((c) => ({ ...c, old: 22980, ran: true })) }; await load(); go('home'); const cp5 = []; over.copy = async (t) => { cp5.push(t); return true; }; const a205 = tx('#h-win'); await press('#h-win [data-reopen]'); go('time'); const b205 = tx('#gn-wait'); await press('#gn-wait [data-reopen]'); delete over.copy; gv = { ...DONE, changes: DONE.changes.map((c) => ({ ...c, old: 22980, ran: false })) }; await load(); go('home'); const c205 = tx('#h-win');
    ok('U205', '효과 확인이 멈춘 까닭: 끄기 전에 연 창에서 일해 빠진 시간과 다시 여는 방법, 명령 복사. 빠진 시간이 없으면 말하지 않음', /6시간 23분/.test(a205) && /끈 뒤에도 옛 창에서/.test(a205) && /닫고/.test(a205) && /대화가 이어/.test(a205) && /3시간 더 일하/.test(a205) && !/옛 창/.test(a127) && !/옛 창|다시 여는/.test(c205) && cp5.join() === 'claude --continue,claude --continue' && /6시간 23분/.test(b205), [a205, b205, cp5]); gv = DONE; await load();
    gv = { ...DONE, causes: DONE.causes.map((c) => ({ ...c, off: false })) }; await load(); const a128 = vis('#h-win'); go('home'); const b128 = vis('#h-win'); gv = { ...DONE, causes: DONE.causes.map((c) => ({ ...c, s: 200, x: 200 })) }; await load(); const c128 = vis('#h-win');
    ok('U128', '끈 것이 없거나 작은 것이면 자랑하지 않음', !a128 && !b128 && !c128, [a128, b128, c128]);
    gv = { ...DONE, changes: DONE.changes.concat(['p1', 'p2'].map((n) => ({ ...M, id: n, kind: 'off', name: n, key: null, day: '2026-12-26' }))) }; await show(PN([], { targets: TG }), SM, { ...VS, change: FX0 }); go('home'); const a133 = [vis('#h-change'), tx('#h-win')]; go('time'); const b133 = [document.querySelectorAll('#gn-after .rp').length, tx('#gn-changes')];
    ok('U133', '이미 얻은 것은 한 칸에: 고친 것도 거기에 이름으로(끈 플러그인은 되풀이하지 않음). 끈 플러그인 가운데 견줄 것이 없는 것은 한 칸에 이름으로', !a133[0] && /1가지를 고치셨습니다: <b>긴 규칙<\/b>/.test(a133[1]) && !document.querySelector('#h-win b b') && b133[0] === 2 && /기타 꺼진 플러그인 2개/.test(b133[1]) && /p1/.test(b133[1]) && /p2/.test(b133[1]), [a133, b133]);
    over.claudeLink = async () => false; gv = { ...GV }; await load(); go('time'); calls.length = 0; await press('#gn-list [data-op=ask]'); const a129 = [vis('#cl-go'), vis('#cl-no'), tx('#cl-no'), document.activeElement.id]; await press('#cl-copy'); const b129 = calls.map((c) => c[0]); clClose(); over.claudeLink = async () => true;
    over.claudeOpen = async () => ({ ok: false, error: '까닭' }); await press('#gn-list [data-op=ask]'); await press('#cl-go'); const c129 = [vis('#cl-sheet'), tx('#cl-msg')]; document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); const d129 = vis('#cl-sheet'); delete over.claudeOpen;
    over.claudeLink = async () => 'paste'; over.copy = async () => true; over.claudeOpen = async () => ({ ok: false, error: '까닭' }); toast2('앞서 연 알림'); await clOpen({ text: '긴 글', cwd: '/h' }); const t286 = vis('#note2'); await press('#cl-go'); const m286 = [tx('#cl-msg'), $('#cl-msg').className, vis('#note2'), vis('#cl-sheet')]; clClose(); await clOpen({ text: '긴 글', cwd: '/h' }); m286.push($('#cl-msg').className); clClose(); delete over.copy; delete over.claudeOpen;
    ok('U286', '열지 못하면: 열지 못했다는 것과 까닭, 글은 복사됐다는 것, 직접 붙여 넣는 법을 눈에 띄게 말함. 앞서 연 알림이 남아 열린 것처럼 보이지 않음', !t286 && /열지 못했습니다/.test(m286[0]) && /까닭/.test(m286[0]) && /복사했/.test(m286[0]) && /⌘V/.test(m286[0]) && m286[1] === 'cl-bad' && !m286[2] && m286[3] && m286[4] === 'muted', [t286, m286]);
    over.claudeLink = async (q) => { calls.push(['link', q]); return 'paste'; }; calls.length = 0; await clOpen({ text: '긴 글', cwd: '/h' }); const a136 = [tx('#cl-h'), tx('#cl-how'), tx('#cl-go'), vis('#cl-no'), calls[0][1].text]; await press('#cl-go'); const b136 = [calls.map((c) => c[0]).filter((x) => /copy|claudeOpen/.test(x)).join(), vis('#cl-sheet'), tx('#note2')];
    over.copy = async () => false; calls.length = 0; await clOpen({ text: '긴 글', cwd: '/h' }); await press('#cl-go'); const c136 = [calls.some((c) => c[0] === 'claudeOpen'), vis('#cl-sheet'), tx('#cl-msg').length > 0]; clClose(); delete over.copy; over.claudeLink = async () => 'fill'; await clOpen({ text: '짧은 글', cwd: '/h' }); const d136 = [tx('#cl-go'), /채워진 채로/.test(tx('#cl-how'))]; calls.length = 0; await press('#cl-go'); d136.push(calls.map((c) => c[0]).filter((x) => /copy|claudeOpen/.test(x)).join('+')); over.claudeLink = async () => true;
    ok('U136', '긴 글: 채워진다고 하지 않고, 누르면 글을 먼저 복사한 뒤 열며 ⌘V로 붙여 넣으라고 함. 복사하지 못하면 열지 않음. 짧은 글은 전처럼(클립보드를 건드리지 않음)', a136[0] === 'Claude Code에 붙여 넣기' && /⌘V/.test(a136[1]) && !/채워진 채로/.test(a136[1]) && a136[2] === '복사하고 Claude Code 열기' && !a136[3] && a136[4] === '긴 글' && b136[0] === 'copy,claudeOpen' && !b136[1] && /⌘V/.test(b136[2]) && !c136[0] && c136[1] && c136[2] && d136.join() === 'Claude Code 열기,true,claudeOpen', [a136, b136, c136, d136]);
    { const said1 = new RegExp(APP_SAID_SRC, 's'); const old = rv; const K = { text: '옛 줄', file: '/h/a.md', line: 3, project: 'p', gone: false };
      gv = { ...GV, causes: [C('block|z', { title: 'z', s: 900, x: 900 }), C('rewrite|z', { title: 'z', s: 900, x: 900 }), C('hook|settings:Kiwi', { owner: 'settings:Kiwi', s: 860, x: 850 }), C('wait|', { kind: 'wait', s: 818, x: 817, n: 5 }), C('hook|settings/a.py', { owner: 'settings/a.py', s: 800, x: 800 })] }; await load();
      const asks = [...GV.causes, ...GN.causes].map(gnAsk).concat([rpAsk(G1), rpAsk({ ...G1, scope: 'project' }), rpAsk({ ...G1, like: K }), onlyAsk({ name: 'mega', id: 'mega@m', projects: ['/a'] }), onlyAsk({ name: 'mega', projects: ['/a', '/b'] })]);
      const miss = asks.filter((t) => !said1.test(t));
      ok('U137', '앱이 만드는 맡길 말은 모두 엔진이 "앱이 만든 글"로 알아봄(친 말로 세지 않게)', asks.length >= 9 && !miss.length, miss);
      go('time'); const list = tx('#gn-list'), small = tx('#gn-small'); gv.causes[3] = { ...gv.causes[3], ruled: true }; gv.changes = [{ ...M, key: 'wait|', name: '', auto: true, old: 5400, kind: 'mark' }]; await load(); go('time'); const l2 = tx('#gn-list'), c2 = tx('#gn-changes');
      ok('U138', '"1분 넘게" 규칙을 넣었으면 더 줄일 것에서 빠지고 변경 내역에 나옴(표시 삭제 없음). 바꾸기 전에 연 창에서 일한 시간은 뺐다고만 하고, 도는 기록이 없으니 닫으라고 하지 않음', /친 말이 명령/.test(list) && !/친 말이 명령/.test(l2) && !/친 말이 명령/.test(tx('#gn-small')) && /규칙 넣음: 오래 걸리는 명령은 뒤에서/.test(c2) && !/표시 삭제/.test(c2) && /바꾸기 전에 연/.test(tx('#gn-wait')) && /1시간 30분/.test(tx('#gn-wait')) && !/닫고/.test(tx('#gn-wait')) && !document.querySelector('#gn-wait [data-reopen]'), [list, l2, c2]);
      { const V = (cause, lost, start) => ({ act: 40000, lost, cause, n: 0, start }), O = (name, o) => ({ ...M, id: name, kind: 'off', name, key: null, day: '2026-12-26', state: 'ok', left: 0, others: 3, before: V(null, 38, null), after: V(null, 5, null), words: { cause: null, lost: 'less', start: null }, ...o });
        const big = O('mega', { key: 'hook|plugin:mega', ran: true, old: 7200, before: V(12.2, 38, null), after: V(0.2, 2, null), words: { cause: 'less', lost: 'less', start: null } }), keepGv = gv, keepRv = rv, keepKp = KP;
        gv = { ...DONE, causes: DONE.causes.concat(C('hook|plugin:aif', { owner: 'plugin:aif', s: 381, x: 16 }), C('rewrite|q', { title: 'q', s: 400, x: 120 })), changes: [big, O('p1'), O('p2'), O('other', { day: '2026-12-20' })] }; rv = null; await load(); go('time');
        const cs = [...document.querySelectorAll('#gn-after .rp')].map((x) => x.textContent), sm = tx('#gn-small');
        ok('U211', '같은 날 끈 플러그인은 한 칸에: 만들던 것·앞뒤 값은 있는 것만, 설명은 한 번만. 다른 날 끈 것은 따로', cs.length === 2 && /플러그인 3개 끔/.test(cs[0]) && /mega: 최근 30일에 만들던 것: 막힘 1시간 47분/.test(cs[0]) && /12\.2분0\.2분줄었습니다/.test(cs[0]) && /아님: p1, p2/.test(cs[0]) && /옛 창에서 돌던 2시간/.test(cs[0]) && /1가지 더 있어/.test(cs[0]) && cs[0].split('앞뒤 2주').length === 2 && /other 플러그인 끔/.test(cs[1]), cs);
        ok('U212', '같은 폴더의 대화가 모자라면 열 때 읽는 양의 숫자를 내지 않고 까닭을 말함', cs.every((t) => /같은 폴더에서 연 대화가 모자라/.test(t) && !/토큰/.test(t)), cs);
        ok('U213', '작은 원인은 다른 훅과 겹친 시간을 뺀 값으로, 1분이 안 되면 적지 않음', /“q” 2분/.test(sm) && !/aif/.test(sm), sm);
        gv = { ...gv, changes: [O('p1', { before: V(null, 38, 70000), after: V(null, 5, 60000), words: { lost: 'less', start: 'less' } }), O('p2', { before: V(null, 38, 70000), after: V(null, 5, 60000), words: { lost: 'less', start: 'less' } })] }; await load(); go('time'); const st = tx('#gn-changes');
        ok('U214', '열 때 읽는 양은 함께 끈 것에 한 번만', st.split('7.0만 토큰').length === 2 && !/모자라/.test(st), st);
        const auto = { ...M, key: 'wait|', name: '', auto: true, kind: 'mark', day: '2026-12-26', state: 'ok', before: V(2.9, 37, null), after: V(0, 2, null), words: { cause: 'less', lost: 'less', start: null } }, free = async (last, n) => { gv = { ...GV, causes: [C('wait|', { kind: 'wait', ruled: true, last })], changes: [{ ...auto, after: { ...auto.after, n } }] }; await load(); KP = { ...(keepKp || {}), rules: [{ key: 'bg|', kind: 'bg', name: '뒤에서', text: 'x', state: 'some', week: [59, 18], before: [174, 266], after: [59, 18] }] }; renderGains(); return tx('#gn-changes'); };
        const f1 = await free('2026-12-23', 0), f2 = await free('2026-12-27', 0), f3 = await free('2026-12-23', 1);
        ok('U215', '규칙을 어겼는데 잃은 시간이 0인 까닭을 말함. 기다린 기록이 하나라도 있으면 말하지 않음', /어긴 18번은 명령이 도는 동안 말을 치지 않으셔서/.test(f1) && !/치지 않으셔서/.test(f2 + f3), [f1, f2, f3]);
        KP = keepKp; gv = keepGv; rv = keepRv; await load(); go('time'); }
      ok('U139', '훅을 넣은 앱의 이름을 말하고, 맡길 말에도 들어감', /Kiwi 앱이 내 설정에 넣은 훅/.test(l2) && /Kiwi 앱이 내 설정에 넣은 훅/.test(gnAsk(GN.causes[2])) && /내 설정에 넣은 “a\.py” 훅/.test(l2), l2);
      over.gains = async (op, k) => { calls.push(['gains', op, k]); return { ok: true, view: { ...gv, causes: gv.causes.map((c) => (c.key === k ? { ...c, keep: true } : c)) } }; }; gv.causes = [gv.causes[2]]; await show(PN([], { targets: TG }), SM, VS); go('home'); const h1 = tx('#h-one'); calls.length = 0; await press([...document.querySelectorAll('#h-one button')].find((b) => b.textContent === '그대로 두기') ? '#h-one [data-act="1"]' : '#h-one button'); const h3 = tx('#h-one'); delete over.gains;
      ok('U140', '홈에서 바로 "그대로 두기"로 하면 다시 권하지 않음', /Kiwi/.test(h1) && /그대로 두기/.test(h1) && calls.some((c) => c[0] === 'gains' && c[1] === 'keep' && c[2] === 'hook|settings:Kiwi') && !/Kiwi/.test(h3), [h1, calls, h3]);
      rv = { ...RV, at: '2026-12-10T00:00:00+00:00', made: '2026-12-10T00:00:00+00:00', groups: [{ ...G1, added: '2026-12-10T00:00:00+00:00', file: '/h/a.md', near: { file: '/h/a.md', line: 3, text: '다듬은 <b>문장</b>', project: 'p' }, like: { ...K, gone: true } }] }; await load(); go('repeats'); const n1 = tx('#rp-list');
      ok('U141', '문장을 다듬어 넣은 규칙: 실제로 들어간 글과 자리를 보이고, 또 넣으라고 하지 않으며, 아니라고 할 수 있음', /다듬은 <b>문장<\/b>/.test(n1) && /p · a\.md 3번째 줄/.test(n1) && /다듬어 넣은 것으로 봤습니다/.test(n1) && !/Claude Code로 넣기/.test(n1) && !/아직 규칙 파일에 없습니다/.test(n1) && /다른 규칙으로 표시/.test(n1), n1);
      rv = old; gv = { ...GV }; await load(); }
    ok('U129', '열 수 없는 PC: 여는 단추 없이 복사와 까닭. 여는 데 실패하면 창을 닫지 않고 까닭을 말함. Esc로 닫힘', !a129[0] && a129[1] && /복사/.test(a129[2]) && a129[3] === 'cl-copy' && b129.includes('copy') && !b129.includes('claudeOpen') && c129[0] && /까닭/.test(c129[1]) && !d129 , [a129, b129, c129, d129]);
    go('home'); let sn = []; over.since = async () => sn; clAway = false; gv = null; await show(PN([], { targets: TG }), SM, VS); go('work'); sn = [{ t: 'off', name: 'mega' }]; window.dispatchEvent(new Event('focus')); await tick(); const a130 = [!!task('since'), vis('#note2')];
    await clOpen({ text: 'x', cwd: '/h' }); await press('#cl-go'); keepSet('homeLater', { since: Date.now() }); window.dispatchEvent(new Event('focus')); await tick(); const b130 = [vis('#note2'), tx('#note2')]; document.querySelector('#note2').click(); const c130 = [h2(), tx('#h-one')]; go('work'); window.dispatchEvent(new Event('focus')); await tick(); const d130 = vis('#note2');
    ok('U130', 'Claude Code를 열고 돌아오면 바뀐 것을 저절로 알아보고 다시 검사를 권함(열지 않았으면 보지 않고, 같은 것을 두 번 알리지 않음)', !a130[0] && !a130[1] && b130[0] && /바뀐 것이 있습니다/.test(b130[1]) && /나아졌는지/.test(c130[0]) && /mega 플러그인을 끔/.test(c130[1]) && !d130, [a130, b130, c130, d130]); over.since = async () => []; clAway = false; localStorage.removeItem('homeLater');
    const nav = [...document.querySelectorAll('.side a')].filter((a) => !a.hidden).map((a) => a.querySelector('span').textContent); const tabs = [...document.querySelectorAll('#ctabs a')].map((a) => a.dataset.s); const tb = tabs.map((t) => { document.querySelector(`#ctabs a[data-s=${t}]`).click(); return document.querySelector(`#${t}`).classList.contains('on') && vis('#ctabs') && document.querySelector('.side a.on').dataset.s === 'check' && document.querySelectorAll('#ctabs a.on').length === 1; }); go('home');
    ok('U131', '메뉴는 여덟, 검사 결과 아래에 요약·개선 항목·플러그인·검사 기록·숨김 항목이 모두 있고 다른 화면에서는 탭이 없음', nav.join() === '홈,규칙 관리,문서 관리,시간 분석,작업 기록,검사 결과,의견,설정' && tabs.join() === 'check,result,plugs,history,ignore' && tb.every(Boolean) && !vis('#ctabs'), [nav, tabs, tb]);
    // 이름의 기준(0.18.2): 메뉴·탭·제목·접은 칸·표의 이름은 명사. 풀어 쓴 말(~기, ~것, ~한 일, ~나?)을 쓰지 않는다
    { const nm = [...document.querySelectorAll('.side a, .ctabs a, main h2:not(#h-one h2), main h3:not(article h3), h1.lab, summary, main th, .sheet h3, .steps li')].map((x) => { const y = x.cloneNode(true); y.querySelectorAll('.muted, .c').forEach((z) => z.remove()); return y.textContent.trim(); }).filter(Boolean);
      const odd = nm.filter((x) => /(기|것|일|나|까|요|다|음)[?.]?$/.test(x) && !/(필요|추가일|붙여 넣기)$/.test(x));
      ok('U152', '메뉴·탭·제목의 이름이 모두 명사(풀어 쓴 말 없음)', nm.length > 40 && !odd.length, [nm.length, odd, nm]); }
    // 예전 버전에서 고친 주간 보고의 묶음 이름도 새 이름으로: 같은 묶음이 둘로 갈리지 않는다
    { const w0 = WK; WK = { weeks: [WT] }; const w = WT; Object.keys(wkAll).forEach((k) => delete wkAll[k]); const st = wkSt(w); st.text = '머리\n\n[그 밖에 한 일]\n- 옛 일'; const t = wkText(w); WK = w0;
      ok('U153', '예전에 고친 글의 묶음 이름을 새 이름으로', t.includes('[기타 작업]\n- 옛 일') && !t.includes('그 밖에 한 일'), t); }
    await show(PN([R(1, 3), R(2, 4)], { targets: TG }), SM, VS); go('result'); const a132 = [document.querySelectorAll('#rows .item').length, tx('#rows')]; await press('#gray-open'); const b132 = document.querySelectorAll('#rows .item').length; grayOpen = false; await show(PN([R(1, 3), R(3, 1)], { targets: TG }), SM, VS); const c132 = document.querySelectorAll('#rows .item').length; await show(PN([R(1, 3)], { targets: TG }), SM, VS); setFilter('gray'); const d132 = document.querySelectorAll('#rows .item').length; setFilter('all');
    ok('U132', '조치·확인할 것이 없으면 참고는 접어 두고 고치지 않아도 된다고 하며, 그래도 보기·참고 탭·조치할 것이 있을 때는 보임', a132[0] === 0 && /참고 2건/.test(a132[1]) && /고치지 않아도 됩니다/.test(a132[1]) && b132 === 2 && c132 === 2 && d132 === 1, [a132, b132, c132, d132]);
    gv = DONE; await show(PN([], { targets: TG, ntr: 0, projects_dir: '~/.claude/projects', version: '0.8.0' }), { ...SM, only: OL }, VS); go('home'); const a134 = [vis('#h-win'), tx('#h-one'), homeTasks().length]; gv = null;
    ok('U134', '대화 기록을 찾지 못했으면 홈의 할 일은 그것 하나: 어디를 찾아봤는지와 다시 검사. 얻은 것을 말하지 않음', !a134[0] && /대화 기록을 찾지 못했습니다/.test(a134[1]) && a134[1].includes('~/.claude/projects') && /다시 검사/.test(a134[1]) && a134[2] === 1, a134);
    await show(PN([{ ...R(1, 0), title: '없는 파일을 가리켜요', where_short: 'shop · CLAUDE.md 2번째 줄', fails: 5 }], { targets: TG }), SM, VS); go('home'); const a135 = [h2(), tx('#h-one p')];
    ok('U135', '급한 할 일의 제목은 파일 이름이 아니라 무엇이 문제인지, 그 아래에 어디인지와 실패한 횟수', a135[0] === '없는 파일을 가리켜요' && /shop · CLAUDE\.md 2번째 줄/.test(a135[1]) && /5번 실패/.test(a135[1]), a135);
    go('home');
    // 방금 한 일이 먼저(0.18.1)
    { const DID = { text: '훅 1개 고침', better: true, off: [], from: '2026-12-27T18:57', fixed: [{ t: '고침: “느린” 훅', why: '한 번에 1.9초 → 0.06초' }, { t: '규칙으로 넣음: 결론부터' }] };
      gv = DONE; await show(PN([], { targets: TG }), SM, { ...VS, change: DID }); go('home'); const a = [vis('#h-win'), vis('#h-change'), tx('#h-change')];
      await show(PN([], { targets: TG }), SM, { ...VS, change: { ...DID, fixed: [], better: false, text: '변화 없음' } }); go('home'); const b = [vis('#h-win'), vis('#h-change')];
      gv = { ...DONE, changes: [{ ...M, state: 'ok', words: { cause: 'less' }, after: S0(1, 20, 1) }] }; await show(PN([], { targets: TG }), SM, { ...VS, change: DID }); go('home'); const c = [vis('#h-win'), vis('#h-change'), tx('#h-win')]; gv = null;
      ok('U150', '지난 검사 뒤 고친 훅·넣은 규칙이 홈 맨 위에 앞뒤 시간과 함께. 없으면 전처럼, 정말 좋아진 것이 있으면 그것과 한 칸에', !a[0] && a[1] && /2가지를 고쳤습니다/.test(a[2]) && /“느린” 훅 한 번에 1\.9초 → 0\.06초/.test(a[2]) && /결론부터/.test(a[2]) && b[0] && !b[1] && c[0] && !c[1] && /좋아졌습니다/.test(c[2]) && /2가지를 고치셨습니다/.test(c[2]), [a, b, c]);
      rv = { ...RV, at: '2026-12-05T00:00:00+00:00', groups: [null, ['shop']].map((only, i) => ({ ...G1, key: 'w' + i, only, added: '2026-12-06T00:00:00+00:00', file: '/h/CLAUDE.md' })).concat({ ...G1, key: 'w9', only: null }) }; await load(); const w = [...document.querySelectorAll('#rp-list h3 .muted')].map((x) => x.textContent); rv = null;
      ok('U151', '넣은 규칙이 어디에 적용되는지: 모든 프로젝트인지, 한 프로젝트뿐인지', w.join('|') === '3번|3번 · 모든 프로젝트에 적용|3번 · shop에서만 적용', w); }
    // 요약이 서로 어긋나지 않게(0.18.3)
    { localStorage.removeItem('homeLater'); rv = null; const OPT = { ...SM, start: 63000, start_word: '무거움', days: 30, badge: '정리 권장', todo: ['big 켜 둘지 검토 — 쓰는 것', '실리지만 안 부른 것 6개 정리(선택) — 이름은 진단서에'] };
      const before = (a, b) => !!(document.querySelector(a).compareDocumentPosition(document.querySelector(b)) & Node.DOCUMENT_POSITION_FOLLOWING);
      gv = { ...DONE, causes: DONE.causes.slice(0, 2), changes: DONE.changes.map((c) => ({ ...c, state: 'wait', left: 9000, old: 0 })) }; await show(PN([R(1, 3)], { targets: TG }), OPT, VS); go('home'); const a = [h2(), tx('#h-one'), tx('#h-now .lab'), homeTasks().length, before('#h-now', '#h-win'), document.querySelector('#h-one').className];
      await show(PN([R(1, 1)], { targets: TG }), OPT, VS); go('home'); const b = [h2(), tx('#h-now .lab'), before('#h-win', '#h-now'), document.querySelector('#h-one').className];
      ok('U154', '골라서 할 정리만 있으면 홈은 할 일이 없다고 먼저 말하고(급한 것·확인할 것 0건, 정리는 검사 결과에), 할 일이 있으면 그 일을 보임', a[0] === '지금 할 일이 없습니다' && /급한 것 0건, 확인할 것 0건/.test(a[1]) && /정리 2가지는 검사 결과/.test(a[1]) && !/big/.test(a[1]) && !/한 달/.test(a[1]) && a[2] !== '추천 작업' && a[3] === 0 && a[4] && a[5].includes('calm') && b[0] === '제목1' && b[1] === '추천 작업' && b[2] && !b[3].includes('calm'), [a, b]);
      const mon = wkMonday(); const TR2 = { by: 'week', from_day: '2026-11-23', word: 'less', rows: [{ at: '2026-11-23', start: 65000, n: 9, lost: 30, act: 9e4, changes: [] }, { at: mon, start: 56000, n: 9, lost: 30, act: 9e4, changes: [{ kind: 'mark', name: '느린', key: 'hook|settings/느린', auto: false, edit: 'fix' }] }] };
      gv = { ...DONE, trend: TR2 }; await show(PN([R(1, 3)], { targets: TG }), OPT, VS); go('check'); const n1 = tx('#h-nums'); go('history'); const tr = tx('#tr-body'); gv = null; await load(); go('check'); const n2 = tx('#h-nums');
      gv = { ...DONE, trend: { ...TR2, rows: [TR2.rows[0], { ...TR2.rows[1], start: null }] } }; await load(); const n3 = tx('#h-nums');
      ok('U155', '열 때 읽는 양은 검사 기록과 같은 최근 값으로, 어느 때 값인지와 처음 값을 함께. 추이가 없으면 최근 30일의 값이라고 적고, 이번 주 기록이 모자라면 그 주를 이번 주라 하지 않음', /5\.6만/.test(n1) && /이번 주/.test(n1) && /11월 23일 주에는 6\.5만/.test(n1) && !/6\.3만/.test(n1) && /5\.6만/.test(tr) && /6\.3만/.test(n2) && /최근 30일/.test(n2) && !/이번 주/.test(n3), [n1, n2, n3]);
      ok('U156', '변화 추이의 변경 내역에 고친 훅의 이름', /내 설정에 넣은 “느린” 훅을 고침/.test(tr) && !/훅을 기다림/.test(tr), tr);
      { const vis = (q) => { const e = document.querySelector(q); return !!e && e.checkVisibility(); };
      gv = null; grayOpen = false; await show(PN([R(1, 3), R(2, 4)], { targets: TG }), OPT, VS); go('result'); setFilter('all'); const z = [tx('#r-top b'), vis('.detail'), vis('#ai-btn'), vis('.lhead .tabs'), vis('#gray-open')]; await press('#gray-open'); const y = [vis('.detail'), vis('.lhead .tabs'), document.querySelectorAll('#rows .item').length]; grayOpen = false;
      await show(PN([], { targets: TG }), OPT, VS); const x0 = [vis('.detail'), tx('#rows')]; await show(PN([R(1, 1)], { targets: TG }), OPT, VS); const x = [vis('.detail'), vis('#ai-btn'), vis('.lhead .tabs')];
      ok('U157', '고칠 항목이 없으면 그 말을 크게, 빈 오른쪽 칸·누를 수 없는 단추·건수 탭은 없음. 참고를 열거나 고칠 항목이 있으면 다시 나옴', /^고칠 항목이 없습니다/.test(z[0]) && !z[1] && !z[2] && !z[3] && z[4] && y[0] && y[1] && y[2] === 2 && !x0[0] && x.every(Boolean), [z, y, x0, x]); }
      gv = { ...DONE, changes: DONE.changes.concat([{ ...M, id: 'p1', kind: 'off', name: 'p1', key: null, day: '2026-12-26', state: 'wait', left: 9000, old: 6000 }, { ...M, id: 'k', kind: 'mark', auto: true, name: '', key: 'wait|', day: '2026-12-27', state: 'wait', left: 10800, old: 0, others: 2 }]).map((c) => ({ ...c, state: 'wait', left: c.left || 9000, old: 6000, ran: c.kind === 'off' })) };
      rv = { ...RV, at: '2026-12-05T00:00:00+00:00', groups: [1, 2, 3].map((i) => ({ ...G1, key: 'q' + i, added: '2026-12-06T00:00:00+00:00', file: '/h/CLAUDE.md' })) }; await load(); go('time');
      const t = document.querySelector('#time').innerText, times = (s, q) => s.split(q).length - 1; go('repeats'); const r = document.querySelector('#repeats').innerText; go('time'); const w = tx('#gn-wait'); gv = { ...DONE, changes: [] }; rv = null; await load(); const w0 = vis('#gn-wait'); gv = null; await load();
      ok('U158', '되풀이되는 안내는 한 번만: 옛 창·다시 검사 안내는 변경 내역 맨 위에, 규칙 확인 안내는 목록 맨 위에. 칸에는 남은 시간만', times(t, '새로 여세요') === 1 && times(t, '다시 검사하면') === 1 && /1시간 40분/.test(w) && times(t, '효과 확인 중') >= 3 && /2시간 30분/.test(t) && /나누지 못합니다/.test(w) && times(r, '며칠 쓴 뒤') === 1 && times(r, '확인 전') === 3 && !w0, [t, r]); }
    // 고친 것을 이름으로
    const FX = { text: '개선 항목 5건 → 1건', better: true, from: '2026-12-20T10:00', fixed: [{ t: 'mega 플러그인을 끔' }, { t: '고침: <b>x</b>', why: '계정' }, { t: 'c' }, { t: 'd' }] };
    await show(P([R(1, 1)]), {}, { change: FX }); const t104 = tx('#h-change'), n104 = document.querySelectorAll('#h-change li').length, b104 = !!document.querySelector('#h-change li b');
    await show(P([R(1, 1)]), {}, { change: { ...FX, fixed: [], text: '변화 없음', better: false } });
    ok('U104', '고친 것을 이름으로 셋까지와 나머지 수, 이름 속 태그는 글자로. 고친 것이 없으면 한 줄', /4가지를 고쳤습니다/.test(t104) && /그 밖에 1가지/.test(t104) && n104 === 4 && !b104 && /변화 없음/.test(tx('#h-change')) && !/고쳤습니다/.test(tx('#h-change')), [t104, tx('#h-change')]);
    }
    { // 규칙 지킴
      const PL = { format: PLAN_FORMAT, version: '0.0.0', now: '2026-12-28T09:00', ntr: 5, rows: [], targets: [], days: 30 };
      const st0 = base.state; const s1 = await st0(); base.state = async () => ({ ...s1, version: '0.0.0', plan: { ...PL } });
      const R0 = { key: 'cut|', kind: 'cut', what: '', name: '자른 출력 뒤 커밋 금지', text: '출력을 자른 채 <b>커밋</b>하지 않는다', file: '/h/CLAUDE.md', line: 3, dirs: null, only: false, ex: [{ at: '2026-12-27T01:00:00+00:00', project: 'shop', text: 'npm test | tail && git commit' }], week: [115, 16], state: 'some', added: null, before: null, after: null, weeks: [[0, 0], [0, 0], [0, 0], [0, 0], [9, 1], [30, 4], [22, 12], [115, 16]], can: 'stop', caught: 33, on: false, blocked: 0 };
      const R1 = { ...R0, key: 'ko|', kind: 'ko', name: '한국어로 답하기', text: '답은 한국어로', ex: [], week: [25, 0], state: 'good', added: '2026-12-15T00:00:00+00:00', before: [825, 422], after: [25, 0], caught: 422 };
      const R2 = { ...R0, key: 'pr|', kind: 'pr', name: 'PR 뒤 병합 확인', week: [1, 0], state: 'wait', can: '', ex: [] };
      let kv2 = { made: '2026-12-28T00:00:00+00:00', lines: 124, rules: [R0, R1, R2], tidy: [{ kind: 'clash', what: 'npm publish', a: { file: '/h/CLAUDE.md', line: 1, text: '쓰지 않는다' }, b: { file: '/h/b.md', line: 4, text: '쓴다' } }], wired: [], guard: '/g/guard.py', settings: '/h/.claude/settings.json', hooks: { Stop: [{ hooks: [{ type: 'command', command: 'x' }] }] } };
      over.keepView = async () => kv2;
      await load(); go('home');
      const h = tx('#h-kp'), times = (t, q) => t.split(q).length - 1;
      ok('U170', '홈 첫 줄: 셀 수 있는 규칙 중 지켜진 수(아직 모르는 것은 빼고 말함)와 어긴 규칙', /이번 주 규칙 2개 중 1개가 지켜지고 있습니다/.test(h) && /자른 출력 뒤 커밋 금지: 131번 중 16번 어김/.test(h), h);
      ok('U171', '추천 작업에서 바로 켤 수 있고, 위에서 말한 횟수는 되풀이하지 않음', homeOne && homeOne.k === 'kp|cut|' && /어기는 순간 막을까요/.test(tx('#h-one')) && /막기 켜기/.test(tx('#h-one')) && /켜져 있었다면 33번/.test(tx('#h-one')) && !/16번/.test(tx('#h-one')) && times(tx('#home'), '16번 어김') === 1, [homeOne, tx('#h-one')]);
      { const was = kv2, sent = []; over.keep = async (op, k) => { sent.push([op, k]); kv2 = { ...kv2, rules: kv2.rules.map((r) => (r.key === k ? { ...r, on: true } : r)) }; return { ok: true, view: kv2 }; };
        kv2 = { ...was, wired: ['PreToolUse'] }; await load(); go('home'); document.querySelector('#h-one [data-act="-1"]').click(); await tick(20);
        const w1 = [sent.join(), vis('#cl-sheet'), vis('#note2') && tx('#note2'), !!kpTask(), document.querySelector('#home').classList.contains('on')];
        ok('U187', '홈의 켜기: 장치가 걸려 있으면 그 자리에서 켜지고, 홈에 머문 채 켰다고 알리며, 할 일에서 빠짐', w1[0] === 'on,cut|' && !w1[1] && /켰습니다/.test(w1[2]) && !w1[3] && w1[4], w1);
        document.querySelector('#note2').hidden = true; kv2 = was; await load(); go('home'); document.querySelector('#h-one [data-act="-1"]').click(); await tick(20);
        const w2 = [vis('#cl-sheet'), tx('#cl-text').includes('/h/.claude/settings.json'), tx('#h-one')]; document.querySelector('#cl-x').click(); await tick();
        ok('U188', '홈의 켜기: 처음이면 장치를 거는 확인 창이 뜨고, 걸리기 전에는 마저 켜라고 함', w2[0] && w2[1] && /마저 켤까요/.test(w2[2]) && !vis('#note2'), w2);
        over.keep = async () => ({ ok: false, busy: true }); kv2 = was; await load(); go('home'); document.querySelector('#h-one [data-act="-1"]').click(); await tick(20);
        ok('U189', '홈의 켜기가 안 되면 까닭을 홈에서 말함', vis('#note2') && /실행 중/.test(tx('#note2')), tx('#note2'));
        document.querySelector('#note2').hidden = true; delete over.keep;
        // 최근에 지켜지는 규칙
        const M = { ...R0, state: 'mend', last: '2026-12-24T03:00:00+00:00', run: 29 };
        kv2 = { ...was, rules: [M, R1, R2] }; await load(); go('home'); const hm = tx('#h-kp');
        ok('U190', '최근에 지켜지는 규칙: 지켜지는 것으로 세고, 언제부터 몇 번인지 말하고, 막으라고 권하지 않음', /규칙 2개가 모두 지켜지고 있습니다/.test(hm) && /12월 24일 뒤로 29번 모두 지킴/.test(hm) && /34% → 0%/.test(hm) && !/16번/.test(hm) && !kpTask(), [hm, kpTask()]);
        go('repeats'); const cm = document.querySelector('#kp-list .kp[data-key="cut|"]');
        ok('U191', '카드에도 같은 말, 막기는 흐린 단추로만', /나아짐/.test(cm.textContent) && /12월 24일 뒤로 29번 모두 지킴/.test(cm.textContent) && /막지 않아도 됩니다/.test(cm.textContent) && cm.querySelector('[data-kp=on]').classList.contains('g') && !!cm.closest('details') && !/33번 막았을/.test(cm.textContent), cm.textContent);
        kv2 = { ...was, rules: [{ ...M, only: true, kind: 'nocmd', name: '쓰지 않을 명령', what: 'npm publish', run: 900 }] }; await load(); const ho = tx('#h-kp');
        ok('U192', '하면 안 되는 일은 횟수 대신 어긴 적이 없다고 함', /12월 24일 뒤로 어기지 않음/.test(ho) && !/900번/.test(ho), ho);
        // 이미 있고 지켜지는 규칙은 또 넣으라고 하지 않는다(0.19.3)
        { const ov9 = over.repeatsView, g9 = { key: 'n1', title: '영어로 답함', rule: '답은 한국어로 쓴다', scope: 'account', hidden: false, n: 4, said: [], after: 0, checked: 0, added: null, file: null };
          over.repeatsView = async () => ({ asks: 40, new: 0, hints: [], at: '2026-12-26T00:00:00+00:00', made: '2026-12-26T00:00:00+00:00', groups: [g9] });
          const K9 = { ...R1, state: 'mend', last: '2026-12-24T03:00:00+00:00', run: 166, before: null, after: null, added: null, dirs: ['/w/bass'], same: ['n1'] };
          kv2 = { ...was, rules: [K9] }; await load(); go('home'); const a9 = homeTasks().map((x) => x.k), n9 = document.querySelector('#nav-rp') ? tx('#nav-rp') : ''; go('repeats'); const l9 = tx('#rp-list'), on9 = rpChosen().length;
          kv2 = { ...was, rules: [{ ...K9, state: 'bad' }] }; await load(); const b9 = homeTasks().map((x) => x.k);
          over.repeatsView = ov9;
          ok('U196', '이미 있고 지켜지는 규칙: 홈에서 넣으라고 하지 않고, 목록에서는 지켜지는 것과 어디에만 적용되는지 말하고, 미리 고르지 않음. 어기고 있으면 전처럼 권함', !a9.includes('repeats') && !on9 && /이미 있는 규칙이고 지켜지고 있습니다/.test(l9) && /166번 모두 지킴/.test(l9) && /bass에만 적용됩니다/.test(l9) && !/찾지 못했습니다/.test(l9) && b9.includes('repeats'), [a9, n9, on9, l9, b9]); }
        // 같은 규칙은 화면마다 같은 결과
        const B = { ...R0, key: 'bg|', kind: 'bg', name: '오래 걸리는 명령은 뒤에서', can: 'tell', week: [13, 2], before: [40, 60], after: [13, 2], added: '2026-12-26T00:00:00+00:00' }, ov = [over.repeatsView, over.gainsView];
        kv2 = { ...was, rules: [B, { ...R1, said: ['ko1'] }, R2] };
        const q9 = (key) => ({ key, title: key, rule: '규칙 글', scope: 'account', hidden: false, n: 3, said: [], after: 0, checked: 0, added: '2026-12-26T00:00:00+00:00', file: '/h/a.md' });
        over.repeatsView = async () => ({ asks: 40, new: 0, hints: [], at: '2026-12-26T00:00:00+00:00', made: '2026-12-26T00:00:00+00:00', groups: [q9('ko1'), q9('etc')] });

        over.gainsView = async () => ({ at: '2026-12-26T00:00:00+00:00', days: 30, from_day: '2026-11-26', act: 220800, lost: 0, causes: [], changes: [{ id: 'a', kind: 'mark', key: 'wait|', name: '', auto: true, day: '2026-12-26', state: 'wait', left: 10800, before: {}, after: {}, others: 0 }] });
        await load(); go('repeats'); const cards3 = [...document.querySelectorAll('#rp-list .rp')].map((x) => x.textContent), g3 = tx('#gn-changes');
        ok('U193', '반복 요청: 이미 센 규칙은 "확인 전"이 아니라 규칙 관리와 같은 수를, 세지 못하는 규칙만 확인 전', /34% → 0% 어김\(25번 중 0번\)/.test(cards3[0]) && !/확인 전/.test(cards3[0]) && /확인 전/.test(cards3[1]), cards3);
        ok('U194', '시간 분석: 규칙은 이미 센 수를 먼저, 기다릴 것은 아낀 시간뿐', /60% → 13% 어김\(15번 중 2번\)/.test(g3) && /아낀 시간은 효과 확인 중/.test(g3), g3);
        go('home'); const h4 = tx('#h-kp'); const kv4 = kv2; kv2 = { ...was, rules: [B, R2] }; await load(); const h5 = tx('#h-kp'), g5 = !!kpGain(); kv2 = kv4; await load();
        ok('U195', '홈: 어긴 규칙과 나아진 규칙에 같은 규칙이 두 번 나오지 않음', times(h4, '오래 걸리는 명령은 뒤에서') === 1 && g5 && times(h5, '오래 걸리는 명령은 뒤에서') === 1 && /15번 중 2번 어김/.test(h4) && /한국어로 답하기/.test(h4) && /어기면 바로 알려 줄까요/.test(kpTask().t), [h4, h5, kpTask()]);
        [over.repeatsView, over.gainsView] = ov; kv2 = was; await load(); go('home'); }
      document.querySelector('#h-kp button').click(); await tick();
      const cards = [...document.querySelectorAll('#kp-list .kp')];
      ok('U172', '지킴 현황: 어긴 규칙이 먼저 펼쳐지고 나머지는 접힘, 규칙 글 속 태그는 글자로', document.querySelector('#repeats').classList.contains('on') && cards.length === 3 && cards[0].dataset.key === 'cut|' && !cards[0].closest('details') && !!cards[1].closest('details') && !document.querySelector('#kp-list p b'), tx('#kp-list').slice(0, 300));
      ok('U173', '넣기 전과 넣은 뒤를 나란히, 넣은 날을 모르면 주마다', /넣기 전.*34%.*넣은 뒤.*0%/.test(cards[1].textContent) && /이번 주.*12%/.test(cards[0].textContent), cards.map((c) => c.textContent.slice(0, 200)));
      ok('U174', '미리 알 수 없는 규칙에는 막기 단추가 없음', !cards[2].querySelector('[data-kp=on]') && /세기만/.test(cards[2].textContent) && /33번 막았을/.test(cards[0].textContent), cards[2].textContent);
      { const was = kv2, B = { ...R0, key: 'bg|', kind: 'bg', name: '오래 걸리는 명령은 뒤에서', can: 'tell' }, c = (k) => [...document.querySelectorAll('#kp-list .kp')].find((x) => x.dataset.key === k).textContent;
        kv2 = { ...was, rules: [{ ...B, unsure: 3 }, R1] }; await load(); const a = c('bg|'), k = c('ko|'); kv2 = { ...was, rules: [B] }; await load(); const b = c('bg|'); kv2 = { ...was, rules: [{ ...B, unsure: 3, stale: true }] }; await load(); const o = c('bg|'); kv2 = was; await load();
        ok('U272', '뒤에서: 전에 세던 방법의 숫자에는 새로 세는 법을 붙이지 않고, 옛 숫자라고 밝힘', /전에 세던 방법의 숫자입니다\. 다시 검사하면 바뀝니다/.test(o) && !/1분 넘게 걸린 명령만|모르는 3번/.test(o) && !/전에 세던/.test(a + b), o);
        ok('U270', '뒤에서: 무엇을 세고 무엇을 세지 않았는지 밝히고, 모르는 것이 있을 때만 몇 번 뺐다고 함', /1분 넘게 걸린 명령만 셉니다/.test(a) && /걸린 시간을 모르는 3번은 뺐습니다/.test(a) && /하위 에이전트/.test(a) && /1분 넘게 걸린 명령만/.test(b) && !/모르는/.test(b) && !/1분 넘게/.test(k), [a, b, k]); }
      ok('U182', '지켜지는 규칙에는 막기를 권하지 않고, 넣기 전의 횟수로 겁주지 않음', /막지 않아도 됩니다/.test(cards[1].textContent) && !/422번/.test(cards[1].textContent.replace(/1,247번 중 422번/, '')) && cards[1].querySelector('[data-kp=on]').classList.contains('g'), cards[1].textContent);
      ok('U183', '홈에 규칙을 넣어 줄어든 것 하나', /한국어로 답하기: 34% → 0% 어김/.test(h) && /25번 중 0번/.test(h), h);
      { const was = kv2, Z = [[0, 0], [0, 0], [0, 0], [0, 0]], z8 = Z.concat(Z);
        const N = { ...R0, week: [0, 0], weeks: z8, ex: [], caught: 0 };
        kv2 = { ...kv2, rules: [{ ...N, key: 'test|', kind: 'test', name: '커밋 전 시험', state: 'wait', can: '' }, { ...N, key: 'nofile|a', kind: 'nofile', what: 'a', name: '고치지 않을 파일', only: true, state: 'good', week: [40, 0], weeks: Z.concat([[9, 0], [9, 0], [9, 0], [40, 0]]) },
          { ...N, key: 'ask|screencapture', kind: 'ask', what: 'screencapture', name: '먼저 묻기', only: true, state: 'use', can: 'ask', week: [90, 2], weeks: Z.concat([[9, 1], [9, 0], [9, 0], [90, 2]]), caught: 3, ex: R0.ex }] };
        await load(); const c = (k) => [...document.querySelectorAll('#kp-list .kp')].find((x) => x.dataset.key.startsWith(k)), a = c('test'), f = c('nofile'), q = c('ask');
        ok('U184', '그릴 것이 없으면 빈 막대 대신 한 줄', !a.querySelector('.kb') && /아직 모릅니다/.test(a.textContent) && !f.querySelector('.kb') && /한 번도 어기지 않았습니다/.test(f.textContent), [a.textContent, f.textContent]);
        ok('U185', '먼저 묻기: 쓴 횟수만 말하고 지켜졌다고 세지 않음, 묻기를 켤 수 있음', /횟수만 셈/.test(q.textContent) && /이번 주.*2번/.test(q.textContent) && /묻기 켜기/.test(q.textContent) && /3번 물었을/.test(q.textContent) && /쓴 곳 보기/.test(q.textContent) && !q.closest('details') && /이번 주 규칙 1개가 모두 지켜지고 있습니다/.test(tx('#h-kp')), [q.textContent, tx('#h-kp')]);
        kv2 = { ...kv2, rules: [{ ...R1, after: [3, 0], week: [30, 0] }] }; await load(); const g1 = kpGain(); kv2 = { ...kv2, rules: [{ ...R1, before: [90, 10], after: [95, 5] }] }; await load();
        ok('U186', '넣은 뒤 기록이 적거나 조금만 줄었으면 효과라고 하지 않음', !g1 && !kpGain() && !document.querySelector('#h-kp .kwin'));
        kv2 = was; await load(); }
      const cards2 = [...document.querySelectorAll('#kp-list .kp')];
      over.keep = async (op, k) => { kv2 = { ...kv2, rules: kv2.rules.map((r) => (r.key === k ? { ...r, on: op === 'on' } : r)) }; return { ok: true, view: kv2 }; };
      cards2[0].querySelector('[data-kp=on]').click(); await tick(20);
      const t = tx('#cl-text');
      ok('U175', '처음 켜면 설정에 걸 내용을 채운 Claude Code 확인 창이 뜨고, 걸리기 전에는 켜졌다고 하지 않음', vis('#cl-sheet') && t.includes('/h/.claude/settings.json') && t.includes('"Stop"') && /먼저 보여 줘/.test(t) && /아직 Claude Code 설정에 걸리지 않아/.test(tx('#kp-list')) && !/막기 켜짐/.test(tx('#kp-list')), t);
      ok('U176', '앱이 만든 글은 사람이 한 말로 세지 않음', new RegExp(APP_SAID_SRC, 's').test(t) && new RegExp(APP_SAID_SRC, 's').test(kpTidyAsk(KP.tidy[0])), kpTidyAsk(KP.tidy[0]));
      document.querySelector('#cl-go').click(); await tick(20);
      kv2 = { ...kv2, wired: ['PreToolUse', 'PostToolUse', 'Stop'] }; window.dispatchEvent(new Event('focus')); await tick(20);
      ok('U177', '돌아왔을 때 걸렸으면 켜짐이라고 하고, 할 일에서 빠짐', /걸린 것을 확인했습니다/.test(tx('#kp-msg')) && /막기 켜짐/.test(tx('#kp-list')) && !kpTask(), [tx('#kp-msg'), kpTask()]);
      const c2 = [...document.querySelectorAll('#kp-list .kp')].find((x) => x.dataset.key === 'ko|'); calls.length = 0; c2.querySelector('[data-kp=on]').click(); await tick(20);
      ok('U178', '한 번 건 뒤에는 앱에서 바로 켜짐(Claude Code를 다시 열지 않음)', !vis('#cl-sheet') && /지금부터 동작합니다/.test(tx('#kp-msg')), tx('#kp-msg'));
      ok('U179', '규칙 정리: 부딪히는 두 줄과 정리 단추', /부딪힘/.test(tx('#kp-tidy')) && document.querySelectorAll('#kp-tidy [data-tidy]').length === 1);
      kv2 = { ...kv2, rules: [], tidy: [] }; await load();
      ok('U180', '셀 수 있는 규칙이 없으면 없다고 말함', /셀 수 있는 규칙이 아직 없습니다/.test(tx('#h-kp')) && /겹치거나 부딪히거나/.test(tx('#kp-tidy')), tx('#h-kp'));
      let on = false; over.auto = async (op) => { if (op === 'on') on = true; if (op === 'off') on = false; return { ok: true, on }; };
      await renderAuto(); const a0 = tx('#au-st'); document.querySelector('#au-btn').click(); await tick(); const a1 = tx('#au-st');
      over.auto = async () => ({ ok: true, on: true, quiet: true }); await renderAuto('on'); const a2 = tx('#au-msg');
      over.auto = async () => ({ ok: false, on: false, error: '까닭' }); await renderAuto('on');
      ok('U181', '자동 확인: 처음은 꺼짐, 켜면 켜짐, 알림이 막히면 허용할 곳, 못 켜면 까닭', /시스템 설정 → 알림/.test(a2) && a0 === '꺼짐' && a1 === '켜짐' && tx('#au-st') === '꺼짐' && /까닭/.test(tx('#au-msg')), [a0, a1, tx('#au-msg')]);
      { // 문서 관리(0.20.0)
        const B = (why, line, text, more) => ({ why, line, text, more: more || '' }), G = { path: '/h/.claude/CLAUDE.md', role: 'global', dir: null, repo: null, skip: false, why: 'place', lines: 5, chars: 436, long: false, bad: [], pick: null };
        const SH = { ...G, dir: '/h/w/shop', repo: '/h/w/shop' };
        const P = { ...SH, path: '/h/w/shop/CLAUDE.md', role: 'project', lines: 195, chars: 9913, long: true, bad: [B('hist', 77, '2026-09-03 <b>지적</b>'), B('both', 3, '한국어로 쓴다')] };
        const K = { ...SH, path: '/h/w/shop/.claude/skills/pay/SKILL.md', role: 'skill', bad: [B('hist', 9, 'x'), B('hist', 12, 'x')] };
        const L = { ...SH, path: '/h/w/shop/CLAUDE_deploy.md', role: 'loose', why: 'unread' }, H = { ...G, path: '/h/.claude/hooks/a.py', role: 'hook', bad: [1, 2, 3, 4].map((n) => B('hist', n, 'x')) };
        const Q = { ...G, path: '/h/w/api/CLAUDE.md', role: 'project', dir: '/h/w/api', repo: '/h/w/api', chars: 2231, long: true };
        const same = [{ key: 'same|1', text: '호출자를 본다', more: 'api, shop', at: [{ path: P.path, line: 4 }, { path: Q.path, line: 8 }], skip: false }];
        const kvD = kv2, kvD0 = R0; let dv = { made: '2026-12-28T00:00:00+00:00', limit: 1000, docs: [G, H, P, L, K, Q], same, done: null }; const sentD = [];
        kv2 = { ...kvD, rules: [], tidy: [], wired: [], place: { limit: null, limits: [1000, 3000, 5000], blocked: 0, said: 0 } };
        const flip = (keys, to) => { dv = { ...dv, docs: dv.docs.map((d) => (keys.includes(d.path) ? { ...d, skip: to } : d)), same: dv.same.map((x) => (keys.includes(x.key) ? { ...x, skip: to } : x)) }; };
        over.docsView = async () => dv; over.docs = async (op, a) => { sentD.push([op, a]); if (op === 'skip' || op === 'unskip') flip(a, op === 'skip'); if (op === 'role') dv = { ...dv, docs: dv.docs.map((d) => (d.path === a[0] ? { ...d, pick: a[1] } : d)) }; if (op === 'done') dv = { ...dv, done: null }; return { ok: true, view: dv }; };
        over.keep = async (op, a) => { sentD.push([op, a]); if (op === 'place') kv2 = { ...kv2, place: { ...kv2.place, limit: a || null } }; return { ok: true, view: kv2 }; };
        const gs = () => [...document.querySelectorAll('#dc-list .dcg > h3')].map((x) => x.textContent);
        await load(); go('docs'); const l = tx('#dc-list'), nD = tx('#nav-dc'), g0 = gs();
        ok('U197', '문서 관리: 프로젝트마다 한 묶음이고 규칙 문서가 어긋난 곳부터, 메뉴 숫자는 할 일 수. 문서마다 역할·있어야 할 것·갈 곳을 말하고, 글 속 태그는 글자로', nD === '4' && g0.length === 2 && /^shop이력 3줄전역에 있음 1줄$/.test(g0[0]) && /^모든 프로젝트이력 4줄$/.test(g0[1]) && /정리할 곳이 4가지/.test(tx('#dc-top')) && /문서 6개를 봤습니다/.test(tx('#dc-top')) && /프로젝트 규칙 1개에서 2줄 · skill 1개에서 2줄 · 읽히지 않는 문서 1개/.test(l) && /이 프로젝트에서만 지킬 것/.test(l) && /이력 문서로 옮기고 규칙만 남기기/.test(l) && /전역 규칙에 이미 있으니/.test(l) && /상한 1,000자를 넘습니다/.test(l) && !document.querySelector('#dc-list td b') && /확인할 것이 없는 문서 1개/.test(l), [nD, g0, l]);
        const lg = document.querySelector('#dc-list .dcl'), sm = document.querySelectorAll('#dc-list .dcs');
        ok('U202', '겹친 규칙은 한 번만 어느 프로젝트에 있는지와 함께, 길기만 한 문서는 그 뒤에 접어서', sm.length === 1 && (tx('#dc-list').match(/호출자를 본다/g) || []).length === 1 && /api, shop/.test(sm[0].textContent) && lg && !lg.open && /api CLAUDE\.md/.test(lg.querySelector('summary').textContent) && lg.querySelectorAll('.dc').length === 1 && !!(sm[0].compareDocumentPosition(lg) & 4), [sm.length, lg && lg.textContent]);
        await press('#dc-list .dcs [data-dg=same]'); const sa = tx('#cl-text'); clClose();
        const t = dcTask(); await press('#dc-list .dcg [data-dg=tidy]'); const a = [sentD.map((x) => x[0]).join(), sentD[0] && sentD[0][1], tx('#cl-at'), tx('#cl-text')]; clClose();
        ok('U198', '정리: 사본을 먼저 남기고 그 프로젝트 폴더에서 엶. 한 문서씩, 판정이 먼저이고 확인 뒤 옮기며, 길이는 마지막. 읽히지 않는 문서는 넣지 않음. 겹친 규칙은 도구가 넣은 파일이면 그대로', a[0] === 'snap' && a[1] === P.path && a[2] === '/h/w/shop' && a[3].indexOf('판정해서 표로') < a[3].indexOf('짧게 다듬어') && /문서 2개를 정리하려고 해. 한 문서씩/.test(a[3]) && /아직 고치지 마/.test(a[3]) && /전역 규칙\(~/.test(a[3]) && /이력: 77번째 줄/.test(a[3]) && /이력: 9, 12번째 줄/.test(a[3]) && !/CLAUDE_deploy/.test(a[3]) && /shop의 문서 2개를 정리할까요/.test(t.t) && /이력 3줄, 전역에 있음 1줄/.test(t.why) && /그대로 두자고/.test(sa) && /api\/CLAUDE\.md 8번째 줄/.test(sa), [a, t, sa]);
        await press('#dc-list .dc [data-dc=tidy]'); const one = tx('#cl-text'); clClose(); sentD.length = 0;
        await press('#dc-list .dcs [data-dg=sameskip]'); await press('#dc-list .dcl [data-dc=skip]'); const s1 = [tx('#nav-dc'), !!document.querySelector('#dc-list .dcs, #dc-list .dcl'), /목록에서 뺀 것 2개/.test(tx('#dc-list')), JSON.stringify(sentD)];
        await press('#dc-list [data-dc=unskip]'); await press('#dc-list [data-dg=unskip]'); const s2 = tx('#nav-dc'); sentD.length = 0;
        ok('U203', '문서 하나만 정리할 수도 있음. 목록에서 빼면 할 일 수에서 빠지고, 되돌리면 돌아옴', /shop\/CLAUDE.md 문서를 정리하려고 해/.test(one) && /77번째 줄: 이력/.test(one) && s1[0] === '2' && !s1[1] && s1[2] && s1[3] === JSON.stringify([['skip', ['same|1']], ['skip', [Q.path]]]) && s2 === '4', [one, s1, s2]);
        await press('#dc-list [data-dc=role][data-r=project]'); const r1 = [JSON.stringify(sentD[0]), !!document.querySelector('#dc-list [data-dc=link]')]; await press('#dc-list [data-dc=link]'); const r2 = tx('#cl-text'); clClose(); await press('#dc-list [data-dc=role][data-r=note]'); const r3 = [tx('#dc-list'), !!document.querySelector('#dc-list [data-dc=link]')];
        ok('U199', '읽히지 않는 문서: 역할을 사용자가 정하고, 규칙이면 연결을 맡기고, 안내·이력이면 확인할 것에서 빠짐', r1[0] === JSON.stringify(['role', [L.path, 'project']]) && r1[1] && /저절로 읽지 않고/.test(r2) && /프로젝트 규칙/.test(r2) && !/읽히지 않는 문서 1개/.test(r3[0]) && !r3[1], [r1, r2, r3]);
        const hk = () => homeTasks().map((x) => x.k), k0 = hk(), of = dcPlaceTask(); await of.act[1](); const k1 = [JSON.stringify(sentD.filter((x) => x[0] === 'place')), vis('#cl-sheet'), hk()]; clClose(); kv2 = { ...kv2, place: { ...kv2.place, limit: null } }; await load(); go('docs'); sentD.length = 0;
        ok('U204', '저장 위치 확인이 꺼져 있으면 홈에서 문서 정리보다 먼저 권하고, 홈에서 바로 켬', of.k === 'dcplaceoff' && k0.indexOf('dcplaceoff') >= 0 && k0.indexOf('dcplaceoff') < k0.indexOf('dc|/h/w/shop') && k1[0] === JSON.stringify([['place', 1000]]) && k1[1] && k1[2].includes('dcplace') && !k1[2].includes('dcplaceoff'), [k0, k1]);
        const off = tx('#dc-place'); await press('#dc-place [data-dp="3000"]'); const pick = [sentD.filter((x) => x[0] === 'place').length, document.querySelector('#dc-place [aria-pressed=true]').textContent]; await press('#dc-place [data-dp=on]'); const on1 = [JSON.stringify(sentD.filter((x) => x[0] === 'place')), vis('#cl-sheet'), tx('#dc-place'), dcPlaceTask().k]; clClose();
        kv2 = { ...kv2, wired: ['PreToolUse', 'UserPromptSubmit'], place: { ...kv2.place, said: 4, blocked: 2 } }; await load(); const on2 = tx('#dc-place'), k2 = dcPlaceTask();
        ok('U200', '저장 위치 확인: 무엇을 하는지와 못 막는 것을 말하고, 상한을 고른 뒤 켜며, 걸리기 전에는 켜졌다고 하지 않음', /전역인지 프로젝트인지/.test(off) && /터미널 명령으로 파일을 고치는 것은 막지 못합니다/.test(off) && pick[0] === 0 && pick[1] === '3,000자' && on1[0] === JSON.stringify([['place', 3000]]) && on1[1] && /아직 Claude Code 설정에 걸리지 않아/.test(on1[2]) && on1[3] === 'dcplace' && /켜짐 · 자리를 먼저 정하게 한 것 4번 · 막음 2번/.test(on2) && k2 === null, [off, pick, on1, on2, k2]);
        dv = { ...dv, done: { at: '2026-12-28T01:00:00+00:00', docs: [{ path: P.path, copy: '/a/c.md', before: 9913, after: 3174, kept: 50, moved: 70, hist: 9, lost: [{ line: 12, text: '금요일에 배포하지 않는다', must: true, near: null }, { line: 13, text: '옛 말로 쓴 규칙', must: true, near: { path: P.path, text: '새 말로 쓴 규칙' } }, { line: 14, text: '배경 설명', must: false, near: null }] }] } }; dcSent = true; go('home'); await dcBack(); const d1 = [tx('#note2'), dcTask().t]; go('docs'); const d2 = tx('#dc-done'); await press('#dc-done [data-dd=lost]'); const d5 = tx('#cl-text'); clClose(); await press('#dc-done [data-dd=back]'); const d3 = tx('#cl-text'); clClose(); await press('#dc-done [data-dd=done]'); const d4 = vis('#dc-done-box');
        ok('U201', '돌아오면 정리 결과: 줄어든 양, 옮긴 것, 찾지 못한 규칙을 말하고 사본으로 되돌릴 수 있음', /확인할 글이 1줄/.test(d1[0]) && /말을 바꾼 것 같은 글 1줄/.test(d2) && /새 말로 쓴 규칙/.test(d2) && /설명처럼 보이는 빠진 글 1줄/.test(d2) && !/옛 말로|배경 설명/.test(d5) && /뜻을 확인할 글이 1줄/.test(d1[1]) && /9,913자 → 3,174자/.test(d2) && /옮김 70줄/.test(d2) && /금요일에 배포/.test(d2) && /\/a\/c\.md/.test(d3) && !d4, [d1, d2, d3, d4]);
        { const LX = (n) => ({ path: `/h/w/shop/${n}.md`, copy: `/a/${n}`, before: 1000, after: 400, kept: 1, moved: 1, hist: 0, lost: [{ line: 3, text: `${n} 규칙은 지킨다`, must: true, near: null }] });
          dv = { ...dv, done: { at: '2026-12-28T01:00:00+00:00', docs: [LX('하나'), LX('둘'), { ...LX('셋'), lost: [] }] } }; await load(); go('docs'); const box = document.querySelector('#dc-done'), t = tx('#dc-done'), nb = box.querySelectorAll('[data-dd=lost]').length; await press('#dc-done [data-dd=lost]'); const ask = tx('#cl-text'); clClose(); await press('#dc-done [data-i="1"] [data-dd=back]'); const bk = tx('#cl-text'); clClose();
          ok('U216', '정리 결과는 한 칸에 합쳐 보이고, 확인할 글은 문서가 여럿이어도 단추 하나로 모두 맡김(정리 전 사본과 함께). 사라졌다고 단정하지 않고, 되돌리기는 문서마다', /문서 3개를 정리했습니다/.test(t) && /3,000자 → 1,200자/.test(t) && /확인할 글이 2줄 있습니다\(문서 2개\)/.test(t) && !/사라진/.test(t) && nb === 1 && /하나 규칙은/.test(ask) && /둘 규칙은/.test(ask) && /\/a\/하나/.test(ask) && /아직 고치지 마/.test(ask) && new RegExp(APP_SAID_SRC, 's').test(ask) && /\/a\/둘/.test(bk), [t, nb, ask, bk]); }
        const BIG = (n) => ({ ...G, path: `/h/.claude/skills/rev/references/${n}.md`, role: 'skill', lines: 900, long: true }), OLD = { ...Q, stale: true, path: '/h/w/api/CLAUDE.md' };
        dv = { ...dv, done: null, same: [], docs: [G, OLD, { ...L, stale: true, pick: null }, BIG('a'), BIG('b'), { ...BIG('c'), lines: 90, long: false }, { ...BIG('x'), path: '/h/.claude/skills/solo/SKILL.md' }], stale: [{ key: 'old|/h/w/api', dir: "/h/w/it's api", behind: 297, docs: 1, skip: false }] }; await load(); go('docs'); sentD.length = 0;
        const od = tx('#dc-list .dco'), cp = []; over.copy = async (t) => { cp.push(t); return true; }; const n5 = tx('#nav-dc'); await press('#dc-list .dco [data-dg=pull]'); const lx = tx('#dc-list .dcl'), sk = [...document.querySelectorAll('#dc-list .dck')], fine = tx('#dc-list');
        ok('U206', '오래된 폴더: 얼마나 뒤처졌는지와 받는 명령을 맨 위에 보이고, 그 문서는 정리할 것으로도 문제없는 것으로도 세지 않음', /오래된 폴더/.test(od) && /297번/.test(od) && document.querySelector('#dc-list').firstElementChild.classList.contains('dco') && cp[0] === "git -C '/h/w/it'\\''s api' pull --ff-only" && n5 === '1' && !/api CLAUDE\.md/.test(lx) && /확인할 것이 없는 문서 2개/.test(fine), [od, cp, n5, fine]);
        await press('#dc-list .dck [data-dg=skillskip]'); const s5 = JSON.stringify(sentD); sentD.length = 0; await press('#dc-list .dco [data-dg=oldskip]');
        ok('U207', '같은 skill의 긴 파일은 하나로 묶어 한 번에 뺌. 파일이 하나면 묶지 않음', sk.length === 1 && /rev skill/.test(sk[0].textContent) && /파일 2개/.test(sk[0].textContent) && /rev skill/.test(lx) && /외/.test(lx) === false && s5 === JSON.stringify([['skip', [BIG('a').path, BIG('b').path]]]) && JSON.stringify(sentD) === JSON.stringify([['skip', ['old|/h/w/api']]]), [lx, s5, sentD]);
        dv = { ...dv, stale: [{ ...dv.stale[0], skip: true }] }; await load(); go('docs'); ok('U208', '뺀 오래된 폴더는 사라지고 되돌릴 수 있음', !document.querySelector('#dc-list .dco') && !!document.querySelector('#dc-list [data-dg=unskip][data-k^="old|"]'), tx('#dc-list'));
        kv2 = { ...kvD, rules: ['wait', 'good', 'use', 'mend'].map((state, i) => ({ ...kvD0, key: 'o' + i, name: '규칙' + state, state, caught: 0 })) }; await load(); go('repeats');
        ok('U209', '결과가 있는 규칙부터, 기록이 없는 규칙은 맨 뒤', [...document.querySelectorAll('#kp-list .kp')].map((x) => x.dataset.key).join() === 'o1,o3,o2,o0', [...document.querySelectorAll('#kp-list .kp')].map((x) => x.dataset.key));
        delete over.copy;
        { // 전체 구조(0.22.0)
          const RL = (name, to, sure) => ({ name, to, why: '까닭', sure, low: false, source: { url: 'https://example.com', seen: '2026-12-30' } });
          const I = (key, path, sure, lines, more) => ({ key, rule: key.split('|')[0], path, sure, note: '', go: { p: 'docs/STATUS.md', what: '지금 상태' }, pick: null, lines, ...more });
          const PJ = (name, items, more) => ({ key: '/h/w/' + name, name, dir: '/h/w/' + name, repo: '/h/w/' + name, dirs: ['/h/w/' + name], talks: 3, memory: 0, items, now: [{ p: 'CLAUDE.md', what: '프로젝트 규칙', mark: items.length ? 'out' : '' }], next: items.length ? [{ p: 'CLAUDE.md', what: '지킬 것만', mark: 'mod' }, { p: 'docs/STATUS.md', what: '지금 상태', mark: 'new' }] : [], ...more });
          const st = I('state|1', '/h/w/web/CLAUDE.md', '권장', [{ n: 11, text: '<b>지금 상태</b>' }]), rf = I('ref|1', '/h/w/web/CLAUDE.md', '확실', [{ n: 4, text: 'docs/none.md' }]), low = I('one|1', '/h/w/web/CLAUDE.md', '참고', [{ n: 30, text: '화면' }], { go: null });
          const ng = I('no-guide|1', '/h/w/bare', '권장', [], { note: '최근 90일에 대화 3번', go: { p: 'CLAUDE.md', what: '코드만 봐서는 모르는 것' } });
          let lv = { format: 1, made: '2026-12-30T00:00:00+00:00', version: 1, rules: { state: RL('지금 상태가 규칙 문서에 있음', '상태 문서로 옮기기', '권장'), ref: RL('없는 파일을 가리킴', '줄을 지우거나 새 위치로 고치기', '확실'), one: RL('한 폴더 이야기', 'paths 규칙으로', '참고'), 'no-guide': RL('지침 문서가 없음', 'CLAUDE.md 만들기', '권장') },
            common: { items: [], rules: 1, chars: 436, skills: 1, agents: 0 }, unseen: ['<i>rest</i>', 'old'], projects: [PJ('web', [rf, st, low]), PJ('bare', [ng], { talks: 0 }), PJ('shop', [I('state|9', P.path, '권장', [{ n: 2, text: 'x' }])]), PJ('calm', [])] };
          const sentL = [], marks = []; over.layoutView = async () => lv; over.feedbackMark = async (k, y) => { marks.push([k, y]); return { ok: true, view: { ready: true, why: { advice: '권하는 방법이 안 맞음' }, marks: [], auto: [] } }; };
          over.layout = async (op, a) => { sentL.push([op, a]); if (op === 'pick') lv = { ...lv, projects: lv.projects.map((p) => ({ ...p, items: p.items.map((x) => (x.key === a[0] ? { ...x, pick: a[1] === 'none' ? null : a[1] } : x)) })) }; return { ok: true, view: lv }; };
          dv = { ...dv, stale: [], docs: [G, P], same: [] }; await load(); go('docs'); sentD.length = 0;
          const at0 = (n) => document.querySelector(`#ly-list .ly[data-p="/h/w/${n}"]`), box = () => at0('web'), row = (n) => box().querySelectorAll('.ly-x')[n], hit = async (n, v) => { row(n).querySelector(`[data-ly=${v}]`).click(); await tick(20); };
          const t0 = tx('#ly-top'), l0 = tx('#ly-list'), b0 = box().querySelector('[data-lg=tidy]');
          ok('U225', '전체 구조: 제안이 있는 프로젝트 수와 제안 수(참고는 세지 않음), 전체 공통, 지금과 권하는 구조. 글 속 태그는 글자로', /프로젝트 4개 가운데 3개에 제안이 있습니다/.test(t0) && /제안 4가지/.test(t0) && /전체 공통/.test(l0) && /436자/.test(l0) && /권하는 구조/.test(box().textContent) && /docs\/STATUS\.md/.test(box().textContent) && /<b>지금 상태<\/b>/.test(l0) && b0.disabled && /제안이 없는 프로젝트 1개/.test(l0), [t0, l0.slice(0, 900)]);
          ok('U226', '메뉴 숫자는 같은 프로젝트를 문서 목록과 두 번 세지 않음', tx('#nav-dc') === '3', tx('#nav-dc'));
          ok('U232', '맨 위 숫자가 무엇을 센 것인지 말함', /정리할 곳이 3가지/.test(tx('#dc-top')) && /프로젝트 3곳/.test(tx('#dc-top')), tx('#dc-top'));
          ok('U233', '보지 않은 프로젝트를 말하고(태그는 글자로), 말한 대화가 없으면 대화 없음', /대화 기록이 없어 보지 않은 프로젝트 2개/.test(t0) && /<i>rest<\/i>/.test(t0) && /대화 없음/.test(at0('bare').textContent), [t0, at0('bare').textContent]);
          const lv0 = lv, dv0 = dv, sm = I('same-in-projects|1', '/h/w/web/CLAUDE.md', '권장', [{ n: null, text: '같은 규칙' }], { go: null });
          lv = { ...lv, rules: { ...lv.rules, 'same-in-projects': RL('여러 프로젝트에 똑같이 있음', '한 곳으로', '권장') }, common: { ...lv.common, hooks: 21, items: [sm] } }; dv = { ...dv, same: [{ key: 'same|1', text: '같은 규칙', more: 'web, shop', at: [{ path: '/h/w/web/CLAUDE.md', line: 3 }], skip: false }] }; await load(); go('docs');
          ok('U234', '겹친 규칙을 전체 공통과 문서 목록에서 두 번 세지 않음. 전역 훅 수도 보임', tx('#nav-dc') === '4' && /전체 공통, 프로젝트 3곳/.test(tx('#dc-top')) && !/3곳, 겹친 규칙/.test(tx('#dc-top')) && /전역 훅 21개/.test(tx('#ly-list')), [tx('#nav-dc'), tx('#dc-top')]);
          { // 훅이 이미 넣어 주는 규칙(0.25.2)
            lv = { ...lv, common: { ...lv.common, items: [{ ...sm, pick: 'take', to: '이미 들어오는 <i>사본</i> 지우기', why: '훅이 넣은 기록: web', gives: ['web'] }] } }; await load(); go('docs');
            const rw = document.querySelector('#ly-list .ly-x[data-k="same-in-projects|1"]'), ra = rw.textContent, tag = rw.querySelector('i'), ak = lyAsk(lv.common, lv.common.items), ak0 = lyAsk(lv.common, [{ ...sm, pick: 'take' }]);
            ok('U277', '훅이 이미 넣는 규칙: 그 항목의 제안과 까닭을 보이고 태그는 글자로. 맡길 때도 같은 제안을 적고, 지우기 전에 볼 것을 말함. 다른 항목에는 말하지 않음', /이미 들어오는 <i>사본<\/i> 지우기/.test(ra) && /훅이 넣은 기록: web/.test(ra) && !/한 곳으로/.test(ra) && !tag && /제안: 이미 들어오는/.test(ak) && /저장소를 함께 쓰는 사람/.test(ak) && /제안: 한 곳으로/.test(ak0) && !/저장소를 함께 쓰는 사람/.test(ak0), [ra, ak, ak0]);
          }
          lv = lv0; dv = dv0; await load(); go('docs');
          await hit(0, 'take'); await hit(1, 'keep'); const l1 = box().textContent;
          await press('#ly-list .ly [data-lg=tidy]'); const ask = tx('#cl-text'); clClose();
          ok('U227', '담은 것만 맡기고, 사본을 먼저 남기며, 확인하기 전에는 고치지 말라고 함. 정한 것은 따로 모임', JSON.stringify(sentL) === JSON.stringify([['pick', ['ref|1', 'take']], ['pick', ['state|1', 'keep']]]) && JSON.stringify(sentD) === JSON.stringify([['snap', ['/h/w/web/CLAUDE.md']]]) && /아직 고치지 마/.test(ask) && /4번째 줄/.test(ask) && /docs\/none\.md/.test(ask) && !/상태 문서로/.test(ask) && /정한 것 1개/.test(l1), [sentL, sentD, ask, l1]);
          box().querySelector('[data-ly=none]').click(); await tick(20); await hit(1, 'wrong'); const m1 = tx('#dc-msg'); box().querySelector('[data-ly=none]').click(); await tick(20);
          ok('U228', '틀림은 의견에 담고(아직 보내지 않음), 되돌리면 의견에서도 뺌', JSON.stringify(marks) === JSON.stringify([['layout:state|1', 'advice'], ['layout:state|1', null]]) && /아직 보내지 않았습니다/.test(m1) && !/정한 것/.test(box().textContent), [marks, m1]);
          { // 누른 뒤 끝날 때까지(0.25.1)
            const was = over.layout, wasD = over.docs, $d = (q) => [...document.querySelectorAll(`#docs ${q}`)], act = () => $d('[data-ly], [data-lg], [data-dc]:not([data-dc=open]), [data-dg], [data-dd], [data-dp]'), off0 = act().filter((x) => x.disabled).length;
            let end; over.layout = () => new Promise((r) => { end = r; });
            const b1 = row(0).querySelector('[data-ly=keep]'), n1 = b1.textContent; b1.click();
            const now1 = b1.textContent, all1 = act().length > 5 && act().every((x) => x.disabled), open1 = $d('[data-dc=open]').every((x) => !x.disabled);
            end({ ok: false, error: '일부러 낸 오류' }); await tick(20);
            ok('U275', '전체 구조: 누르는 즉시 그 단추가 저장 중이 되고 다른 단추는 잠김(문서 열기는 됨). 실패하면 전처럼 풀림', now1 === '저장 중' && all1 && open1 && b1.textContent === n1 && !b1.disabled && act().filter((x) => x.disabled).length === off0 && /일부러 낸 오류/.test(tx('#dc-msg')), [now1, all1, open1, b1.textContent, off0, tx('#dc-msg')]);
            over.layout = was; over.docs = () => new Promise((r) => { end = r; });
            const b2 = $d('[data-dc=skip]')[0], n2 = b2.textContent; b2.click(); const now2 = b2.textContent, all2 = act().every((x) => x.disabled);
            end({ ok: false, error: 'x' }); await tick(20); const back2 = b2.textContent;
            dcCall('refresh'); const quiet = !$d('button').some((x) => x.textContent === '저장 중'); end({ ok: false, error: 'x' }); await tick(20);
            ok('U276', '문서 목록: 누르는 즉시 저장 중, 끝나면 원래 글. 저절로 다시 볼 때는 저장 중이라고 하지 않음', now2 === '저장 중' && all2 && back2 === n2 && quiet && act().filter((x) => x.disabled).length === off0, [now2, all2, back2, quiet]);
            over.docs = wasD;
          }
          sentD.length = 0; at0('bare').querySelector('[data-ly=take]').click(); await tick(20); at0('bare').querySelector('[data-lg=tidy]').click(); await tick(20); const a2 = tx('#cl-text'), at = tx('#cl-at'); clClose();
          ok('U229', '지침이 없는 프로젝트: 사본 없이 그 폴더에서 열고, 코드로 알 수 있는 것은 적지 않게 함', !sentD.length && at.includes('/h/w/bare') && /확인 명령/.test(a2) && /코드를 보면 알 수 있는 것은 적지 마/.test(a2), [sentD, at, a2]);
          { const lvR = lv, hs = I('repeat-steps|1', '/h/w/web', '권장', [{ n: null, text: 'a.py → <i>b.sh</i> → git push' }], { note: '대화 기록에서 5일 동안 8번', go: { p: '.claude/skills/', what: 'skill' } }), hr = I('repeat-role|1', '/h/w/web', '권장', [{ n: null, text: '화면 후기 A, 화면 후기 B' }], { note: '화면 후기: 시킨 일 3번에서 6번 부름', go: { p: '.claude/agents/', what: 'agent' } });
            const IN = [{ path: '/h/w/web/CLAUDE.md', rows: [{ name: '정본 문서', now: '3~4', to: '그대로' }, { name: '지킬 규칙', now: '11, 13', to: '한곳에 모으기' }, { name: '자주 틀리는 것', now: '', to: '비워 둠' }] }];
            lv = { ...lv, rules: { ...lv.rules, 'repeat-steps': RL('같은 절차를 되풀이함', 'skill로 만들기', '권장'), 'repeat-role': RL('같은 역할을 매번 새로 설명함', 'agent로 만들기', '권장') }, projects: [PJ('web', [hs, hr], { inside: IN }), PJ('two', [{ ...st, key: 'state|7', path: '/h/w/two/CLAUDE.md' }], { inside: [{ path: '/h/w/two/CLAUDE.md', rows: IN[0].rows }] })] }; await load(); go('docs');
            const bx = box().textContent;
            ok('U235', '되풀이한 절차와 역할: 며칠에 몇 번인지, 무엇을 했는지 보이고 태그는 글자로', /5일 동안 8번/.test(bx) && /<i>b\.sh<\/i>/.test(bx) && /3번에서 6번/.test(bx) && !/번째 줄 · a\.py/.test(bx), bx.slice(0, 700));
            ok('U236', '문서 안 구조: 문서마다 네 칸의 지금 자리와 권하는 모습. 빈 칸은 없음', /문서 안 구조/.test(bx) && /3~4번째 줄/.test(bx) && /11, 13번째 줄/.test(bx) && /자주 틀리는 것없음비워 둠/.test(bx.replace(/\s*\n\s*/g, '')), bx.slice(-500));
            sentD.length = 0; await hit(0, 'take'); await press('#ly-list .ly [data-lg=tidy]'); const a3 = tx('#cl-text'); clClose(); await hit(1, 'take'); await press('#ly-list .ly [data-lg=tidy]'); const a4 = tx('#cl-text'); clClose();
            ok('U237', 'skill을 맡길 때: 문서 사본 없이 열고, 차례를 그대로 적어 주며, 되돌리기 어려운 단계는 먼저 묻게 함. agent는 담았을 때만 말함', !sentD.length && /a\.py → <i>b\.sh/.test(a3) && /되돌리기 어려운 단계/.test(a3) && /이미 있는 skill/.test(a3) && !/공통/.test(a3) && /공통/.test(a4) && /화면 후기 A/.test(a4), [sentD, a3, a4]);
            at0('two').querySelector('[data-ly=take]').click(); await tick(20); at0('two').querySelector('[data-lg=tidy]').click(); await tick(20); const a5 = tx('#cl-text'); clClose();
            ok('U238', '섞인 문서를 맡길 때 남는 글의 차례를 말하고 새 글을 지어내지 말라고 함. 문서가 없는 제안에는 말하지 않음', /정본 문서, 확인 명령, 지킬 규칙, 자주 틀리는 것 차례로/.test(a5) && /지어내지 마/.test(a5) && !/차례로 모아/.test(a4) && JSON.stringify(sentD) === JSON.stringify([['snap', ['/h/w/two/CLAUDE.md']]]), [a5, sentD]);
            { const RD = [{ doc: 'CLAUDE.md', path: '/h/w/two/CLAUDE.md', by: 'hooks/<i>pre</i>.js', n: 17, kind: 'hook', heads: ['작업 방식'] }, { doc: 'README.md', path: '/h/w/two/README.md', by: '.claude/settings.json', n: 0, kind: 'hook', heads: [] }];
              lv = { ...lv, projects: lv.projects.map((p) => (p.name === 'two' ? { ...p, readers: RD } : p)) }; await load(); go('docs');
              const row = at0('two').querySelector('.ly-x').textContent, card = at0('two').textContent;
              ok('U245', '프로그램이 읽는 문서: 제안 옆에 어느 훅이 읽고 어떤 제목을 찾는지, 카드에 모두. 태그는 글자로. 읽는 것이 없으면 말하지 않음', /훅 hooks\/<i>pre<\/i>\.js/.test(row) && /제목 “작업 방식”/.test(row) && !/README/.test(row) && /프로그램이 읽는 문서 2개/.test(card) && /README\.md/.test(card) && !at0('two').querySelector('i') && !/프로그램이 읽/.test(box().textContent), [row, card]);
              if (!at0('two').querySelector('[data-ly=take][aria-pressed]')) { at0('two').querySelector('[data-ly=take]').click(); await tick(20); } at0('two').querySelector('[data-lg=tidy]').click(); await tick(20); const r1 = tx('#cl-text'); clClose();
              const D0 = { path: '/h/w/two/CLAUDE.md', role: 'project', dir: '/h/w/two', repo: '/h/w/two', bad: [], chars: 10 }, r2 = dcAsk(D0), r3 = dcAsk({ ...D0, path: '/h/w/web/CLAUDE.md' }), r4 = dcSameAsk([{ text: 'x', at: [{ path: D0.path, line: 1 }] }]), r5 = dcGroupAsk({ name: 'two', docs: [[D0, 0], [{ ...D0, path: '/h/w/two/b.md' }, 1]] });
              ok('U246', '맡길 때: 읽는 코드를 먼저 보고 찾는 제목을 그대로 두게 하며, 끝나면 전처럼 읽는지 확인하게 함. 문서별 정리, 묶음 정리, 겹친 규칙도 같음. 상관없는 문서에는 말하지 않음', [r1, r2, r4, r5].every((t) => /\/h\/w\/two\/CLAUDE\.md: 훅 hooks\/<i>pre<\/i>\.js 17번째 줄/.test(t) && /제목 “작업 방식”/.test(t) && /전처럼 읽는지/.test(t) && !/README/.test(t)) && !/프로그램이 있어/.test(r3), [r1, r2, r3, r4, r5]);
            }
            { // 실제와 견준 것(0.25.0)
              const X = (key, name) => I(key, '/h/w/two/docs/<i>S</i>.md', '권장', [{ n: 68, at: '/h/w/two/docs/<i>S</i>.md', text: '새 기록' }, { n: 421, at: '/h/w/two/tools/board.py', text: 'ROW = <b>식</b>' }], { note: '기록 45개 가운데 25개만 읽음', go: null, pick: 'take', paths: [] });
              lv = { ...lv, rules: { ...lv.rules, 'half-read': RL('프로그램이 문서의 일부만 읽음', '식이나 글을 고치기', '권장'), 'lone-copy': RL('하나뿐인 문서', '옮기기', '권장') }, projects: lv.projects.map((p) => (p.name === 'two' ? { ...p, items: [X('half-read|1')], next: [] } : p)) };
              await load(); go('docs'); sentD.length = 0; const t7 = at0('two').textContent, el7 = at0('two').querySelector('i, b b');
              at0('two').querySelector('[data-lg=tidy]').click(); await tick(20); const a7 = tx('#cl-text'); clClose();
              lv = { ...lv, projects: lv.projects.map((p) => (p.name === 'two' ? { ...p, items: [X('lone-copy|1')] } : p)) }; await load(); go('docs'); at0('two').querySelector('[data-lg=tidy]').click(); await tick(20); const a8 = tx('#cl-text'); clClose();
              ok('U273', '실제와 견준 것: 문서와 코드의 몇 번째 줄인지 양쪽을 함께 보이고 태그는 글자로', /docs\/<i>S<\/i>\.md 68번째 줄/.test(t7) && /tools\/board\.py 421번째 줄/.test(t7) && /45개 가운데 25개만/.test(t7) && !el7, t7);
              ok('U274', '맡길 때: 양쪽 자리를 적고, 어느 쪽을 고칠지 묻고 고친 뒤 확인하게 함. 하나뿐인 문서는 원본을 지우지 않게 함. 사본 남길 문서가 없으면 그냥 엶', !sentD.length && /68번째 줄/.test(a7) && /board\.py 421번째 줄/.test(a7) && /어느 쪽을 고칠지/.test(a7) && /빠졌던 기록/.test(a7) && !/원본은 지우지/.test(a7) && /원본은 지우지/.test(a8) && !/빠졌던 기록/.test(a8), [sentD, a7, a8]);
            }
            lv = lvR; await load(); go('docs'); }
          { // 규칙 뜻 분석(0.24.0)
            const lvR = lv, layoutR = over.layout, vis = (s) => !document.querySelector(s).hidden, cnt = (op) => sentL.filter((c) => c[0] === op);
            const PLN = { ok: true, canRun: true, n: 5, files: 2, left: 0, chars: 1200, est_tokens: 25200, digest: 'd', common: 1, text: '보낼 <b>규칙</b>', projects: [{ name: 'web', n: 3 }, { name: 'shop', n: 2 }], claude: '/c' };
            ok('U239', '지난 버전의 결과만 있으면 뜻 분석을 권하지 않음', !vis('#ly-plan') && tx('#ly-ai') === '', tx('#ly-ai'));
            lv = { ...lv, ai: { at: null, lines: 5, new: 5 } }; await load(); go('docs'); const a0 = tx('#ly-ai');
            let gateL; over.layout = (op, a) => { sentL.push([op, a]); return op === 'plan' ? Promise.resolve(PLN) : op === 'run' ? new Promise((y) => { gateL = y; }) : layoutR(op, a); };
            sentL.length = 0; document.querySelector('#ly-plan').click(); await tick(20); const s0 = tx('#ly-sheet');
            ok('U240', '뜻 분석: 보내기 전에 규칙 몇 줄인지, 안 보내는 것, 사용량, 보낼 글 그대로를 보이고 아직 보내지 않음', /규칙 5줄/.test(a0) && vis('#ly-sheet') && /문서 2개의 규칙 5줄/.test(s0) && /전역 규칙 1줄은 언제나 함께/.test(s0) && /프로젝트 이름/.test(s0) && /약 3만 토큰/.test(s0) && tx('#ly-text') === '보낼 <b>규칙</b>' && !cnt('run').length && !document.querySelector('#ly-yes').disabled, [a0, s0]);
            document.querySelector('#ly-projects input[data-p=shop]').click(); await tick(20); const ex = JSON.stringify(cnt('plan').pop()[1]), off = !document.querySelector('#ly-projects input[data-p=shop]').checked;
            calls.length = 0; document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })); await tick(20);
            ok('U241', '프로젝트를 빼면 빼고 다시 세우며 체크도 꺼진 채. Esc는 동의를 지우고 보내지 않음', ex === '{"exclude":["shop"]}' && off && !vis('#ly-sheet') && calls.some((c) => c[0] === 'diagPlanClear') && !cnt('run').length && document.querySelector('#ly-yes').disabled, [ex, off, calls]);
            lyExclude = []; document.querySelector('#ly-plan').click(); await tick(20); document.querySelector('#ly-yes').click(); await tick(20);
            const mid = [vis('#ly-cancel'), document.querySelector('#ly-plan').disabled, document.querySelector('#scan-btn').disabled, /견주는 중/.test(tx('#dc-msg'))];
            const two = [{ n: 3, text: '시험을 먼저 <i>쓴다</i>', at: '/h/w/shop/CLAUDE.md' }, { n: 9, text: '실패하는 시험부터', at: '/h/w/web/CLAUDE.md' }], pair = [{ n: 1, text: '언제나 묻는다', at: '/h/.claude/CLAUDE.md' }, { n: 5, text: '묻지 않는다', at: '/h/w/web/CLAUDE.md' }];
            const mean = I('same-meaning|1', '/h/w/shop/CLAUDE.md', '권장', two, { note: 'shop, web · 같은 일', go: null, say: '시험을 먼저 쓴다', paths: two.map((l) => l.at) }), cl = I('rules-clash|1', '/h/.claude/CLAUDE.md', '권장', pair, { note: '함께 못 지킴', go: null, say: '', paths: pair.map((l) => l.at) });
            lv = { ...lv, ai: { at: '2026-12-31T00:00:00+00:00', lines: 5, new: 0 }, rules: { ...lv.rules, 'same-meaning': RL('뜻이 같은 규칙이 여러 곳에 있음', '한 곳에만 남기기', '권장'), 'rules-clash': RL('함께 읽는 규칙끼리 부딪힘', '하나로 정하기', '권장') }, common: { ...lv.common, items: [mean] }, projects: [PJ('web', [cl]), PJ('shop', [])] };
            gateL({ ok: true, view: lv }); await tick(30); const m9 = tx('#dc-msg'), all9 = document.querySelector('#ly-list .ly[data-p=""]').textContent;
            ok('U242', '동의하면 한 번 보내고, 도는 동안 멈추기를 보이며, 끝나면 문서와 줄, 합친 글을 보이고 AI가 고른 것이라 말함', mid.every(Boolean) && cnt('run').length === 1 && !vis('#ly-cancel') && /2가지/.test(m9) && /AI가/.test(m9) && /w\/shop\/CLAUDE\.md 3번째 줄/.test(all9) && /<i>쓴다<\/i>/.test(all9) && /합친 글 시험을 먼저 쓴다/.test(all9) && /모두 봤습니다/.test(tx('#ly-ai')), [mid, m9, all9, tx('#ly-ai')]);
            { const lvK = lv, low = { ...mean, sure: '참고', note: 'shop, web · 같은 일 · 두 프로젝트에만 있음' };
              lv = { ...lv, common: { ...lv.common, items: [low] }, projects: lv.projects.map((p) => ({ ...p, items: [] })) }; over.layout = async (op) => (op === 'plan' ? PLN : { ok: true, view: lv });
              await lyRun(); const m0 = tx('#dc-msg'), t0 = document.querySelector('#ly-list .ly[data-p=""]').textContent;
              ok('U247', '참고만 찾았으면 못 찾았다고 하지 않고 어디서 보는지 말함. 세지 않음', /권할 것은 없/.test(m0) && /참고로 볼 것이 1가지/.test(m0) && !/찾지 못했/.test(m0) && !lyLive(lyOf('')).length && /참고 1개/.test(t0), [m0, t0]);
              lv = lvK; await load(); go('docs'); }
            over.layout = layoutR; const pickC = async (sel) => { const c = document.querySelector(sel); c.querySelector('[data-ly=take]').click(); await tick(20); document.querySelector(sel).querySelector('[data-lg=tidy]').click(); await tick(20); const t = tx('#cl-text'); clClose(); return t; };
            sentD.length = 0; lv = { ...lv, common: { ...lv.common, items: [{ ...mean, pick: 'take' }] } }; await load(); go('docs'); document.querySelector('#ly-list .ly[data-p=""] [data-lg=tidy]').click(); await tick(20); const g1 = tx('#cl-text'); clClose(); const g2 = await pickC('#ly-list .ly[data-p="/h/w/web"]');
            ok('U243', '맡길 때: 걸친 저장소마다 사본을 남기고, 문서와 줄을 모두 적으며, 어디에 남길지와 어느 쪽을 따를지는 묻게 함', JSON.stringify(sentD) === JSON.stringify([['snap', two.map((l) => l.at)], ['snap', pair.map((l) => l.at)]]) && two.every((l) => g1.includes(`${l.at} ${l.n}번째 줄`)) && /합친 글: 시험을 먼저/.test(g1) && /어디에 남길지는 나에게/.test(g1) && !/어느 쪽을/.test(g1) && /어느 쪽을 따를지는 정하지 말고/.test(g2), [sentD, g1, g2]);
            const back = []; for (const r of [{ ok: false, planChanged: true, error: 'x' }, { ok: false, error: '로그인 안 됨' }, { ok: false, cancelled: true }]) { over.layout = async (op) => (op === 'plan' ? PLN : r); closePlan(); await lyRun(); back.push([vis('#ly-sheet'), tx('#ly-note'), tx('#dc-msg')]); } closePlan();
            over.layout = async () => ({ ...PLN, canRun: false, claude: null, claude_error: 'claude 명령을 찾지 못했습니다.' }); await lyPlan(); back.push([document.querySelector('#ly-yes').disabled, tx('#ly-note')]); closePlan();
            ok('U244', '보낼 글이 바뀌면 새 계획을 보이고, 실패하거나 멈추면 까닭을 말하며, claude가 없으면 보내기를 잠금', back[0][0] && /보내지 않았습니다/.test(back[0][1]) && !back[1][0] && /로그인 안 됨/.test(back[1][2]) && /멈췄습니다/.test(back[2][2]) && back[3][0] && /찾지 못했습니다/.test(back[3][1]), back);
            over.layout = layoutR; lv = lvR; await load(); go('docs'); }
          dv = { ...dv, docs: [G] }; kv2 = { ...kv2, rules: [], tidy: [] }; await load(); const ht = lyTask();
          ok('U230', '홈에서 권하고, 모두 정하면 사라짐', ht && /web/.test(ht.t) && homeTasks().some((x) => x.k === ht.k), ht);
          { // 개선안 카드와 차례(0.26.0)
            const keepV = lv, GR = [{ id: 'now', name: '지금 틀린 결과가 나옴' }, { id: 'stale', name: '늘 읽는 글이 <i>틀림</i>' }], RN = (name, to, group, right, wrong) => ({ ...RL(name, to, '권장'), group, check: `${name} 볼 것`, right, wrong });
            const hf = I('half|1', '/h/w/web/docs/S.md', '권장', [{ n: 68, at: '/h/w/web/docs/S.md', text: '새 기록' }, { n: 69, at: '/h/w/web/docs/S.md', text: '또 기록' }, { n: 70, at: '/h/w/web/docs/S.md', text: '셋째 기록' }, { n: 421, at: '/h/w/web/tools/board.py', text: 'ROW = 식' }], { note: '45개 가운데 25개만 읽음', go: null, cause: '식 뒤에 <i>글</i>이 더 있음', back: true }), s1 = { ...st, cause: '', left: true }, s2 = { ...st, key: 'state|5', path: '/h/w/two/CLAUDE.md', cause: '' };
            lv = { ...lv, groups: GR, order: [['/h/w/web', 'half|1'], ['/h/w/web', 'state|1'], ['/h/w/two', 'state|5']], rules: { half: RN('일부만 읽음', '식 고치기', 'now', 9, 1), state: RN('지금 상태가 규칙 문서에 있음', '상태 문서로 옮기기', 'stale', 1, 0), ref: RN('없는 파일', '고치기', 'now', 0, 0) }, common: { ...lv.common, items: [] },
              projects: [PJ('web', [hf, s1], { used: 3, fixed: [{ key: 'ref|7', rule: 'ref', path: '/h/w/web/CLAUDE.md', note: '', at: '2026-12-29T00:00:00+00:00' }] }), PJ('two', [s2], { used: 0, fixed: [] }), PJ('done', [], { used: 1, fixed: [{ key: 'state|8', rule: 'state', path: '/h/w/done/CLAUDE.md', note: '', at: '2026-12-29T00:00:00+00:00' }] })] };
            await load(); go('docs');
            const c0 = row(0).textContent, c1 = row(1).textContent, want = ['증상', '근거', '원인', '영향', '확신', '고침', '확인'], dts = [...row(0).querySelectorAll('dt')].map((x) => x.textContent);
            ok('U278', '개선안 카드: 증상부터 확인까지 칸마다 채우고, 모르는 원인은 모른다고 함. 확인한 것이 10건이 안 되면 비율을 말하지 않음. 태그는 글자로', JSON.stringify(dts) === JSON.stringify(want) && /식 뒤에 <i>글<\/i>이 더 있음/.test(c0) && /30일 중 3일/.test(c0) && /10건 중 9건 맞음 \(90%\)/.test(c0) && /일부만 읽음 볼 것/.test(c0) && /다시 생김/.test(c0) && /확인하지 못함/.test(c1) && /1건 중 1건 맞음\. 10건이 안 돼 아직 모름/.test(c1) && !/%/.test(c1) && /남아 있음/.test(c1) && !/남아 있음/.test(c0) && !box().querySelector('dl i, .tagk i'), [dts, c0, c1]);
            const os = [...document.querySelectorAll('#ly-top .ly-o tbody tr')].map((x) => x.textContent); document.querySelector('#ly-top [data-lj="state|5"]').click(); const foc = document.activeElement.closest('.ly-x');
            ok('U279', '고칠 차례: 엔진이 준 차례 그대로, 생기는 일과 프로젝트를 말하고, 보기를 누르면 그 카드로 감', os.length === 3 && /^1지금 틀린 결과가 나옴web · 일부만 읽음3일/.test(os[0]) && /^3.*two/.test(os[2]) && foc && foc.dataset.k === 'state|5' && !document.querySelector('#ly-top i'), [os, foc && foc.dataset.k]);
            const opened = []; over.openPath = async (f) => { opened.push(['open', f]); return { ok: true }; }; over.showInFolder = async (f) => { opened.push(['show', f]); return true; };
            const los = [...row(0).querySelectorAll('[data-lo]')]; for (const b of los) { b.click(); await tick(5); }
            const both = [...row(0).querySelectorAll('dd > div')].map((x) => x.textContent).join(), cards = [...document.querySelectorAll('#ly-list > .ly')].map((x) => x.dataset.p);
            ok('U280', '근거: 문서와 코드 양쪽을 접지 않고 보임. 파일마다 한 번 여는 단추. 문서는 열고, 코드는 실행되지 않게 자리만 보임', /68번째 줄/.test(both) && /421번째 줄/.test(both) && JSON.stringify(opened) === JSON.stringify([['open', '/h/w/web/docs/S.md'], ['show', '/h/w/web/tools/board.py']]), [opened, both]);
            lv = { ...lv, common: { ...lv.common, items: [{ ...s1, key: 'state|c', path: '/h/.claude/CLAUDE.md' }] }, order: [...lv.order.slice(0, 2), ['', 'state|c'], lv.order[2]] }; await load(); go('docs');
            ok('U285', '카드도 고칠 차례대로: 전체 공통이 급하지 않으면 앞 프로젝트 뒤에 옴', JSON.stringify([...document.querySelectorAll('#ly-list > .ly')].map((x) => x.dataset.p).slice(0, 3)) === JSON.stringify(['/h/w/web', '', '/h/w/two']), cards);
            const fx = box().textContent, dn = at0('done'), t9 = tx('#ly-top'); lySent = { key: '/h/w/web', was: 'x', had: [] }; window.dispatchEvent(new Event('focus')); await tick(40); const m9 = tx('#dc-msg');
            const ak = lyAsk(lv.projects[0], [hf, s1]);
            ok('U281', '고쳐진 것: 카드에 모아 보이고, 남은 제안이 없어도 감추지 않음. 돌아오면 몇 가지가 고쳐졌는지 말함. 맡기는 글에는 확인한 원인과 볼 것을 적음', /고쳐진 것 1개/.test(fx) && /없는 파일/.test(fx) && dn && !dn.closest('details') && /고쳐진 것 1개/.test(dn.textContent) && /1가지가 고쳐진 것을 확인/.test(m9) && (ak.match(/앱이 확인한 원인/g) || []).length === 1 && (ak.match(/고친 뒤 볼 것/g) || []).length === 2, [fx, dn && dn.textContent, m9, ak]);
            const tk = lyTask(); ok('U282', '홈에서 권하는 것은 차례의 맨 앞', /web/.test(tk.t) && /일부만 읽음/.test(tk.why), tk);
            lySent = null; lv = { ...lv, groups: undefined, order: undefined, rules: { half: RL('일부만 읽음', '고치기', '권장'), state: RL('상태', '옮기기', '권장') }, projects: [PJ('web', [{ ...hf, cause: undefined, back: undefined }])] }; await load(); go('docs'); const old = row(0).textContent;
            ok('U283', '지난 버전이 남긴 결과도 보임. 없는 칸은 지어내지 않음', /45개 가운데/.test(old) && !/undefined|NaN|원인|확신/.test(old) && !document.querySelector('#ly-top .ly-o'), old);
            lv = keepV; await load(); go('docs');
          }
          { // 정한 것이 이어짐(0.26.2)
            const keepV = lv, a = { ...st, key: 'state|a', pick: 'take', sent: '2026-12-30T01:00:00+00:00' }, b = { ...st, key: 'state|b', pick: 'take', sent: a.sent, claim: true }, c = { ...st, key: 'state|c', more: 2 }, d = { ...st, key: 'state|d', pick: 'keep', said: '조건이 <i>다름</i>' };
            lv = { ...lv, projects: [PJ('web', [{ ...a, sent: null }, d])] }; await load(); go('docs'); sentL.length = 0; over.copy = async () => true; over.claudeOpen = async () => ({ ok: true });
            box().querySelector('[data-lg=tidy]').click(); await tick(20); const ask = tx('#cl-text'), early = sentL.some((x) => x[0] === 'sent'); await press('#cl-go'); await tick(20); const sent = sentL.filter((x) => x[0] === 'sent'), calm = !document.querySelector('#ly-list .ly-st');
            ok('U287', '맡기면 앱이 무엇을 맡겼는지 적고, 정한 결과를 끝에 적어 달라고 함. 열기 전에는 적지 않음. 아직 안 맡긴 것에는 안내가 없음', !early && JSON.stringify(sent) === JSON.stringify([['sent', ['state|a']]]) && /열쇠 state\|a/.test(ask) && /\[agent-doctor\] state\|a 그대로/.test(ask) && !/\[agent-doctor\] 열쇠/.test(ask) && /내가 정하기 전에는/.test(ask) && calm, [early, sent, ask]);
            lv = { ...lv, projects: [PJ('web', [{ ...a, pick: 'keep', sent: null, said: '조건이 다름' }, d])] }; window.dispatchEvent(new Event('focus')); await tick(40); const m = tx('#dc-msg');
            ok('U288', 'Claude Code에서 그대로 두기로 하고 돌아오면, 다시 묻지 않는다고 말하고 제안에서 빠지며 까닭은 정한 것에 남음. 태그는 글자로', /1가지는 그대로 두기로 해서/.test(m) && !/고쳐진 것을/.test(m) && !lyLive(lv.projects[0]).length && /정한 것 2개/.test(box().textContent) && /Claude Code에서 정함: 조건이 <i>다름<\/i>/.test(box().textContent), [m, box().textContent]);
            lv = { ...lv, projects: [PJ('web', [a, b, c])] }; await load(); go('docs'); const t = [0, 1, 2].map((i) => (row(i).querySelector('.ly-st') || {}).textContent || '');
            ok('U289', '같은 것이 다시 보이면 까닭과 누를 것을 말함: 맡겼는데 남음, 고쳤다는데 남음, 전에 정한 것에 줄이 더해짐', /맡겼습니다/.test(t[0]) && /그대로를 누르세요/.test(t[0]) && /고쳤다고 했지만/.test(t[1]) && /그대로를 누르세요/.test(t[1]) && /2줄이 더해져/.test(t[2]), t);
            lv = { ...lv, common: { ...lv.common, items: [] }, projects: [PJ('web', [{ ...d, key: 'same-meaning|1', rule: 'same-meaning' }])] }; await lyRun(); const m2 = tx('#dc-msg');
            ok('U290', '다시 분석한 뒤: 전에 정한 것은 다시 묻지 않는다고 말함', /새로 정할 것은 없습니다/.test(m2) && /전에 정한 1가지는 다시 묻지 않습니다/.test(m2), m2);
            const late = over.layout, mine = (o) => { lv = { ...lv, projects: [PJ('web', [{ ...b, ...o }, { ...a, key: 'state|e', pick: null, sent: null }])] }; }, back = async () => { window.dispatchEvent(new Event('focus')); await tick(40); };
            over.layout = async (op, x) => { if (op === 'sent') mine({ claim: false }); return late(op, x); };
            mine({ claim: true }); await load(); go('docs'); box().querySelector('[data-lg=tidy]').click(); await tick(20); await press('#cl-go'); await tick(20); dcSay(''); await back(); const w1 = !!lySent;
            await lyPick('state|e', 'keep'); dcSay(''); await back(); const w2 = !!lySent, q = tx('#dc-msg'); const keepE = lv.projects[0].items[1]; lv = { ...lv, projects: [PJ('web', [{ ...b, claim: false, pick: 'keep' }, keepE])] }; await back(); const m3 = tx('#dc-msg');
            ok('U291', '맡긴 뒤 지난 답이 지워지거나 앱에서 다른 것을 정해도, 돌아올 때 계속 다시 봄. 그대로 둔 수에는 앱에서 누른 것을 넣지 않음', w1 && w2 && !q && !lySent && /1가지는 그대로 두기로 해서/.test(m3), [w1, w2, q, !!lySent, m3]);
            over.layout = late; mine({}); await load(); go('docs'); sentL.length = 0; over.claudeLink = async () => 'paste'; over.claudeOpen = async () => ({ ok: false, error: '까닭' }); box().querySelector('[data-lg=tidy]').click(); await tick(20); await press('#cl-go'); await tick(20);
            const p1 = sentL.filter((x) => x[0] === 'sent').length, o1 = [!!lySent, vis('#cl-sheet'), tx('#cl-msg')]; clClose(); lySent = null; sentL.length = 0; over.claudeLink = async () => true; box().querySelector('[data-lg=tidy]').click(); await tick(20); await press('#cl-go'); await tick(20); const p2 = sentL.filter((x) => x[0] === 'sent').length; clClose(); lySent = null;
            ok('U292', '긴 글을 복사했는데 열지 못했으면, 직접 붙여 넣을 수 있으니 맡긴 것으로 적음. 복사하지 않았으면 적지 않음', p1 === 1 && o1[0] && o1[1] && /열지 못했습니다/.test(o1[2]) && p2 === 0, [p1, o1, p2]);
            lySent = null; delete over.copy; delete over.claudeOpen; lv = keepV; await load(); go('docs');
          }
          { // 업데이트가 바빠서 못 한 것(0.26.0)
            const got = []; over.doUpdate = async (i) => { got.push(i); return { ok: false, busy: true, error: '검사·진단이 끝난 뒤에 다시 눌러 주세요' }; };
            document.querySelector('#upd-now').hidden = false; document.querySelector('#upd-now').onclick(); await tick(20); const um = tx('#upd-msg'), still = !document.querySelector('#upd-now').hidden && !document.querySelector('#upd-now').disabled;
            over.doUpdate = async () => ({ ok: false, error: '인터넷' }); document.querySelector('#upd-now').onclick(); await tick(20); const um2 = tx('#upd-msg');
            ok('U284', '바빠서 못 한 업데이트는 실패라고 하지 않고 단추를 그대로 둠. 진짜 실패면 다른 길을 알림', got[0] === true && /다시 눌러 주세요/.test(um) && !/못했습니다/.test(um) && still && /못했습니다/.test(um2) && document.querySelector('#upd-now').hidden, [got, um, still, um2]);
          }
          lv = { ...lv, projects: [PJ('calm', [])] }; await load(); go('docs');
          ok('U231', '제안이 없으면 이대로 좋다고 말함', /이대로 좋습니다/.test(tx('#ly-top')) && lyTask() === null && !document.querySelector('#ly-list .ly [data-ly]'), tx('#ly-top'));
          delete over.layoutView; delete over.layout; delete over.feedbackMark; }
        delete over.docsView; delete over.docs; kv2 = kvD; }
      base.state = st0; delete over.keepView; delete over.keep; delete over.auto; await load();
      // 의견 보내기
      { const WHYS = { num: '숫자가 다름', cause: '원인이 다름' }; let fv = { ready: true, why: WHYS, marks: [], auto: [{ id: 'a1', kind: 'mismatch', title: '잃은 시간이 일한 시간보다 긺', lines: ['일한 시간 100초', '잃은 시간 200초'] }] };
        const wm = { key: 'cause:block|G', id: 'm1', kind: 'wrong', title: '잃은 시간: 훅이 도구를 막음', why: '원인이 다름', lines: ['42번'] };
        over.feedbackView = async () => fv; over.feedbackMark = async (k, y) => { fv = { ...fv, marks: y ? [{ ...wm, key: k, why: WHYS[y] }] : [] }; return { ok: true, view: fv }; };
        const q = (s) => document.querySelector(s); const T = (s) => (q(s) || {}).textContent || '';
        await load(); go('feedback'); await tick();
        ok('U217', '의견 화면: 앱이 스스로 찾은 것이 근거와 함께 담겨 있고, 메뉴 숫자는 내가 표시한 것만', /잃은 시간이 일한 시간보다 긺/.test(T('#fb-items')) && /200초/.test(T('#fb-items')) && T('#fb-h').includes('1건') && q('#nav-fb').hidden, T('#fb-items'));
        document.querySelector('#gn-list').insertAdjacentHTML('beforeend', '<div id="fbt">' + fbBtn('cause:block|G') + '</div>');
        q('#fbt [data-fb-open]').click(); await tick(); const why = [...document.querySelectorAll('#fbt [data-why]')].map((b) => b.textContent).join(); q('#fbt [data-why="cause"]').click(); await tick(20);
        ok('U218', '틀림 → 까닭 고르기 → 담겼지만 아직 보내지 않았다고 말함, 메뉴 숫자 1', why === '숫자가 다름,원인이 다름' && /아직 보내지 않았습니다/.test(T('#fbt')) && /틀림: 원인이 다름/.test(T('#fbt')) && T('#nav-fb') === '1' && !calls.some((c) => c[0] === 'feedbackSend'), T('#fbt'));
        q('#fbt [data-fb-go]').click(); await tick(20); const on = q('#feedback').classList.contains('on'); q('#fb-items [data-id="a1"]').click(); await tick();
        const box = q('#fb-text'); box.value = '순서가 보이면 좋겠습니다'; box.dispatchEvent(new Event('input'));
        const cv = document.createElement('canvas'); cv.width = 3000; cv.height = 900; const png = new Blob([Uint8Array.from(atob(cv.toDataURL('image/png').split(',')[1]), (c) => c.charCodeAt(0))], { type: 'image/png' });      // toBlob은 가상 시간에서 끝나지 않음
       
        await real(fbAdd([png, new Blob(['글'], { type: 'image/png' })])); const m1 = T('#fb-msg'); const im = new Image(); await real(new Promise((r) => { im.onload = r; im.onerror = r; im.src = q('#fb-pics img').src; }));
        ok('U219', '사진은 줄여서 JPEG로 다시 그리고, 못 여는 것은 말함', fbPics.length === 1 && fbPics[0].startsWith('/9j/') && im.width === 1600 && /1장을 열지 못했습니다/.test(m1), [im.width, m1]);
        await real(fbAdd([png, png, png])); ok('U220', '사진은 3장까지', fbPics.length === 3 && !q('#fb-add') && /3장까지/.test(T('#fb-msg')), T('#fb-msg')); q('#fb-pics [data-pic="2"]').click(); q('#fb-pics [data-pic="1"]').click(); await tick();
        over.feedbackSend = async () => ({ ok: false, error: '인터넷에 연결하지 못했습니다' }); q('#fb-send').click(); await tick(20);
        ok('U221', '실패하면 까닭을 말하고 쓴 글·사진·표시가 그대로', /연결하지 못했습니다/.test(T('#fb-msg')) && box.value !== '' && fbPics.length === 1 && FB.marks.length === 1 && !q('#fb-send').disabled, T('#fb-msg'));
        let hold1; over.feedbackSend = () => new Promise((r) => { hold1 = r; }); calls.length = 0; q('#fb-send').click(); await tick(); const busy = q('#fb-send').disabled; q('#fb-send').click(); fbSend(); await tick(); const sent = calls.filter((c) => c[0] === 'feedbackSend');
        fv = { ...fv, marks: [], auto: fv.auto }; hold1({ ok: true, pictures: 0, view: fv }); await tick(30);
        ok('U222', '체크를 끈 것은 빼고 번호만 보냄, 두 번 눌러도 한 번, 보낸 뒤 비우고 못 올린 사진 수를 말함', on && busy && sent.length === 1 && sent[0][1].ids.join() === 'm1' && sent[0][1].pictures.length === 1 && box.value === '' && !fbPics.length && /보냈습니다/.test(T('#fb-msg')) && /1장은 올라가지 않았습니다/.test(T('#fb-msg')), [sent.map((x) => x[1].ids), T('#fb-msg')]);
        ok('U223', '보낼 것이 없으면 단추가 잠김', q('#fb-send').disabled, 0);
        fv = { ...fv, auto: [], ready: false }; await fbLoad(); box.value = 'x'; box.dispatchEvent(new Event('input')); ok('U224', '받는 곳이 없으면 그렇다고 말하고 잠금, 담긴 것이 없으면 어디서 누르는지 안내', q('#fb-send').disabled && /받는 곳이 아직 없습니다/.test(T('#fb-msg')) && /시간 분석/.test(T('#fb-items')), T('#fb-msg'));
        box.value = ''; box.dispatchEvent(new Event('input')); (q('#fbt') || cv).remove(); delete over.feedbackView; delete over.feedbackMark; delete over.feedbackSend; FB = { ready: false, why: {}, marks: [], auto: [] }; await load(); }
    }
  } catch (e) { ok('U99', '시험 중 오류 없음', false, String(e && e.stack)); }
  const pre = document.createElement('pre'); pre.id = 'ui-result'; pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
})();
'''


def main():
    if not os.path.exists(CHROME):
        print('실패: Google Chrome이 없어 화면 시험을 돌리지 못함(환경 변수 CHROME으로 위치를 줄 수 있음)')
        return 1
    page = open(os.path.join(UI, 'index.html'), encoding='utf8').read()
    page = re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>', '', page)
    app = open(os.path.join(UI, 'verdict.js'), encoding='utf8').read() + open(os.path.join(UI, 'week.js'), encoding='utf8').read() + open(os.path.join(UI, 'keep.js'), encoding='utf8').read() + open(os.path.join(UI, 'docs.js'), encoding='utf8').read() + open(os.path.join(UI, 'layout.js'), encoding='utf8').read() + open(os.path.join(UI, 'feedback.js'), encoding='utf8').read() + open(os.path.join(UI, 'app.js'), encoding='utf8').read()
    page = page.replace('<script src="verdict.js"></script>', '').replace('<script src="week.js"></script>', '').replace('<script src="keep.js"></script>', '').replace('<script src="docs.js"></script>', '').replace('<script src="layout.js"></script>', '').replace('<script src="feedback.js"></script>', '')
    page = page.replace('<script src="app.js"></script>', '<script>%s</script><script>%s</script><script>%s</script>' % (STUB, app, 'const APP_SAID_SRC = %s;' % json.dumps(repeats.APP_SAID.pattern) + TEST))
    with tempfile.TemporaryDirectory(prefix='ad-ui-') as d:
        f = os.path.join(d, 'ui.html')
        open(f, 'w', encoding='utf8').write(page)
        r = subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--no-first-run', '--user-data-dir=' + os.path.join(d, 'p'), '--virtual-time-budget=20000', '--dump-dom', 'file://' + f], capture_output=True, text=True, timeout=60)
    m = re.search(r'<pre id="ui-result">(.*?)</pre>', r.stdout, re.S)
    if not m:
        print('실패: 화면 시험 결과가 없음', r.stderr[-300:])
        return 1
    rs = json.loads(html.unescape(m.group(1)))
    for x in rs:
        print('%s %s %s%s' % ('통과' if x['ok'] else '실패', x['id'], x['desc'], '' if x['ok'] else ' | ' + x['note'][:400]))
    n = sum(x['ok'] for x in rs)
    print('%d/%d 통과' % (n, len(rs)))
    return 0 if n == len(rs) >= 80 else 1


if __name__ == '__main__':
    sys.exit(main())
