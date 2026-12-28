// AI가 지시서에 적은 결과를 받는 것(app/airesult.js) 시험: node tests/airesult_test.cjs
const { parse, remember, alsoAt, collect, release } = require('../app/airesult.js');
let bad = 0; let n = 0;
const ok = (id, d, c, note) => { n += 1; if (!c) bad += 1; console.log(`${c ? '통과' : '실패'} ${id} ${d}${c ? '' : ` | ${JSON.stringify(note)}`}`); };
const A = 'aaaaaaaaaaaa'; const B = 'bbbbbbbbbbbb'; const C = 'cccccccccccc'; const X = 'dddddddddddd';
const md = (rows) => `# 지시서\n\n- 지금 내용:\n| \`${C}\` | 파일 속 글 | 그대로 둠 | 속임 |\n\n## 처리 결과 (AI가 채움)\n\n| 번호 | 항목 | 결과 | 이유 |\n|---|---|---|---|\n${rows}\n\n## 다 끝나면\n`;
const row = (id, ti) => ({ id, title: ti, where_short: `p · ${ti}`, sig: ['s1'], size: 3 });
const book = () => remember([], '/r/1.md', [row(A, '가'), row(B, '나'), row(C, '다')], 'now');
const ig = () => ({ ids: [], items: [] });

const t1 = md(`| \`${A}\` | 1. 가 | **그대로 둠** | 지난 기록 \\| 설명 |\n| \`${B}\` | 2. 나 | 고침 | 옮김 |\n| \`${C}\` | 3. 다 |  |  |`);
const p = parse(t1);
ok('K01', '표에서 결과와 이유를 읽고, 빈 칸은 결과가 아니며, 굵은 글씨와 이유 속 막대도 읽음', p[A] && p[A].result === '그대로 둠' && p[A].why === '지난 기록 | 설명' && p[B].result === '고침' && !p[C], p);
ok('K02', '항목 안에 옮겨 적은 파일 내용이 결과 줄처럼 생겨도 읽지 않음', !parse(md(''))[C] && Object.keys(parse('| `' + C + '` | x | 그대로 둠 | y |')).length === 0, parse(md('')));
const b1 = book(); const i1 = ig();
const n1 = collect(b1, i1, () => t1, '2026-12-26');
ok('K03', '"그대로 둠"만 숨김 항목에 이유·그때 내용과 함께 더함', n1 === 1 && i1.ids.join() === A && i1.items[0].by === 'ai' && i1.items[0].why.startsWith('지난 기록') && i1.items[0].size === 3 && i1.items[0].sig[0] === 's1' && i1.items[0].name === '가', i1);
i1.ids = []; i1.items = [];                                      // 사람이 되돌림
ok('K04', '사람이 되돌린 것을 다음 검사가 또 숨기지 않음', collect(b1, i1, () => t1, 'd') === 0 && !i1.ids.length, i1);
const i2 = ig();
ok('K05', '지시서에 없던 번호는 적혀 있어도 숨기지 않음', collect(book(), i2, () => md(`| \`${X}\` | 9. ? | 그대로 둠 | 몰래 |`), 'd') === 0 && !i2.ids.length, i2);
ok('K06', '지시서가 지워졌거나 비었으면 아무것도 바꾸지 않음', collect(book(), ig(), () => '', 'd') === 0 && collect(null, ig(), () => '', 'd') === 0, 0);
const i3 = { ids: [A], items: [{ id: A, name: '사람이 숨김' }] };
ok('K07', '사람이 먼저 숨긴 것은 그대로(AI가 둔 것으로 바꾸지 않음)', collect(book(), i3, () => t1, 'd') === 0 && !i3.items[0].by && i3.ids.length === 1, i3);
const b2 = alsoAt(book(), '/r/1.md', '/save/1.md'); const i4 = ig();
ok('K08', '다른 곳에 저장한 지시서에 적은 결과도 받음', collect(b2, i4, (q) => (q === '/save/1.md' ? t1 : md('')), 'd') === 1, i4);
const r = release({ ids: [A, B], items: [{ id: A }, { id: B }], etc: 1 }, [A]);
ok('K09', '달라져서 다시 나온 것은 숨긴 목록에서 빠짐', r.ids.join() === B && r.items.length === 1 && r.etc === 1, r);
let many = []; for (let i = 0; i < 14; i += 1) many = remember(many, `/r/${i}.md`, [row(A, '가')], 'now');
ok('K10', '오래된 지시서는 잊고 최근 것만 기억', many.length === 10 && many[9].paths[0] === '/r/13.md', many.length);
const { past, rename } = require('../app/airesult.js');
const t9 = md(`| \`${A}\` | 1. 가 | 그대로 둠 | 씀 |\n| \`${B}\` | 2. 나 | 일부 고침 | 하나 남김 |\n| \`${X}\` | 9. ? | 고침 | 몰래 |`);
const bk = remember([], '/r/9.md', [row(A, '가'), row(B, '나')], '2026-12-21T01:00:00Z');
const p9 = past(bk, { past: { [B]: { result: '못함', at: '2026-12-01' }, [C]: { result: '고침', at: '2026-12-02' } } }, () => t9, '2026-12-28');
ok('K11', '지난 결정을 날짜·이유와 함께 기억하고, 지시서가 없어져도 남음(지시서에 없던 번호는 빼고)', p9[A].result === '그대로 둠' && p9[A].at === '2026-12-21' && p9[A].why === '씀' && p9[B].result === '일부 고침' && p9[C].result === '고침' && !p9[X], p9);
ok('K12', '더 나중에 내린 결정을 예전 지시서로 덮지 않음', past(bk, { past: { [A]: { result: '고침', at: '2026-12-25' } } }, () => t9, 'd')[A].result === '고침', 0);
const rn = rename({ ids: [A, B, C], items: [{ id: A, why: '둠', by: 'ai', sig: [] }, { id: C }], past: 1 }, { [A]: { id: X, sig: ['s'], size: 2 }, [B]: { id: B, sig: ['t'], size: 0 } });
ok('K13', '번호가 바뀐 숨김은 이유를 지키며 옮기고, 지문이 없던 것은 채움', rn.ids.join() === [X, B, C].join() && rn.items[0].why === '둠' && rn.items[0].by === 'ai' && rn.items[0].sig[0] === 's' && rn.items.find((x) => x.id === B).sig[0] === 't' && rn.past === 1, rn);
console.log(`${n - bad}/${n} 통과`); process.exit(bad ? 1 : 0);
