// AI 설정 진단 앱 — 창, 점검 엔진(파이썬) 실행, 숨김 항목·기록·설정 파일을 다룬다.
// 엔진은 파일을 바꾸지 않는다. 앱도 사용자의 프로젝트 파일은 바꾸지 않는다(열기·복사만).
const { app, BrowserWindow, ipcMain, shell, clipboard, dialog, net, session, Notification } = require('electron');
const path = require('path');
const fs = require('fs');
const { spawn, spawnSync } = require('child_process');
const Since = require('./since.js');
const Tidy = require('./tidy.js');
const AiResult = require('./airesult.js');
const ClaudeLink = require('./claudelink.js');
const Feedback = require('./feedback.js');
const Verdict = require('./renderer/verdict.js');  // 결론·전후 비교는 화면과 같은 것을 쓴다

if (process.env.CA_DATA_DIR) app.setPath('userData', process.env.CA_DATA_DIR);  // 시험: 사람이 쓰는 앱과 자물쇠(앱 하나만)·저장소를 나누어
const DATA = process.env.CA_DATA_DIR || path.join(app.getPath('userData'));
const REPORTS = path.join(DATA, 'reports');
const IGNORE = path.join(DATA, 'ignore.json');
const AI_BOOK = path.join(DATA, 'ai-reports.json');   // 만든 지시서와 거기 든 항목
const CONFIG = path.join(DATA, 'config.json');
const ENGINE = app.isPackaged ? path.join(process.resourcesPath, 'engine', 'agent_doctor.py') : path.join(__dirname, '..', 'agent_doctor.py');
const DIAGS = path.join(DATA, 'diagnoses');  // 진단서: 폴더마다 result.json(엔진 결과)·index.html(진단서)·meta.json(화면에 보일 요약)
const DIAG_ENGINE = path.join(path.dirname(ENGINE), 'diagnose.py');
const DIAG_REPORT = path.join(path.dirname(ENGINE), 'report.py');
const GN_ENGINE = path.join(path.dirname(ENGINE), 'gains.py');
const GN_STORE = path.join(DATA, 'gains.json');         // 잃은 시간: 날짜별 초와 횟수(대화 내용 없음, 이 PC에만)
const GN_VIEW = path.join(DATA, 'gains-view.json');
const KP_ENGINE = path.join(path.dirname(ENGINE), 'keep.py');
const KP_STORE = path.join(DATA, 'keep.json');          // 규칙 지킴: 시간별 지킴·어김 횟수와 최근 어긴 자리(이 PC에만)
const KP_VIEW = path.join(DATA, 'keep-view.json');
const DC_ENGINE = path.join(path.dirname(ENGINE), 'docs.py');
const DC_STORE = path.join(DATA, 'docs.json');          // 문서 관리: 사용자가 정한 역할과 마지막 사본 목록(이 PC에만)
const DC_VIEW = path.join(DATA, 'docs-view.json');
const LY_ENGINE = path.join(path.dirname(ENGINE), 'layout.py');
const LY_STORE = path.join(DATA, 'layout.json');        // 전체 구조: 제안마다 사용자가 정한 것(이 PC에만)
const LY_VIEW = path.join(DATA, 'layout-view.json');
const DC_COPIES = path.join(DATA, 'doc-copies');        // 정리하기 전 문서 사본
const KP_GUARD = path.join(DATA, 'guard');              // 막는 장치. Claude Code 설정에는 사람이 건다
const WK_ENGINE = path.join(path.dirname(ENGINE), 'worklog.py');
const WK_VIEW = path.join(DATA, 'work-view.json');     // 이번 주 한 일: PR·커밋·대화 제목(이 PC에만, 모을 때마다 덮어씀)
const RP_ENGINE = path.join(path.dirname(ENGINE), 'repeats.py');
const RP_STORE = path.join(DATA, 'repeats.json');       // 다시 말한 것: 모은 말과 묶음(이 PC에만)
const RP_VIEW = path.join(DATA, 'repeats-view.json');   // 화면에 보일 마지막 결과(앱을 켤 때 프로젝트 폴더를 다시 읽지 않게)
let win = null;
let child = null;
let spawnCount = 0;  // 앱 시험: 엔진을 몇 번 띄웠는지
// 업데이트 확인: 사람이 누를 때만 GitHub 최신 Release를 묻는다. 새 버전이면 설치 명령(터미널 한 줄, install-app.sh)을 복사하게 한다(앱이 직접 받거나 바꿔 깔지 않는다)
const REPO = String(require('./package.json').repository || '').replace(/^github:/, '');  // luminFrost/agent-doctor
const HOME_URL = `https://github.com/${REPO}`;
const RELEASES = `https://github.com/${REPO}/releases/latest`;
const RELEASE_API = `https://api.github.com/repos/${REPO}/releases/latest`;
const isReleasePage = (u) => String(u || '').startsWith(`https://github.com/${REPO}/releases/`);
const newer = (a, b) => { const x = a.split('.').map((n) => parseInt(n, 10) || 0); const y = b.split('.').map((n) => parseInt(n, 10) || 0); for (let i = 0; i < 3; i += 1) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); } return false; };
let lastOpened = '';  // 앱 시험에서 무엇을 열려 했는지 확인용
let lastRevealed = '';  // 앱 시험: Finder에서 무엇을 보이려 했는지
let lastOpenedAtScan = '';  // 앱 시험: 첫 검사가 끝났을 때 무엇을 열려 했는지
let lastReportOut = '';  // 앱 시험: 엔진에 넘긴 보고서 쓰기 자리
let cancelled = false;  // 사람이 멈춘 검사는 오류가 아니다
const ERR_FILE = path.join(DATA, 'last-error.txt');  // 검사가 실패하면 엔진 오류 전문을 남긴다(의견에 씀)
const FB_STORE = path.join(DATA, 'feedback.json');   // 틀렸다고 표시한 것과 이미 보낸 번호(이 PC에만)

function readJSON(p, dflt) {
  try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch { return dflt; }
}
function writeJSON(p, v) {
  fs.mkdirSync(path.dirname(p), { recursive: true });
  fs.writeFileSync(p, JSON.stringify(v, null, 1));
}

// 이 PC의 python3(3.9 이상) 찾기. 없으면 null — 화면이 설치 방법을 안내한다.
const pyProbes = [];  // 앱 시험: 어느 python을 실제로 실행해 봤는지
function findPython() {
  const cands = process.env.CA_PY_CANDIDATES ? process.env.CA_PY_CANDIDATES.split(':') : [process.env.CA_PYTHON, '/usr/bin/python3', '/opt/homebrew/bin/python3', '/usr/local/bin/python3'].filter(Boolean);
  for (const c of cands) {
    if (!fs.existsSync(c)) continue;
    if (c === '/usr/bin/python3') {  // 개발자 도구가 없으면 이 껍데기는 실행만 해도 설치 창을 띄운다 → 실행하지 않고 화면에서 안내
      const x = spawnSync(process.env.CA_XCODE_SELECT || '/usr/bin/xcode-select', ['-p'], { timeout: 5000 });
      if (x.status !== 0) continue;
    }
    pyProbes.push(c);
    const r = spawnSync(c, ['-c', 'import sys;print(sys.version_info>=(3,9))'], { encoding: 'utf8', timeout: 8000 });
    if (r.status === 0 && r.stdout.trim() === 'True') return c;
  }
  return null;
}

function listReports() {
  if (!fs.existsSync(REPORTS)) return [];
  const ids = readJSON(IGNORE, { ids: [] }).ids || [];
  let prev = null;
  const rules = ((readJSON(RP_VIEW, null) || {}).groups || []).filter((g) => g && g.added).map((g) => ({ title: g.title, at: g.added }))   // 규칙으로 넣은 말도 고친 것
    .concat(((readJSON(GN_VIEW, null) || {}).changes || []).filter((c) => c && (c.auto || c.edit) && String(c.seen).includes('T')).map((c) => (c.auto ? { title: '오래 걸리는 명령은 뒤에서 돌리기', at: c.seen }
      : { title: `“${c.name}” 훅`, hook: c.edit, why: c.quick === 'less' ? `한 번에 ${Verdict.secs(c.was)} → ${Verdict.secs(c.took)}` : '', at: c.seen })));   // 고치거나 뺀 훅도
  const dirs = fs.readdirSync(REPORTS).filter((d) => fs.existsSync(path.join(REPORTS, d, 'plan.json'))).sort();
  const plans = dirs.map((d) => readJSON(path.join(REPORTS, d, 'plan.json'), {}) || {});
  const good = plans.filter((x) => x.rows);
  const wins = Verdict.windows(good.map((x) => ({ now: x.now, gathered: (readJSON(path.join(REPORTS, dirs[plans.indexOf(x)], 'gather.json'), null) || {}).at })));
  return dirs.map((d, i) => {
    const p = plans[i];
    const win = wins[good.indexOf(p)] || [];
    const change = prev && p.rows && prev.format === p.format ? Verdict.change(prev, p, ids, Verdict.rulesBetween(rules, win[0], win[1])) : null;
    if (p.rows) prev = p;
    const g = [0, 0, 0, 0, 0];
    (p.rows || []).forEach((r) => { g[r.g] += 1; });
    return { dir: d, now: p.now, red: g[0], yellow: g[1] + g[2], gray: g[3] + g[4], ignored: p.ignored || 0, ntr: p.ntr, change };
  });
}

function state() {
  const reports = listReports();
  const last = reports.length ? reports[reports.length - 1] : null;
  return {
    python: findPython(),
    version: app.getVersion(),
    installCmd: require('./package.json').installCommand,
    homeUrl: HOME_URL,
    reports,
    plan: last ? planOf(path.join(REPORTS, last.dir)) : null,
    change: last ? last.change : null,
    lastDir: last ? path.join(REPORTS, last.dir) : null,
    ignore: readJSON(IGNORE, { ids: [], items: [] }),
    config: readJSON(CONFIG, { checks: { vague: { enabled: false } }, targets_include: [], targets_exclude: [] }),
    home: process.env.CA_ENGINE_HOME || app.getPath('home'),  // 화면에서 경로를 ~로 줄여 보이는 데만 쓴다
    diag: lastDiag(),
    claude: { path: (readJSON(CONFIG, {}) || {}).claude_path || process.env.AD_CLAUDE || null, how: process.env.AD_CLAUDE ? 'env' : ((readJSON(CONFIG, {}) || {}).claude_path ? 'pick' : 'later') },
  };
}

// 검사 결과 + 어느 검사인지(폴더 이름): 진단서가 이 검사로 만든 것인지 견줄 때 쓴다
function planOf(dir) { const p = readJSON(path.join(dir, 'plan.json'), null); return p && { ...p, scan: path.basename(dir) }; }

// ---------- 진단서
function lastDiag() {
  let ds = [];
  try { ds = fs.readdirSync(DIAGS).filter((d) => fs.existsSync(path.join(DIAGS, d, 'meta.json')) && fs.existsSync(path.join(DIAGS, d, 'index.html'))).sort(); } catch { return null; }
  if (!ds.length) return null;
  const dir = path.join(DIAGS, ds[ds.length - 1]);
  return { dir, ...(readJSON(path.join(dir, 'meta.json'), {}) || {}) };
}
// claude 위치: AD_CLAUDE(시험·고급) → 설정에서 고른 것 → 로그인 셸에 물은 것 → 없으면 엔진이 흔한 자리를 찾음
// Finder로 연 앱은 PATH가 짧아 npm 전역·nvm 등에 깐 claude를 못 찾으므로 로그인 셸(zsh -l)에 한 번 묻는다
const shellCache = {};
const shellProcs = new Set();  // 묻고 있는 셸(앱을 끌 때 묶음째 끈다)
// 대화형 로그인 셸(-il: .zprofile·.zshrc까지 읽음)에 claude 위치·CLAUDE_CONFIG_DIR·PATH를 묻는다. 표식 줄로 감싸 셸 설정이 찍는 잡음에 흔들리지 않게,
// 입력은 닫고(물음에 멈추지 않게) 8초 제한, 앱이 멈추지 않게 비동기로
function loginShellAsk() {
  const sh = process.env.CA_TEST_LOGIN_SHELL || (process.env.CA_ENGINE_HOME ? null : (process.env.SHELL || '/bin/zsh'));
  if (!sh) return Promise.resolve({});
  if (shellCache[sh]) return shellCache[sh];
  shellCache[sh] = new Promise((resolve) => {
    let out = '';
    let p;
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      try { p.stdout.destroy(); } catch { /* 이미 닫힘 */ }  // 셸 설정이 띄운 배경 프로그램이 출력을 쥐고 있어도 기다리지 않는다
      const get = (k) => ((out.match(new RegExp(`^__AD__${k}=(.*)$`, 'm')) || [])[1] || '').trim();
      const ok = (x) => (x && path.isAbsolute(x) && fs.existsSync(x) ? x : '');
      let pth = get('PATH');
      if (pth && !pth.includes(':') && pth.includes(' ')) pth = pth.split(/\s+/).join(':');  // fish는 PATH를 빈칸으로 잇는다
      const res = { claude: ok(get('CLAUDE')), config: ok(get('CONFIG')), path: pth };
      if (!res.claude && !res.path) delete shellCache[sh];  // 늦거나 실패한 빈 답은 기억하지 않는다(다음에 다시 묻는다)
      resolve(res);
    };
    try {
      // 따로 묶어 띄운다: 8초가 지나면 셸과 그 설정이 띄운 것까지 묶음째 끈다
      p = spawn(sh, ['-il', '-c', 'printf "\\n__AD__CLAUDE=%s\\n__AD__CONFIG=%s\\n__AD__PATH=%s\\n" "$(command -v claude)" "$CLAUDE_CONFIG_DIR" "$PATH"'], { stdio: ['ignore', 'pipe', 'ignore'], detached: true });
    } catch { delete shellCache[sh]; return resolve({}); }
    shellProcs.add(p.pid);
    p.on('exit', () => shellProcs.delete(p.pid));
    const timer = setTimeout(() => { try { process.kill(-p.pid, 'SIGKILL'); } catch { try { p.kill('SIGKILL'); } catch { /* 이미 끝남 */ } } finish(); }, 8000);
    p.stdout.on('data', (d) => { out += d.toString(); });
    p.on('error', finish);
    p.on('exit', () => setTimeout(finish, 150));  // 셸이 끝나면(출력이 다 닫히기를 기다리지 않고) 곧 읽는다
  });
  return shellCache[sh];
}
async function claudeInfo(probe = true) {
  if (process.env.AD_CLAUDE) return { path: process.env.AD_CLAUDE, how: 'env' };
  const picked = (readJSON(CONFIG, {}) || {}).claude_path;
  if (picked) {
    let runnable = false;
    try { fs.accessSync(picked, fs.constants.X_OK); runnable = fs.statSync(picked).isFile(); } catch { runnable = false; }
    return { path: picked, how: 'pick', missing: !fs.existsSync(picked), notRunnable: fs.existsSync(picked) && !runnable };
  }
  if (!probe) return { path: null, how: 'later' };  // 앱을 열 때는 셸에 묻지 않는다(무거운 셸 설정이면 늦게 뜸)
  const sh = await loginShellAsk();
  if (sh.claude) return { path: sh.claude, how: 'shell' };
  return { path: null, how: 'engine' };
}
async function engineEnv() {
  const env = { ...process.env };
  if (process.env.CA_ENGINE_HOME) env.HOME = process.env.CA_ENGINE_HOME;
  const c = await claudeInfo(false);  // 고른 것·AD_CLAUDE만 본다(셸은 아래에서 한 번만 묻는다)
  if (c.how === 'pick' || c.how === 'env') {  // 직접 고르면 셸 설정을 읽지 않는다 — 고른 파일의 폴더를 PATH 앞에(같은 폴더의 node로 도는 npm판 claude도 돌게)
    env.AD_CLAUDE = c.path;
    env.PATH = `${path.dirname(c.path)}:${env.PATH || ''}`;
    return env;
  }
  const sh = await loginShellAsk();  // 한 번의 진단에서 셸에는 한 번만 묻는다(늦은 답을 두 번 기다리지 않게)
  if (sh.claude) env.AD_CLAUDE = sh.claude;
  if (!env.CLAUDE_CONFIG_DIR && sh.config) env.CLAUDE_CONFIG_DIR = sh.config;  // 터미널에서 CLAUDE_CONFIG_DIR을 쓰는 PC
  if (sh.path) env.PATH = `${sh.path}:${env.PATH || ''}`;  // node로 도는 claude(npm판)·fnm·asdf가 Finder로 연 앱에서도 돌게
  return env;
}
ipcMain.handle('claude-info', () => claudeInfo());
ipcMain.handle('claude-pick', async () => {
  let p = process.env.CA_PICK_FILE || null;  // 앱 시험: 창 대신 이 파일
  if (!p) {
    const r = await dialog.showOpenDialog(win, { title: 'claude 명령 파일 고르기(터미널에서 which claude로 본 위치)', properties: ['openFile', 'showHiddenFiles'] });
    p = r.canceled || !r.filePaths.length ? null : r.filePaths[0];
  }
  if (!p) return claudeInfo();
  const cfg = readJSON(CONFIG, {}) || {};
  writeJSON(CONFIG, { ...cfg, claude_path: p });
  return claudeInfo();
});
ipcMain.handle('claude-auto', () => {
  Object.keys(shellCache).forEach((k) => delete shellCache[k]);  // 셸에 다시 묻는다(그사이 claude를 깔았을 수 있음)
  const cfg = readJSON(CONFIG, {}) || {};
  delete cfg.claude_path;
  writeJSON(CONFIG, cfg);
  return claudeInfo();
});
let diagCancelled = false;
let diagDir = null;  // 만들고 있는 진단서 폴더(멈추거나 앱을 끄면 지운다)
const planShown = {};  // 사람이 이번에 본 계획(measure·review): { digest, at } — 보지 않은 것·오래된 것은 실행하지 않는다(동의 없이 보내지 않음)
const CONSENT_MS = Number(process.env.CA_CONSENT_MS || 10 * 60 * 1000);  // 동의는 10분 뒤 사라짐
function killDiag() {
  if (diagLock && !(child && child.diag)) { diagCancelled = true; return; }  // 엔진 시작 전(셸을 기다리는 중): 시작하지 않게 표시
  if (child && child.diag) { diagCancelled = true; try { process.kill(-child.pid, 'SIGTERM'); } catch { try { child.kill(); } catch { /* 이미 끝남 */ } } }
}
function cleanPartialDiags() {  // 지난번 반쯤 만든 진단서(meta.json 없음)를 지운다
  try { fs.readdirSync(DIAGS).forEach((d) => { if (!fs.existsSync(path.join(DIAGS, d, 'meta.json'))) fs.rmSync(path.join(DIAGS, d), { recursive: true, force: true }); }); } catch { /* 폴더 없음 */ }
}
// Claude에게 보내는 분석(사용량이 듦)이 도는 동안 표시를 남긴다: 앱이 도중에 꺼지면 다음에 열 때 끝나지 않았다고 알린다
const RUNNING = path.join(DATA, 'running.json');
let stopped = null;   // 지난번에 끝나지 않은 분석 { kind, at }
let quitting = false;  // 앱을 끄는 중: 엔진도 함께 꺼지므로 표시를 지우지 않는다(끝난 것이 아니다)
async function whileMarked(kind, fn) {
  stopped = null;
  try { writeJSON(RUNNING, { kind, at: new Date().toISOString() }); } catch { /* 못 남기면 알리지 못할 뿐 */ }
  try { return await fn(); } finally { if (!quitting) fs.rmSync(RUNNING, { force: true }); }
}
function readStopped() {
  const r = readJSON(RUNNING, null);
  stopped = r && ['measure', 'review', 'repeats', 'layout'].includes(r.kind) ? { kind: r.kind, at: String(r.at || '') } : null;
}
ipcMain.handle('stopped', (_e, op) => { if (op === 'close' && stopped) { stopped = null; fs.rmSync(RUNNING, { force: true }); } return stopped; });
// 저장 공간: 재기 · 정리(지난 검사의 자세한 파일만)
const storage = async () => ({ ...Tidy.usage(REPORTS, DIAGS), cache: await session.defaultSession.getCacheSize() });
ipcMain.handle('storage', async (_e, op) => {
  if (op !== 'tidy') return { ok: true, ...(await storage()) };
  if (child || diagLock || updating) return { ok: false, busy: true };
  const failed = Tidy.tidy(REPORTS);
  await session.defaultSession.clearCache();
  return { ok: !failed, failed, ...(await storage()) };
});
const CACHE_MAX = 20 * 1024 * 1024;   // 이보다 크면 업데이트 때 받은 설치 파일이 남은 것
const dropCache = async () => { try { if (await session.defaultSession.getCacheSize() > CACHE_MAX) await session.defaultSession.clearCache(); } catch { /* 다음에 열 때 다시 */ } };
const KEEP_DIAGS = 10;
function pruneDiags() {  // 최근 10개만 남긴다(앱 데이터 폴더가 끝없이 쌓이지 않게)
  try { fs.readdirSync(DIAGS).sort().slice(0, -KEEP_DIAGS).forEach((d) => fs.rmSync(path.join(DIAGS, d), { recursive: true, force: true })); } catch { /* 폴더 없음 */ }
}
// 엔진을 한 프로세스 묶음으로 띄운다: 멈추면 그 아래 claude -p까지 함께 끈다(사용량이 계속 들지 않게)
function runPy(args, env) {
  return new Promise((resolve) => {
    const py = findPython();
    if (!py) return resolve({ code: -1, out: '', err: '오류: python3를 찾지 못했습니다' });
    let out = '';
    let err = '';
    // 표준 입력은 열어 둔 채(닫지 않음) 넘긴다: 앱이 어떤 길로든 사라지면 연결이 끊기고, 엔진(--watch-stdin)이 스스로 claude까지 끈다
    child = spawn(py, ['-B', ...args], { env, detached: true, stdio: ['pipe', 'pipe', 'pipe'] });
    child.diag = true;  // 진단 엔진 실행은 검사 엔진 수(spawnCount)에 세지 않는다
    child.stdout.on('data', (d) => { out += d.toString(); });
    child.stderr.on('data', (d) => { err += d.toString(); });
    child.on('error', (e) => { err += String(e); });
    child.on('close', (code) => { child = null; resolve({ code, out, err }); });
  });
}
const errLine = (err, code) => (err.split('\n').find((l) => l.startsWith('오류:')) || err.trim().split('\n').pop() || `엔진 종료 코드 ${code}`).replace(/^오류:\s*/, '');
const untilArgs = () => (process.env.CA_UNTIL ? ['--until', process.env.CA_UNTIL] : []);

// 진단 자물쇠: 요청이 들어오는 즉시 잠근다(셸 묻기 등 기다리는 동안 두 번째 요청이 끼어들어 엔진이 둘 돌지 않게)
let diagLock = false;
let lockOp = '';   // 지금 도는 것. refresh는 앱이 저절로 다시 읽는 것이라 업데이트가 기다려 준다
const withLock = (fn) => async (...a) => {
  if (child || diagLock) return { ok: false, busy: true };
  diagLock = true;
  lockOp = typeof a[1] === 'string' ? a[1] : '';
  try { return await fn(...a); } finally { diagLock = false; lockOp = ''; }
};
let lastDiagArgs = [];  // 앱 시험: 진단 엔진에 무엇을 넘겼는지
ipcMain.handle('diag-plan', withLock(async (_e, kind, opts) => {
  if (!['measure', 'review'].includes(kind)) return { ok: false, error: '모르는 분석' };
  const tmp = path.join(DATA, `plan-${process.pid}.json`);
  fs.mkdirSync(DATA, { recursive: true });
  if (updating) return { ok: false, error: '업데이트 중에는 진단하지 않습니다' };
  diagCancelled = false;
  const penv = await engineEnv();
  if (diagCancelled) return { ok: false, cancelled: true };
  const exclude = kind === 'review' && opts && Array.isArray(opts.exclude) ? opts.exclude.filter((x) => typeof x === 'string' && path.isAbsolute(x)) : [];   // 동의 시트에서 사람이 뺀 문서
  const r = await runPy([DIAG_ENGINE, `--${kind}`, '--plan-json', '--watch-stdin', '--out', tmp, ...untilArgs(), ...exclude.flatMap((x) => ['--exclude', x])], penv);
  if (diagCancelled) return { ok: false, cancelled: true };
  if (r.code !== 0) return { ok: false, error: errLine(r.err, r.code) };
  let p;
  try { p = JSON.parse(r.out.trim().split('\n').pop()); } catch { return { ok: false, error: '엔진 출력을 읽지 못했습니다' }; }
  const empty = kind === 'measure' ? !(p.targets || []).length : !p.docs;
  const canRun = !!p.claude && !empty;
  if (canRun) planShown[kind] = { digest: p.digest, at: Date.now(), exclude }; else delete planShown[kind];   // 실행은 이 기록대로(화면이 나중에 바꿔 넣을 수 없게)
  const home = (process.env.CA_ENGINE_HOME || app.getPath('home')).replace(/\/$/, '');
  const homeEnc = home.replace(/[^A-Za-z0-9]/g, '-') + '-';
  const tilde = (x) => {   // 진단서와 같은 짧은 이름: 기억은 "기억·작업 폴더/파일", 나머지는 ~/…
    const m = x && x.match(/\/projects\/([^/]+)\/memory\/(.+)$/);
    if (m) return `기억·${m[1].startsWith(homeEnc) ? m[1].slice(homeEnc.length) : m[1].replace(/^-+/, '')}/${m[2]}`;
    return x && x.startsWith(home + '/') ? '~' + x.slice(home.length) : x;
  };
  return { ok: true, kind, text: p.text, claude: p.claude, claude_error: p.claude_error, canRun, empty, runs: p.runs, docs: p.docs, chars: p.chars, doc_chars: p.doc_chars,
    target_names: p.target_names || [], est_tokens: p.est_tokens || null, out: p.out || '', keep: p.keep || [], result: p.result || '',
    doc_list: (p.doc_list || []).map((d) => ({ path: d.path, label: tilde(d.path), chars: d.chars })), excluded: (p.excluded || []).map((x) => ({ path: x, label: tilde(x) })), too_big: (p.too_big || []).map(tilde) };
}));

ipcMain.handle('diag-run', withLock(async (_e, kind, opts) => {
  if (!['base', 'measure', 'review'].includes(kind)) return { ok: false, error: '모르는 분석' };
  if (updating) return { ok: false, error: '업데이트 중에는 진단하지 않습니다' };
  diagCancelled = false;  // 이 뒤로 누른 멈추기는 셸을 기다리는 동안에도 듣는다
  const consent = planShown[kind];
  if (kind !== 'base' && !consent) return { ok: false, error: '계획을 먼저 보고 동의해야 합니다' };
  if (kind !== 'base') delete planShown[kind];  // 동의 한 번에 실행 한 번
  if (kind !== 'base' && Date.now() - consent.at > CONSENT_MS) return { ok: false, expired: true, error: '계획을 본 지 시간이 지나 실행하지 않았습니다. 계획을 다시 보세요' };
  const prev = lastDiag();
  const stamp = new Date().toISOString().replace(/[:T.]/g, '-').slice(0, 23);  // 밀리초까지 + 고유 꼬리: 같은 초에 다시 돌아도 앞 진단서를 지우지 않게
  fs.mkdirSync(DIAGS, { recursive: true });
  const dir = fs.mkdtempSync(path.join(DIAGS, stamp + '-'));
  diagDir = dir;
  const res = path.join(dir, 'result.json');
  const html = path.join(dir, 'index.html');
  const args = [DIAG_ENGINE, '--watch-stdin', '--out', res, ...untilArgs()];
  if (prev && fs.existsSync(path.join(prev.dir, 'result.json'))) args.push('--keep', path.join(prev.dir, 'result.json'));
  if (kind !== 'base') args.push(`--${kind}`, '--yes', '--expect', String(consent.digest || ''), ...((consent.exclude || []).flatMap((x) => ['--exclude', x])));
  lastDiagArgs = args.slice();
  const started = Date.now();
  const fail = (r) => {
    fs.rmSync(dir, { recursive: true, force: true });  // 반쯤 만든 진단서는 남기지 않는다
    diagDir = null;
    if (diagCancelled) return { ok: false, cancelled: true };
    if (r.code === 3) return { ok: false, planChanged: true, error: errLine(r.err, r.code) };  // 계획을 본 뒤 보낼 내용이 바뀜 → 보내지 않음
    try { fs.writeFileSync(ERR_FILE, `${new Date().toISOString()} 진단 엔진 종료 코드 ${r.code}\n${r.err}`); } catch { /* 화면에는 보인다 */ }
    return { ok: false, error: errLine(r.err, r.code), errFile: ERR_FILE };
  };
  const env = await engineEnv();
  if (diagCancelled) return fail({ code: -1, err: '' });  // 셸을 기다리는 동안 멈춤
  const r1 = kind === 'base' ? await runPy(args, env) : await whileMarked(kind, () => runPy(args, env));
  if (r1.code !== 0 || diagCancelled) return fail(r1);
  let planNow = null, planScan = null;   // 어느 검사와 함께 만든 진단서인지(검사만 새로 하면 화면이 옛 진단서를 섞지 않게)
  const st = state();   // 진단서가 홈과 같은 결론을 내도록 마지막 검사의 건수와 전후 한 줄을 건넨다(플러그인 이름과 건수만 — 공유용에도 쓰이므로 파일 이름·경로·프로젝트 이름은 넣지 않음)
  if (st.plan && st.plan.rows && st.plan.format === Verdict.PLAN_FORMAT) {   // 예전 버전 결과의 건수는 넘기지 않음
    const v = Verdict.verdict(st.plan, null, st.ignore.ids);
    planNow = st.plan.now;
    planScan = st.plan.scan;
    writeJSON(path.join(dir, 'app.json'), { red: v.red, yellow: v.yellow, idle: v.idle, unread: v.unread, change: st.change ? st.change.text : '', change_from: st.change ? st.change.from : '', better: !!(st.change && st.change.better) });
  }
  const r2 = await runPy([DIAG_REPORT, res, html], env);
  if (r2.code !== 0 || diagCancelled) return fail(r2);
  const R = readJSON(res, {}) || {};
  const S = R.scan || {};
  const meta = {
    at: new Date().toISOString(), plan_now: planNow, plan_scan: planScan, secs: Math.round((Date.now() - started) / 1000), sessions: S.sessions, days: S.days,
    measure_at: (R.measure || {}).at || null, review_at: (R.review || {}).at || null, review_error: (R.review || {}).error || null,
    review_n: R.review && Array.isArray(R.review.suggestions) ? R.review.suggestions.length : null,
    review_last_try: (R.review || {}).last_try || null, review_kept: !!(R.review || {}).kept,
    measure_error: (R.measure || {}).error || null, measure_last_try: (R.measure || {}).last_try || null,
    summary: readJSON(path.join(dir, 'summary.json'), null),
    review_recheck: (R.review || {}).kept ? (R.review || {}).recheck || null : null,
  };
  writeJSON(path.join(dir, 'meta.json'), meta);
  diagDir = null;
  pruneDiags();
  if (!(opts && opts.open === false)) {  // "지금 검사"가 함께 만들 때는 브라우저를 열지 않는다(홈에 결론이 보임)
    lastOpened = html;
    if (!IS_TEST) shell.openPath(html);
  }
  return { ok: true, dir, ...meta };
}));
ipcMain.handle('diag-cancel', () => { killDiag(); return true; });
// 공유용 진단서(진단서를 만들 때 함께 만든 가린 판): 정보 · Finder에서 보기 · 미리 보기("프로젝트 이름도 가리기"는 0.8.0에서 뺌 — 가리는 코드는 report.py에 있음)
function shareOf() {
  const d = lastDiag();
  if (!d) return { ok: false, error: '진단서가 없습니다 — 먼저 "지금 검사"를 누르세요' };
  const sm = readJSON(path.join(d.dir, 'summary.json'), {}) || {};
  const sh = sm.share || {};
  const f = sh.file && path.join(d.dir, path.basename(sh.file));
  if (!f || !fs.existsSync(f)) return { ok: false, error: '공유용 파일이 없습니다 — "진단서 다시 만들기"를 누르세요' };
  return { ok: true, dir: d.dir, path: f, file: path.basename(f), hidden: sh.hidden || {}, at: d.at, stale: Verdict.stale(state().plan, d) };
}
ipcMain.handle('diag-share', withLock(async (_e, op) => {
  const s0 = shareOf();
  if (!s0.ok) return s0;
  if (op === 'reveal') { lastRevealed = s0.path; if (!IS_TEST) shell.showItemInFolder(s0.path); return s0; }
  if (op === 'open') { lastOpened = s0.path; if (!IS_TEST) shell.openPath(s0.path); return s0; }
  if (op !== 'info') return { ok: false, error: '모르는 요청' };
  return s0;
}));
// ---------- 다시 말한 것: refresh(모으기, 밖으로 안 보냄) · plan(무엇을 보낼지) · run(동의한 계획대로 Claude에게 보냄) · hide/show · unlike/like(비슷하다고 한 규칙이 아님/되돌림)
ipcMain.handle('repeats-view', () => readJSON(RP_VIEW, null));
ipcMain.handle('repeats', withLock(async (_e, op, arg) => {
  if (!['refresh', 'plan', 'run', 'hide', 'show', 'unlike', 'like'].includes(op)) return { ok: false, error: '모르는 요청' };
  if (updating) return { ok: false, error: '업데이트 중에는 하지 않습니다' };
  diagCancelled = false;
  const args = [RP_ENGINE, '--watch-stdin', '--store', RP_STORE, ...untilArgs()];
  let pick = [];   // 사람이 고른 것(뺀 프로젝트, 규칙을 뺌): 계획과 보내기에 똑같이 쓴다
  if (op === 'plan') {
    const { exclude, rules } = arg || {};
    pick = (Array.isArray(exclude) ? exclude.filter((x) => typeof x === 'string') : []).map((x) => `--exclude=${x}`);
    if (rules !== true) pick.push('--no-rules');
    args.push('--plan-json', ...pick);
  } else if (op === 'run') {
    const consent = planShown.repeats;
    if (!consent) return { ok: false, error: '계획을 먼저 보고 동의해야 합니다' };
    delete planShown.repeats;   // 동의 한 번에 실행 한 번
    if (Date.now() - consent.at > CONSENT_MS) return { ok: false, expired: true, error: '계획을 본 지 시간이 지나 보내지 않았습니다. 계획을 다시 보세요' };
    args.push('--run', '--yes', '--expect', consent.digest, ...consent.pick);
  } else if (op !== 'refresh') args.push(`--${op}=${String(arg)}`);
  fs.mkdirSync(DATA, { recursive: true });
  const env = await engineEnv();
  if (diagCancelled) return { ok: false, cancelled: true };
  const r = op === 'run' ? await whileMarked('repeats', () => runPy(args, env)) : await runPy(args, env);
  if (diagCancelled) return { ok: false, cancelled: true };
  if (r.code !== 0) return { ok: false, planChanged: r.code === 3, error: errLine(r.err, r.code) };
  let v;
  try { v = JSON.parse(r.out.trim().split('\n').pop()); } catch { return { ok: false, error: '엔진 출력을 읽지 못했습니다' }; }
  if (op === 'plan') {
    const canRun = !!v.claude && v.n > 0;
    if (canRun) planShown.repeats = { digest: v.digest, at: Date.now(), pick }; else delete planShown.repeats;
    return { ok: true, canRun, ...v };
  }
  writeJSON(RP_VIEW, v);
  if (op === 'refresh' && arg === 'scan') {   // 검사가 다 모은 때: 이 뒤에 알아본 것은 다음 검사가 한 일로 센다
    const last = listReports().pop();
    if (last) writeJSON(path.join(REPORTS, last.dir, 'gather.json'), { at: new Date().toISOString() });
  }
  try { fs.chmodSync(RP_VIEW, 0o600); } catch { /* 없으면 다음 검사에서 다시 씀 */ }
  return { ok: true, view: v };
}));
// ---------- 잃은 시간: refresh(재기) · mark/unmark(바꿨다고 표시, 앞뒤 견주기) · keep/unkeep(그대로 두기). 밖으로 보내는 것 없음
ipcMain.handle('gains-view', () => readJSON(GN_VIEW, null));
ipcMain.handle('gains', withLock(async (_e, op, arg) => {
  if (!['refresh', 'mark', 'unmark', 'keep', 'unkeep'].includes(op)) return { ok: false, error: '모르는 요청' };
  if (updating) return { ok: false, error: '업데이트 중에는 하지 않습니다' };
  diagCancelled = false;
  fs.mkdirSync(DATA, { recursive: true });
  const env = await engineEnv();
  if (diagCancelled) return { ok: false, cancelled: true };
  const r = await runPy([GN_ENGINE, '--watch-stdin', '--store', GN_STORE, '--history', REPORTS, ...untilArgs(), ...(op === 'refresh' ? [] : [`--${op}=${String(arg)}`])], env);
  if (diagCancelled) return { ok: false, cancelled: true };
  if (r.code !== 0) return { ok: false, error: errLine(r.err, r.code) };
  let v;
  try { v = JSON.parse(r.out.trim().split('\n').pop()); } catch { return { ok: false, error: '엔진 출력을 읽지 못했습니다' }; }
  writeJSON(GN_VIEW, v);
  try { fs.chmodSync(GN_VIEW, 0o600); } catch { /* 없으면 다음 검사에서 다시 씀 */ }
  return { ok: true, view: v };
}));
// ---------- 규칙 지킴: refresh(세기) · quick(걸렸는지 확인) · on/off(막기·알려 주기). 밖으로 보내는 것 없음, Claude 설정은 고치지 않음
const keepArgs = () => [KP_ENGINE, '--watch-stdin', '--store', KP_STORE, '--guard', KP_GUARD, '--repeats', RP_STORE, '--gains', GN_STORE, ...untilArgs()];
function keepSave(r) {
  if (r.code !== 0) return { ok: false, error: errLine(r.err, r.code) };
  let v;
  try { v = JSON.parse(r.out.trim().split('\n').pop()); } catch { return { ok: false, error: '엔진 출력을 읽지 못했습니다' }; }
  writeJSON(KP_VIEW, v);
  [KP_VIEW, KP_STORE].forEach((f) => { try { fs.chmodSync(f, 0o600); } catch { /* 없으면 다음 검사에서 다시 씀 */ } });
  return { ok: true, view: v };
}
ipcMain.handle('keep-view', () => readJSON(KP_VIEW, null));
ipcMain.handle('keep', withLock(async (_e, op, arg) => {
  if (!['refresh', 'quick', 'on', 'off', 'place'].includes(op)) return { ok: false, error: '모르는 요청' };
  if (updating) return { ok: false, error: '업데이트 중에는 하지 않습니다' };
  diagCancelled = false;
  fs.mkdirSync(DATA, { recursive: true });
  const env = await engineEnv();
  if (diagCancelled) return { ok: false, cancelled: true };
  const r = await runPy([...keepArgs(), ...(op === 'refresh' ? [] : ['--quick']), ...(op === 'on' || op === 'off' || op === 'place' ? [`--${op}=${String(arg)}`] : [])], env);
  return diagCancelled ? { ok: false, cancelled: true } : keepSave(r);
}));
// ---------- 문서 관리: refresh(읽어서 견주기) · snap(정리 전 사본) · role(읽히지 않는 문서의 역할) · skip·unskip(목록에서 빼기·되돌리기) · done(결과 닫기). 문서는 읽기만 하고 밖으로 보내지 않음
ipcMain.handle('docs-view', () => readJSON(DC_VIEW, null));
ipcMain.handle('docs', withLock(async (_e, op, arg) => {
  if (!['refresh', 'snap', 'role', 'done', 'skip', 'unskip'].includes(op)) return { ok: false, error: '모르는 요청' };
  if (updating) return { ok: false, error: '업데이트 중에는 하지 않습니다' };
  diagCancelled = false;
  fs.mkdirSync(DATA, { recursive: true });
  const env = await engineEnv();
  if (diagCancelled) return { ok: false, cancelled: true };
  const limit = ((readJSON(KP_VIEW, null) || {}).place || {}).limit;
  const more = op === 'snap' ? [].concat(arg).map((x) => `--snap=${String(x)}`) : op === 'role' ? ['--role', ...(Array.isArray(arg) ? arg.slice(0, 2).map(String) : [])] : op === 'done' ? ['--done'] : op === 'skip' || op === 'unskip' ? (Array.isArray(arg) ? arg : []).map((x) => `--${op}=${String(x)}`) : [];
  const r = await runPy([DC_ENGINE, '--watch-stdin', '--store', DC_STORE, '--copies', DC_COPIES, ...(limit ? [`--limit=${limit}`] : []), ...untilArgs(), ...more], env);
  if (diagCancelled) return { ok: false, cancelled: true };
  if (r.code !== 0) return { ok: false, error: errLine(r.err, r.code) };
  let v;
  try { v = JSON.parse(r.out.trim().split('\n').pop()); } catch { return { ok: false, error: '엔진 출력을 읽지 못했습니다' }; }
  writeJSON(DC_VIEW, v);
  [DC_VIEW, DC_STORE].forEach((f) => { try { fs.chmodSync(f, 0o600); } catch { /* 없으면 다음 검사에서 다시 씀 */ } });
  return { ok: true, view: v };
}));
// ---------- 전체 구조: refresh(읽어서 견주기) · pick(제안을 담기·그대로 두기·틀림·되돌리기) · plan(규칙 뜻 분석에서 보낼 것 보기) · run(동의한 것만 Claude로 보내기). run만 밖으로 보낸다
ipcMain.handle('layout-view', () => readJSON(LY_VIEW, null));
ipcMain.handle('layout', withLock(async (_e, op, arg) => {
  if (!['refresh', 'pick', 'sent', 'plan', 'run'].includes(op)) return { ok: false, error: '모르는 요청' };
  if (updating) return { ok: false, error: '업데이트 중에는 하지 않습니다' };
  diagCancelled = false;
  let more = [], pick = [];
  if (op === 'pick') more = ['--pick', ...(Array.isArray(arg) ? arg : []).slice(0, 2).map(String)];
  else if (op === 'sent') {      // 담은 것을 Claude Code에 맡겼다: 거기서 정한 것을 대화 기록에서 찾을 때 쓴다
    const keys = (Array.isArray(arg) ? arg : []).filter((x) => typeof x === 'string' && /^[a-z-]+\|[0-9a-f]{10}$/.test(x)).slice(0, 200);
    if (!keys.length) return { ok: false, error: '맡긴 것이 없습니다' };
    more = ['--sent', ...keys];
  } else if (op === 'plan') {
    const { exclude } = arg || {};
    pick = (Array.isArray(exclude) ? exclude.filter((x) => typeof x === 'string') : []).map((x) => `--exclude=${x}`);
    more = ['--plan-json', ...pick];
  } else if (op === 'run') {
    const consent = planShown.layout;
    if (!consent) return { ok: false, error: '계획을 먼저 보고 동의해야 합니다' };
    delete planShown.layout;   // 동의 한 번에 실행 한 번
    if (Date.now() - consent.at > CONSENT_MS) return { ok: false, expired: true, error: '계획을 본 지 시간이 지나 보내지 않았습니다. 계획을 다시 보세요' };
    more = ['--run', '--yes', '--expect', consent.digest, ...consent.pick];
  }
  fs.mkdirSync(DATA, { recursive: true });
  const env = await engineEnv();
  if (diagCancelled) return { ok: false, cancelled: true };
  const go = () => runPy([LY_ENGINE, '--watch-stdin', '--store', LY_STORE, '--docs', DC_STORE, ...untilArgs(), ...more], env);
  const r = op === 'run' ? await whileMarked('layout', go) : await go();
  if (diagCancelled) return { ok: false, cancelled: true };
  if (r.code !== 0) return { ok: false, planChanged: r.code === 3, error: errLine(r.err, r.code) };
  let v;
  try { v = JSON.parse(r.out.trim().split('\n').pop()); } catch { return { ok: false, error: '엔진 출력을 읽지 못했습니다' }; }
  if (op === 'plan') {
    const canRun = !!v.claude && v.n > 1;
    if (canRun) planShown.layout = { digest: v.digest, at: Date.now(), pick }; else delete planShown.layout;
    return { ok: true, canRun, ...v };
  }
  writeJSON(LY_VIEW, v);
  const book = fbBook();
  if (Feedback.move(book.marks, v.moved)) writeJSON(FB_STORE, book);
  [LY_VIEW, LY_STORE].forEach((f) => { try { fs.chmodSync(f, 0o600); } catch { /* 없으면 다음 검사에서 다시 씀 */ } });
  return { ok: true, view: v };
}));
// 자동 확인: macOS가 하루 한 번 앱을 창 없이 열어 세고 닫는다. 사람이 설정에서 켤 때만 등록한다
const AUTO_ID = 'local.agent-doctor.keep';
const AUTO_HOUR = 10;
const AUTO_FILE = path.join(process.env.CA_AGENTS_DIR || path.join(require('os').homedir(), 'Library', 'LaunchAgents'), `${AUTO_ID}.plist`);
const xmlEsc = (t) => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const launchctl = (...a) => (process.env.CA_AGENTS_DIR ? true : spawnSync('/bin/launchctl', a, { timeout: 10000 }).status === 0);
function autoOn() {
  if (!app.isPackaged && !process.env.CA_AGENTS_DIR) return { ok: false, error: '개발 중인 앱에서는 켤 수 없습니다' };
  if (process.execPath.includes('/AppTranslocation/') || process.execPath.startsWith('/Volumes/')) return { ok: false, error: '앱을 응용 프로그램 폴더로 옮긴 뒤 켜세요' };
  fs.mkdirSync(path.dirname(AUTO_FILE), { recursive: true });
  fs.writeFileSync(AUTO_FILE, `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>${AUTO_ID}</string>
<key>ProgramArguments</key><array><string>${xmlEsc(process.execPath)}</string><string>--keep-check</string></array>
<key>StartCalendarInterval</key><dict><key>Hour</key><integer>${AUTO_HOUR}</integer><key>Minute</key><integer>0</integer></dict>
<key>ProcessType</key><string>Background</string>
</dict></plist>
`);
  launchctl('bootout', `gui/${process.getuid()}/${AUTO_ID}`);   // 이미 등록돼 있으면 새 내용으로
  if (launchctl('bootstrap', `gui/${process.getuid()}`, AUTO_FILE)) return { ok: true };
  fs.rmSync(AUTO_FILE, { force: true });
  return { ok: false, error: 'macOS가 등록을 받아 주지 않았습니다' };
}
const NOTIFY_WAIT = 3000;
function notify(title, body) {
  if (IS_TEST) return Promise.resolve(true);
  if (!Notification.isSupported()) return Promise.resolve(false);
  return new Promise((done) => {                       // macOS가 막으면(허용 안 함·서명 문제) 다른 길로 띄우지 않고 앱에서 알린다
    const n = new Notification({ title, body });
    n.on('failed', () => done(false));
    n.on('show', () => done(true));
    setTimeout(() => done(true), NOTIFY_WAIT);         // 허락을 묻는 창이 떠 있는 동안에는 아무 소식이 없다
    n.show();
  });
}
ipcMain.handle('auto', async (_e, op) => {
  let r = { ok: true };
  if (op === 'on') {
    r = autoOn();
    if (r.ok) r.quiet = !(await notify('자동 확인을 켰습니다', '지켜지던 규칙을 다시 자주 어길 때만 이렇게 알려 드립니다.'));   // 이때 macOS가 알림을 허락할지 묻는다
  } else if (op === 'off') {
    launchctl('bootout', `gui/${process.getuid()}/${AUTO_ID}`);
    fs.rmSync(AUTO_FILE, { force: true });
  }
  return { ...r, on: fs.existsSync(AUTO_FILE) };
});
const KEEP_CHECK = process.argv.includes('--keep-check');
async function keepCheck() {
  if (app.dock) app.dock.hide();
  if (!fs.existsSync(KP_STORE)) return app.exit(0);   // 아직 검사한 적이 없다
  const r = keepSave(await runPy([...keepArgs(), '--no-files'], await engineEnv()));   // 규칙 파일은 다시 읽지 않는다: 폴더 접근을 묻는 창이 혼자 뜨지 않게
  const bad = r.ok ? r.view.rules.filter((x) => (r.view.relapsed || []).includes(x.key)) : [];
  if (process.env.CA_NOTIFY_FILE) fs.writeFileSync(process.env.CA_NOTIFY_FILE, JSON.stringify(bad.map((x) => x.key)));   // 앱 시험
  else if (bad.length) { await notify('지켜지던 규칙을 다시 어기고 있습니다', `${bad[0].text} · 이번 주 ${bad[0].week[1]}번${bad.length > 1 ? ` · 그 밖에 ${bad.length - 1}가지` : ''}`); }
  app.exit(0);
}
// ---------- 이번 주 한 일: 대화 기록과 git 저장소를 읽기만 한다. 밖으로 보내는 것 없음
ipcMain.handle('work-view', () => readJSON(WK_VIEW, null));
ipcMain.handle('work', withLock(async () => {
  if (updating) return { ok: false, error: '업데이트 중에는 하지 않습니다' };
  diagCancelled = false;
  fs.mkdirSync(DATA, { recursive: true });
  const env = await engineEnv();
  if (diagCancelled) return { ok: false, cancelled: true };
  const r = await runPy([WK_ENGINE, '--watch-stdin', ...untilArgs()], env);
  if (diagCancelled) return { ok: false, cancelled: true };
  if (r.code !== 0) return { ok: false, error: errLine(r.err, r.code) };
  let v;
  try { v = JSON.parse(r.out.trim().split('\n').pop()); } catch { return { ok: false, error: '엔진 출력을 읽지 못했습니다' }; }
  writeJSON(WK_VIEW, v);
  try { fs.chmodSync(WK_VIEW, 0o600); } catch { /* 없으면 다음 검사에서 다시 씀 */ }
  return { ok: true, view: v };
}));
ipcMain.handle('diag-plan-clear', () => { delete planShown.measure; delete planShown.review; delete planShown.repeats; delete planShown.layout; return true; });  // 계획 창에서 취소하면 동의도 지운다
ipcMain.handle('diag-open', (_e, anchor) => {
  const d = lastDiag();
  if (!d) return false;
  const file = path.join(d.dir, 'index.html');
  const a = typeof anchor === 'string' && /^[a-z0-9-]{1,20}$/.test(anchor) ? anchor : '';  // 진단서 안 자리(개선안 등)만, 다른 글은 받지 않음
  let target = file;
  if (a) {  // macOS는 파일 주소의 # 뒤를 브라우저에 넘기지 않는다 → 진단서 폴더의 작은 안내 파일을 열어 브라우저 안에서 그 자리로 넘긴다
    target = path.join(d.dir, `go-${a}.html`);
    fs.writeFileSync(target, `<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=index.html#${a}"><script>location.replace("index.html#${a}")</script><a href="index.html#${a}">진단서로 가기</a>`);
  }
  lastOpened = target;
  if (!IS_TEST) shell.openPath(target);
  return true;
});

ipcMain.handle('state', () => state());
// 스스로 바꿀 앱의 위치(…/Agent Doctor.app). 개발 중인 앱·설치 파일 안에서 연 앱·격리 위치(AppTranslocation)에서 연 앱은 바꾸지 않는다
function updateTarget() {
  if (process.env.CA_UPDATE_TARGET) return process.env.CA_UPDATE_TARGET;  // 앱 시험: 가짜 깔린 앱
  if (!app.isPackaged) return null;
  const b = path.resolve(process.execPath, '..', '..', '..');
  if (!b.endsWith('.app') || b.includes('/AppTranslocation/') || b.startsWith('/Volumes/')) return null;
  return b;
}
let relaunchAsked = false;  // 앱 시험: 다시 열기를 요청했는지
let updating = false;
ipcMain.handle('check-update', async () => {
  const cur = app.getVersion();
  try {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 10000);
    const r = await net.fetch(process.env.CA_UPDATE_URL || RELEASE_API, { headers: { Accept: 'application/vnd.github+json' }, signal: ctl.signal });  // Chromium 네트워크: 회사 프록시 설정을 따른다
    clearTimeout(timer);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const j = await r.json();
    const latest = String(j.tag_name || '').replace(/^v/, '');
    if (!/^\d+\.\d+\.\d+/.test(latest)) throw new Error('버전 번호를 읽지 못함');
    return newer(latest, cur) ? { state: 'new', cur, latest, page: j.html_url, cmd: require('./package.json').installCommand, self: !!updateTarget() } : { state: 'latest', cur, latest, page: RELEASES };  // 페이지 주소는 열 때(open-release) 이 저장소 Release인지 본다
  } catch (e) {
    return { state: 'error', cur, error: String((e && e.message) || e), page: RELEASES };
  }
});
// 지금 업데이트: 최신 Release의 dmg를 받아 → Release에 적힌 sha256과 대조 → 옆에 새 버전을 복사 → 옛 버전과 바꿔치기 → 다시 연다.
// 설치 명령(install-app.sh)과 같은 일을 앱 안에서 한다. 앱이 직접 받은 파일에는 "인터넷에서 받음" 표시가 붙지 않는다. 실패하면 깔린 앱은 그대로
const UPD_WAIT = 120000;
async function doUpdate(idle) {      // idle: 화면에서 사람이 시작한 검사가 돌지 않음
  const target = updateTarget();
  if (!target) return { ok: false, error: '이 위치에서 연 앱은 스스로 바꿀 수 없습니다' };
  if (updating) return { ok: false, error: '이미 업데이트하는 중입니다' };
  const say = (m) => win && win.webContents.send('update-progress', m);
  if ((child || diagLock) && !(idle === true && lockOp === 'refresh')) return { ok: false, busy: true, error: '검사·진단이 끝난 뒤에 다시 눌러 주세요' };
  updating = true;      // 기다리는 동안 다른 일이 새로 시작되지 않게 먼저 잠근다
  if (child || diagLock) say('문서를 다시 읽는 중입니다. 끝나면 업데이트합니다…');
  for (const end = Date.now() + UPD_WAIT; child || diagLock;) {
    if (Date.now() > end) { updating = false; return { ok: false, busy: true, error: '문서를 읽는 일이 끝나지 않았습니다. 잠시 뒤 다시 눌러 주세요' }; }
    await new Promise((r) => setTimeout(r, 200));
  }
  const tmp = path.join(DATA, 'update');
  const mnt = path.join(tmp, 'mnt');
  const nw = target + '.new';
  const old = target + '.old';
  let attached = false;
  const sh = (cmd, args) => { const r = spawnSync(cmd, args, { encoding: 'utf8', timeout: 300000 }); if (r.status !== 0) throw new Error(`${cmd} 실패: ${(r.stderr || '').trim().slice(0, 120)}`); };
  try {
    fs.rmSync(tmp, { recursive: true, force: true });
    fs.mkdirSync(tmp, { recursive: true });
    say('최신 버전을 확인하는 중…');
    const r0 = await net.fetch(process.env.CA_UPDATE_URL || RELEASE_API, { headers: { Accept: 'application/vnd.github+json' } });
    if (!r0.ok) throw new Error(`GitHub에 연결하지 못했습니다(HTTP ${r0.status})`);
    const j = await r0.json();
    const a = (j.assets || []).find((x) => /-arm64\.dmg$/.test(x.name || ''));
    if (!a) throw new Error('최신 Release에 Apple Silicon 설치 파일이 없습니다');
    const want = String(a.digest || '').replace(/^sha256:/, '');
    if (!/^[0-9a-f]{64}$/.test(want)) throw new Error('Release에 설치 파일의 지문(sha256)이 없어 받은 파일을 확인할 수 없습니다');
    const r = await net.fetch(a.browser_download_url, { cache: 'no-store' });   // 받은 설치 파일이 앱 캐시에 쌓이지 않게
    if (!r.ok || !r.body) throw new Error(`설치 파일을 받지 못했습니다(HTTP ${r.status})`);
    const total = Number(r.headers.get('content-length')) || a.size || 0;
    const file = path.join(tmp, 'app.dmg');
    const out = fs.createWriteStream(file);
    const h = require('crypto').createHash('sha256');
    let got = 0;
    let shown = -1;
    for await (const chunk of r.body) {
      const b = Buffer.from(chunk);
      h.update(b);
      if (!out.write(b)) await new Promise((res) => out.once('drain', res));
      got += b.length;
      const pct = total ? Math.floor((got * 100) / total) : -1;
      if (pct !== shown && pct % 5 === 0) { shown = pct; say(`받는 중… ${pct}%`); }
    }
    await new Promise((res, rej) => out.end((e) => (e ? rej(e) : res())));
    if (h.digest('hex') !== want) throw new Error('받은 파일의 지문이 Release에 적힌 것과 달라 바꾸지 않았습니다');
    say('설치하는 중…');
    sh('hdiutil', ['attach', '-quiet', '-nobrowse', '-readonly', '-mountpoint', mnt, file]);
    attached = true;
    const src = path.join(mnt, 'Agent Doctor.app');
    if (!fs.existsSync(src)) throw new Error('설치 파일 안에 Agent Doctor.app이 없습니다');
    try { fs.accessSync(path.dirname(target), fs.constants.W_OK); } catch { throw new Error(`${path.dirname(target)}에 쓸 권한이 없습니다`); }
    fs.rmSync(nw, { recursive: true, force: true });
    sh('ditto', [src, nw]);
    sh('hdiutil', ['detach', '-quiet', mnt]);
    attached = false;
    fs.rmSync(old, { recursive: true, force: true });
    fs.renameSync(target, old);  // 옛 버전을 옆으로 → 새 버전을 제자리로(실패하면 옛 버전을 되돌린다)
    try { fs.renameSync(nw, target); } catch (e) { fs.renameSync(old, target); throw e; }
    fs.rmSync(old, { recursive: true, force: true });
    say('바꿨습니다. 새 버전으로 다시 엽니다…');
    if (process.env.CA_NO_RELAUNCH) relaunchAsked = true;
    else setTimeout(() => { app.relaunch(); app.exit(0); }, 1200);
    return { ok: true };
  } catch (e) {
    return { ok: false, error: String((e && e.message) || e) };
  } finally {
    if (attached) spawnSync('hdiutil', ['detach', '-force', '-quiet', mnt], { timeout: 60000 });
    fs.rmSync(nw, { recursive: true, force: true });  // 성공했으면 이미 제자리로 옮겨져 없다
    fs.rmSync(tmp, { recursive: true, force: true });
    updating = false;
  }
}
ipcMain.handle('do-update', (_e, idle) => doUpdate(idle));
// 의견: 틀렸다고 표시한 것과 앱이 스스로 찾은 것을 모아 두고, 사람이 "보내기"를 누를 때만 받는 창구로 보낸다
const fbUrl = () => process.env.CA_FEEDBACK_URL || (require('./package.json').feedback || {}).url || '';
const fbBook = () => { const b = readJSON(FB_STORE, null) || {}; return { marks: b.marks && typeof b.marks === 'object' ? b.marks : {}, sent: Array.isArray(b.sent) ? b.sent : [] }; };
function fbData() {
  const st = state();
  const p = st.plan && st.plan.format === Verdict.PLAN_FORMAT ? st.plan : null;
  let err = ''; try { err = fs.readFileSync(ERR_FILE, 'utf8'); } catch { /* 오류 기록 없음 */ }
  const names = ((p && p.targets) || []).flatMap((t) => [t.name, path.basename(t.top || '')]);
  return { home: homeDir(), user: require('os').userInfo().username, projects: [...new Set(names)], plan: p || {}, gains: readJSON(GN_VIEW, null), layout: readJSON(LY_VIEW, null), err, now: Date.now() };
}
function fbView() {
  const b = fbBook();
  return { ready: !!fbUrl(), why: Feedback.WHY, marks: Object.entries(b.marks).map(([key, x]) => ({ key, ...x })), auto: Feedback.auto(fbData()).filter((x) => !b.sent.includes(x.id)), app: app.getVersion(), os: `macOS ${process.getSystemVersion()} · ${process.arch}` };
}
ipcMain.handle('feedback-view', () => fbView());
ipcMain.handle('feedback-mark', (_e, { key, why } = {}) => {   // 누른 때의 판단을 그대로 적어 둔다(다음 검사에서 사라져도 보낼 수 있게)
  const b = fbBook();
  if (!why) delete b.marks[key]; else { const x = Feedback.wrong(fbData(), String(key), why); if (!x) return { ok: false, error: '그 항목을 찾지 못했습니다. 다시 검사한 뒤 눌러 주세요.' }; b.marks[key] = x; }
  writeJSON(FB_STORE, b);
  return { ok: true, view: fbView() };
});
let fbBusy = false;
ipcMain.handle('feedback-send', async (_e, { text, ids, pictures } = {}) => {
  if (fbBusy) return { ok: false, error: '보내는 중입니다' };
  const url = fbUrl();
  if (!url) return { ok: false, error: '이 버전에는 받는 곳이 아직 없습니다' };
  const v = fbView(); const want = new Set(ids || []);
  const items = [...v.marks, ...v.auto].filter((x) => want.has(x.id));   // 화면이 준 글이 아니라 여기서 모은 것만 보낸다
  const body = JSON.stringify({ v: 1, app: v.app, os: v.os, text: String(text || '').trim().slice(0, 5000), items: items.slice(0, 40).map(({ kind, title, why, lines }) => ({ kind, title, ...(why ? { why } : {}), lines })), pictures: (pictures || []).slice(0, 3) });
  const ctl = new AbortController(); const t = setTimeout(() => ctl.abort(), 60000);
  fbBusy = true;
  try {
    const r = await net.fetch(url, { method: 'POST', headers: { 'content-type': 'application/json' }, body, signal: ctl.signal, credentials: 'omit' });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || !j.ok) return { ok: false, error: String(j.error || `받는 곳이 답하지 않습니다(${r.status})`).slice(0, 120) };
    const b = fbBook();
    for (const x of items.slice(0, 40)) { if (x.key) { if ((b.marks[x.key] || {}).id === x.id) delete b.marks[x.key]; } else b.sent.push(x.id); }
    b.sent = b.sent.slice(-200);
    writeJSON(FB_STORE, b);
    return { ok: true, pictures: Number(j.pictures) || 0, view: fbView() };
  } catch { return { ok: false, error: '인터넷에 연결하지 못했습니다' }; } finally { clearTimeout(t); fbBusy = false; }
});
ipcMain.handle('open-release', (_e, page) => { openExternal(isReleasePage(page) ? page : RELEASES); return true; });

// 마지막 검사 뒤 바뀐 것(플러그인·규칙·훅). 읽기만 한다
const homeDir = () => process.env.CA_ENGINE_HOME || app.getPath('home');
ipcMain.handle('since', () => {
  const last = listReports().pop();
  const was = last && readJSON(path.join(REPORTS, last.dir, 'since.json'), null);
  return was && Array.isArray(was.files) ? Since.diff(was, homeDir()) : [];
});
let scanOut = '';   // 지금(또는 마지막) 검사의 결과 폴더
ipcMain.handle('scan', () => new Promise((resolve) => {
  if (child || diagLock) return resolve({ ok: false, busy: true });  // 검사·진단은 한 번에 하나
  if (updating) return resolve({ ok: false, error: '업데이트 중에는 검사하지 않습니다' });
  const py = findPython();
  if (!py) return resolve({ ok: false, error: 'python3를 찾지 못했습니다' });
  const stamp = new Date().toISOString().replace(/[:T]/g, '-').slice(0, 19);
  const out = path.join(REPORTS, stamp);
  scanOut = out;
  fs.mkdirSync(REPORTS, { recursive: true });
  if (!fs.existsSync(CONFIG)) writeJSON(CONFIG, { checks: { vague: { enabled: false } }, targets_include: [], targets_exclude: [] });
  try {   // AI가 지시서에 적은 결과를 먼저 받는다: 그대로 두기로 한 것은 이번 검사부터 빠진다
    const book = readJSON(AI_BOOK, []);
    const ig = { ids: [], items: [], ...readJSON(IGNORE, {}) };
    const rd = (p) => { try { return fs.readFileSync(p, 'utf8'); } catch { return ''; } };
    const today = new Date().toISOString().slice(0, 10);
    const n = AiResult.collect(book, ig, rd, today);
    const past = AiResult.past(book, ig, rd, today);                 // 지난 결정: 다시 나온 항목에 함께 적는다
    if (n || JSON.stringify(past) !== JSON.stringify(ig.past || {})) writeJSON(IGNORE, { ...ig, past });
    if (book.length) writeJSON(AI_BOOK, book);
  } catch { /* 못 읽으면 지금까지처럼 모두 보인다 */ }
  const args = ['-B', ENGINE, '--out', out, '--progress-json', '--config', CONFIG, '--ignore', IGNORE];  // -B: 묶은 앱 안에 캐시 파일(__pycache__)을 쓰지 않게
  const prev = listReports();
  if (prev.length) args.push('--compare', path.join(REPORTS, prev[prev.length - 1].dir));
  if (process.env.CA_UNTIL) args.push('--until', process.env.CA_UNTIL);
  const env = { ...process.env };
  if (process.env.CA_ENGINE_HOME) env.HOME = process.env.CA_ENGINE_HOME;
  let err = '';
  cancelled = false;
  child = spawn(py, args, { env });
  spawnCount += 1;
  child.on('error', (e) => { err += String(e); });
  let buf = '';
  child.stdout.on('data', (d) => {
    buf += d.toString();
    const lines = buf.split('\n');
    buf = lines.pop();
    for (const l of lines) {
      if (l.startsWith('{')) { try { win && win.webContents.send('progress', JSON.parse(l)); } catch { /* 진행 줄이 아니면 무시 */ } }
    }
  });
  child.stderr.on('data', (d) => { err += d.toString(); });
  child.on('close', (code) => {
    child = null;
    if (code === 0) {
      const { back_ids: back = [], moved_ids: moved = {} } = readJSON(path.join(out, 'plan.json'), {}) || {};
      if (Object.keys(moved).length) writeJSON(IGNORE, AiResult.rename({ ids: [], items: [], ...readJSON(IGNORE, {}) }, moved));
      if (back.length) writeJSON(IGNORE, AiResult.release({ ids: [], items: [], ...readJSON(IGNORE, {}) }, back));
      try { writeJSON(path.join(out, 'since.json'), Since.snap((readJSON(path.join(out, 'plan.json'), {}) || {}).watch || [], homeDir())); } catch { /* 못 남기면 "바뀐 것"만 안 보인다 */ }
      Tidy.tidy(REPORTS);   // 한 번에 수십 MB씩 쌓인다: 최근 몇 번만 자세히 두고, 건수와 앞뒤 비교는 모두 남긴다
      return resolve({ ok: true, dir: out });
    }
    try { fs.rmSync(out, { recursive: true, force: true }); } catch { /* 남으면 설정의 "지금 정리"가 지운다 */ }   // 만들다 만 결과
    if (cancelled) return resolve({ ok: false, cancelled: true });
    try { fs.mkdirSync(DATA, { recursive: true }); fs.writeFileSync(ERR_FILE, `${new Date().toISOString()} 엔진 종료 코드 ${code}\n${err}`); } catch { /* 기록 못 해도 화면에는 보인다 */ }
    const line = err.split('\n').find((l) => l.startsWith('오류:')) || err.trim().split('\n').pop() || `엔진 종료 코드 ${code}`;
    resolve({ ok: false, error: line.replace(/^오류:\s*/, ''), errFile: ERR_FILE });
  });
}));

ipcMain.handle('cancel', () => { if ((child && child.diag) || diagLock) { killDiag(); } else if (child) { cancelled = true; child.kill(); } return true; });  // 진단 중이면 claude까지 묶음째

ipcMain.handle('ignore', (_e, { id, item, add }) => {
  const ig = readJSON(IGNORE, { ids: [], items: [] });
  ig.ids = ig.ids.filter((x) => x !== id);
  ig.items = (ig.items || []).filter((x) => x.id !== id);
  if (add) { ig.ids.push(id); ig.items.push({ ...item, id, added: new Date().toISOString().slice(0, 10) }); }
  writeJSON(IGNORE, ig);
  return ig;
});

ipcMain.handle('config', (_e, cfg) => {  // 화면이 처음 읽어 둔 설정으로 덮어써도, 고른 claude 위치는 지금 파일의 것을 지킨다
  const cur = readJSON(CONFIG, {}) || {};
  const next = { ...cfg };
  if (cur.claude_path) next.claude_path = cur.claude_path; else delete next.claude_path;
  writeJSON(CONFIG, next);
  return next;
});
ipcMain.handle('pick-folder', async (_e, title) => {  // 설정 "폴더 추가": Finder 선택 창
  if (process.env.CA_PICK_DIR) return process.env.CA_PICK_DIR;  // 앱 시험: 창 대신 이 폴더
  const r = await dialog.showOpenDialog(win, { title: String(title || '폴더 고르기'), properties: ['openDirectory', 'createDirectory'] });
  return r.canceled || !r.filePaths.length ? null : r.filePaths[0];
});
let copyFail = false;  // 앱 시험: 복사 실패 길
ipcMain.handle('copy', async (_e, text) => { try { if (copyFail) throw new Error('시험: 복사 실패'); await clipboard.writeText(text); return true; } catch { return false; } });  // Electron 45: Promise. 실패하면 false(화면이 "복사했습니다"라고 하지 않게)
const IS_TEST = process.argv.some((a) => a.startsWith('--selftest') || a.startsWith('--shots'));  // 시험 중에는 사람 화면에 다른 창을 띄우지 않는다
let lastExternal = '';  // 앱 시험에서 바깥 주소를 무엇으로 열려 했는지 확인용
const savedReports = new Set();  // 사람이 저장한 AI 보고서(다운로드 폴더 등)
function realOr(p) { try { return fs.realpathSync(p); } catch { return path.resolve(p); } }
// 화면이 열어 달라는 경로는 결과·앱 데이터 폴더, Claude Code 설정 폴더, 점검 대상 폴더, 저장한 보고서 안만 연다
function allowedPath(p) {
  const r = realOr(p);
  const home = process.env.CA_ENGINE_HOME || app.getPath('home');
  const plan = (state().plan || {});
  const roots = [DATA, path.join(home, '.claude'), ...((plan.targets || []).filter((t) => t.included).map((t) => t.top))].filter(Boolean).map(realOr);
  return savedReports.has(r) || roots.some((x) => r === x || r.startsWith(x + path.sep));
}
// 전체 구조가 근거로 보인 프로젝트의 파일: 대화 기록이 있는 곳은 검사 대상에서 빠졌어도 본다
function layoutPath(p) {
  const v = readJSON(LY_VIEW, null) || {}, r = realOr(p);
  return (Array.isArray(v.projects) ? v.projects : []).flatMap((x) => [x.dir, ...(x.dirs || [])]).filter((d) => typeof d === 'string' && d.length > 1).map(realOr).some((d) => r.startsWith(d + path.sep));
}
function openExternal(url) {  // 바깥 주소는 https만, 기본 브라우저로
  if (!/^https:\/\//.test(String(url))) return;
  lastExternal = url;
  if (!IS_TEST) shell.openExternal(url);
}
// Claude Code를 말이 채워진 채로 연다. 사람이 Enter를 눌러야 시작하고, 앱은 설정을 바꾸지 않는다
let linkApp = null;   // 앱 시험: 여는 앱이 있는 PC·없는 PC 흉내
const claudeLinkOn = () => !!(linkApp === null ? app.getApplicationNameForProtocol(ClaudeLink.SCHEME) : linkApp);
ipcMain.handle('claude-link', (_e, req) => { const { cwd, text } = req || {}; return !claudeLinkOn() ? false : typeof text === 'string' && !ClaudeLink.fits(realOr(String(cwd || '/')), text.trim()) ? 'paste' : 'fill'; });   // 긴 글은 채우지 못해 붙여 넣는다
ipcMain.handle('claude-open', async (_e, req) => {
  if (!claudeLinkOn()) return { ok: false, error: '이 Mac에는 아직 Claude Code를 여는 길이 등록돼 있지 않습니다' };
  const st = state();
  const roots = ((st.plan || {}).targets || []).filter((t) => t.included).map((t) => t.top)
    .concat((((st.diag || {}).summary || {}).only || []).flatMap((x) => x.projects || [])).filter(Boolean)
    .concat(ClaudeLink.places(homeDir(), readJSON(LY_VIEW, null), readJSON(DC_VIEW, null)));
  const r = ClaudeLink.build(req || {}, homeDir(), roots);
  if (!r.ok) return r;
  lastExternal = r.url;
  if (IS_TEST) return { ok: true, test: true, paste: r.paste };
  try { await shell.openExternal(r.url); return { ok: true, paste: r.paste }; } catch (e) { return { ok: false, error: `Claude Code를 열지 못했습니다(${String((e && e.message) || e).slice(0, 80)})` }; }
});
ipcMain.handle('open-path', async (_e, p0) => {
  const p = String(p0 || '').replace(/^~(?=\/)/, process.env.CA_ENGINE_HOME || app.getPath('home'));   // 결과 파일은 홈을 ~로 줄여 적는다
  if (!p || !fs.existsSync(p)) return { ok: false, error: '파일이 없습니다' };
  if (!allowedPath(p) && !(layoutPath(p) && /\.md$/i.test(realOr(p)))) return { ok: false, error: '점검 대상·결과 폴더 밖의 파일은 열 수 없습니다' };
  if (IS_TEST) return { ok: true, test: true };
  const e = await shell.openPath(p);
  return { ok: !e, error: e };
});
ipcMain.handle('open-report', (_e, { dir, page }) => {
  const p = path.join(dir, page || 'index.html');
  lastOpened = p;
  if (process.argv.some((a) => a.startsWith('--selftest'))) return '';  // 시험 중에는 브라우저를 띄우지 않는다
  return shell.openPath(p);
});
ipcMain.handle('show-in-folder', (_e, p) => { if (!p || !fs.existsSync(p) || !(allowedPath(p) || layoutPath(p))) return false; if (!IS_TEST) shell.showItemInFolder(p); return true; });

// AI에게 넘길 지시서: 다운로드 폴더에 바로 두고, 엔진이 결과 폴더에서 그 묶음만 Markdown으로 쓴다(숨김 항목은 뺌)
const AI_SCOPE = { all: 'act', red: 'red', yellow: 'yellow', gray: 'gray' };
function uniquePath(dir, name) {
  const ext = path.extname(name);
  const base = name.slice(0, name.length - ext.length);
  let p = path.join(dir, name);
  for (let n = 2; fs.existsSync(p); n += 1) p = path.join(dir, `${base}-${n}${ext}`);
  return p;
}
ipcMain.handle('ai-report-saveas', async (_e, src) => {  // 만든 지시서를 사람이 고른 곳에도 둔다
  if (!src || !savedReports.has(realOr(src)) || !fs.existsSync(src)) return { ok: false, error: '지시서 파일이 없습니다' };
  let dst;
  if (process.env.CA_SAVE_DIR) {  // 앱 시험: 저장 창 대신 이 폴더에
    fs.mkdirSync(process.env.CA_SAVE_DIR, { recursive: true });
    dst = uniquePath(process.env.CA_SAVE_DIR, path.basename(src));
  } else {
    const r = await dialog.showSaveDialog(win, { title: 'AI에게 넘길 지시서를 다른 곳에 저장', defaultPath: src, filters: [{ name: 'Markdown', extensions: ['md'] }] });
    if (r.canceled || !r.filePath) return { ok: false, canceled: true };
    dst = r.filePath;
  }
  try { fs.copyFileSync(src, dst); } catch (e) { return { ok: false, error: `저장하지 못했습니다: ${e.code || e.message}` }; }
  savedReports.add(realOr(dst));
  try { writeJSON(AI_BOOK, AiResult.alsoAt(readJSON(AI_BOOK, []), src, dst)); } catch { /* 처음 만든 자리의 것은 읽는다 */ }
  return { ok: true, path: dst };
});
ipcMain.handle('ai-report', async (_e, { dir, filter }) => {
  const py = findPython();
  if (!py) return { ok: false, error: 'python3를 찾지 못했습니다' };
  if (!dir || !fs.existsSync(path.join(dir, 'plan.json'))) return { ok: false, error: '검사 결과가 없습니다. 먼저 검사하세요.' };
  const scope = AI_SCOPE[filter] || 'act';
  const now = String((readJSON(path.join(dir, 'plan.json'), {}) || {}).now || '');  // 검사 시각(이 PC 시각). 결과 폴더 이름은 세계 표준시라 날짜가 하루 다를 수 있다
  const stamp = /^\d{4}-\d\d-\d\dT\d\d:\d\d/.test(now) ? now.replace(/^(\d{4}-\d\d-\d\d)T(\d\d):(\d\d).*/, '$1-$2$3') : path.basename(dir);
  const name = `agent-doctor-ai-report-${stamp}-${scope}.md`;
  // 저장 창 없이 다운로드 폴더에 둔다(같은 이름이 있으면 덮어쓰지 않고 -2, -3…). 다른 곳에 두려면 화면의 "다른 곳에 저장…"
  const dlDir = process.env.CA_DOWNLOADS_DIR || (IS_TEST ? path.join(DATA, 'downloads') : app.getPath('downloads'));  // 앱 시험·화면 찍기는 사람의 다운로드 폴더에 쓰지 않는다
  fs.mkdirSync(dlDir, { recursive: true });
  const dst = uniquePath(dlDir, name);
  const env = { ...process.env };
  if (process.env.CA_ENGINE_HOME) env.HOME = process.env.CA_ENGINE_HOME;
  // 엔진은 앱 데이터 폴더에 쓰고, 사람이 저장 창에서 고른 자리로는 앱이 옮긴다(다운로드·문서 폴더 접근 허용 창이 python 몫으로 따로 뜨지 않게)
  const tmp = path.join(DATA, `ai-report-${process.pid}.tmp.md`);
  lastReportOut = tmp;
  const dg = lastDiag();   // 지시서도 진단서와 같은 권고를 하게(지금 검사로 만든 진단서일 때만)
  const summaryArgs = dg && !Verdict.stale(planOf(dir), dg) ? ['--diag-summary', path.join(dg.dir, 'summary.json')] : [];
  fs.mkdirSync(DATA, { recursive: true });
  const r = spawnSync(py, ['-B', ENGINE, '--ai-report', dir, '--scope', scope, '--report-out', tmp, '--ignore', IGNORE, '--progress-json', ...summaryArgs], { env, encoding: 'utf8', timeout: 60000 });
  try {
    if (r.status !== 0) return { ok: false, error: (r.stderr || '').trim().split('\n').pop() || `엔진 종료 코드 ${r.status}` };
    let out;
    try { out = JSON.parse(r.stdout.trim().split('\n').pop()); } catch { return { ok: false, error: '엔진 출력을 읽지 못했습니다' }; }
    try { fs.copyFileSync(tmp, dst); } catch (e) { return { ok: false, error: `저장하지 못했습니다: ${e.code || e.message}` }; }
    savedReports.add(realOr(dst));
    const inside = fs.readFileSync(dst, 'utf8');
    try { writeJSON(AI_BOOK, AiResult.remember(readJSON(AI_BOOK, []), dst, ((planOf(dir) || {}).rows || []).filter((x) => inside.includes(`| \`${x.id}\` |`)), new Date().toISOString())); } catch { /* 기억하지 못하면 "그대로 둠"만 못 받는다 */ }
    return { ok: true, scope, ...out, path: dst };
  } finally { try { fs.unlinkSync(tmp); } catch { /* 없으면 그만 */ } }
});

function createWindow() {
  win = new BrowserWindow({
    width: 1120, height: 760, minWidth: 900, minHeight: 600, title: 'AI 설정 진단',
    show: !process.argv.some((a) => a.startsWith('--selftest') || a.startsWith('--killtest') || a.startsWith('--shellquit')),
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  // 앱 창은 앱 화면만 보인다: 링크를 눌러도 창이 바깥 사이트로 넘어가지 않고, 주소는 기본 브라우저로 연다(바깥 페이지가 앱 기능을 부를 수 없게)
  const home = require('url').pathToFileURL(path.join(__dirname, 'renderer', 'index.html')).href;
  win.webContents.on('will-navigate', (e, url) => { if (url.split('#')[0] === home) return; e.preventDefault(); openExternal(url); });  // 앱 자기 화면(다시 읽기)만 허용
  win.webContents.setWindowOpenHandler(({ url }) => { openExternal(url); return { action: 'deny' }; });
  win.loadFile(path.join(__dirname, 'renderer', 'index.html'));
  const au = process.env.CA_AUTO_UPDATE;  // 묶은 앱 실제 업데이트 시험: 열리자마자 한 번만 업데이트하고 결과를 이 파일에(다시 열린 앱은 하지 않음)
  if (au && !fs.existsSync(au)) win.webContents.once('did-finish-load', async () => { fs.writeFileSync(au, 'started'); fs.writeFileSync(au, JSON.stringify(await doUpdate())); });
  const st = process.argv.find((a) => a.startsWith('--selftest='));
  if (st) win.webContents.once('did-finish-load', () => selftest(st.split('=')[1]));
  const sq = process.argv.find((a) => a.startsWith('--shellquit='));
  if (sq) win.webContents.once('did-finish-load', () => shellquit(sq.split('=')[1]));
  const kt = process.argv.find((a) => a.startsWith('--killtest='));
  if (kt) win.webContents.once('did-finish-load', () => killtest(kt.split('=')[1]));
  const sh = process.argv.find((a) => a.startsWith('--shots='));
  if (sh) win.webContents.once('did-finish-load', () => shots(sh.split('=')[1]));
}

// 앱 시험(셸 기다리는 중 종료): 느린 셸에 묻는 동안 셸 번호를 쓰고 앱을 끈다 — app_e2e.py가 셸이 꺼졌는지 본다
async function shellquit(outFile) {
  delete process.env.AD_CLAUDE;
  process.env.CA_TEST_LOGIN_SHELL = process.env.CA_TEST_SLOW_SHELL;
  win.webContents.executeJavaScript('window.api.diagPlan("review")');
  await new Promise((r) => setTimeout(r, 1500));
  fs.writeFileSync(outFile, String([...shellProcs][0] || 0));
  app.quit();
}

// 앱 시험(강제 종료): 느린 내용 분석을 걸고 claude·앱 프로세스 번호를 파일에 쓴 뒤 기다린다 — app_e2e.py가 앱을 kill -9 하고 claude가 꺼지는지 본다
async function killtest(outFile) {
  const js = (code) => win.webContents.executeJavaScript(code);
  const clog = process.env.FAKE_CLAUDE_LOG;
  const lines = () => (fs.existsSync(clog) ? fs.readFileSync(clog, 'utf8').split('\n').filter(Boolean) : []);
  const s0 = Date.now();   // 앞서 분석 도중에 평소처럼 끈 앱이 있으면, 다시 연 이 앱의 홈이 그것을 알리는지(확인은 app_e2e.py)
  while (!(await js('!!S && !document.querySelector("#h-stop").hidden')) && Date.now() - s0 < 10000) await new Promise((r) => setTimeout(r, 200));
  fs.writeFileSync(`${outFile}.stop`, await js('document.querySelector("#h-stop").hidden ? "" : document.querySelector("#h-stop").textContent'));
  const n0 = lines().length;
  await js('window.api.diagPlan("review")');
  js('window.api.diagRun("review")');
  const t0 = Date.now();
  while (lines().length <= n0 && Date.now() - t0 < 60000) await new Promise((r) => setTimeout(r, 200));
  fs.writeFileSync(outFile, `${parseInt((lines()[n0] || '0').split(' ')[0], 10) || 0} ${process.pid}`);
}

// 앱 시험: 사람이 누르는 순서대로 화면을 눌러 보고 결과를 파일에 쓴 뒤 끝낸다.
async function selftest(outFile) {
  const steps = [];
  const js = (code) => win.webContents.executeJavaScript(code);
  const wait = async (cond, ms = 180000, step = 300) => { const t = Date.now(); while (Date.now() - t < ms) { if (await js(cond)) return true; await new Promise((r) => setTimeout(r, step)); } return false; };
  const ok = (id, desc, pass, note = '') => steps.push({ id, desc, ok: !!pass, note: String(note).slice(0, 200) });
  const keepClip = await clipboard.readText();  // 시험이 클립보드를 쓰므로, 끝나면 사람이 복사해 둔 글자로 되돌린다
  try {
    const first = await js('document.querySelector("#h-more-diag").hidden && document.querySelector("#h-now").hidden && document.querySelector("#h-win").hidden');   // 결과를 읽기 전의 첫 화면
    await wait('!!document.querySelector("#home.on") && !!S', 10000);
    ok('A01', '홈: 처음엔 "한 번 말한 것이 지켜지게 합니다"와 "지금 검사" 버튼, python 안내 없음', await js('document.querySelector("#home").innerText.includes("지켜지게 합니다") && !!document.querySelector("#scan-btn") && document.querySelector("#nopy").hidden'));
    const pre13 = await js(`(() => { const vis = (x) => { const e = document.querySelector(x); return !!e && e.offsetParent !== null; };
      return { more: document.querySelector('#h-more').open, diag: vis('#dg-open'), rep: vis('#h-rep'), nums: vis('#h-nums'), scan: vis('#scan-btn'), steps: document.querySelectorAll('#h-steps li').length, menu: vis('.side a[data-s=scan]'), priv: !!document.querySelector('#h-more #h-privacy'), extra: !document.querySelector('#h-more-diag').hidden }; })()`);
    ok('B13', '검사 전 홈: "지금 검사"와 세 걸음 안내만, 진단서·보고·숫자 칸과 "검사 중" 메뉴는 숨김, 긴 개인정보 글은 접힌 칸 안',
      pre13.scan && !pre13.diag && !pre13.rep && !pre13.nums && pre13.steps === 3 && !pre13.menu && !pre13.more && first && pre13.priv && !pre13.extra, JSON.stringify(pre13));
    await js('document.querySelector("#scan-btn").click()');
    ok('A02', '"지금 검사"를 누르면 검사 화면과 진행 막대', await wait('!!document.querySelector("#scan.on") && !!document.querySelector("#prog")', 5000));
    const menu02 = await js('!document.querySelector(".side a[data-s=scan]").hidden');
    linkApp = 'Claude Code URL Handler';   // 이 뒤로는 Claude Code를 열 수 있는 PC로 본다(실제로 열지는 않음)
    const done = await wait('!!document.querySelector("#home.on") && !document.querySelector("#scan-btn").disabled && document.querySelectorAll("#rows .item").length > 0');
    const nrows = await js('document.querySelectorAll("#rows .item").length');
    const plan = state().plan || { rows: [] };
    lastOpenedAtScan = lastOpened;
    ok('A03', '검사하는 동안만 메뉴에 "검사 중"이 있고, 끝나면 홈에 결론, 목록의 줄 수 = 엔진 결과(plan.json) 줄 수', menu02 && await js('document.querySelector(".side a[data-s=scan]").hidden') && done && nrows === plan.rows.length, `${nrows} vs ${plan.rows.length}`);
    const red = plan.rows.filter((r) => r.g === 0).length;
    await js('document.querySelector(".side a[data-s=home]").click()');
    const all04 = plan.rows.filter((r) => r.g <= 2).length;
    const t04 = await js('[document.querySelector("#h-title").textContent, document.querySelector("#nav-n").textContent, document.querySelector(".tabs [data-f=red]").textContent, document.querySelectorAll("#dg-todo li").length, document.querySelector("#h-rest").textContent]');
    ok('A04', '검사 결과의 결론·메뉴·탭의 건수 = 엔진 결과의 건수, 할 일은 셋까지고 나머지 건수가 맞음', red > 0 && all04 > 3 && t04[0] === `개선 항목 ${all04}건, 그중 ${red}건은 급합니다` && t04[1] === String(all04) && t04[2] === `조치 필요 ${red}` && t04[3] === 3 && t04[4].includes(`나머지 ${all04 - 3}건 보기`), JSON.stringify([red, all04, t04]));
    const one04 = await js('(() => { go("home"); const v = (q) => document.querySelector(q).checkVisibility(); return [document.querySelectorAll("#h-one h2").length, v("#h-one"), document.querySelectorAll("#h-one .btn:not(.g)").length, document.querySelector("#h-one h2").textContent, v("#h-ck")]; })()');
    ok('A48', '검사 뒤 홈에는 지금 할 일이 하나만 크게 있고(누를 것도 하나), 설정 점검은 한 줄', one04[0] === 1 && one04[1] && one04[2] === 1 && one04[3].length > 3 && one04[4], JSON.stringify(one04));
    const first04 = await js('(() => { const b = document.querySelector("#dg-todo button"); const id = b.dataset.id; b.click(); return [id, current, document.querySelector("#result.on") !== null, !!document.querySelector("#detail .gt")]; })()');
    ok('A46', '할 일의 "해결 방법"을 누르면 그 항목의 해결 방법이 바로 열림', !!first04[0] && first04[0] === first04[1] && first04[2] && first04[3], JSON.stringify(first04));
    await js('document.querySelector(".side a[data-s=home]").click()');
    const noteNow = await js('document.querySelector("#h-oldver").hidden');
    const lastPlan = path.join(state().lastDir, 'plan.json');
    const planTxt = fs.readFileSync(lastPlan, 'utf8');
    const pj = JSON.parse(planTxt);
    fs.writeFileSync(lastPlan, JSON.stringify({ ...pj, version: '0.0.1' }));
    await js('window.__r1 = 1; location.reload()');
    await wait('!window.__r1 && !!document.querySelector("#home.on") && document.querySelector("#nav-n").textContent !== ""', 10000);
    const noteOld = await js('document.querySelector("#h-oldver").hidden ? "" : document.querySelector("#h-oldver").textContent');
    fs.writeFileSync(lastPlan, planTxt);
    await js('window.__r2 = 1; location.reload()');
    await wait('!window.__r2 && !!document.querySelector("#home.on") && document.querySelector("#nav-n").textContent !== ""', 10000);
    ok('A45', '검사 결과에 만든 판 번호가 있고 지금 앱과 같으면 안내 없음, 업데이트 전(다른 버전)에 만든 결과면 홈에 "예전 버전(0.0.1)에서 만든 것 — 다시 검사" 안내',
      pj.version === app.getVersion() && noteNow === true && noteOld.includes('0.0.1') && noteOld.includes('다시 검사'), `${pj.version} ${noteNow} ${noteOld}`);
    await js('document.querySelector("#ctabs a[data-s=result]").click()');
    const hookId = await js('(function(){var r=[...document.querySelectorAll("#rows .item")].find(t=>t.innerText.includes("자동 실행(hook)"));return r?r.dataset.id:""})()');
    if (hookId) await js(`document.querySelector('#rows .item[data-id="${hookId}"]').click()`);
    await new Promise((r) => setTimeout(r, 300));
    ok('A12', '항목을 누르면 오른쪽에 그 항목의 해결 방법(제목·문제·어디·확인 명령·고치는 방법·그대로 둬도 되는 경우)', await js('(function(){var d=document.querySelector("#detail");return !!d.querySelector(".gt") && d.innerText.includes("자동 실행(hook)") && d.querySelectorAll(".gsec").length>=5 && !!d.querySelector(".gcmd code")})()'));
    await js('document.querySelector("#detail .gcmd .gcopy").click()');
    await new Promise((r) => setTimeout(r, 300));
    const cmd0 = await js('document.querySelector("#detail .gcmd code").textContent');
    const clip0 = await clipboard.readText();
    ok('A07', '확인 명령의 "복사"를 누르면 그 명령이 클립보드에', clip0 === cmd0 && cmd0.length > 3, clip0.slice(0, 80));
    await js('document.querySelector("#browser-btn").click()');
    await new Promise((r) => setTimeout(r, 300));
    ok('A13', '"브라우저로 크게 보기"는 그 항목의 도움말 페이지(파일이 있음)를 연다', lastOpened.endsWith(`guides/${hookId}.html`) && fs.existsSync(lastOpened), lastOpened);
    await js('document.querySelector("#report-btn").click()');
    await new Promise((r) => setTimeout(r, 300));
    ok('A14', '"해결 계획 열기"는 해결 계획(fixplan.html)을 연다', lastOpened.endsWith('fixplan.html') && fs.existsSync(lastOpened), lastOpened);
    await js('document.querySelector("#detail .gignore").click()');
    await new Promise((r) => setTimeout(r, 500));
    const ig = readJSON(IGNORE, { ids: [] });
    ok('A05', '"다음 검사부터 이 항목 보지 않기"를 누르면 숨김 항목에 들어가고 목록에서 사라짐', hookId && ig.ids.includes(hookId) && !(await js(`!!document.querySelector('#rows .item[data-id="${hookId}"]')`)), hookId);
    await js('document.querySelector("#rows .item").click()');
    await new Promise((r) => setTimeout(r, 300));
    const prm = await js('document.querySelector("#detail .gask .gcopy").getAttribute("data-copy")');
    await js('document.querySelector("#detail .gask .gcopy").click()');
    await wait('!document.querySelector("#cl-sheet").hidden && !document.querySelector("#cl-go").hidden', 5000);
    const sh06 = await js('[document.querySelector("#cl-text").textContent, document.querySelector("#detail .gask .gcopy").textContent, document.querySelector("#cl-at").textContent]');
    await js('document.querySelector("#cl-copy").click()');
    await new Promise((r) => setTimeout(r, 300));
    const clip = await clipboard.readText();
    ok('A06', '"Claude Code로 고치기"를 누르면 보낼 말과 폴더를 먼저 보이고, "글만 복사"면 그 문장이 클립보드에', clip === prm && sh06[0] === prm && /Claude Code로 고치기/.test(sh06[1]) && !!sh06[2] && prm.length > 10, `${sh06[1]} ${sh06[2]} ${clip.slice(0, 80)}`);
    lastExternal = ''; await clipboard.writeText('');
    await js('document.querySelector("#cl-go").click()');
    await wait('document.querySelector("#cl-sheet").hidden', 5000);
    const u49 = lastExternal ? new URL(lastExternal) : null;
    const long49 = Buffer.byteLength(prm) > 480; const clip49 = await clipboard.readText();
    const open49 = lastExternal; const short49 = await js('window.api.claudeOpen({ text: "짧은 글 & 하나", cwd: S.home })'); const url49 = new URL(lastExternal).searchParams; lastExternal = open49;
    const out49 = await js('window.api.claudeOpen({ text: "x", cwd: "/etc" })');
    // 점검 대상에는 없고 전체 구조에만 보인 본 폴더(실제로 막혔던 것)
    const far49 = fs.mkdtempSync(path.join(require('os').tmpdir(), 'ad-far-')); const old49 = fs.existsSync(LY_VIEW) ? fs.readFileSync(LY_VIEW) : null;
    const go49 = () => js(`window.api.claudeOpen({ text: "x", cwd: ${JSON.stringify(far49)} })`); const far0 = await go49();
    writeJSON(LY_VIEW, { projects: [{ dir: far49, dirs: [] }] }); const far1 = await go49();
    if (old49) fs.writeFileSync(LY_VIEW, old49, { mode: 0o600 }); else fs.unlinkSync(LY_VIEW);
    fs.rmdirSync(far49); lastExternal = open49;
    ok('A49b', '점검 대상에 없어도 전체 구조가 보인 프로젝트 폴더는 엶. 보인 적이 없으면 거절', far0.ok === false && far1.ok === true, JSON.stringify([far0, far1]));
    ok('A49', '긴 글은 클립보드에 통째로 복사하고 글 없이 폴더만 정해 엶, 짧은 글은 주소에 그대로 담음. 창이 닫히고, 점검 대상 밖의 폴더는 거절', !!u49 && lastExternal.startsWith(ClaudeLink.SCHEME) && long49 && !u49.searchParams.has('q') && clip49 === prm && short49.paste === false && url49.get('q') === '짧은 글 & 하나' && path.isAbsolute(u49.searchParams.get('cwd') || '') && out49.ok === false, `${lastExternal.slice(0, 160)} ${JSON.stringify(out49)}`);
    lastExternal = ''; linkApp = '';
    const no49 = await js('(async () => { const r = await window.api.claudeOpen({ text: "x", cwd: S.home }); await clOpen({ text: "x", cwd: S.home }); const v = [r.ok, document.querySelector("#cl-go").hidden, !document.querySelector("#cl-no").hidden]; clClose(); return v; })()');
    ok('A50', '열 수 없는 PC: 아무것도 열지 않고, 복사해서 쓰는 방법을 안내', no49[0] === false && no49[1] && no49[2] && lastExternal === '', JSON.stringify([no49, lastExternal]));
    linkApp = 'Claude Code URL Handler';
    // AI에게 넘길 지시서: 지금 보는 묶음만, A05에서 숨김 항목은 빼고 파일로
    const ids = (t) => [...t.matchAll(/^- 번호: `([0-9a-f]{12})`/gm)].map((m) => m[1]).sort();
    const want = (f) => plan.rows.filter((r) => r.id !== hookId && f(r.g)).map((r) => r.id).sort();
    const aiRun = async (tab) => {
      await js(`document.querySelector('.tabs button[data-f="${tab}"]').click()`);
      await js('document.querySelector("#detail").innerHTML=""; document.querySelector("#ai-btn").click()');
      await wait('!!document.querySelector("#detail .aihelp")', 30000);
      const p = await js('(document.querySelector("#detail .aihelp")||{dataset:{}}).dataset.path || ""');
      return { p, text: p && fs.existsSync(p) ? fs.readFileSync(p, 'utf8') : '' };
    };
    const a1 = await aiRun('red');
    ok('A15', '"조치 필요" 묶음에서 "AI 지시서 만들기" → 조치 필요 항목만 담은 지시서 파일(숨김 항목은 빠짐), 오른쪽에 넘기는 법', !!a1.text && JSON.stringify(ids(a1.text)) === JSON.stringify(want((g) => g === 0)) && want((g) => g === 0).length > 0
      && a1.text.includes('## 이 지시서를 받은 AI에게') && (await js('document.querySelector("#detail").innerText')).includes('Cursor'), `${a1.p} ${ids(a1.text).length}개`);
    // 단추 이름이 실제 동작(지시서 파일을 만들어 다운로드 폴더에 둠)과 같고, 저장 창 없이 바로 넘기는 법을 보임
    const aiLabel = await js('document.querySelector("#ai-btn").textContent');
    const dl = process.env.CA_DOWNLOADS_DIR;
    ok('B01', '단추 이름은 동작대로 "AI 지시서 만들기"(AI가 바로 처리하는 것처럼 보이지 않게)', aiLabel === 'AI 지시서 만들기' && !(await js('document.querySelector("#result").innerText')).includes('AI에게 맡기기'), aiLabel);
    ok('B02', '누르면 저장 창 없이 다운로드 폴더에 지시서를 만들고, 오른쪽에 "지시서를 만들었습니다"·붙여 넣을 문장·"다른 곳에 저장…"', !!dl && a1.p.startsWith(dl + path.sep) && (await js('document.querySelector("#detail").innerText')).includes('지시서를 만들었습니다') && await js('!!document.querySelector("#detail .aihelp .gsaveas")'), `${a1.p}`);
    const before03 = fs.existsSync(process.env.CA_SAVE_DIR) ? fs.readdirSync(process.env.CA_SAVE_DIR).length : 0;
    await js('document.querySelector("#detail .aihelp .gsaveas").click()');
    await wait(`(document.querySelector("#detail .aihelp")||{dataset:{}}).dataset.path.startsWith(${JSON.stringify(process.env.CA_SAVE_DIR)})`, 10000);
    const p03 = await js('(document.querySelector("#detail .aihelp")||{dataset:{}}).dataset.path || ""');
    ok('B03', '"다른 곳에 저장…"으로 고른 곳에 같은 지시서를 두고, 붙여 넣을 문장도 그 위치로 바뀜', p03.startsWith(process.env.CA_SAVE_DIR + path.sep) && fs.existsSync(p03) && fs.readFileSync(p03, 'utf8') === a1.text && fs.readdirSync(process.env.CA_SAVE_DIR).length === before03 + 1 && (await js('document.querySelector("#detail .gcmd code").textContent')).includes(p03), p03);
    const a1b = await aiRun('red');
    ok('B04', '같은 분에 다시 만들어도 앞서 만든 지시서를 덮어쓰지 않음(다른 이름)', !!a1b.p && a1b.p !== a1.p && fs.existsSync(a1.p) && fs.existsSync(a1b.p), `${path.basename(a1.p)} / ${path.basename(a1b.p)}`);
    const curAi = a1b.p;
    await js('(document.querySelector("#detail .aihelp .gcmd .gcopy")||{click(){}}).click()');
    await new Promise((r) => setTimeout(r, 300));
    const clipAi = await clipboard.readText();
    ok('A16', 'AI에게 넘길 문장의 "복사" → 지금 보이는 지시서 파일 경로가 든 문장이 클립보드에', !!curAi && clipAi.includes(curAi) && clipAi.includes('한 번에 모아'), clipAi.slice(0, 120));
    const a2 = await aiRun('all');
    ok('A37', 'AI 보고서는 엔진(python)이 앱 데이터 폴더에 쓰고 앱이 저장 자리로 옮김(다운로드 폴더 권한 창이 python 몫으로 뜨지 않게), 임시 파일은 남지 않음', !!lastReportOut && lastReportOut.startsWith(DATA + path.sep) && !fs.existsSync(lastReportOut) && !!a1.p && fs.existsSync(a1.p), `${lastReportOut} | ${a1.p}`);
    ok('A17', '"전체" 묶음에서 누르면 조치 필요·확인 권장만(참고는 빠짐) 담고 다른 파일 이름', !!a2.text && a2.p !== a1.p && JSON.stringify(ids(a2.text)) === JSON.stringify(want((g) => g <= 2)), `${ids(a2.text).length} vs ${want((g) => g <= 2).length}`);
    // AI가 지시서의 표에 "그대로 둠"을 적고 저장한 것처럼(다시 검사할 때 받는지는 A08 뒤에서 본다)
    const keptRow = ((state().plan || {}).rows || []).find((r) => r.g === 2 && r.id !== hookId) || {};
    const kl = a2.text.split('\n');
    const kn = kl.findIndex((l) => l.startsWith(`| \`${keptRow.id}\` |`));
    if (kn >= 0) { kl[kn] = kl[kn].replace(/\|  \|  \|$/, '| 그대로 둠 | 지금 쓰는 규칙이라 둠 |'); fs.writeFileSync(a2.p, kl.join('\n')); }
    const nowStamp = String((state().plan || {}).now || '').replace(/^(\d{4}-\d\d-\d\d)T(\d\d):(\d\d).*/, '$1-$2$3');
    ok('A46', 'AI 보고서 파일 이름의 날짜·시각은 검사 시각(이 PC 시각, 예: 2026-12-21-0808)과 같음 — 세계 표준시로 하루 전 날짜가 찍히지 않음', /^\d{4}-\d\d-\d\d-\d{4}$/.test(nowStamp) && path.basename(a1.p || '').startsWith(`agent-doctor-ai-report-${nowStamp}-`), `${nowStamp} | ${path.basename(a1.p || '')}`);
    await js('document.querySelector(".tabs button[data-f=all]").click()');
    // 바깥 링크: 앱 창은 그대로, 주소는 기본 브라우저로
    await js('document.querySelector("#rows .item").click()');
    await new Promise((r) => setTimeout(r, 300));
    const href = await js('(document.querySelector("#detail a[href^=\\"https\\"]") || {}).href || ""');
    await js('(document.querySelector("#detail a[href^=\\"https\\"]") || { click() {} }).click()');
    await new Promise((r) => setTimeout(r, 1000));
    await js('window.open("https://example.org/popup")');
    await new Promise((r) => setTimeout(r, 500));
    const url = win.webContents.getURL();
    const popupBlocked = BrowserWindow.getAllWindows().length === 1 && lastExternal === 'https://example.org/popup';
    ok('A21', '안내의 바깥 링크를 눌러도·페이지가 새 창을 열어도 앱 창은 그대로(창 1개), 주소는 기본 브라우저로 열 대상', !!href && url.startsWith('file:') && url.endsWith('index.html') && popupBlocked, `${url.slice(-30)} | ${lastExternal} | 창 ${BrowserWindow.getAllWindows().length}`);
    // 파일 열기는 점검 대상·결과 폴더 안만
    const rowPath = (plan.rows.find((r) => r.path) || {}).path || '';
    const inside = await js(`window.api.openPath(${JSON.stringify(rowPath)})`);
    const outside = await js('window.api.openPath("/etc/hosts")');
    const saved = await js(`window.api.openPath(${JSON.stringify(a1.p)})`);
    ok('A22', '"파일 열기"는 점검 대상·결과 폴더·저장한 보고서만: 대상 파일·저장한 AI 보고서는 열고 /etc/hosts는 거부', !!rowPath && inside.ok && !outside.ok && saved.ok, `${JSON.stringify(inside)} ${JSON.stringify(outside)} 저장한 보고서 ${JSON.stringify(saved)}`);
    await js('document.querySelector(".side a[data-s=home]").click(); document.querySelector("#scan-btn").click()');
    await wait('!!document.querySelector("#scan.on")', 5000);
    const done2 = await wait('!!document.querySelector("#home.on") && !document.querySelector("#scan-btn").disabled && document.querySelectorAll("#rows .item").length > 0');
    ok('A08', '다시 검사: 숨김 항목은 안 나옴', done2 && !(await js(`!!document.querySelector('#rows .item[data-id="${hookId}"]')`)));
    await js('document.querySelector("#ctabs a[data-s=history]").click()');
    ok('A09', '기록 화면에 검사 2번과 "숨김 항목 2"(사람이 숨긴 것 1, AI가 그대로 두기로 한 것 1), 메뉴와 탭 아래에도 숨긴 건수', await js('document.querySelectorAll("#hist tr.h").length === 2 && document.querySelector("#hist").innerText.includes("숨김 항목 2") && document.querySelector("#nav-ig").textContent === "2" && /숨김 항목 2건은 빼고 셌습니다\\(AI가 확인하고 그대로 두기로 한 1건 포함\\)/.test(document.querySelector("#r-ign").textContent)'));
    const chg = state().change;   // 전제: 바로 앞에서 항목 하나를 숨기고, AI가 하나를 그대로 두기로 하고 다시 검사함
    const app9 = readJSON(path.join((state().diag || {}).dir || '', 'app.json'), {});
    const doc9 = fs.readFileSync(path.join((state().diag || {}).dir || '', 'index.html'), 'utf8');
    ok('B16', '지난 검사와 견준 말이 지난 검사·홈·진단서에 같게 나오고, 숨긴 것은 고친 것으로 세지 않음', !!chg && /숨김 2건/.test(chg.text) && !chg.better && app9.change === chg.text && doc9.includes(chg.text)
      && (await js('document.querySelector("#hist tr.h").innerText')).includes(chg.text) && (await js('document.querySelector("#h-change").textContent + document.querySelector("#h-win").textContent')).includes(chg.text), JSON.stringify({ chg, app9 }));
    await js('document.querySelector("#ctabs a[data-s=ignore]").click()');
    const n1 = await js('document.querySelectorAll("#ign tr.i").length');
    const kept47 = readJSON(IGNORE, { items: [] }).items.find((x) => x.id === keptRow.id) || {};
    ok('A47', 'AI가 지시서에 "그대로 둠"이라고 적은 것은 다시 검사하면 목록에서 빠지고, 숨김 항목에 이유와 함께 보임', !!keptRow.id && kn >= 0 && kept47.by === 'ai' && !(await js(`!!document.querySelector('#rows .item[data-id="${keptRow.id}"]')`)) && (await js('document.querySelector("#ign").innerText')).includes('AI가 확인하고 그대로 둠: 지금 쓰는 규칙이라 둠'), JSON.stringify(kept47));
    await js('document.querySelector("#ign tr.i button").click()');
    await new Promise((r) => setTimeout(r, 400));
    await js('(document.querySelector("#ign tr.i button") || { click() {} }).click()');
    await new Promise((r) => setTimeout(r, 400));
    ok('A10', '숨김 항목 화면에서 되돌리기 → 목록 파일에서 빠짐', n1 === 2 && readJSON(IGNORE, { ids: [1] }).ids.length === 0, `${n1}`);
    await js('document.querySelector(".side a[data-s=settings]").click()');
    await new Promise((r) => setTimeout(r, 200));
    const setLay = await js(`(function(){var s=document.querySelector("#settings"),adv=s.querySelector("details#set-adv");if(!adv)return "고급 없음";
      var top=[...s.querySelectorAll(":scope > table th")].map(t=>t.textContent.trim());
      return JSON.stringify({open:adv.open,top:top,inAdv:!!adv.querySelector("#set-vague")&&!!adv.querySelector("#inc-add")&&!!adv.querySelector("#exc-add"),ta:s.querySelectorAll("textarea").length,save:!!s.querySelector("#set-save"),vis:adv.querySelector("#inc-add").checkVisibility()})})()`);
    const lay = setLay.startsWith('{') ? JSON.parse(setLay) : {};
    ok('A38', '설정 첫 화면은 버전·업데이트, 앱 공유, 자동 확인, 용량만, 모호한 표현·폴더 설정은 접힌 "고급"(처음엔 닫힘, 안 보임), 글상자·저장 버튼 없음',
      lay.open === false && lay.top.join('|') === '버전|앱 공유|자동 확인|저장 공간' && lay.inAdv && lay.ta === 0 && !lay.save && lay.vis === false, setLay);
    await js('document.querySelector("#set-adv").open = true; document.querySelector("#set-vague").click()');
    await new Promise((r) => setTimeout(r, 400));
    ok('A11', '고급의 "모호한 표현 검사"을 켜면 저장 버튼 없이 바로 설정 파일에 반영', (readJSON(CONFIG, {}).checks || {}).vague && readJSON(CONFIG, {}).checks.vague.enabled === true);
    const pickDir = path.join(DATA, 'pick-test');
    fs.mkdirSync(pickDir, { recursive: true });
    process.env.CA_PICK_DIR = pickDir;  // 시험: Finder 선택 창 대신 이 폴더
    await js('document.querySelector("#inc-add").click()');
    await new Promise((r) => setTimeout(r, 400));
    const incCfg = (readJSON(CONFIG, {}).targets_include || []).slice();
    const incShown = await js('document.querySelector("#inc-list").innerText');
    await js('document.querySelector("#exc-add").click()');
    await new Promise((r) => setTimeout(r, 400));
    const excCfg = (readJSON(CONFIG, {}).targets_exclude || []).slice();
    await js('(function(){var b=document.querySelector("#inc-list .frm");if(b)b.click()})()');
    await new Promise((r) => setTimeout(r, 400));
    const incAfter = readJSON(CONFIG, {}).targets_include || [];
    const incAfterShown = await js('document.querySelectorAll("#inc-list li.f").length');
    delete process.env.CA_PICK_DIR;
    ok('A39', '"폴더 추가"로 고른 폴더가 목록과 설정 파일에 바로 들어가고(빠진 프로젝트·검사하지 않을 폴더 둘 다), "빼기"를 누르면 설정 파일과 목록에서 빠짐',
      incCfg.includes(pickDir) && incShown.includes('pick-test') && excCfg.includes(pickDir) && incAfter.length === 0 && incAfterShown === 0, `${JSON.stringify(incCfg)} ${JSON.stringify(excCfg)} → ${JSON.stringify(incAfter)} ${incAfterShown}`);
    await js('document.querySelector("#set-adv").open = false');
    // 진행 표시: 점검·계획 단계 안에서도 n / 전체가 바뀌고, 보호 폴더 안내가 허용 창보다 먼저 보인다
    await js('document.querySelector(".side a[data-s=scan]").click()');
    const prog = async (ev) => { win.webContents.send('progress', ev); await new Promise((r) => setTimeout(r, 150)); return js('JSON.stringify({m:document.querySelector("#s-msg").textContent,w:parseFloat(document.querySelector("#prog-bar").style.width),p:document.querySelector("#s-prot").hidden?"":document.querySelector("#s-prot").textContent})'); };
    const p1 = JSON.parse(await prog({ stage: 'protected', folders: ['다운로드'] }));
    const p2 = JSON.parse(await prog({ stage: 'check', step: '같은 내용', done: 5000, total: 20000 }));
    const p3 = JSON.parse(await prog({ stage: 'check', step: '같은 내용', done: 15000, total: 20000 }));
    const p4 = JSON.parse(await prog({ stage: 'render', step: '코드에서 문서를 가리키는 곳', done: 1, total: 4 }));
    ok('A40', '진행: 보호 폴더 알림 → 검사 화면에 "다운로드"·"허용" 안내(막대는 그대로), 점검 단계 안에서 "5,000 / 20,000"처럼 바뀌고 막대가 앞으로, 계획 단계도 단계 이름과 n / 전체',
      p1.p.includes('다운로드') && p1.p.includes('허용') && p2.m.includes('5,000 / 20,000') && p3.m.includes('15,000 / 20,000') && p3.w > p2.w && p2.w > 50 && p3.w < 75 && p4.m.includes('1 / 4') && p4.m.includes('코드에서 문서') && p4.w > 75,
      `${JSON.stringify(p1)} ${JSON.stringify(p2)} ${JSON.stringify(p3)} ${JSON.stringify(p4)}`);
    // 시간 표시와 결과 묶음
    await js('document.querySelector("#ctabs a[data-s=result]").click()');
    const when = await js('document.querySelector("#r-when").textContent');
    await js('document.querySelector("#ctabs a[data-s=history]").click()');
    const histT = await js('document.querySelector("#hist tr.h td").textContent');
    const tRe = /^(\d{4}년 )?\d{1,2}월 \d{1,2}일 (오전|오후) \d{1,2}:\d\d/;
    ok('A41', '검사 시각은 "12월 21일 오전 8:08" 모양(올해가 아니면 연도), "2026-12-21T08:08" 같은 기계 표기 없음 — 결과·기록 화면', tRe.test(when) && tRe.test(histT) && !/\d{4}-\d\d-\d\dT/.test(when + histT), `${when} | ${histT}`);
    await js('document.querySelector("#ctabs a[data-s=result]").click(); document.querySelector(".tabs button[data-f=all]").click()');
    const grp = JSON.parse(await js(`(function(){var gs=[...document.querySelectorAll("#rows .grp")];
      var bad=gs.filter(g=>{var it=[...g.querySelectorAll(".item")];var t=it.map(i=>i.querySelector(".t").textContent+"|"+i.querySelector(".ic").className);return it.length<2||new Set(t).size!==1||!g.querySelector(".ghead").innerText.includes(it.length+"건")});
      var keys=[...document.querySelectorAll("#rows > .item")].map(i=>i.dataset.k).concat(gs.map(g=>g.dataset.k));
      var closed=gs.find(g=>!g.classList.contains("open"));var vis0=closed?closed.querySelector(".item").offsetParent!==null:null;
      if(closed)closed.querySelector(".ghead").click();
      var vis1=closed?closed.querySelector(".item").offsetParent!==null:null;var cur=document.querySelector("#rows .item.on");
      return JSON.stringify({n:gs.length,bad:bad.length,uniq:new Set(keys).size===keys.length,vis0:vis0,vis1:vis1,shown:!!cur&&!!closed&&closed.contains(cur)})})()`));
    ok('A42', '결과 목록: 같은 묶음·같은 프로젝트·같은 문제는 한 줄로 접힘("N건"), 묶음은 한 번만 나옴, 접힌 묶음을 누르면 펼쳐지고 첫 항목의 해결 방법이 보임',
      grp.n > 0 && grp.bad === 0 && grp.uniq && grp.vis0 === false && grp.vis1 === true && grp.shown, JSON.stringify(grp));
    // 검사는 한 번에 하나: 도는 중에 또 요청해도 엔진은 하나, 버튼은 잠김
    const sc0 = spawnCount;
    await js('document.querySelector(".side a[data-s=home]").click(); document.querySelector("#scan-btn").click()');
    await wait('/읽는 중|점검하는 중|시작했습니다/.test(document.querySelector("#s-msg").textContent)', 10000, 20);
    const locked = await js('document.querySelector("#scan-btn").disabled && document.querySelector("#rescan").disabled && (document.querySelector("#scan-start") || {}).disabled === true');
    const second = await js('window.api.scan()');
    await wait('!!document.querySelector("#home.on") && !document.querySelector("#scan-btn").disabled', 120000);
    ok('A30', '검사 중에 또 검사를 요청해도 엔진은 하나만 돌고(두 번째는 "이미 검사 중"), 검사 버튼들은 잠김', second && second.busy === true && spawnCount - sc0 === 1 && locked, `${JSON.stringify(second)} 엔진 ${spawnCount - sc0} 잠김 ${locked}`);
    // 검사 화면(멈추거나 실패한 뒤 남는 자리)에서도 시작
    await js('document.querySelector(".side a[data-s=scan]").click()');
    const sc1 = spawnCount;
    await js('(document.querySelector("#scan-start") || { click() {} }).click()');
    await wait('!!document.querySelector("#home.on") && !document.querySelector("#scan-btn").disabled', 120000);
    ok('A31', '검사 화면의 "지금 검사"로도 검사가 시작되고 끝나면 홈', spawnCount - sc1 === 1, `엔진 ${spawnCount - sc1}`);
    await js('document.querySelector(".side a[data-s=home]").click()');
    const homeTxt = await js('document.querySelector("#h-steps").textContent + document.querySelector(".ver").textContent');
    const priv32 = await js('(document.querySelector("#h-privacy") || {}).textContent || ""');
    ok('A32', '처음 안내에 약속 세 가지("바꾸지 않음·밖으로 보내지 않음·동의할 때만")가 있고, "대화 기록을 읽음 · 밖으로 보내지 않음 · 인터넷은 업데이트 확인·의견 보내기와 동의한 진단서 분석 때만"은 "더 보기" 안에', /바꾸지 않습니다/.test(homeTxt) && /밖으로 보내지 않습니다/.test(homeTxt) && /동의할 때만/.test(homeTxt)
      && /대화 기록을 읽/.test(priv32) && /밖으로 보내지 않/.test(priv32) && /인터넷은 업데이트 확인·의견 보내기를 누를 때와/.test(priv32) && /동의할 때/.test(priv32), homeTxt.slice(0, 200));
    // 멈추기: "엔진 종료 코드 null" 같은 말이 아니라 "멈췄습니다"
    await js('document.querySelector(".side a[data-s=home]").click(); document.querySelector("#scan-btn").click()');
    const running = await wait('/읽는 중|점검하는 중/.test(document.querySelector("#s-msg").textContent)', 10000, 20);  // 엔진이 실제로 도는 중일 때 누른다
    fs.mkdirSync(path.join(scanOut, 'files'), { recursive: true }); fs.writeFileSync(path.join(scanOut, 'files', 'half.html'), 'x');   // 만들다 만 결과가 있는 때
    await js('document.querySelector("#cancel-btn").click()');
    await wait('/멈췄|하지 못했/.test(document.querySelector("#s-msg").textContent)', 30000);
    const cmsg = await js('document.querySelector("#s-msg").textContent');
    ok('A18', '검사 중 "멈추기" → "검사를 멈췄습니다"(오류처럼 보이지 않음), 만들다 만 결과 폴더는 남지 않음', running && !fs.existsSync(scanOut) && listReports().length > 0 && cmsg.includes('멈췄습니다') && !/null|종료 코드/.test(cmsg), `${running ? '' : '엔진이 도는 것을 못 봄 '}${cmsg}`);
    // 검사 실패: 원인 문장이 화면에, 전문은 오류 기록 파일에
    const ERR = path.join(DATA, 'last-error.txt');
    try { fs.rmSync(ERR); } catch { /* 없으면 그만 */ }
    fs.writeFileSync(CONFIG, '{ 깨진 설정');
    await js('document.querySelector(".side a[data-s=home]").click(); document.querySelector("#scan-btn").click()');
    await wait('/하지 못했/.test(document.querySelector("#s-msg").textContent)', 30000);
    const emsg = await js('document.querySelector("#scan").innerText');
    ok('A19', '검사 실패 → 화면에 원인 문장(설정 파일이 올바른 JSON이 아님)과 오류 기록 위치, 앱에서 못 쓰는 "--debug" 안내는 없음', emsg.includes('올바른 JSON') && emsg.includes('last-error.txt') && !emsg.includes('--debug'), emsg.slice(0, 160));
    ok('A20', '오류 기록 파일(last-error.txt)에 엔진이 낸 오류 전문이 남음', fs.existsSync(ERR) && fs.readFileSync(ERR, 'utf8').includes('올바른 JSON'), fs.existsSync(ERR) ? fs.readFileSync(ERR, 'utf8').slice(0, 120) : '파일 없음');
    // 의견: 가짜 받는 창구로 끝까지 보낸다. 경로·사용자 이름은 없어야 한다(마지막 오류 줄에 설정 파일 경로가 있었음 — A19)
    const leaky = (t) => t.includes(require('os').homedir()) || t.includes(require('os').userInfo().username) || /\/Users\/[^/…\s]/.test(t);
    await js('document.querySelector(".side a[data-s=feedback]").click()'); await new Promise((r) => setTimeout(r, 400));
    const known28 = await js('document.querySelector("#fb-items").textContent');      // 깨진 설정은 앱의 오류가 아니라 담지 않는다
    fs.appendFileSync(ERR, `Traceback (most recent call last):\n  File "${require('os').homedir()}/x/agent_doctor.py", line 7, in main\nKeyError: 'z'\n`);
    await js('document.querySelector(".side a[data-s=home]").click()');
    const fbGot = []; let fbSay = [200, { ok: true, pictures: 1 }];
    const fbSrv = require('http').createServer((q, r) => { let x = ''; q.on('data', (c) => { x += c; }); q.on('end', () => { fbGot.push(x); r.writeHead(fbSay[0], { 'content-type': 'application/json' }); r.end(JSON.stringify(fbSay[1])); }); });
    await new Promise((r) => fbSrv.listen(0, '127.0.0.1', r));
    process.env.CA_FEEDBACK_URL = `http://127.0.0.1:${fbSrv.address().port}/`;
    await js('document.querySelector(".side a[data-s=feedback]").click()');
    await wait('/검사하다 멈춤/.test(document.querySelector("#fb-items").textContent)', 5000);
    const seen28 = await js('document.querySelector("#fb-items").textContent');
    const none28 = fbGot.length;
    await js('(async () => { const c = document.createElement("canvas"); c.width = 40; c.height = 30; const b = await new Promise((r) => c.toBlob(r, "image/png")); await fbAdd([b]); document.querySelector("#fb-text").value = "순서가 보이면 좋겠습니다"; fbLock(); document.querySelector("#fb-send").click(); })()');
    await wait('/보냈습니다|못했습니다/.test(document.querySelector("#fb-msg").textContent)', 10000);
    const g28 = JSON.parse(fbGot[0] || '{}'); const after28 = await js('document.querySelector("#fb-items").textContent');
    ok('A28', '앱이 스스로 멈춘 오류만 의견 화면에 담기고(깨진 설정은 아님), "보내기"를 눌러야 글·사진·오류가 받는 창구로 감. 경로·사용자 이름 없음, 보낸 것은 다시 담지 않음', !/검사하다 멈춤/.test(known28) && none28 === 0 && fbGot.length === 1 && g28.app === app.getVersion() && g28.text === '순서가 보이면 좋겠습니다' && g28.pictures.length === 1 && g28.pictures[0].startsWith('/9j/') && g28.items.some((i) => i.kind === 'error' && /올바른 JSON/.test(i.lines.join())) && !leaky(JSON.stringify(g28.items) + seen28) && !/검사하다 멈춤/.test(after28), JSON.stringify([none28, fbGot.length, g28.items, after28.slice(0, 80)]).slice(0, 400));
    lastExternal = '';
    // 단추·안내 낱말이 동작과 같음(UX 라이터 점검 17곳, 사람 결정 2026-12-23 "추천대로")
    const T05 = await js(`(() => { const q = (x) => (document.querySelector(x) || {}).textContent || ''; return { see: q('#ctabs a[data-s=result]').replace(/[0-9]+$/, ''), hid: q('#ctabs a[data-s=ignore]').replace(/[0-9]+$/, '').trim(), rep: q('#report-btn'), hist: q('#ctabs a[data-s=history]'), histH: q('#history h2'), ver: q('.ver'), sub: q('#h-sub'), priv: q('#h-privacy'), dg: q('#diag-card') || document.body.innerText, scanLine: q('#scan .row .muted') }; })()`);
    ok('B05', '낱말: "개선 항목"·"숨김 항목"·"해결 계획 열기"·"검사 기록"·"Claude 설정 파일은 바꾸지 않습니다"·"훅", 개인정보 안내는 내용 분석과 실측을 나눔, 실측 설명에 명령 이름(claude -p) 없음',
      T05.see === '개선 항목' && T05.hid === '숨김 항목' && T05.rep.startsWith('해결 계획 열기') && T05.hist === '검사 기록' && T05.histH === '검사 기록' && T05.ver === 'Claude 설정 파일은 바꾸지 않습니다' && !/(?<!설정) 파일은 바꾸지 않고/.test(await js('document.querySelector("#home").innerText'))
      && T05.scanLine.includes('Claude 설정 파일은') && !/hook/.test(fs.readFileSync(path.join(__dirname, 'renderer', 'index.html'), 'utf8').replace(/<!--[\s\S]*?-->/g, '').replace(/<[^>]+>/g, ' ')) && /내용 분석에 동의할 때/.test(T05.priv) && /실측에 동의할 때/.test(T05.priv)
      && !/claude -p/.test(await js('(document.querySelector("#dg-m-at") || document.body).closest("tr").textContent')), JSON.stringify(T05).slice(0, 600));
    // 진단서 개선안과 겹치는 항목(안 쓰는 플러그인)은 목록에 두되 숫자 없이 "진단서에서 다룸" 묶음으로(사람 결정 2026-12-23)
    await js('document.querySelector("#ctabs a[data-s=result]").click()');
    await js('(document.querySelector(".tabs [data-f=all]") || { click() {} }).click()');
    await new Promise((r) => setTimeout(r, 300));
    const ig07 = new Set((state().ignore || {}).ids || []);
    const pr07 = ((state().plan || {}).rows || []).filter((r) => r.kind === 'plugin' && !ig07.has(r.id)).map((r) => r.id);
    const ov07 = await js(`(() => { const g = document.querySelector("#rows .dgover"); if (!g) return null; return { head: g.querySelector(".ghead").textContent, ids: [...g.querySelectorAll(".item")].map((x) => x.dataset.id), ws: [...g.querySelectorAll(".item .w")].map((x) => x.textContent), outside: [...document.querySelectorAll("#rows .item")].filter((x) => !x.closest(".dgover")).map((x) => x.dataset.id) }; })()`);
    lastOpened = '';
    await js('(document.querySelector("#rows .dgover .dgopen") || { click() {} }).click()');
    await new Promise((r) => setTimeout(r, 300));
    const det07 = [];
    for (const id of pr07) {
      await js(`document.querySelector('#rows .item[data-id="${id}"]').click()`);
      await new Promise((r) => setTimeout(r, 150));
      det07.push(await js('document.querySelector("#detail").innerText') + (await js('document.querySelector("#browser-btn").disabled') ? '' : ' 크게 보기 켜짐 토큰'));
    }
    const planTok07 = ((state().plan || {}).rows || []).filter((r) => pr07.includes(r.id)).some((r) => r.tok > 0);
    ok('B07', '안 쓰는 플러그인 항목(전제: 이 가짜 홈에 있고 엔진 값에 토큰이 있음)은 "진단서에서 다룸" 묶음 안에만, 목록 줄과 오른쪽 설명 칸 모두 토큰 숫자 없이(진단서 개선안을 가리킴), "진단서 개선안 보기"는 진단서의 개선안 자리를 엶',
      pr07.length > 0 && planTok07 && !!ov07 && ov07.head.includes('진단서에서 다룸') && JSON.stringify([...ov07.ids].sort()) === JSON.stringify([...pr07].sort()) && !ov07.outside.some((id) => pr07.includes(id))
      && ov07.ws.every((w) => !/\d/.test(w)) && det07.length === pr07.length && det07.every((t) => !/토큰/.test(t) && t.includes('진단서 개선안')) && lastOpened.endsWith('go-concl.html') && fs.existsSync(lastOpened) && /location\.replace\("index\.html#concl"\)/.test(fs.readFileSync(lastOpened, 'utf8')) && /url=index\.html#concl/.test(fs.readFileSync(lastOpened, 'utf8'))
      && fs.readFileSync(path.join(path.dirname(lastOpened), 'index.html'), 'utf8').includes('id="concl"'),
      JSON.stringify({ pr07, planTok07, det07: det07.map((t) => (t.match(/.{0,60}토큰.{0,30}/) || [t.slice(0, 80)])[0]), lastOpened }).slice(0, 600));
    // 점검 숫자 셋과 점선 낱말
    await js('document.querySelector(".side a[data-s=check]").click()');
    await new Promise((r) => setTimeout(r, 200));
    const sm08 = ((state().diag || {}).summary) || {};
    const n08 = await js('document.querySelector("#h-nums").textContent');
    const tip08 = await js('(() => { const b = document.querySelector("#h-nums .w"); b.click(); const t = document.querySelector("#tip"); const x = [b.tagName, t.hidden, t.textContent]; document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); return x.concat(t.hidden); })()');
    ok('B08', '점검 숫자 셋은 진단서 요약의 값(열 때 읽는 토큰·막은 횟수·안 쓰는 플러그인)과 같고, 점선 낱말을 누르면 풀이가 나오고 Esc로 닫힘', typeof sm08.start === 'number' && n08.includes(`${(sm08.start / 1e4).toFixed(1)}만`) && n08.includes(`${sm08.blocks}번`) && n08.includes(`${pr07.length}개`) && !/undefined|NaN/.test(n08) && tip08[0] === 'BUTTON' && tip08[1] === false && tip08[2].length > 10 && tip08[3] === true, JSON.stringify([n08, sm08.start, sm08.blocks, pr07.length, tip08]));
    // 화면 배치: 아래 단추는 늘어나지 않고(높이 같음·작음) 범위 안내는 단추 칸 안에서 아래 한 줄, 결론 상자의 "진단서 열기"는 글 아래
    await js('document.querySelector("#ctabs a[data-s=result]").click(); document.querySelector(".tabs [data-f=all]").click()');
    await new Promise((r) => setTimeout(r, 300));
    const lay10 = JSON.parse(await js(`(function(){var r=function(e){var b=e.getBoundingClientRect();return {l:b.left,r:b.right,t:b.top,b:b.bottom,h:b.height}};
      var bs=[].slice.call(document.querySelectorAll(".lfoot .btn")).map(r), f=r(document.querySelector(".lfoot")), sc=r(document.querySelector("#ai-scope")),
          dg=document.querySelector("#r-diag");
      return JSON.stringify({bs:bs,f:f,sc:sc,diag:!!dg});})()`));
    const hs10 = lay10.bs.map((x) => Math.round(x.h));
    ok('B10', '화면 배치: 아래 단추는 높이가 같고 44px 이하, 단추와 범위 안내가 단추 칸 밖으로 나가지 않음, 범위 안내는 단추 아래(결과 화면 결론 상자는 없음)',
      hs10.length === 3 && Math.max(...hs10) <= 44 && Math.max(...hs10) - Math.min(...hs10) <= 4 && lay10.bs.every((x) => x.r <= lay10.f.r + 1 && x.l >= lay10.f.l - 1)
      && lay10.sc.r <= lay10.f.r + 1 && lay10.sc.t >= Math.max(...lay10.bs.map((x) => x.b)) - 1 && !lay10.diag, JSON.stringify({ hs10, f: lay10.f, sc: lay10.sc, diag: lay10.diag }).slice(0, 400));
    // 공유용 진단서: 점검의 "공유 → 공유용 파일 만들기" → 가린 항목 시트 → Finder에서 공유용 파일 / 미리 보기
    await js('document.querySelector(".side a[data-s=home]").click()');
    await new Promise((r) => setTimeout(r, 300));
    const d11 = state().diag || {};
    const sm11 = readJSON(path.join(d11.dir || '', 'summary.json'), {}) || {};
    const shf11 = path.join(d11.dir || '', ((sm11.share || {}).file) || '-');
    const homeE = process.env.CA_ENGINE_HOME || app.getPath('home');
    await js('(document.querySelector("#h-share") || { click() {} }).click()');
    await new Promise((r) => setTimeout(r, 300));
    const sheet11 = await js('(() => { const s = document.querySelector("#share-sheet"); return s && !s.hidden ? s.innerText : ""; })()');
    lastRevealed = ''; lastOpened = '';
    await js('(document.querySelector("#share-reveal") || { click() {} }).click()');
    await new Promise((r) => setTimeout(r, 300));
    const rev11 = lastRevealed;
    await js('(document.querySelector("#share-open") || { click() {} }).click()');
    await new Promise((r) => setTimeout(r, 300));
    const opn11 = lastOpened;
    const before11 = fs.existsSync(shf11) ? fs.readFileSync(shf11, 'utf8') : '';
    const nohide11 = await js('!document.querySelector("#share-hide")');
    const redo11 = await js('window.api.diagShare("redo", { hide: true })');   // 화면에 없는 길로도 가린 판을 만들지 않음
    const sm11b = readJSON(path.join(d11.dir || '', 'summary.json'), {}) || {};
    const after11 = fs.existsSync(shf11) ? fs.readFileSync(shf11, 'utf8') : '';
    await js('(document.querySelector("#share-close") || { click() {} }).click()');
    const closed11 = await js('document.querySelector("#share-sheet").hidden');
    ok('B11', '공유하기: 시트에 가린 항목과 포함 항목(프로젝트·폴더 이름 포함), "Finder에서 공유용 파일 보기"는 공유용 파일을 고른 채로, "미리 보기"는 공유용을 엶, 프로젝트 이름 가리기는 화면에도 없고 요청해도 파일이 그대로, 닫기로 닫힘, 공유용에 이 PC 홈 경로 없음',
      !!d11.dir && fs.existsSync(shf11) && /가린 항목/.test(sheet11) && /포함 항목/.test(sheet11) && /프로젝트·폴더 이름/.test(sheet11) && rev11 === shf11 && opn11 === shf11 && nohide11 && redo11 && redo11.ok === false && (sm11b.share || {}).hide_projects === false
      && before11.length > 1000 && after11 === before11 && !before11.includes(homeE) && closed11 === true, JSON.stringify({ f: (sm11.share || {}).file, sheet: sheet11.slice(0, 120), rev11, opn11, nohide11, redo11, hp: (sm11b.share || {}).hide_projects }).slice(0, 500));
    // 동의 시트: 계획을 칸별로, Esc는 취소(동의도 지움), 내용 분석은 문서를 빼면 계획을 다시 세우고 실행 때 그 기록대로 엔진에 넘김
    await js('document.querySelector(".side a[data-s=home]").click()');
    await js('document.querySelector("#dg-m-plan").click()');
    const mOk14 = await wait('!document.querySelector("#dg-plan").hidden && document.querySelector("#dg-plan-t").textContent.length > 0', 60000);
    const m14 = await js('[planRows("measure", { target_names: ["x 플러그인"], runs: 6, est_tokens: 300000, out: "짧은 질문 한 줄", keep: ["설정 파일은 그대로"], result: "실측으로" }).replace(/<[^>]+>/g, " "), document.querySelector("#dg-yes").textContent, getComputedStyle(document.querySelector("#dg-plan")).position]');   // 가짜 홈엔 잴 대상이 없어 칸 만들기는 값을 넣어 봄(엔진 값은 C59)
    await js('document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }))');
    await new Promise((r) => setTimeout(r, 200));
    const esc14 = await js('document.querySelector("#dg-plan").hidden');
    const run14 = await js('window.api.diagRun("measure")');
    await js('document.querySelector("#dg-r-plan").click()');
    const rOk14 = await wait('!document.querySelector("#dg-plan").hidden && document.querySelectorAll("#dg-plan-list input").length > 0', 60000);
    const rv14 = await js('document.querySelector("#dg-plan-rows").innerText');
    const n14 = await js('document.querySelectorAll("#dg-plan-list input:checked").length');
    const first14 = await js('document.querySelector("#dg-plan-list input").dataset.path');
    await js('(() => { const c = document.querySelector("#dg-plan-list input"); c.checked = false; c.onchange(); })()');
    const re14 = await wait(`!document.querySelector("#dg-plan").hidden && document.querySelectorAll("#dg-plan-list input:checked").length === ${n14 - 1}`, 60000);
    const shown14 = Object.assign({}, planShown.review || {});
    const pre14 = !!planShown.review;   // 전제: Esc 전에 동의 기록이 있음
    await js('document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }))');
    await new Promise((r) => setTimeout(r, 200));
    const escR14 = (await js('document.querySelector("#dg-plan").hidden')) && !planShown.review;
    const runR14 = await js('window.api.diagRun("review")');
    await js('planExclude = []; keepSet("planExclude", [])');   // 뺀 문서는 다음에도 빠진 채라 시험이 되돌린다
    ok('B14', '동의 시트: 실측 계획은 시트로 무엇을·실행·사용량(어림)·밖으로·안 바뀜과 "동의하고 실행(N번)", Esc는 닫고 동의도 지움(그 뒤 실행 거절), 내용 분석은 문서마다 체크 — 끄면 계획을 다시 세우고 동의 기록에 뺀 문서가 남음',
      mOk14 && /무엇을/.test(m14[0]) && /실행/.test(m14[0]) && /사용량/.test(m14[0]) && /어림/.test(m14[0]) && /밖으로/.test(m14[0]) && /안 바뀜/.test(m14[0]) && /x 플러그인/.test(m14[0]) && /30만 토큰/.test(m14[0]) && /동의하고 실행\(\d+번\)/.test(m14[1]) && m14[2] === 'fixed' && /보내는 것/.test(rv14) && /받는 것/.test(rv14)
      && esc14 && run14 && run14.ok === false && /계획을 먼저/.test(run14.error || '') && pre14 && escR14 && runR14 && runR14.ok === false && /계획을 먼저/.test(runR14.error || '') && rOk14 && n14 >= 1 && re14 && JSON.stringify(shown14.exclude || []) === JSON.stringify([first14]),
      JSON.stringify({ mOk14, m14, esc14, run14, pre14, escR14, runR14, rOk14, n14, re14, ex: shown14.exclude }).slice(0, 500));
    // 3단계 검증 뒤 고침: 진단 중 공유하기 잠김·바쁨 안내·내용 분석 사용량
    await js('dgBusy(true, "시험")');
    const lock15 = await js('document.querySelector("#h-share").disabled');
    await js('dgBusy(false)');
    await js('document.querySelector("#h-rep").click(); document.querySelector("#h-share").click()');
    await wait('!document.querySelector("#share-sheet").hidden && /공유하기 —/.test(document.querySelector("#share-h").textContent)', 30000);
    let rel15 = null;
    const hold15 = new Promise((res) => { rel15 = res; });
    const held15 = withLock(() => hold15)();   // 다른 진단이 도는 동안(잠금을 쥠)
    lastOpened = '';
    await js('document.querySelector("#share-open").click()');
    const busy15 = await wait('/끝난 뒤/.test(document.querySelector("#share-msg").textContent)', 10000);
    const msg15 = await js('document.querySelector("#share-msg").textContent');
    const opn15 = lastOpened;
    rel15({ ok: true }); await held15;
    await js('document.querySelector("#share-close").click()');
    const rv15 = await js('planRows("review", { docs: 2, doc_chars: 100, chars: 150, est_tokens: 8150 }).replace(/<[^>]+>/g, " ")');
    const ci15 = await js('!document.querySelector("#dg-claude") && !window.api.claudeCheck');   // 홈에서 미리 찾지 않음(계획을 볼 때 확인 — D12·D21)
    ok('B15', '진단 중에는 공유하기 단추가 잠김, 다른 진단이 도는 중에 미리 보기를 누르면 열지 않고 "끝난 뒤" 안내(찾지 못했다고 하지 않음), 내용 분석 계획에 사용량(어림, "최대"라고 하지 않음), 홈에 claude를 못 찾았다는 안내가 미리 뜨지 않음',
      lock15 === true && busy15 && !/찾지 못했/.test(msg15) && opn15 === '' && /사용량/.test(rv15) && /어림/.test(rv15) && !/최대/.test(rv15) && ci15,
      JSON.stringify({ lock15, busy15, msg15, opn15, rv15: rv15.slice(0, 120), ci15 }).slice(0, 500));
    // 업데이트 "설치 명령 복사"도 실패하면 복사했다고 하지 않음, 지시서 단추 옆에 "전체" 탭에서 담는 범위
    copyFail = true;
    await js('document.querySelector("#upd-copy").click()');
    await new Promise((r) => setTimeout(r, 300));
    const upd09 = await js('document.querySelector("#upd-copy").textContent');
    copyFail = false;
    await js('document.querySelector("#ctabs a[data-s=result]").click(); document.querySelector(".tabs [data-f=all]").click()');
    await new Promise((r) => setTimeout(r, 200));
    await js('document.querySelector(".tabs [data-f=red]").click()');
    await new Promise((r) => setTimeout(r, 150));
    const scRed = await js('(document.querySelector("#ai-scope") || {}).textContent || ""');
    await js('document.querySelector(".tabs [data-f=all]").click()');
    await new Promise((r) => setTimeout(r, 150));
    const sc09 = await js('(document.querySelector("#ai-scope") || {}).textContent || ""');
    ok('B09', '"설치 명령 복사"가 실패하면 "복사했습니다"가 아니라 실패를 알림, "전체" 탭에서 지시서 단추 옆에 "조치 필요·확인 권장만(참고 제외)"', upd09 !== '복사했습니다' && /못했/.test(upd09) && sc09.includes('참고 제외') && !scRed.includes('참고 제외'), `${upd09} | ${sc09} | 조치 필요 탭: ${scRed}`);
    await js('document.querySelector("#ctabs a[data-s=result]").click()');
    await js('document.querySelector("#rows .item").click()');
    await new Promise((r) => setTimeout(r, 300));
    copyFail = true;
    await js('(document.querySelector("#detail .gcmd .gcopy") || { click() {} }).click()');
    await new Promise((r) => setTimeout(r, 300));
    const cf = await js('[(document.querySelector("#detail .gcmd .gcopy") || {}).textContent || "", (document.querySelector("#toast") || {}).textContent || ""]');
    copyFail = false;
    await js('(document.querySelector("#detail .gcmd .gcopy") || { click() {} }).click()');
    await new Promise((r) => setTimeout(r, 300));
    const cs = await js('(document.querySelector("#detail .gcmd .gcopy") || {}).textContent || ""');
    ok('B06', '복사가 실패하면 "복사하지 못했습니다"(복사했다고 하지 않음), 성공하면 "복사했습니다"',
      cf[0] !== '복사했습니다' && cf.join(' ').includes('복사하지 못했습니다') && cs === '복사했습니다', JSON.stringify([cf, cs]));
    await js('document.querySelector("#ctabs a[data-s=result]").click()');
    await js('document.querySelector("#rows .item").click()');
    await new Promise((r) => setTimeout(r, 300));
    const firstId = await js('document.querySelector("#rows .item").dataset.id');
    await js('document.querySelector("#detail [data-fb-open]").click()');
    await js('document.querySelector("#detail [data-why=num]").click()');
    await wait('/의견에 담았습니다/.test(document.querySelector("#detail").textContent)', 5000);
    fbSay = [429, { ok: false, error: '오늘은 의견이 많아 더 받지 못합니다' }];
    await js('document.querySelector("#detail [data-fb-go]").click()');
    await new Promise((r) => setTimeout(r, 300));
    await js('document.querySelector("#fb-send").click()');
    await wait('/못했습니다/.test(document.querySelector("#fb-msg").textContent)', 10000);
    const msg29 = await js('document.querySelector("#fb-msg").textContent'); const g29 = JSON.parse(fbGot[fbGot.length - 1]); const w29 = g29.items.find((i) => i.kind === 'wrong') || { lines: [] };
    const kept29 = Object.keys(readJSON(FB_STORE, { marks: {} }).marks);
    ok('A29', '항목의 "틀림" → 까닭 → 그 항목의 번호·판단이 보내는 글에 담김(경로 없음). 받는 곳이 거절하면 까닭을 말하고 표시는 남음', w29.why === '숫자가 다름' && w29.lines.join().includes(firstId) && !leaky(JSON.stringify(g29.items)) && /오늘은 의견이 많아/.test(msg29) && kept29.length === 1, JSON.stringify([w29, msg29, kept29]).slice(0, 300));
    await js('window.api.feedbackMark(FB.marks[0].key, null)');
    fbSrv.close(); delete process.env.CA_FEEDBACK_URL;
    await js('document.querySelector("#ctabs a[data-s=result]").click()');
    // 업데이트 확인: 가짜 GitHub 서버로 최신·새 버전·연결 안 됨 세 경우
    const http = require('http');
    let mode = 'latest';
    const NEW_PAGE = 'https://github.com/luminFrost/agent-doctor/releases/tag/v9.9.9';
    const DMG = process.env.CA_TEST_DMG;
    const dmgSha = DMG ? require('crypto').createHash('sha256').update(fs.readFileSync(DMG)).digest('hex') : '';
    const srv = http.createServer((q, res) => {
      if (mode === 'error') { res.writeHead(500); res.end('x'); return; }
      if (q.url.startsWith('/dl/')) { res.writeHead(200, { 'Content-Length': fs.statSync(DMG).size }); res.end(fs.readFileSync(DMG)); return; }
      res.writeHead(200, { 'Content-Type': 'application/json' });
      const base = `http://127.0.0.1:${srv.address().port}`;
      res.end(JSON.stringify({ tag_name: mode === 'latest' ? `v${app.getVersion()}` : 'v9.9.9', html_url: mode === 'evil' ? 'https://evil.example/x' : NEW_PAGE,
        assets: [{ name: 'notes.txt', browser_download_url: `${base}/dl/notes.txt`, digest: 'sha256:' + '1'.repeat(64) },
          { name: 'agent-doctor-9.9.9-arm64.dmg', browser_download_url: `${base}/dl/new.dmg`, digest: 'sha256:' + (mode === 'baddigest' ? '0'.repeat(64) : dmgSha) }] }));
    });
    await new Promise((r) => srv.listen(0, '127.0.0.1', r));
    process.env.CA_UPDATE_URL = `http://127.0.0.1:${srv.address().port}/releases/latest`;
    await js('document.querySelector(".side a[data-s=settings]").click()');
    const check = async () => { await js('document.querySelector("#upd-msg").textContent = ""; document.querySelector("#upd-btn").click()'); await wait('/최신|새 버전|확인하지 못/.test(document.querySelector("#upd-msg").textContent)', 15000); return js('document.querySelector("#upd-msg").textContent'); };
    const shownVer = await js('(document.querySelector("#upd-ver") || {}).textContent || ""');
    const m1 = await check();
    ok('A24', '설정 화면에 지금 버전 번호, "업데이트 확인" → 최신이면 "최신입니다"', shownVer.includes(app.getVersion()) && m1.includes('최신') && !!(await js('document.querySelector("#upd-copy") && document.querySelector("#upd-copy").hidden')), `${shownVer} | ${m1}`);
    mode = 'new';
    const m2 = await check();
    lastExternal = '';
    await js('document.querySelector("#upd-open").click()');
    await new Promise((r) => setTimeout(r, 300));
    ok('A25', '새 버전이 있으면 "새 버전 9.9.9" 안내, "Release 페이지 열기"는 그 판의 GitHub 페이지를 기본 브라우저로', m2.includes('9.9.9') && lastExternal === NEW_PAGE, `${m2} | ${lastExternal}`);
    // 지금 업데이트: 받기 → 지문 대조 → 바꿔 넣기 → 다시 열기(시험에서는 다시 열기 대신 기록)
    const TGT = process.env.CA_UPDATE_TARGET;
    const mark = () => { try { return fs.readFileSync(path.join(TGT, 'Contents', 'marker'), 'utf8'); } catch { return null; } };
    const nowShown = await js('!document.querySelector("#upd-now").hidden && document.querySelector("#upd-copy").hidden');
    relaunchAsked = false;
    await js('document.querySelector("#upd-now").click()');
    await wait('/다시 엽니다|업데이트하지 못/.test(document.querySelector("#upd-msg").textContent)', 60000);
    const um1 = await js('document.querySelector("#upd-msg").textContent');
    const mounted = () => require('child_process').spawnSync('hdiutil', ['info'], { encoding: 'utf8' }).stdout.includes(path.join(DATA, 'update'));
    const quar = require('child_process').spawnSync('xattr', ['-r', TGT], { encoding: 'utf8' }).stdout.includes('com.apple.quarantine');
    ok('A43', '새 버전이 있으면 "지금 업데이트"(설치 명령 복사는 숨김) → 받아서 지문 확인 뒤 깔린 앱을 새 버전으로 바꾸고 다시 열기, 임시 파일·옆 사본·붙인 설치 파일 남지 않음, "인터넷에서 받음" 표시 없음',
      nowShown && mark() === 'new' && relaunchAsked && !fs.existsSync(TGT + '.new') && !fs.existsSync(TGT + '.old') && !fs.existsSync(path.join(DATA, 'update')) && !mounted() && !quar && um1.includes('다시 엽니다'),
      `${nowShown} ${mark()} 다시열기 ${relaunchAsked} ${um1}`);
    // 앱이 저절로 문서를 다시 읽는 중이면 거절하지 않고, 끝난 뒤 이어서 업데이트한다
    fs.writeFileSync(path.join(TGT, 'Contents', 'marker'), 'old');
    relaunchAsked = false;
    const w44 = await js(`(async () => { const say = []; window.api.onUpdateProgress((m) => say.push(m)); let read = false; const a = window.api.layout('refresh').then((r) => { read = true; return r; }); const no = await window.api.doUpdate(); const b = window.api.doUpdate(true).then((r) => [r, read]); await new Promise((r) => setTimeout(r, 300)); const c = await window.api.docs('refresh'); return { no, a: (await a).ok, b: await b, c, say }; })()`);
    ok('A44', '앱이 저절로 다시 읽는 중에 누른 업데이트는 기다렸다가 이어서 함. 그동안 새 일은 시작하지 않고, 사람이 시작한 일이면 바쁘다고 답함', w44.no.busy === true && w44.a === true && w44.b[0].ok === true && w44.b[1] === true && w44.c.ok === false && /다시 읽는 중/.test(w44.say[0] || '') && mark() === 'new' && relaunchAsked, JSON.stringify(w44).slice(0, 500));
    fs.writeFileSync(path.join(TGT, 'Contents', 'marker'), 'old');
    await js('window.__r3 = 1; location.reload()');  // 실제로는 새 버전으로 다시 열린다 — 화면을 다시 읽어 흉내 낸다
    await wait('!window.__r3 && !!document.querySelector("#home.on")', 10000);
    await js('document.querySelector(".side a[data-s=settings]").click()');
    mode = 'baddigest';
    await check();
    relaunchAsked = false;
    await js('document.querySelector("#upd-now").click()');
    await wait('/다시 엽니다|업데이트하지 못/.test(document.querySelector("#upd-msg").textContent)', 60000);
    const um2 = await js('document.querySelector("#upd-msg").textContent');
    const copyShown = await js('!document.querySelector("#upd-copy").hidden');
    ok('A44', '받은 파일의 지문이 Release와 다르면 바꾸지 않음(깔린 앱 그대로, 다시 열지 않음), 이유("지문")와 대신 쓸 "설치 명령 복사"를 보임, 임시 파일 남지 않음',
      mark() === 'old' && !relaunchAsked && um2.includes('지문') && copyShown && !fs.existsSync(path.join(DATA, 'update')) && !mounted(), `${mark()} ${relaunchAsked} ${um2} 복사 ${copyShown}`);
    const INSTALL_CMD = require('./package.json').installCommand;
    await js('document.querySelector("#upd-copy").click()');
    await new Promise((r) => setTimeout(r, 300));
    const clipCmd = await clipboard.readText();
    ok('A36', '스스로 바꾸지 못하면 "설치 명령 복사"가 보이고, 누르면 README와 같은 설치 명령(터미널 한 줄)이 클립보드에, 안내에 "터미널"', !!INSTALL_CMD && copyShown && clipCmd === INSTALL_CMD && um2.includes('터미널'), `${copyShown} | ${clipCmd} | ${um2}`);
    mode = 'evil';
    await check();
    lastExternal = '';
    await js('document.querySelector("#upd-open").click()');
    await new Promise((r) => setTimeout(r, 300));
    ok('A27', '응답의 페이지 주소가 이 저장소 Release가 아니면 그 주소 대신 Release 목록 페이지를 연다', lastExternal === 'https://github.com/luminFrost/agent-doctor/releases/latest', lastExternal);
    mode = 'error';
    const m3 = await check();
    lastExternal = '';
    await js('document.querySelector("#upd-open").click()');
    await new Promise((r) => setTimeout(r, 300));
    ok('A26', '연결이 안 되면(회사망 등) 오류 대신 "확인하지 못했습니다" + Release 목록 페이지를 열 수 있음', m3.includes('확인하지 못했습니다') && lastExternal === 'https://github.com/luminFrost/agent-doctor/releases/latest', `${m3} | ${lastExternal}`);
    srv.close();
    // 개발자 도구 없는 Mac: /usr/bin/python3는 개발자 도구 설치 창을 띄우는 껍데기라, 도구가 없으면 실행하지 않고 안내만
    process.env.CA_PY_CANDIDATES = '/usr/bin/python3';
    process.env.CA_XCODE_SELECT = '/usr/bin/false';
    pyProbes.length = 0;
    const pyNone = findPython();
    const probedNone = pyProbes.filter((x) => x === '/usr/bin/python3').length;
    await js('window.__beforeReload = 1; location.reload()');
    await wait('!window.__beforeReload && !!document.querySelector("#home.on")', 10000);
    await new Promise((r) => setTimeout(r, 500));
    const nopy = await js('!document.querySelector("#nopy").hidden && document.querySelector("#nopy").innerText.includes("xcode-select --install") && document.querySelector("#scan-btn").disabled');
    process.env.CA_XCODE_SELECT = '/usr/bin/true';
    pyProbes.length = 0;
    const pyHave = findPython();
    delete process.env.CA_PY_CANDIDATES; delete process.env.CA_XCODE_SELECT;
    ok('A34', '개발자 도구가 없으면 /usr/bin/python3를 한 번도 실행하지 않고 python 설치 안내(검사 버튼 잠김), 있으면 찾음', pyNone === null && probedNone === 0 && nopy && pyHave === '/usr/bin/python3', `없음: ${pyNone} 실행 ${probedNone}회 안내 ${nopy} / 있음: ${pyHave}`);
    await js('window.__beforeReload = 1; location.reload()');
    await wait('!window.__beforeReload && !!document.querySelector("#home.on")', 10000);
    // 기록을 찾지 못한 결과: 홈이 "개선 항목이 없습니다"가 아니라 "기록을 찾지 못했습니다 — 찾아본 곳"
    const noDir = path.join(REPORTS, '9998-no-records');
    fs.mkdirSync(noDir, { recursive: true });
    fs.writeFileSync(path.join(noDir, 'plan.json'), JSON.stringify({ format: 1, now: '2026-01-01T00:00', ntr: 0, projects_dir: '~/.claude/projects', rows: [], targets: [], skipped: {} }));
    await js('window.__beforeReload = 1; location.reload()');
    await wait('!window.__beforeReload && !!document.querySelector("#home.on") && document.querySelector("#h-title").textContent.length > 0', 10000);
    await new Promise((r) => setTimeout(r, 500));
    const noHome = await js('document.querySelector("#home").innerText');
    ok('A33', '대화 기록을 하나도 찾지 못한 결과: 홈에 "기록을 찾지 못했습니다"와 찾아본 곳, "개선 항목이 없습니다·모두 괜찮습니다"는 아님', noHome.includes('기록을 찾지 못했습니다') && noHome.includes('~/.claude/projects') && !/개선 항목이 없|모두 괜찮/.test(noHome), noHome.slice(0, 160));
    // 예전 버전 결과: 가장 최근 결과가 형식 번호 없는 옛 결과여도 앱이 깨지지 않고 다시 검사하라고 알림, 기록 화면도 정상
    const oldDir = path.join(REPORTS, '9999-old-format');
    fs.mkdirSync(oldDir, { recursive: true });
    fs.writeFileSync(path.join(oldDir, 'plan.json'), JSON.stringify({ now: '2026-01-01T00:00', ntr: 1, rows: [{ id: 'aaaaaaaaaaaa', g: 0, k: '~/x', name: 'x', todo: '옛 버전' }] }));
    await js('window.__beforeReload = 1; location.reload()');
    await wait('!window.__beforeReload && !!document.querySelector("#home.on") && document.querySelector("#h-title").textContent.length > 0', 10000);  // 다시 읽은 뒤의 화면을 본다
    await new Promise((r) => setTimeout(r, 500));
    const oldHome = await js('document.querySelector("#home").innerText');
    await js('document.querySelector("#ctabs a[data-s=result]").click()');
    const oldRows = await js('document.querySelector("#rows").innerText');
    await js('document.querySelector("#ctabs a[data-s=history]").click()');
    const histN = await js('document.querySelectorAll("#hist tr.h").length');
    ok('A23', '가장 최근 결과가 예전 버전(형식 번호 없음)이면 홈·결과 화면에 "다시 검사" 안내, 오류·undefined 없음, 기록 화면은 정상', oldHome.includes('다시 검사') && oldRows.includes('다시 검사') && !/undefined/.test(oldHome + oldRows) && histN >= 3, `${oldHome.slice(0, 60)} | ${oldRows.slice(0, 40)} | 기록 ${histN}`);
    // ---------- 진단서(diagnose.py → report.py). 가짜 claude(FAKE_CLAUDE_LOG에 부른 줄을 남김)로 사용량 없이
    const clog = process.env.FAKE_CLAUDE_LOG;
    const calls = () => { try { return fs.readFileSync(clog, 'utf8').split('\n').filter(Boolean); } catch { return []; } };
    const nDiag = () => { try { return fs.readdirSync(path.join(DATA, 'diagnoses')).length; } catch { return 0; } };
    const dtext = () => js('document.querySelector("#check").textContent + document.querySelector("#stat").textContent');
    const diagNames = () => { try { return fs.readdirSync(path.join(DATA, 'diagnoses')); } catch { return []; } };
    ok('D23', '앱이 시작될 때 지난번 반쯤 만든 진단서 폴더(meta.json 없음)를 지움', !diagNames().some((d) => d.includes('partial')), diagNames().join(','));
    await js('document.querySelector(".side a[data-s=home]").click()');
    await wait('!!document.querySelector("#home.on")', 3000);
    const d0 = state().diag || {};
    const one0 = await js('document.querySelector("#dg-one").textContent');
    ok('D01', '"지금 검사" 한 번에 진단서도 만들어짐: "상세 분석"에 진단서 결론(summary와 같음), 최근 결과가 예전 형식이면 할 일은 비움, 사이드 메뉴에 따로 "진단서" 없음, 검사 때는 브라우저를 열지 않음, claude는 부르지 않음',
       !!d0.dir && !!(d0.summary || {}).one && one0 === d0.summary.one && (await js('document.querySelectorAll("#dg-todo li").length')) === 0 && !(await js('!!document.querySelector(".side a[data-s=diag]")')) && !String(lastOpenedAtScan).includes(`${path.sep}diagnoses${path.sep}`) && calls().length === 0,
       `${one0.slice(0, 60)} | 열림 ${lastOpenedAtScan}`);
    const banner = await js('(() => { const b = document.querySelector("#r-diag"); return b && !b.hidden ? b.textContent : ""; })()');
    ok('D41', '개선 항목 화면에는 진단 결론 상자를 두지 않음(같은 결론은 점검 요약 한 곳 — 사람 결정 2026-12-24)', banner === '' && !(await js('!!document.querySelector("#r-diag")')), banner.slice(0, 120));
    await js('document.querySelector(".side a[data-s=home]").click()');
    await wait('!!document.querySelector("#home.on")', 3000);
    const mp12 = path.join(d0.dir, 'meta.json');
    const meta12 = readJSON(mp12, {}) || {};
    const sm12 = Object.assign({}, meta12.summary || {}, { badge: '검토할 것', eff: [{ k: '사용량', v: '세션마다 읽는 목록에서 차지하는 몫 27%', d: '계산값', src: '계산' }, { k: '잃는 것', v: 'Claude가 부른 기능 5번', d: '직접 판단', src: '' }] });
    writeJSON(mp12, Object.assign({}, meta12, { summary: sm12 }));
    await js('load()');
    await new Promise((r) => setTimeout(r, 300));
    ['9999-old-format', '9998-no-records'].forEach((d) => { if (fs.existsSync(path.join(REPORTS, d))) fs.renameSync(path.join(REPORTS, d), path.join(DATA, d)); });   // 합친 결론을 보려면 지금 형식 결과가 최근이어야 함(옛 결과가 최근일 때는 바로 위에서 봄)
    const old12 = await js('document.querySelector("#h-title").textContent');
    await js('load()');
    await new Promise((r) => setTimeout(r, 300));
    const h12 = await js(`(() => { const vis = (x) => { const e = document.querySelector(x); return !!e && e.checkVisibility(); }; const q = (x) => [...document.querySelectorAll(x)];   /* 접힌 더 보기 안은 offsetParent로 가릴 수 없다 */
      go('check'); document.querySelector('#rep-box').hidden = true; document.querySelector('#h-rep').click();
      return { heads: q('#check .v').length, title: document.querySelector('#h-title').textContent, one: document.querySelector('#dg-one').textContent, eff: q('#dg-eff .er').map((x) => x.textContent), todo: q('#dg-todo li').length,
        open: vis('#dg-open'), share: vis('#h-share'), line: vis('#h-line'), moreClosed: !document.querySelector('#c-more').open, extraIn: !!document.querySelector('#c-more #dg-m-plan') && !!document.querySelector('#c-more #dg-make'), extraVis: vis('#dg-m-plan') }; })()`);
    const s12 = state();
    const v12 = Verdict.verdict(s12.plan, s12.diag, s12.ignore.ids);   // 전제: 이 가짜 PC에는 조치 필요가 있어 진단서 할 일보다 많아야 함
    ok('B12a', '최근 결과가 예전 버전이면 점검 결론은 "다시 검사가 필요합니다"(빈칸 아님)', old12.includes('다시 검사가 필요'), old12);
    ok('B12', '검사 뒤 점검 요약: 결론 한 줄(검사와 진단서를 합친 것 하나)·할 일 셋까지·진단서 열기·공유(누르면 보고용 글과 공유용 파일), 효과 표(진단서와 같은 줄)와 사용량이 드는 추가 분석은 접힌 "상세 분석" 안',
      h12.heads === 1 && h12.title === v12.badge && v12.badge.length > 0 && h12.one === sm12.one && h12.eff.length === (sm12.eff || []).length && h12.eff.length >= 2
      && (sm12.eff || []).every((e, i) => h12.eff[i] && h12.eff[i].includes(e.k) && h12.eff[i].includes(e.v)) && h12.todo === Math.min(3, v12.tasks.length) && v12.tasks.length > 3 && h12.open && h12.share && h12.line && h12.moreClosed && h12.extraIn && !h12.extraVis,
      JSON.stringify({ v12: [v12.badge, v12.tasks.length], h12, effN: (sm12.eff || []).length }).slice(0, 500));
    writeJSON(mp12, meta12);
    await js('load()');
    lastOpened = '';
    await js('document.querySelector("#dg-make").click()');
    const lockedNow = await js('document.querySelector("#dg-make").disabled && document.querySelector("#scan-btn").disabled');
    const busy2 = await js('window.api.diagRun("base")');
    const made = await wait('document.querySelector("#dg-msg").textContent.includes("만들었습니다")', 120000);
    const d1 = state().diag || {};
    ok('D02', '"진단서 만들기": 결과·진단서를 앱 데이터 폴더(diagnoses)에 만들고 그 진단서를 브라우저로 엶, claude는 부르지 않음', made && !!d1.dir && d1.dir.startsWith(path.join(DATA, 'diagnoses') + path.sep) && fs.existsSync(path.join(d1.dir, 'result.json')) && lastOpened === path.join(d1.dir, 'index.html') && fs.existsSync(lastOpened) && calls().length === 0, `${lastOpened} | claude ${calls().length}`);
    const h1 = fs.existsSync(path.join(d1.dir || '', 'index.html')) ? fs.readFileSync(path.join(d1.dir, 'index.html'), 'utf8') : '';
    ok('D03', '만든 진단서는 이 가짜 홈의 것(사람 세션 8개, 요약)', h1.includes('사람 세션 8개') && h1.includes('id="sum">요약'), h1.slice(0, 0));
    ok('D04', '진단 중에는 진단서·검사 버튼이 잠기고, 또 요청하면 "이미 실행 중"(엔진 하나만)', lockedNow && busy2 && busy2.busy === true, JSON.stringify(busy2));
    const at1 = new Date(d1.at || 0);
    const hh = at1.getHours();
    const when1 = `${at1.getMonth() + 1}월 ${at1.getDate()}일 ${hh < 12 ? '오전' : '오후'} ${hh % 12 || 12}:${String(at1.getMinutes()).padStart(2, '0')}`;
    ok('D05', '만든 뒤 화면: "진단서 열기"와 만든 시각(이 PC 시각)·사람 세션 수가 meta.json과 같음', !(await js('document.querySelector("#dg-open").hidden')) && (await dtext()).includes(`마지막 진단서: ${when1}`) && (await dtext()).includes(`사람 세션 ${d1.sessions}개`), `${when1} | ${(await dtext()).slice(0, 160)}`);
    await js('document.querySelector("#dg-r-plan").click()');
    const planOk = await wait('!document.querySelector("#dg-plan").hidden && document.querySelector("#dg-plan-t").textContent.includes("내용 분석 계획")', 60000);
    const direct = spawnSync(findPython(), ['-B', DIAG_ENGINE, '--review', '--plan-json', '--out', path.join(DATA, 'direct-plan.json'), ...untilArgs()], { env: await engineEnv(), encoding: 'utf8' });
    let dp = {};
    try { dp = JSON.parse(direct.stdout.trim().split('\n').pop()); } catch { dp = {}; }
    const shownPlan = await js('document.querySelector("#dg-plan-t").textContent');
    ok('D06', '내용 분석 "계획 보기": 엔진이 센 보낼 문서 수·글자 수가 그대로 보이고 "동의하고 실행", 아직 claude는 부르지 않음', planOk && dp.docs > 0 && shownPlan.includes(`내 문서 ${dp.docs}개(문서 약 ${Number(dp.doc_chars).toLocaleString('en-US')}자`) && shownPlan.includes(`보내는 글 약 ${Number(dp.chars).toLocaleString('en-US')}자`) && !(await js('document.querySelector("#dg-yes").disabled')) && calls().length === 0, `${dp.docs}/${dp.chars} | ${shownPlan}`);
    await js('document.querySelector("#dg-no").click()');
    ok('D07', '"취소"하면 계획이 닫히고 claude는 부르지 않음', (await js('document.querySelector("#dg-plan").hidden')) && calls().length === 0);
    const refused = await js('window.api.diagRun("review")');
    ok('D08', '계획을 보지 않은(취소한) 채 실행을 요청하면 거절(동의 없이 보내지 않음)', refused && refused.ok === false && !refused.busy && calls().length === 0, JSON.stringify(refused));
    await js('document.querySelector("#dg-r-plan").click()');
    await wait('!document.querySelector("#dg-plan").hidden && !document.querySelector("#dg-yes").disabled', 60000);
    const before = nDiag();
    await js('document.querySelector("#dg-yes").click()');
    const rdone = await wait('document.querySelector("#dg-msg").textContent.includes("만들었습니다")', 120000);
    const d2 = state().diag || {};
    const r2 = d2.dir ? JSON.parse(fs.readFileSync(path.join(d2.dir, 'result.json'), 'utf8')) : {};
    const n2 = ((r2.review || {}).suggestions || []).length;
    ok('D09', '동의하면 claude를 한 번 부르고, 받은 시각·제안 수(1개, 인용 확인됨)가 붙은 진단서를 새로 만들어 엶', rdone && calls().length === 1 && nDiag() === before + 1 && !!(r2.review || {}).at && n2 === 1 && d2.review_n === 1 && lastOpened === path.join(d2.dir, 'index.html') && (await dtext()).includes('제안 1개'), `claude ${calls().length} at ${(r2.review || {}).at} 제안 ${n2}/${d2.review_n} | ${await js('document.querySelector("#dg-r-at").textContent')}`);
    const again = await js('window.api.diagRun("review")');
    ok('D15', '동의 한 번에 실행 한 번: 실행한 뒤 같은 동의로 다시 요청하면 거절, claude는 더 부르지 않음', again && again.ok === false && !again.busy && calls().length === 1, JSON.stringify(again));
    await js('document.querySelector("#dg-make").click()');
    await wait(`document.querySelector("#dg-msg").textContent.includes("만들었습니다") && document.querySelector("#dg-msg").dataset.dir !== ${JSON.stringify(path.basename(d2.dir || ''))}`, 120000);
    const d3 = state().diag || {};
    const r3 = d3.dir ? JSON.parse(fs.readFileSync(path.join(d3.dir, 'result.json'), 'utf8')) : {};
    ok('D10', '다시 "진단서 만들기": claude는 더 부르지 않고 지난 내용 분석을 그 시각 그대로(이어 씀 표시) 이어 씀', d3.dir !== d2.dir && calls().length === 1 && (r3.review || {}).at === (r2.review || {}).at && (r3.review || {}).kept === true, `새 폴더 ${d3.dir !== d2.dir} claude ${calls().length} at ${(r3.review || {}).at}/${(r2.review || {}).at} kept ${(r3.review || {}).kept}`);
    await js('document.querySelector("#dg-m-plan").click()');
    await wait('!document.querySelector("#dg-plan").hidden && document.querySelector("#dg-plan-t").textContent.length > 0', 60000);
    ok('D11', '실측할 플러그인이 없으면(이 가짜 홈) 실측 계획에 그렇게 쓰고 실행 단추 없이 닫기만 있음', (await js('document.querySelector("#dg-plan-t").textContent')).includes('지금은 잴 것이 없습니다') && await js('document.querySelector("#dg-yes").hidden'), await js('document.querySelector("#dg-plan-t").textContent'));
    await js('document.querySelector("#dg-no").click()');
    const keepC = process.env.AD_CLAUDE;
    process.env.AD_CLAUDE = path.join(DATA, 'no-such-claude');
    await js('document.querySelector("#dg-r-plan").click()');
    await wait('!document.querySelector("#dg-plan").hidden && document.querySelector("#dg-plan-t").textContent.length > 0', 60000);
    const noC = await js('document.querySelector("#dg-plan-t").textContent');
    ok('D12', '고른 claude 파일이 없으면 계획에 "고른 claude 파일이 없습니다"와 그 경로·다시 고르는 곳(고급 설정), "동의하고 실행"은 잠김', noC.includes('고른 claude 파일이 없습니다') && noC.includes('no-such-claude') && noC.includes('고급 설정') && noC.includes('"고르기…"') && await js('document.querySelector("#dg-yes").disabled'), noC.slice(0, 160));
    await js('document.querySelector("#dg-no").click()');
    process.env.AD_CLAUDE = keepC;
    // 계획을 본 뒤 보낼 문서가 바뀌면 보내지 않고 새 계획을 보임
    const qfile = (((r2.review || {}).suggestions || [])[0] || { quotes: [{}] }).quotes[0].file;
    await js('document.querySelector("#dg-r-plan").click()');
    await wait('!document.querySelector("#dg-plan").hidden && !document.querySelector("#dg-yes").disabled', 60000);
    const off16 = await js(`(() => { const c = [...document.querySelectorAll("#dg-plan-list input")].find((x) => x.dataset.path !== ${JSON.stringify(qfile || '')}); if (!c) return ''; c.checked = false; c.onchange(); return c.dataset.path; })()`);
    const re16 = !!off16 && await wait(`!document.querySelector("#dg-plan").hidden && !document.querySelector("#dg-yes").disabled && planExclude.includes(${JSON.stringify(off16)})`, 60000);
    const planA = await js('document.querySelector("#dg-plan-t").textContent');
    if (qfile && fs.existsSync(qfile)) fs.appendFileSync(qfile, '\n- 계획을 본 뒤 덧붙인 줄입니다. 이 줄 때문에 보낼 글이 길어집니다.\n');
    const c16 = calls().length;
    await js('document.querySelector("#dg-yes").click()');
    const changed = await wait('document.querySelector("#dg-plan-note").textContent.includes("바뀌어") && !document.querySelector("#dg-plan-note").hidden && !document.querySelector("#dg-plan").hidden', 60000);
    const planB = await js('document.querySelector("#dg-plan-t").textContent');
    const kept16 = await js(`(() => { const c = [...document.querySelectorAll("#dg-plan-list input")].find((x) => x.dataset.path === ${JSON.stringify(off16)}); return c ? !c.checked : null; })()`);
    const shown16 = JSON.stringify((planShown.review || {}).exclude || []);
    ok('D16', '계획을 본 뒤 보낼 문서가 바뀌면 보내지 않고(claude 안 부름) "바뀌어" 안내와 새 계획을 보임 — 사람이 뺀 문서는 새 계획에서도 빠진 채(체크 꺼짐·동의 기록에 남음)', !!qfile && re16 && changed && calls().length === c16 && planB !== planA
      && kept16 === true && shown16 === JSON.stringify([off16]), `${planA.slice(0, 60)} → ${planB.slice(0, 60)} | off ${off16} kept ${kept16} shown ${shown16}`);
    await js('document.querySelector("#dg-no").click(); planExclude = []; keepSet("planExclude", []);');   // 뺀 문서는 이제 다음에도 빠진 채라 시험이 되돌린다
    // 문서가 바뀐 뒤 진단서를 다시 만들면 이어 쓴 내용 분석에 화면도 "다시 분석 권함"
    fs.writeFileSync(qfile, fs.readFileSync(qfile, 'utf8').split(((((r2.review || {}).suggestions || [])[0] || { quotes: [{}] }).quotes[0].text) || '\u0000').join('(지운 줄)'));
    await js('document.querySelector("#dg-make").click()');
    await wait('document.querySelector("#dg-msg").textContent.includes("만들었습니다")', 120000);
    const t31 = await js('document.querySelector("#dg-r-at").textContent');
    ok('D31', '인용한 줄이 지워진 뒤 진단서를 다시 만들면 화면에도 "받은 뒤 문서가 바뀜 … 다시 분석 권함"', t31.includes('다시 분석 권함') && t31.includes('1개 중 0개'), t31);
    // 사람이 뺀 문서: 보내지 않은 채 끝난 뒤(시간 지남·claude 실패·멈추기) 계획을 다시 열어도 빠진 채
    const off41 = async () => {
      const f = await js(`(() => { const c = [...document.querySelectorAll("#dg-plan-list input")].find((x) => x.checked && x.dataset.path !== ${JSON.stringify(qfile || '')}); if (!c) return ''; c.checked = false; c.onchange(); return c.dataset.path; })()`);
      return !!f && await wait(`!document.querySelector("#dg-plan").hidden && !document.querySelector("#dg-yes").disabled && [...document.querySelectorAll("#dg-plan-list input")].some((x) => x.dataset.path === ${JSON.stringify(f)} && !x.checked)`, 60000) ? f : '';
    };
    const kept41 = {};
    const see41 = async (name, f) => {   // 다시 열어 체크가 꺼져 있고 동의 기록에도 뺀 문서로 남았나 → 닫음
      await js('document.querySelector("#dg-r-plan").click()');
      await wait('!document.querySelector("#dg-plan").hidden && !document.querySelector("#dg-yes").disabled', 60000);
      const off = await js(`[...document.querySelectorAll("#dg-plan-list input")].filter((x) => !x.checked).map((x) => x.dataset.path)`);
      kept41[name] = !!f && JSON.stringify(off) === JSON.stringify([f]) && JSON.stringify((planShown.review || {}).exclude) === JSON.stringify([f]);
      await js('document.querySelector("#dg-no").click()');
      await js('planExclude = []; keepSet("planExclude", [])');
    };
    // 동의는 시간이 지나면 사라짐(시험에서는 CA_CONSENT_MS)
    await js('document.querySelector("#dg-r-plan").click()');
    await wait('!document.querySelector("#dg-plan").hidden && !document.querySelector("#dg-yes").disabled', 60000);
    const f17 = await off41();
    await new Promise((r) => setTimeout(r, Number(process.env.CA_CONSENT_MS || 600000) + 500));
    const c17 = calls().length;
    await js('document.querySelector("#dg-yes").click()');
    const expired = await wait('document.querySelector("#dg-msg").textContent.includes("시간이 지나")', 20000);
    ok('D17', '계획을 본 지 오래되면(동의 시간 초과) 실행하지 않고 계획을 다시 보라고 함', expired && calls().length === c17, await js('document.querySelector("#dg-msg").textContent'));
    await see41('시간 지남', f17);
    // 다시 받은 내용 분석이 실패하면 앞서 받은 것을 지키고 실패 까닭을 보임
    fs.writeFileSync(process.env.FAKE_CLAUDE_FAIL, '1');
    await js('document.querySelector("#dg-r-plan").click()');
    await wait('!document.querySelector("#dg-plan").hidden && !document.querySelector("#dg-yes").disabled', 60000);
    const f18 = await off41();
    await js('document.querySelector("#dg-yes").click()');
    await wait('document.querySelector("#dg-msg").textContent.includes("만들었습니다") || document.querySelector("#dg-msg").textContent.includes("못했습니다") || document.querySelector("#dg-msg").textContent.includes("실패했습니다")', 120000);
    fs.unlinkSync(process.env.FAKE_CLAUDE_FAIL);
    const d18 = state().diag || {};
    const r18 = d18.dir ? JSON.parse(fs.readFileSync(path.join(d18.dir, 'result.json'), 'utf8')) : {};
    const t18 = await js('document.querySelector("#dg-r-at").textContent');
    const m18 = await js('document.querySelector("#dg-msg").textContent');
    ok('D18', '다시 받은 내용 분석이 실패하면 앞서 받은 제안(그 시각)을 지키고, 화면에 마지막 시도의 실패 까닭, 맨 위 안내도 "실패"와 할 일', (r18.review || {}).at === (r2.review || {}).at && t18.includes('로그인이 필요합니다') && t18.includes('제안 1개') && t18.includes('마지막 시도') && m18.includes('실패했습니다') && m18.includes('claude'), `${t18} | ${m18}`);
    await see41('claude 실패', f18);
    fs.writeFileSync(process.env.FAKE_CLAUDE_SLOW, '1');
    await js('document.querySelector("#dg-r-plan").click()');
    await wait('!document.querySelector("#dg-plan").hidden && !document.querySelector("#dg-yes").disabled', 60000);
    const f13 = await off41();
    const n4 = nDiag();
    const c13 = calls().length;  // 지금까지의 호출 수 — 이번에 새로 뜬 느린 claude를 기다린다(앞 단계의 끝난 호출을 보지 않게)
    await js('document.querySelector("#dg-yes").click()');
    const t0 = Date.now();
    while (calls().length < c13 + 1 && Date.now() - t0 < 60000) await new Promise((r) => setTimeout(r, 200));
    const slowPid = parseInt((calls()[c13] || '').split(' ')[0], 10);
    await js('document.querySelector("#dg-cancel").click()');
    const stopped = await wait('document.querySelector("#dg-msg").textContent.includes("멈췄습니다")', 20000);
    await new Promise((r) => setTimeout(r, 800));
    let alive = false;
    try { process.kill(slowPid, 0); alive = true; } catch { alive = false; }
    fs.unlinkSync(process.env.FAKE_CLAUDE_SLOW);
    ok('D13', '실행 중 "멈추기": 엔진과 그 아래 claude까지 끄고(사용량이 계속 들지 않게), 반쯤 만든 진단서는 남기지 않음', stopped && slowPid > 0 && !alive && nDiag() === n4 && !(await js('document.querySelector("#dg-make").disabled')), `pid ${slowPid} 살아 있음 ${alive} 진단서 ${n4}→${nDiag()}`);
    await see41('멈추기', f13);
    ok('D42', '보내지 않은 채 끝난 뒤(시간 지남·claude 실패·멈추기) 계획을 다시 열어도 사람이 뺀 문서는 빠진 채(체크 꺼짐·동의 기록)', ['시간 지남', 'claude 실패', '멈추기'].every((k) => kept41[k] === true), JSON.stringify([kept41, f17, f18, f13]));
    // 검사 화면의 "멈추기"로도 진단(claude까지)이 멈춤
    fs.writeFileSync(process.env.FAKE_CLAUDE_SLOW, '1');
    await js('document.querySelector("#dg-r-plan").click()');
    await wait('!document.querySelector("#dg-plan").hidden && !document.querySelector("#dg-yes").disabled', 60000);
    const n19 = nDiag();
    const c19 = calls().length;
    await js('document.querySelector("#dg-yes").click()');
    const t19 = Date.now();
    while (calls().length < c19 + 1 && Date.now() - t19 < 60000) await new Promise((r) => setTimeout(r, 200));
    const pid19 = parseInt((calls()[c19] || '').split(' ')[0], 10);
    await js('document.querySelector("#cancel-btn").click()');
    const stop19 = await wait('document.querySelector("#dg-msg").textContent.includes("멈췄습니다")', 20000);
    await new Promise((r) => setTimeout(r, 800));
    let alive19 = false;
    try { process.kill(pid19, 0); alive19 = true; } catch { alive19 = false; }
    fs.unlinkSync(process.env.FAKE_CLAUDE_SLOW);
    ok('D19', '진단 중 검사 화면의 "멈추기"를 눌러도 claude까지 끄고 반쯤 만든 진단서를 남기지 않음', stop19 && pid19 > 0 && !alive19 && nDiag() === n19, `pid ${pid19} 살아 있음 ${alive19}`);
    // claude 위치: 설정에서 직접 고르기, 로그인 셸에 묻기
    const keepAD = process.env.AD_CLAUDE;
    delete process.env.AD_CLAUDE;
    const fake2 = path.join(DATA, 'picked-claude');  // 셸 흉내가 답하는 파일과 다른 파일을 고른다(고른 것을 정말 쓰는지)
    fs.copyFileSync(keepAD, fake2);
    fs.chmodSync(fake2, 0o755);
    process.env.CA_PICK_FILE = fake2;
    await js('document.querySelector(".side a[data-s=settings]").click()');
    await js('document.querySelector("#claude-pick").click()');
    await wait(`document.querySelector("#claude-at").textContent.includes(${JSON.stringify(fake2)})`, 10000);
    const setTxt = await js('document.querySelector("#claude-at").textContent');
    const shCount = () => { try { return fs.readFileSync(path.join(path.dirname(process.env.CA_TEST_LOGIN_SHELL), 'loginshell.log'), 'utf8').split('\n').filter(Boolean).length; } catch { return 0; } };
    for (let i = 0; i < 100 && shellProcs.size; i += 1) await new Promise((r) => setTimeout(r, 100));  // 설정 화면을 열 때 시작된 물음이 끝난 뒤에 센다
    await new Promise((r) => setTimeout(r, 300));
    Object.keys(shellCache).forEach((k) => delete shellCache[k]);  // 기억한 셸 답을 비운다 — 고른 뒤에 셸에 다시 물으면 새 셸이 떠서 잡히게(헛통과 막기)
    const sh37 = shCount();
    const pk = await js('window.api.diagPlan("review")');
    ok('D20', '설정 → claude 위치 "고르기…"로 고른 claude를 저장하고 진단이 그것을 씀(셸이 답하는 것과 다른 파일)', setTxt.includes('직접 고름') && pk.claude === fake2 && (readJSON(CONFIG, {}) || {}).claude_path === fake2, `${setTxt} | ${pk.claude}`);
    const env37 = await engineEnv();
    ok('D37', 'claude를 직접 고르면 셸 설정을 읽지 않고(로그인 셸을 부르지 않음), 고른 파일의 폴더를 PATH 앞에 붙임', shCount() === sh37 && String(env37.PATH || '').startsWith(path.dirname(fake2) + ':'), `셸 ${sh37}→${shCount()} PATH ${String(env37.PATH).slice(0, 80)}`);
    await js('window.api.diagPlanClear()');
    const sh21 = shCount();
    await js('document.querySelector("#claude-auto").click()');
    await wait('!document.querySelector("#claude-at").textContent.includes("직접 고름")', 10000);
    const pk2 = await js('window.api.diagPlan("review")');   // 셸에만 claude가 있는 PC
    await js('window.api.diagPlanClear()');
    const shTxt = await js('document.querySelector("#claude-at").textContent');
    const shLog = (() => { try { return fs.readFileSync(path.join(path.dirname(process.env.CA_TEST_LOGIN_SHELL), 'loginshell.log'), 'utf8'); } catch { return ''; } })();
    const newSh = shLog.split('\n').filter(Boolean).slice(sh21);
    ok('D21', '셸에만 claude가 있어도 계획을 실행할 수 있음 — "자동으로 찾기"로 되돌리면 대화형 로그인 셸(-il, .zshrc까지 읽음)에 이번에 새로 claude 위치를 물어 찾음(Finder로 연 앱의 짧은 PATH 대비)', pk2.claude === keepAD && pk2.canRun === true && !(readJSON(CONFIG, {}) || {}).claude_path && newSh.some((l) => /^loginshell -il /.test(l)) && shTxt.includes('로그인 셸에서 찾음'), `${pk2.claude} | ${shTxt} | 새 줄 ${newSh.join(' / ').slice(0, 80)}`);
    // 고른 claude 위치는 같은 설정 화면에서 다른 것을 바꿔 저장해도 남음
    await js('document.querySelector("#claude-pick").click()');
    await wait('document.querySelector("#claude-at").textContent.includes("직접 고름")', 10000);
    const vBefore = !!(((readJSON(CONFIG, {}) || {}).checks || {}).vague || {}).enabled;
    await js('document.querySelector("#set-vague").click()');
    await new Promise((r) => setTimeout(r, 800));
    const cfg29 = readJSON(CONFIG, {}) || {};
    const vAfter = !!((cfg29.checks || {}).vague || {}).enabled;
    ok('D29', '고른 claude 위치는 같은 설정 화면에서 다른 칸(모호한 표현 검사)을 바꿔 저장해도 지워지지 않음(그 칸은 실제로 저장됨)', vBefore !== vAfter && cfg29.claude_path === fake2, `${vBefore}→${vAfter} ${JSON.stringify(cfg29).slice(0, 160)}`);
    await js('document.querySelector("#set-vague").click()');
    await new Promise((r) => setTimeout(r, 500));
    await js('document.querySelector("#claude-auto").click()');
    await wait('!document.querySelector("#claude-at").textContent.includes("직접 고름")', 10000);
    await js('window.api.diagPlanClear()');
    // "자동으로 찾기"는 셸에 다시 묻는다(터미널에서 claude를 깐 뒤 눌러도 반영되게)
    const shLines = () => { try { return fs.readFileSync(path.join(path.dirname(process.env.CA_TEST_LOGIN_SHELL), 'loginshell.log'), 'utf8').split('\n').filter(Boolean).length; } catch { return 0; } };
    const l33 = shLines();
    await js('document.querySelector("#claude-auto").click()');
    await js('window.api.diagPlan("review")');
    await js('window.api.diagPlanClear()');
    ok('D33', '"자동으로 찾기"를 누르면 로그인 셸에 다시 물음(앞서 받은 답을 그대로 쓰지 않음)', shLines() > l33, `${l33}→${shLines()}`);
    // 셸이 느려도(20초, 출력을 쥔 배경 프로그램) 8초 제한 안에 넘어가고 자물쇠가 풀림
    const keepSh = process.env.CA_TEST_LOGIN_SHELL;
    process.env.CA_TEST_LOGIN_SHELL = process.env.CA_TEST_SLOW_SHELL;
    fs.writeFileSync(process.env.CA_TEST_SLOW_FLAG, '1');
    const t32 = Date.now();
    const p32 = await js('window.api.diagPlan("review")');
    const dt32 = Date.now() - t32;
    await js('window.api.diagPlanClear()');
    fs.unlinkSync(process.env.CA_TEST_SLOW_FLAG);   // 이제 같은 셸이 빨리 답한다 — 늦었던 빈 답을 기억하지 않고 다시 물어야 찾는다
    const free32 = await js('window.api.diagPlan("review")');
    await js('window.api.diagPlanClear()');
    ok('D32', '로그인 셸이 느리거나 출력을 쥔 배경 프로그램을 남겨도 8초 제한 안에 넘어가고(13초 안), 그 늦은 빈 답은 기억하지 않아 셸이 빨라지면 다시 찾음', dt32 < 13000 && p32 && !p32.busy && free32 && !free32.busy && free32.claude === keepAD, `${dt32}ms 다음 ${free32 && free32.claude}`);
    // 셸을 기다리는 동안(엔진 시작 전)에도 업데이트는 거절되고 멈추기가 들음
    process.env.CA_TEST_LOGIN_SHELL = keepSh;  // 계획은 빠른 셸(가짜 claude 위치를 답함)로
    await js('document.querySelector(".side a[data-s=home]").click()');
    await js('document.querySelector("#dg-no").click(); document.querySelector("#dg-plan-t").textContent = ""');  // 앞 단계에 열려 있던 계획 창을 닫고 새 계획만 본다
    await js('document.querySelector("#dg-r-plan").click()');   // 계획은 빠른 셸로 세우고(캐시), 실행 때는 느린 셸(4초)을 기다리게
    const planOk34 = await wait('!document.querySelector("#dg-plan").hidden && document.querySelector("#dg-plan-t").textContent.includes("내용 분석 계획") && !document.querySelector("#dg-yes").disabled', 60000);  // 전제: 실행할 수 있는 계획
    process.env.CA_TEST_LOGIN_SHELL = process.env.CA_TEST_MID_SHELL;
    const n34 = nDiag();
    const c34 = calls().length;
    await js('document.querySelector("#dg-yes").click()');
    await new Promise((r) => setTimeout(r, 1000));
    const upd34 = await js('window.api.doUpdate()');
    await js('document.querySelector("#dg-cancel").click()');
    const stop34 = await wait('document.querySelector("#dg-msg").textContent.includes("멈췄습니다")', 20000);
    await new Promise((r) => setTimeout(r, 4000));
    ok('D34', '내용 분석이 셸을 기다리는 동안(엔진 시작 전)에도 업데이트는 거절되고, 멈추기를 누르면 claude를 부르지 않고 진단서도 만들지 않음', planOk34 && upd34 && upd34.ok === false && /진단/.test(upd34.error || '') && stop34 && calls().length === c34 && nDiag() === n34, `계획 ${planOk34} ${JSON.stringify(upd34)} 멈춤 ${stop34} claude ${c34}→${calls().length} ${n34}→${nDiag()} | ${await js('document.querySelector("#dg-msg").textContent')}`);
    process.env.CA_TEST_LOGIN_SHELL = keepSh;
    await js('document.querySelector(".side a[data-s=settings]").click()');
    process.env.AD_CLAUDE = keepAD;
    delete process.env.CA_PICK_FILE;
    // 업데이트 중에는 진단(계획·실행)과 검사를 거절하고 claude를 부르지 않음
    const c38 = calls().length;
    const n38 = nDiag();
    updating = true;
    const u1 = await js('window.api.diagPlan("review")');
    const u2 = await js('window.api.diagRun("base")');
    const u3 = await js('window.api.scan()');
    updating = false;
    ok('D38', '업데이트 중에는 진단 계획·진단서 만들기·지금 검사를 거절(claude 안 부름, 진단서 안 만듦)', [u1, u2, u3].every((u) => u && u.ok === false && /업데이트/.test(u.error || '')) && calls().length === c38 && nDiag() === n38, JSON.stringify([u1, u2, u3]).slice(0, 200));
    await js('document.querySelector(".side a[data-s=home]").click()');
    // 검사 중에는 진단서 버튼도 잠김
    const q22 = 'JSON.stringify(["#scan-btn", "#dg-make", "#dg-m-plan", "#dg-r-plan", "#h-share"].map((x) => document.querySelector(x).disabled))';
    ['9999-old-format', '9998-no-records'].forEach((d) => fs.rmSync(path.join(REPORTS, d), { recursive: true, force: true }));   // 앞 시험이 만든 가짜 결과 — 남아 있으면 검사가 그것과 비교하다 실패함
    const pre22 = await js(q22);
    await js('document.querySelector("#scan-btn").click()');
    const a22 = await js(q22);
    const in22 = await wait('document.querySelector("#scan tr[data-st=diag]").lastElementChild.textContent === "진행 중"', 120000, 50);
    const b22 = await js(q22);
    const still22 = await js('document.querySelector("#scan tr[data-st=diag]").lastElementChild.textContent');
    await wait('!document.querySelector("#scan-btn").disabled', 180000);
    const c22 = await js(q22);
    const done22 = await js('document.querySelector("#home").classList.contains("on") && document.querySelector("#scan tr[data-st=diag]").lastElementChild.textContent === "✓ 끝남"');   // 전제: 검사가 진단서까지 성공
    updating = true;   // 거절되어 곧바로 실패하는 검사 뒤에도 풀림
    await js('scan()');
    updating = false;
    const e22 = await js(q22);
    const all22 = (v) => JSON.stringify([v, v, v, v, v]);
    ok('D22', '"지금 검사"의 검사 단계와 진단서 단계 모두 진단서 만들기·계획 보기·공유하기 단추가 잠기고, 끝나거나 실패하면 풀림',
      pre22 === all22(false) && a22 === all22(true) && in22 && still22 === '진행 중' && b22 === all22(true) && c22 === all22(false) && done22 && e22 === all22(false), `${pre22} 검사 ${a22} 진단서 ${in22}/${still22} ${b22} 끝 ${c22} 실패 ${e22}`);
    await js('document.querySelector(".side a[data-s=home]").click()');
    // 진단서는 최근 10개만 남김(앱 데이터 폴더가 끝없이 쌓이지 않게)
    for (let i = 0; i < 11; i += 1) {
      const od = path.join(DATA, 'diagnoses', `1999-01-01-00-00-${String(i).padStart(2, '0')}-000-old`);
      fs.mkdirSync(od, { recursive: true });
      fs.writeFileSync(path.join(od, 'meta.json'), '{}');
      fs.writeFileSync(path.join(od, 'index.html'), '');
    }
    await js('document.querySelector(".side a[data-s=home]").click()');
    await js('document.querySelector("#dg-make").click()');
    await wait('document.querySelector("#dg-msg").textContent.includes("만들었습니다")', 120000);
    const left = diagNames();
    const newest = path.basename((state().diag || {}).dir || '');
    ok('D30', '진단서 폴더 이름은 밀리초 시각 + 고유 꼬리(같은 초에 다시 만들어도 겹치지 않음)', /^\d{4}-\d\d-\d\d-\d\d-\d\d-\d\d-\d{3}-[A-Za-z0-9]{6}$/.test(newest), newest);
    ok('D24', '진단서는 최근 10개만 남기고 오래된 것부터 지움(방금 만든 것은 남음)', left.length === 10 && left.includes(newest) && !left.includes('1999-01-01-00-00-00-000-old'), `${left.length}개 · ${newest}`);
    await js('document.querySelector(".side a[data-s=home]").click()');
    // 다시 말한 것: 검사가 모은 것 → 계획 → 동의 → 묶음 → 규칙을 넣으면 알아봄(가짜 claude)
    process.env.AD_CLAUDE = path.join(path.dirname(process.env.FAKE_CLAUDE_LOG), 'fakeclaude');
    const cE = calls().length;
    const homeRP = process.env.CA_ENGINE_HOME || app.getPath('home');
    const logE = path.join(homeRP, '.claude', 'projects', '-repeats-test', 'e.jsonl');   // 되풀이한 말 두 마디(이 시험 뒤에 지움)
    const atE = Date.parse(process.env.CA_UNTIL || new Date().toISOString()) - 3600e3;
    fs.mkdirSync(path.dirname(logE), { recursive: true });
    fs.writeFileSync(logE, ['왜 영어로 답해?', '또 영어로 답하는데?'].map((t, i) => JSON.stringify({ type: 'user', timestamp: new Date(atE + i * 1000).toISOString(), cwd: homeRP, origin: { kind: 'human' }, message: { role: 'user', content: t } })).join('\n') + '\n');
    const mdE = path.join(homeRP, '.claude', 'CLAUDE.md');
    const mdWas = fs.existsSync(mdE) ? fs.readFileSync(mdE, 'utf8') : null;
    fs.writeFileSync(mdE, `${mdWas || ''}\n- 시험에서 견줄 규칙 한 줄이다\n`);
    const rf = await js('window.api.repeats("refresh")');
    await js('load().then(() => go("repeats"))');
    const v0 = rf.view || {};
    ok('E01', '규칙 관리: 모으기는 claude를 부르지 않고, 모은 말의 수가 화면에 보이며, 저장 파일은 나만 읽음', rf.ok && v0.asks >= 2 && calls().length === cE && (await js('document.querySelector("#rp-top").textContent')).includes(`친 말 ${v0.asks}개`) && [RP_STORE, RP_VIEW].every((f) => (fs.statSync(f).mode & 0o777) === 0o600), JSON.stringify(rf).slice(0, 300));
    const noAsk = await js('window.api.repeats("run")');
    await js('document.querySelector("#rp-plan").click()');
    const shE = await wait('!document.querySelector("#rp-sheet").hidden', 60000);
    const sentR = await js('document.querySelector("#rp-text").textContent');
    await js('document.querySelector("#rp-norules").click()');
    const noR = await wait('!document.querySelector("#rp-sheet").hidden && !document.querySelector("#rp-text").textContent.includes("견줄 규칙")', 60000);
    await js('document.querySelector("#rp-norules").click()');
    await wait('!document.querySelector("#rp-sheet").hidden && document.querySelector("#rp-text").textContent.includes("견줄 규칙")', 60000);
    const sentE = await js('document.querySelector("#rp-text").textContent');
    ok('E02', '계획을 보지 않고 보내라는 요청은 거절, 계획 창에는 보낼 글이 그대로 보이고 홈 경로가 없으며 아직 claude를 부르지 않음', noAsk.ok === false && !noAsk.busy && shE && sentE.includes('\n말:\n') && !/\/Users\/\w/.test(sentE) && calls().length === cE, JSON.stringify(noAsk));
    await js('document.querySelector("#rp-yes").click()');
    const doneE = await wait('document.querySelectorAll("#rp-list .rp").length === 1', 60000);
    const again2 = await js('window.api.repeats("run")');
    ok('E03', '동의하면 claude를 한 번 부르고 묶음과 규칙이 보임, 같은 동의로 다시 보내지 못함', doneE && calls().length === cE + 1 && (await js('document.querySelector("#rp-list .rp .rule").textContent')) === '가짜 규칙 한 줄을 지킨다' && again2.ok === false && !again2.busy, `${calls().length - cE} ${await js('document.querySelector("#rp-msg").textContent')}`);
    const likeE = await js('[document.querySelector("#rp-list .rp .like").textContent, (document.querySelector("#rp-list .rp [data-pick]").checked ? "골라 둠" : "골라 두지 않음"), (document.querySelector("#rp-list .rp [data-pick]").click(), document.querySelector("#rp-put").textContent)].join("|")').catch((e) => String(e));
    await js('document.querySelector("#rp-list .rp [data-op=unlike]").click()').catch(() => 0);
    const unE = await wait('!!document.querySelector("#rp-list .rp [data-op=like]") && !document.querySelector("#rp-list .rp .like")', 60000);
    fs.writeFileSync(mdE, `${mdWas || ''}\n- 가짜 규칙 한 줄을 지킨다.\n`);
    const rf2 = await js('window.api.repeats("refresh")');
    const c04 = calls().length;   // 뒤의 시험도 claude를 부르므로 여기서 센다
    if (mdWas === null) fs.unlinkSync(mdE); else fs.writeFileSync(mdE, mdWas);
    fs.rmSync(path.dirname(logE), { recursive: true, force: true });
    // 규칙 지킴: 검사가 센 것 → 막기 켜기(걸 내용만 만들고 Claude 설정은 바꾸지 않음) → 끄기, 자동 확인 등록과 해제
    const cK = calls().length;
    const logK = path.join(homeRP, '.claude', 'projects', '-keep-test', 'k.jsonl');
    fs.mkdirSync(path.dirname(logK), { recursive: true });
    const lineK = (s, type, content) => JSON.stringify({ type, uuid: `k${s}`, timestamp: new Date(atE + s * 1000).toISOString(), cwd: homeRP, message: { role: type, content } });
    fs.writeFileSync(logK, [lineK(0, 'user', '커밋해 줘'), lineK(5, 'assistant', [{ type: 'tool_use', id: 'k1', name: 'Bash', input: { command: 'npm test | tail -3 && git commit -m a' } }]), lineK(9, 'user', [{ type: 'tool_result', tool_use_id: 'k1', content: 'ok' }])].join('\n') + '\n');
    const mdK = fs.existsSync(mdE) ? fs.readFileSync(mdE, 'utf8') : null;
    fs.writeFileSync(mdE, `${mdK || ''}\n- 확인 명령 출력을 파이프로 자른 채 \`&& git commit\`을 잇지 않는다.\n`);
    const setK = path.join(homeRP, '.claude', 'settings.json'), setK0 = fs.existsSync(setK) ? fs.readFileSync(setK, 'utf8') : null;
    const rk = await js('window.api.keep("refresh")');
    await js('load().then(() => go("repeats"))');
    const ruleK = ((rk.view || {}).rules || []).find((x) => x.kind === 'cut') || {};
    const cardK = await js(`(document.querySelector('#kp-list .kp[data-key="${ruleK.key}"]') || {}).textContent || ''`);
    ok('E20', '지킴 현황: claude를 부르지 않고 규칙과 어긴 수를 세어 보이며, 저장 파일은 나만 읽음', rk.ok && ruleK.week && ruleK.week[1] === 1 && cardK.includes('파이프로 자른') && calls().length === cK && [KP_STORE, KP_VIEW].every((f) => (fs.statSync(f).mode & 0o777) === 0o600), JSON.stringify([rk.error, ruleK, cardK]).slice(0, 600));
    const onK = await js(`window.api.keep("on", ${JSON.stringify(ruleK.key || '')})`);
    const cmdK = JSON.stringify(((onK.view || {}).hooks || {}).PreToolUse || '');
    const payK = JSON.stringify({ hook_event_name: 'PreToolUse', tool_name: 'Bash', tool_input: { command: 'npm test | tail -3 && git commit -m a' }, cwd: homeRP });
    const hookK = (((((onK.view || {}).hooks || {}).PreToolUse || [])[0] || {}).hooks || [])[0] || {};
    const outK = hookK.command ? spawnSync('/bin/sh', ['-c', hookK.command], { input: payK, encoding: 'utf8', timeout: 20000 }) : {};
    ok('E21', '막기를 켜면 설정에 걸 명령이 나오고, 그 명령을 그대로 돌리면 실제로 막음. Claude 설정 파일은 앱이 바꾸지 않음', onK.ok && cmdK.includes('guard.py') && outK.status === 0 && String(outK.stdout).includes('"deny"') && (fs.existsSync(setK) ? fs.readFileSync(setK, 'utf8') : null) === setK0, [onK.error, cmdK, outK.status, outK.stdout, outK.stderr].join(' | ').slice(0, 600));
    const offK = await js(`window.api.keep("off", ${JSON.stringify(ruleK.key || '')})`);
    const outK2 = hookK.command ? spawnSync('/bin/sh', ['-c', hookK.command], { input: payK, encoding: 'utf8', timeout: 20000 }) : {};
    ok('E22', '끄면 걸린 채로도 막지 않고, 모르는 요청은 거절', offK.ok && outK2.status === 0 && !String(outK2.stdout).includes('deny') && (await js('window.api.keep("rm")')).ok === false, String(outK2.stdout));
    const au0 = await js('window.api.auto("get")'), au1 = await js('window.api.auto("on")');
    const plK = fs.existsSync(AUTO_FILE) ? spawnSync('/usr/bin/plutil', ['-extract', 'ProgramArguments', 'json', '-o', '-', AUTO_FILE], { encoding: 'utf8' }).stdout : '';
    const au2 = await js('window.api.auto("off")');
    ok('E23', '자동 확인: 처음은 꺼짐, 켜면 이 앱을 창 없이 여는 등록 파일이 생기고 끄면 없어짐', !!process.env.CA_AGENTS_DIR && au0.on === false && au1.on === true && plK.includes('--keep-check') && plK.replace(/\\\//g, '/').includes(process.execPath) && au2.on === false && !fs.existsSync(AUTO_FILE), JSON.stringify([au0, au1, plK, au2]));
    // 문서 관리: 이력이 섞인 규칙 찾기 → 사본 → 고친 뒤 견주기, 저장 위치 확인을 켜고 걸린 명령 그대로 돌리기
    fs.writeFileSync(mdE, `${mdK || ''}\n- 배포는 금요일 오후에 하지 않는다\n- 새 탭을 만들지 않는다(2026-09-07 지적)\n`);
    const cD = calls().length, rd = await js('window.api.docs("refresh")');
    const docD = ((rd.view || {}).docs || []).find((x) => x.path === mdE) || { bad: [] };
    const sD = await js(`window.api.docs("snap", ${JSON.stringify(mdE)})`);
    fs.writeFileSync(mdE, '- 새 탭을 만들지 않는다\n');
    const eD = await js('window.api.docs("refresh")');
    const oneD = ((((eD.view || {}).done || {}).docs) || [])[0] || { lost: [] };
    const kD = await js(`window.api.docs("skip", [${JSON.stringify(mdE)}])`), uD = await js(`window.api.docs("unskip", [${JSON.stringify(mdE)}])`);
    const skD = (r) => (((r.view || {}).docs || []).find((x) => x.path === mdE) || {}).skip;
    await js('load().then(() => go("docs"))');
    ok('E26', '문서 관리: claude를 부르지 않고 이력이 섞인 규칙을 찾고, 정리한 뒤 사라진 규칙을 화면에 보이며, 목록에서 빼고 되돌릴 수 있고, 저장한 것은 나만 읽음', rd.ok && skD(kD) === true && skD(uD) === false && docD.role === 'global' && docD.bad.some((b) => b.why === 'hist') && sD.ok && oneD.lost.some((x) => x.text.includes('금요일')) && (await js('document.querySelector("#dc-done").textContent')).includes('금요일') && calls().length === cD && [DC_STORE, DC_VIEW].every((f) => (fs.statSync(f).mode & 0o777) === 0o600) && (fs.statSync(DC_COPIES).mode & 0o077) === 0 && (await js('window.api.docs("rm")')).ok === false, JSON.stringify([rd.error, docD, sD.error, oneD]).slice(0, 700));
    const pD = await js('window.api.keep("place", 1000)');
    const hookD = (((((pD.view || {}).hooks || {}).UserPromptSubmit || [])[0] || {}).hooks || [])[0] || {};
    const askD = (x) => String((spawnSync('/bin/sh', ['-c', hookD.command || 'true'], { input: JSON.stringify({ cwd: homeRP, ...x }), encoding: 'utf8', timeout: 20000 })).stdout);
    const sayD = askD({ hook_event_name: 'UserPromptSubmit', prompt: '이거 기억해줘' }), noD = askD({ hook_event_name: 'PreToolUse', tool_name: 'Edit', tool_input: { file_path: mdE, old_string: '- 새 탭을', new_string: '- 2026-12-28에 고쳤다\n- 새 탭을' } });
    const pD0 = await js('window.api.keep("place", 0)');
    ok('E27', '저장 위치 확인: "기억해줘"에는 자리를 먼저 정하게 하고, 규칙 문서에 이력을 적으면 막으며, 끄면 끼어들지 않음', pD.ok && sayD.includes('전역 규칙') && noD.includes('"deny"') && pD0.ok && askD({ hook_event_name: 'UserPromptSubmit', prompt: '이거 기억해줘' }) === '', [pD.error, sayD, noD].join(' | ').slice(0, 600));
    await js('window.api.docs("done")');
    const cL = calls().length, mL = fs.readFileSync(mdE, 'utf8');
    fs.writeFileSync(mdE, '# 규칙\n\n## 지금 상태\n- 결제 화면을 만드는 중이고 주문은 끝났다\n- 다음은 배송 화면을 만든다\n');
    const rL = await js('window.api.layout("refresh")'), xL = (((rL.view || {}).common || {}).items || []).find((x) => x.rule === 'state-in-rule') || {};
    const pL = await js(`window.api.layout("pick", [${JSON.stringify(xL.key || '')}, "take"])`), oL = (((pL.view || {}).common || {}).items || []).find((x) => x.key === xL.key) || {};
    await js('load().then(() => go("docs"))');
    ok('E28', '전체 구조: claude를 부르지 않고 전역 규칙에 섞인 지금 상태를 찾아 화면에 보이고, 정한 것이 남으며, 모르는 것은 거절하고, 저장한 것은 나만 읽음', rL.ok && xL.path === mdE && oL.pick === 'take' && (await js('document.querySelector("#ly-list").textContent')).includes('지금 상태가 규칙 문서에 있음') && calls().length === cL && [LY_STORE, LY_VIEW].every((f) => (fs.statSync(f).mode & 0o777) === 0o600) && (await js('window.api.layout("rm")')).ok === false && (await js('window.api.layout("pick", ["x|1", "take"])')).ok === false, JSON.stringify([rL.error, xL, pL.error]).slice(0, 600));
    const sL = await js(`(async () => { const r = await window.api.layout('sent', [${JSON.stringify(xL.key)}, 7, '--run']); const x = [r.view.common, ...r.view.projects].flatMap((p) => p.items).find((i) => i.key === ${JSON.stringify(xL.key)}); return [!!(x && x.sent), x && x.pick, (await window.api.layout('sent', ['--run'])).ok]; })()`);
    ok('E28b', '담은 것을 맡기면 맡긴 때를 적음. 열쇠가 아닌 것은 넘기지 않음', sL[0] === true && sL[1] === 'take' && sL[2] === false, JSON.stringify(sL));
    // 규칙 뜻 분석: 동의 없이는 거절 → 계획 → 동의하면 한 번
    fs.writeFileSync(mdE, '- 고치기 전에는 언제나 먼저 묻는다\n- 묻지 않고 알아서 정하고 진행한다\n');
    await js('window.api.layout("refresh").then(load).then(() => go("docs"))');
    const noL = await js('window.api.layout("run")');
    await js('document.querySelector("#ly-plan").click()');
    const shL = await wait('!document.querySelector("#ly-sheet").hidden', 60000), sentLy = await js('document.querySelector("#ly-text").textContent'), cN = calls().length;
    await js('document.querySelector("#ly-yes").click()');
    const doneL = await wait('document.querySelector("#ly-list").textContent.includes("가짜 까닭")', 60000), againL = await js('window.api.layout("run")');
    ok('E29', '규칙 뜻 분석: 계획을 보지 않은 요청은 거절, 보낼 글이 그대로 보이고 홈 경로가 없으며, 동의하면 claude를 한 번 부르고 같은 동의로 다시 보내지 못함', noL.ok === false && !noL.busy && shL && sentLy.includes('묻지 않고 알아서') && !/\/Users\/\w/.test(sentLy) && cN === cL && doneL && calls().length === cL + 1 && againL.ok === false && !againL.busy, JSON.stringify([noL, shL, sentLy.slice(-200), cN - cL, calls().length - cL, againL, await js('document.querySelector("#dc-msg").textContent')]).slice(0, 700));
    // 열쇠가 바뀐 제안의 틀림 의견: 저장한 것을 옛 열쇠로 바꿔 두고 다시 본다
    const clL = async () => (((await js('window.api.layout("refresh")')).view || {}).common || { items: [] }).items.find((x) => x.rule === 'rules-clash') || {};
    const kC = (await clL()).key, oldC = 'rules-clash|0000000000', fbKeys = () => Object.keys((readJSON(FB_STORE, {}) || {}).marks || {});
    await js(`window.api.layout("pick", ["${kC}", "wrong"]).then(() => window.api.feedbackMark("layout:${kC}", "advice"))`);
    fs.writeFileSync(LY_STORE, fs.readFileSync(LY_STORE, 'utf8').split(kC).join(oldC)); fs.writeFileSync(FB_STORE, fs.readFileSync(FB_STORE, 'utf8').split(kC).join(oldC));
    const k0 = fbKeys(), mC = await clL(), k1 = fbKeys();
    await js(`window.api.layout("pick", ["${kC}", "none"]).then(() => window.api.feedbackMark("layout:${kC}", null))`);
    ok('E29b', '다시 분석해 열쇠가 바뀐 제안: 틀림과 그 의견이 함께 옮겨지고, 되돌리면 보낼 의견에서도 사라짐', k0.includes(`layout:${oldC}`) && mC.pick === 'wrong' && k1.includes(`layout:${kC}`) && !k1.includes(`layout:${oldC}`) && !fbKeys().some((k) => k.startsWith('layout:rules-clash')), JSON.stringify([k0, mC.pick, k1, fbKeys()]));
    fs.writeFileSync(mdE, mL);
    if (mdK === null) fs.unlinkSync(mdE); else fs.writeFileSync(mdE, mdK);
    fs.rmSync(path.dirname(logK), { recursive: true, force: true });
    // 잃은 시간: 막힌 기록 하나 → 재기 → 바꿨다고 표시 → 지난 검사에서 끈 플러그인
    const cG = calls().length;
    const logG = path.join(homeRP, '.claude', 'projects', '-gains-test', 'g.jsonl');
    fs.mkdirSync(path.dirname(logG), { recursive: true });
    const lineG = (s, type, content, x) => JSON.stringify({ type, uuid: `g${s}`, timestamp: new Date(atE + s * 1000).toISOString(), cwd: homeRP, message: { role: type, content }, ...x });
    const useG = (id) => [{ type: 'tool_use', id, name: 'Bash', input: { command: 'make' } }];
    fs.writeFileSync(logG, [lineG(0, 'user', '빌드해 줘'), lineG(10, 'assistant', useG('t1')), lineG(20, 'user', [{ type: 'tool_result', tool_use_id: 't1', is_error: true, content: 'PreToolUse:Bash hook error: [시험용 막음] 이유' }]), lineG(260, 'assistant', useG('t2')), lineG(400, 'assistant', useG('t3')), lineG(420, 'user', [{ type: 'tool_result', tool_use_id: 't3', is_error: true, content: 'PreToolUse:Bash hook error: [시험용 막음] 이유' }]), lineG(600, 'assistant', useG('t4'))].join('\n') + '\n');
    const refG = await js('window.api.gains("refresh")');
    await js('load().then(() => go("time"))');
    const cardG = await js('[...document.querySelectorAll("#gn-list .rp")].map((x) => x.textContent).find((x) => x.includes("시험용 막음")) || ""');
    const rawG = fs.existsSync(GN_STORE) ? fs.readFileSync(GN_STORE, 'utf8') : '';
    ok('E05', '시간 분석: claude를 부르지 않고 재며(막힘 2번 7분), 저장 파일은 나만 읽고 대화 글·홈 경로가 없음', refG.ok && calls().length === cG && cardG.includes('최대 7분') && cardG.includes('2번 막았습니다') && [GN_STORE, GN_VIEW].every((f) => (fs.statSync(f).mode & 0o777) === 0o600) && !rawG.includes('빌드해') && !rawG.includes(homeRP), `${cardG} ${JSON.stringify(refG).slice(0, 200)}`);
    await js('[...document.querySelectorAll("#gn-list .rp")].find((x) => x.textContent.includes("시험용 막음")).querySelector("[data-op=mark]").click()');
    const markG = await wait('document.querySelector("#gn-changes").textContent.includes("시험용 막음")', 60000);
    const badG = await js('window.api.gains("mark", "block|없는 원인")');
    ok('E06', '"변경 완료"를 누르면 "변경 내역"에 나타나되 아직 줄었다고 하지 않음, 모르는 원인·요청은 거절', markG && !(await js('document.querySelector("#gn-changes").textContent')).includes('줄었습니다') && badG.ok === false && !badG.busy && (await js('window.api.gains("rm")')).ok === false, `${await js('document.querySelector("#gn-changes").textContent')} ${JSON.stringify(badG)}`);
    fs.rmSync(path.dirname(logG), { recursive: true, force: true });
    // 고친 훅: 다시 검사해 다 모으기 전에는 지난 검사의 일로 세지 않고, 모은 뒤에는 홈 맨 위에 나온다
    const viewG = readJSON(GN_VIEW, {}), gat = path.join(REPORTS, listReports().pop().dir, 'gather.json'), gat0 = fs.existsSync(gat);
    writeJSON(GN_VIEW, { ...viewG, changes: [{ id: 'e', kind: 'mark', key: 'hook|settings/시험 훅', name: '시험 훅', day: '2026-12-01', seen: new Date().toISOString(), edit: 'fix', was: 1.9, took: 0.06, runs: 9, quick: 'less', done: true, state: 'wait', before: {}, after: {}, left: 0, others: 0, words: {} }] });
    await js('window.api.repeats("refresh")');
    const fixG = () => (((listReports().pop() || {}).change || {}).fixed || []).map((x) => `${x.t} ${x.why || ''}`).join('|');
    const fxA = fixG();
    await js('window.api.repeats("refresh", "scan")');
    const fxB = fixG();
    await js('load().then(() => go("home"))');
    const hmG = await js('document.querySelector("#home").textContent');
    writeJSON(GN_VIEW, viewG);
    ok('E15', '검사가 다 모은 때를 적어, 고친 훅은 그것을 알아본 검사의 일로만 세고 홈에 앞뒤 시간과 함께 나옴', gat0 && !fxA.includes('시험 훅') && fxB.includes('고침: “시험 훅” 훅 한 번에 1.9초 → 0.06초') && hmG.includes('“시험 훅” 훅'), `${gat0} | ${fxA} | ${fxB}`);
    // 마지막 검사 뒤 바뀐 것: 규칙 파일을 고치면 홈이 알리고, 되돌리면 사라짐
    const lastS = listReports().pop();
    const wS = lastS ? (readJSON(path.join(REPORTS, lastS.dir, 'plan.json'), {}).watch || []).find((x) => x.kind === 'file' && fs.existsSync(x.path) && x.path.startsWith(homeRP)) : null;
    const rawS = wS ? fs.readFileSync(wS.path) : null;
    if (wS) fs.appendFileSync(wS.path, '\n시험으로 고침\n');
    await js('load().then(() => go("home"))');
    const sinceS = await js('document.querySelector("#h-now").hidden ? "" : document.querySelector("#h-one").textContent');
    if (wS) fs.writeFileSync(wS.path, rawS);
    const backS = await js('window.api.since()');
    ok('E08', '검사 뒤 규칙 파일을 고치면 홈의 할 일이 "다시 검사"가 되며 그 파일 이름을 말하고, 되돌리면 그 파일은 빠짐', !!wS && sinceS.includes(wS.name) && sinceS.includes('다시 검사') && !backS.some((x) => x.t === 'edit' && x.name === wS.name), `${wS && wS.name} | ${sinceS} | ${JSON.stringify(backS)}`);
    // 끝나지 않은 분석: 표시가 남아 있으면 홈이 알리고, 닫으면 표시도 사라짐. 분석이 끝난 뒤에는 표시가 없음
    const left0 = fs.existsSync(RUNNING);
    writeJSON(RUNNING, { kind: 'review', at: '2026-12-01T06:00:00Z' }); readStopped();
    await js('load().then(() => go("home"))');
    const st10 = await js('document.querySelector("#h-stop").hidden ? "" : document.querySelector("#h-stop").textContent');
    await js('document.querySelector("#h-stop-x").click()');
    await wait('document.querySelector("#h-stop").hidden', 5000);
    ok('E10', '앱이 도중에 꺼진 분석을 다음에 열 때 알리고, 닫으면 사라짐. 끝난 분석은 표시를 남기지 않음', !left0 && /내용 분석/.test(st10) && /끝나지 않았습니다/.test(st10) && !fs.existsSync(RUNNING), `${left0} | ${st10}`);
    // 용량: 설정에 나오고, 정리하면 최근 셋만 자세히 남고 지난 검사 수는 그대로
    const n11 = listReports().length;
    ['2020-01-01-00-00-01', '2020-01-01-00-00-02', '2020-01-01-00-00-03'].forEach((d) => { fs.mkdirSync(path.join(REPORTS, d, 'files'), { recursive: true }); writeJSON(path.join(REPORTS, d, 'plan.json'), { now: '2020-01-01T00:00', rows: [] }); fs.writeFileSync(path.join(REPORTS, d, 'files', 'a.html'), 'x'.repeat(3e6)); });
    await js('go("settings")'); await wait('/MB/.test(document.querySelector("#sz-text").textContent)', 5000);
    const sz11 = await js('document.querySelector("#sz-text").textContent');
    await js('document.querySelector("#sz-tidy").click()'); await wait('/정리했습니다/.test(document.querySelector("#sz-msg").textContent)', 8000);
    const full11 = fs.readdirSync(REPORTS).filter((d) => fs.existsSync(path.join(REPORTS, d, 'index.html')) || fs.existsSync(path.join(REPORTS, d, 'files'))).length;
    ok('E11', '설정에 저장 공간이 나오고, 지금 정리를 누르면 최근 셋만 자세히 남으며 지난 검사 수는 그대로', /MB/.test(sz11) && full11 === 3 && listReports().length === n11 + 3 && !!state().plan, `${sz11} | ${full11} | ${n11}→${listReports().length}`);
    // 검사가 끝나면 저절로: 사람이 누르지 않아도 옛 자세한 파일이 빠지고 건수는 남는다
    const old24 = path.join(REPORTS, '2020-01-01-00-00-01'), was24 = listReports().map((x) => x.dir);
    fs.mkdirSync(path.join(old24, 'files'), { recursive: true }); fs.writeFileSync(path.join(old24, 'files', 'a.html'), 'x');
    const r24 = await js('window.api.scan()');
    ok('E25', '검사가 끝나면 지난 검사의 자세한 파일이 저절로 정리되고, 건수와 방금 한 검사는 그대로', r24.ok && !fs.existsSync(path.join(old24, 'files')) && fs.existsSync(path.join(old24, 'plan.json')) && fs.existsSync(path.join(r24.dir, 'index.html')) && listReports().length === was24.length + 1, JSON.stringify([r24, fs.readdirSync(old24)]));
    if (r24.ok && !was24.includes(path.basename(r24.dir))) fs.rmSync(r24.dir, { recursive: true, force: true });   // 뒤 시험은 앞의 검사로 이어 간다
    ['2020-01-01-00-00-01', '2020-01-01-00-00-02', '2020-01-01-00-00-03'].forEach((d) => fs.rmSync(path.join(REPORTS, d), { recursive: true, force: true }));   // 이 시험이 만든 것만
    await js('document.querySelector("#inv-copy").click()'); await wait('/복사했습니다/.test(document.querySelector("#inv-msg").textContent)', 5000);
    const inv12 = await clipboard.readText();
    ok('E12', '동료에게 보낼 설치 안내에 README와 같은 설치 명령이 들어 있음', inv12.includes(require('./package.json').installCommand) && /Apple/.test(inv12), inv12.slice(0, 200));
    // 플러그인 화면: 검사 결과의 것이 모두 나옴. 추이: 잰 것이 있으면 오류 없이 그려짐
    const pE9 = await js(`(() => { go('plugs'); const c = [...document.querySelectorAll('#pl-list .pg h3')].map((e) => e.textContent); const t = document.querySelector('#pl-list').textContent; go('history'); const r = { c, n: (S.plan.plugtable || []).length, bad: /undefined|NaN|null/.test(t + document.querySelector('#tr').textContent), tr: document.querySelector('#tr').hidden }; go('home'); return r; })()`);
    ok('E09', '플러그인 화면에 깔아 둔 것이 모두 나오고, 추이와 함께 빈 값(undefined·NaN)이 보이지 않음', pE9.n > 0 && pE9.c.length === pE9.n && !pE9.bad, JSON.stringify(pE9));
    // 이번 주 한 일: 가짜 저장소에 커밋 하나, 대화는 다른 폴더에서 열고 cd로 들어감
    const cW = calls().length;
    const repoW = path.join(homeRP, 'work-test');
    const logW = path.join(homeRP, '.claude', 'projects', '-work-test', 'w.jsonl');
    const nowW = process.env.CA_UNTIL ? Date.parse(process.env.CA_UNTIL) : Date.now();
    const gitW = (...a) => spawnSync('git', ['-C', repoW, '-c', 'user.name=t', ...a], { env: { ...process.env, GIT_AUTHOR_DATE: new Date(nowW - 60000).toISOString(), GIT_COMMITTER_DATE: new Date(nowW - 60000).toISOString() }, encoding: 'utf8' });
    fs.mkdirSync(repoW, { recursive: true }); fs.mkdirSync(path.dirname(logW), { recursive: true });
    gitW('init', '-q', '-b', 'main'); gitW('config', 'user.email', 'me@example.com'); gitW('commit', '-q', '--allow-empty', '-m', '시험용으로 끝낸 일');
    fs.writeFileSync(logW, [0, 60, 120].map((s) => JSON.stringify({ type: 'assistant', uuid: `w${s}`, sessionId: 'w', timestamp: new Date(nowW - 180000 + s * 1000).toISOString(), cwd: homeRP, message: { role: 'assistant', content: [{ type: 'tool_use', id: `w${s}`, name: 'Bash', input: { command: `cd ${repoW} && ls` } }] } })).join('\n') + '\n');
    const refW = await js('window.api.work()');
    await js('load().then(() => go("work"))');
    const txtW = await js('[document.querySelector("#wk-list").textContent, document.querySelector("#wk-text").value, document.querySelector("#h-wk").textContent].join("|")');
    ok('E07', '작업 기록: claude를 부르지 않고 저장소에서 끝낸 일을 찾아 화면·보고 글·홈에 보이며, 저장 파일은 나만 읽고 홈 경로가 없음', refW.ok && calls().length === cW && txtW.split('|').length === 3 && txtW.split('|').slice(0, 2).every((x) => x.includes('시험용으로 끝낸 일')) && /끝낸 일 1건/.test(txtW) && (fs.statSync(WK_VIEW).mode & 0o777) === 0o600 && !fs.readFileSync(WK_VIEW, 'utf8').includes(homeRP), `${txtW} ${JSON.stringify(refW).slice(0, 300)}`);
    fs.rmSync(repoW, { recursive: true, force: true }); fs.rmSync(path.dirname(logW), { recursive: true, force: true });
    ok('E14', '규칙 줄도 보낼 글에 보이고 "규칙은 빼고 보내기"를 켜면 빠지며, 동의해 보낸 뒤 비슷한 규칙의 자리와 바꿀 말이 나오고 "이 규칙이 아님"으로 뗌', sentR.includes('견줄 규칙') && noR && sentE === sentR && /CLAUDE\.md \d+번째 줄/.test(likeE) && /골라 두지 않음\|Claude Code로 바꾸기/.test(likeE) && unE, likeE);
    ok('E04', '사람이 규칙을 CLAUDE.md에 넣으면 다음에 모을 때 알아보고, claude는 더 부르지 않음', !!(((rf2.view || {}).groups || [])[0] || {}).added && c04 === cE + 1, JSON.stringify(((rf2.view || {}).groups || [])[0] || rf2).slice(0, 300));
    await js('document.querySelector(".side a[data-s=home]").click()');
    const priv = await js('document.querySelector("#h-privacy").textContent');
    ok('D25', '홈 안내: 밖으로 보내지 않음, 인터넷은 업데이트·의견 보내기와 동의한 내용 분석·실측 때만(앞뒤가 어긋나지 않음)', priv.includes('밖으로 보내지 않습니다') && priv.includes('동의할 때') && !priv.includes('누를 때만 인터넷을 씁니다'), priv);
    await js('document.querySelector(".side a[data-s=home]").click()');
    // 실측이 실패하면 맨 위 안내도 "실측은 실패했습니다"와 할 일(실측 대상이 있는 가짜 홈으로)
    const keepHome = process.env.CA_ENGINE_HOME;
    process.env.CA_ENGINE_HOME = process.env.CA_TEST_MEASURE_HOME;
    fs.writeFileSync(process.env.FAKE_CLAUDE_FAIL, '1');
    await js('document.querySelector(".side a[data-s=home]").click()');
    await js('document.querySelector("#dg-no").click(); document.querySelector("#dg-plan-t").textContent = ""');
    await js('document.querySelector("#dg-m-plan").click()');
    const mplan = await wait('!document.querySelector("#dg-plan").hidden && document.querySelector("#dg-plan-t").textContent.includes("실측 계획") && !document.querySelector("#dg-yes").disabled', 60000);
    const c40 = calls().length;
    await js('document.querySelector("#dg-yes").click()');
    await wait('document.querySelector("#dg-msg").textContent.includes("실패했습니다") || document.querySelector("#dg-msg").textContent.includes("만들었습니다") || document.querySelector("#dg-msg").textContent.includes("못했습니다")', 120000);
    const m40 = await js('document.querySelector("#dg-msg").textContent');
    fs.unlinkSync(process.env.FAKE_CLAUDE_FAIL);
    process.env.CA_ENGINE_HOME = keepHome;
    ok('D40', '동의한 실측이 실패하면(claude 실패) 화면 맨 위에 "실측은 실패했습니다"·까닭·할 일(로그인 확인)', mplan && calls().length > c40 && m40.includes('실측은 실패했습니다') && m40.includes('로그인이 필요합니다') && m40.includes('로그인돼 있는지'), `계획 ${mplan} claude ${c40}→${calls().length} | ${m40.slice(0, 160)}`);
    await js('go("check"); document.querySelector("#c-more").open = true');
    const wrap = await js('({ wb: getComputedStyle(document.body).wordBreak, ws: getComputedStyle(document.querySelector("#dg-m-plan")).whiteSpace, h: document.querySelector("#dg-m-plan").getBoundingClientRect().height, lh: parseFloat(getComputedStyle(document.querySelector("#dg-m-plan")).lineHeight) || 21 })');
    ok('D14', '앱 글도 한글은 띄어쓰기에서만 줄을 넘기고(keep-all), 단추 글자는 한 줄', wrap.wb === 'keep-all' && wrap.ws === 'nowrap' && wrap.h > 0 && wrap.h < wrap.lh * 2 + 4, JSON.stringify(wrap));
  } catch (e) {
    ok('A99', '시험 중 오류 없음', false, e && e.stack);
  }
  await clipboard.writeText(keepClip);
  fs.writeFileSync(outFile, JSON.stringify(steps, null, 1));
  if (process.env.CA_QUIT_TEST) {  // 앱을 끌 때 돌던 진단(claude -p)까지 끄는지: 느린 내용 분석을 걸고 앱을 끈다(확인은 app_e2e.py가 앱이 꺼진 뒤에)
    try {
      fs.writeFileSync(process.env.FAKE_CLAUDE_SLOW, '1');
      const clog2 = process.env.FAKE_CLAUDE_LOG;
      const n0 = fs.existsSync(clog2) ? fs.readFileSync(clog2, 'utf8').split('\n').filter(Boolean).length : 0;
      await js('window.api.diagPlan("review")');
      js('window.api.diagRun("review")');
      const t0 = Date.now();
      let line = '';
      while (!line && Date.now() - t0 < 60000) { await new Promise((r) => setTimeout(r, 200)); line = (fs.existsSync(clog2) ? fs.readFileSync(clog2, 'utf8').split('\n').filter(Boolean) : [])[n0] || ''; }
      fs.writeFileSync(process.env.CA_QUIT_TEST, String(parseInt(line.split(' ')[0], 10) || 0));
    } catch (e) { fs.writeFileSync(process.env.CA_QUIT_TEST, '0'); }
    app.quit();
    return;
  }
  app.exit(steps.every((s) => s.ok) ? 0 : 1);
}

// 화면 찍기(확인용): 숨긴 창으로 실제 검사를 돌리고 홈·결과 화면을 PNG로 남긴다. 사람 화면은 찍지 않는다.
async function shots(dir) {
  try { await shots0(dir); } catch (e) { fs.writeFileSync(path.join(dir, 'error.txt'), String(e && e.stack)); app.exit(1); }
}
async function shots0(dir) {
  const js = (code) => win.webContents.executeJavaScript(code);
  const wait = async (cond, ms = 300000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await js(cond)) return true; await new Promise((r) => setTimeout(r, 500)); } return false; };
  fs.mkdirSync(dir, { recursive: true });
  const snap = async (name) => { win.webContents.invalidate(); await new Promise((r) => setTimeout(r, 1500)); fs.writeFileSync(path.join(dir, name + '.png'), (await win.webContents.capturePage()).toPNG()); };
  await wait('!!document.querySelector("#home.on")', 10000);
  await snap('0-first');
  await js('document.querySelector("#scan-btn").click()');
  await new Promise((r) => setTimeout(r, 2500));
  await snap('2-scan');
  await wait('!!document.querySelector("#home.on") && !document.querySelector("#scan-btn").disabled && document.querySelectorAll("#rows .item").length > 0');
  await js('document.querySelector("#dg-todo button").click()');
  await snap('3-result');
  await js('(() => { const b = document.querySelector("#rows"); b.scrollTop = b.scrollHeight; })()');
  await snap('3b-result-bottom');
  await js('document.querySelector("#ai-btn").click()');
  await wait('!!document.querySelector("#detail .aihelp")', 30000);
  await snap('5-ai');
  await js('document.querySelector(".side a[data-s=home]").click()');
  await snap('1-home');
  await js('go("check")');
  await snap('1c-check');
  await js('document.querySelector("#h-share").click()');
  await new Promise((r) => setTimeout(r, 800));
  await snap('1b-share');
  await js('(document.querySelector("#share-close") || { click() {} }).click()');
  await js('document.querySelector("#ctabs a[data-s=history]").click()');
  await snap('4-history');
  await js('document.querySelector(".side a[data-s=settings]").click()');
  await snap('6-settings');
  await js('document.querySelector("#set-adv").open = true');
  await snap('7-settings-adv');
  await js('go("check"); document.querySelector("#c-more").open = true');
  await snap('8-diag');
  await js('document.querySelector("#dg-make").click()');
  await wait('document.querySelector("#dg-msg").textContent.includes("만들었습니다")', 120000);
  await snap('9-diag-made');
  await js('document.querySelector("#dg-r-plan").click()');
  await wait('!document.querySelector("#dg-plan").hidden', 60000);
  await snap('10-diag-plan');
  app.exit(0);
}

// 앱은 하나만: 둘째가 뜨면 첫째 창을 앞으로 내고 닫는다(두 앱이 같은 진단서 폴더를 지우거나 claude를 함께 돌리지 않게)
const firstInstance = KEEP_CHECK || app.requestSingleInstanceLock();   // 자동 확인은 열어 둔 앱과 따로 잠깐 돌고 끝난다
if (!firstInstance) app.quit();
app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
app.whenReady().then(() => { if (KEEP_CHECK) return void keepCheck().catch(() => app.exit(1)); if (!firstInstance) return; cleanPartialDiags(); readStopped(); createWindow(); dropCache(); });
app.on('window-all-closed', () => app.quit());
app.on('before-quit', () => { quitting = true; });
// 앱을 끄면 돌던 진단(claude -p까지)을 끄고 반쯤 만든 진단서를 지운다(사용량이 계속 들지 않게)
app.on('will-quit', () => {
  shellProcs.forEach((pid) => { try { process.kill(-pid, 'SIGKILL'); } catch { /* 이미 끝남 */ } });  // 묻고 있던 셸도 끈다
  if (child && child.diag) killDiag();
  if (diagDir) { try { fs.rmSync(diagDir, { recursive: true, force: true }); } catch { /* 지우지 못해도 다음 시작 때 지운다 */ } }
});
