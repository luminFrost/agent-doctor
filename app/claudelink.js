// Claude Code를 말이 채워진 채로 여는 주소를 만든다(claude-cli://). 여는 일은 main.js가 한다.
// 말은 채워지기만 하고 사람이 Enter를 눌러야 시작한다. 폴더와 글이 규칙에 맞지 않으면 주소를 만들지 않는다.
const fs = require('fs');
const path = require('path');
const SCHEME = 'claude-cli://';
// 채울 수 있는 길이. 공식 문서는 5,000자라고 하지만 터미널로 넘어가다 잘린다(2026-12-27, 한글 섞인 658바이트에서 끊김. 글을 base64로 바꾼 명령 한 줄이
// macOS 터미널의 한 줄 1,024바이트에 걸린 길이와 맞음: 짐작). 그대로 들어간 것을 본 453바이트 언저리까지만 채우고, 넘으면 복사해서 붙여 넣게 한다
const LINE_MAX = 640;
const fits = (dir, say) => Math.ceil(Buffer.byteLength(say) / 3) * 4 + Buffer.byteLength(dir) * 2 <= LINE_MAX;
const real = (p) => { try { return fs.realpathSync(p); } catch { return ''; } };

// roots: 열어도 되는 폴더(점검 대상 프로젝트). 홈은 그 자체만 되고, 홈 아래 아무 폴더나 되는 것은 아니다
function build({ cwd, text } = {}, home, roots) {
  const say = typeof text === 'string' ? text.trim() : '';
  if (!say) return { ok: false, error: '보낼 말이 없습니다' };
  if (/[\u0000-\u0008\u000b-\u001f\u007f]/.test(say)) return { ok: false, error: '글에 쓸 수 없는 글자가 있습니다' };
  const dir = path.isAbsolute(String(cwd || '')) ? real(cwd) : '';
  let isDir = false;
  try { isDir = !!dir && fs.statSync(dir).isDirectory(); } catch { /* 없는 폴더 */ }
  if (!isDir) return { ok: false, error: '폴더를 찾지 못했습니다' };
  const inside = (r) => !!r && (dir === r || dir.startsWith(r + path.sep));
  if (dir !== real(home) && !(roots || []).map(real).some(inside)) return { ok: false, error: '앱이 검사한 폴더가 아닙니다' };
  const paste = !fits(dir, say);   // 길면 폴더만 정해 열고, 글은 사람이 붙여 넣는다(잘린 채로 보내지 않게)
  return { ok: true, paste, url: `${SCHEME}open?cwd=${encodeURIComponent(dir)}${paste ? '' : `&q=${encodeURIComponent(say)}`}` };
}
// 전체 구조와 문서 관리가 사람에게 보인 프로젝트 폴더: 점검 대상에는 같은 저장소의 다른 작업 폴더만 올라 있을 수 있다.
// 홈이나 그 위 폴더는 뺀다(넣으면 홈 아래 아무 폴더나 열린다)
function places(home, layout, docs) {
  const list = (v) => (Array.isArray(v) ? v : []);
  const h = real(home) + path.sep;
  return [...list((layout || {}).projects).flatMap((p) => [p.dir, ...list(p.dirs)]), ...list((docs || {}).docs).map((d) => d.dir)]
    .filter((d) => typeof d === 'string' && path.isAbsolute(d)).map(real).filter((d) => d && d !== path.sep && !h.startsWith(d + path.sep));
}
module.exports = { SCHEME, fits, build, places };
