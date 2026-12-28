// 앱의 결론을 정하는 곳은 여기 하나: 홈·개선 항목·지난 검사·진단서가 같은 말을 하게 한다(실사용 후기 1회차).
// 화면(app.js)과 main.js(진단서에 넘길 때)가 함께 쓴다. PC에 닿지 않는 순수 계산만 둔다.
(function (root) {
  const todoRows = (p) => ((p && p.rows) || []).filter((r) => r.g <= 2);  // 개선 항목 = 조치 필요 + 확인 권장(참고는 빼고)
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
    if (diag.plan_scan && plan.scan) return diag.plan_scan !== plan.scan;   // 검사 폴더 이름(검사 시각은 분까지라 같은 1분에 두 번이면 구별하지 못함)
    if (diag.plan_now) return diag.plan_now !== plan.now;
    return !!diag.at && local(diag.at) < String(plan.now).slice(0, 16);
  }

  // 지금 숨긴 것의 수: 검사 때 이미 빠진 것(그 뒤 되돌린 것은 빼고) + 검사 뒤에 숨긴 것
  function hiddenOf(plan, ignoreIds) {
    const ig = ignoreIds || [];
    const before = Array.isArray(plan.ignored_ids) ? plan.ignored_ids.filter((x) => ig.includes(x)).length : plan.ignored || 0;
    return before + plan.rows.filter((r) => ig.includes(r.id)).length;
  }
  const man = (n) => (n >= 1e4 ? `약 ${(n / 1e4).toFixed(1)}만 토큰` : `약 ${Math.round(n).toLocaleString('ko-KR')} 토큰`);
  const plugName = (r) => String(r.name || '').replace(/^플러그인 /, '');

  // 골라서 하는 정리: 쓰고 있는 플러그인의 검토와 (선택)이 붙은 것. 할 일로 권하지 않는다
  const optional = (t) => /\(선택\)/.test(t) || / 켜 둘지 검토/.test(t);

  // 홈에 한 줄씩 보일 할 일: 급한 것(많이 실패한 순) → 읽지 못한 설정 파일 → 끌 플러그인 → 그 밖 → 진단서의 선택 할 일
  function tasksOf(rows, un, sm) {
    const big = (sm && sm.big && !sm.big.uses && sm.big) || null;
    const reds = rows.filter((r) => r.g === 0).sort((x, y) => (y.fails || 0) - (x.fails || 0))
      .map((r) => ({ id: r.id, t: String(r.where_short || r.title).replace(' · ', '의 '), why: r.title + (r.fails ? ` · 최근 기록에서 ${r.fails}번 실패` : '') }));
    const unread = un.names.map((f) => ({ open: f, t: `읽지 못한 설정 파일 고치기: ${f}`, why: un.why[f] || '내용이 깨져 이 파일은 검사하지 못했습니다' }));
    if (un.n && !un.names.length) unread.push({ t: `읽지 못한 설정 파일 ${un.n}개`, why: '다시 검사하면 어느 파일인지 나옵니다' });
    const isBig = (r) => !!big && plugName(r) === big.name;
    const plugs = rows.filter((r) => r.kind === 'plugin').sort((x, y) => isBig(y) - isBig(x) || (y.tok || 0) - (x.tok || 0))
      .map((r) => ({ id: r.id, t: `${plugName(r)} 플러그인 끄기`, why: isBig(r) ? `${big.days}일 동안 0번 불렀습니다${big.blocks ? ` · 이 플러그인 것으로 보이는 막힘 ${big.blocks}번` : ''}` : '기록에서 한 번도 쓰지 않았는데 목록이 매번 읽힙니다' }));
    const rest = rows.filter((r) => (r.g === 1 || r.g === 2) && r.kind !== 'plugin').map((r) => ({ id: r.id, t: r.title, why: r.where_short || '' }));
    const names = rows.filter((r) => r.kind === 'plugin').map(plugName);
    const more = ((sm && sm.todo) || []).filter((t) => !(big && t.startsWith(`${big.name} 끄기`) && names.includes(big.name))      // 위 플러그인 줄과 같은 말은 두 번 하지 않는다
      && !(t.startsWith('실리지만') && (sm.idle_names || []).length && sm.idle_names.every((x) => names.includes(x))))
      .map((t) => { const [a, ...b] = t.split(' — '); return { t: a, why: b.join(' — '), dg: /^내 문서/.test(t) ? 'docs' : 'concl' }; });
    return [...reds.slice(0, 2), ...unread, ...reds.slice(2), ...plugs, ...rest, ...more];   // 급한 것이 많아도 읽지 못한 파일은 앞에
  }

  // 켜 두기로 한(숨긴) 플러그인을 끄라고 다시 권하지 않는다
  function without(sm, kept) {
    if (!sm || !kept.length || !sm.todo) return sm;
    const todo = sm.todo.filter((t) => !kept.some((n) => t.startsWith(`${n} 끄기`)) && !(t.startsWith('실리지만') && (sm.idle_names || []).length && sm.idle_names.every((x) => kept.includes(x))));
    if (todo.length === sm.todo.length) return sm;
    const left = todo.filter((t) => !optional(t)).length;
    return { ...sm, todo, badge: sm.badge === '정리 권장' && !left ? '' : sm.badge, big: sm.big && kept.includes(sm.big.name) ? null : sm.big };
  }

  // 개선 항목이 없을 때 보일 "확인한 것". 정말 본 것만 ✓, 못 본 것은 ?와 까닭
  function checksOf(plan, rows, un, sm, old, hidden) {
    const sk = plan.skipped || {};
    const gray = rows.filter((r) => r.g >= 3).length;
    const noDiag = old ? '진단서가 이 검사보다 오래됐습니다. 다시 만들면 나옵니다' : '진단서를 만들지 않았습니다. 만들면 나옵니다';
    const out = [];
    const add = (m, t, why, go) => out.push({ m, t, why: why || '', go: go || '' });
    if (sk['문서']) add('?', '규칙이 가리키는 파일 일부는 확인 못 함', `읽지 못한 문서가 ${sk['문서']}개 있습니다`);
    else add('✓', `${hidden ? '숨긴 것을 빼면, ' : ''}규칙·훅이 가리키는 파일이 모두 있습니다`);
    if (!sm) add('?', '열 때 읽는 양은 확인 못 함', noDiag);
    else if (sm.start === null) add('?', '열 때 읽는 양은 확인 못 함', '대화 기록에 첫 답의 사용량이 없습니다');
    else if (sm.start !== undefined) {
      const w = sm.start_word;
      add(w === '무거움' ? '!' : '✓', `열 때 읽는 양이 ${w === '가벼움' ? '가볍습니다' : w === '보통' ? '보통입니다' : '많은 편입니다'}`, `최근 ${sm.days || 30}일 가운데 값은 ${man(sm.start)}입니다. ${w === '무거움' ? '5만을 넘으면 무거운 편입니다' : '2만 이하면 걱정할 크기가 아닙니다'}`);
    }
    const none = Array.isArray(plan.plugins) && !plan.plugins.length;
    if (none) add('✓', '켜 둔 플러그인이 없습니다');
    else if (!sm) add('?', '안 쓰는 플러그인이 있는지는 확인 못 함', noDiag);
    else if (sm.unknown) add('?', '안 쓰는 플러그인이 있는지는 확인 못 함', '대화 기록에 시작 목록이 없습니다');
    else add('✓', '안 쓰면서 켜 둔 플러그인이 없습니다');
    if (!un.n) add('✓', '설정 파일을 모두 읽었습니다');
    const lost = ['기록 파일', '형식 모를 기록', '기록 줄'].filter((k) => sk[k]).map((k) => `${k} ${sk[k]}개`);
    if (lost.length) add('?', '대화 기록 일부는 확인 못 함', `읽지 못해 뺐습니다: ${lost.join(' · ')}`);
    if (hidden) add('·', `숨김 항목 ${hidden}건은 빼고 봤습니다`);
    if (gray) add('·', `참고 ${gray}건이 있습니다`, '급하지 않습니다. 궁금할 때 보세요', 'gray');
    return out;
  }

  // level: red(조치 필요) · yel(확인·정리 권장, 읽지 못함) · opt(골라서 할 정리만) · rev(쓰는 플러그인 검토) · ok · none(기록 없음)
  function verdict(plan, diag, ignoreIds) {
    const rows = plan.rows.filter((r) => !(ignoreIds || []).includes(r.id));
    const red = rows.filter((r) => r.g === 0).length;
    const idle = rows.filter((r) => r.kind === 'plugin').length;                      // 안 쓰는 플러그인: 진단서가 있으면 진단서가 다룸
    const yellow = rows.filter((r) => r.g === 1 || r.g === 2).length;                  // 화면의 어느 곳에서나 같은 수(플러그인 포함)
    const other = yellow - idle;                                                       // 진단서가 다루지 않는 몫
    const gray = rows.filter((r) => r.g >= 3).length;
    const n = red + yellow;
    const un = unreadOf(plan);
    const old = stale(plan, diag);
    const sm = without((!old && diag && diag.summary) || null, (plan.ignored_plugins || []).filter((x) => (ignoreIds || []).includes(x.id)).map((x) => x.name).concat(plan.rows.filter((r) => r.kind === 'plugin' && (ignoreIds || []).includes(r.id)).map(plugName)));
    const hidden = hiddenOf(plan, ignoreIds);
    const tidy = sm ? sm.badge === '정리 권장' : idle > 0;
    const todo = [];
    if (red) todo.push({ t: `조치 필요 ${red}건 고치기` });
    if (un.n && !un.names.length) todo.push({ t: `읽지 못한 설정 파일 ${un.n}개 확인하기` });
    un.names.forEach((f) => todo.push({ t: `읽지 못한 설정 파일 고치기: ${f}${un.why[f] ? ` — ${un.why[f]}` : ''}`, open: f }));
    ((sm && sm.todo) || []).forEach((t) => todo.push({ t }));
    if (!sm && idle) todo.push({ t: `안 쓰는 플러그인 ${idle}개 보기` });
    if (old) todo.push({ t: '진단서 다시 만들기 — 지금 있는 진단서는 이 검사보다 오래됨' });
    if (other > 0) todo.push({ t: `확인 권장 ${yellow}건 보기${idle ? `(안 쓰는 플러그인 ${idle}개 포함)` : ''}` });
    const tasks = tasksOf(rows, un, sm);
    const checks = checksOf(plan, rows, un, sm, old, hidden);
    const nums = sm && sm.start !== undefined ? { start: sm.start, blocks: sm.blocks, idle: sm.unknown && !idle ? null : idle } : null;   // 예전 진단서에는 없던 값
    const out = (level, badge, text) => ({ level, badge, text, todo, tasks, checks, nums, red, yellow, gray, idle, hidden, unread: un.n, stale: old, partial: !sm });
    const reds = rows.filter((r) => r.g === 0).sort((x, y) => (y.fails || 0) - (x.fails || 0));   // 많이 실패한 곳부터
    const at0 = reds.length && reds[0].where_short ? ` ${reds[0].where_short}${reds[0].fails ? `(최근 기록에서 ${reds[0].fails}번 실패)` : ''}${reds.length > 1 ? ` 외 ${reds.length - 1}곳` : ''}.` : '';
    const also = un.n ? `. 읽지 못한 설정 파일도 ${un.n}개` : '';
    if (red) return out('red', red === n ? `개선 항목 ${n}건, 급합니다${also}` : `개선 항목 ${n}건, 그중 ${red}건은 급합니다${also}`, 'Claude가 그대로 따라 하면 실패하는 곳이 있습니다.' + (at0 ? ` 어디:${at0}` : '') + ' 먼저 고치세요.');
    if (un.n) return out('yel', `읽지 못한 설정 파일 ${un.n}개가 있습니다`, '이 파일은 검사하지 못했습니다. 파일을 고친 뒤 다시 검사하세요.');
    if (!plan.ntr) return out('none', '검사할 대화 기록을 찾지 못했습니다', '기록이 없어 판단하지 못했습니다.');
    if (yellow) return out('yel', `개선 항목 ${n}건, 급하지 않습니다`, tidy ? '안 쓰는데 Claude가 매번 읽는 것이 있습니다. 끄면 그만큼 가벼워집니다.' : '당장 실패하는 곳은 없습니다. 시간 날 때 살펴보세요.');
    if (sm && sm.todo && sm.todo.length && (tidy || sm.badge === '검토할 것') && sm.todo.every(optional)) return out('opt', '고칠 항목이 없습니다. 골라서 할 정리만 있습니다', '급한 것도 확인할 것도 없습니다. 이대로 쓰셔도 됩니다.');
    if (tidy) return out('yel', '정리하면 좋은 것이 있습니다. 급하지 않습니다', '안 쓰는데 Claude가 매번 읽는 것이 있습니다. 끄면 그만큼 가벼워집니다.');
    if (sm && sm.badge === '검토할 것') return out('rev', '급한 것은 없습니다. 검토할 것이 있습니다', '쓰고 있는 것 중에 켜 둘지 검토할 것이 있습니다. 급하지 않습니다.');
    if (!sm) return out('ok', '개선 항목이 없습니다', `설정 검사만으로 낸 결론입니다. 켜 둔 플러그인을 정리할지는 진단서를 ${old ? '다시 ' : ''}만들어야 나옵니다.`);
    const clear = !checks.some((c) => c.m === '?' || c.m === '!');
    return out('ok', !clear ? '개선 항목이 없습니다' : todo.length ? '모두 괜찮습니다. 선택으로 할 일만 있습니다' : '모두 괜찮습니다. 지금 할 일이 없습니다',
      '이대로 쓰시면 됩니다.' + (todo.length ? ' 남은 할 일은 선택입니다.' : '') + (gray ? ` 참고 ${gray}건은 궁금할 때 보세요.` : '')
      + (sm.unknown && !(Array.isArray(plan.plugins) && !plan.plugins.length) ? ' 다만 기록에 시작 목록이 없어, 안 쓰는 플러그인이 있는지는 확인하지 못했습니다.' : ''));
  }

  // 지난 검사와 견준 말. 고친 것만 "나아짐"으로 세고, 숨긴 것·검사한 곳이 바뀐 것은 따로 말한다
  // rules: 이 검사에서 처음 알아본, 규칙으로 넣은 말. fixed는 화면에만 쓰는 이름 목록(글 text에는 건수만 — 공유용에도 들어간다)
  const rulesBetween = (rules, from, to) => (rules || []).filter((r) => { const t = new Date(r.at).getTime(); return t >= new Date(from).getTime() && !(to && t >= new Date(to).getTime()); });
  // 검사마다 [부터, 까지]: 앞 검사가 다 모은 때부터 이 검사가 다 모은 때까지. 모은 때(gathered)를 적지 않은 옛 검사는 다음 검사 전까지
  const windows = (plans) => {
    const ends = plans.map((p, i) => p.gathered || (plans[i + 1] || {}).now || null);
    return plans.map((p, i) => [i ? ends[i - 1] : p.now, ends[i]]);
  };
  // rules 가운데 hook이 있는 것은 고치거나(fix) 설정에서 뺀(off) 훅
  const renamed = (now, id) => ((now.moved_ids || {})[id] || {}).id;
  function change(prev, now, ignoreIds, rules) {
    if (!prev || !now) return null;
    if (prev.ntr === 0 || now.ntr === 0) return null;                                  // 기록을 찾지 못한 검사: 사라진 항목이 고친 것이 아니다
    const seen = ignoreIds || [];
    const ig = seen.concat(now.ignored_ids || []);                                     // 그 검사 때 숨긴 것도: 나중에 되돌려도 고친 것이 되지 않게
    const a0 = todoRows(prev), b = todoRows(now).filter((r) => !seen.includes(r.id));
    const bIds = b.map((r) => r.id);
    const stillThere = new Set((now.rows || []).filter((r) => r.g > 2).map((r) => r.id));
    const eased = a0.filter((r) => stillThere.has(r.id) || (now.rows || []).some((x) => x.g > 2 && x.was_id && x.was_id === r.id)).length;                      // 고친 것이 아니라 급하지 않다고 다시 본 것(기준이 바뀌거나 더는 실패하지 않음)
    const same = now.same_file_ids || [];                                              // 파일은 그대로인데 버전이 바뀌어 사라진 것
    const rule = a0.filter((r) => same.includes(r.id) && !ig.includes(r.id)).length;
    const nowId = (r) => ((now.rows || []).find((x) => x.was_id && x.was_id === r.id) || r).id;            // 0.18까지의 번호 → 지금 번호
    const a = a0.map((r) => ({ ...r, id: nowId(r) })).filter((r) => !ig.includes(r.id) && !ig.includes(renamed(now, r.id)) && !stillThere.has(r.id) && !same.includes(r.id));
    const hidden = a0.filter((r) => ig.includes(r.id) || ig.includes(renamed(now, r.id))).length;
    const both = Array.isArray(prev.plugins) && Array.isArray(now.plugins);           // 못 읽었거나 옛 결과면 모름
    const off = both ? minus(prev.plugins, now.plugins) : [];
    const on = both ? minus(now.plugins, prev.plugins) : [];
    const gone = a.filter((r) => !bIds.includes(r.id));
    const wasHidden = prev.ignored_ids || [];
    const back = b.filter((r) => wasHidden.includes(r.id));                             // 숨김에서 되돌린 것: 전부터 있던 문제
    const came = b.filter((r) => !a.some((x) => x.id === r.id) && !back.includes(r));
    const before = a.length + back.length;
    const dups = (p) => dupRows(p).filter((r) => !ig.includes(r.id) && !same.includes(r.id));
    const dup0 = dups(prev).length;
    const dup1 = dups(now).length;
    const un0 = unreadOf(prev).n;
    const un1 = unreadOf(now).n;
    const was = (r) => a.find((x) => x.id === r.id);
    const each = b.filter((r) => ['missing', 'synced'].includes(r.kind) && was(r) && (was(r).sig || []).length && (r.sig || []).length);
    const part = each.filter((r) => minus(was(r).sig, r.sig).length).length;            // 없는 파일 여럿 가운데 일부만 고침
    const grew = each.filter((r) => minus(r.sig, was(r).sig).length).length;
    const edited = part + came.filter((r) => gone.some((x) => keyOf(x) === keyOf(r))).length;  // 같은 파일에서 일부만 고침 → 번호가 바뀜
    const fresh = came.length - (edited - part);
    const places = (p) => (p.targets || []).filter((t) => t.included).map((t) => t.name).sort().join('|');
    const parts = [];
    const learned = (rules || []).filter((r) => !r.hook), hooks = (rules || []).filter((r) => r.hook);
    const real = gone.filter((r) => r.kind !== 'plugin' && !came.some((x) => keyOf(x) === keyOf(r)));     // 끈 플러그인과 일부만 고친 파일은 따로 말한다
    const fixed = off.map((n) => ({ t: `${n} 플러그인을 끔` })).concat(real.map((r) => ({ t: `고침: ${r.title}`, why: r.where_short || '' })), hooks.map((r) => ({ t: `${r.hook === 'off' ? '설정에서 뺌' : '고침'}: ${r.title}`, why: r.why || '' })), learned.map((r) => ({ t: `규칙으로 넣음: ${r.title}` })));
    if (off.length) parts.push(`${off.join(', ')} 끔`);
    if (on.length) parts.push(`${on.join(', ')} 켬`);
    if (gone.length || came.length) parts.push(`개선 항목 ${before}건 → ${b.length}건`);
    if (hooks.length) parts.push(`훅 ${hooks.length}개 고침`);
    if (learned.length) parts.push(`규칙 ${learned.length}줄 넣음`);
    if (fresh) parts.push(`새로 ${fresh}건${un1 < un0 ? '(이제 읽은 파일에서 나온 것일 수 있음)' : ''}`);
    if (edited) parts.push(`일부만 고침 ${edited}건`);
    if (grew) parts.push(`있던 항목이 늘어남 ${grew}건`);
    if (rule) parts.push(`판정 기준이 바뀌어 사라짐 ${rule}건(고친 것이 아님)`);
    if (un0 !== un1) parts.push(`읽지 못한 설정 파일 ${un0}개 → ${un1}개`);
    if (dup0 !== dup1) parts.push(`겹친 줄 ${dup0}묶음 → ${dup1}묶음`);
    if (back.length) parts.push(`숨김에서 되돌림 ${back.length}건`);
    if (hidden) parts.push(`숨김 ${hidden}건`);
    if (eased) parts.push(`급하지 않아 참고로 옮김 ${eased}건`);
    const moved = parts.length > 0;
    if (moved && places(prev) !== places(now)) parts.push('검사한 곳이 달라 그대로 비교하기 어려움');
    if (prev.version && now.version && prev.version !== now.version) parts.push(`프로그램 버전이 바뀜(${prev.version} → ${now.version})`);
    return { text: parts.join(' · ') || '변화 없음', better: off.length > 0 || part > 0 || b.length < before || un1 < un0 || dup1 < dup0 || learned.length > 0 || hooks.length > 0, off, on, fixed, from: prev.now };
  }

  // 다시 열 때: 자주 볼 도구가 아니므로 언제 열면 되는지 말해 준다(실사용 후기 2회차)
  const RECHECK_DAYS = 30;
  function nextCheck(plan, nowMs) {
    const days = Math.floor((nowMs - new Date(plan.now).getTime()) / 864e5);
    if (days >= RECHECK_DAYS) return { due: true, text: `마지막 검사가 ${days}일 전입니다. 다시 검사해 보세요.` };
    return { due: false, text: '다음에 열 때: 플러그인을 새로 깔았거나, 규칙을 크게 고쳤거나, 한 달쯤 지났을 때면 됩니다.' };
  }
  // 그대로 붙여 넣는 보고용 글: 근거·결론·한 일·효과(끈 것)와 예상(아직 켜 둔 것)·다음 할 일을 나눈다. 파일 이름·경로는 넣지 않는다
  function reportLine(plan, v, change, diag, ignoreIds) {
    const sm = (!stale(plan, diag) && diag && diag.summary) || {};
    const eff = sm.eff || [];
    const done = eff.find((x) => x.k === '끈 효과');
    const plan1 = eff.find((x) => x.k === '사용량' && x.src === '실측');            // 잰 값이 없으면 넣지 않는다
    const tag = (e) => `${e.v}${e.src && !String(e.v).includes(`(${e.src})`) ? `(${e.src})` : ''}`;
    const base = diag && diag.sessions && sm.days ? `최근 ${sm.days}일·사람 세션 ${diag.sessions}개` : `${plan.days ? `최근 ${plan.days}일·` : ''}대화 기록 ${plan.ntr || 0}개`;
    const part = v.partial ? ' — 설정 검사만으로 낸 결론(이 검사로 만든 진단서가 없음)' : '';
    const dup = v.partial ? dupRows(plan).filter((r) => !(ignoreIds || []).includes(r.id)).length : 0;   // 진단서가 있으면 그 할 일에 들어 있다
    const next = (v.todo || []).map((x) => (x.open ? '읽지 못한 설정 파일 고치기' : x.t)).filter((x, i, l) => l.indexOf(x) === i);
    return [`Claude Code 점검 ${String(plan.now).slice(0, 10)} (${base} 기준)`,
      `결론: ${v.badge}${part}`,
      change ? `변경 내용(지난 검사 ${String(change.from || '').slice(0, 10)} 뒤 바뀐 것): ${change.text}` : '',
      done ? `${done.src === '실측' ? '효과' : '예상 효과(이미 끔)'}: ${tag(done)}` : '',
      plan1 ? `예상 효과(아직 켜 둠): ${sm.big ? `${sm.big.name} 플러그인을 끄면 ` : ''}${tag(plan1)}` : '',
      `다음 할 일: ${next.length ? next.join(' / ') : '없음'}`,
      dup ? `참고: 여러 파일에 똑같이 적힌 겹친 규칙 ${dup}묶음` : ''].filter(Boolean).join('\n');
  }

  root.PLAN_FORMAT = 1;   // 엔진(agent_doctor.py PLAN_FORMAT)과 같아야 함
  root.verdict = verdict;
  root.optional = optional;
  root.change = change;
  root.rulesBetween = rulesBetween;
  root.windows = windows;
  root.secs = (n) => `${n < 0.095 ? n.toFixed(2) : n < 9.95 ? String(+n.toFixed(1)) : Math.round(n)}초`;   // 훅이 한 번 도는 시간
  root.stale = stale;
  root.nextCheck = nextCheck;
  root.reportLine = reportLine;
}(typeof module !== 'undefined' && module.exports ? module.exports : (window.Verdict = {})));
