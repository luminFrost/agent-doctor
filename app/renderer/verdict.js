// 앱의 결론을 정하는 곳은 여기 하나: 홈·검사 결과·지난 검사·진단서가 같은 말을 하게 한다(실사용 후기 1회차).
// 화면(app.js)과 main.js(진단서에 넘길 때)가 함께 쓴다. PC에 닿지 않는 순수 계산만 둔다.
(function (root) {
  const todoRows = (p) => ((p && p.rows) || []).filter((r) => r.g <= 2);  // 고칠 곳 = 조치 필요 + 확인 권장(참고는 빼고)
  const keyOf = (r) => `${r.kind}|${r.k}`;
  const minus = (a, b) => a.filter((x) => !b.includes(x));

  // 읽지 못한 설정 파일: 이름(새 결과) 또는 개수(이름이 없는 옛 결과)
  function unreadOf(plan) {
    if (Array.isArray(plan.unread)) return { n: plan.unread.length, names: plan.unread };
    return { n: (plan.skipped || {})['설정 파일'] || 0, names: [] };
  }

  // level: red(조치 필요) · yel(확인·정리 권장, 읽지 못함) · rev(쓰는 플러그인 검토) · ok · none(기록 없음)
  function verdict(plan, diag, ignoreIds) {
    const rows = plan.rows.filter((r) => !(ignoreIds || []).includes(r.id));
    const red = rows.filter((r) => r.g === 0).length;
    const idle = rows.filter((r) => r.kind === 'plugin').length;                      // 안 쓰는 플러그인: 진단서가 있으면 진단서가 다룸
    const yellow = rows.filter((r) => (r.g === 1 || r.g === 2) && r.kind !== 'plugin').length;
    const gray = rows.filter((r) => r.g >= 3).length;
    const un = unreadOf(plan);
    const sm = (diag && diag.summary) || null;
    const tidy = sm ? sm.badge === '정리 권장' : idle > 0;
    const todo = [];
    if (red) todo.push({ t: `조치 필요 ${red}건 고치기`, go: 'red' });
    if (un.n) todo.push({ t: un.names.length ? `읽지 못한 설정 파일 고치기: ${un.names.join(', ')}` : `읽지 못한 설정 파일 ${un.n}개 확인하기` });
    ((sm && sm.todo) || []).forEach((t) => todo.push({ t }));
    if (!sm && idle) todo.push({ t: `안 쓰는 플러그인 ${idle}개 보기`, go: 'yellow' });
    if (yellow) todo.push({ t: `확인 권장 ${yellow}건 보기`, go: 'yellow' });
    const out = (level, badge, text) => ({ level, badge, text, todo, red, yellow, gray, unread: un.n });
    if (red) return out('red', `조치가 필요한 곳 ${red}곳`, 'Claude가 그대로 따라 하면 실패하는 곳이 있습니다. 먼저 고치세요.');
    if (un.n) return out('yel', '읽지 못한 설정 파일 있음', '이 파일은 검사하지 못했습니다. 파일을 고친 뒤 다시 검사하세요.');
    if (!plan.ntr) return out('none', '검사할 기록이 없음', '대화 기록을 찾지 못해 판단하지 못했습니다.');
    if (tidy) return out('yel', '정리하면 좋은 것 있음', '안 쓰는데 Claude가 매번 읽는 것이 있습니다. 끄면 그만큼 가벼워집니다.');
    if (yellow) return out('yel', `확인을 권하는 곳 ${yellow}곳`, '당장 실패하는 곳은 없습니다. 시간 날 때 살펴보세요.');
    if (sm && sm.badge === '검토할 것') return out('rev', '급히 고칠 곳 없음', '쓰고 있는 것 중에 켜 둘지 검토할 것이 있습니다. 급하지 않습니다.');
    return out('ok', '고칠 곳이 없습니다', '이대로 쓰시면 됩니다.' + (todo.length ? ' 아래 할 일은 선택입니다.' : '') + (gray ? ` 참고 ${gray}건은 궁금할 때 보세요.` : '')
      + (sm && sm.unknown ? ' 다만 기록에 시작 목록이 없어, 안 쓰는 플러그인이 있는지는 확인하지 못했습니다.' : ''));
  }

  // 지난 검사와 견준 말. 고친 것만 "나아짐"으로 세고, 숨긴 것·검사한 곳이 바뀐 것은 따로 말한다
  function change(prev, now, ignoreIds) {
    if (!prev || !now) return null;
    const ig = ignoreIds || [];
    const a0 = todoRows(prev), b = todoRows(now).filter((r) => !ig.includes(r.id));
    const bIds = b.map((r) => r.id);
    const a = a0.filter((r) => !ig.includes(r.id));
    const hidden = a0.length - a.length;
    const both = Array.isArray(prev.plugins) && Array.isArray(now.plugins);           // 못 읽었거나 옛 결과면 모름
    const off = both ? minus(prev.plugins, now.plugins) : [];
    const on = both ? minus(now.plugins, prev.plugins) : [];
    const gone = a.filter((r) => !bIds.includes(r.id));
    const came = b.filter((r) => !a.some((x) => x.id === r.id));
    const edited = came.filter((r) => gone.some((x) => keyOf(x) === keyOf(r))).length;  // 같은 파일에서 일부만 고침 → 번호가 바뀜
    const fresh = came.length - edited;
    const places = (p) => (p.targets || []).filter((t) => t.included).map((t) => t.name).sort().join('|');
    const parts = [];
    if (off.length) parts.push(`${off.join(', ')} 끔`);
    if (on.length) parts.push(`${on.join(', ')} 켬`);
    if (gone.length || came.length) parts.push(`고칠 곳 ${a.length}건 → ${b.length}건`);
    if (fresh) parts.push(`새로 ${fresh}건`);
    if (edited) parts.push(`일부만 고침 ${edited}건`);
    if (hidden) parts.push(`숨김 ${hidden}건`);
    const moved = parts.length > 0;
    if (moved && places(prev) !== places(now)) parts.push('검사한 곳이 달라 그대로 비교하기 어려움');
    if (moved && prev.version && now.version && prev.version !== now.version) parts.push(`버전이 달라(${prev.version} → ${now.version}) 기준이 바뀌었을 수 있음`);
    return { text: parts.join(' · ') || '변화 없음', better: off.length > 0 || b.length < a.length, off, on, from: prev.now };
  }

  root.PLAN_FORMAT = 1;   // 엔진(agent_doctor.py PLAN_FORMAT)과 같아야 함
  root.verdict = verdict;
  root.change = change;
}(typeof module !== 'undefined' && module.exports ? module.exports : (window.Verdict = {})));
