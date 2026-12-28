// 주간 보고 글: 일마다 넣고 빼기, 사람이 고친 글 지키기. PC에 닿지 않는 순수 계산만 둔다(화면 app.js와 시험이 함께 쓴다).
(function (root) {
  const ETC = '기타 작업';
  const REL = '- 내보낸 버전: ';
  // 커밋 제목의 개발자용 표시("fix:")를 빼고, 앞에 붙은 버전은 뒤로 보낸다. 남는 말이 없으면 그대로 둔다
  const KIND = /^(?:feat|fix|docs|chore|refactor|test|style|perf|build|ci|revert)(?:\([^)]*\))?!?:\s+/i;
  const VER = /^v?(\d+(?:\.\d+)+)\s*[—–:-]\s+(?=\S)/;
  function plain(t) {
    const s = t.replace(KIND, '').replace(/(?:\s*\(#\d+\))+$/, '');
    const v = VER.exec(s);
    return v ? `${s.slice(v[0].length)} (${v[1]})` : s;
  }
  // 한 주의 일을 글의 차례(먼저 한 것부터)로. id는 다시 모아도 같다
  function items(w) {
    const out = [];
    const seen = {};
    const add = (x) => { const k = x.id; seen[k] = (seen[k] || 0) + 1; out.push(seen[k] > 1 ? { ...x, id: `${k}#${seen[k]}` } : x); };   // 제목이 같은 일이 둘이어도 따로 센다
    for (const p of w.projects) {
      p.done.slice().reverse().forEach((x) => add({ id: `${p.key}|${x.n || x.t}`, key: p.key, sec: p.name, line: `- ${plain(x.t)}`, was: `- ${x.t}${x.n ? ` (#${x.n})` : ''}`, n: x.n || null, day: x.day }));
      p.rel.slice().reverse().forEach((v) => add({ id: `${p.key}|버전|${v}`, key: p.key, sec: p.name, line: `${REL}${v}`, rel: v }));
    }
    w.talks.forEach((x) => add({ id: `talks|${x.t}`, key: 'talks', sec: ETC, line: `- ${x.t}`, act: x.act, opt: true, ask: !!x.ask, repo: x.repo || '' }));   // opt: 끝났는지 모르는 일
    return out;
  }
  const isHead = (l) => /^\[.+\]$/.test(l);
  // 글에 한 줄 더하기: 그 칸이 있으면 칸 끝에, 없으면 글 끝에 새 칸으로. 내보낸 버전은 한 줄에 잇는다
  function put(text, x) {
    const ls = text.split('\n');
    const h = ls.indexOf(`[${x.sec}]`);
    if (h < 0) return `${text.replace(/\s+$/, '')}\n\n[${x.sec}]\n${x.line}`;
    let end = ls.findIndex((l, i) => i > h && isHead(l));
    if (end < 0) end = ls.length;
    let at = end;
    while (at > h + 1 && !ls[at - 1].trim()) at -= 1;
    const r = ls.findIndex((l, i) => i > h && i < at && l.startsWith(REL));
    if (x.rel !== undefined && r > 0) ls[r] += `, ${x.rel}`;
    else ls.splice(x.rel === undefined && r > 0 ? r : at, 0, x.line);
    return ls.join('\n');
  }
  // 글에서 한 줄 빼기: 앱이 쓴 그대로인 줄만. 사람이 고친 줄은 건드리지 않고 false로 알린다
  function cut(text, x) {
    const ls = text.split('\n');
    const h = ls.indexOf(`[${x.sec}]`);
    if (h < 0) return { text, ok: false };
    let end = ls.findIndex((l, i) => i > h && isHead(l));
    if (end < 0) end = ls.length;
    const inside = (l, i) => i > h && i < end;
    if (x.rel !== undefined) {
      const r = ls.findIndex((l, i) => inside(l, i) && l.startsWith(REL) && l.slice(REL.length).split(', ').includes(x.rel));
      if (r < 0) return { text, ok: false };
      const left = ls[r].slice(REL.length).split(', ').filter((v) => v !== x.rel);
      if (left.length) ls[r] = REL + left.join(', '); else { ls.splice(r, 1); end -= 1; }
    } else {
      const r = ls.findIndex((l, i) => inside(l, i) && (l === x.line || l === x.was));
      if (r < 0) return { text, ok: false };
      ls.splice(r, 1); end -= 1;
    }
    if (!ls.slice(h + 1, end).some((l) => l.trim())) ls.splice(h, end - h);   // 빈 칸이 된 제목도 뺀다
    return { text: ls.join('\n').replace(/\s+$/, ''), ok: true };
  }
  const build = (head, xs) => (xs.length ? xs.reduce(put, head) : '');
  // 글에 넣을 것인가. 끝낸 일은 빼지 않았으면, 커밋 없는 작업은 사람이 골랐으면(예전 버전에서 고친 글에 이미 든 것도)
  const on = (st, x) => (x.opt ? st.on.includes(x.id) || (st.seen.includes(x.id) && !st.out.includes(x.id)) : !st.out.includes(x.id));
  root.week = { ETC, items, on, put, cut, build };
}(typeof module !== 'undefined' && module.exports ? module.exports : window));
