// Claude Code를 여는 주소(app/claudelink.js) 시험: node tests/claudelink_test.cjs
const fs = require('fs'); const os = require('os'); const path = require('path');
const { build, fits, places } = require('../app/claudelink.js');
const home = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'ad-link-')));
const mk = (p) => { const x = path.join(home, p); fs.mkdirSync(x, { recursive: true }); return x; };
const shop = mk('w/shop & 가게'); const inner = mk('w/shop & 가게/api'); const other = mk('w/shop & 가게2'); const file = path.join(shop, 'a.txt'); fs.writeFileSync(file, 'x');
fs.symlinkSync(other, path.join(shop, 'link'));
let bad = 0; let n = 0; const HOME13 = '/' + 'a'.repeat(12);   // 재었던 홈 경로와 같은 길이
const ok = (id, d, c, note) => { n += 1; if (!c) bad += 1; console.log(`${c ? '통과' : '실패'} ${id} ${d}${c ? '' : ` | ${JSON.stringify(note)}`}`); };
const T = (cwd, text = '해 줘') => build({ cwd, text }, home, [shop]);
const say = '1줄 "따옴표" & q=가짜&cwd=/etc #끝\n2줄 100%';
const a = T(shop, say); const u = a.ok ? new URL(a.url) : null;
ok('L01', '폴더와 말이 글자 그대로 들어가고, 말 속의 &·=·#·줄바꿈이 주소를 바꾸지 못함', u && u.protocol === 'claude-cli:' && u.host === 'open' && u.searchParams.getAll('cwd').length === 1 && u.searchParams.get('cwd') === shop && u.searchParams.get('q') === say && !u.hash, a);
ok('L02', '홈, 점검 대상, 그 안의 폴더는 됨', T(home).ok && T(shop).ok && T(inner).ok, [T(home), T(inner)]);
const no = { '이름이 비슷한 옆 폴더': other, '홈 아래의 다른 폴더': path.join(home, 'w'), '링크로 빠져나간 곳': path.join(shop, 'link'), '..로 빠져나간 곳': `${shop}/../shop & 가게2`, '파일': file, '없는 폴더': path.join(shop, 'none'), '상대 경로': 'w', '빈 값': '', '뿌리': '/' };
const got = Object.entries(no).filter(([, p]) => T(p).ok || !T(p).error).map(([k]) => k);
ok('L03', `열지 않는 폴더: ${Object.keys(no).join(', ')}`, !got.length, got);
ok('L04', '빈 말, 제어 글자가 든 말은 주소를 만들지 않고 까닭을 말함', ['', '  ', null, 'a\u001b[2Jb', 'a\u0000'].every((t) => { const r = T(shop, t); return !r.ok && r.error; }), null);
// 실제로 잘린 글: 한글 섞인 658바이트(홈에서 엶), 그대로 들어간 가장 긴 글: 453바이트
ok('L05', '실제로 잘린 길이(658바이트)는 채우지 않고, 그대로 들어간 길이(453바이트)는 채움. 글자 수가 아니라 바이트로 셈', !fits(HOME13, 'a'.repeat(658)) && fits(HOME13, 'a'.repeat(453)) && !fits(HOME13, '가'.repeat(220)) && fits(HOME13, '가'.repeat(150)) && !fits('/w/' + '긴폴더'.repeat(40), 'a'.repeat(453)), null);
const long = T(shop, '가'.repeat(400)); const lu = long.ok ? new URL(long.url) : null;
ok('L06', '긴 말은 자르지 않고 주소에서 통째로 빼며, 폴더만 정해 열고 붙여 넣어야 한다고 알림', lu && long.paste === true && lu.searchParams.get('cwd') === shop && !lu.searchParams.has('q') && a.paste === false, long);
const views = { layout: { projects: [{ dir: shop, dirs: [inner] }, { dir: home }, { dir: path.dirname(home) }, { dir: '/' }, { dir: 7 }, {}] }, docs: { docs: [{ dir: other }, { dir: null }, {}] } };
const ps = places(home, views.layout, views.docs); const P = (cwd) => build({ cwd, text: '해 줘' }, home, ps).ok;
ok('L07', '전체 구조와 문서 관리가 보인 폴더는 점검 대상에 없어도 됨. 홈이나 그 위가 섞여 있어도 홈 아래 아무 폴더나 열리지는 않음. 본 것이 없거나 깨졌으면 더하지 않음', P(shop) && P(inner) && P(other) && !P(path.join(home, 'w')) && !P('/etc') && !places(home, null, null).length && !places(home, { projects: 1 }, { docs: 'x' }).length, ps);
fs.rmSync(home, { recursive: true });
console.log(`${n - bad}/${n} 통과`); process.exit(bad ? 1 : 0);
