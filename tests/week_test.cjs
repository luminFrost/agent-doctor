// 주간 보고 글(app/renderer/week.js) 시험: node tests/week_test.cjs
const { week: W } = require('../app/renderer/week.js');
let bad = 0, n = 0;
const ok = (id, desc, pass, note) => { n += 1; if (!pass) bad += 1; console.log(`${pass ? '통과' : '실패'} ${id} ${desc}${pass ? '' : ' | ' + JSON.stringify(note)}`); };
const w = { projects: [{ key: 'k1', name: 'shop', done: [{ t: '나중', n: 12 }, { t: '같은 말' }, { t: '같은 말' }, { t: '먼저' }], rel: ['v2', 'v1'] }, { key: 'k2', name: 'api', done: [{ t: '하나' }], rel: [] }], talks: [{ t: '기획서' }] };
const xs = W.items(w), by = (t) => xs.find((x) => x.line.includes(t));
const all = W.build('머리', xs);
ok('W01', '먼저 한 것부터, 버전은 한 줄, 대화는 맨 뒤', all === '머리\n\n[shop]\n- 먼저\n- 같은 말\n- 같은 말\n- 나중\n- 내보낸 버전: v1, v2\n\n[api]\n- 하나\n\n[기타 작업]\n- 기획서', all);
ok('W02', '제목이 같은 일도 따로 셈', new Set(xs.map((x) => x.id)).size === xs.length, xs.map((x) => x.id));
ok('W03', '고른 것이 없으면 빈 글', W.build('머리', []) === '', 0);
const mine = all.replace('- 먼저', '- 먼저(내가 고침)').replace('머리', '내 머리');
const c1 = W.cut(mine, by('나중'));
ok('W04', '하나를 빼도 고친 줄은 그대로', c1.ok && c1.text === mine.replace('- 나중\n', ''), c1);
const c2 = W.cut(mine, by('먼저'));
ok('W05', '고친 줄은 지우지 않고 못 지웠다고 알림', !c2.ok && c2.text === mine, c2);
ok('W06', '다시 넣으면 그 칸 끝(버전 줄 앞)에', W.put(c1.text, by('나중')) === mine, W.put(c1.text, by('나중')));
const c3 = W.cut(mine, by('v1')), c4 = W.cut(c3.text, by('v2'));
ok('W07', '버전은 하나씩 빠지고 다 빠지면 줄이 없어짐', /버전: v2/.test(c3.text) && !/v1/.test(c3.text) && !/내보낸/.test(c4.text), [c3, c4]);
const c5 = W.cut(mine, by('하나'));
ok('W08', '칸이 비면 제목도 빠지고, 다시 넣으면 칸이 생김', !/api/.test(c5.text) && /\n\n\[api\]\n- 하나$/.test(W.put(c5.text, by('하나'))), c5);
ok('W09', '다른 칸의 같은 줄은 건드리지 않음', W.cut('[a]\n- 하나\n\n[api]\n- 하나', by('하나')).text === '[a]\n- 하나', 0);
// 커밋 없는 작업은 끝났는지 모르므로 사람이 고른 것만
const tk = by('기획서'), off = { on: [], out: [], seen: [], text: null }, dn = by('먼저');
ok('W10', '끝낸 일은 처음부터 글에, 커밋 없는 작업은 고르기 전에는 글에 없음', tk.opt === true && !W.on(off, tk) && W.on(off, dn) && !W.on({ ...off, out: [dn.id] }, dn), xs);
ok('W11', '고르면 들어가고, 고르지 않으면 고친 글이 있어도 들어가지 않음', W.on({ ...off, on: [tk.id] }, tk) && !W.on({ ...off, text: 'x', seen: [dn.id] }, tk), 0);
ok('W12', '예전 버전에서 고친 글에 들어 있던 것은 그대로 고른 것으로', W.on({ ...off, text: 'x', seen: [tk.id] }, tk) && !W.on({ ...off, text: 'x', seen: [tk.id], out: [tk.id] }, tk), 0);
// 개발자용 표시는 빼고 버전은 뒤로(0.19.2)
const raw = ['fix: 0.18.3 — 없으면 없다고', 'docs(readme): 처음 화면 정리', '0.19.0 — 지켜지는지 세기', 'feat!: 새로 만듦', '설정: 기본값 바꿈', 'fix:', 'v2.1 - 빠르게', '0.19.0 — 세고, 막기 (#33)', '표 (#1) 고침 (#7) (#8)'];
const dv = W.items({ projects: [{ key: 'k', name: 'p', done: raw.map((t, i) => ({ t, n: i ? null : 5 })), rel: [] }], talks: [{ t: 'fix: 이 말은 내가 친 말' }] });
const ln = dv.map((x) => x.line).reverse();
ok('W13', '"fix:"·"(#번호)" 같은 표시는 빼고 버전은 뒤로. 사람이 쓴 "설정:"과 표시뿐인 제목, 친 말은 그대로', ln.join('|') === ['- fix: 이 말은 내가 친 말', '- 없으면 없다고 (0.18.3)', '- 처음 화면 정리', '- 지켜지는지 세기 (0.19.0)', '- 새로 만듦', '- 설정: 기본값 바꿈', '- fix:', '- 빠르게 (2.1)', '- 세고, 막기 (0.19.0)', '- 표 (#1) 고침'].join('|'), ln);
ok('W14', '일의 이름표는 전과 같아 예전에 고른 것이 이어짐. 번호는 따로 남김', dv.some((x) => x.id === 'k|5' && x.n === 5) && dv.some((x) => x.id === 'k|docs(readme): 처음 화면 정리'), dv);
const o14 = dv.find((x) => x.n === 5), c14 = W.cut('머리\n\n[p]\n- fix: 0.18.3 — 없으면 없다고 (#5)\n- 다른 일', o14);
ok('W15', '예전 버전이 쓴 줄도 체크를 끄면 빠짐', c14.ok && c14.text === '머리\n\n[p]\n- 다른 일', c14);
console.log(`${n - bad}/${n} 통과`);
process.exit(bad ? 1 : 0);
