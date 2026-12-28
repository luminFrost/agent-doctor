// AI에게 넘긴 지시서의 "처리 결과" 표를 읽어, 그대로 두기로 한 것을 숨김 항목에 더한다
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
const RESULTS = [['그대로 둠', /^그대로\s*(둠|두기)/], ['일부 고침', /^(일부|부분)/], ['고침', /^고침/], ['못함', /^못\s*함/], ['이미 바뀜', /^이미/]];
const wordOf = (r) => (RESULTS.find(([, re]) => re.test(r.result)) || [''])[0];
const isKept = (r) => /^그대로\s*(둠|두기)/.test(r.result);

// 만든 지시서를 적어 둔다: 어느 항목이 들었고, 그때 내용이 어땠는지(지문·크기)
function remember(book, file, rows, made) {
  const items = {};
  rows.forEach((r) => { items[r.id] = { name: r.title, todo: r.where_short, sig: r.sig || [], size: r.size || 0 }; });
  return (Array.isArray(book) ? book : []).concat({ paths: [file], made, items, done: [] }).slice(-KEEP_BOOK);
}
function alsoAt(book, from, to) { (book || []).forEach((b) => { if (b.paths.includes(from) && !b.paths.includes(to)) b.paths.push(to); }); return book; }

// 지난 결정: 번호마다 마지막에 적힌 결과와 이유. 그 항목이 다시 나오면 지시서에 함께 적는다. 이미 적은 것과 같으면 처음 본 날을 지킨다
function past(book, ignore, read, today) {
  const out = { ...(ignore.past || {}) };
  for (const b of Array.isArray(book) ? book : []) {
    const at = String(b.made || today).slice(0, 10);
    for (const p of b.paths || []) {
      const got = parse(read(p));
      for (const id of Object.keys(got)) {
        const result = wordOf(got[id]);
        if (b.items[id] && result && !(out[id] && out[id].at > at)) out[id] = { result, why: got[id].why, at };
      }
    }
  }
  return out;
}

// 표에 "그대로 둠"이 적힌 것을 숨김 항목에 더한다. 한 번 더한 것은 다시 더하지 않는다(사람이 되돌린 것을 또 숨기지 않게)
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
// 엔진이 알려 준 새 번호·지문으로 숨김 항목을 옮긴다(버전이 바뀌어 번호가 달라졌거나, 숨길 때 지문을 적지 않은 것)
function rename(ignore, map) {
  const m = map || {};
  const have = new Set((ignore.items || []).map((x) => x.id));
  const items = (ignore.items || []).map((x) => (m[x.id] ? { ...x, ...m[x.id] } : x)).concat(ignore.ids.filter((x) => m[x] && !have.has(x)).map((x) => ({ ...m[x] })));
  return { ...ignore, ids: [...new Set(ignore.ids.map((x) => (m[x] ? m[x].id : x)))], items: items.filter((x, i) => items.findIndex((y) => y.id === x.id) === i) };
}
module.exports = { rename, past, parse, remember, alsoAt, collect, release };
