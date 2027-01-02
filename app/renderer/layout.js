// 전체 구조: 프로젝트마다 지금 구조와 권하는 구조, 제안마다 담기·그대로·틀림. 판단은 layout.py와 layout_rules.json이 한다
let LY = null;            // layout.py가 준 것
let lySent = null;        // 정리하러 Claude Code를 연 프로젝트와 그때의 제안: 돌아오면 다시 본다
let lyOkRun = false;      // 지금 보이는 계획을 보낼 수 있나
let lyRunning = false;    // 보낸 뒤 답을 기다리는 중
const LY_PICK = { take: '담기', keep: '그대로', wrong: '틀림' };
const LY_FEW = 3;         // 제안마다 보일 줄
const lyOk = (v) => !!v && Array.isArray(v.projects) && !!v.common && !!v.rules;
const lyLive = (p) => p.items.filter((x) => x.sure !== '참고' && x.rule in LY.rules && !['keep', 'wrong'].includes(x.pick));      // 세는 것
const lyAll = () => (LY ? [{ ...LY.common, key: '', name: '전체 공통', dir: '', repo: '', now: [], next: [] }, ...LY.projects] : []);
const lyHot = () => lyAll().filter((p) => lyLive(p).length);
const lyOf = (key) => lyAll().find((p) => p.key === key);
const lyDoc = (p, x) => (p.dir && x.path.startsWith(`${p.dir}/`) ? x.path.slice(p.dir.length + 1) : x.path === p.dir ? '' : tilde(x.path));

function lyTree(rows, next) {
  const mark = { out: '<span class="ly-out">→ 옮기거나 고치기</span>', new: '<span class="tagk good">새로</span>', mod: '<span class="tagk use">고침</span>' };
  return `<div><b>${next ? '권하는 구조' : '지금'}</b><ul class="ly-tree">${rows.map((r) => `<li><code>${esc(r.p)}</code> <span class="muted small">${esc(r.what)}</span> ${mark[r.mark] || ''}</li>`).join('')}</ul></div>`;
}
function lyInside(p) {      // 문서 하나를 어떤 차례로 쓸지. 있는 줄을 네 칸에 나눈 것
  return (p.inside || []).map((d) => `<details><summary>문서 안 구조: ${esc(lyDoc(p, d))}</summary><table class="dct"><thead><tr><th>칸</th><th>지금</th><th>권하는 모습</th></tr></thead><tbody>${d.rows.map((r) => `<tr><td>${esc(r.name)}</td><td>${r.now ? `${esc(r.now)}번째 줄` : '없음'}</td><td>${esc(r.to)}</td></tr>`).join('')}</tbody></table></details>`).join('');
}
// 문서를 읽는 프로그램: 제목이나 글의 꼴을 바꾸면 그 프로그램이 못 읽을 수 있다
const LY_BY = { hook: '훅', test: '시험', code: '도구' };
const lyReads = (paths) => (LY ? LY.projects : []).flatMap((p) => p.readers || []).filter((r) => paths.includes(r.path));
const lyBy = (r) => `${LY_BY[r.kind]} ${r.by}${r.n ? ` ${nf(r.n)}번째 줄` : ''}`;
const lyHeads = (r) => (r.heads.length ? `제목 ${r.heads.map((h) => `“${h}”`).join(', ')}` : '');
function lyReadAsk(paths) {
  const rs = lyReads(paths);
  return rs.length ? `\n\n이 문서를 읽는 프로그램이 있어(앱이 찾은 것만이라 더 있을 수 있어). 고치기 전에 그 코드를 먼저 읽고, 코드가 찾는 제목과 글의 꼴은 그대로 둬. 꼭 바꿔야 하면 코드도 함께 고칠지 나에게 물어봐. 끝나면 그 프로그램이 전처럼 읽는지 확인해 줘.\n${rs.map((r) => `- ${r.path}: ${lyBy(r)}${r.heads.length ? `, 찾는 ${lyHeads(r)}` : ''}`).join('\n')}` : '';
}
function lyReaders(p) {
  const rs = p.readers || [], n = new Set(rs.map((r) => r.path)).size;
  return n ? `<details><summary>프로그램이 읽는 문서 ${nf(n)}개</summary><p class="muted small">제목이나 글의 꼴을 바꾸면 아래 프로그램이 못 읽을 수 있습니다. 코드에서 찾은 것만 보입니다.</p><table class="dct"><thead><tr><th>문서</th><th>읽는 것</th><th>찾는 제목</th></tr></thead><tbody>${rs.map((r) => `<tr><td>${esc(r.doc)}</td><td>${esc(lyBy(r))}</td><td>${esc(r.heads.join(', ') || '찾지 못함')}</td></tr>`).join('')}</tbody></table></details>` : '';
}
const LY_SURE = 10;       // 이만큼 확인해야 비율을 말한다
const lyGroup = (r) => ((LY.groups || []).find((g) => g.id === r.group) || {}).name || '';
function lyRate(r) {      // 맞은 것은 담은 뒤 고쳐진 것, 틀린 것은 틀림을 누른 것
  const n = r.right + r.wrong;
  if (!n) return '고치거나 틀림을 누른 것이 아직 없어 모름';
  return `확인한 ${nf(n)}건 중 ${nf(r.right)}건 맞음${n < LY_SURE ? `. ${nf(LY_SURE)}건이 안 돼 아직 모름` : ` (${Math.round((r.right * 100) / n)}%)`}`;
}
function lyLines(p, x) {      // 근거: 줄마다 어느 문서 몇 번째 줄인지. 파일마다 한 번 여는 단추
  const seen = new Set();
  const line = (l) => {
    const at = l.at || (x.path === p.dir ? '' : x.path), open = at && !seen.has(at);
    seen.add(at);
    return `<div class="small">${l.at || open ? `${esc(lyDoc(p, { path: at }))} ` : ''}${l.n ? `${nf(l.n)}번째 줄 · ` : ''}${esc(l.text)}${open ? ` <button class="lnk" data-lo="${esc(at)}">${/\.md$/i.test(at) ? '문서 열기' : 'Finder에서 보기'}</button>` : ''}</div>`;
  };
  const ends = x.lines.filter((l, i) => l.at && x.lines.findIndex((m) => m.at === l.at) === i);      // 견준 파일마다 한 줄은 접지 않는다
  const few = new Set([...ends, ...x.lines.filter((l) => !ends.includes(l))].slice(0, LY_FEW)), rest = x.lines.filter((l) => !few.has(l));
  return x.lines.filter((l) => few.has(l)).map(line).join('') + (rest.length ? `<details><summary>나머지 ${nf(rest.length)}줄 보기</summary>${rest.map(line).join('')}</details>` : '');
}
function lyState(x) {      // 같은 것이 다시 보일 때: 왜 남아 있고 무엇을 누르면 되는지
  const keep = '그대로 두기로 했으면 아래 <b>그대로</b>를 누르세요. 다시 분석해도 묻지 않습니다.';
  const said = x.pick === 'take' && x.claim ? `Claude Code에서는 고쳤다고 했지만 아직 남아 있습니다. ${keep}`
    : x.pick === 'take' && x.sent ? `Claude Code에 맡겼습니다(${esc(fmtNow(localIso(x.sent)))}). 아직 그대로 남아 있습니다. ${keep}`
      : x.more && !x.pick ? `전에 정한 규칙에 ${nf(x.more)}줄이 더해져 다시 묻습니다.` : '';
  return said && `<p class="ly-st">${said}</p>`;
}
function lyRow(p, x) {
  const r = LY.rules[x.rule], rd = lyReads(x.paths || [x.path]), g = lyGroup(r);
  const warn = rd.slice(0, LY_FEW).map((q) => `<div class="small"><b>주의</b> ${esc(`${lyBy(q)}에서 이 문서를 읽습니다${q.heads.length ? `. ${lyHeads(q)}은 그대로 두세요` : ''}`)}</div>`).join('') + (rd.length > LY_FEW ? `<div class="small">외 ${nf(rd.length - LY_FEW)}곳에서 읽습니다</div>` : '');
  const rows = [['증상', esc(x.note || (x.lines.length ? `${nf(x.lines.length)}줄에서 찾음` : r.name))],
    ['근거', lyLines(p, x) || '가리킬 줄이 없음'],
    r.check && ['원인', x.cause ? esc(x.cause) : '<span class="muted">앱이 확인하지 못함</span>'],
    ['영향', `${esc(x.why || r.why)}${p.dir && p.used ? ` 최근 30일 중 ${nf(p.used)}일 쓴 프로젝트입니다.` : ''}`],
    r.check && ['확신', esc(lyRate(r))],
    ['고침', `${esc(x.to || r.to)}${x.say ? `<div class="small"><b>합친 글</b> ${esc(x.say)}</div>` : ''}${warn}`],
    r.check && ['확인', `담아서 고친 뒤 다음 검사에서 볼 것: ${esc(r.check)}`]].filter(Boolean);
  return `<section class="ly-x" data-k="${esc(x.key)}"><p class="ly-h"><b>${esc(r.name)}</b><span class="tagk ${r.group === 'now' || r.group === 'lose' ? 'bad' : ''}">${esc(x.sure === '참고' ? '참고' : g || x.sure)}</span>${x.back ? '<span class="tagk some">고쳤다가 다시 생김</span>' : x.left ? '<span class="tagk some">글은 바뀌었지만 남아 있음</span>' : ''}</p>${lyState(x)}`
    + `<dl>${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>`
    + `<div class="row ly-pick">${Object.entries(LY_PICK).map(([k, t]) => `<button class="btn g" data-ly="${k}"${x.pick === k ? ' aria-pressed="true"' : ''}>${t}</button>`).join('')}</div></section>`;
}
const LY_TOP = 5;         // 차례에 바로 보일 것
function lyOrder() {
  const xs = (LY.order || []).map(([k, id]) => { const p = lyOf(k); return [p, p && lyLive(p).find((x) => x.key === id)]; }).filter(([, x]) => x);
  if (xs.length < 2) return '';
  const row = ([p, x], i) => `<tr><td class="n">${nf(i + 1)}</td><td>${esc(lyGroup(LY.rules[x.rule]))}</td><td>${esc(p.name)} · ${esc(LY.rules[x.rule].name)}</td><td>${p.dir ? `${nf(p.used || 0)}일` : '전체'}</td><td><button class="lnk" data-lj="${esc(x.key)}">보기</button></td></tr>`;
  const head = '<thead><tr><th>차례</th><th>생기는 일</th><th>찾은 것</th><th>30일 중 쓴 날</th><th></th></tr></thead>', rest = xs.slice(LY_TOP);
  return `<h3>고칠 차례</h3><p class="muted small">생기는 일이 급한 것부터, 같으면 최근에 많이 쓴 프로젝트부터입니다.</p><table class="dct ly-o">${head}<tbody>${xs.slice(0, LY_TOP).map(row).join('')}</tbody></table>${rest.length ? `<details><summary>나머지 ${nf(rest.length)}개 보기</summary><table class="dct ly-o">${head}<tbody>${rest.map((x, i) => row(x, i + LY_TOP)).join('')}</tbody></table></details>` : ''}`;
}
function lyFixed(p) {
  const xs = (p.fixed || []).filter((f) => f.rule in LY.rules);
  return xs.length ? `<details><summary>최근 30일에 고쳐진 것 ${nf(xs.length)}개</summary>${xs.map((f) => `<p class="small"><span class="tagk good">고쳐짐</span> ${esc(LY.rules[f.rule].name)} <span class="muted">${esc([lyDoc(p, f), fmtNow(localIso(f.at))].filter(Boolean).join(' · '))}</span></p>`).join('')}</details>` : '';
}
function lyCard(p) {
  const has = p.items.filter((x) => x.rule in LY.rules), done = has.filter((x) => ['keep', 'wrong'].includes(x.pick));
  const live = lyLive(p), info = has.filter((x) => x.sure === '참고' && !done.includes(x)), took = [...live, ...info].filter((x) => x.pick === 'take');
  const table = (xs) => xs.map((x) => lyRow(p, x)).join('');
  return `<article class="rp ly" data-p="${esc(p.key)}"><h3>${esc(p.name)}${live.length ? `<span class="tagk some">제안 ${nf(live.length)}</span>` : '<span class="tagk good">이대로 좋음</span>'}</h3>`
    + (p.dir ? `<p class="muted small">${esc(tilde(p.dir))} · ${p.talks ? `대화 ${nf(p.talks)}개` : '대화 없음'}${p.dirs.length > 1 ? ` · 폴더 ${nf(p.dirs.length)}개를 한 프로젝트로 봄` : ''}${p.memory ? ` · 메모리 ${nf(p.memory)}개` : ''}</p>`
      : `<p>전역 규칙 ${nf(p.rules)}개(${nf(p.chars)}자) · 전역 skill ${nf(p.skills)}개 · 전역 agent ${nf(p.agents)}개${p.hooks ? ` · 전역 훅 ${nf(p.hooks)}개` : ''}</p>`)
    + (p.next.length ? `<div class="ly-two">${lyTree(p.now)}${lyTree(p.next, true)}</div>` : p.now.length ? `<details><summary>지금 구조 보기</summary>${lyTree(p.now)}</details>` : '')
    + lyInside(p) + lyReaders(p) + (live.length ? table(live) : '') + (info.length ? `<details><summary>참고 ${nf(info.length)}개</summary>${table(info)}</details>` : '')
    + (live.length || took.length ? `<div class="row"><button class="btn" data-lg="tidy"${took.length ? '' : ' disabled'}>Claude Code로 정리</button><span class="muted small">${took.length ? `담은 것 ${nf(took.length)}개만 맡깁니다` : '맡길 것을 먼저 담으세요'}</span></div>` : '')
    + lyFixed(p)
    + (done.length ? `<details><summary>정한 것 ${nf(done.length)}개</summary>${done.map((x) => `<p class="row" data-k="${esc(x.key)}"><span>${esc(LY.rules[x.rule].name)} <span class="muted small">${LY_PICK[x.pick]}${x.said ? ` · Claude Code에서 정함: ${esc(x.said)}` : ''}</span></span><button class="btn g" data-ly="none">되돌리기</button></p>`).join('')}</details>` : '')
    + '</article>';
}
function renderLayout() {
  const hot = lyHot(), n = hot.reduce((a, p) => a + lyLive(p).length, 0), ps = LY ? LY.projects : [], bad = hot.filter((p) => p.key).length;
  $('#ly-top').innerHTML = !LY ? '<div class="note">아직 본 것이 없습니다. 홈에서 <b>지금 검사</b>를 누르세요.</div>'
    : `<p><b>${!n ? `프로젝트 ${nf(ps.length)}개의 구조는 이대로 좋습니다` : bad ? `프로젝트 ${nf(ps.length)}개 가운데 ${nf(bad)}개에 제안이 있습니다` : '전체 공통에 제안이 있습니다'}</b>${n ? ` · 제안 ${nf(n)}가지` : ''}</p><p class="muted small">지금 검사는 이 PC 안에서만 보고 사용량이 들지 않습니다.</p>${(LY.unseen || []).length ? `<p class="muted small">대화 기록이 없어 보지 않은 프로젝트 ${nf(LY.unseen.length)}개: ${esc(LY.unseen.join(', '))}</p>` : ''}${lyOrder()}`;
  const ai = LY && LY.ai;
  $('#ly-plan').hidden = !ai || ai.lines < 2;
  $('#ly-plan').textContent = ai && ai.at ? '다시 분석하기' : '규칙 뜻 분석';
  $('#ly-ai').textContent = !ai || ai.lines < 2 ? '' : !ai.at ? `말은 다르지만 뜻이 같은 규칙과 서로 부딪히는 규칙을 Claude가 찾습니다. 규칙 ${nf(ai.lines)}줄. 보내기 전에 전송 내용을 먼저 보여 드립니다`
    : `규칙 뜻 분석: ${fmtNow(localIso(ai.at))}. ${ai.new ? `아직 보지 않은 규칙이 ${nf(ai.new)}줄 있습니다` : `규칙 ${nf(ai.lines)}줄을 모두 봤습니다`}`;
  const busy = (p) => !p.key || p.items.length || (p.fixed || []).length, calm = ps.filter((p) => !busy(p));
  const turn = (p) => { const i = (LY.order || []).findIndex(([k]) => k === p.key); return i < 0 ? 1e6 : i; };
  $('#ly-list').innerHTML = lyAll().filter(busy).sort((a, b) => turn(a) - turn(b)).map(lyCard).join('') + (calm.length ? `<details class="krest"><summary>제안이 없는 프로젝트 ${nf(calm.length)}개</summary>${calm.map(lyCard).join('')}</details>` : '');
}

function lyAsk(p, xs) {
  const has = (id) => xs.some((x) => x.rule === id), mixed = (p.inside || []).filter((d) => xs.some((x) => x.path === d.path));
  const list = xs.map((x) => {
    const r = LY.rules[x.rule], ns = x.lines.filter((l) => l.n).map((l) => l.n);
    const gone = x.rule === 'missing-ref' || x.sure === '확실' || x.rule.startsWith('repeat-') ? ` (${[...new Set(x.lines.map((l) => l.text))].join(', ')})` : '';
    return `- ${r.name} (열쇠 ${x.key}): ${x.lines.some((l) => l.at) ? '' : (x.paths || [x.path]).join(', ')}${x.lines.some((l) => l.at) ? x.lines.map((l) => `\n  · ${l.at} ${l.n}번째 줄: ${l.text}`).join('') : `${ns.length ? ` ${ns.join(', ')}번째 줄` : ''}${gone}`}\n  제안: ${x.to || r.to}${x.to ? ` (${x.why})` : ''}${x.go && x.go.p !== lyDoc(p, x) ? ` → ${x.go.p}` : ''}${x.say ? `\n  합친 글: ${x.say}` : ''}${x.note ? `\n  앱이 본 것: ${x.note}` : ''}${x.cause ? `\n  앱이 확인한 원인: ${x.cause}` : ''}${r.check ? `\n  고친 뒤 볼 것: ${r.check}` : ''}`;
  }).join('\n');
  return `${p.dir || '전역 설정(~/.claude)'}의 문서 구조를 정리하려고 해. 아래에서 고른 것만 해 줘.\n\n`
    + '1. 먼저 항목마다 원문을 읽고 제안이 맞는지 판정해서 표로 보여 줘(내용, 판정, 원인, 갈 곳). 앱이 틀렸을 수 있어. 아직 고치지 마.\n'
    + '2. 내가 확인하면 그대로 해 줘. 같은 역할의 문서가 이미 있으면 새로 만들지 말고 그 문서에 넣어. 한 줄에 규칙과 지난 일이 섞였으면 규칙은 남겨.\n'
    + '3. 고르지 않은 것은 건드리지 마. 옮긴 문서는 CLAUDE.md에서 한 줄로 가리켜 줘.\n4. 끝나면 옮긴 것과 지운 것을 알려 줘.\n'
    + '5. 항목마다 어떻게 할지 내가 정하고 일이 끝나면, 마지막 답의 맨 끝에 항목마다 한 줄씩 아래 꼴로 적어 줘. 앱이 이 줄을 읽어 그대로 두기로 한 것을 다시 묻지 않아. 내가 정하기 전에는 적지 마. 보기는 첫 항목의 열쇠로 적었으니 항목마다 위에 적힌 제 열쇠로 바꾸고, 굵게 하거나 표로 만들지 마.\n'
    + `[agent-doctor] ${xs[0].key} 고침: 한 일 한 줄\n[agent-doctor] ${xs[0].key} 그대로: 까닭 한 줄\n`
    + (has('repeat-steps') ? '\nskill을 만들 때는 이미 있는 skill과 문서에 같은 차례가 있는지 먼저 봐. 언제 쓰는지, 단계의 차례, 실패하면 어디서 멈추는지만 짧게 적고, 다른 문서에 있는 글은 옮겨 적지 말고 가리켜. 올리기, 병합, 내보내기처럼 되돌리기 어려운 단계는 먼저 묻게 하고, 사람이 부를 때만 돌게 할지 나에게 물어봐.\n' : '')
    + (has('repeat-role') ? '\nagent를 만들 때는 지난 대화 기록에서 그 이름으로 시킨 글을 찾아 공통인 것만 agent에 적고, 부를 때마다 달라지는 것은 부르는 말로 넘겨. 하는 일에 필요한 도구만 줘.\n' : '')
    + (mixed.length ? `\n${mixed.map((d) => lyDoc(p, d)).join(', ')}에 남는 글은 정본 문서, 확인 명령, 지킬 규칙, 자주 틀리는 것 차례로 모아 줘. 있는 글만 옮기고 새 글은 지어내지 마. 넣을 것이 없는 칸은 만들지 마.\n` : '')
    + (has('same-meaning') ? '\n뜻이 같다고 한 것은 AI가 글만 보고 고른 거야. 한쪽에만 있는 조건이 있으면 잃지 말고, 한 프로젝트에만 맞는 규칙이면 그대로 둬. 어디에 남길지는 나에게 물어봐. 전역 규칙으로 옮기면 저장소를 함께 쓰는 사람과 다른 PC에는 보이지 않는다는 것도 알려 줘.\n' : '')
    + (has('rules-clash') ? '\n부딪힌다고 한 것도 AI가 글만 보고 고른 거야. 정말 함께 지킬 수 없는지 먼저 보고, 어느 쪽을 따를지는 정하지 말고 나에게 물어봐.\n' : '')
    + (has('half-read') ? '\n프로그램이 일부만 읽는다고 한 것은 일부러 골라 읽는 것일 수도 있어. 그 코드가 무엇에 쓰는지 먼저 보고, 코드와 글 가운데 어느 쪽을 고칠지 나에게 물어봐. 고친 뒤 그 프로그램을 돌려 빠졌던 기록이 읽히는지 확인해 줘.\n' : '')
    + (has('hook-missing-doc') ? '\n훅이 읽던 문서가 왜 없어졌는지 git에서 먼저 보고, 대신할 문서가 있는지 찾아 줘. 없으면 문서를 지어내지 말고 훅을 고칠지 끌지 나에게 물어봐. 고친 뒤 훅을 한 번 돌려 내용이 나오는지 확인해 줘.\n' : '')
    + (has('lone-copy') ? '\n다른 작업 폴더의 문서는 복사해 오고 두 파일이 같은지 확인해 줘. 원본은 지우지 마.\n' : '')
    + (xs.some((x) => x.gives) ? '\n훅이 이미 넣어 준다고 한 규칙은 어느 훅이 넣는지, 그 프로젝트에도 정말 들어오는지 먼저 확인해 줘. 확인한 곳에서만 사본을 지워. 저장소를 함께 쓰는 사람이나 하위 에이전트에게는 그 훅이 없을 수 있으니, 지우면 규칙이 사라지는 곳이 있는지도 알려 줘.\n' : '')
    + (has('no-guide') ? '\nCLAUDE.md를 새로 만들 때는 정본 문서, 확인 명령, 지킬 규칙, 자주 틀리는 것 네 가지만 짧게 적어. 코드를 보면 알 수 있는 것은 적지 마. 모르는 것은 지어내지 말고 나에게 물어봐.\n' : '')
    + `\n고른 것:\n${list}${lyReadAsk([...new Set(xs.flatMap((x) => x.paths || [x.path]))])}`;
}
async function lyTidy(p) {
  const xs = p.items.filter((x) => x.pick === 'take' && x.rule in LY.rules);
  if (!xs.length) return;
  const docs = [...new Set(xs.flatMap((x) => x.paths || [x.path]))].filter((x) => x !== p.dir);      // 새로 만들기만 하면 남길 사본이 없다
  if (docs.length) { const r = await dcCall('snap', docs); if (!r.ok) { dcSay(kpFail(r)); return; } }      // 같은 저장소의 문서를 함께 남긴다
  await clOpen({ text: lyAsk(p, xs), cwd: p.dir || S.home, went: async () => { lySent = { key: p.key, had: (p.fixed || []).map((f) => f.key + f.at) }; lyBase(); await lyCall('sent', xs.map((x) => x.key)); lyBase(); } });
}
const lyMark = (p) => JSON.stringify(p ? p.items.map((x) => [x.key, x.pick || '', !!x.claim]) : []);
const lyKept = (p) => (p ? p.items.filter((x) => x.pick === 'keep').length : 0);
const lyBase = () => { if (lySent) Object.assign(lySent, { was: lyMark(lyOf(lySent.key)), kept: lyKept(lyOf(lySent.key)) }); };      // 앱에서 바뀐 것은 Claude Code에서 정한 것으로 보지 않는다
async function lyCall(op, arg) {
  lockBtns(true);
  let r;
  try { r = await window.api.layout(op, arg); } catch (e) { r = { ok: false, error: String((e && e.message) || e) }; } finally { lockBtns(false); }
  if (r && r.ok && lyOk(r.view)) { LY = r.view; renderLayout(); renderDocs(); renderHome(); drawNav(); }
  return r || { ok: false };
}
async function lyPick(key, v) {
  const was = (lyAll().flatMap((p) => p.items).find((x) => x.key === key) || {}).pick;
  const to = was === v ? 'none' : v;      // 누른 것을 다시 누르면 풀린다
  const r = await lyCall('pick', [key, to]);
  if (!r.ok) { dcSay(kpFail(r)); return; }
  lyBase();
  let said = '';
  if (to === 'wrong' || was === 'wrong') {
    const f = await window.api.feedbackMark(`layout:${key}`, to === 'wrong' ? 'advice' : null).catch(() => null);
    if (f && f.ok) { fbTake(f.view); await fbLoad(true); }
    if (to === 'wrong') said = f && f.ok ? '틀림으로 표시하고 의견에 담았습니다. 아직 보내지 않았습니다. 의견 보내기에서 보고 보낼 수 있습니다.' : '틀림으로 표시했습니다. 의견에는 담지 못했습니다.';
  }
  dcSay(said || (to === 'keep' ? '그대로 두기로 했습니다. 다시 분석해도 묻지 않고, 글이 바뀌면 다시 묻습니다. “정한 것”에서 되돌릴 수 있습니다.' : ''));
}
const lyFail = (r) => (r.busy ? '검사나 진단이 실행 중입니다. 끝난 뒤 다시 누르세요.' : r.cancelled ? '멈췄습니다. 제안은 바뀌지 않았습니다.' : r.error || '알 수 없는 오류');
async function lyPlan(note) {
  $('#ly-sheet').hidden = true;
  dcSay('보낼 것을 세는 중…');
  const p = await lyCall('plan', { exclude: lyExclude });
  dcSay(p.ok ? '' : lyFail(p));
  if (!p.ok) return;
  lyOkRun = !!p.canRun;
  const why = p.n < 2 ? '견줄 규칙이 없습니다. 프로젝트를 하나 이상 체크하세요.' : !p.claude ? `${p.claude_error} 그래서 지금은 보낼 수 없습니다.` : typeof note === 'string' ? note : p.projects.some((x) => lyExclude.includes(x.name)) ? '체크를 끈 프로젝트는 다음에 열어도 뺀 채로 둡니다. 보내려면 체크를 켜세요.' : '';
  $('#ly-note').hidden = !why;
  $('#ly-note').textContent = why;
  $('#ly-rows').innerHTML = [['보내는 것', `규칙 문서 ${nf(p.files)}개의 규칙 ${nf(p.n)}줄. 설명을 더해 약 ${nf(p.chars)}자입니다. Claude Code를 쓸 때와 같은 길로 Claude(Anthropic)에 갑니다`],
    ['안 보내는 것', '대화, 코드, 메모리, skill과 agent의 글, 파일 경로, 프로젝트 이름(규칙 속에 적은 것은 남습니다). 키·비밀번호·이메일·전화번호처럼 보이는 글자는 가리지만 다 막지는 못하니 아래에서 확인하세요'],
    ['사용량', `${fmtTok(p.est_tokens)}(어림). Claude를 한 번 부릅니다`], ['받는 것', '뜻이 같은 규칙과 부딪히는 규칙의 목록. 파일은 바꾸지 않습니다'],
    ...(p.left ? [['못 보는 규칙', `너무 많아 규칙 ${nf(p.left)}줄은 보내지 않습니다`]] : [])].map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(v)}</td></tr>`).join('');
  $('#ly-projects').innerHTML = p.projects.map((x) => `<li><label><input type="checkbox" data-p="${esc(x.name)}"${lyExclude.includes(x.name) ? '' : ' checked'}> ${esc(x.name)} <span class="muted small">${nf(x.n)}줄</span></label></li>`).join('') + (p.common ? `<li class="muted small">전역 규칙 ${nf(p.common)}줄은 언제나 함께 보냅니다</li>` : '');
  $$('#ly-projects input').forEach((c) => (c.onchange = () => { const here = p.projects.map((x) => x.name); lyExclude = lyExclude.filter((x) => !here.includes(x)).concat($$('#ly-projects input').filter((x) => !x.checked).map((x) => x.dataset.p)); keepSet('lyExclude', lyExclude); lyPlan(); }));
  $('#ly-text').textContent = p.text;
  drawLock();
  $('#ly-sheet').hidden = false;
}
async function lyRun() {
  $('#ly-sheet').hidden = true;
  lyOkRun = false;
  dcSay('Claude가 규칙의 뜻을 견주는 중입니다. 몇 분 걸릴 수 있습니다…');
  lyRunning = true;
  const r = await lyCall('run');
  lyRunning = false; drawLock();
  if (r.planChanged) { await lyPlan('그사이 보낼 글이 바뀌어 보내지 않았습니다. 바뀐 내용을 다시 확인하세요.'); return; }
  const mine = (xs) => xs.filter((x) => ['same-meaning', 'rules-clash'].includes(x.rule)).length;
  const n = r.ok ? mine(lyAll().flatMap(lyLive)) : 0, low = r.ok ? mine(lyAll().flatMap((p) => p.items.filter((x) => x.sure === '참고' && !['keep', 'wrong'].includes(x.pick)))) : 0;
  const past = r.ok ? lyAll().flatMap((p) => p.items).filter((x) => ['same-meaning', 'rules-clash'].includes(x.rule) && ['keep', 'wrong'].includes(x.pick)).length : 0;
  dcSay((!r.ok ? `분석하지 못했습니다: ${lyFail(r)}` : n ? `규칙을 견줬습니다. 볼 것이 ${nf(n)}가지 있습니다. AI가 글만 보고 고른 것이니 맞는지 보고 정하세요.${low ? ` 참고로 볼 것도 ${nf(low)}가지 있습니다.` : ''}` : low ? `규칙을 견줬습니다. 권할 것은 없고 참고로 볼 것이 ${nf(low)}가지 있습니다. 아래에서 참고를 펼치면 보입니다.` : '규칙을 견줬습니다. 새로 정할 것은 없습니다.') + (past ? ` 전에 정한 ${nf(past)}가지는 다시 묻지 않습니다.` : ''));
}
document.querySelector('#ly-plan').onclick = () => lyPlan();
document.querySelector('#ly-yes').onclick = lyRun;
document.querySelector('#ly-no').onclick = () => closePlan();
document.querySelector('#ly-cancel').onclick = () => window.api.diagCancel();
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !document.querySelector('#ly-sheet').hidden) closePlan(); });
document.querySelector('#ly-list').addEventListener('click', async (e) => {
  const o = e.target.closest('[data-lo]');
  if (o) { if (/\.md$/i.test(o.dataset.lo)) { const x = await window.api.openPath(o.dataset.lo); if (!x.ok) dcSay(`문서를 열지 못했습니다: ${x.error || ''}`); } else if (!await window.api.showInFolder(o.dataset.lo)) dcSay('파일을 찾지 못했습니다.'); return; }      // 코드는 열면 실행될 수 있어 자리만 보인다
  const b = e.target.closest('[data-ly], [data-lg]');
  if (!b || locked) return;
  if (b.dataset.lg) await lyTidy(lyOf(b.closest('.ly').dataset.p));
  else await lyPick(b.closest('[data-k]').dataset.k, b.dataset.ly);
});
document.querySelector('#ly-top').addEventListener('click', (e) => {
  const b = e.target.closest('[data-lj]'), at = b && document.querySelector(`#ly-list .ly-x[data-k="${CSS.escape(b.dataset.lj)}"]`);
  if (at) { at.scrollIntoView({ block: 'center' }); at.querySelector('button').focus({ preventScroll: true }); }
});
window.addEventListener('focus', async () => {      // Claude Code에서 돌아오면 다시 본다(파일을 읽기만 함)
  if (!lySent || locked) return;
  const go2 = lySent;
  if (!(await lyCall('refresh')).ok || lyMark(lyOf(go2.key)) === go2.was) return;
  lySent = null;
  await dcCall('refresh');
  const left = lyOf(go2.key), n = left ? lyLive(left).length : 0, lost = dcGoneN(), kept = lyKept(left) - (go2.kept || 0), done = left ? (left.fixed || []).filter((f) => !go2.had.includes(f.key + f.at)).length : 0;
  dcSay(`${left ? left.name : '그 프로젝트'}의 구조를 다시 봤습니다. ${done ? `${nf(done)}가지가 고쳐진 것을 확인했습니다. ` : ''}${kept > 0 ? `${nf(kept)}가지는 그대로 두기로 해서 다시 묻지 않습니다. ` : ''}${n ? `남은 제안이 ${nf(n)}가지 있습니다.` : '남은 제안이 없습니다.'}${lost ? ` 뜻을 확인할 글이 ${nf(lost)}줄 있습니다.` : ''}`);
});
function lyTask() {      // 홈의 추천 작업에 넣을 것 하나
  const p = lyHot().find((x) => x.key);      // 엔진이 차례대로 준다
  if (!p) return null;
  const xs = lyLive(p);
  return { k: `ly|${p.key}|${xs.map((x) => x.key).join()}`, t: `${p.name}의 문서 구조를 정리할까요?`, why: `${LY.rules[xs[0].rule].name}${xs.length > 1 ? ` 외 ${nf(xs.length - 1)}가지` : ''}. 지금 구조와 권하는 구조를 나란히 보고 고릅니다.`, act: ['보러 가기', () => go('docs')], more: [] };
}
