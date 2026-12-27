// 마지막 검사 뒤 바뀐 것: 검사가 끝날 때 파일 지문을 남기고(since.json), 앱을 열 때 견준다. 파일을 읽기만 한다.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const hash = (s) => crypto.createHash('sha256').update(s).digest('hex').slice(0, 16);

// 파일 하나의 지문. 없으면 null, 읽지 못하면 undefined(모름: 바뀌었다고 하지 않는다)
function print(w) {
  let raw;
  try { raw = fs.readFileSync(w.path, 'utf8'); } catch (e) { return e.code === 'ENOENT' || e.code === 'ENOTDIR' ? null : undefined; }
  if (w.kind !== 'hooks') return hash(raw);
  try { return hash(JSON.stringify(JSON.parse(raw).hooks || {})); } catch { return undefined; }   // 설정은 훅만 본다(모델·허용 목록은 저절로 자주 바뀐다)
}
// 프로젝트 설정의 켠·끈 플러그인 지문. 계정 설정은 plugins()가 이름까지 본다
function plug(w, home) {
  if (w.kind !== 'hooks' || w.path === path.join(home, '.claude', 'settings.json')) return undefined;
  try { return hash(JSON.stringify(JSON.parse(fs.readFileSync(w.path, 'utf8')).enabledPlugins || {})); } catch (e) { return e.code === 'ENOENT' ? hash('{}') : undefined; }
}
function plugins(home) {   // 계정에서 켠 플러그인. 설정이 없으면 빈 목록, 깨졌으면 null(모름)
  try {
    const e = JSON.parse(fs.readFileSync(path.join(home, '.claude', 'settings.json'), 'utf8')).enabledPlugins || {};
    return Object.keys(e).filter((k) => e[k]).sort();
  } catch (e) { return e.code === 'ENOENT' ? [] : null; }
}
const snap = (watch, home) => ({ plugins: plugins(home), files: watch.map((w) => ({ path: w.path, name: w.name, kind: w.kind, print: print(w), plug: plug(w, home) })).filter((w) => w.print !== undefined) });
function diff(was, home) {
  const out = [];
  const now = plugins(home);
  if (was.plugins && now) {
    now.filter((x) => !was.plugins.includes(x)).forEach((x) => out.push({ t: 'on', name: x.split('@')[0] }));
    was.plugins.filter((x) => !now.includes(x)).forEach((x) => out.push({ t: 'off', name: x.split('@')[0] }));
  }
  const EMPTY = hash('{}');
  for (const w of was.files) {
    const g = plug(w, home);
    if (w.plug !== undefined && g !== undefined && g !== w.plug) out.push({ t: 'plug', name: w.name });
    const p = print(w);
    if (p === undefined || p === w.print) continue;
    if (w.kind === 'hooks') { if ((p || EMPTY) !== (w.print || EMPTY)) out.push({ t: 'hooks', name: w.name }); } else out.push({ t: w.print === null ? 'new' : p === null ? 'gone' : 'edit', name: w.name });
  }
  return out;
}
module.exports = { snap, diff };
