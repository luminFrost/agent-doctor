#!/usr/bin/env python3
"""화면 시험(빠름): 앱 화면(app/renderer)을 헤드리스 Chrome에서 가짜 응답(window.api)으로 눌러 본다.
앱 창·클립보드·claude를 쓰지 않는다. 앱 전체를 잇는 확인은 tests/app_e2e.py.
  python3 tests/run_ui.py"""
import html, json, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(os.path.dirname(HERE), 'app', 'renderer')
CHROME = os.environ.get('CHROME') or '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'

STUB = r'''
const calls = [], gate = {};
const hold = (k) => new Promise((ok, no) => { gate[k] = { ok, no }; });
const DOCS = ['/h/CLAUDE.md', '/h/a.md', '/h/b.md'];
const plan = (kind, o) => { const ex = (o && o.exclude) || []; return { ok: true, kind, text: '계획 글', claude: '/c/claude', canRun: true, docs: 3 - ex.length, chars: 100, doc_chars: 50, est_tokens: 28100, runs: 2, target_names: ['x'],
  doc_list: DOCS.filter((d) => !ex.includes(d)).map((d) => ({ path: d, label: d, chars: 5 })), excluded: ex.map((d) => ({ path: d, label: d })) }; };
const over = {};
const base = { state: async () => ({ python: '/usr/bin/python3', plan: null, diag: { at: '2026-12-24T00:00:00Z', dir: '/d/x', sessions: 3, days: 30, summary: { one: '결론' } }, config: {}, history: [], ignore: [] }), diagPlan: async (k, o) => plan(k, o) };
window.api = new Proxy({}, { get: (_t, k) => (...a) => { calls.push([k, ...a]); if (over[k]) return over[k](...a); if (base[k]) return base[k](...a); return k.startsWith('on') ? undefined : Promise.resolve({}); } });
'''
TEST = r'''
const out = []; const ok = (id, desc, pass, note) => out.push({ id, desc, ok: !!pass, note: JSON.stringify(note === undefined ? '' : note) });
const tick = (n = 5) => new Promise((r) => setTimeout(r, n));
const dis = (q) => document.querySelector(q).disabled;
const ALL = ['#scan-btn', '#rescan', '#scan-start', '#dg-make', '#dg-m-plan', '#dg-r-plan', '#h-share'];
const locks = () => ALL.map(dis);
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
    ok('U06', '취소하거나 내용 분석을 다 받으면 다음 계획은 처음부터(뺀 문서 없음)', c6 === '[]' && s6 === '[]', { c6, s6 });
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
    ok('U08', '공유하기: 가린 것에 훅 명령 원문, 남는 것에 프로젝트·폴더 이름, 프로젝트 이름 가리기 체크는 없음(0.8.0에서 뺌 — 사람 결정 2026-12-24)', sheet.includes('훅 명령 원문') && /남는 것[\s\S]*프로젝트·폴더 이름/.test(sheet) && !document.querySelector('#share-hide') && !sheet.includes('이름도 가리기'), sheet);
    // Esc는 맨 위에 보이는 것만 닫음: 공유하기 시트를 닫을 때 뒤의 계획·뺀 문서는 그대로
    const esc = () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    const st10 = () => [document.querySelector('#dg-plan').hidden, document.querySelector('#share-sheet').hidden, planExclude.length, calls.some((c) => c[0] === 'diagPlanClear')];
    go('home'); await drop(); calls.length = 0;
    document.querySelector('#share-sheet').hidden = false; const p10 = st10(); esc(); const a10 = st10();
    esc(); const b10 = st10();
    ok('U10', '계획을 연 채 Esc: 공유하기 시트가 떠 있으면 시트만 닫히고(뒤의 계획·뺀 문서·동의는 그대로), 한 번 더 누르면 계획이 닫힘(그때 뺀 문서와 동의를 지움)', JSON.stringify([p10, a10, b10]) === JSON.stringify([[false, false, 1, false], [false, true, 1, false], [true, true, 0, true]]), [p10, a10, b10]);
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
    app = open(os.path.join(UI, 'app.js'), encoding='utf8').read()
    page = page.replace('<script src="app.js"></script>', '<script>%s</script><script>%s</script><script>%s</script>' % (STUB, app, TEST))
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
    return 0 if n == len(rs) >= 11 else 1


if __name__ == '__main__':
    sys.exit(main())
