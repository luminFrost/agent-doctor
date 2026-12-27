// Claude Code를 말이 채워진 채로 여는 주소를 만든다(claude-cli://). 여는 일은 main.js가 한다.
// 말은 채워지기만 하고 사람이 Enter를 눌러야 시작한다. 폴더와 글이 규칙에 맞지 않으면 주소를 만들지 않는다.
const fs = require('fs');
const path = require('path');
const SCHEME = 'claude-cli://';
const TEXT_MAX = 5000;   // Claude Code가 받는 글자 수(공식 문서)
const real = (p) => { try { return fs.realpathSync(p); } catch { return ''; } };

// roots: 열어도 되는 폴더(점검 대상 프로젝트). 홈은 그 자체만 되고, 홈 아래 아무 폴더나 되는 것은 아니다
function build({ cwd, text } = {}, home, roots) {
  const say = typeof text === 'string' ? text.trim() : '';
  if (!say) return { ok: false, error: '보낼 말이 없습니다' };
  if (say.length > TEXT_MAX) return { ok: false, error: '글이 길어 바로 열 수 없습니다. 복사해서 붙여 넣으세요' };
  if (/[\u0000-\u0008\u000b-\u001f\u007f]/.test(say)) return { ok: false, error: '글에 쓸 수 없는 글자가 있습니다. 복사해서 붙여 넣으세요' };
  const dir = path.isAbsolute(String(cwd || '')) ? real(cwd) : '';
  let isDir = false;
  try { isDir = !!dir && fs.statSync(dir).isDirectory(); } catch { /* 없는 폴더 */ }
  if (!isDir) return { ok: false, error: '폴더를 찾지 못했습니다. 복사해서 붙여 넣으세요' };
  const inside = (r) => !!r && (dir === r || dir.startsWith(r + path.sep));
  if (dir !== real(home) && !(roots || []).map(real).some(inside)) return { ok: false, error: '점검 대상이 아닌 폴더입니다. 복사해서 붙여 넣으세요' };
  return { ok: true, url: `${SCHEME}open?cwd=${encodeURIComponent(dir)}&q=${encodeURIComponent(say)}` };
}
module.exports = { SCHEME, TEXT_MAX, build };
