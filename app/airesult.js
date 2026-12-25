// AI에게 넘긴 지시서의 "처리 결과" 표를 읽어, 그대로 두기로 한 것을 숨긴 항목에 더한다
const KEEP_BOOK = 10;                                              // 기억하는 최근 지시서 수
const plain = (t) => String(t || '').replace(/[*_`]/g, '').trim();

// 표의 줄: | `번호` | 항목 | 결과 | 이유 | → { 번호: { result, why } }. 빈 결과는 뺀다
function parse(text) {
  const out = {};
  const at = String(text || '').lastIndexOf('\n## 처리 결과');       // 항목 안에 옮겨 적은 파일 내용은 읽지 않는다
  if (at < 0) return out;
  for (const l of String(text).slice(at).split('\n')) {
    const m = l.match(/^\|\s*`?([0-9a-f]{12})`?\s*\|(.*)\|\s*$/);
    if (!m) continue;
    const c = m[2].split(/(?<!\\)\|/);
    const result = plain(c[1]);
    if (result) out[m[1]] = { result, why: plain(c.slice(2).join('|')).replace(/\\\|/g, '|').slice(0, 200) };
  }
  return out;
}
const isKept = (r) => /^그대로\s*(둠|두기)/.test(r.result);

// 만든 지시서를 적어 둔다: 어느 항목이 들었고, 그때 내용이 어땠는지(지문·크기)
function remember(book, file, rows, made) {
  const items = {};
  rows.forEach((r) => { items[r.id] = { name: r.title, todo: r.where_short, sig: r.sig || [], size: r.size || 0 }; });
  return (Array.isArray(book) ? book : []).concat({ paths: [file], made, items, done: [] }).slice(-KEEP_BOOK);
}
function alsoAt(book, from, to) { (book || []).forEach((b) => { if (b.paths.includes(from) && !b.paths.includes(to)) b.paths.push(to); }); return book; }

// 표에 "그대로 둠"이 적힌 것을 숨긴 항목에 더한다. 한 번 더한 것은 다시 더하지 않는다(사람이 되돌린 것을 또 숨기지 않게)
function collect(book, ignore, read, today) {
  let added = 0;
  for (const b of Array.isArray(book) ? book : []) {
    for (const p of b.paths || []) {
      const got = parse(read(p));
      for (const id of Object.keys(got)) {
        if (!b.items[id] || b.done.includes(id) || !isKept(got[id])) continue;
        b.done.push(id);
        if (ignore.ids.includes(id)) continue;                      // 사람이 이미 숨긴 것
        ignore.ids.push(id);
        ignore.items = (ignore.items || []).filter((x) => x.id !== id).concat({ id, ...b.items[id], by: 'ai', why: got[id].why, added: today });
        added += 1;
      }
    }
  }
  return added;
}
// 검사가 "그 뒤 달라졌다"고 알려 준 것은 목록에서 뺀다
function release(ignore, back) {
  const go = (id) => (back || []).includes(id);
  return { ...ignore, ids: ignore.ids.filter((x) => !go(x)), items: (ignore.items || []).filter((x) => !go(x.id)) };
}
module.exports = { parse, remember, alsoAt, collect, release };
