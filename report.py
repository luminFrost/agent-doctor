"""진단 결과(JSON) → 사람이 읽는 진단서 HTML. 기준은 docs/plan/criteria.html(분석 대상·분석 기준·검증 기준).
  python3 report.py <결과 json> <출력 html>
글은 짧게, 숫자는 타일·막대, 구조는 폴더 나무, 자세한 것은 접어 둔다. 파일은 읽기만 한다."""
import copy, html, json, math, os, re, statistics, sys
from datetime import datetime
from collections import Counter


def clipped(x):
    """목록 하나에서 이름만 실리거나 설명이 잘린 항목 수. 옛 진단서에는 잘린 수가 없다"""
    return (x.get('name_only') or 0) + (x.get('cut') or 0)


def kat(at):
    """엔진 시각 "2026-12-21 11:05"(이 PC 시각) → "12월 21일 오전 11:05"(앱 화면과 같은 꼴, 올해가 아니면 연도도)"""
    m = re.match(r'(\d{4})-(\d\d)-(\d\d)[ T](\d\d):(\d\d)', str(at or ''))
    if not m:
        return str(at or '')
    y, mo, d, h, mi = (int(x) for x in m.groups())
    return '%s%d월 %d일 %s %d:%02d' % ('' if y == datetime.now().year else '%d년 ' % y, mo, d, '오전' if h < 12 else '오후', h % 12 or 12, mi)


def lday(iso):
    """엔진의 세계 표준시 시각 → 이 PC 날짜(YYYY-MM-DD)"""
    try:
        return datetime.fromisoformat(str(iso).replace('Z', '+00:00')).astimezone().strftime('%Y-%m-%d')
    except ValueError:
        return str(iso)[:10]


USED_MIN = __import__('diagnose').USED_MIN   # 쓰는 플러그인은 목록이 이 글자 수보다 작으면 "검토할 것"으로 올리지 않는다
QUAD_MIN = 3       # 문서 분포 그림을 그리는 최소 곳 수


def real_days(S):
    """기록이 실제로 있는 날수(요청한 기간보다 짧을 때만 줄임)"""
    import datetime as dt
    import diagnose as D
    cov = S.get('coverage') or {}
    if cov.get('window_covered') or not cov.get('earliest_log'):
        return S['days']
    try:
        n = (dt.date.fromisoformat(D.local_day(S['end'])) - dt.date.fromisoformat(D.local_day(cov['earliest_log']))).days + 1
    except (TypeError, ValueError):
        return S['days']
    return min(S['days'], max(1, n))


def render(r, report_path='(이 진단서 파일 경로)', share=False, hide_projects=False):
    SHARE = bool(share)   # 공유용 모드(아래 'share'는 플러그인 몫 변수로 다시 쓰이므로 따로 둔다)
    """결과(diagnose.run의 반환값) → HTML 문자열. 공유용은 자료에서 먼저 가린 뒤 그린다(다 그린 HTML에서 글자를 바꾸지 않음, 사람 결정 2026-12-24)"""
    MK = ShareMask(r, hide_projects) if SHARE else None
    if SHARE:
        r = MK.apply(r)
    CFGD = os.path.normpath(r['read']['config'])
    S, T = dict(r['scan']), r['structure']
    S['days'] = real_days(S)   # 기록이 있는 기간으로 말하고 나눈다(16일치를 30일로 나누지 않게)
    SINCE = max(filter(None, (S['begin'], (S.get('coverage') or {}).get('earliest_log') if S['days'] != r['scan']['days'] else None)))
    Z, F = S['start_size'], T['files']
    E = html.escape
    HOME = '~' if SHARE else os.path.expanduser('~')   # 가린 자료의 경로는 ~ 로 시작
    EARLY = lday(S['coverage'].get('earliest_log')) if S['coverage'].get('earliest_log') else '?'


    def short(p):
        return E(p.replace(HOME, '~'))


    def num(n):
        return format(n, ',') if isinstance(n, int) else str(n)
    DOC_MAX = ', 가장 많은 세션 %s자' % num(Z['doc_chars_max']) if (Z.get('doc_chars_max') or 0) > (Z.get('doc_chars_median') or 0) else ''   # 폴더마다 달라 가운데 값만으로는 큰 쪽이 가려진다


    # 출처(누가 만들었나) 분류: 색과 이름을 한곳에서
    ORIG = [('ai', 'AI가 만듦', '#c2410c'), ('ai_edit', 'AI가 고침', '#0e7490'), ('shell', 'AI 셸 명령', '#00664f'),
            ('synced', 'claude.ai에서 받음', '#1b64be'), ('none', 'AI 기록 없음', '#6b7280')]   # 흰 글자와 4.5:1 이상
    OC = {k: c for k, _, c in ORIG}
    ON = {k: n for k, n, _ in ORIG}


    def origin(p):
        x = F.get(p) or {}
        a = x.get('ai') or {}
        if a.get('created'):
            return 'ai'
        if a.get('edited'):
            return 'ai_edit'
        if x.get('shell'):
            return 'shell'
        if '/skills/synced/' in p:
            return 'synced'
        return 'none'


    def tag(k, extra=''):
        return '<span class="tag" style="--c:%s">%s%s</span>' % (OC[k], ON[k], E(extra))      # 덧붙는 글(날짜·횟수)도 이스케이프


    SH = dict(prompts=0, commands=0, quotes=0, paths=0, sessions=0, projects=0, hooks=0)   # 공유용에서 가린 것(앱 공유하기 시트에 보임)

    def rq(text):
        """사람이 친 요청 인용 — 기본은 숨김, 누르면 보임(건네기 전 확인). 공유용에는 아예 넣지 않음"""
        if SHARE:
            SH['prompts'] += 1
            return ''
        return '<details class="rq"><summary>요청</summary><span class="req">“%s”</span></details>' % E(text)

    def why(p):
        """파일 한 줄 설명: 출처 표 + 날짜 + 그 전 요청(짧게) + git"""
        x = F.get(p) or {}
        a, sh, g = x.get('ai') or {}, x.get('shell') or {}, x.get('git') or {}
        bits = []
        k = origin(p)
        if k == 'ai':
            bits.append(tag('ai', ' %s' % (a.get('first') or '')) + (' <i>하위 에이전트</i>' if a.get('sub') else ''))
        if a.get('edited'):
            bits.append(tag('ai_edit', ' %d번' % a['edited']))
        if sh:
            bits.append(tag('shell', ' %d번' % sh['count']))
        if k in ('synced', 'none'):
            bits.append(tag(k))
        req = a.get('prompt') or sh.get('prompt')
        if req:
            bits.append(rq(req))
        if g.get('tracked'):
            bits.append('<span class="dim">git %d커밋%s</span>' % (g['commits'], ' · Claude 공동 %d' % g['claude'] if g['claude'] else ''))
        return ' '.join(bits)


    def stack_bar(counts, w=220, h=12):
        """출처별 쌓은 막대(2px 틈)"""
        tot = sum(counts.values()) or 1
        x, out = 0, []
        for k, _, c in ORIG:
            n = counts.get(k, 0)
            if not n:
                continue
            ww = max(2, w * n / tot)
            out.append('<rect x="%.1f" y="0" width="%.1f" height="%d" rx="3" fill="%s"><title>%s %d</title></rect>' % (x, max(1, ww - 2), h, c, ON[k], n))
            x += ww
        return '<svg width="%d" height="%d" role="img">%s</svg>' % (w, h, ''.join(out))


    def counts_of(paths):
        c = {}
        for p in paths:
            k = origin(p)
            c[k] = c.get(k, 0) + 1
        return c


    def file_rows(paths, base):
        rows = []
        for p in sorted(paths):
            x = F.get(p) or {}
            rel = os.path.relpath(p, base) if base and p.startswith(base.rstrip('/') + '/') else short(p)
            rel = re.sub(r'skills/synced/[^/]+/', 'skills/', rel)
            if rel.endswith('/SKILL.md'):
                rel = rel[:-len('SKILL.md')]          # skill은 폴더 이름이 곧 이름
            rows.append('<tr><td class="mono" title="%s">%s</td><td class="dim">%s</td><td>%s</td></tr>' % (E(p), E(rel), E(x.get('kind', '')), why(p)))
        return '<table class="ft">%s</table>' % ''.join(rows)


    def tail(p, n=3):
        p = p.replace(HOME, '~')
        parts = p.split('/')
        return p if len(parts) <= n + 1 else '…/' + '/'.join(parts[-n:])


    def node(label, sub, paths, base, open_=False, extra='', full=None):
        c = counts_of(paths)
        head = ('<span class="nm" title="%s">' % E(full or '')) + '%s</span><span class="sub">%s</span>%s<span class="cnt">%d</span>' % (label, sub, stack_bar(c) if paths else '<svg width="220" height="12"></svg>', len(paths))
        body = file_rows(paths, base) if paths else '<div class="dim pad">이 폴더 쪽 문서 없음</div>'
        return '<details class="node"%s><summary>%s</summary>%s%s</details>' % (' open' if open_ else '', head, extra, body)


    def hbars(rows, color='#1b64be', w=360, unit=''):
        """가로 막대(정렬된 rows: (이름, 값, 꼬리 글))"""
        mx = max([v for _, v, _ in rows] or [1]) or 1
        out = []
        for n, v, tail in rows:
            out.append('<div class="hb"><span class="hl">%s</span><svg viewBox="0 0 %d 14" preserveAspectRatio="none" style="width:100%%;max-width:%dpx;height:14px;flex:1 1 auto;min-width:40px"><rect x="0" y="1" width="%.1f" height="12" rx="3" fill="%s"><title>%s %s</title></rect></svg><span class="hv">%s%s</span>%s</div>'
                       % (E(n), w, w, max(2, w * v / mx), color, E(n), num(v), num(v), unit, ('<span class="dim"> %s</span>' % E(tail)) if tail else ''))
        return ''.join(out)


    def brief(f):
        """사실 한 줄을 짧게: 플러그인 id 괄호·누적값 설명 괄호를 빼고 숫자·날짜는 남김"""
        f = re.sub(r'\((?:[^()]*@[^()]*|기간과 무관[^()]*|쓴 것인지는 모름)\)', '', f)
        f = re.sub(r'\s+', ' ', f).replace(' :', ':').strip()
        for x, y in (('앱이 남긴 플러그인 기록', '앱 기록'), ('앱이 남긴 skill 기록', 'skill 기록'), (', 쓴 것인지는 모름', ''), ('입력 기록에 이 이름의 /명령을 친 흔적', '/명령 친 흔적'), ('입력 기록에 이름이 나옴', '입력에 이름 나옴'), ('마지막 ', '')):
            f = f.replace(x, y)
        return f if len(f) <= 60 else f[:58] + '…'



    HOME_REPORT = report_path


    def chip(t, c='#f0f2f5', ink='var(--ink)'):
        return '<span class="chip" style="background:%s;color:%s">%s</span>' % (c, ink, t)


    def dur(ms):
        s = ms / 1000
        return '%d초' % round(s) if s < 90 else ('%d분' % round(s / 60) if s < 5400 else '%.1f시간' % (s / 3600))


    def src_label(k):
        t, n = k.split(':', 1)
        if n.startswith('claude_ai_'):
            return 'claude.ai ' + n[len('claude_ai_'):].replace('_', ' ')
        return ('MCP ' if t == 'mcp' else '') + n

    acc = T['account']
    on = [p for p in T['plugins'] if p['on']]
    PS = Z.get('per_source') or {}
    blocks = [x for x in r['rx'] if x['kind'] == 'block']
    answers = [x for x in r['rx'] if x['kind'] == 'answer_block']
    idle = [x for x in r['rx'] if x['kind'] == 'idle']
    auto = [x for x in r['rx'] if x['kind'] == 'auto']
    _tops = sorted(((k[len('plugin:'):], v) for k, v in PS.items() if k.startswith('plugin:') and (v.get('chars_all', v.get('chars')) or 0) > 0),
                   key=lambda kv: (-kv[1].get('chars_all', kv[1].get('chars', 0)), kv[0]))          # 결론과 같은 기준(모든 목록 세션)
    top_name, top_list = (_tops[0][0], _tops[0][1].get('skills', 0)) if _tops else (None, 0)

    o = []
    w = o.append
    w('''<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><title>Claude Code 진단서</title><style>
    :root{--ink:#191919;--ink2:#5b6270;--line:#e6e8ec;--bg:#f6f7f9;--card:#fff}
    *{box-sizing:border-box}body{font:14px/1.55 -apple-system,system-ui,sans-serif;color:var(--ink);background:var(--bg);margin:0;word-break:keep-all;overflow-wrap:break-word;text-wrap:pretty}h1,h2,h3,.ot,.sh{text-wrap:balance}
    main{max-width:1060px;margin:0 auto;padding:26px 22px 70px}
    h1{font-size:22px;margin:0}h2{font-size:17px;margin:34px 0 10px;display:flex;gap:8px;align-items:baseline}h2 small{font-weight:400;color:var(--ink2);font-size:13px}
    .lead{color:var(--ink2);margin:4px 0 16px}
    .tiles{display:grid;grid-template-columns:repeat(5,1fr);gap:10px}
    .tile{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px}
    .tile b{display:block;font-size:26px;line-height:1.15;font-variant-numeric:tabular-nums}.tile span{color:var(--ink2);font-size:12.5px}
    .tile.warn b{color:#c2410c}
    .grid2{display:grid;grid-template-columns:1fr;gap:14px}.grid2>*{min-width:0}
    .card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
    .card h3{font-size:14px;margin:0 0 10px}
    .legend{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:12px;color:var(--ink2);margin:0 0 8px}.legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:4px;vertical-align:-1px}
    details.node{border-top:1px solid var(--line)}details.node:first-of-type{border-top:0}
    details.node>summary{list-style:none;cursor:pointer;display:grid;grid-template-columns:minmax(0,1fr) 120px 220px 40px;gap:10px;align-items:center;padding:7px 2px}
    details.node>summary::-webkit-details-marker{display:none}
    details.node>summary .nm{font:12.5px ui-monospace,monospace;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    details.node>summary .nm:before{content:"▸ ";color:#6b7280}details.node[open]>summary .nm:before{content:"▾ "}
    details.node>summary .sub{font-size:12px;color:var(--ink2)}details.node>summary .cnt{text-align:right;font-variant-numeric:tabular-nums;font-weight:600}
    .indent{padding-left:18px}
    table{border-collapse:collapse;width:100%}td,th{padding:5px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;font-size:12.5px}th{color:var(--ink2);font-weight:600}
    table.ft{margin:2px 0 10px 16px;width:calc(100% - 16px)}table.ft td:nth-child(1){width:38%}table.ft td:nth-child(2){width:70px;white-space:nowrap}
    summary .sub{white-space:nowrap}.mono{font:12px ui-monospace,monospace;word-break:break-all}.dim{color:var(--ink2);font-size:12px}.pad{padding:4px 18px 10px}
    .tag{display:inline-block;font-size:11px;font-weight:600;padding:0 7px;border-radius:9px;color:#fff;background:var(--c);white-space:nowrap}
    .req{color:#7a4a12;font-size:12px}
    .hb{display:grid;grid-template-columns:minmax(60px,150px) minmax(40px,560px) auto minmax(0,1fr);gap:8px;align-items:center;font-size:12.5px;margin:3px 0}.hl{text-align:right;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.hv{font-variant-numeric:tabular-nums;font-weight:600}
    .prob{display:grid;grid-template-columns:96px 1fr;gap:14px;align-items:start}.prob .n{font-size:30px;font-weight:700;color:#c2410c;line-height:1}.prob .n small{display:block;font-size:12px;color:var(--ink2);font-weight:400;margin-top:4px}
    .prob+.prob{border-top:1px solid var(--line);margin-top:12px;padding-top:12px}
    .chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}.chip{background:#f0f2f5;border-radius:8px;padding:1px 8px;font-size:12px}
    details.more>summary{cursor:pointer;color:#2563eb;font-size:12.5px;margin-top:6px}
    pre{font:12px ui-monospace,monospace;background:#1f2430;color:#e6edf3;padding:10px 12px;border-radius:8px;white-space:pre-wrap;word-break:break-all}
    .why{background:#fff7e6;border:1px solid #f0c27a;border-radius:12px;padding:12px 16px;margin:14px 0}
    .concl .one,.concl .one-detail{font-size:16px;line-height:1.6;margin-bottom:12px}.ba{display:grid;grid-template-columns:70px minmax(0,1fr) auto;gap:6px 10px;align-items:center;margin:4px 0}.bl{font-size:12.5px;color:var(--ink2);text-align:right}.bv{white-space:nowrap;font-variant-numeric:tabular-nums;font-weight:600;font-size:13px}
    .opt{display:grid;grid-template-columns:34px 1fr;gap:12px;border-top:1px solid var(--line);padding:12px 0}.opt .no{width:28px;height:28px;border-radius:50%;background:#191919;color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700}
    .opt .ot{font-weight:700;font-size:15px;margin-bottom:4px}.row{display:grid;grid-template-columns:86px 1fr;gap:8px;font-size:13px;margin:3px 0}.row .k{color:var(--ink2)}
    table.mini{width:auto;margin-top:6px}table.mini td,table.mini th{padding:2px 10px 2px 0;border:0}.sg{border-top:1px solid var(--line);padding:8px 0}.sg summary{cursor:pointer;font-size:14px}.sg .chip{margin-right:6px}
    .meas{background:#eef7f1;border-radius:8px;padding:6px 10px;margin:6px 0;font-size:13px}.fx .chip{margin:0 4px 4px 0;display:inline-block}.how{border-top:1px solid var(--line);padding-top:10px;margin-top:6px;font-size:13px}.how button{font:inherit;padding:3px 12px;border-radius:8px;border:1px solid var(--line);background:#fff;cursor:pointer}
    .notice{background:#fff4e5;border:1px solid #f0c27a;border-radius:10px;padding:8px 12px;margin:6px 0;font-size:13px}
.legend2{font-size:12.5px;color:#4b5563;margin:4px 0 10px}.src{display:inline-block;font-size:11.5px;font-weight:600;padding:0 7px;border-radius:9px;border:1px solid;white-space:nowrap}.src.m{color:#0f6b3a;border-color:#0f6b3a;background:#eef7f1}.src.c{color:#1b4f9c;border-color:#1b4f9c;background:#eef3fb}.src.g{color:#7a4a00;border-color:#7a4a00;background:#fff6e5}
.shareband{background:#eef7f1;border:1px solid #9cc9ad;border-left:4px solid #0f6b3a;border-radius:10px;padding:10px 14px;margin:8px 0 14px;font-size:13.5px}.share{background:#fff7e6;border:1px solid #c98a2e;border-left:4px solid #a85d00;border-radius:10px;padding:10px 14px;margin:8px 0 14px;font-size:13.5px;color:#191919}
.hero{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:16px;align-items:start}.hero .one{font-size:16px;margin:8px 0}
.badge{display:inline-block;font-size:12.5px;font-weight:700;padding:2px 10px;border-radius:12px}.badge.warn{background:#a4161a;color:#fff}.badge.mid{background:#8a5a00;color:#fff}.badge.ok{background:#0f6b3a;color:#fff}.badge.rev{background:#1b4f9c;color:#fff}
.kpi{background:#eef7f1;border:1px solid #9cc9ad;border-radius:12px;padding:12px 14px;text-align:center}.kpi.none{background:#f3f4f6;border-color:#d1d5db}.kpi .kv{font-size:34px;font-weight:800;color:#0f6b3a;line-height:1.1}.kpi.none .kv{font-size:22px;color:#374151}.kpi .kl{font-weight:700;margin:4px 0}.kpi .kd{font-size:12.5px;color:#4b5563;margin-bottom:6px}
.eff{border-top:1px solid var(--line);margin-top:10px}.er{display:grid;grid-template-columns:70px minmax(0,1fr) auto;gap:10px;padding:8px 0;border-bottom:1px solid var(--line);align-items:start}.er b.good{color:#0f6b3a}
.info{background:#eef3fb;border-radius:8px;padding:6px 10px;margin:8px 0;font-size:13px}
.tiles4{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px}.t4{border:1px solid var(--line);border-radius:10px;padding:10px 12px}.t4 .tl{font-size:12.5px;color:#4b5563}.t4 .tv{font-size:24px}.jw{display:inline-block;font-size:12px;font-weight:700;padding:0 8px;border-radius:9px;border:1px solid #374151;color:#191919;background:#fff}
@media (max-width:700px){.hero{grid-template-columns:1fr}.er{grid-template-columns:1fr}}
.tw{overflow-x:auto;max-width:100%}ol.todo{padding-left:0;list-style:none;counter-reset:td}li.todo-card{counter-increment:td;border:1px solid var(--line);border-radius:10px;padding:9px 12px 9px 40px;margin:6px 0;position:relative}li.todo-card:before{content:counter(td);position:absolute;left:12px;top:9px;width:20px;height:20px;border-radius:50%;background:#191919;color:#fff;font-size:12px;font-weight:700;text-align:center;line-height:20px}.quad{display:grid;grid-template-columns:minmax(0,var(--pw)) minmax(0,1fr);gap:18px;align-items:start}@media (max-width:900px){.quad{grid-template-columns:minmax(0,1fr)}}main{overflow-wrap:anywhere}.toc{font-size:13.5px;margin:4px 0 14px;line-height:2}.toc a{white-space:nowrap}
@media print{body{background:#fff}.card.sum{break-inside:auto}.card,.foot,.why,.share{break-inside:avoid-page;box-shadow:none}a{color:#191919;text-decoration:none}.toc{display:none}h2{break-after:avoid}}
figure.ch{margin:12px 0;padding:10px 12px;border:1px solid var(--line);border-radius:10px;background:#fff}figure.ch .leg{font-weight:400;font-size:12.5px;color:#4b5563;margin-top:2px}figure.ch .leg svg{vertical-align:-2px}figure.ch figcaption{font-weight:700;font-size:13.5px;margin-bottom:6px;color:#191919}details.tbl{margin-top:6px;font-size:12.5px}
@media print{details.tbl{display:block}}
details.rq{display:inline-block}details.rq>summary{cursor:pointer;color:#7a4a12;font-size:12px}
.gl{margin:-4px 0 12px;font-size:13px}.gl summary{cursor:pointer;color:#2563eb}.gl ul{margin:6px 0;padding-left:20px}
.chg{border-radius:8px;padding:8px 12px;margin:0 0 12px;background:#eef2f7}.chg.good{background:#e7f6ee;color:#00552c}.chg.good .dim{color:#2f6b4a}.sum .sh{font-weight:700;margin:12px 0 4px}.sum ol,.sum ul{margin:0;padding-left:20px}h2.apx{margin-top:40px;border-top:2px solid var(--line);padding-top:16px;color:var(--ink2)}
.foot details{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px 14px;margin:8px 0}.foot summary{cursor:pointer;font-weight:600}
    .foot details details{border:0;padding:0;margin:4px 0;background:none}.foot details.grp{border-top:1px solid var(--line);border-radius:0;padding-top:6px}
    .foot summary .chip{font-weight:500;margin-left:4px}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}.warn{color:#c2410c}
    table.ht td:nth-child(1){max-width:260px}table.pt td{white-space:nowrap}
    </style></head><body><main>''')

    w('<h1>Claude Code 진단서</h1>')
    w('<div class="lead">이 PC · 최근 %d일(%s ~ %s) · 사람 세션 %d개 · 파일은 바꾸지 않음 · 숫자는 이 PC의 대화 기록·디스크에서 센 값이 기본이고, <b>계산</b>·<b>실측</b>·<b>Claude 어림</b>은 그렇게 표시했습니다</div>' % (S['days'], lday(SINCE), lday(S['end']), S['sessions']))
    if SHARE:
        w('\x00SHAREBAND')   # 맨 위 띠는 다 그린 뒤 가린 개수를 넣어 채움(공유용은 무엇을 가렸는지가 먼저)
    w('\x00SEC:know')   # 결론과 할 일 뒤에 둔다(실사용 후기 2회차: 주의 상자가 결론보다 먼저 나옴)
    for n in r.get('notices') or []:
        w('<div class="notice">⚠ %s</div>' % E(str(n)))
    w('<div class="legend2">숫자 옆 표시: <span class="src m">● 실측</span> 설정을 바꿔 실제로 돌려 잰 값 · <span class="src c">■ 계산</span> 기록의 숫자를 나누거나 뺀 값 · <span class="src g">▲ Claude 어림</span> Claude의 짐작 · 표시가 없으면 기록에서 센 값</div>')
    if not SHARE:
        w('<div class="share"><b>다른 사람에게 건네기 전에 — 이 진단서는 당신 혼자 보는 판입니다.</b> 그대로 보내면 당신이 Claude에게 친 글, 막힌 명령의 원문, 홈 폴더 사용자 이름이 든 파일 경로, 세션 번호, 기억 내용이 함께 갑니다. 팀원·고객에게 건넬 때는 같은 폴더에 함께 만든 <b>진단서-공유용-날짜.html</b>을 쓰세요(이 내용을 가린 판 — 앱 › 공유하기에서 찾을 수 있음).</div>')

    # ── 숫자 타일
    tiles = [(('%.1f만' % (S['start_median'] / 10000)) if S.get('start_median') else '–', '토큰 — 첫 답 전에 매번 읽는 양(기록 중앙값)', ''),
             (('%d' % Z['skills_median']) if Z.get('skills_median') is not None else '–', '개 — 세션마다 뜨는 skill·명령 목록' + ((' (%s %d)' % (top_name, top_list)) if top_name else ''), ''),
             ('%d' % sum(b['count'] for b in blocks), '번 — 훅이 도구를 막음', 'warn'),
             ('%d' % sum(a['count'] for a in answers), '번 — 훅이 답을 다시 쓰게 함', 'warn'),
             ('%d' % len(idle), '개 — 실리지만 %d일간 안 부름' % S['days'], '')]
    # 옛 숫자 타일은 "요약"의 "지금 상태"(판정 붙음)로 옮김

    # ── 0. 왜 · 결론 · 개선안과 기대 효과 (기록에서 센 값으로만 계산, 바꾸는 것은 사람)
    HL0 = T['hook_list']
    U0 = S.get('uses') or {}


    def _under(f, roots):
        return any(f.startswith(r.rstrip('/') + '/') for r in roots)


    def impact(name):
        p = next(x for x in T['plugins'] if x['name'] == name)
        ps = PS.get('plugin:' + name) or {}
        hk = [h for h in HL0 if h['plugin'] == name]
        return dict(name=name, chars=ps.get('chars_all', ps.get('chars', 0)), chars_loaded=ps.get('chars', 0), entries=ps.get('skills', 0), agents=ps.get('agents', 0),
                    tools=sum(v.get('tools', 0) for k, v in PS.items() if k.startswith('mcp:plugin_%s_' % name)),
                    hooks=len(hk), hook_runs=sum(h['runs']['runs'] for h in hk), hook_list=hk, hook_ms=sum(h['runs']['ms'] for h in hk), out=sum(h['runs']['out_chars'] for h in hk),
                    blocks=sum(b['count'] for b in blocks if any(_under(f, p['paths']) for f in b.get('found_in') or [])),
                    autos=sum(a['count'] for a in auto if any(_under(f, p['paths']) for f in a.get('found_in') or [])),
                    uses=U0.get('plugin:' + name, 0))


    def _hn(h):
        if SHARE:
            return h['share_name']
        if h.get('status'):
            return h['status']
        ns = [os.path.basename(x).rsplit('.', 1)[0] for x in re.findall(r'[\w./${}-]+\.(?:js|mjs|py|sh|cmd)\b', h['command'])]
        ns = [x for x in ns if x not in ('plugin-hook-bootstrap', 'run-with-flags')]
        return ns[-1] if ns else h['command'][:30]


    # 결론 순서는 "세션마다 실리는 목록 글자"로만(가중치 없음, 기준 B2). 막힘·따로 실행·훅 시간은 나란히 보인다
    imps = sorted((impact(p['name']) for p in T['plugins'] if p['on']), key=lambda x: (-x['chars'], x['name']))
    big = imps[0] if imps and imps[0]['chars'] else None
    if big and big['uses'] and big['chars'] < USED_MIN:   # 잘 쓰는 작은 것을 "가장 많이 차지"라고 올리지 않는다(실사용 후기 1회차)
        big = None
    OFF = {'plugin:' + p['name'] for p in T['plugins'] if not p['on']} & set(PS)      # 지금은 꺼 둔 플러그인: 끄기 전 기록에는 남아 있어 지금 몫에서 뺀다
    off_chars = sum(PS[k].get('chars_all', PS[k].get('chars', 0)) or 0 for k in OFF)
    tot_chars = max(0, (Z.get('skill_chars_median') or 0) - off_chars)
    OFF_BLK = sum(b['count'] for b in blocks if b.get('off_in'))   # 지금은 꺼 둔 플러그인의 막힘(끄기 전 기록)
    OFF_BLK_NAMES = sorted({n_ for b in blocks for n_ in b.get('off_in') or []})
    OFFNOTE = ('<div class="dim" style="margin:4px 0 8px">지금은 꺼 둔 것(%s)은 뺐습니다. 끄기 전 기록에서는 이 목록의 %s자를 차지했습니다.</div>' % (E(', '.join(sorted(k[7:] for k in OFF))), num(off_chars))) if off_chars else ''
    big_name = big['name'] if big else None
    idle_rest = [x for x in idle if x['source'] != 'plugin:%s' % big_name]


    def idle_effect(x):
        s = x['source']
        if s.startswith('plugin:'):
            ps = PS.get(s) or {}
            tools = sum(v.get('tools', 0) for k, v in PS.items() if k.startswith('mcp:plugin_%s_' % s[7:]))
            return ps.get('chars_all', ps.get('chars', 0)), tools
        return 0, (PS.get(s) or {}).get('tools', 0)


    def self_runs(src):
        """부르지 않아도 저절로 돈 기록(기준 B1): 그 플러그인 훅의 실행(같은 명령이 여러 곳이면 어느 것인지 몰라 뺌)과 세션 시작 때 글을 넣은 횟수"""
        if not src.startswith('plugin:'):
            return 0, 0, False
        mine = [h for h in HL0 if h['plugin'] == src[7:] and h['runs'].get('shared', 1) == 1]
        hr = sum(h['runs']['runs'] for h in mine)
        return hr, (S.get('injected') or {}).get(src, 0), bool(mine) and all(h['event'] == 'SessionStart' for h in mine)


    ie = [(x, *idle_effect(x)) for x in idle_rest]
    idle_chars = sum(c for _, c, _ in ie)
    idle_tools = sum(t for _, _, t in ie)
    big_chars = big['chars'] if big else 0
    keep = max(0, tot_chars - big_chars - idle_chars)
    big_paths = next((p['paths'] for p in T['plugins'] if p['name'] == big_name), [])
    gate = next((b for b in blocks if big and any(_under(f, big_paths) for f in b.get('found_in') or [])), None)
    gate_hook = next((os.path.basename(f).rsplit('.', 1)[0] for f in (gate or {}).get('found_in') or []), '')
    MS = r.get('measure') if isinstance(r.get('measure'), dict) else {}
    MEAS = [m for m in MS.get('rows') or [] if isinstance(m, dict)]
    USED_ITEMS = ', '.join('%s %d번' % (E(k), v) for k, v in [kv for kv in ((S.get('use_items') or {}).get('plugin:' + big_name) or {}).items() if kv[0] != '?'][:3]) if big else ''
    CAPH = bool(((S.get('start_size') or {}).get('cap') or {}).get('hit'))   # 목록 상한에 걸림 → 목록 글자는 몫이지 줄어드는 양이 아님
    MBIG = next((m for m in MEAS if big and m.get('source') == 'plugin:' + big_name and m.get('saved') and MS.get('base')), None)   # 이 플러그인을 잰 실측만 효과로 씀
    w('\x00SEC:why')
    w('<div class="why"><b>진단서의 목적</b> — Claude Code는 세션마다 켜 둔 플러그인·skill·MCP·훅·지시 문서를 먼저 읽고 시작합니다. 쌓일수록 ① 매번 읽는 양이 늘고 ② 훅이 일을 막거나 다시 하게 하며 ③ 무엇이 왜 도는지 알기 어려워집니다. '
      '이 진단서는 이 PC의 대화 기록으로 그것을 세어 <b>줄일 곳과 줄였을 때의 효과</b>를 보여 줍니다. 파일은 바꾸지 않습니다 — 바꾸는 것은 당신입니다.<br>'
      '<b>줄이면 무엇이 좋아지나</b> — 첫 답 전에 읽는 양이 줄면 그만큼 대화 공간(한 세션이 담을 수 있는 글의 양)이 남고, 막힘·다시 쓰기·따로 실행이 줄면 기다림과 사용량이 줄어듭니다. 얼마나 줄었는지는 끈 설정으로 실측해야 정확합니다.</div>')
    w('\x00SEC:gloss')
    w('<h2 id="gloss">용어 설명</h2>')
    w('<details class="gl" open><summary>용어 설명</summary><ul>'
      '<li><b>세션</b> — Claude Code를 한 번 열어 나눈 대화 하나. 사람이 연 것과 프로그램이 띄운 것을 나눠 셉니다</li>'
      '<li><b>중앙값</b> — 세션마다 잰 값을 늘어놓았을 때 가운데 값(유난히 크거나 작은 세션에 끌려가지 않음)</li>'
      '<li><b>실측</b> — 설정을 바꿔 Claude를 실제로 돌려 잰 값. <b>계산</b>은 기록의 숫자를 빼고 나눈 값, <b>Claude 어림</b>은 Claude가 내놓은 짐작</li>'
      '<li><b>앱 기록</b> — Claude Code 앱이 따로 남기는 누적 사용 횟수(설치한 뒤 전체, 기간과 무관, 훅 실행도 셀 수 있음). "부른 기록"(이 기간에 Claude가 부르거나 /명령으로 친 횟수)과 다름</li>'
      '<li><b>사분면</b> — 문서 수(가로)와 문서당 글자(세로)로 네 칸에 나눠 본 그림</li>'
      '<li><b>막힘 글</b> — 훅이 도구를 막을 때 남긴 글. <b>따로 실행</b> — 프로그램이 Claude를 별도 세션으로 띄운 것(사용량이 듦)</li>'
      '<li><b>토큰</b> — Claude가 글을 읽는 단위. 첫 답 전 토큰은 첫 답을 하기 전에 읽은 양(기록에 남은 실제 값)</li>'
      '<li><b>플러그인</b> — skill·명령·agent·훅·MCP 서버를 묶어 한 번에 켜고 끄는 꾸러미</li>'
      '<li><b>skill·명령·agent</b> — Claude가 부를 수 있는 작업 안내. 이름과 설명은 세션마다 목록으로 실리고, 부를 때 본문을 읽습니다</li>'
      '<li><b>훅</b> — 정해진 때(도구 쓰기 직전, 답 끝날 때 등) 자동으로 도는 명령. 도구를 막거나 답을 다시 쓰게 할 수 있습니다</li>'
      '<li><b>MCP 서버</b> — Claude에게 바깥 도구(브라우저·문서·앱)를 붙여 주는 프로그램. 붙어 있으면 도구 이름이 세션마다 실립니다</li>'
      '<li><b>지시 문서</b> — CLAUDE.md·규칙 파일. 그 폴더에서 연 세션마다 내용 전체가 실립니다. <b>기억</b>은 Claude가 남긴 메모(색인만 매번 실림)</li>'
      '</ul></details>')

    w('\x00SEC:concl')
    w('<h2 id="concl">개선안 <small>최근 %d일 기록 기준</small></h2><div class="card concl">' % S['days'])
    if big:
        ONE = ('<div class="one-detail"><b>세션마다 읽는 skill·명령 목록 글자의 %d%%가 %s 플러그인입니다</b>(세션마다 잰 값의 중앙값 기준)%s.  %s의 skill·명령·agent를 부른 기록은 %d일 동안 <b>%s번</b>입니다. '
          '%s%s%s</div>'
          % (min(100, round(100 * big_chars / (tot_chars or 1))), E(big_name),
             (' — 플러그인 설명: “%s”' % E(next((p.get('description') or '' for p in T['plugins'] if p['name'] == big_name), '')[:120])) if next((p.get('description') for p in T['plugins'] if p['name'] == big_name), '') else '',
             E(big_name), S['days'], num(big['uses']), ('이 플러그인은 켜져 있어 훅이 <b>%s번</b> 실행됐습니다.' % num(big['hook_runs'])) if big['hook_runs'] else '',
             (' 막힘 <b>%s번</b>(전체 %s번 중)의 막힘 글이 이 플러그인 파일에 있습니다.' % (num(big['blocks']), num(sum(b['count'] for b in blocks)))) if big['blocks'] else '',
             (' Claude를 따로 실행한 <b>%s번</b>의 첫 글도 이 플러그인 파일에 있습니다.' % num(big['autos'])) if big['autos'] else ''))
    else:
        ONE = '<div class="one-detail">세션마다 읽는 skill·명령 목록을 크게 차지하는 켠 플러그인이 없습니다.</div>'
    w(ONE)
    W = 760
    BARS = ''


    def squares(on, total):
        """그림 ⑤: 세션 하나에 네모 하나, 실린 세션은 채움(색 없이도 셀 수 있게 테두리)"""
        cells = ''.join('<rect %sx="%d" y="0" width="8" height="8" rx="1.5" fill="%s" stroke="#1b64be" stroke-width="1"/>' % ('class="on" ' if i < on else '', i * 10, '#1b64be' if i < on else '#fff') for i in range(total))
        return '<svg class="sq" width="%d" height="8">%s</svg>' % (total * 10, cells)

    def tbl(head, rows):
        """그림마다 같은 숫자를 표로(화면 읽기·인쇄·색을 못 가리는 사람)"""
        return '<details class="tbl"><summary>표로 보기</summary><table class="mini"><tr>%s</tr>%s</table></details>' % (
            ''.join('<th>%s</th>' % E(x) for x in head), ''.join('<tr>%s</tr>' % ''.join('<td>%s</td>' % E(str(c)) for c in row) for row in rows))

    def secs(ms):
        return ('%s초' % format(round(ms / 1000.0, 1), 'g')) if ms < 60000 else ('%s분' % format(round(ms / 60000.0, 1), 'g'))

    def seg(parts):
        x, out = 0, []
        for v, c, lab in parts:
            ww = W * v / (tot_chars or 1)
            if ww < 1:
                continue
            out.append('<rect x="%.1f" y="0" width="%.1f" height="18" rx="3" fill="%s"><title>%s %s자</title></rect>' % (x, max(1, ww - 2), c, E(lab), num(v)))
            x += ww
        lab = ' · '.join('%s %s자' % (p[2], num(p[0])) for p in parts if p[0])
        return '<svg viewBox="0 0 %d 18" role="img" aria-label="%s" style="width:100%%;max-width:%dpx;height:auto;display:block">%s</svg>' % (W, E('세션마다 읽는 목록의 몫: ' + lab), W, ''.join(out))


    if tot_chars:
        bars = [('지금', [(big_chars, '#c2410c', big_name or ''), (idle_chars, '#008a6e', '안 쓰는 다른 것'), (keep, '#1b64be', '쓰는 것')], tot_chars)]
        # 끈 뒤 막대(개선안 1·1+2)는 효과처럼 읽혀 뺐다(사람 결정 2026-12-23: 목록 막대는 효과가 아니라 몫, 효과는 실측)
        BARS = '<div class="ba">%s</div>' % ''.join('<div class="bl">%s</div>%s<div class="bv">%s자%s</div>' % (lab, seg(parts), num(v), (' <span class="dim">−%d%%</span>' % round(100 * (tot_chars - v) / tot_chars)) if v != tot_chars else '')
                                             for lab, parts, v in bars)
        w(BARS)
        w('<div class="dim" style="margin:2px 0 8px">첫 답 전에 읽는 양은 %s만 토큰입니다(기록 중앙값). 이 목록이 그중 몇 토큰인지는 글자로만 셀 수 있어, 끈 설정으로 실측했을 때만 토큰으로 보입니다.</div>' % ('%.1f' % ((S.get('start_median') or 0) / 10000)))
        w('<div class="legend">%s<span><i style="background:#008a6e"></i>실리지만 %d일 동안 안 부른 다른 것</span><span><i style="background:#1b64be"></i>쓰는 것·내 skill</span><span>· 세션마다 Claude가 읽는 skill·명령 목록 글자 수(중앙값)</span></div>'
          % (('<span><i style="background:#c2410c"></i>%s</span>' % E(big_name)) if big else '', S['days']))
    MEAS_HTML = []
    for m in MEAS:
        lab = E(src_label(str(m.get('source'))))
        labj = lab + josa(src_label(str(m.get('source'))), '을', '를')
        if MS.get('mode') == 'alt':
            rng = m.get('range')
            body = ('%s 끈 설정과 지금 설정을 번갈아 %d번씩 돌려 첫 답 전 토큰을 잼: 지금 %s · 끈 설정 %s → 짝마다 줄어든 양 <b>%s</b>%s' % (
                labj, MS.get('rounds', 0), ' · '.join(num(x) for x in MS.get('base_runs') or [] if x) or '–', ' · '.join(num(x) for x in m.get('runs') or [] if x) or '–',
                ('%s~%s토큰' % (num(rng[0]), num(rng[1]))) if rng else '–', (' (중앙값 %s)' % num(m['saved'])) if m.get('saved') is not None else (' — %s' % E(m.get('why') or ''))))
        elif m.get('saved') is not None and MS.get('base'):
            body = '%s 끈 설정으로 Claude를 %d번 돌려 첫 답 전 토큰을 잼: <b>%s → %s</b> (−%s, %d%%)' % (labj, len(m.get('runs') or []), num(MS['base']), num(MS['base'] - m['saved']), num(m['saved']), round(100 * m['saved'] / MS['base']))
        else:
            body = '%s 끈 설정으로 잼: 줄어든 양을 확정하지 못함(%s). 잰 값 — 지금 설정 %s · 끈 설정 %s (첫 답 전 토큰)' % (
                labj, E(m.get('why') or '이유 없음'), ' · '.join(num(x) for x in MS.get('base_runs') or [] if x) or '–', ' · '.join(num(x) for x in m.get('runs') or [] if x) or '–')
        if MS.get('error') and not MS.get('base'):
            MEAS_HTML.append('<div class="notice"><b>실측하지 못했습니다</b>%s — %s</div>' % ((' <span class="dim">(%s)</span>' % E(kat(MS['at']))) if MS.get('at') else '', E(MS['error'])))
            continue
        if MS.get('last_try'):
            MEAS_HTML.append('<div class="notice">마지막으로 다시 재려던 실측(%s)은 실패했습니다: %s. 아래는 앞서 잰 값입니다.</div>' % (E(kat(MS['last_try'].get('at'))), E(MS['last_try'].get('error') or '')))
        MEAS_HTML.append('<div class="meas"><b>실측</b>%s — %s. 빈 폴더에서 잰 값이라 기록 중앙값과는 다릅니다.</div>' % ((' <span class="dim">(%s에 잰 값%s)</span>' % (E(kat(MS['at'])), (' · 지난 진단에서 이어 씀 · ' + ('지금과 같은 설정' if MS.get('same_config') is True else '<span class="warn">설정이 바뀐 뒤라 지금 값과 다를 수 있음 — 다시 재기 권함</span>' if MS.get('same_config') is False else '잰 때 설정을 알 수 없음(옛 결과)')) if MS.get('kept') else '')) if MS.get('at') else (' <span class="dim">(지난 진단에서 이어 씀 · 잰 때를 모름)</span>' if MS.get('kept') else ''), body))
    for x in MEAS_HTML:
        w(x)

    # 개선안 카드
    def card(no, title, facts, effects, lose, how, alt='', fxk='기대 효과'):
        return ('<div class="opt" id="opt%s"><div class="no">%s</div><div><div class="ot">%s</div>'
                '<div class="row"><span class="k">근거</span><div>%s</div></div>%s'
                '%s%s%s</div></div>') % (no, no, title, facts,
                                         ('<div class="row"><span class="k">%s</span><div class="fx">%s</div></div>' % (fxk, effects)) if effects else '',
                                         ('<div class="row"><span class="k">잃는 것</span><div>%s</div></div>' % lose) if lose else '',
                                         ('<div class="row"><span class="k">되돌리기</span><div>%s</div></div>' % how) if how else '', alt)


    fx = lambda pairs: ' '.join(chip('%s <b>%s</b>' % (a, b), '#fdecdf', '#9a3412') for a, b in pairs if not b.startswith('−0'))
    no = 0
    if big:
        no += 1
        eff1 = ([('첫 답 전 토큰(실측)', '−%d%%' % round(100 * MBIG['saved'] / MS['base']))] if MBIG else []) + [
                (('목록 몫', '%s자 — 상한 때문에 그만큼 줄지 않음' % num(big_chars)) if CAPH else ('세션마다 목록', '−%s자' % num(big_chars))), (('skill·명령 이름', '%d개 목록에서 빠짐(빈자리는 다른 설명이 채움)' % big['entries']) if CAPH else ('skill·명령 이름', '−%d개' % big['entries'])), ('agent 이름', '−%d개' % big['agents']),
                ('MCP 도구 이름', '−%d개' % big['tools']), ('막힘 글이 있는 막힘', '−%s번/%d일' % (num(big['blocks']), S['days'])), ('첫 글이 있는 따로 실행', '−%s번/%d일' % (num(big['autos']), S['days'])),
                ('훅 실행 시간', '−%s/%d일 (합 — 함께 도는 훅을 더해 실제 기다린 시간보다 큼)' % (dur(big['hook_ms']), S['days']))]
        first_auto = next((a['title'] for a in auto if any(_under(f, big_paths) for f in a.get('found_in') or [])), '')
        w(card(str(no), ('%s 플러그인 — 켜 둘지 검토(%d일 %s번 부름)' % (E(big_name), S['days'], num(big['uses']))) if big['uses'] else '%s 플러그인 끄기 (전부)' % E(big_name),
               ' · '.join(x_ for x_ in ('목록 %d개·%s자 실림' % (big['entries'], num(big_chars)),
                   ('훅 %d개 등록 — 이 기간에 돈 것 %d개(실행 %s번)' % (big['hooks'], sum(1 for h in big['hook_list'] if h['runs']['runs']), num(big['hook_runs']))) if big['hooks'] else '',
                   ('막힘 %s번(그 글이 이 플러그인 파일에 있음)' % num(big['blocks'])) if big['blocks'] else '',
                   ('따로 실행 %s번(첫 글이 이 플러그인 파일에 있음)' % num(big['autos'])) if big['autos'] else '',
                   '부른 기록 %s번' % num(big['uses'])) if x_),
               fx(eff1),
               (('끄면 부르던 기능(%s — %d일 %s번)을 쓸 수 없음. 도움이 되면 그대로 두세요. ' % (USED_ITEMS or '부른 기록', S['days'], num(big['uses']))) if big['uses'] else '') +
               ('이 기간에 돈 훅 %d개(등록 %d개 중)의 일 — 실행이 많은 순: %s%s. ' if any(h['runs']['runs'] for h in big['hook_list']) or big['autos'] or big['hooks'] else '%.0s%.0s%.0s%.0s') % (
                   sum(1 for h in big['hook_list'] if h['runs']['runs']), big['hooks'],
                   ', '.join('%s %s번' % (E(_hn(h)), num(h['runs']['runs'])) for h in sorted(big['hook_list'], key=lambda h: -h['runs']['runs'])[:6] if h['runs']['runs']) or '없음',
                   (' · 따로 실행 %s번(첫 글 “%s…”)' % (num(big['autos']), '공유용 — 가림' if SHARE else E(first_auto[:30]))) if big['autos'] else '') +
               '부른 기록이 없는 skill·명령·agent는 기록상 잃는 것이 없음. 다른 플러그인이 기대는지는 기록으로 알 수 없음',
               '다시 켜면 그대로 돌아옴(파일은 남아 있음)',
               ('<div class="row"><span class="k">다른 선택지</span><div><b>막힘 글이 든 파일(%s)을 쓰는 훅만 끄기</b> — 같은 파일을 다른 훅이 불러 쓸 수 있어 줄어드는 막힘 수는 기록으로 확정할 수 없음. '
                '잃는 것: 그 훅의 검사 · 되돌리기: 다시 켜기 · 끄는 방법은 그 플러그인의 안내를 따름</div></div>' % E(gate_hook)) if gate else '',
               fxk='끄면 줄어드는 것' if big['uses'] else '기대 효과'))   # 쓰는 플러그인: 권하는 효과가 아니라 끌 때의 값
    if ie:
        no += 1
        def off_where(x):   # 항목마다 끄는 곳(따라 하다 막히지 않게)
            src = x['source']
            if src.startswith('mcp:claude_ai_') or any('claude.ai에서 받은 플러그인' in n for n in x.get('notes') or []):
                return 'claude.ai 설정 → 연결'
            return '/mcp' if src.startswith('mcp:') else '/plugin'
        rows2 = ''.join('<tr data-src="%s"><td><b>%s</b></td><td class="n">%s</td><td class="n">%s</td><td class="n">부른 기록 0</td><td class="n">%s</td><td><code>%s</code></td><td class="dim">%d/%d 세션에 실림</td></tr>' % (
            E(x['source']), E(src_label(x['source'])), (('%s자' if CAPH else '−%s자') % num(c)) if c else '–', ('−%d개' % t) if t else '–',
            ' · '.join(y for y in (('훅 실행 %s번%s' % (num(sr[0]), '(세션을 열 때마다 한 번 — 세션 시작 수와 같음)' if sr[2] else '')) if sr[0] else '', ('시작 글 넣음 %s번(플러그인 이름이 적힌 기록만)' % num(sr[1])) if sr[1] else '') if y) or '–',
            E(off_where(x)), x['sessions_loaded'], x['sessions']) for (x, c, t), sr in sorted(((e, self_runs(e[0]['source'])) for e in ie), key=lambda r: (-r[0][1], -r[0][2], r[0][0]['source'])))
        w(card(str(no), '실리지만 %d일 동안 안 부른 것 %d개 정리%s' % (S['days'], len(ie), (' (%s%s 위 개선안에)' % (E(big_name), josa(big_name, '은', '는'))) if big and len(ie) != len(idle) else ''),
               '3절 표 — 세션마다 실리지만 Claude가 부르거나 사람이 /명령으로 친 기록 0번. 부르지 않아도 저절로 돈 기록(훅 실행·시작 글 넣음)은 따로 적음',
               fx([(('목록 몫', '%s자 — 상한 때문에 그만큼 줄지 않음' % num(idle_chars)) if CAPH else ('세션마다 목록', '−%s자' % num(idle_chars))), ('MCP 도구 이름', '−%d개' % idle_tools)]) + '<table class="mini"><tr><th></th><th class="n">%s</th>' % ('목록 몫' if CAPH else '목록 글자') + '<th class="n">도구 이름</th><th class="n">부른 기록</th><th class="n">저절로 돈 기록</th><th>끄는 곳</th><th></th></tr>%s</table>' % rows2,
               '그 기능. 저절로 돈 기록이 있는 것은 끄면 그 일도 멈춤. 다른 기기·웹에서 쓰는 것은 기록에 없음',
               '다시 켜거나 다시 연결하면 돌아옴'))
    keepers = sorted(((k, v) for k, v in U0.items() if v), key=lambda kv: -kv[1])[:5]
    kept = [' · '.join('%s %d번' % (E(src_label(k)), v) for k, v in keepers)] if keepers else []
    kept += ['훅 “%s”: 답 %d번 다시 쓰게 함' % ('공유용 — 가림' if SHARE else E(a['title'][:30]), a['count']) for a in answers]
    if kept:
        no += 1
        w(card(str(no), '그대로 두기 — 쓰고 있거나 일하고 있는 것', ' · '.join(kept), '', '', ''))
    w('<div class="dim" style="margin-top:8px">기대 효과는 이 기간 기록을 그대로 빼서 계산한 값입니다(글자·횟수·시간). 끈 뒤 실제로 얼마나 주는지는 끈 설정으로 Claude를 돌려 잴 수 있습니다(실측, 사용량이 조금 듦).</div>')
    _what = '개선안 1·2' if (big and ie) else '개선안 1' if (big or ie) else '할 일'
    PROMPT = ('아래 진단서를 읽고 "요약"의 %s%s 나와 같이 진행해 줘.\n진단서: %s\n- 항목마다 무엇이 바뀌는지와 되돌리는 방법을 먼저 보여 주고, 내가 고른 것만 바꿔.\n- 설정 파일을 고치기 전에 반드시 나에게 물어.' % (_what, josa(_what, '을', '를'), HOME_REPORT))
    if big and big['uses']:
        PROMPT += '\n- 개선안 1의 %s 플러그인은 내가 쓰고 있어. 끄자는 게 아니라 켜 둘지 검토하자는 거야 — 내가 부른 기능이 무엇을 해 주는지 먼저 같이 따져 줘.' % big_name
    if SHARE:
        w('<div class="how" id="how"><b>바꾸는 법</b> — Claude Code에서 <code>/plugin</code>(플러그인 켜기·끄기), <code>/mcp</code>(MCP 서버), claude.ai 연결은 claude.ai 설정. 진단서를 받은 PC가 아니면 그 PC의 Claude Code에서 같은 이름을 찾아 끕니다.</div></div>')
    else:
        w('<div class="how" id="how"><b>바꾸는 법</b> — ① 직접: Claude Code에서 <code>/plugin</code>(플러그인 켜기·끄기), <code>/mcp</code>(MCP 서버) ② Claude에게 맡기기: 아래 글을 복사해 Claude Code에 붙여 넣기'
          '<pre id="ho">%s</pre><button onclick="var b=this;navigator.clipboard.writeText(document.getElementById(\'ho\').innerText).then(function(){b.textContent=\'복사했습니다\'},function(){b.textContent=\'복사하지 못했습니다 — 글을 직접 골라 복사하세요\'})">복사</button></div></div>' % E(PROMPT))

    # ── 내 문서 분석: 사분면 · 기계 분석(매번 실리는 양·조건부 규칙·같은 내용) · Claude 제안(인용 확인됨)
    CT = r.get('content') or {'docs': [], 'dups': []}
    RV = r.get('review')
    DOCS = CT['docs']
    PRJ = sorted((q['cwd'] for q in T['projects']), key=len, reverse=True)
    CFG = os.path.normpath(r['read']['config'])       # 진단한 설정 폴더(--config로 바뀔 수 있음)


    _enc = lambda c: re.sub(r'[^A-Za-z0-9]', '-', c)
    CWD_ENC = {_enc(str(c).rstrip('/')): os.path.basename(str(c).rstrip('/')) for c in list(PRJ) + list(S.get('cwds') or []) + list(S.get('session_cwds') or []) if isinstance(c, str)}
    HOME_ENC = _enc(HOME) + '-'

    def memname(enc):
        """기억 폴더(-Users-이름-work-shop-api)를 실제 작업 폴더 이름(shop-api)으로 — 마지막 "-" 조각만 쓰면 *-api가 하나로 합쳐짐"""
        if SHARE and hide_projects:
            return enc                      # 이미 "프로젝트 A" 꼴
        if enc in CWD_ENC:
            return CWD_ENC[enc] or '~'
        return enc[len(HOME_ENC):] if enc.startswith(HOME_ENC) else (enc.strip('-') or enc)

    def plabel(p):
        """같은 이름 파일을 구별하는 짧은 이름: 프로젝트 폴더 이름 + 그 안 경로, 기억은 기억·프로젝트, 계정은 설정 폴더 기준"""
        m = re.match(re.escape(CFG) + r'/projects/([^/]+)/memory/(.+)', p)
        if m:
            return '기억·%s/%s' % (memname(m.group(1)), m.group(2))
        if p.startswith(CFG + '/'):
            return short(CFG) + '/' + os.path.relpath(p, CFG)
        for c in PRJ:
            if p.startswith(c.rstrip('/') + '/'):
                return os.path.basename(c.rstrip('/')) + '/' + os.path.relpath(p, c)
        return tail(p, 3)

    def area_of(p):
        m = re.match(re.escape(CFG) + r'/projects/([^/]+)/memory/', p)
        if m:
            return '기억 · ' + memname(m.group(1))
        if p.startswith(CFG + '/'):
            return '계정(%s)' % short(CFG)
        for c in PRJ:
            if p.startswith(c.rstrip('/') + '/'):
                return tail(c, 2)
        return tail(os.path.dirname(p), 2)


    AREAS = {}
    QD = [d for d in DOCS if d['load'] == 'always' or d['kind'] == '기억']      # 사분면은 매번 실리는 문서와 기억만(기준 B7)
    ONDEM = [d for d in DOCS if d not in QD and d['load'] == 'on_demand']      # skill·agent·명령: 부를 때 본문을 읽음
    for d in QD:
        a = AREAS.setdefault(area_of(d['path']), dict(n=0, chars=0, always=0))
        a['n'] += 1
        a['chars'] += d['chars'] - d.get('comment_chars', 0)
        a['always'] += (d['chars'] - d.get('comment_chars', 0)) if d['load'] == 'always' else 0
    tot_docs = len(DOCS)
    tot_always = sum(a['always'] for a in AREAS.values())
    DEFER = []
    w('\x00SEC:docs')
    w('<h2 id="docs">내 문서 분석 <small>지시 문서·규칙·기억·내 skill %d개 — 어떻게 고치면 좋아지나</small></h2><div class="card">' % tot_docs)
    w('<div class="dim" style="margin-bottom:8px">문서가 많거나 적은 것, 길거나 짧은 것 자체는 좋고 나쁨이 아닙니다. 보는 것은 세 가지입니다 — ① <b>매번 실리는 글</b>이 얼마인가(세션마다 읽음) ② <b>같은 내용이 여러 곳</b>에 있나(고칠 때 어긋남) ③ <b>특정 작업에만 필요한 내용</b>이 매번 실리나(skill로 옮기면 필요할 때만 읽음).</div>')
    # 사분면 산점도
    xs = [a['n'] for a in AREAS.values()]
    ys = [a['chars'] / a['n'] for a in AREAS.values()]
    mx_x, mx_y = max(xs + [1]), max(ys + [1])
    mdx, mdy = statistics.median(xs) if xs else 0, statistics.median(ys) if ys else 0
    PW, PH, PL, PB = 620, 300, 56, 36
    sx = lambda v: PL + (PW - PL - 110) * v / (mx_x * 1.05)
    import math
    LY0, LY1 = 2.0, math.log10(max(mx_y, 1000)) + 0.15          # 세로축: 문서당 글자, 로그 눈금(100자~)
    sy = lambda v: PH - PB - (PH - PB - 14) * (math.log10(max(v, 100)) - LY0) / (LY1 - LY0)
    svg = ['<svg viewBox="0 0 %d %d" style="width:100%%;max-width:%dpx;height:auto" role="img">' % (PW, PH, PW)]
    svg.append('<line x1="%.1f" y1="10" x2="%.1f" y2="%d" stroke="#d5d9e0" stroke-dasharray="4 4"/><line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#d5d9e0" stroke-dasharray="4 4"/>' % (sx(mdx), sx(mdx), PH - PB, PL, sy(mdy), PW - 20, sy(mdy)))
    for tx, ty, lab in ((PL + 6, 22, '적고 길다'), (PW - 110, 22, '많고 길다'), (PL + 6, PH - PB - 8, '적고 짧다'), (PW - 110, PH - PB - 8, '많고 짧다')):
        svg.append('<text x="%d" y="%d" font-size="11" fill="#6b7280">%s</text>' % (tx, ty, lab))
    svg.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#c3c8d0"/><line x1="%d" y1="10" x2="%d" y2="%d" stroke="#c3c8d0"/>' % (PL, PH - PB, PW - 20, PH - PB, PL, PL, PH - PB))
    svg.append('<text x="%d" y="%d" font-size="11" fill="#5b6270">문서 수 →</text><text x="6" y="16" font-size="11" fill="#5b6270">문서당 글자</text>' % (PW - 90, PH - 10))
    for t in (100, 1000, 10000, 100000):
        if math.log10(t) <= LY1:
            svg.append('<text x="%d" y="%.1f" font-size="10" fill="#6b7280" text-anchor="end">%s</text>' % (PL - 6, sy(t) + 3, num(t)))
    for t in range(0, int(mx_x * 1.1) + 1, 5):
        svg.append('<text x="%.1f" y="%d" font-size="10" fill="#6b7280" text-anchor="middle">%d</text>' % (sx(t), PH - PB + 14, t))
    mxa = max([a['always'] for a in AREAS.values()] + [1])
    LABELS = []
    for nm, a in sorted(AREAS.items(), key=lambda kv: -kv[1]['always']):
        x, y = sx(a['n']), sy(a['chars'] / a['n'])
        rr = 5 + 13 * (a['always'] / mxa) ** 0.5
        col = '#c2410c' if a['always'] else '#1b64be'
        svg.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s" fill-opacity=".75" stroke="#fff" stroke-width="2"><title>%s — 문서 %d개 · 문서당 %s자 · 매번 실리는 글 %s자</title></circle>'
                   % (x, y, rr, col, E(nm), a['n'], num(round(a['chars'] / a['n'])), num(a['always'])))
        placed = [pp for pp in LABELS if abs(pp[0] - x) < 120 and abs(pp[1] - y) < 13]
        if not placed:
            LABELS.append((x, y))
            svg.append('<text x="%.1f" y="%.1f" font-size="11" fill="#191919">%s</text>' % (x + rr + 3, y + 4, E(nm)))
    svg.append('</svg>')
    QUAD = len(AREAS) >= QUAD_MIN   # 점 한두 개로는 "많다·적다"를 견줄 것이 없다(중앙값이 곧 그 점) — 표만
    w('<div class="quad" style="--pw:%dpx">%s<div>' % (PW, ''.join(svg)) if QUAD else '<div><div>')   # 좁으면 그림 아래로 설명(가로로 넘치지 않게)
    if QUAD:
        w('<div class="legend"><span><i style="background:#c2410c"></i>매번 실리는 글이 있는 곳(원 크기 = 그 양)</span><span><i style="background:#1b64be"></i>기억만 있는 곳(필요할 때 읽힘)</span></div>')
    w('<table class="mini"><tr><th>곳</th><th class="n">문서</th><th class="n">문서당</th><th class="n">매번 실림</th></tr>%s</table>' % ''.join(
        '<tr><td>%s</td><td class="n">%d</td><td class="n">%s자</td><td class="n">%s</td></tr>' % (E(nm), a['n'], num(round(a['chars'] / a['n'])), ('%s자' % num(a['always'])) if a['always'] else '–')
        for nm, a in sorted(AREAS.items(), key=lambda kv: (-kv[1]['always'], -kv[1]['n']))))
    if ONDEM:
        orow = ''.join('<tr data-doc="%s"><td class="mono" title="%s">%s</td><td>%s</td><td class="n">%s자</td><td>%s</td></tr>' % (
            E(d['path']), E(d['path']), E(plabel(d['path'])), E(d['kind'] or ''), num(d['chars']), tag(origin(d['path'])) if d['path'] in F else tag('none'))
            for d in sorted(ONDEM, key=lambda d: -d['chars']))
        DEFER.append('<details class="more"><summary>부를 때 읽는 skill·agent·명령 %d개 — 사분면에서 뺀 것(부를 때만 본문을 읽음)</summary><table><tr><th>문서</th><th>종류</th><th class="n">크기</th><th>만든 곳</th></tr>%s</table></details>' % (len(ONDEM), orow))
    w('</div></div>' if not QUAD else '<div class="dim">네 칸 읽는 법 — <b>많고 짧다</b>: 잘게 나뉨(색인이 길어지고 같은 말이 흩어지기 쉬움) · <b>적고 길다</b>: 한 파일에 몰림(특정 작업용 절차가 매번 실리기 쉬움) · <b>많고 길다</b>: 둘 다 살펴볼 곳 · <b>적고 짧다</b>: 가벼움. 점선은 이 PC의 중앙값, 세로축은 로그 눈금. 이름이 겹치는 점은 마우스를 올리면 보입니다.</div></div></div>')

    for x in DEFER:
        w(x)
    # 기계 분석: 매번 실리는 문서
    alw = sorted((d for d in DOCS if d['load'] == 'always'), key=lambda d: -d['chars'])
    mxc = max([d['chars'] for d in alw] + [1])
    rows = []
    for d in alw:
        body = d['chars'] - d.get('comment_chars', 0)
        rows.append('<tr><td class="mono" title="%s">%s</td><td style="white-space:nowrap"><svg width="200" height="12"><rect width="%.1f" height="12" rx="3" fill="#1b64be"><title>실리는 글</title></rect><rect width="%.1f" height="12" rx="3" fill="#c2410c"><title>"~할 때" 조건부 규칙</title></rect></svg></td><td class="n">%s자</td><td class="n">%s</td><td class="dim">%s</td></tr>' % (
            E(d['path']), E(plabel(d['path'])), 200 * body / mxc, 200 * d['cond_chars'] / mxc, num(body),
            ('%d줄 · %s자' % (d['cond_units'], num(d['cond_chars']))) if d['cond_units'] else '–', ('주석 %s자는 안 실림' % num(d['comment_chars'])) if d.get('comment_chars') else ''))
    w('<h3 style="margin-top:16px">매번 실리는 문서 %d개 — 합 %s자 <small class="dim">(여러 폴더의 합 — 한 세션은 그 폴더의 것만 읽음, 세션당 중앙값 %s자%s)</small></h3>' % (
        len(alw), num(sum(d['chars'] - d.get('comment_chars', 0) for d in alw)), num(Z.get('doc_chars_median') or 0), DOC_MAX))
    w('<table><tr><th>문서</th><th><span style="color:#1b64be">■</span> 실리는 글 <span style="color:#c2410c">■</span> 그중 "~할 때" 규칙</th><th class="n">실리는 글</th><th class="n">"~할 때" 규칙</th><th></th></tr>%s</table>' % ''.join(rows))
    nl = sorted(d['path'] for d in DOCS if d['load'] == 'not_loaded')
    if nl:
        w('<div class="dim" style="margin:4px 0">이 기간 사람 세션에 실린 기록이 없는 기억 색인 %d개("매번 실림"에서 뺌 — 그 폴더에서 세션을 열지 않았거나 자동 기억이 꺼졌을 수 있음): %s</div>' % (len(nl), ', '.join(E(plabel(p)) for p in nl)))
    w('<div class="dim">"~할 때" 규칙은 특정 작업 때만 필요한 규칙일 수 있습니다 — 많으면 skill이나 경로 조건부 규칙(paths)으로 옮길 후보입니다. HTML 주석은 Claude에게 실리지 않습니다(기록에서 확인).</div>')

    # 기계 분석: 같은 내용 여러 곳
    real = [g for g in CT['dups'] if not g['copies'] and not (g['one_file'] and g['kind'] == 'similar')]
    cop = [g for g in CT['dups'] if g['copies']]
    byfiles = {}
    for g in real:
        key = tuple(sorted({i['path'] for i in g['items']}))
        byfiles.setdefault(key, []).append(g)
    grows = []
    for key, gs in sorted(byfiles.items(), key=lambda kv: -len(kv[1]))[:12]:
        grows.append('<tr><td>%s</td><td class="n">%d줄</td><td class="dim">%s</td></tr>' % (
            '<br>'.join('<span class="mono">%s</span>' % E(tail(p, 3)) for p in key), len(gs), ('(공유용 — 문서 내용 가림)' if SHARE else E(' / '.join(g['items'][0]['text'][:40] for g in gs[:2])) + (' …' if len(gs) > 2 else ''))))
    real_x = [g for g in real if not g['one_file']]   # 여러 파일에 걸친 묶음(고칠 때 어긋나는 것) — 한 파일 안 반복은 틀·목록인 경우가 많아 따로
    w('<h3 style="margin-top:16px">같은 줄이 여러 번 — 여러 파일에 걸친 %d묶음 · 한 파일 안 반복 %d묶음 <small class="dim">(기호·띄어쓰기·번호만 다른 줄)</small></h3>' % (len(real_x), len(real) - len(real_x)))
    w('<table><tr><th>같은 줄이 있는 파일들</th><th class="n">겹친 줄</th><th>예</th></tr>%s</table>' % ''.join(grows))
    w('<div class="dim">같은 줄만 찾고, 띄어쓰기와 기호를 뺀 글자가 규칙 파일은 %d자, 그 밖의 문서는 %d자보다 짧은 줄은 세지 않습니다(' % (__import__('structure').RULE_SAME_MIN, __import__('diagnose').UNIT_MIN) + '뜻이 비슷한 것은 아래 Claude 분석). 같은 저장소의 다른 작업 폴더에 있는 사본 %d묶음은 중복으로 세지 않았습니다.%s</div>' % (len(cop), (' 이 중 %d묶음은 따로 여는 프로젝트끼리 같은 줄이라 그대로 둬도 됩니다 — 한쪽에서 지우면 그 프로젝트에서는 규칙이 사라집니다. 모든 프로젝트에 쓰는 규칙이면 계정 공통 파일(~/.claude/CLAUDE.md)로 옮기세요.' % sum(1 for g in real_x if g.get('apart'))) if any(g.get('apart') for g in real_x) else ''))

    # Claude 제안
    TYPEK = {'to_account': ('계정 공통으로', '#1b64be'), 'merge': ('합치기', '#0e7490'), 'to_skill': ('skill로 옮기기', '#00664f'),
             'shorten': ('줄이기', '#c2410c'), 'move': ('옮기기·이름 바꾸기', '#5b6270'), 'conflict': ('어긋남', '#c2410c'), 'other': ('기타', '#5b6270')}
    DM = {d['path']: d for d in DOCS}
    if RV and RV.get('suggestions'):
        sg = RV['suggestions']
        cnt = Counter(s['type'] for s in sg)
        kept = bool(RV.get('kept'))
        rc = RV.get('recheck') or {}
        w('<h3 style="margin-top:18px">Claude 내용 분석 — 제안 %d개 %s%s</h3>' % (len(sg), (' <span class="dim" style="font-weight:400">%s에 받은 제안%s</span>' % (E(kat(RV['at'])), ' · 지난 진단에서 이어 씀' if kept else '')) if RV.get('at') else '', ' '.join(chip('%s %d' % (TYPEK.get(k, TYPEK['other'])[0], v), '#f0f2f5') for k, v in cnt.most_common())))
        if RV.get('last_try'):
            w('<div class="notice">마지막으로 다시 받으려던 내용 분석(%s)은 실패했습니다: %s. 아래는 %s에 받은 제안입니다.</div>' % (E(kat(RV['last_try'].get('at'))), E(RV['last_try'].get('error') or ''), E(kat(RV.get('at')) or '앞서')))
        if kept:
            w('<div class="notice">받은 뒤 문서가 바뀌었을 수 있어, 근거 인용을 지금 파일로 다시 확인했습니다: <b>%d개 중 %d개</b>가 지금도 있습니다.%s 파일 크기·실리는 방식은 지금 값입니다.</div>'
              % (rc.get('total', 0), rc.get('now', 0), ' <b>받은 뒤 문서가 바뀌었습니다 — 다시 분석을 권합니다.</b>' if rc.get('now', 0) < rc.get('total', 0) else ''))
        w('<div class="dim" style="margin-bottom:6px">Claude가 문서를 읽고 낸 제안입니다. <b>%s 제안 내용의 옳고 그름은 확인하지 않았으니 바꾸기 전에 직접 확인하세요.</b> <span class="warn">주의: "계정 공통으로" 옮기는 계정 지시 문서(~/.claude/CLAUDE.md)는 모든 프로젝트의 모든 세션에 실립니다 — 옮긴 글만큼 매번 실리는 글이 늘 수 있습니다.</span> (없는 인용 %d개는 버림). "기대 효과"의 글자 수는 Claude 어림이고, 파일 크기·실리는 방식은 진단이 잰 값입니다.%s</div>'
          % ('받을 때 근거 인용이 그 파일에 있는지 확인했고, 지금 파일로 다시 본 결과를 ✓·✗로 표시했습니다.' if kept else '근거 인용은 모두 그 파일에 실제로 있는지 확인했습니다.', RV.get('dropped_quotes', 0), (' 너무 커서 보내지 않은 문서 %d개: %s.' % (len(RV.get('skipped') or []), ', '.join(E(tail(p, 3)) for p in RV.get('skipped') or []))) if RV.get('skipped') else ''))
        order = ['to_account', 'to_skill', 'merge', 'conflict', 'move', 'shorten', 'other']
        for s in sorted(sg, key=lambda s: order.index(s['type']) if s['type'] in order else 9):
            lab, col = TYPEK.get(s['type'], TYPEK['other'])
            fs = sorted({q['file'] for q in s['quotes']})
            facts = ' · '.join('%s 실리는 글 %s자(%s)' % (E(plabel(f)), num(DM[f]['chars'] - DM[f].get('comment_chars', 0)), {'always': '매번 실림', 'on_demand': '필요할 때', 'conditional': '조건부', 'not_loaded': '이 기간 사람 세션에 실린 기록 없음'}.get(DM[f]['load'], '실리는 방식 모름')) for f in fs if f in DM)
            quotes = ''.join('<li><span class="mono dim">%s</span> “%s” %s</li>' % (E(plabel(q['file'])), E(q['text'][:90] + ('…' if len(q['text']) > 90 else '')),
                             '<span class="warn">✗ 지금 파일에 없음</span>' if q.get('now') is False else '<span style="color:#1a7f37">✓</span>') for q in s['quotes'][:4])
            if SHARE:   # 공유용: 제안 종류와 대상 파일만(Claude가 쓴 글과 문서 인용에는 내 문서 내용이 들어 있음)
                SH['quotes'] += len(s['quotes'])
                w('<details class="sg"><summary>%s <b>%s 제안</b></summary><div class="row"><span class="k">대상 파일</span><div class="dim">%s</div></div><div class="dim">공유용에서는 제안 글과 근거 인용(내 문서 내용)을 가렸습니다.</div></details>' % (chip(lab, col, '#fff'), E(lab), facts))
                continue
            w('<details class="sg"><summary>%s <b>%s</b></summary><div class="row"><span class="k">왜</span><div>%s</div></div><div class="row"><span class="k">어떻게</span><div>%s</div></div>'
              '<div class="row"><span class="k">기대 효과</span><div>%s <span class="dim">(Claude 어림)</span>%s</div></div>'
              '<div class="row"><span class="k">잃는 것</span><div>%s</div></div><div class="row"><span class="k">되돌리기</span><div>%s</div></div>'
              '<div class="row"><span class="k">대상 파일</span><div class="dim">%s</div></div><div class="row"><span class="k">근거 인용</span><ul style="margin:0;padding-left:16px">%s</ul></div></details>'
              % (chip(lab, col, '#fff'), E(s['title']), E(s['why']), E(s['change']), E(s['effect']),
                 ' <span class="warn">— 계정 지시 문서는 모든 세션에 실림(위 주의)</span>' if s['type'] == 'to_account' else '',
                 E(s.get('lose') or '') or '<span class="dim">Claude가 적지 않음</span>', E(s.get('undo') or '') or '<span class="dim">Claude가 적지 않음</span>', facts, quotes))
    elif RV is not None and RV.get('last_try'):
        w('<div class="dim">다시 받으려던 내용 분석(%s)이 실패했습니다: %s.%s</div>' % (E(kat(RV['last_try'].get('at'))), E(RV['last_try'].get('error') or ''),
          (' 앞서 %s에 받은 내용 분석에는 제안이 없었습니다.' % E(kat(RV['at']))) if RV.get('at') and not RV.get('error') else ''))
    elif RV is not None:
        w('<div class="dim">Claude 내용 분석을 돌렸지만%s 제안을 받지 못했습니다(%s).</div>' % ((' (%s)' % E(kat(RV['at']))) if RV.get('at') else '', E(RV.get('error') or '제안 없음')))
    else:
        w('<div class="how"><b>뜻이 같은 내용·옮길 곳까지 보려면</b> — Claude 내용 분석을 켜세요(내 문서 %d개를 Claude에게 한 번 보내 제안을 받음, 사용량이 듦). 영어·한국어로 다르게 적힌 같은 규칙처럼 글자 비교로는 못 찾는 것을 찾습니다.</div>' % tot_docs)
    w('</div>')

    # ── 1. 구조
    mine = [p for v in acc['kinds'].values() for p in v] + [p for q in T['projects'] if not q['program_only'] for p in q['chain'] + [y for v in q['kinds'].values() for y in v]]
    mem = [p for p, x in F.items() if x.get('kind') == '기억']
    allmine = sorted(set(mine + mem))
    oc = counts_of(allmine)
    w('\x00SEC:s1')
    w('<h2 id="s1">1. 구조 <small>무엇이 어디에 있고, 누가 만들었나</small></h2>')
    w('<div class="legend">%s<span>· AI 기록은 %s 이후 대화 기록, git은 커밋 기록</span></div>' % (''.join('<span><i style="background:%s"></i>%s %d</span>' % (c, n, oc.get(k, 0)) for k, n, c in ORIG), EARLY))
    w('<div class="grid2"><div class="card"><h3>폴더 구조 <span class="dim">— 눌러서 파일 보기</span></h3>')
    acc_paths = [p for v in acc['kinds'].values() for p in v]
    w(node(short(acc['root']), '계정 전체', acc_paths, acc['root'], extra='<div class="dim pad">설정 훅 %d개 · 아래 4절</div>' % acc['hooks'] if acc['hooks'] else ''))
    memdir = lambda x: '(홈)' if x == '-' else x[2:] if x.startswith('--') else x   # 공유용: 가린 기억 폴더 이름
    groups = {}
    for p in mem:
        groups.setdefault(os.path.dirname(p), []).append(p)
    inner = ''.join('<div class="indent">%s</div>' % node(E(memdir(os.path.basename(os.path.dirname(d))) if SHARE else os.path.basename(os.path.dirname(d)).replace('-Users-' + os.path.basename(HOME) + '-', '').replace('-Users-' + os.path.basename(HOME), '(홈)')), '', v, d) for d, v in sorted(groups.items(), key=lambda x: -len(x[1])))
    w('<details class="node"><summary><span class="nm">%s/projects/*/memory</span><span class="sub">기억 %d곳</span>%s<span class="cnt">%d</span></summary>%s</details>'
      % (short(acc['root']), len(groups), stack_bar(counts_of(mem)), len(mem), inner))
    person_paths, prog = set(), []
    for q in T['projects']:
        paths = q['chain'] + [y for v in q['kinds'].values() for y in v]
        sub = ('세션 %d' % q['sessions']) + (' · 훅 %d' % q['hooks'] if q['hooks'] else '')
        if q['program_only']:
            if not (set(paths) <= person_paths and not q['hooks'] and not q['mcp']):
                prog.append(node(E(tail(q['cwd'])), '훅 %d' % q['hooks'] if q['hooks'] else '', paths, q['cwd'], full=q['cwd']))
            continue
        person_paths |= set(paths)
        w(node('~ (홈)' if q['cwd'] == HOME else E(tail(q['cwd'])), sub, paths, q['cwd'], full=q['cwd']))
    if prog:
        w('<details class="node"><summary><span class="nm">프로그램 세션만 연 폴더</span><span class="sub">%d곳</span><svg width="220" height="12"></svg><span class="cnt"></span></summary><div class="indent">%s</div></details>' % (len(prog), ''.join(prog)))
    w('<div class="dim" style="margin-top:6px">플러그인 %d개는 받은 것이라 아래 막대와 4절에</div></div>' % len(on))

    # 오른쪽: 세션마다 뜨는 목록 출처별
    LS_ = Z.get('list_sessions') or 0
    rows = sorted([(k[7:] if k.startswith('plugin:') else '계정·프로젝트·기본', v['skills'], ('%d/%d 세션' % (v.get('sessions', LS_), LS_)) if LS_ and v.get('sessions', LS_) < LS_ else '') for k, v in PS.items() if v['skills']], key=lambda x: -x[1])
    w('<div class="card"><h3>세션마다 Claude에게 뜨는 skill·명령 %d개 — 어디서 오나</h3>%s' % (Z.get('skills_median') or 0, hbars(rows[:9], w=560)))
    if len(rows) > 9:
        w('<div class="dim">그 밖 %d곳 %d개</div>' % (len(rows) - 9, sum(v for _, v, _ in rows[9:])))
    w('<div class="dim" style="margin-top:8px">세션 시작 목록 기록에서 셈 — 막대는 실린 세션에서의 가운데 값이라, 일부 세션에만 실린 출처는 "n/N 세션"을 붙였습니다(위 개수는 모든 세션의 가운데 값). 목록 글은 약 %s자, 지시 문서(CLAUDE.md 등)는 세션당 %s개·약 %s자%s.</div></div></div>'
      % (num(Z.get('skill_chars_median') or 0), Z.get('docs_median') or 0, num(Z.get('doc_chars_median') or 0), DOC_MAX))

    # ── 2. 문제가 된 것
    w('\x00SEC:s2')
    w('<h2 id="s2">2. 훅 차단·재작업 <small>기록에서 센 횟수</small></h2><div class="card">')
    if not (blocks or answers or auto):
        w('<div class="dim">없습니다 — 이 기간에 훅이 막거나 다시 하게 한 기록이 없습니다.</div>')
    for b in blocks:
        where = ('<span class="mono">%s</span>' % short(b['found_in'][0])) if b['found_in'] else ('앞부분이 <span class="mono">%s</span>에' % short(b['found_prefix_in'][0]) if b.get('found_prefix_in') else '글이 든 파일 못 찾음')
        w('<div class="prob"><div class="n">%d<small>번 막음</small></div><div><b>“%s”</b><div class="dim">글이 든 파일: %s</div><div class="chips">%s</div>'
          % (b['count'], '(공유용 — 훅이 낸 글 가림)' if SHARE else E(b['title']), where, ''.join('<span class="chip">%s %d</span>' % (E(t), n) for t, n in b['by_tool'])))
        if SHARE:
            SH['commands'] += len(b['recent'][:8])
        w('<details class="more"><summary>최근 막힌 때 · 걸리게 등록된 훅</summary><table>%s</table><div class="dim">등록된 훅(이 중 하나라고 단정 안 함): %s</div></details></div></div>'
          % (''.join('<tr><td class="dim">%s</td><td>%s</td><td class="mono">%s</td></tr>' % (E(x[0][:16].replace('T', ' ')), E(x[2]), '<span class="dim">(공유용 — 명령 원문 가림)</span>' if SHARE else E(x[3][:60])) for x in b['recent'][:8]),
             E(', '.join(x.replace('plugin:', '').replace('설정:' + HOME, '~').replace('설정:', '') for x in b['registered']))))
    for a in answers:
        w('<div class="prob"><div class="n">%d<small>번 다시 씀</small></div><div><b>“%s”</b> <span class="dim">답을 끝내려 할 때</span><div class="dim">예: %s</div><div class="dim">이름이 든 파일: <span class="mono">%s</span></div></div></div>'
          % (a['count'], '(공유용 — 훅이 낸 글 가림)' if SHARE else E(a['title']), '(공유용 — 가림)' if SHARE else E(a['sample']), ', '.join(short(f) for f in a['found_in']) or '못 찾음'))
    for a in auto:
        w('<div class="prob"><div class="n">%d<small>번 따로 실행</small></div><div><b>프로그램이 Claude를 따로 띄움</b> <span class="dim">— 사용량이 듦</span><div class="dim">첫 글 “%s…” · 든 파일: <span class="mono">%s</span></div></div></div>'
          % (a['count'], '(공유용 — 가림)' if SHARE else E(a['title'][:34]), ', '.join(short(f) for f in a['found_in']) or '못 찾음'))
    w('</div>')

    # ── 3. 실리지만 안 부른 것
    w('\x00SEC:s3')
    w('<h2 id="s3">3. 미사용 항목(최근 %d일) <small>%d개 — 몇 세션에 실렸는지는 표에</small></h2><div class="card">' % (S['days'], len(idle)))
    UNKNOWN3 = not (S.get('coverage') or {}).get('listings', 1)
    outs = [y for x in r['rx'] if x['kind'] == 'outside_tools' for y in x.get('items') or []]
    if outs:
        w('<div class="dim" style="margin-bottom:8px">이 밖에 <b>설정 밖 도구 %d개</b>도 실렸지만 부른 기록이 없습니다: %s. Claude 앱이나 다른 플러그인이 넣은 것이라 끄는 곳을 몰라 위 셈과 개선안에서는 뺐습니다.</div>'
          % (len(outs), ', '.join('%s(%d세션)' % (E(y['source'].split(':', 1)[1]), y.get('sessions_loaded') or 0) for y in outs)))
    if not idle:
        w('<div class="dim">%s</div>' % ('확인 못 함 — 시작 목록이 기록에 없습니다.' if UNKNOWN3 else '없습니다 — 실린 플러그인·연결은 모두 부른 기록이 있습니다.'))
    w('<table><tr><th>이름</th><th>실린 세션</th><th>목록 몫</th><th>MCP 도구 이름</th><th>참고할 사실</th></tr>' if idle else '')
    for x in idle:
        n = x['source'].split(':', 1)[1]
        n = ('claude.ai ' + n[len('claude_ai_'):].replace('_', ' ')) if n.startswith('claude_ai_') else n
        kind = 'MCP' if x['source'].startswith('mcp:') else '플러그인'
        frac = x['sessions_loaded'] / max(1, x['sessions'])
        facts = x['facts'][:2]
        c_, t_ = idle_effect(x)
        w('<tr><td><b>%s</b> <span class="dim">%s</span></td><td style="white-space:nowrap">%s <span class="dim">%d/%d</span></td><td class="n">%s</td><td class="n">%s</td><td class="dim">%s</td></tr>'
          % (E(n), kind, squares(x['sessions_loaded'], x['sessions']) if x['sessions'] <= 40 else '<svg width="90" height="10"><rect width="90" height="10" rx="3" fill="#eef0f3"/><rect width="%.1f" height="10" rx="3" fill="#1b64be"/></svg>' % (90 * frac),
             x['sessions_loaded'], x['sessions'], ('%s자' % num(c_)) if c_ else '–', ('%d개' % t_) if t_ else '–', E(' · '.join(brief(f) for f in facts)) or '흔적 없음'))
    w(('</table>' if idle else '') + '<div class="dim" style="margin-top:6px">0번이어도 훅처럼 부르지 않고 도는 기능이 있을 수 있고, 다른 기기·웹에서 쓸 수 있습니다.</div></div>')

    # ── 4. 자세히(접음): 플러그인 · 실린 지시 문서 · 훅. 요약 줄에 핵심 숫자, 펼치면 이름표 붙은 표
    w('\x00SEC:s4')
    w('<h2 id="s4">4. 세부 내역 <small>펼쳐서 하나씩 보기</small></h2><div class="foot">')


    def chip(t, c='#f0f2f5', ink='var(--ink)'):
        return '<span class="chip" style="background:%s;color:%s">%s</span>' % (c, ink, t)


    def mbar(v, mx, w=70, color='#1b64be'):
        return '<svg width="%d" height="10"><rect width="%d" height="10" rx="3" fill="#eef0f3"/><rect width="%.1f" height="10" rx="3" fill="%s"/></svg>' % (w, w, max(2 if v else 0, w * v / (mx or 1)), color)


    def dur(ms):
        s = ms / 1000
        return '%d초' % round(s) if s < 90 else ('%d분' % round(s / 60) if s < 5400 else '%.1f시간' % (s / 3600))


    # 4-1. 플러그인
    USES = S.get('uses') or {}
    allp = sorted(T['plugins'], key=lambda p: (not p['on'], -sum(p['kinds'].values())))
    synced = [(k[len('plugin:'):], v) for k, v in PS.items() if k.startswith('plugin:') and k[len('plugin:'):] not in {p['name'] for p in T['plugins']}]
    mx_list = max([(PS.get('plugin:' + p['name']) or {}).get('skills', 0) for p in allp] + [1])
    prow = []
    for p in allp:
        k = p['kinds']
        lst = (PS.get('plugin:' + p['name']) or {}).get('skills', 0)
        used = USES.get('plugin:' + p['name'], 0)
        cell = lambda n: '<td class="n">%s</td>' % (n if n else '<span class="dim">–</span>')
        prow.append('<tr><td><b>%s</b></td><td>%s</td>%s%s%s%s%s<td class="n" style="white-space:nowrap">%s %d</td><td class="n">%s</td><td>%s</td></tr>' % (
            E(p['name']), chip('켜짐', '#e3f5e9', '#146c2e') if p['on'] else (chip('알 수 없음', '#fff4e5', '#9a4a10') if p['on'] is None else chip('%s에서만 켜짐' % ', '.join(os.path.basename(d_) for d_ in p['only']), '#fff4e5', '#9a4a10') if p.get('only') else chip('꺼짐')),
            cell(k.get('skill', 0)), cell(k.get('명령', 0)), cell(k.get('agent', 0)), cell(p['hooks']), cell(p['mcp']),
            mbar(lst, mx_list), lst, ('%d번' % used) if used else '<span class="dim">0번</span>',
            '<details><summary class="dim">파일</summary><div class="mono" style="column-width:240px">%s</div></details>' % ('<br>'.join(E(x) for x in [y for v in p['files'].values() for y in v][:30])
                + ('<br><span class="dim">외 %d개</span>' % (sum(len(v) for v in p['files'].values()) - 30) if sum(len(v) for v in p['files'].values()) > 30 else ''))))
    for n, v in sorted(synced, key=lambda x: -x[1]['skills']):
        used = USES.get('plugin:' + n, 0)
        prow.append('<tr><td><b>%s</b></td><td>%s</td><td class="n" colspan="5"><span class="dim">claude.ai에서 받은 플러그인(설치 기록 밖)</span></td><td class="n" style="white-space:nowrap">%s %d</td><td class="n">%s</td><td></td></tr>' % (
            E(n), chip('claude.ai 연결', '#e6f0fb', '#1d5fa8'), mbar(v['skills'], mx_list), v['skills'], ('%d번' % used) if used else '<span class="dim">0번</span>'))
    non = sum(1 for p in allp if p['on'])
    tot_sk = sum(p['kinds'].get('skill', 0) for p in allp if p['on'])
    w('<details><summary>플러그인 총 %d개 %s %s %s</summary>' % (len(allp) + len(synced), chip('켜짐 %d' % non, '#e3f5e9', '#146c2e'), chip('꺼짐 %d' % (len(allp) - non)),
                                                               chip('claude.ai 연결 %d' % len(synced), '#e6f0fb', '#1d5fa8') if synced else ''))
    w('<div class="dim" style="margin:6px 0">디스크에 든 것(skill·명령·agent·훅·MCP 수) · 세션마다 Claude 목록에 뜨는 수 · 최근 %d일 동안 Claude가 부르거나 사람이 /명령으로 친 횟수</div>' % S['days'])
    w('<div class="tw"><table class="pt"><tr><th>플러그인</th><th>상태</th><th class="n">skill</th><th class="n">명령</th><th class="n">agent</th><th class="n">훅</th><th class="n">MCP</th><th class="n">목록에 뜸</th><th class="n">%d일 부름</th><th></th></tr>%s</table></div>' % (S['days'], ''.join(prow)))
    w('<div class="dim">목록에 뜨는 수가 디스크보다 적으면: 사람만 /명령으로 부르게 한 skill이거나 이름이 겹친 것. 부름 0번이어도 훅처럼 부르지 않고 도는 기능이 있을 수 있음.</div></details>')

    # 4-2. MCP 서버: 설정된 것(사용자·프로젝트·플러그인·claude.ai 연결) + 설정 파일 밖에서 붙은 것
    NS = S['sessions']
    ML = T.get('mcp_list') or []
    LOADED, LAST = S.get('loaded') or {}, S.get('last_used') or {}
    known = {'mcp:' + m['key'] for m in ML if m['scope'] != 'plugin'}
    claude_out = sorted(k for k in set(LOADED) | set(USES) if k.startswith('mcp:claude_ai_') and k not in known)
    known |= set(claude_out)
    outside = sorted({k for k in list(LOADED) + list(USES) if k.startswith('mcp:') and k not in known}, key=lambda k: (-USES.get(k, 0), -LOADED.get(k, 0), k))
    SCOPE = {'user': ('사용자 설정', '#e6f0fb', '#1d5fa8'), 'project': ('프로젝트 설정', '#f3eefe', '#5b3cc4'), 'plugin': ('플러그인', '#fdf1e7', '#9a4a10')}


    def srow(name, scope_chip, on, k, note='', state=None):
        ld, us = LOADED.get(k, 0), USES.get(k, 0)
        last = (LAST.get(k) or '')[:10]
        return '<tr><td><b>%s</b>%s</td><td>%s</td><td>%s</td><td style="white-space:nowrap">%s <span class="dim">%d/%d</span></td><td class="n">%s</td><td class="dim">%s</td></tr>' % (
            E(name), (' <span class="dim">%s</span>' % note) if note else '', scope_chip, state or (chip('설정됨', '#e3f5e9', '#146c2e') if on else chip('꺼짐')),
            mbar(ld, NS), ld, NS, ('%d번' % us) if us else '<span class="dim">0번</span>', last or '–')


    mrows = []
    for m in sorted(ML, key=lambda m: (m['scope'] == 'plugin', not m['on'], -USES.get('mcp:' + m['key'], 0), m['name'])):
        if m['scope'] == 'plugin':
            mrows.append('<tr><td><b>%s</b></td><td>%s</td><td>%s</td><td colspan="3" class="dim">%s 플러그인 안의 서버 — 실림·부름은 위 플러그인 표에 합쳐 셈</td></tr>' % (
                E(m['name']), chip('플러그인 ' + E(m['plugin']), *SCOPE['plugin'][1:]), chip('켜짐', '#e3f5e9', '#146c2e') if m['on'] else chip('꺼짐'), E(m['plugin'])))
        elif m['key'].startswith('claude_ai_'):
            mrows.append(srow(m['name'], chip('claude.ai 연결', '#e6f0fb', '#1d5fa8'), True, 'mcp:' + m['key']))
        else:
            mrows.append(srow(m['name'], chip(*SCOPE[m['scope']]), m['on'], 'mcp:' + m['key']))
    for k in claude_out:
        mrows.append(srow('claude.ai ' + k[len('mcp:claude_ai_'):].replace('_', ' '), chip('claude.ai 연결', '#e6f0fb', '#1d5fa8'), True, k, state=chip('기록에 보임')))
    orow = ''.join(srow(k[4:], chip('설정 파일 밖'), True, k, state=chip('기록에 보임')) for k in outside)
    cnt = Counter('claude.ai' if m['key'].startswith('claude_ai_') else m['scope'] for m in ML)
    w('<details><summary>MCP 서버 총 %d개 %s %s %s %s %s</summary>' % (len(ML) + len(claude_out) + len(outside), chip('사용자 %d' % cnt['user']), chip('프로젝트 %d' % cnt['project']),
                                                                      chip('플러그인 %d' % cnt['plugin']), chip('claude.ai 연결 %d' % (cnt['claude.ai'] + len(claude_out)), '#e6f0fb', '#1d5fa8'),
                                                                      chip('설정 파일 밖 %d' % len(outside)) if outside else ''))
    w('<div class="dim" style="margin:6px 0">MCP 서버 = Claude에게 바깥 도구(브라우저·문서·앱 등)를 붙여 주는 프로그램. 붙어 있으면 세션마다 도구 이름이 목록으로 실립니다. 표: 어디서 넣었나 · 상태(설정됨 = 설정 파일에 있음, 실제로 붙었는지는 실린 세션으로) · 도구 목록이 실린 사람 세션 · 최근 %d일 Claude가 그 도구를 부른 횟수 · 마지막 사용일(기간 밖 포함)</div>' % S['days'])
    w('<table><tr><th>서버</th><th>등록한 곳</th><th>상태</th><th>실린 사람 세션</th><th class="n">%d일 부름</th><th>마지막 사용</th></tr>%s</table>' % (S['days'], ''.join(mrows)))
    if outside:
        w('<details class="more"><summary>이 PC의 Claude Code 설정 파일에는 없지만 기록에 보이는 서버 %d개 (데스크톱 앱 등 다른 곳에서 붙은 것)</summary><table><tr><th>서버</th><th>어디서</th><th>상태</th><th>실린 사람 세션</th><th class="n">%d일 부름</th><th>마지막 사용</th></tr>%s</table></details>' % (len(outside), S['days'], orow))
    w('</details>')

    # 4-3. 세션 시작 때 Claude가 자동으로 읽은 지시 문서
    docs = sorted(S['start_docs'].items(), key=lambda x: (-x[1]['sessions'], x[0]))
    NS = S['sessions']


    def dkind(p, ty):
        if ty == 'AutoMem':
            return '기억 색인'
        if '/rules/' in p:
            return '규칙'
        if ty == 'User' or p.startswith(CFGD + '/'):
            return '계정 지시'
        return '프로젝트 지시'


    on_disk = sorted(p for p, x in F.items() if x.get('kind') in ('지시 문서',) and p not in S['start_docs'])
    drows = ''.join('<tr><td class="mono" title="%s">%s</td><td>%s</td><td style="white-space:nowrap">%s <span class="dim">%d/%d</span></td><td class="n">%s자</td></tr>' % (
        E(p), E(tail(p, 3)), dkind(p, x['type']), mbar(x['sessions'], NS), x['sessions'], NS, num(x['chars'])) for p, x in docs)
    w('<details><summary>세션 시작 때 Claude가 자동으로 읽은 지시 문서 %d개 %s %s</summary>' % (len(docs), chip('세션당 %d개 · 약 %s자%s' % (Z.get('docs_median') or 0, num(Z.get('doc_chars_median') or 0), DOC_MAX)), chip('디스크에만 있고 안 읽힌 것 %d개' % len(on_disk)) if on_disk else ''))
    w('<div class="dim" style="margin:6px 0">CLAUDE.md·규칙·기억 색인 가운데 <b>기록에서 실제로 대화에 들어간 것</b>입니다. 디스크에 있어도 그 폴더에서 세션을 열지 않으면 읽히지 않습니다.</div>')
    w('<table><tr><th>문서</th><th>종류</th><th>읽힌 사람 세션</th><th class="n">크기</th></tr>%s</table>' % drows)
    if on_disk:
        w('<details class="more"><summary>디스크에만 있고 최근 %d일 사람 세션에 읽힌 기록이 없는 지시 문서 %d개</summary><div class="mono" style="column-width:320px;margin-top:6px">%s</div></details>' % (S['days'], len(on_disk), '<br>'.join(short(p) for p in on_disk)))
    w('</details>')

    # 4-4. 훅
    HL = T['hook_list']
    EVK = {'SessionStart': '세션 시작', 'SessionEnd': '세션 끝', 'UserPromptSubmit': '사람이 글 보낼 때', 'PreToolUse': '도구 쓰기 직전', 'PostToolUse': '도구 쓴 뒤',
           'PostToolUseFailure': '도구 실패 뒤', 'PostToolBatch': '도구 묶음 뒤', 'Stop': '답 끝날 때', 'SubagentStart': '하위 에이전트 시작', 'SubagentStop': '하위 에이전트 끝',
           'StopFailure': '답 실패 때', 'PreCompact': '대화 줄이기 전', 'PostCompact': '대화 줄인 뒤', 'Notification': '알림 때', 'PermissionRequest': '권한 물을 때',
           'PermissionDenied': '권한 거부 뒤', 'callback': 'Claude 앱 내부 훅(callback, 명령이 기록에 없음)', 'TeammateIdle': '팀원 쉴 때', 'Elicitation': 'MCP가 물을 때', 'ElicitationResult': 'MCP 답 뒤'}
    CAN = {'PreToolUse': '도구를 막을 수 있음', 'PermissionRequest': '권한을 대신 정할 수 있음', 'Stop': '답을 다시 쓰게 할 수 있음', 'SubagentStop': '다시 하게 할 수 있음',
           'UserPromptSubmit': '글을 막거나 Claude에게 글을 더함', 'SessionStart': 'Claude에게 글을 더함'}
    blk_scripts = {os.path.basename(p).rsplit('.', 1)[0]: b for b in blocks for p in b.get('found_in') or []}


    def hname(h):
        return h['share_name'] if SHARE else hook_name(h)


    def owner_of(h):
        if h['plugin']:
            return ('%s 플러그인' % h['plugin'], None)
        f = h['file']
        return ('내 설정 · ' + short(f) if f.startswith(CFGD + '/') else '프로젝트 설정 · ' + short(f.replace('/.claude/settings.json', '').replace('/.claude/settings.local.json', ' (local)')), f)


    def result(h):
        x, out = h['runs'], []
        b = h['share_blk'] if SHARE else blk_scripts.get(hname(h))
        if x['blocked']:
            out.append('<span class="warn">다시 쓰게 함 %d번</span>' % x['blocked'])
        if b and h['event'] in BLOCKING_EV:
            out.append('<span class="warn">2절 막힘 문구가 이 스크립트에 있음</span>')
        if x['out_chars']:
            out.append('Claude에게 보인 글 %s자' % num(x['out_chars']))
        return ' · '.join(out)


    BLOCKING_EV = ('PreToolUse', 'PermissionRequest')


    def who_col(h):
        if h['plugin']:
            return '<span class="dim">플러그인과 함께 설치</span>'
        if h['ai']:
            return tag('ai', ' %s' % h['ai']['first']) + (' ' + rq(h['ai']['prompt']) if h['ai'].get('prompt') else '')
        if h.get('shell'):
            return tag('shell', ' %s' % h['shell']['first']) + (' ' + rq(h['shell']['prompt']) if h['shell'].get('prompt') else '')
        if '.orca/agent-hooks/' in h['command']:
            return '<span class="dim">Orca 앱 스크립트를 부름</span>'
        return tag('none')


    groups = {}
    for h in HL:
        groups.setdefault(owner_of(h)[0], []).append(h)
    ran = [h for h in HL if h['runs']['runs']]
    tot_ms = sum(h['runs']['ms'] for h in HL)
    acted = [h for h in HL if result(h)]
    mx_ms = max([h['runs']['ms'] for h in HL] + [1])
    w('<details><summary>훅 %d개 — 정해진 때 자동으로 도는 명령 %s %s %s</summary>' % (len(HL), chip('기록에 실행이 남은 것 %d개' % len(ran)), chip('실행 시간 합 %s' % dur(tot_ms)), chip('막거나 다시 쓰게 함·글을 보임 %d개' % len(acted), '#fdecdf', '#9a3412')))
    w('<div class="dim" style="margin:6px 0">표 읽는 법 — <b>언제</b>: 훅이 도는 때 · <b>할 수 있는 일</b>: 그때의 훅이 할 수 있는 것 · <b>실행</b>: 최근 %d일 기록에 남은 횟수 · <b>시간</b>: 실행 시간을 모두 더한 값(같은 때의 훅은 함께 돌아 실제로 기다린 시간보다 큼) · <b>기록에 남은 결과</b>: 막음·다시 쓰게 함·Claude에게 보인 글. 실행 0번은 안 돈 것일 수도, 명령이 적히지 않는 백그라운드 실행일 수도 있습니다(백그라운드 실행 %s).</div>'
      % (S['days'], ' · '.join('%s %s번' % (E(EVK.get(k, k)), num(v)) for k, v in sorted((S.get('hook_async') or {}).items(), key=lambda x: -x[1]))))
    for gname, hs in sorted(groups.items(), key=lambda g: -sum(h['runs']['ms'] for h in g[1])):
        g_ms = sum(h['runs']['ms'] for h in hs)
        g_ran = sum(1 for h in hs if h['runs']['runs'])
        rows = ''.join('<tr><td><b>%s</b>%s</td><td>%s%s</td><td class="dim">%s</td><td class="n">%s</td><td style="white-space:nowrap">%s %s</td><td>%s</td>%s</tr>' % (
            E(hname(h)), ' <span class="dim">(같은 명령 %d곳)</span>' % h['runs']['shared'] if h['runs']['shared'] > 1 else '',
            E(EVK.get(h['event'], h['event'])), (' <span class="dim">· %s</span>' % E(str(h['matcher']))) if h.get('matcher') not in (None, '', '*', '.*') else '',
            CAN.get(h['event'], '알림·기록만'), num(h['runs']['runs']) if h['runs']['runs'] else '<span class="dim">0</span>',
            mbar(h['runs']['ms'], mx_ms, 60, '#008a6e'), dur(h['runs']['ms']) if h['runs']['ms'] else '', result(h), '' if h['plugin'] else '<td>%s</td>' % who_col(h))
            for h in sorted(hs, key=lambda h: (-h['runs']['ms'], -h['runs']['runs'])))
        w('<details class="grp"><summary><b>%s</b> %s %s %s</summary><div class="tw"><table class="ht"><tr><th>이름</th><th>언제</th><th>할 수 있는 일</th><th class="n">실행</th><th>시간</th><th>기록에 남은 결과</th>%s</tr>%s</table></div></details>'
          % (E(gname), chip('%d개' % len(hs)), chip('실행 남음 %d' % g_ran), chip('시간 %s' % dur(g_ms)) if g_ms else '', '' if hs[0]['plugin'] else '<th>등록한 곳</th>', rows))
    UNM = T.get('hook_unmatched') or {}
    if UNM:
        w('<div class="dim" style="margin:6px 0">지금 설정에 없는 명령의 실행(명령 글이 바뀌기 전 판 등 — 어느 훅인지 확정할 수 없어 위 표에 넣지 않음): %s</div>'
          % ' · '.join('%s %s번' % (E(EVK.get(k, k)), num(v)) for k, v in sorted(UNM.items(), key=lambda x: -x[1])))
    if SHARE:
        SH['hooks'] = len({h['command'] for h in HL})
        w('<div class="dim">명령 원문은 공유용에서 가렸습니다(훅 이름·횟수·시간만 남김).</div></details>')
    else:
        w('<details class="more"><summary>명령 원문 보기</summary><table>%s</table></details></details>' % ''.join(
            '<tr><td>%s</td><td class="mono dim">%s</td></tr>' % (E(nm), E(cm[:300])) for cm, nm in {h['command']: hname(h) for h in HL}.items()))

    # 직접 세어 보기(기준 V1, 사람 결정 2026-12-22): 엔진이 남긴 열쇠(막힘 묶음·훅 명령·사용 기록 id)와 엔진과 같은 판정 함수(막힘 글·시각 읽기)로 만든 명령.
    # 돌리면 진단서 숫자가 나와야 한다. 큰 숫자 다섯: 막힘 전체·막힘 1위·답 다시 쓰기 1위·1위 플러그인 훅 실행·1위 플러그인 부른 기록
    import inspect
    import diagnose as _D
    PROJ_DIR = os.path.join(os.path.normpath(r['read']['config']), 'projects')
    RC_HEAD = ('import glob,hashlib,json,os,re,statistics\nfrom datetime import datetime\nTS_RE=re.compile(%r)\nHOOK_RE=re.compile(%r, re.S)\nDENY_RE=re.compile(%r)\nLIST_RE=re.compile(%r)\nBLOCKING=%r\n'
               % (_D.TS_RE.pattern, _D.HOOK_RE.pattern, _D.DENY_RE.pattern, _D.LIST_RE.pattern, tuple(_D.BLOCKING))
               + ''.join(inspect.getsource(f) for f in (_D.parse_ts, _D._text, _D._first_sentence, _D.parse_block, _D._line_key, _D._list_items))
               + ("P=%r;B=parse_ts(%r);N=parse_ts(%r)\n"
                  "if not os.path.isdir(P): raise SystemExit('이 명령은 진단서를 만든 PC에서 돌려야 합니다(대화 기록 폴더가 없음: '+P+')')\n"
                  "def lines():\n  fs=glob.glob(os.path.join(glob.escape(P),'*','*.jsonl'))+glob.glob(os.path.join(glob.escape(P),'*','*','subagents','*.jsonl'))\n"
                  "  for f in sorted(fs):\n    try: fh=open(f,encoding='utf8',errors='replace')\n    except OSError: continue\n    with fh:\n     for l in fh:\n      try: e=json.loads(l)\n      except ValueError: continue\n"
                  "      if not isinstance(e,dict): continue\n      t=parse_ts(e.get('timestamp'))\n      try: k=str(_line_key(e) or l)\n      except (TypeError, AttributeError): continue\n      if t and B<=t<=N: yield e, k\n"
                  "def D(x): return x if isinstance(x,dict) else {}\ndef L(x): return x if isinstance(x,list) else []\n") % (PROJ_DIR, S['begin'], S['end']))
    BLK = ("ids=set()\nfor e,k in lines():\n  if e.get('type')!='user': continue\n  for i,b in enumerate(L(D(e.get('message')).get('content'))):\n"
           "    if isinstance(b,dict) and b.get('type')=='tool_result' and b.get('is_error') and not isinstance(b.get('tool_use_id'),(list,dict)):\n      pb=parse_block(_text(b.get('content')))\n"
           "      if pb and pb[0] in BLOCKING and %s: ids.add(str(b.get('tool_use_id')) if b.get('tool_use_id') else (k,i))\nprint(len(ids))")
    RC = []
    PSS = S.get('person_sessions') or []
    if PSS:
        SESS = ("K=set(%r)\n" % sorted(PSS)) + '''fs={}
for f in glob.glob(os.path.join(glob.escape(P),'*','*.jsonl')):
  if os.path.isfile(f): fs[os.path.splitext(os.path.basename(f))[0]]=f
def rows(f):
  try: fh=open(f,encoding='utf8',errors='replace')
  except OSError: return
  with fh:
    for l in fh:
      try: e=json.loads(l)
      except ValueError: continue
      if isinstance(e,dict): yield e
'''
        RC.append(('사람 세션 수 — 엔진이 사람 세션으로 고른 파일이 기간 안 기록을 가졌는지 확인(분류는 확인 안 함)', S['sessions'], RC_HEAD + SESS + '''n=0
for k in K:
  f=fs.get(k)
  if f and any((lambda t: t and B<=t<=N)(parse_ts(e.get('timestamp'))) for e in rows(f)): n+=1
print(n)'''))
        if Z.get('skills_median') is not None:
            RC.append(('세션마다 뜨는 skill·명령 목록 개수(사람 세션 중앙값, 엔진이 고른 사람 세션 기준)', Z['skills_median'], RC_HEAD + SESS + '''cnt=[]
for k in K:
  f=fs.get(k)
  if not f: continue
  sk=set();has=False
  for e in rows(f):
    if e.get('isSidechain'): continue
    sid=e.get('sessionId')
    if isinstance(sid,str) and sid and sid!=k and sid in fs: continue
    a=D(e.get('attachment'))
    if a.get('type') in ('skill_listing','agent_listing_delta','deferred_tools_delta') and parse_ts(e.get('timestamp')): has=True
    if a.get('type')=='skill_listing' and parse_ts(e.get('timestamp')): sk.update(_list_items(str(a.get('content') or '')))
  if has: cnt.append(len(sk))
print(int(round(statistics.median(cnt))) if cnt else 0)'''))
    if blocks:
        RC.append(('훅이 도구를 막은 횟수(전체, 모든 기록)', sum(b['count'] for b in blocks), RC_HEAD + BLK % 'True'))
        b0 = max(blocks, key=lambda b: b['count'])
        if b0.get('key'):
            RC.append((('막힘 묶음 %d 횟수' % (sum(1 for x in RC if x[0].startswith('막힘 묶음')) + 1)) if SHARE else ('막힘 “%s” 횟수' % b0['title'][:40]), b0['count'], RC_HEAD + BLK % ('(pb[0],pb[2],pb[3] or %r)==%r' % ('', tuple(b0['key'][:2] + [b0['key'][2] or ''])))))
    if answers:
        a0 = max(answers, key=lambda a: a['count'])
        RC.append((('다시 쓰게 한 훅 %d 횟수(모든 기록)' % (sum(1 for x in RC if x[0].startswith('다시 쓰게 한 훅')) + 1)) if SHARE else ('“%s” 훅이 답을 다시 쓰게 한 횟수(모든 기록)' % a0['title'][:40]), a0['count'], RC_HEAD + ('''seen=set()
for e,k in lines():
  a=D(e.get('attachment'))
  if a.get('type')=='hook_blocking_error' and str(a.get('hookEvent') or str(a.get('hookName') or '').split(':')[0])==%r and str(D(a.get('blockingError')).get('command') or '')==%r: seen.add(k)
print(len(seen))''' % (a0.get('event'), a0.get('command') or ''))))
    if big:
        hk = [(h['event'], h['command'], h.get('status') or '') for h in big['hook_list']]
        RC.append(('%s 플러그인 훅 실행 횟수(모든 기록)' % big_name, big['hook_runs'], RC_HEAD + ('''H=%r
runs={}
summ={}
for e,k in lines():
  a=D(e.get('attachment'))
  if a.get('type')=='hook_success':
    ev=str(a.get('hookEvent') or str(a.get('hookName') or '').split(':')[0])
    if ev!='Stop': runs[k]=(ev,str(a.get('command') or ''))
  if e.get('subtype')=='stop_hook_summary':
    summ[k]=[(str(e.get('hookEvent') or 'Stop'),str(i.get('command') or '')) for i in L(e.get('hookInfos')) if isinstance(i,dict)]
from collections import Counter
c=Counter(runs.values())
for v in summ.values(): c.update(v)
print(sum(c[(ev,raw)]+(c[(ev,st)] if st and st!=raw else 0) for ev,raw,st in H))''' % hk)))
        keys = (S.get('use_keys') or {}).get('plugin:' + big_name) or []
        if keys and len(keys) <= 300 and len(keys) == big['uses']:        # 열쇠가 비거나 모자라면 명령을 내지 않음(항상 0이 나오는 명령 없음)
            RC.append(('%s 플러그인을 부른 기록 — 엔진이 센 호출이 기록에 있는지 확인(분류는 확인 안 함)' % big_name, big['uses'], RC_HEAD + ('''K=set(%r)
found=set()
for e,k in lines():
  if e.get('type')=='user' and e.get('uuid') is not None and not isinstance(e.get('uuid'),(list,dict)): found.add(str(e['uuid']))
  for b in L(D(e.get('message')).get('content')):
    if isinstance(b,dict) and b.get('type')=='tool_use':
      i=b.get('id') or e.get('uuid')
      if i is not None and not isinstance(i,(list,dict)): found.add(str(i))
print(len(K & found))''' % sorted(keys))))
    w('</div>')
    w('\x00SEC:trust')
    w('<h2 id="trust">근거 <small>세는 방법과 진단 한계</small></h2><div class="foot">')
    w('<div class="card" style="margin:6px 0"><ul style="margin:0;padding-left:18px">'
      '<li>숫자는 이 PC의 대화 기록(최근 %d일, 사람 세션 %d개 — 사람이 연 세션과 프로그램이 띄운 세션은 나눠 셈)과 디스크 파일에서 셌습니다. <b>계산</b>(비율·전후 막대), <b>실측</b>, <b>Claude 어림</b>은 따로 표시했습니다.</li>'
      '<li>"안 부름" = 세션마다 실리지만 이 기간에 Claude가 부르거나 사람이 /명령으로 친 기록이 0번. 훅처럼 부르지 않고 도는 일은 "저절로 돈 기록"으로 따로 셉니다.</li>'
      '<li>"막힘 글이 이 파일에 있음"은 그 글이 든 곳일 뿐, 그 파일이 막았다는 확인은 아닙니다.</li>'
      '<li>큰 숫자 %d개는 아래 명령으로 직접 세어 볼 수 있습니다.</li></ul></div>' % (S['days'], S['sessions'], len(RC)))
    if RC and not SHARE:   # 세어 보는 명령은 이 PC의 경로를 담아 공유용에는 넣지 않음
        w('<details><summary>숫자 직접 세어 보기 — 진단서를 만든 이 PC의 터미널에 붙여 넣으면 같은 숫자가 나옵니다(엔진과 같은 판정 규칙을 담음). 진단할 때 열려 있던 세션이 진단 뒤에 기록이 더 쓰이면 조금 커질 수 있습니다</summary>%s</details>' % ''.join(
            '<div style="margin-top:8px"><b>%s</b> — 진단서 값 %s</div><pre class="recount" data-want="%d">%s</pre>' % (E(lab), num(want), want, E("python3 - <<'PY'\n" + code + "\nPY"))
            for lab, want, code in RC))
    w('<details open id="judge"><summary>판정 기준 — 맨 위 "지금 상태"와 효과 줄의 판정 낱말은 이 표대로 붙입니다</summary><table class="mini">%s</table></details>' % ''.join(
        '<tr><td>%s</td><td>%s</td></tr>' % (E(j['label']), E(j['rule'])) for j in _D.judge_table()))
    w('<details open><summary>진단 한계</summary><ul>%s<li>AI 기록은 %s 이후만 남아 있음. 셸 명령은 쓰기 대상 경로가 보일 때만 잡음</li></ul></details>' % (''.join('<li>%s</li>' % E(k) for k in r['known_limits']), EARLY))
    w('<div class="dim" style="margin-top:10px">읽은 곳: %s · %s · 설정 파일 %d개</div></div>' % (short(r['read']['config']), short(r['read']['claude_json']), len(r['read']['settings'])))

    # ── 조립(사람 결정 2026-12-22): 맨 위 한 장 요약 + 나머지는 부록
    segs, cur = {'head': []}, 'head'
    for x in o:
        if x.startswith('\x00SEC:'):
            cur = x[len('\x00SEC:'):]
            segs[cur] = []
            continue
        segs[cur].append(x)
    dup = {BARS} | set(MEAS_HTML)          # 요약에 올린 막대·실측은 부록에서 되풀이하지 않음(자세한 결론 ONE은 부록 "개선안 자세히"에 남김)
    segs['concl'] = [x for x in segs.get('concl', []) if x not in dup and not x.startswith(('<div class="legend">%s' % '', '<div class="dim" style="margin:2px 0 8px">첫 답 전'))]
    todo, short_todo = [], []   # short_todo: 앱 홈에 보일 짧은 할 일(잃는 것·되돌리기는 효과 줄에 있음)
    cap0 = (S.get('start_size') or {}).get('cap') or {}
    m00 = MBIG
    if big:
        eff_t = ('첫 답 전 토큰 <b>−%d%%</b>(실측)' % round(100 * m00['saved'] / MS['base'])) if m00 else (
            '세션마다 읽는 목록에서 차지하는 몫 <b>%s자</b>(%d%%%s)' % (num(big_chars), min(100, round(100 * big_chars / (tot_chars or 1))), ' — 목록 상한 때문에 실제로 그만큼 줄지는 않음' if cap0.get('hit') else ''))
        if big['uses']:   # 쓰는 플러그인: 끄기를 권하지 않고 판단 자료만(사람 결정 2026-12-24 — 도움이 되는지는 사람이 판단)
            todo.append(('<li class="todo-card"><a href="#opt1">개선안 1</a> — <b>%s 켜 둘지 검토</b>: %d일 동안 %s번 부름%s. ' % (E(big_name), S['days'], num(big['uses']), ('(%s)' % USED_ITEMS) if USED_ITEMS else '')) + eff_t
                        + '. 도움이 되면 그대로 두고, 아니면 Claude Code에서 /plugin → %s → 끄기. <span class="dim">잃는 것: 끄면 부르던 기능을 쓸 수 없음(플러그인 skill은 하나씩 줄일 수 없어 통째로 켜고 끕니다) · 되돌리기: /plugin에서 다시 켜기</span></li>' % E(big_name))
        else:
            todo.append(('<li class="todo-card"><a href="#opt1">개선안 1</a> — <b>%s 끄기(권장)</b>: Claude Code에서 /plugin → %s → 끄기. ' % (E(big_name), E(big_name))) + eff_t + ('%s. <span class="dim">잃는 것: 이 플러그인의 skill%s(부른 기록은 %s번) · 되돌리기: /plugin에서 다시 켜기</span></li>' % (
                (', 막힘 글이 이 플러그인 파일에 있는 막힘 %s번' % num(big['blocks'])) if big['blocks'] else '',
                (lambda n_: '과 훅 %d개가 하던 일' % n_ if n_ else '')(sum(1 for h in big['hook_list'] if h['runs']['runs'])), num(big['uses']))))
    if ie:
        todo.append(('<li class="todo-card"><a href="#opt%d">개선안 %d</a> — <b>(선택) 실리지만 %d일 동안 안 부른 것 %d개 정리</b>' + ((('(맨 위 %d개에서 개선안 1의 %s%s 뺀 수)' % (len(idle), E(big_name), josa(big_name, '을', '를'))) if big and len(idle) != len(ie) else '')).replace('%', '%%') + '. 효과는 1번보다 작고 잰 값이 없습니다: ' + ('목록 몫 <b>%s자</b>(상한 때문에 실제로 줄지 않을 수 있음)' if cap0.get('hit') else '세션마다 목록 <b>−%s자</b>') + ', MCP 도구 이름 <b>−%d개</b>. <span class="dim">잃는 것: 그 기능(저절로 돈 기록이 있는 것은 그 일도) · 되돌리기: 다시 켜거나 다시 연결</span></li>') % (
            2 if big else 1, 2 if big else 1, S['days'], len(ie), num(idle_chars), idle_tools))
        short_todo.append('실리지만 안 부른 것 %d개 정리(선택) — 이름과 끄는 곳은 진단서에' % len(ie))
    if big:
        short_todo.insert(0, ('%s 켜 둘지 검토 — 도움이 되면 그대로, 아니면 Claude Code에서 /plugin → %s → 끄기' if big['uses'] else '%s 끄기 — Claude Code에서 /plugin → %s → 끄기') % (big_name, big_name))
    ONLY = [dict(name=p['name'], id=p['ids'][0] if len(p.get('ids') or []) == 1 else None, uses=(S.get('uses') or {}).get('plugin:' + p['name'], 0), projects=p['only']) for p in T['plugins'] if p.get('only')]   # 계정에서 껐는데 다시 켠 프로젝트가 있는 것
    for p_ in ONLY:
        at_ = ', '.join(os.path.basename(d_) for d_ in p_['projects'])
        todo.append('<li class="todo-card"><b>(선택) %s: 계정에서는 이미 껐고 %s에서만 켜져 있음</b>. 일부러 켠 것이면 그대로 두고, 아니면 그 프로젝트의 .claude 설정에서도 끄세요</li>' % (E(p_['name']), E(at_)))
        short_todo.append('%s%s %s에서도 끌지 정하기(선택) — 계정에서는 이미 껐고 여기만 켜져 있습니다' % (p_['name'], josa(p_['name'], '을', '를'), at_))
    nsg = len((RV or {}).get('suggestions') or [])
    _rc = (RV or {}).get('recheck') or {}
    _sgt = ('이어 쓴 것, 인용 %d개 중 %d개만 지금 파일에 있음 — 다시 분석 권함' % (_rc.get('total', 0), _rc.get('now', 0))) if (RV or {}).get('kept') and _rc.get('now', 0) < _rc.get('total', 0) else '근거 인용 확인됨, 내용은 직접 확인'
    real_a = [g for g in real_x if g.get('apart')]      # 따로 여는 프로젝트끼리: 한 곳에만 남기면 다른 곳에서 못 읽어 모으라고 하지 않는다
    real_x = [g for g in real_x if not g.get('apart')]
    if nsg or real_x:   # 할 일이 아닌 것(찾지 못함·한 파일 안 반복·바꾸는 법 설명)은 번호를 붙이지 않는다
        todo.append('<li class="todo-card"><a href="#docs">내 문서</a> — (개인용, 선택) %s</li>' % (('Claude 제안 %d개 읽고 고르기(%s)' % (nsg, _sgt)) if nsg else '여러 파일에 똑같이 적힌 줄을 한 곳으로 모으기: 같은 줄 %d묶음' % len(real_x)))
        short_todo.append(('내 문서: Claude 제안 %d개 읽고 고르기(선택)' % nsg) if nsg else '내 문서: 여러 파일에 똑같이 적힌 줄 %d묶음을 한 곳으로 모으기(선택)' % len(real_x))
    APP = r.get('app') or {}   # 앱의 검사 결과(개선 항목 건수·지난 검사와 견준 말): 진단서가 앱 홈과 다른 결론을 내지 않게
    if APP.get('unread'):
        todo.insert(0, '<li class="todo-card"><b>읽지 못한 설정 파일 %d개 고치기</b> — 이 파일의 훅·설정은 검사하지 못했습니다. 어느 파일인지는 앱의 검사 결과 화면에 있습니다</li>' % APP['unread'])
    if (APP.get('yellow') or 0) > (APP.get('idle') or 0):   # 앱 홈의 할 일과 같게(안 쓰는 플러그인뿐이면 위 개선안이 다룸)
        todo.append('<li class="todo-card"><b>확인 권장 %d건 보기</b>%s — 급하지 않습니다. 앱 › 개선 항목에서 항목마다 해결 방법을 볼 수 있습니다</li>' % (APP['yellow'], ('(안 쓰는 플러그인 %d개 포함)' % APP['idle']) if APP.get('idle') else ''))
    if APP.get('red'):
        todo.insert(0, '<li class="todo-card"><b>조치 필요 %d건 고치기</b> — Claude가 따라 하다 실패하는 곳입니다. 앱 › 개선 항목에서 항목마다 해결 방법을 볼 수 있습니다</li>' % APP['red'])
    # ── 한눈에(사람 결정 2026-12-23: 시안 A "판정 먼저") — 대표 효과는 실측, 목록 막대는 "몫"
    days = S['days'] or 30
    UNKNOWN = not (S.get('coverage') or {}).get('listings', 1)   # 시작 목록 기록이 하나도 없음: "0개"가 아니라 "확인 못 함"
    NOPLUG = not any(p['on'] for p in T['plugins'])   # 켠 플러그인이 없음을 안다: 그 몫은 "확인 못 함"이 아니다
    m0 = MBIG
    pct = round(100 * m0['saved'] / MS['base']) if m0 else None
    rng = m0.get('range') if m0 else None
    blocks_all = sum(b['count'] for b in blocks)
    rewrites = sum(a['count'] for a in answers)
    cap = (S.get('start_size') or {}).get('cap') or {}
    ser = S.get('listing_series') or []
    share = min(100, round(100 * big_chars / (tot_chars or 1))) if big else None
    recent = [round(100 * x['by_source'].get('plugin:' + big_name, 0) / (x['chars'] or 1)) for x in ser[-3:]] if big and ser else []
    NOWSH = recent[-1] if recent else share      # 가장 최근 세션의 몫: 앱의 플러그인 화면과 같은 값
    SHN = '' if NOWSH == share else '%d일 가운데 값은 %s%%' % (days, share)
    hook_min = (big['hook_ms'] / 60000.0 / days) if big else None
    big_blk = (big['blocks'] / days) if big else None
    src = lambda k: {'m': '<span class="src m">● 실측</span>', 'c': '<span class="src c">■ 계산</span>', 'g': '<span class="src g">▲ Claude 어림</span>'}[k]
    if big:
        lead1 = ('%s 플러그인 하나만 꺼도 효과가 가장 큽니다.' % E(big_name)) if big['uses'] == 0 else ('%s 플러그인은 끄면 효과가 가장 크지만, 쓰고 있어 켜 둘지 검토할 곳입니다.' % E(big_name)) if pct else ('세션마다 읽는 목록을 가장 많이 차지하는 것은 %s 플러그인입니다 — 쓰고 있어 켜 둘지 검토할 곳입니다.' % E(big_name))
        lead2 = ('%d일 동안 한 번도 부르지 않았는데, 켜져 있는 것만으로 ' % days if big['uses'] == 0 else '%d일 동안 %s번 불렀고, ' % (days, num(big['uses']))) + \
                (('세션마다 처음 읽는 양이 늘어 있었고, 끄면 약 %d%% 줄었습니다(실측).' % pct) if pct else ('최근 세션에서 읽는 목록의 %d%%를 차지합니다%s.' % (NOWSH, '(%s)' % SHN if SHN else ''))) + \
                ((' 이 기간 막힘 %s번(전체 %s번 중)은 막는 글이 이 플러그인 파일에 있습니다(하루 평균 약 %s번).' % (num(big['blocks']), num(blocks_all), '%.0f' % big_blk if big_blk >= 1 else '%.1f' % big_blk)) if big['blocks'] else '')
        if big['uses']:   # 쓰는 플러그인은 실측이 있어도 끄기를 권하지 않음(사람 결정 2026-12-24)
            lead2 += ' 쓰고 있는 플러그인이라, 켜 둘 만큼 도움이 되는지는 직접 판단하세요.'
        ONE2 = '<div class="one"><b>%s</b> %s</div>' % (lead1, lead2)
    else:
        lead0 = ('켜 둔 플러그인이 없어, 플러그인 때문에 매번 읽는 것은 없습니다.' if UNKNOWN and NOPLUG else '시작할 때 읽는 목록이 기록에 없어, 쓸데없이 읽는 것이 있는지는 확인하지 못했습니다.' if UNKNOWN else 'Claude가 시작할 때 매번 읽지만 안 쓰는 것이 %d개 있습니다.' % len(idle) if idle else 'Claude가 시작할 때 쓸데없이 읽는 것이 크게 없습니다.')
        ONE2 = '<div class="one"><b>%s</b>%s</div>' % (lead0, '' if UNKNOWN else ' %s' % ('하나하나는 작아 급하지 않습니다.' if idle else '켜 둔 플러그인 중에 세션마다 읽는 목록을 크게 차지하면서 안 쓰는 것을 찾지 못했습니다.'))
    SIZE = ('세션을 열 때 읽는 양은 최근 %d일 가운데 값으로 모두 합쳐 약 <b>%.1f만 토큰</b>으로 %s' % (days, S['start_median'] / 10000.0, {'가벼움': '가벼운 편입니다(2만 이하면 걱정할 크기가 아님)', '보통': '보통입니다(2만~5만)', '무거움': '무거운 편입니다(5만 초과)'}[_D.judge('start_tokens', S['start_median'])])) + '.' if S.get('start_median') else ''
    if SIZE:   # 몫(%)만 보고 놀라지 않게 전체 크기와 판정을 함께
        ONE2 = ONE2[:-len('</div>')] + ' ' + SIZE + '</div>'
    BADGE = '정리 권장' if ((big and not big['uses']) or ie) else '검토할 것' if big else '크게 정리할 플러그인 없음'   # 앱의 개선 항목(없는 파일 등)은 모르므로 플러그인 이야기로만 말한다. 쓰는 플러그인만 있으면 "검토할 것"(사람 결정 2026-12-24)
    badge = {'정리 권장': '<span class="badge mid">! 정리 권장</span>' if big and not big['uses'] else '<span class="badge rev">선택 정리</span>',   # 선택뿐이면 앱도 "고칠 항목이 없습니다"
             '검토할 것': '<span class="badge rev">? 검토할 것</span>'}.get(BADGE, '<span class="badge ok">✓ 크게 정리할 플러그인 없음</span>')
    if APP.get('red') or APP.get('unread'):   # 배지는 하나만: 더 급한 것이 있으면 그것
        badge = '<span class="badge %s">! %s</span>' % ('warn' if APP.get('red') else 'mid', '조치 필요 %d건' % APP['red'] if APP.get('red') else '읽지 못한 설정 파일 %d개' % APP['unread'])
    FIRST = '<div class="one"><b>Claude가 그대로 따라 하면 실패하는 곳이 %d건 있습니다. 먼저 고치세요.</b></div>' % APP['red'] if APP.get('red') else ''
    CHANGE = ('<div class="chg%s"><b>지난 검사보다</b> %s <span class="dim">(지난 검사 %s)</span></div>' % (' good' if APP.get('better') else '', E(str(APP['change'])), E(str(APP.get('change_from') or '').replace('T', ' ')))) if APP.get('change') else ''
    if pct is not None:
        kpi = ('<div class="kpi"><div class="kv">−%d%%</div><div class="kl">첫 답 전 토큰</div><div class="kd">%s → %s · 세션마다 약 %s 토큰 덜 읽음%s%s</div><div>%s · %s%s</div></div>'
               % (pct, num(MS['base']), num(MS['base'] - m0['saved']), num(m0['saved']), (' · 범위 %d~%d%%' % (round(100 * rng[0] / MS['base']), round(100 * rng[1] / MS['base']))) if rng else '',
                  (' · %s에 잼' % E(kat(MS['at']))) if MS.get('at') else '', src('m'),
                  ('%d번씩 번갈아' % MS['rounds']) if MS.get('mode') == 'alt' and MS.get('rounds') else ('%d번 잼' % len(m0.get('runs') or [])),
                  (' · <span class="warn">지난 진단에서 이어 씀%s</span>' % ('' if MS.get('at') else ' · 잰 때를 모름')) if MS.get('kept') else ''))
    else:
        kpi = ('<div class="kpi none"><div class="kv">잰 값 없음</div><div class="kl">첫 답 전 토큰이 실제로 얼마나 줄지</div><div class="kd">%s 앱의 <b>절감 효과 실측</b>(사용량이 듦)으로 잴 수 있습니다.</div></div>' % (
            '목록 글자로 낸 값은 목록 상한 때문에 실제로 줄어드는 양이 아닙니다.' if cap.get('hit') else '목록 글자로 낸 값은 계산값이라 실제로 줄어드는 양과 다를 수 있습니다.'))
    if not big:   # 끌 것을 권하지 않는데 "얼마나 줄지" 빈 칸을 보이지 않는다
        kpi = ''
    eff = ''
    if big:
        nh_ = sum(1 for h0 in big['hook_list'] if h0['runs']['runs'])
        rows_e = [('사용량', ('첫 답 전에 읽는 양 <b class="good">−%d%%</b>' % pct) if pct is not None else ('최근 세션의 목록에서 차지하는 몫 <b>%d%%</b>%s — 실제로 줄어드는 양은 잰 값이 없음' % (NOWSH, '(%s)' % SHN if SHN else '')),
                   ('세션을 열 때마다 약 %s 토큰을 덜 읽어 대화 공간이 그만큼 남습니다. 빈 폴더에서 잰 값입니다.' % num(m0['saved'])) if pct is not None else ('목록 글자에 상한이 있어 몫만큼 줄지는 않습니다.' if cap.get('hit') else '목록 글자로 낸 계산값이라 실제로 줄어드는 양은 실측으로 확인하세요.'), src('m') if pct is not None else src('c')),
                  None if hook_min < 0.05 else ('기다림', '훅 실행 시간 최대 <b class="good">−%s</b> / %d일' % (dur(big['hook_ms']), days),
                   '하루 약 %s분. 함께 도는 훅을 더한 값이라 실제로 기다린 시간은 이보다 적습니다. 판정: <b>%s</b>' % ('%.0f' % hook_min if hook_min >= 1 else '%.1f' % hook_min, _D.judge('hook_min_per_day', hook_min)), src('c')),
                  None if not big['blocks'] else ('끊김', ('훅이 도구를 막는 일 하루 약 <b class="good">%s번 → 0번 가까이</b>' % ('%.0f' % big_blk if big_blk >= 1 else '%.1f' % big_blk)) if big['blocks'] else '이 플러그인 파일에서 나온 막힘 없음',
                   ('%d일 동안 막힘 %s번 중 %s번의 막힘 글이 이 플러그인 파일에 있습니다.' % (days, num(blocks_all), num(big['blocks']))) if big['blocks'] else '', src('c')),
                  ('잃는 것', ' · '.join(x_ for x_ in (('이 기간에 돈 훅 %d개의 자동 검사·기록' % nh_) if nh_ else '',
                                                       ('Claude가 부른 기능 %s번%s' % (num(big['uses']), ('(%s)' % USED_ITEMS) if USED_ITEMS else '')) if big['uses'] else '') if x_) or '기록상 잃는 것 없음',
                   ('부른 기능은 끄면 쓸 수 없습니다. 도움이 되는지 직접 판단하세요. ' if big['uses'] else '부른 기록이 0번이라 쓰던 기능은 없어지지 않습니다. ') + '되돌리기: /plugin에서 다시 켜기(파일은 그대로 남음).', '')]
        rows_e = [x_ for x_ in rows_e if x_]
        eff = '<div class="eff">%s</div>' % ''.join('<div class="er"><b>%s</b><div><div>%s</div><div class="dim">%s</div></div><div>%s</div></div>' % r_ for r_ in rows_e)
        segs.setdefault('s3', []).append('<div class="info">3절 표의 "앱 기록"은 Claude Code 앱이 설치 뒤부터 센 누적 값으로, 훅이 저절로 돈 횟수까지 들어 있습니다. Claude가 %s 플러그인의 기능을 <b>부른 것은 %d일 동안 %s번</b>입니다.</div>' % (E(big_name), days, num(big['uses'])))
    blk_on = blocks_all - OFF_BLK
    tiles4 = [('첫 답 전에 매번 읽는 양', ('%.1f만' % (S['start_median'] / 10000)) if S.get('start_median') else '–', '토큰', _D.judge('start_tokens', S.get('start_median')),
               '기록 중앙값(실측 %s와 다름: 실측은 빈 폴더)' % num(MS['base']) if MS.get('base') else '기록 중앙값'),
              ('훅이 도구를 막음', num(blk_on), '번 / %d일' % days, _D.judge('blocks_per_day', blk_on / days), ('꺼 둔 %s 파일에 막힘 글이 있는 %s번은 뺌(끄기 전 기록 합 %s번)' % (E(', '.join(OFF_BLK_NAMES)), num(OFF_BLK), num(blocks_all))) if OFF_BLK else '' if not blk_on else '하루 약 %s번' % ('%.0f' % (blk_on / days) if blk_on / days >= 1 else '%.1f' % (blk_on / days))),
              ('훅이 답을 다시 쓰게 함', num(rewrites), '번 / %d일' % days, _D.judge('rewrites_per_day', rewrites / days), '일부러 켠 검사라면 그대로 둬도 됨'),
              ('실리지만 %d일간 안 부름' % days, '–' if UNKNOWN else '%d' % len(idle), '' if UNKNOWN else '개', '확인 못 함' if UNKNOWN else _D.judge('idle_count', len(idle)), '시작 목록 기록이 없음' if UNKNOWN else '플러그인·연결 단위로 셈(내가 만든 skill은 세지 않음) · ' + (('%s 1개 + 그 밖 %d개(개선안 2)' % (E(big_name), len(ie)) if ie else '%s 하나' % E(big_name)) if big and len(ie) != len(idle) else '아래 개선안' if idle else '정리할 것 없음'))]
    blank = [t for t in tiles4 if t[1] == '–']   # 값이 없는 칸은 접어서 한 줄로
    tiles4 = [t for t in tiles4 if t[1] != '–']
    tile_html = lambda ts: '<div class="tiles4">%s</div>' % ''.join('<div class="t4"><div class="tl">%s</div><div><b class="tv">%s</b> <span class="dim">%s</span> %s</div><div class="dim">%s</div></div>' % (
        E(a), E(b), E(c), ('<span class="jw">%s</span>' % E(d)) if d else '', e) for a, b, c, d, e in ts) if ts else ''
    top3 = [t for t in tiles4 if t[1] != '0'][:3]                 # 첫 화면의 근거 숫자는 셋까지, 0은 뺀다
    TILES = tile_html(top3) + '<div class="dim">근거: 이 PC의 최근 %d일 기록 · 사람 세션 %d개 기준</div>' % (days, S['sessions'])
    TILES2 = tile_html([t for t in tiles4 if t not in top3]) + (('<div class="dim">확인 못 함(기록에 없음): %s</div>' % E(' · '.join(t[0] for t in blank))) if blank else '')
    capnote = ''
    if cap.get('hit'):
        capnote = ('<div class="dim" style="margin:4px 0 8px">목록 글자에는 상한이 있습니다: 세션 %d개 중 %d개에서 이름만 실리거나 설명이 잘린 항목이 있었고(중앙값 %s개), 목록 글자는 세션마다 %s~%s자(가운데 %s자)입니다. 그래서 하나를 꺼도 목록 글자는 몫만큼 줄지 않고 빈자리를 다른 항목의 설명이 채웁니다. %s%s%s</div>'
                   % (cap.get('sessions') or 0, cap.get('hit_sessions') or 0, num(cap.get('name_only_median') or 0), num(cap.get('chars_min') or 0), num(cap.get('chars_max') or 0), num(cap.get('chars_median') or cap.get('chars_min') or 0),
                      ('가장 최근 대화에서는 %s개 중 %s개입니다. ' % (num(ser[-1].get('items') or 0), num(clipped(ser[-1])))) if ser else '',
                      '효과는 위의 실측으로 보세요.' if m0 else '실제로 얼마나 줄지는 앱의 절감 효과 실측으로 잴 수 있습니다.',
                      (' %s의 몫은 %d일 중앙값 %d%%, 최근 세션 %s%%입니다.' % (E(big_name), days, share, '~'.join(str(x) for x in sorted({min(recent), max(recent)})))) if recent else ''))
    # ── 그림 ①②④ (시각화 시안: 효과는 실측을 범위로, 목록은 실제로 실린 몫, 막힘·훅은 하루 단위). 글자는 글자 색만, 추정은 빈 사선+점선 테
    CW, INK, INK2, GRID = 640, '#191919', '#4b5563', '#d1d5db'
    ECC, IDLEC, USED = '#c2410c', '#008a6e', '#1b64be'
    hatch = lambda pid, col: '<defs><pattern id="%s" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="#fff"/><line x1="0" y1="0" x2="0" y2="6" stroke="%s" stroke-width="2"/></pattern></defs>' % (pid, col)
    txt = lambda x, y, t, anchor='start', bold=False, col=INK2: '<text x="%.1f" y="%.1f" font-size="11.5" fill="%s" text-anchor="%s"%s>%s</text>' % (x, y, col, anchor, ' font-weight="700"' if bold else '', E(t))
    def rtxt(x, y, t, col):
        """오른쪽 끝 글: 그림 폭(CW)을 넘을 것 같으면 끝에 맞춰 왼쪽으로(글자 약 7.5 단위로 어림)"""
        return txt(x, y, t, col=col) if x + 7.5 * len(t) <= CW - 4 else txt(CW - 4, y - 12, t, 'end', col=col)
    PAT2 = ('<defs><pattern id="p2dot" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" fill="%s"/><circle cx="3" cy="3" r="1.4" fill="#fff"/></pattern>'
            '<pattern id="p2line" width="6" height="5" patternUnits="userSpaceOnUse"><rect width="6" height="5" fill="%s"/><rect y="3.5" width="6" height="1.5" fill="#fff"/></pattern></defs>' % (IDLEC, USED))   # 범주마다 무늬(색을 못 가려도 구별)
    fig = lambda cls, title, svg, note, table: '<figure class="ch %s"><figcaption>%s</figcaption>%s%s%s</figure>' % (cls, title, svg, ('<div class="dim">%s</div>' % note) if note else '', table)
    CH1 = CH2 = CH4 = ''
    if m0 and big:
        pairs = [(b_, r_) for b_, r_ in zip(MS.get('base_runs') or [], m0.get('runs') or []) if b_]
        pts = [100.0 * (b_ - r_) / b_ for b_, r_ in pairs]
        real = sorted(100.0 * m0['saved'] / t for t in (S.get('starts') or []) if t and t > m0['saved'])
        shr = sorted(set([share] + recent))
        xmax = max(70, (int(max(pts + real + shr) / 10) + 1) * 10)
        X = lambda v: 200 + (CW - 220) * v / xmax
        g = [hatch('h1', ECC)]
        for t in range(0, xmax + 1, 10):
            g.append('<line x1="%.1f" y1="8" x2="%.1f" y2="112" stroke="%s" stroke-width="1"/>' % (X(t), X(t), GRID if t else INK2) + txt(X(t), 126, '%d%%' % t, 'middle'))
        g.append(txt(0, 26, '빈 폴더 실측 %d번' % len(pts), bold=True, col=INK))
        if pts:
            g.append('<rect x="%.1f" y="14" width="%.1f" height="16" rx="4" fill="#e5e7eb"/>' % (X(min(pts)), max(2, X(max(pts)) - X(min(pts)))))
            seen1 = Counter()
            for i, v in enumerate(pts):   # 같은 값(소수 한 자리)은 위아래로 비켜 그려 점 수가 잰 횟수와 같게, 0보다 작은 값은 0 자리에(값은 도움말에)
                k1 = seen1['%.1f' % v]; seen1['%.1f' % v] += 1
                g.append('<circle class="mdot" cx="%.1f" cy="%.1f" r="5" fill="%s" stroke="#fff" stroke-width="2"><title>%d번째: %.1f%%</title></circle>' % (X(max(0, v)), 22 + (0 if not k1 else (-6 if k1 % 2 else 6) * ((k1 + 1) // 2)), INK, i + 1, v))
            g.append(rtxt(X(max(0, max(pts))) + 10, 26, '%.1f~%.1f%%' % (min(pts), max(pts)), INK))
        if real:
            mid = real[len(real) // 2]
            g.append(txt(0, 58, '실제 세션에 대면(계산)', col=INK) + '<line x1="%.1f" y1="54" x2="%.1f" y2="54" stroke="%s" stroke-width="2"/><circle cx="%.1f" cy="54" r="5" fill="#fff" stroke="%s" stroke-width="2"/>' % (X(real[0]), X(real[-1]), INK, X(mid), INK)
                     + rtxt(X(real[-1]) + 10, 58, '%d~%d%%, 가운데 %d%%' % (round(real[0]), round(real[-1]), round(mid)), INK2))
        g.append('<line x1="0" y1="74" x2="%d" y2="74" stroke="%s" stroke-dasharray="3 3"/>' % (CW, GRID))
        g.append(txt(0, 96, '참고: 효과 아님 — 목록 몫', col=INK) + '<rect x="%.1f" y="86" width="%.1f" height="14" rx="3" fill="url(#h1)" stroke="%s" stroke-dasharray="4 2"/>' % (X(0), max(3, X(shr[-1]) - X(0)), ECC)
                 + txt(min(X(shr[-1]) + 8, CW - 4), 97, ('%s~%s%%' % (shr[0], shr[-1])) if len(shr) > 1 else '%s%%' % shr[0], 'start' if X(shr[-1]) + 60 < CW else 'end'))
        lab1 = '첫 답 전 토큰이 줄어든 비율. 빈 폴더 실측 %d번: %s.%s 참고(효과 아님): 목록 중 %s 몫 %s%%.' % (
            len(pts), ', '.join('%.1f%%' % v for v in pts), (' 실제 세션 %d개의 첫 답 전 토큰에 대면 %d~%d%%(계산).' % (len(real), round(real[0]), round(real[-1]))) if real else '', big_name, '~'.join(str(x) for x in (shr[0], shr[-1]) if True) if len(shr) > 1 else shr[0])
        CH1 = fig('c1', '① 효과 — %s%s 끄면 첫 답 전 토큰이 얼마나 줄었나 %s' % (E(big_name), josa(big_name, '을', '를'), src('m')),
                  '<svg viewBox="0 0 %d 132" role="img" aria-label="%s" style="width:100%%;max-width:%dpx;height:auto;display:block">%s</svg>' % (CW, E(lab1), CW, ''.join(g)),
                  '점 하나가 한 번 잰 값입니다. 빗금 띠는 목록에서 차지하는 몫이라 끄면 이만큼 준다는 뜻이 아닙니다. 빈 폴더에서 잰 값이라, 실제 세션(기록 중앙값 %s만 토큰)에 대면 비율은 더 작아집니다.' % ('%.1f' % ((S.get('start_median') or 0) / 10000)),
                  tbl(['번', '지금 설정', '끈 설정', '줄어든 양', '비율'], [(i + 1, num(b_), num(r_), num(b_ - r_), '%.1f%%' % (100.0 * (b_ - r_) / b_)) for i, (b_, r_) in enumerate(pairs)]))
    if big and not CH1:   # 실측이 없어도 그림 ①의 자리를 남김: "잰 값 없음" 빈 칸과 효과가 아닌 몫 줄
        shr0 = sorted(set([share] + recent))
        X0 = lambda v: 200 + (CW - 220) * v / 100.0
        g0 = [hatch('h1', ECC), txt(0, 26, '실측', bold=True, col=INK), '<rect x="200" y="12" width="%d" height="20" rx="4" fill="#f3f4f6" stroke="#d1d5db" stroke-dasharray="4 3"/>' % (CW - 220),
              txt(210, 27, '잰 값 없음 — 앱의 절감 효과 실측으로 잴 수 있습니다', col=INK2),
              txt(0, 66, '참고: 효과 아님 — 목록 몫', col=INK), '<rect x="%.1f" y="56" width="%.1f" height="14" rx="3" fill="url(#h1)" stroke="%s" stroke-dasharray="4 2"/>' % (X0(0), max(3, X0(shr0[-1]) - X0(0)), ECC),
              rtxt(X0(shr0[-1]) + 8, 67, ('%s~%s%%' % (shr0[0], shr0[-1])) if len(shr0) > 1 else '%s%%' % shr0[0], INK2)]
        CH1 = fig('c1', '① 효과 — %s%s 끄면 첫 답 전 토큰이 얼마나 줄까 %s' % (E(big_name), josa(big_name, '을', '를'), src('c')),
                  '<svg viewBox="0 0 %d 84" role="img" aria-label="%s" style="width:100%%;max-width:%dpx;height:auto;display:block">%s</svg>' % (CW, E('실측 잰 값 없음. 참고(효과 아님): 목록 중 %s 몫 %s%%.' % (big_name, '~'.join(str(x) for x in (shr0[0], shr0[-1])) if len(shr0) > 1 else shr0[0])), CW, ''.join(g0)),
                  '빗금 띠는 목록에서 차지하는 몫이라 끄면 이만큼 준다는 뜻이 아닙니다. 실제로 얼마나 주는지는 실측으로 확인하세요.', '')
    if OFF:   # 날짜별·목록별 그림도 켜 둔 것만으로
        ser = [dict(x, chars=max(0, x['chars'] - sum((x.get('by_source') or {}).get(k, 0) for k in OFF))) for x in ser]
    CH5 = ''
    if big and ser and len(ser) >= 2:   # 날짜별 변화: 목록이 실릴 때마다 큰 플러그인 몫과 이름만 실린 항목 수(대표 값이 언제의 값인지)
        try:
            import datetime as _dt5
            days5 = sorted({x['day'] for x in ser if x.get('day')})
            d0_, d1_ = _dt5.date.fromisoformat(days5[0]), _dt5.date.fromisoformat(days5[-1])
            try:   # 가로축은 기간 끝까지(하루 단위 그림과 같은 기간)
                d0_ = min(d0_, _dt5.date.fromisoformat(_D.local_day(SINCE))); d1_ = max(d1_, _dt5.date.fromisoformat(_D.local_day(S['end'])))
            except Exception:
                pass
            span = max(1, (d1_ - d0_).days)
            XD = lambda d: 60 + (CW - 80) * ((_dt5.date.fromisoformat(d) - d0_).days / float(span))
        except Exception:
            XD = None
        if XD:
            pts5 = [(x.get('day'), round(100.0 * (x.get('by_source') or {}).get('plugin:' + big_name, 0) / (x['chars'] or 1)), clipped(x)) for x in ser if x.get('day')]
            nmax = max([n for _, _, n in pts5] + [1])
            slo, shi = max(0, min([p_[1] for p_ in pts5] + [share]) - 5), min(100, max([p_[1] for p_ in pts5] + [share]) + 5)
            nlo, nhi = min(p_[2] for p_ in pts5), max(p_[2] for p_ in pts5)
            YS = lambda v: 62 - 40.0 * (v - slo) / ((shi - slo) or 1)          # 몫 줄: 값 범위에 맞춘 세로 눈금
            YN = lambda v: 138 - 40.0 * ((v - nlo) / ((nhi - nlo) or 1))       # 이름만 줄
            g5 = [txt(0, 14, '%s 몫' % big_name, bold=True, col=INK), txt(0, 90, '이름만·잘린 항목', bold=True, col=INK)]   # 글자는 그림 왼쪽 위
            g5.append('<line x1="60" y1="66" x2="%d" y2="66" stroke="%s"/><line x1="60" y1="142" x2="%d" y2="142" stroke="%s"/>' % (CW - 20, GRID, CW - 20, GRID))
            g5.append('<line x1="60" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-dasharray="4 3"/>' % (YS(share), CW - 20, YS(share), INK) + txt(CW - 20, 14, '점선: 대표 값 %d%%' % share, 'end'))
            g5.append(txt(54, YS(shi) + 4, '%d%%' % shi, 'end') + txt(54, YS(slo) + 4, '%d%%' % slo, 'end') + txt(54, YN(nhi) + 4, num(nhi), 'end') + txt(54, YN(nlo) + 4, num(nlo), 'end'))
            byday5 = {}
            for d, sh, nn in pts5:
                byday5.setdefault(d, []).append((sh, nn))
            r5 = min(4.0, (CW - 80) / float(span) * 0.45)   # 기간이 길어 하루 칸이 좁으면 점을 줄여 이웃 날과 겹치지 않게
            for d, vs in sorted(byday5.items()):   # 하루에 점 하나: 그날 목록들의 가운데 값, 가장 작은~큰 값은 세로 선(사람 결정 2026-12-24)
                x5 = XD(d)
                for i5, (Y5, cls5, col5, unit5, what5) in enumerate(((YS, 'srange', ECC, '%', ''), (YN, 'nrange', INK, '개', ' 이름만·잘림'))):
                    v5 = sorted(v[i5] for v in vs)
                    mid5, lo5, hi5 = int(round(statistics.median(v5))), v5[0], v5[-1]
                    tip5 = '%s%s 가운데 %s%s' % (d, what5, mid5, unit5) + (' · %s~%s%s · 목록 %d번' % (lo5, hi5, unit5, len(v5)) if len(v5) > 1 else '')
                    if hi5 > lo5:
                        g5.append('<line class="%s" x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"><title>%s</title></line>' % (cls5, x5, Y5(hi5), x5, Y5(lo5), col5, tip5))
                    if i5 == 0:
                        g5.append('<circle class="sdot" cx="%.1f" cy="%.1f" r="%.1f" fill="%s"><title>%s</title></circle>' % (x5, Y5(mid5), r5, col5, tip5))
                    else:
                        g5.append('<rect class="ndot" x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#fff" stroke="%s" stroke-width="%.1f"><title>%s</title></rect>' % (x5 - r5 * 0.85, Y5(mid5) - r5 * 0.85, r5 * 1.7, r5 * 1.7, col5, min(1.5, r5 * 0.35), tip5))
            g5.append(txt(60, 158, d0_.isoformat()[5:]) + txt(CW - 20, 158, d1_.isoformat()[5:], 'end'))
            CH5 = fig('c5', '③ 날짜별 변화 — 목록이 실린 날마다', '<svg viewBox="0 0 %d 164" role="img" aria-label="%s" style="width:100%%;max-width:%dpx;height:auto;display:block">%s</svg>' % (
                CW, E('목록 %d번: %s 몫 %s~%s%%, 이름만 실리거나 잘린 항목 %s~%s개.' % (len(pts5), big_name, min(p_[1] for p_ in pts5), max(p_[1] for p_ in pts5), min(p_[2] for p_ in pts5), max(p_[2] for p_ in pts5))), CW, ''.join(g5)),
                '동그라미 = %s 몫, 네모 = 이름만 실리거나 설명이 잘린 항목 수(하루에 점 하나 — 그날 목록들의 가운데 값, 세로 선은 가장 작은 값~큰 값). 점선은 진단서의 대표 값(세션 중앙값)입니다.' % E(big_name),
                tbl(['날짜', '%s 몫' % big_name, '이름만·잘림'], [(d, '%d%%' % sh, nn) for d, sh, nn in pts5]))
    if big and ser:
        idle_src = {x['source'] for x, _, _ in ie if x['source'].startswith('plugin:')}
        def parts_of(x):
            bs = x.get('by_source') or {}
            b_, i_ = bs.get('plugin:' + big_name, 0), sum(bs.get(k, 0) for k in idle_src)
            return b_, i_, max(0, x['chars'] - b_ - i_)
        key = lambda x: (x['chars'], clipped(x), tuple(sorted((x.get('by_source') or {}).items())))
        cnt = Counter(key(x) for x in ser)
        common = next(x for x in ser if key(x) == cnt.most_common(1)[0][0])
        rows2 = [('가장 흔한 목록' if cnt[key(common)] > 1 else '가장 이른 목록', common)] + ([('가장 최근 목록', ser[-1])] if key(ser[-1]) != key(common) else [])
        chs = sorted(x['chars'] for x in ser)
        capv = chs[len(chs) // 2] if cap.get('hit') and not OFF else None   # 끈 것이 있으면 상한에 머문 값은 끄기 전 이야기라 추정 줄을 그리지 않는다
        cmax = max([x['chars'] for _, x in rows2] + [capv or 0])
        Xc = lambda v: 200 + (CW - 290) * v / (cmax or 1)
        g, y = [hatch('h2', IDLEC), PAT2], 8
        for lab, x in rows2:
            b_, i_, k_ = parts_of(x)
            g.append(txt(0, y + 13, '%s (%s)' % (lab, (x.get('day') or '날짜 모름')[5:] if x.get('day') else '날짜 모름'), col=INK))
            x0 = 200
            for v, col, nm in ((b_, ECC, big_name), (i_, 'url(#p2dot)', '안 부른 다른 것'), (k_, 'url(#p2line)', '쓰는 것')):
                if v:
                    g.append('<rect x="%.1f" y="%d" width="%.1f" height="18" rx="3" fill="%s"><title>%s %s자</title></rect>' % (x0, y, max(1, Xc(v) - 200 - 2), col, E(nm), num(v)))
                    x0 += Xc(v) - 200
            g.append(txt(Xc(x['chars']) + 8, y + 13, '%s자' % num(x['chars']), bold=True, col=INK))
            g.append(txt(200, y + 32, '이름만 실리거나 설명이 잘린 항목 %s/%s개' % (num(clipped(x)), num(x.get('items') or 0))))
            y += 46
        if capv:
            b_, i_, k_ = parts_of(rows2[-1][1])
            g.append(txt(0, y + 13, '%s%s 끄면(추정)' % (big_name, josa(big_name, '을', '를')), col=INK))
            g.append('<rect x="200" y="%d" width="%.1f" height="18" rx="3" fill="url(#p2dot)"/><rect x="%.1f" y="%d" width="%.1f" height="18" rx="3" fill="url(#p2line)"/>' % (y, max(1, Xc(i_) - 200 - 2), Xc(i_), y, max(1, Xc(i_ + k_) - Xc(i_) - 2)))
            g.append('<rect x="%.1f" y="%d" width="%.1f" height="18" rx="3" fill="url(#h2)" stroke="%s" stroke-dasharray="4 2"><title>추정</title></rect>' % (Xc(i_ + k_), y, max(2, Xc(capv) - Xc(i_ + k_)), INK2))
            g.append(txt(200, y + 32, '빗금 = 이름만 실리거나 잘린 항목이 설명을 되찾아 다시 찰 수 있는 자리(추정)'))
            cmin_, cmax_ = min(chs), max(chs)
            g.append('<rect class="capband" x="%.1f" y="2" width="%.1f" height="%d" fill="#9ca3af" fill-opacity="0.18"><title>목록 합이 머문 범위 %s~%s자</title></rect>' % (Xc(cmin_), max(2, Xc(cmax_) - Xc(cmin_)), y + 20, num(cmin_), num(cmax_)))
            g.append(txt(200, y + 64, '회색 띠 = 목록 합이 머문 범위 %s~%s자(세션 %d개)' % (num(cmin_), num(cmax_), len(chs))))
            g.append('<line x1="%.1f" y1="2" x2="%.1f" y2="%d" stroke="%s" stroke-width="1.5" stroke-dasharray="5 3"/>' % (Xc(capv), Xc(capv), y + 22, INK) + txt(Xc(capv) - 4, y + 50, '목록 합이 머문 값 약 %s자(관찰값)' % num(capv), 'end', col=INK))
            y += 70
        lab2 = '세션마다 읽는 목록의 몫. ' + ' '.join('%s(%s): %s %s자, 안 부른 다른 것 %s자, 쓰는 것 %s자, 합 %s자.' % ((l, x.get('day') or '날짜 모름', big_name) + tuple(num(v) for v in parts_of(x)) + (num(x['chars']),)) for l, x in rows2) + (' 끄면 빈자리를 다른 항목의 설명이 채워 합은 약 %s자 근처에 머물 것으로 추정.' % num(capv) if capv else '')
        sw = lambda f: '<svg width="22" height="12"><rect width="22" height="12" rx="2" fill="%s"/></svg>' % f
        CH2 = fig('c2', '④ 세션마다 읽는 목록을 무엇이 차지하나 — 효과가 아니라 몫<div class="leg">%s %s · %s 안 부른 다른 것 · %s 쓰는 것</div>' % (sw(ECC), E(big_name), sw('url(#p2dot)'), sw('url(#p2line)')),
                  '<svg viewBox="0 0 %d %d" role="img" aria-label="%s" style="width:100%%;max-width:%dpx;height:auto;display:block">%s</svg>' % (CW, y + 4, E(lab2), CW, ''.join(g)), '',
                  tbl(['목록', '날짜', '같은 목록 세션', big_name, '안 부른 다른 것', '쓰는 것', '합', '이름만·잘림'],
                      [(l, x.get('day') or '날짜 모름', cnt[key(x)]) + tuple(num(v) for v in parts_of(x)) + (num(x['chars']), num(clipped(x))) for l, x in rows2]))
    try:
        import datetime as _dt
        d0, d1 = _dt.date.fromisoformat(_D.local_day(SINCE)), _dt.date.fromisoformat(_D.local_day(S['end']))
        dlist = [(d0 + _dt.timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]
    except Exception:
        dlist = []
    bday = Counter(_D.local_day(b0[0]) for b0 in S.get('blocks') or [] if b0 and b0[0])
    hday = Counter()
    for h0 in (big['hook_list'] if big else []):
        hday.update(h0['runs'].get('days') or {})
    if dlist and (bday or hday):
        def daybars(cnts, col, fill, fmt, what):
            n = len(dlist); bw = (CW - 70.0) / n
            vmax = max(cnts.values() or [1]) or 1
            mean = sum(cnts.get(d, 0) for d in dlist) / float(days or n)   # 하루 평균은 진단 기간(일)으로 — 위 칸·효과 줄과 같은 분모
            g = [hatch('h4', col)] if fill.startswith('url') else []
            for i, d in enumerate(dlist):
                v = cnts.get(d, 0)
                if v:
                    hgt = 56.0 * v / vmax
                    g.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2" fill="%s" stroke="%s"><title>%s %s</title></rect>' % (60 + i * bw + 1, 62 - hgt, max(1, bw - 2), hgt, fill, col, d[5:], E(fmt(v))))
            my = 62 - 56.0 * mean / vmax
            g.append('<line x1="60" y1="62" x2="%d" y2="62" stroke="%s"/><line x1="60" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-dasharray="4 3"/>' % (CW - 10, INK2, my, CW - 10, my, INK))
            g.append(txt(0, 14, what, bold=True, col=INK) + txt(0, 30, '하루 평균', col=INK2) + txt(0, 44, fmt(mean), col=INK))
            g.append(txt(60, 76, dlist[0][5:]) + txt(CW - 10, 76, dlist[-1][5:], 'end'))
            top_d = max(cnts.items(), key=lambda kv: (kv[1], kv[0]))
            return g, top_d, mean
        svgs, rows4, labs = [], [], []
        if bday:
            g, tb, mb = daybars(bday, INK, INK, lambda v: '%s번' % (num(v) if isinstance(v, int) else ('%.1f' % v if v < 10 else '%.0f' % v)), '훅이 도구를 막음')
            svgs.append('<svg viewBox="0 0 %d 82" role="img" aria-label="%s" style="width:100%%;max-width:%dpx;height:auto;display:block">%s</svg>' % (CW, E('날짜별 막힘 횟수. 하루 평균 %.1f번, 가장 많은 날 %s %d번.' % (mb, tb[0][5:], tb[1])), CW, ''.join(g)))
            labs.append('가장 많은 날 %s %d번' % (tb[0][5:], tb[1]))
            nd_ = sum(1 for d in dlist if bday.get(d))
            labs.append('막힌 날만 보면 하루 평균 %s번(막힌 날 %d일)' % (format(round(sum(bday.values()) / float(nd_), 1), 'g') if nd_ else '0', nd_))
        if hday:
            g, th, mh = daybars(hday, ECC, 'url(#h4)', secs, '%s 훅 실행 시간' % big_name)
            svgs.append('<svg viewBox="0 0 %d 82" role="img" aria-label="%s" style="width:100%%;max-width:%dpx;height:auto;display:block">%s</svg>' % (CW, E('날짜별 %s 훅 실행 시간. 하루 평균 %s, 가장 긴 날 %s %s.' % (big_name, secs(mh), th[0][5:], secs(th[1]))), CW, ''.join(g)))
            labs.append('가장 긴 날 %s %s' % (th[0][5:], secs(th[1])))
        CH4 = fig('c4', '② 하루 단위로 보기 — %s' % ' · '.join(labs), ''.join(svgs),
                  '점선은 하루 평균입니다. 훅 실행 시간은 함께 도는 훅을 더한 값이라 실제로 기다린 시간보다 클 수 있습니다. ■ 계산',
                  tbl(['날짜', '막힘', '%s 훅 시간' % (big_name or '')], [(d[5:], bday.get(d, 0), secs(hday.get(d, 0)) if hday.get(d) else '–') for d in dlist if bday.get(d) or hday.get(d)]))
    plain = lambda x: re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', x))).strip()
    SRCT = {'m': '실측', 'c': '계산', 'g': 'Claude 어림'}
    # 끈 뒤에도 효과가 남게: 지금은 꺼 둔 플러그인을 쟀던 실측과 끄기 전 막힘(실사용 후기 2회차)
    rows_e = rows_e if big else []
    off_m = next((m for m in MEAS if m.get('saved') and MS.get('base') and m.get('source') in {'plugin:' + p['name'] for p in T['plugins'] if not p['on']}), None)
    if off_m or OFF_BLK:
        nm_ = off_m['source'][len('plugin:'):] if off_m else ', '.join(OFF_BLK_NAMES)
        own = OFF_BLK if not off_m or OFF_BLK_NAMES == [nm_] else 0
        v_ = ' · '.join(x_ for x_ in (('첫 답 전에 읽는 양 <b class="good">−%d%%</b>(실측)' % round(100 * off_m['saved'] / MS['base'])) if off_m else '',
                                      ('%d일 동안 %s번이던 막힘은 앞으로 사라질 것으로 예상' % (days, num(own))) if own else '') if x_)
        row_ = ('끈 효과', '%s%s 껐습니다: %s' % (E(nm_), josa(nm_, '을', '를'), v_), '앞으로 여는 세션부터 듭니다. 막힘은 막힘 글이 이 플러그인 파일에 있는 것만 셌습니다. 끄기 전 기록이 기간에서 빠질 때까지 부록의 숫자에는 남아 있습니다.', src('m') if off_m else src('c'))
        rows_e = rows_e + [row_]
        eff += '<div class="eff"><div class="er"><b>%s</b><div><div>%s</div><div class="dim">%s</div></div><div>%s</div></div></div>' % row_
    eff_sum = [dict(k=r_[0], v=plain(r_[1]), d=plain(r_[2]), src=next((t for k_, t in SRCT.items() if r_[3] and src(k_) == r_[3]), '')) for r_ in rows_e]
    render.summary = dict(one=plain(ONE2), todo=short_todo, badge=BADGE, eff=eff_sum, unknown=UNKNOWN, days=days,
                          start=S.get('start_median'), start_word=_D.judge('start_tokens', S.get('start_median')), blocks=blk_on, only=ONLY, idle_names=[x[0]['source'].replace('plugin:', '', 1) for x in ie],   # 앱 홈의 숫자 셋과 "확인한 것"
                          big=dict(name=big_name, uses=big['uses'], blocks=big['blocks'], hooks=sum(1 for h0 in big['hook_list'] if h0['runs']['runs']), days=days) if big else None)   # 앱 홈에 보일 것(글자만)
    nos, chs_ = iter('①②③④'), []
    for c_ in (CH1, CH4, CH5, CH2):   # 화면에 나오는 순서
        chs_.append(re.sub(r'<figcaption>[①②③④]', lambda m: '<figcaption>' + next(nos), c_, count=1) if c_ else '')
    CH1, CH4, CH5, CH2 = chs_
    summ = ['<h2 id="sum">요약</h2><div class="card sum">',
            CHANGE, '<div class="hero"><div class="hero-l">%s%s%s</div>%s</div>' % (badge, FIRST, ONE2, kpi if pct is not None else ''),
            '<div class="sh">근거 숫자 <small class="dim">— 판정 기준은 부록에</small></div>', TILES,
            '<div class="sh">할 일</div>' + (('<ol class="todo">%s</ol><div class="dim"><a href="#how">바꾸는 법</a>: 직접(/plugin, /mcp, claude.ai 연결은 claude.ai 설정) 또는 준비된 글을 복사해 Claude Code에 붙여 넣기. 앱은 파일을 바꾸지 않습니다</div>' % ''.join(todo)) if todo else '<div>지금 할 일이 없습니다.</div>'),
            '<div class="dim">다시 검사할 때: 플러그인을 새로 깔았거나, 규칙을 크게 고쳤거나, 한 달쯤 지났을 때면 됩니다.</div>',
            '<details class="more" id="more"><summary>상세 내용: 효과·그림·근거</summary>', kpi if pct is None else '', eff, CH1, TILES2, CH4,
            CH5, CH2 or ('' if not BARS else '<div class="sh">세션마다 읽는 목록을 무엇이 차지하나 <small class="dim">— 효과가 아니라 몫. %s초록 안 부른 다른 것 · 파랑 쓰는 것</small></div>' % (('주황 %s · ' % E(big_name)) if big_name else '') + BARS), OFFNOTE, capnote,
            ''.join(MEAS_HTML),
            '<div class="sh">근거</div><ul><li>이 PC의 대화 기록(최근 %d일)과 디스크에서 센 값 — 계산·실측·Claude 어림은 따로 표시. 세션 수·목록·첫 답 전 토큰은 사람 세션 %d개 기준이고, 막힘·훅 실행·부른 기록·따로 실행은 프로그램 세션·하위 에이전트까지 <b>모든 기록</b>에서 셈</li>'
            '<li>아래 숫자 %d개(%s)는 직접 세어 볼 수 있습니다 — <a href="#trust">세어 보는 명령</a> · <a href="#trust">진단 한계</a> · <a href="#judge">판정 기준</a></li></ul></details></div>' % (S['days'], S['sessions'], len(RC),
                ', '.join('%s %s' % (E(re.sub(r'\([^()“”]*\)$', '', lab.split(' — ')[0]).strip()), num(want)) for lab, want, _c in RC)),
            '<h2 class="apx">부록 — 근거와 자세한 내용</h2>',
            '<nav class="toc">%s</nav>' % ' · '.join('<a href="#%s">%s</a>' % kv for kv in (
                ('concl', '개선안'), ('trust', '근거·판정 기준'), ('docs', '내 문서'), ('s1', '1. 구조'), ('s2', '2. 훅 차단·재작업'),
                ('s3', '3. 미사용 항목'), ('s4', '4. 세부 내역'), ('gloss', '용어 설명')))]
    order = ['head', '\x00SUM', 'know', 'why', 'concl', 'trust', 'docs', 's1', 's2', 's3', 's4', 'gloss']   # "요약"를 맨 위로(쓰는 이유·용어 설명은 그 뒤)
    out = []
    for k in order:
        out += summ if k == '\x00SUM' else segs.get(k, [])
    out.append('<script>addEventListener("beforeprint",function(){document.querySelectorAll("details:not(.rq)").forEach(function(d){d.open=true})})</script>')   # 인쇄할 때 접힌 칸을 펼침
    out.append('</main></body></html>')   # 닫는 태그는 맨 끝 한 곳에서만(조각을 옮겨도 문서 밖으로 밀리지 않게)
    doc = '\n'.join(out)
    if SHARE:
        doc = share_band(doc, SH, MK)
    # 그림 접근성: 설명(aria-label)이 있는 큰 그림은 role=img, 나머지(옆 글에 같은 숫자가 있는 작은 막대)는 꾸밈으로 건너뜀
    doc = re.sub(r'<svg(?![^>]*aria-(?:label|hidden))([^>]*)>', lambda m: '<svg aria-hidden="true"%s>' % m.group(1).replace(' role="img"', ''), doc)
    return doc


UUID_RE = re.compile(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}')


def _enc_path(x):
    """Claude Code가 프로젝트 폴더 이름을 만드는 꼴: 영문·숫자가 아닌 글자는 모두 -"""
    return re.sub(r'[^A-Za-z0-9]', '-', x)


HOOK_GENERIC = {'plugin-hook-bootstrap', 'run-with-flags', 'node', 'bash', 'sh', 'python3', 'python'}
HOOK_SCRIPT_RE = re.compile(r'[\w./${}-]+\.(?:js|mjs|py|sh|cmd)\b')


def hook_scripts(command):
    """명령에 나오는 스크립트 파일 이름들(확장자 뺌, 여러 훅을 대신 띄우는 공통 스크립트는 뺌)"""
    return [x for x in (os.path.basename(y).rsplit('.', 1)[0] for y in HOOK_SCRIPT_RE.findall(command)) if x not in HOOK_GENERIC]


def hook_name(h):
    """원본 진단서의 훅 이름: 사람이 적은 상태 글 → 스크립트 이름(+ 마지막 인자) → 명령 앞부분"""
    if h.get('status'):
        return h['status']
    c = h['command']
    if '.orca/agent-hooks/' in c:
        return 'Orca 알림'
    m = re.search(r'aif\.mjs\s+([\w.-]+(?:\s+[\w.-]+)?)', c)
    if m:
        return 'aif ' + m.group(1)
    names = hook_scripts(c)
    if names:
        return names[-1] + (' ' + c.split()[-1] if c.split()[-1].isidentifier() and c.split()[-1] != names[-1] else '')
    return c[:40] + ('…' if len(c) > 40 else '')


class ShareMask:
    """공유용: 결과 자료를 가린 사본으로 바꾼다(그리기 전에). 경로는 뿌리(설정 폴더·작업 폴더·홈)를 이름표로 바꾸고,
    hide(프로젝트 이름도 가리기)면 아는 꼴이 아닌 폴더·파일 이름은 모두 번호로 바꾼다(허용 목록). 서로 다른 경로는 가린 뒤에도 서로 다르다(줄 수·숫자가 원본과 같게)."""
    # 그대로 두는 이름(Claude Code가 정한 폴더·파일)
    KEEP = {'.claude', '.claude.json', 'projects', 'memory', 'skills', 'agents', 'commands', 'rules', 'hooks', 'plugins', 'synced', 'worktrees', 'CLAUDE.md', 'CLAUDE.local.md', 'AGENTS.md',
            'GEMINI.md', 'MEMORY.md', 'SKILL.md', 'settings.json', 'settings.local.json', '.mcp.json', 'history.jsonl'}
    OWN = {'rules': '규칙', 'agents': 'agent', 'commands': '명령', 'skills': 'skill'}      # 직접 만든 것이 드는 폴더 → hide에서 붙일 이름
    TOOLDIRS = {'.claude', '.orca', '.codex', '.agents', '.gemini', '.cursor', '.local', '.config', '.npm', '.nvm'}      # 홈 바로 아래의 도구 폴더
    SYSTEM = ('/usr', '/bin', '/sbin', '/etc', '/System', '/Library', '/Applications', '/opt/homebrew')
    WORDS = {'claude', 'code', 'skill', 'skills', 'plugin', 'plugins', 'agent', 'agents', 'hook', 'hooks', 'mcp', 'user', 'home', 'root'}   # 사용자 이름이 이런 낱말이면 글에서는 바꾸지 않음
    ENUM = {'kind', 'type', 'scope', 'load', 'event', 'mode', 'begin', 'end', 'day', 'at', 'modified', 'first', 'last', 'earliest_log'}   # 정해진 값만 드는 칸
    PATHS = {'path', 'file', 'cwd', 'root', 'chain', 'paths', 'found_in', 'found_prefix_in', 'config', 'claude_json', 'history', 'settings', 'cwds', 'session_cwds', 'skipped', 'excluded'}   # 값 전체가 경로인 칸
    STOP = r'\s"\'`<>|,;()\[\]{}'                       # 글 속 경로가 끝나는 글자

    def __init__(self, r, hide=False, home=None):
        self.hide = bool(hide)
        self.home = (home or os.path.expanduser('~')).rstrip('/')
        self.enc = _enc_path(self.home)
        self.cfg = os.path.normpath(str((r.get('read') or {}).get('config') or os.path.join(self.home, '.claude')))
        self.labels, self.used, self.out = {}, {}, {}
        S, T = r.get('scan') or {}, r.get('structure') or {}
        cw = list(S.get('cwds') or []) + list(S.get('session_cwds') or []) + [q.get('cwd') for q in T.get('projects') or []]
        cw = {str(c).rstrip('/') for c in cw if isinstance(c, str) and c.startswith('/')}
        # 작업 폴더(어디에 있든): 홈·그 위 폴더·설정 폴더 안은 뺌
        self.roots = sorted(c for c in cw if c and c != self.home and not self.home.startswith(c + '/') and not self.within(c, self.cfg))
        self.plugroots = sorted({str(x).rstrip('/') for q in T.get('plugins') or [] for x in q.get('paths') or [] if str(x).startswith('/') and not self.within(str(x), self.cfg)})
        # 사용자 이름: 점·밑줄·띄어쓰기를 다른 기호로 바꿔 쓴 꼴도(john.doe → john-doe)
        user = os.path.basename(self.home)
        bits = [x for x in re.split(r'[\W_]+', user) if x]
        core = r'[\W_]?'.join(re.escape(x) for x in bits)
        self.user_re = re.compile(r'(?<![A-Za-z])%s(?![A-Za-z])' % core, re.I) if len(user) >= 3 and bits else None      # 글: 낱말로 나올 때
        self.user_in = (re.compile(core, re.I) if len(user) >= 3 else re.compile(r'(?<![^\W_])%s(?![^\W_])' % core, re.I)) if bits else None   # 폴더 이름: 어디에 붙어 있어도
        self.user_word = user.lower() in self.WORDS
        # 이름표: 작업 폴더와, 되찾을 수 없는 기억 폴더 이름(-Users-이름-…)
        self.byenc = {}
        for c in self.roots:
            self.byenc.setdefault(_enc_path(c), c)
        mem = set()
        for x in list((T.get('files') or {})) + [d.get('path') for d in (r.get('content') or {}).get('docs') or []] + list(S.get('start_docs') or {}):
            m = re.search(r'/projects/(-[^/]+)/', str(x or ''))
            if m and m.group(1) != self.enc and m.group(1) not in self.byenc:
                mem.add(m.group(1))
        self.memonly = sorted(mem)
        for k in self.roots + self.memonly:
            self.label(k)
        self.known = len(self.labels)      # 가릴 프로젝트 수(공유하기 시트와 맨 위 띠가 같은 수)
        self.tokens = {x.lower() for c in self.roots for x in (c[len(self.home) + 1:] if self.within(c, self.home) else c).split('/') if len(x) >= 2}
        alts = sorted(set([self.home, self.cfg] + (self.roots if self.hide else [])), key=len, reverse=True)
        encs = sorted({_enc_path(c) for c in self.roots} | {self.enc}, key=len, reverse=True)
        self.text_re = re.compile(r'(?P<root>(?:%s)(?![\w.-])(?:/[^%s]*)?)|(?P<enc>(?<![A-Za-z0-9-])(?:%s)(?![A-Za-z0-9])(?:-[A-Za-z0-9-]*)?)|(?P<abs>(?<![\w:/.~$}-])~?/[^\s/%s]+/[^%s]*)'
                                  % ('|'.join(re.escape(x) for x in alts), self.STOP, '|'.join(re.escape(x) for x in encs), self.STOP, self.STOP))

    @staticmethod
    def within(p, base):
        return p == base or p.startswith(base + '/')

    def label(self, k):
        if k not in self.labels:
            n = len(self.labels)
            self.labels[k] = '프로젝트 ' + (chr(ord('A') + n) if n < 26 else str(n + 1))
        return self.labels[k]

    def number(self, what, key, ext=''):
        """모르는 이름 → "폴더 3"처럼 번호로(같은 것은 같은 번호)"""
        d = self.used.setdefault(what, {})
        return '%s %d%s' % (what, d.setdefault(key, len(d) + 1), ext)

    def comp(self, parent, x, glued=True):
        """폴더·파일 이름 하나에서 사용자 이름만 가림. 가린 뒤 옆 폴더와 같아지면 번호를 붙인다"""
        if x in self.KEEP or not self.user_in:
            return x
        y = (self.user_in if glued else (self.user_re or self.user_in)).sub('(사용자)', x)
        if y != x:
            base, n = y, 2
            while self.out.setdefault((parent, y), x) != x:
                y = '%s-%d' % (base, n); n += 1
        return y

    def comps(self, parent, rest, glued=True):
        o = []
        for x in rest:
            o.append(self.comp(parent, x, glued))
            parent += '/' + x
        return o

    def inside(self, base, rest):
        """hide: 작업 폴더·홈·홈 밖의 뿌리 아래 — 아는 이름만 남기고, 중간 폴더는 하나로 묶어 번호로(깊이가 보이지 않게)"""
        if not rest:
            return []
        if '.claude' in rest:
            i = rest.index('.claude')
            return self.inside_dirs(base, rest[:i]) + ['.claude'] + self.dotclaude('/'.join([base] + rest[:i + 1]), rest[i + 1:])
        full, last = '/'.join([base] + rest), rest[-1]
        tail = last if last in self.KEEP else self.number('파일', full, os.path.splitext(last)[1]) if os.path.splitext(last)[1] else self.number('폴더', full)
        return self.inside_dirs(base, rest[:-1]) + [tail]

    def inside_dirs(self, base, dirs):
        return [self.number('폴더', '/'.join([base] + dirs))] if dirs else []

    def dotclaude(self, base, rest):
        """hide: .claude 같은 도구 폴더 안 — Claude Code가 정한 이름과 플러그인이 준 것만 남기고, 직접 만든 규칙·agent·명령·skill 이름은
        프로젝트 이름과 비교하지 않고 모두 번호로(사람 결정 2026-12-24 — 비교하면 줄임말·붙여 쓴 이름이 빠짐)"""
        if not rest or rest[0] == 'plugins':
            return self.comps(base, rest, glued=False)
        top, sub = rest[0], rest[1:]
        full = '/'.join([base] + rest)
        if top in self.OWN and sub:
            n = 2 if top == 'skills' and sub[0] == 'synced' and len(sub) > 2 else 0      # skills/synced/<계정 번호>/이름
            head, sub = [top] + sub[:n], sub[n:]
            if top == 'skills':
                at = '/'.join([base] + head + sub[:1])
                return head + [self.number('skill', at, os.path.splitext(sub[0])[1] if len(sub) == 1 else '')] + self.inside(at, sub[1:])
            return head + [self.number(self.OWN[top], full, os.path.splitext(sub[-1])[1])]
        if top == 'hooks' and len(sub) == 1:      # 훅 스크립트 파일 이름은 훅 표에도 남기는 것(사람 결정 3)
            nm, ext = os.path.splitext(sub[0])
            return [top, self.script(nm) + ext]
        if top in self.KEEP and sub:
            return [top] + self.inside(base + '/' + top, sub)
        return self.inside(base, rest)

    def script(self, nm):
        """훅 스크립트 이름: hide면 작업 폴더 이름이 어디에든 든 것은 번호로"""
        flat = lambda x: re.sub(r'[\W_]', '', x.lower())
        parts = set(re.split(r'[\W_]+', nm.lower()))
        if self.hide and any(t in parts or (len(flat(t)) >= 3 and flat(t) in flat(nm)) for t in self.tokens):
            return self.number('이름', nm)
        return self.text(nm)

    def path(self, p):
        """절대 경로 하나 → 가린 경로"""
        p = p.rstrip('/') or '/'
        if p == self.home:
            return '~'
        bases = [b for b in [self.home, self.cfg] + ((self.roots + self.plugroots) if self.hide else []) if self.within(p, b)]
        b = max(bases, key=len) if bases else ''
        rest = [x for x in p[len(b):].split('/') if x]
        if b == self.cfg and b != self.home:
            if self.within(b, self.home):
                rel = b[len(self.home) + 1:].split('/')
                head = ['~'] + (self.comps(self.home, rel) if not self.hide or rel[0] in self.TOOLDIRS else ['(설정 폴더)'])
            else:
                head = ['(설정 폴더)'] if self.hide else self.comps('', b.split('/'))
            if rest[:1] == ['projects'] and len(rest) > 1:
                names = self.comps(b + '/' + rest[1], rest[2:])
                if self.hide and rest[2:3] == ['memory'] and rest[3:] and rest[-1] != 'MEMORY.md':   # 기억 파일 이름에는 프로젝트 이름이 들어 있곤 함
                    names = ['memory', self.number('기억', p, os.path.splitext(rest[-1])[1])]
                return '/'.join(head + ['projects', self.encdir(rest[1])] + names)
            return '/'.join(head + (self.dotclaude(b, rest) if self.hide else self.comps(b, rest, glued=False)))
        if b in self.labels and self.hide:
            return '/'.join(['~' if self.within(b, self.home) else '(홈 밖)', self.labels[b]] + self.inside(b, rest))
        if self.hide and b in self.plugroots and b != self.home:
            return '/'.join(['~' if self.within(b, self.home) else '(홈 밖)', self.number('플러그인 폴더', b)] + self.inside(b, rest))
        if b == self.home:
            if self.hide and rest[0] not in self.TOOLDIRS | self.KEEP:
                return '/'.join(['~'] + self.inside(b, rest))
            if self.hide and len(rest) > 1 and rest[0] in self.TOOLDIRS:
                return '/'.join(['~', rest[0]] + self.dotclaude(b + '/' + rest[0], rest[1:]))
            return '/'.join(['~'] + self.comps(b, rest))
        if self.hide and not any(self.within(p, x) for x in self.SYSTEM):
            return '/'.join(['(홈 밖)'] + self.inside('', rest))
        return '/' + '/'.join(self.comps('', rest))

    def encdir(self, x):
        """기억 폴더 이름(-Users-이름-work-x)"""
        if x == self.enc:
            return '(홈)' if self.hide else '-'
        if self.hide:
            return self.label(self.byenc.get(x, x))
        if x in self.byenc:
            return _enc_path(self.path(self.byenc[x]))      # 가린 작업 폴더와 같은 꼴 → 그 폴더의 이름으로 보임
        if x.startswith(self.enc + '-'):
            return '--' + self.comp('', x[len(self.enc) + 1:])
        return self.comp('', x)

    def text(self, t):
        """글: 그 안의 경로와 낱말로 나온 사용자 이름만 가림(그 밖의 글은 그대로)"""
        def one(m):
            x = m.group(0)
            if m.group('enc'):
                return self.encdir(x)
            end = re.search(r'[.:]+$', x)                  # 문장 끝의 점·쌍점은 경로가 아님
            end = end.group(0) if end else ''
            x = x[:len(x) - len(end)] if end else x
            return (self.path(self.home + x[1:] if x.startswith('~') else x) + end)
        t = self.text_re.sub(one, t)
        return self.user_re.sub('(사용자)', t) if self.user_re and not self.user_word else t

    def value(self, v, field='', data=False):
        """data: 이 사전의 열쇠가 칸 이름이 아니라 자료(경로·플러그인·기능 이름)"""
        if isinstance(v, dict):
            o = {}
            for k, x in v.items():
                k_ = str(k)
                isdata = data or '/' in k_ or ':' in k_
                nk = (self.path(k_) if k_.startswith('/') else self.text(k_)) if isdata else k
                o[nk] = self.value(x, field if isdata else k_, data=k_ in ('use_items', 'use_keys') or (isdata and field in ('use_items', 'use_keys')))
            return o
        if isinstance(v, (list, tuple)):
            return [self.value(x, field) for x in v]
        if not isinstance(v, str) or not v or field in self.ENUM:
            return v
        return self.path(v) if field in self.PATHS and v.startswith('/') else self.text(v)

    def apply(self, r):
        """자료 전체의 가린 사본. 훅 이름은 스크립트 파일 이름만 남기고(인자·상태 글은 뺌) 명령·상태 글은 지운다"""
        r = copy.copy(r)
        T = r['structure'] = copy.copy(r['structure'])
        blk = {os.path.basename(p).rsplit('.', 1)[0] for b in r.get('rx') or [] if b.get('kind') == 'block' for p in b.get('found_in') or []}
        self.hooks = len({h['command'] for h in T['hook_list']})
        hl = []
        for h in T['hook_list']:
            c = h['command']
            nm = (hook_scripts(c) or [''])[0]
            orca = '.orca/agent-hooks/' in c
            hl.append(dict(h, share_name='Orca 알림' if orca else (self.script(nm) if nm else ('%s 훅(이름 없음)' % h.get('event', '')).strip()), share_blk=hook_name(h) in blk,
                           matcher=h.get('matcher') if re.fullmatch(r'[\w|.*-]*', str(h.get('matcher') or '')) else '(조건 가림)',      # 도구 이름만 남김
                           command='(가림).orca/agent-hooks/' if orca else '(가림)', status=''))
        T['hook_list'] = hl
        return self.value(r)


def share_projects(r, home=None):
    """공유하기 시트의 "가릴 프로젝트 N개: 예…" — 공유용이 "프로젝트 A"로 바꾸는 것과 같은 목록(이 PC 화면에만 보임)"""
    m = ShareMask(r, True, home)
    names = [os.path.basename(c) for c in m.roots] + [c[len(m.enc) + 1:] if c.startswith(m.enc + '-') else c.strip('-') for c in m.memonly]
    return dict(n=m.known, examples=names[:3])


SHOWN_RE = re.compile(r'~(?=[/<"&])|\(사용자\)|\(홈 밖\)|\(설정 폴더\)')      # 공유용에 보이는 가린 경로·이름 자리


def share_band(doc, SH, mk):
    """맨 위 띠에 가린 개수를 넣고, 세션 번호(UUID)를 세션 1, 2…로"""
    SH['paths'], SH['hooks'], SH['projects'] = len(SHOWN_RE.findall(doc)), mk.hooks, mk.known if mk.hide else 0
    seen = {}

    def sid(m):
        k = m.group(0).lower()
        if k not in seen:
            seen[k] = '세션 %d' % (len(seen) + 1)
        return seen[k]
    doc = UUID_RE.sub(sid, doc)
    SH['sessions'] = len(seen)
    hid = [x for x in (('친 글', SH['prompts'], '곳'), ('막힌 명령 원문', SH['commands'], '줄'), ('문서·기억 인용', SH['quotes'], '곳'), ('사용자 이름이 든 경로', SH['paths'], '곳'),
                       ('훅 명령 원문', SH['hooks'], '개'), ('세션 번호', SH['sessions'], '개'), ('다른 프로젝트 이름', SH['projects'], '개')) if x[1]]
    band = ('<div class="shareband"><b>공유용</b> — 이 판은 다른 사람에게 건네려고 가린 판입니다. 가린 것: %s. 결론과 숫자는 원본과 같습니다 · 이 PC 한 대의 결과입니다.'
            '<div class="dim">%s 회사 밖 서비스에 올리기 전에 회사 규정을 확인하세요.</div></div>'
            % (' · '.join('%s %s%s' % (a, format(n, ','), u) for a, n, u in hid) or '가릴 것이 없었습니다',
               '플러그인·MCP 이름과 훅 스크립트 파일 이름은 남아 있습니다. 직접 만든 규칙·agent·명령·skill 이름은 번호로 바꿨습니다.' if mk.hide else '프로젝트·폴더 이름, 플러그인·MCP·skill 이름, 훅 스크립트 파일 이름은 남아 있습니다.'))
    render.share_info = dict(SH)
    return doc.replace('\x00SHAREBAND', band, 1)


def write_whole(path, text):
    """다 만든 글을 옆 파일에 쓴 뒤 바꿔 넣는다(중간에 실패해도 있던 파일이 비지 않게)"""
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf8') as f:
        f.write(text)
    os.replace(tmp, path)


def josa(word, a, b):
    """받침에 맞는 조사(을/를·은/는·이/가). 영어·숫자는 읽는 소리로: -ng·-k·-m·-n·-l(러닝·훅·노트북·피엘)과 0·1·3·6·7·8은 받침 있음, 그 밖(브라우저·이씨씨)은 없음"""
    w_ = str(word or '').strip()
    if not w_:
        return b
    c = w_[-1]
    if '가' <= c <= '힣':
        return a if (ord(c) - 0xAC00) % 28 else b
    low = w_.lower()
    if low.endswith(('ng', 'k', 'm', 'n', 'l')) or c in '013678':
        return a
    return b


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    share_only = '--share-only' in a      # 공유용만 다시
    hide = '--hide-projects' in a         # 시험 중: 0.8.0 앱에서는 뺌(빠지는 꼴이 남아 있음 — 다음 버전에서 다시 정함)
    a = [x for x in a if x not in ('--share-only', '--hide-projects')]
    if len(a) != 2:
        sys.exit('쓰는 법: python3 report.py [--share-only] [--hide-projects] <결과 json> <출력 html>')
    r = json.load(open(a[0], encoding='utf8'))
    out = os.path.abspath(a[1])
    d = os.path.dirname(out)
    try:   # 앱이 진단서 폴더에 둔 검사 결과 요약(없으면 진단서만으로)
        r['app'] = json.load(open(os.path.join(d, 'app.json'), encoding='utf8'))
    except (OSError, ValueError):
        pass
    smp = os.path.join(d, 'summary.json')
    if share_only:
        summ = json.load(open(smp, encoding='utf8')) if os.path.exists(smp) else {}
    else:
        write_whole(out, render(copy.deepcopy(r), out))
        summ = dict(getattr(render, 'summary', {}) or {})
    day = str((r.get('scan') or {}).get('end') or '')[:10] or '날짜모름'
    try:
        import diagnose as _D2
        day = _D2.local_day((r.get('scan') or {}).get('end')) or day
    except Exception:
        pass
    shf = '진단서-공유용-%s.html' % day
    render.share_info = {}
    write_whole(os.path.join(d, shf), render(copy.deepcopy(r), os.path.join(d, shf), share=True, hide_projects=hide))
    summ['share'] = dict(file=shf, hide_projects=hide, hidden=dict(getattr(render, 'share_info', {}) or {}),
                         projects=share_projects(r))   # 공유하기 시트: "가릴 프로젝트 N개: 예…"(이 PC 화면에만)
    write_whole(smp, json.dumps(summ, ensure_ascii=False))
    print(out)

if __name__ == '__main__':
    main()
