// 앱의 결론을 정하는 곳은 여기 하나: 홈·검사 결과·지난 검사·진단서가 같은 말을 하게 한다(실사용 후기 1회차).
// 화면(app.js)과 main.js(진단서에 넘길 때)가 함께 쓴다. PC에 닿지 않는 순수 계산만 둔다.
(function (root) {
  const todoRows = (p) => ((p && p.rows) || []).filter((r) => r.g <= 2);  // 고칠 곳 = 조치 필요 + 확인 권장(참고는 빼고)
  const dupRows = (p) => ((p && p.rows) || []).filter((r) => r.kind === 'dup' && !r.rec);   // 여러 파일에 똑같이 적힌 내용(지난 기록끼리 겹친 것은 고칠 필요가 낮아 뺌)
  const keyOf = (r) => `${r.kind}|${r.k}`;
  const minus = (a, b) => a.filter((x) => !b.includes(x));

  // 읽지 못한 설정 파일: 이름(새 결과) 또는 개수(이름이 없는 옛 결과)
  function unreadOf(plan) {
    if (Array.isArray(plan.unread)) return { n: plan.unread.length, names: plan.unread, why: plan.unread_why || {} };
    return { n: (plan.skipped || {})['설정 파일'] || 0, names: [], why: {} };
  }

  const two = (n) => String(n).padStart(2, '0');
  const local = (iso) => { const t = new Date(iso); return isNaN(t) ? '' : `${t.getFullYear()}-${two(t.getMonth() + 1)}-${two(t.getDate())}T${two(t.getHours())}:${two(t.getMinutes())}`; };
  // 진단서가 지금 검사보다 오래됐나: 진단서에 적힌 검사 시각이 다르면(그 값이 없는 옛 진단서는 만든 시각이 검사보다 앞서면) 섞어 말하지 않는다
  function stale(plan, diag) {
    if (!plan || !diag) return false;
    if (diag.plan_now) return diag.plan_now !== plan.now;
    return !!diag.at && local(diag.at) < String(plan.now).slice(0, 16);
  }

  // level: red(조치 필요) · yel(확인·정리 권장, 읽지 못함) · rev(쓰는 플러그인 검토) · ok · none(기록 없음)
  function verdict(plan, diag, ignoreIds) {
    const rows = plan.rows.filter((r) => !(ignoreIds || []).includes(r.id));
    const red = rows.filter((r) => r.g === 0).length;
    const idle = rows.filter((r) => r.kind === 'plugin').length;                      // 안 쓰는 플러그인: 진단서가 있으면 진단서가 다룸
    const yellow = rows.filter((r) => r.g === 1 || r.g === 2).length;                  // 화면의 어느 곳에서나 같은 수(플러그인 포함)
    const other = yellow - idle;                                                       // 진단서가 다루지 않는 몫
    const gray = rows.filter((r) => r.g >= 3).length;
    const un = unreadOf(plan);
    const old = stale(plan, diag);
    const sm = (!old && diag && diag.summary) || null;
    const tidy = sm ? sm.badge === '정리 권장' : idle > 0;
    const todo = [];
    if (red) todo.push({ t: `조치 필요 ${red}건 고치기`, go: 'red' });
    if (un.n && !un.names.length) todo.push({ t: `읽지 못한 설정 파일 ${un.n}개 확인하기` });
    un.names.forEach((f) => todo.push({ t: `읽지 못한 설정 파일 고치기: ${f}${un.why[f] ? ` — ${un.why[f]}` : ''}`, open: f }));
    ((sm && sm.todo) || []).forEach((t) => todo.push({ t }));
    if (!sm && idle) todo.push({ t: `안 쓰는 플러그인 ${idle}개 보기`, go: 'yellow' });
    if (old) todo.push({ t: '진단서만 다시 만들기 — 지금 있는 진단서는 이 검사보다 오래됨' });
    if (other > 0) todo.push({ t: `확인 권장 ${yellow}건 보기${idle ? `(안 쓰는 플러그인 ${idle}개 포함)` : ''}`, go: 'yellow' });
    const out = (level, badge, text) => ({ level, badge, text, todo, red, yellow, gray, idle, unread: un.n, stale: old });
    const reds = rows.filter((r) => r.g === 0).sort((x, y) => (y.fails || 0) - (x.fails || 0));   // 많이 실패한 곳부터
    const at0 = reds.length && reds[0].where_short ? ` ${reds[0].where_short}${reds[0].fails ? `(최근 기록에서 ${reds[0].fails}번 실패)` : ''}${reds.length > 1 ? ` 외 ${reds.length - 1}곳` : ''}.` : '';
    if (red) return out('red', `조치가 필요한 곳 ${red}곳`, 'Claude가 그대로 따라 하면 실패하는 곳이 있습니다.' + (at0 ? ` 어디:${at0}` : '') + ' 먼저 고치세요.');
    if (un.n) return out('yel', '읽지 못한 설정 파일 있음', '이 파일은 검사하지 못했습니다. 파일을 고친 뒤 다시 검사하세요.');
    if (!plan.ntr) return out('none', '검사할 기록이 없음', '대화 기록을 찾지 못해 판단하지 못했습니다.');
    if (tidy) return out('yel', '정리하면 좋은 것 있음', '안 쓰는데 Claude가 매번 읽는 것이 있습니다. 끄면 그만큼 가벼워집니다.');
    if (yellow) return out('yel', `확인을 권하는 곳 ${yellow}곳`, '당장 실패하는 곳은 없습니다. 시간 날 때 살펴보세요.');
    if (sm && sm.badge === '검토할 것') return out('rev', '급히 고칠 곳 없음', '쓰고 있는 것 중에 켜 둘지 검토할 것이 있습니다. 급하지 않습니다.');
    if (old) return out('ok', '고칠 곳이 없습니다', '고칠 곳 검사만으로 낸 결론입니다. 켜 둔 플러그인을 정리할지는 진단서를 다시 만들어야 나옵니다.');
    return out('ok', '고칠 곳이 없습니다', '이대로 쓰시면 됩니다.' + (todo.length ? ' 아래 할 일은 선택입니다.' : '') + (gray ? ` 참고 ${gray}건은 궁금할 때 보세요.` : '')
      + (sm && sm.unknown && !(Array.isArray(plan.plugins) && !plan.plugins.length) ? ' 다만 기록에 시작 목록이 없어, 안 쓰는 플러그인이 있는지는 확인하지 못했습니다.' : ''));
  }

  // 지난 검사와 견준 말. 고친 것만 "나아짐"으로 세고, 숨긴 것·검사한 곳이 바뀐 것은 따로 말한다
  function change(prev, now, ignoreIds) {
    if (!prev || !now) return null;
    const seen = ignoreIds || [];
    const ig = seen.concat(now.ignored_ids || []);                                     // 그 검사 때 숨긴 것도: 나중에 되돌려도 고친 것이 되지 않게
    const a0 = todoRows(prev), b = todoRows(now).filter((r) => !seen.includes(r.id));
    const bIds = b.map((r) => r.id);
    const a = a0.filter((r) => !ig.includes(r.id));
    const hidden = a0.length - a.length;
    const both = Array.isArray(prev.plugins) && Array.isArray(now.plugins);           // 못 읽었거나 옛 결과면 모름
    const off = both ? minus(prev.plugins, now.plugins) : [];
    const on = both ? minus(now.plugins, prev.plugins) : [];
    const gone = a.filter((r) => !bIds.includes(r.id));
    const wasHidden = prev.ignored_ids || [];
    const back = b.filter((r) => wasHidden.includes(r.id));                             // 예외에서 되돌린 것: 전부터 있던 문제
    const came = b.filter((r) => !a.some((x) => x.id === r.id) && !back.includes(r));
    const before = a.length + back.length;
    const dups = (p) => dupRows(p).filter((r) => !ig.includes(r.id));
    const dup0 = dups(prev).length;
    const dup1 = dups(now).length;
    const un0 = unreadOf(prev).n;
    const un1 = unreadOf(now).n;
    const edited = came.filter((r) => gone.some((x) => keyOf(x) === keyOf(r))).length;  // 같은 파일에서 일부만 고침 → 번호가 바뀜
    const fresh = came.length - edited;
    const places = (p) => (p.targets || []).filter((t) => t.included).map((t) => t.name).sort().join('|');
    const parts = [];
    if (off.length) parts.push(`${off.join(', ')} 끔`);
    if (on.length) parts.push(`${on.join(', ')} 켬`);
    if (gone.length || came.length) parts.push(`고칠 곳 ${before}건 → ${b.length}건`);
    if (fresh) parts.push(`새로 ${fresh}건${un1 < un0 ? '(이제 읽은 파일에서 나온 것일 수 있음)' : ''}`);
    if (edited) parts.push(`일부만 고침 ${edited}건`);
    if (un0 !== un1) parts.push(`읽지 못한 설정 파일 ${un0}개 → ${un1}개`);
    if (dup0 !== dup1) parts.push(`겹친 줄 ${dup0}묶음 → ${dup1}묶음`);
    if (back.length) parts.push(`예외에서 되돌림 ${back.length}건`);
    if (hidden) parts.push(`숨김 ${hidden}건`);
    const moved = parts.length > 0;
    if (moved && places(prev) !== places(now)) parts.push('검사한 곳이 달라 그대로 비교하기 어려움');
    if (moved && prev.version && now.version && prev.version !== now.version) parts.push(`버전이 달라(${prev.version} → ${now.version}) 기준이 바뀌었을 수 있음`);
    return { text: parts.join(' · ') || '변화 없음', better: off.length > 0 || b.length < before || un1 < un0 || dup1 < dup0, off, on, from: prev.now };
  }

  // 다시 열 때: 자주 볼 도구가 아니므로 언제 열면 되는지 말해 준다(실사용 후기 2회차)
  const RECHECK_DAYS = 30;
  function nextCheck(plan, nowMs) {
    const days = Math.floor((nowMs - new Date(plan.now).getTime()) / 864e5);
    if (days >= RECHECK_DAYS) return { due: true, text: `마지막 검사가 ${days}일 전입니다. 다시 검사해 보세요.` };
    return { due: false, text: '다음에 열 때: 플러그인을 새로 깔았거나, 규칙을 크게 고쳤거나, 한 달쯤 지났을 때면 됩니다.' };
  }
  // 그대로 붙여 넣는 보고용 글: 근거·결론·한 일·효과(끈 것)와 예상(아직 켜 둔 것)·다음 할 일을 나눈다. 파일 이름·경로는 넣지 않는다
  function reportLine(plan, v, change, diag) {
    const sm = (!stale(plan, diag) && diag && diag.summary) || {};
    const eff = sm.eff || [];
    const done = eff.find((x) => x.k === '끈 효과');
    const plan1 = eff.find((x) => x.k === '사용량' && x.src === '실측');            // 잰 값이 없으면 넣지 않는다
    const tag = (e) => `${e.v}${e.src && !String(e.v).includes(`(${e.src})`) ? `(${e.src})` : ''}`;
    const base = diag && diag.sessions && sm.days ? `최근 ${sm.days}일·사람 세션 ${diag.sessions}개` : `대화 기록 ${plan.ntr || 0}개`;
    const next = (v.todo || []).map((x) => (x.open ? '읽지 못한 설정 파일 고치기' : x.t)).filter((x, i, l) => l.indexOf(x) === i);
    return [`Claude Code 점검 ${String(plan.now).slice(0, 10)} (${base} 기준)`,
      `결론: ${v.badge}`,
      change ? `한 일(지난 검사 ${String(change.from || '').slice(0, 10)} 뒤 바뀐 것): ${change.text}` : '',
      done ? `${done.src === '실측' ? '효과' : '예상 효과(이제 막 끔)'}: ${tag(done)}` : '',
      plan1 ? `예상 효과(아직 켜 둠): ${sm.big ? `${sm.big.name} 플러그인을 끄면 ` : ''}${tag(plan1)}` : '',
      `다음 할 일: ${next.length ? next.join(' / ') : '없음'}`].filter(Boolean).join('\n');
  }

  root.PLAN_FORMAT = 1;   // 엔진(agent_doctor.py PLAN_FORMAT)과 같아야 함
  root.verdict = verdict;
  root.change = change;
  root.stale = stale;
  root.nextCheck = nextCheck;
  root.reportLine = reportLine;
}(typeof module !== 'undefined' && module.exports ? module.exports : (window.Verdict = {})));
