// 앱이 쌓아 둔 것: 얼마나 쓰는지 재고, 지난 검사의 자세한 파일을 덜어 낸다(건수·앞뒤 비교에 쓰는 것은 남긴다)
const fs = require('fs');
const path = require('path');
const KEEP_FULL = 3;                                  // 자세한 파일까지 그대로 두는 최근 검사 수
const KEEP_FILES = new Set(['plan.json', 'since.json', 'gather.json']);   // 덜어 낸 검사에도 남기는 것
const STAMP = /^\d{4}(-\d\d){5}$/;

function sizeOf(p) {
  let st;
  try { st = fs.lstatSync(p); } catch { return 0; }   // 링크는 따라가지 않는다
  if (!st.isDirectory()) return st.size;
  let xs = [];
  try { xs = fs.readdirSync(p); } catch { return 0; }
  return xs.reduce((a, x) => a + sizeOf(path.join(p, x)), 0);
}
// 덜어 낼 것: 최근 것을 뺀 검사 폴더 안의, 남길 파일이 아닌 것
// 와, 앱이 꺼져 만들다 만 검사 폴더(앱이 붙이는 시각 이름인데 결과가 없음) 통째로
function extra(reports) {
  let all = [];
  try { all = fs.readdirSync(reports).filter((d) => fs.lstatSync(path.join(reports, d)).isDirectory()).sort(); } catch { return []; }
  const done = (d) => fs.existsSync(path.join(reports, d, 'plan.json'));
  const partial = all.filter((d) => STAMP.test(d) && !done(d)).map((d) => path.join(reports, d));
  const ds = all.filter(done);
  return partial.concat(ds.slice(0, -KEEP_FULL).flatMap((d) => fs.readdirSync(path.join(reports, d)).filter((f) => !KEEP_FILES.has(f)).map((f) => path.join(reports, d, f))));
}
const usage = (reports, diags) => ({ reports: sizeOf(reports), diags: sizeOf(diags), extra: extra(reports).reduce((a, p) => a + sizeOf(p), 0), keep: KEEP_FULL });
function tidy(reports) {
  let failed = 0;
  extra(reports).forEach((p) => { try { fs.rmSync(p, { recursive: true, force: true }); } catch { failed += 1; } });
  return failed;
}
module.exports = { usage, tidy };
