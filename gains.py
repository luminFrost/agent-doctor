#!/usr/bin/env python3
"""잃은 시간: 대화 기록에서 막히고 다시 하느라, 훅이 도는 동안 기다리느라 쓴 시간을 원인별로 재고, 바꾼 날의 앞뒤를 견준다.
  - 막힘: 훅이 도구를 막은 때부터 Claude가 같은 일을 다시 부른 때까지. 사람이 끼어들면 거기까지.
  - 훅 실행: 훅이 도는 동안. 함께 돈 것은 한 번만 센다.
  - 답 다시 쓰기: 답을 끝내려다 훅이 다시 하게 한 때부터 그 답이 끝날 때까지.
  - 5분 넘게 아무 기록이 없던 때는 자리를 비운 것으로 보고 뺀다(적게 잡는 쪽).
  날짜별 초와 횟수만 저장한다(대화 내용·파일 이름은 저장하지 않음). 밖으로 보내지 않고, 파일은 읽기만 한다.
  python3 gains.py --store gains.json [--history reports] [--days 30] [--until ISO] [--mark 원인 | --unmark 번호 | --keep 원인 | --unkeep 원인]"""
import argparse
import glob
import hashlib
import json
import os
import re
import signal
import statistics
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import diagnose as D
import repeats

FORMAT = 1
IDLE = 300            # 이보다 오래 기록이 없으면 자리를 비운 것(초)
RETRY_MAX = 600       # 같은 일을 다시 부르기까지 이보다 길면 그사이 다른 일을 한 것으로 보고 바로 다음 호출까지만 센다(초)
KEEP_DAYS = 400       # 날짜별 값을 두는 기간(Claude Code는 옛 대화 기록을 지우므로 여기 남겨야 앞뒤를 견준다)
WINDOW = 14           # 바꾼 날 앞뒤로 견주는 날수
ENOUGH = 3 * 3600     # 앞뒤 모두 이만큼은 일해야 견준다(초)
ALL = '*'              # 실린 목록 전체의 글자 수를 담는 열쇠
WAIT_MIN = 10          # 이보다 짧게 기다린 것은 세지 않는다(초)
PAIRS = 3             # 같은 폴더에서 연 세션이 앞뒤로 이만큼씩은 있어야 열 때 읽는 양을 견준다
SAME = 0.1            # 이 안의 차이는 "비슷함"
CHANGES_MAX = 50
EDIT_MIN = 300        # 돈 시간이 이보다 짧은 훅은 고쳐도 적지 않는다(초). 화면이 권하는 크기(app.js GN_SMALL)와 같게
EDIT_RUNS = 5         # 고친 뒤 이만큼은 돌아야 한 번에 걸린 시간의 앞뒤를 견준다
WAIT_RULE = '1분 넘게 걸릴 명령은 뒤에서 돌리고(run_in_background), 그동안 다른 일을 이어 간다'      # 화면(app.js)이 넣어 달라고 하는 규칙과 같게


# ---------- 구간 셈
def union(iv):
    """겹친 구간을 합친 목록"""
    out = []
    for a, b in sorted(x for x in iv if x[1] > x[0]):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def clip(iv, segs):
    """합친 구간 가운데 일하던 때(segs)와 겹치는 부분"""
    out, i = [], 0
    for a, b in union(iv):
        while i < len(segs) and segs[i][1] <= a:
            i += 1
        j = i
        while j < len(segs) and segs[j][0] < b:
            x, y = max(a, segs[j][0]), min(b, segs[j][1])
            if y > x:
                out.append((x, y))
            j += 1
    return out


def span(iv):
    return sum(b - a for a, b in iv)


def day_of(t):
    return datetime.fromtimestamp(t).strftime('%Y-%m-%d')


def split_days(iv):
    """자정을 넘는 구간은 날마다 나눈다"""
    out = defaultdict(list)
    for a, b in iv:
        while day_of(a) != day_of(b):
            nx = (datetime.fromtimestamp(a) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
            out[day_of(a)].append((a, nx))
            a = nx
        if b > a:
            out[day_of(a)].append((a, b))
    return out


# ---------- 기록 읽기
def read_sessions(pdir, begin, end):
    """사람이 연 세션의 줄(시각순). 이어 연 세션의 복사본은 먼저 시작한 파일의 것만. 하위 에이전트는 함께 돌아서 뺀다"""
    files = []
    for f in sorted(glob.glob(os.path.join(glob.escape(pdir), '*', '*.jsonl'))):
        rows = []
        try:
            if os.path.getmtime(f) < begin:
                continue
            with open(f, encoding='utf8', errors='replace') as fh:
                for line in fh:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(e, dict) or e.get('isSidechain'):
                        continue
                    t = D.parse_ts(e.get('timestamp')) if e.get('timestamp') else None
                    if t:
                        rows.append((t.timestamp(), e))
        except OSError:
            continue
        if rows:
            files.append((min(t for t, _ in rows), f, rows))
    seen, out = set(), []
    for _, f, rows in sorted(files, key=lambda x: (x[0], x[1])):
        mine, copied = [], False
        for i, (t, e) in enumerate(rows):
            k = D._line_key(e)
            if k and k in seen:
                copied = copied or i < 5
                continue
            if k:
                seen.add(k)
            if begin <= t <= end:
                mine.append((t, e))
        if any(str(e.get('entrypoint') or '').startswith('sdk') or e.get('promptSource') == 'sdk' for _, e in rows[:20]):
            continue                      # 프로그램이 띄운 세션: 사람이 기다린 시간이 아니다
        if mine:
            out.append((sorted(mine, key=lambda x: x[0]), copied))
    return out


def _target(name, inp):
    return name, str(inp.get('file_path') or inp.get('notebook_path') or inp.get('command') or '')


def measure_session(rows, owner_of, runs=None):
    """한 세션의 {원인: 구간들}, 원인마다의 때, 원인 설명, 일하던 때, 첫 답이 읽은 양, 목록에 뜬 플러그인. runs에는 훅이 돈 때와 초를 더한다"""
    ts = [t for t, _ in rows]
    segs = union([(a, b) for a, b in zip(ts, ts[1:]) if b - a <= IDLE])
    iv, hits, info = defaultdict(list), defaultdict(list), {}
    tools, pend, redo, first = {}, [], None, None
    running, typed = {}, []
    listed = {}                                   # 플러그인 → 대화를 열 때 실린 목록의 글자 수

    def close(p):
        """막힌 하나의 구간: 같은 일을 다시 부른 때, 없으면 바로 다음 호출까지. 아무것도 다시 부르지 않았으면 0"""
        near = p['same'] and p['same'] - p['t'] <= RETRY_MAX
        iv[p['key']].append((p['t'], p['same'] if near else p['next'] or p['t']))

    def hook(ev, cmd, ms, t):
        if ms > 0:
            own = owner_of(ev, cmd)
            key = 'hook|' + own
            info.setdefault(key, dict(kind='hook', owner=own))
            iv[key].append((t - ms / 1000.0, t))
            hits[key].append(t)
            if runs is not None:
                runs.setdefault(key, []).append((t, ms / 1000.0))

    for t, e in rows:
        a = e.get('attachment')
        if isinstance(a, dict):
            at = a.get('type')
            ev = str(a.get('hookEvent') or str(a.get('hookName') or '').split(':')[0])
            if at == 'hook_success' and ev not in D.SUMMARY_EVENTS:
                hook(ev, str(a.get('command') or ''), D.num(a.get('durationMs')), t)
            elif at == 'hook_blocking_error' and ev == 'Stop':
                be = a.get('blockingError') if isinstance(a.get('blockingError'), dict) else {}
                name = str(be.get('command') or '')
                name = os.path.basename(name.split()[-1]) if '/' in name else name if len(name) <= 60 else ''   # 경로는 남기지 않는다
                key = 'rewrite|' + name
                info.setdefault(key, dict(kind='rewrite', title=name))
                hits[key].append(t)
                redo = redo or (key, t)
            elif at == 'skill_listing':
                now_ = defaultdict(int)
                for ln in D._list_items(str(a.get('content') or '')):
                    now_[ALL] += len(ln) + 1
                    m = D.LIST_RE.match(ln)
                    if m and ':' in m.group(1).rstrip(':'):
                        now_[m.group(1).split(':', 1)[0]] += len(ln) + 1
                for k, n in now_.items():
                    listed.setdefault(k, n)          # 처음 실린 목록으로(정리한 뒤 다시 실린 것은 세지 않음)
        if e.get('type') == 'queue-operation' and e.get('operation') == 'enqueue' and str(e.get('content') or '<').lstrip()[:1] != '<':     # '<'로 시작하면 앱이 넣은 알림
            typed.append(t)
        if e.get('subtype') == 'stop_hook_summary':
            for i in e.get('hookInfos') or []:
                if isinstance(i, dict):
                    hook('Stop', str(i.get('command') or ''), D.num(i.get('durationMs')), t)
        m = e.get('message')
        if not isinstance(m, dict):
            continue
        c = m.get('content')
        if e.get('type') == 'assistant':
            if first is None and D.usage_total(m.get('usage')) > 0:
                first = D.usage_total(m.get('usage'))
            if redo and t > redo[1]:                 # 다시 쓴 답이 이어지는 동안(마지막 답 줄까지)
                iv[redo[0]].append((redo[1], t))
            for b in c if isinstance(c, list) else []:
                if not (isinstance(b, dict) and b.get('type') == 'tool_use'):
                    continue
                tg = _target(str(b.get('name') or ''), b.get('input') if isinstance(b.get('input'), dict) else {})
                tools[b.get('id')] = tg
                for p in pend:
                    p['next'] = p['next'] or t
                    if tg == p['target']:
                        p['same'] = t
                for p in pend:
                    if p['same']:
                        close(p)
                pend = [p for p in pend if not p['same']]
                if tg[0] == 'Bash' and not (b.get('input') or {}).get('run_in_background'):
                    running[b.get('id')] = t
        elif e.get('type') == 'user':
            for b in c if isinstance(c, list) else []:
                t0 = running.pop(b.get('tool_use_id'), None) if isinstance(b, dict) and b.get('type') == 'tool_result' else None
                if t0 is not None and typed:         # 명령이 도는 동안 사람이 친 말: 친 때부터 명령이 끝날 때까지 기다렸다
                    was = [x for x in typed if t0 < x < t]
                    if was and t - was[0] >= WAIT_MIN:
                        iv['wait|'].append((was[0], t))
                        hits['wait|'].append(was[0])
                        info['wait|'] = dict(kind='wait')
            res = [b for b in c if isinstance(b, dict) and b.get('type') == 'tool_result'] if isinstance(c, list) else []
            if not res and not e.get('isMeta'):      # 사람이 말함: 그 뒤는 막힌 탓이 아니다
                for p in pend:
                    close(p)
                pend, redo = [], None
            for b in res:
                pb = D.parse_block(D._text(b.get('content'))) if b.get('is_error') else None
                if pb and pb[0] in D.BLOCKING:
                    title = pb[2] or ''
                    key = 'block|' + title
                    info.setdefault(key, dict(kind='block', title=title))
                    hits[key].append(t)
                    pend.append(dict(t=t, key=key, target=tools.get(b.get('tool_use_id')), next=None, same=None))
    for p in pend:
        close(p)
    segs = union([tuple(x) for x in segs] + iv.get('wait|', []))         # 명령이 돌고 있었으니 자리를 비운 때가 아니다
    return {k: clip(v, segs) for k, v in iv.items()}, hits, info, segs, first, listed


def opened(rows):
    """이 대화를 연 때들 [(때, 날)]. 닫았다 이어 열면(resume, 버전이 바뀜) 새로 연 것: 그때부터 지금 설정이 쓰인다"""
    out, ver = [(rows[0][0], day_of(rows[0][0]))], None
    for t, e in rows:
        a = e.get('attachment')
        again = isinstance(a, dict) and str(a.get('hookName') or '') in ('SessionStart:resume', 'SessionStart:startup')
        v = e.get('version')
        if again or (v and ver and v != ver):
            out.append((t, day_of(t)))
        ver = v or ver
    return out


def from_old(opens, segs, iv, hits):
    """앞선 날에 연 창에서 한 일: {그날: {연 날: {act, lost, causes}}}. 끈 것이 그 창에서는 그대로 돌므로 앞뒤를 견줄 때 뺀다"""
    out = {}
    if day_of(opens[0][0]) == day_of(max([s[1] for s in segs] or [opens[0][0]])):
        return out
    for i, (t0, od) in enumerate(opens):
        t1 = opens[i + 1][0] if i + 1 < len(opens) else float('inf')
        if t1 <= t0:
            continue
        at = lambda d: out.setdefault(d, {}).setdefault(od, dict(act=0.0, lost=0.0, causes={}))
        one = lambda d, k: at(d)['causes'].setdefault(k, dict(s=0.0, n=0))
        for d, v in split_days(clip(segs, [[t0, t1]])).items():
            if d > od:
                at(d)['act'] += span(v)
        for d, v in split_days(clip([x for w in iv.values() for x in w], [[t0, t1]])).items():
            if d > od:
                at(d)['lost'] += span(v)
        for k, w in iv.items():
            for d, v in split_days(clip(w, [[t0, t1]])).items():
                if d > od:
                    one(d, k)['s'] += span(v)
        for k, tl in hits.items():
            for t in tl:
                if t0 <= t < t1 and day_of(t) > od:
                    one(day_of(t), k)['n'] += 1
    return out


def collect(pdir, begin, end, owner_of, runs=None):
    """날짜별 {act, lost, first, on, causes: {원인: {s, x, n}}}. s: 그 원인의 시간, x: 그 원인만 없으면 줄어드는 시간"""
    days, info, newest = {}, {}, {}

    def day(d):
        return days.setdefault(d, dict(act=0.0, lost=0.0, first=[], on=set(), causes={}))

    for rows, copied in read_sessions(pdir, begin, end):
        iv, hits, inf, segs, first, on = measure_session(rows, owner_of, runs)
        info.update(inf)
        for d, v in split_days([tuple(x) for x in segs]).items():
            day(d)['act'] += span(v)
        for d, by_open in from_old(opened(rows), segs, iv, hits).items():
            for od, o in by_open.items():
                x = day(d).setdefault('old', {}).setdefault(od, dict(act=0.0, lost=0.0, causes={}))
                x['act'], x['lost'] = round(x['act'] + o['act'], 1), round(x['lost'] + o['lost'], 1)
                for k, c in o['causes'].items():
                    y = x['causes'].setdefault(k, dict(s=0.0, n=0))
                    y['s'], y['n'] = round(y['s'] + c['s'], 1), y['n'] + c['n']
        d0 = day(day_of(rows[0][0]))
        d0['on'] |= set(on) - {ALL}
        if on and rows[0][0] >= newest.get(day_of(rows[0][0]), 0):       # 그날 마지막으로 연 대화의 목록
            newest[day_of(rows[0][0])], d0['list'] = rows[0][0], on
        if first and not copied:
            d0['first'].append(first)
            place = str(next((e['cwd'] for _, e in rows if e.get('cwd')), ''))
            if place:                          # 폴더마다 읽는 문서가 달라, 앞뒤는 같은 폴더끼리만 견준다. 경로는 남기지 않는다
                d0.setdefault('at', {}).setdefault(hashlib.sha1(place.encode()).hexdigest()[:10], []).append(first)
        by = defaultdict(dict)
        for k, v in iv.items():
            for d, w in split_days(v).items():
                by[d][k] = w
        for d, ks in by.items():
            whole = span(union([x for w in ks.values() for x in w]))
            day(d)['lost'] += whole
            for k, w in ks.items():
                c = day(d)['causes'].setdefault(k, dict(s=0.0, x=0.0, n=0))
                c['s'] += span(union(w))
                c['x'] += whole - span(union([x for k2, w2 in ks.items() if k2 != k for x in w2]))
        for k, tl in hits.items():
            for t in tl:
                c = day(day_of(t))['causes'].setdefault(k, dict(s=0.0, x=0.0, n=0))
                c['n'] += 1
                if k.startswith('block|'):
                    c['w'] = c.get('w', 0) + any(a <= t < b for a, b in iv.get(k, []))      # 막힌 뒤 시간이 흐른 것만(곧바로 대화가 끝난 막힘은 평균에서 뺀다)
    for x in days.values():
        x['act'], x['lost'], x['on'] = round(x['act'], 1), round(x['lost'], 1), sorted(x['on'])
        for c in x['causes'].values():
            c['s'], c['x'] = round(c['s'], 1), round(c['x'], 1)
    return days, info


# ---------- 저장
def load_store(path):
    s = D.load_json(path) or {}
    if s.get('format') != FORMAT:
        s = {}
    want = dict(days=dict, info=dict, owners=dict, changes=list, keep=list, plans=dict, scripts=dict)
    return dict(format=FORMAT, **{k: s[k] if isinstance(s.get(k), t) else t() for k, t in want.items()})


def save_store(path, s):
    """다 쓴 뒤 바꿔치기한다(쓰다 끊겨도 앞 것이 남게). 나만 읽게"""
    fd, tmp = tempfile.mkstemp(prefix='.gains-', dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd, 'w', encoding='utf8') as fh:
            json.dump(s, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def merge(store, days, info, now):
    """다시 잰 날은 새 값으로. 다만 기록이 일부 지워져 일한 시간이 줄었으면 앞서 잰 것을 지킨다"""
    for d, x in days.items():
        old = store['days'].get(d)
        if not old or x['act'] >= old.get('act', 0) - 1:
            store['days'][d] = x
    store['info'].update(info)
    limit = (now - timedelta(days=KEEP_DAYS)).strftime('%Y-%m-%d')
    store['days'] = {d: x for d, x in sorted(store['days'].items()) if d >= limit}


# ---------- 훅의 주인
def installed_apps():
    """이 PC에 깔린 앱 이름"""
    out = set()
    for d in ('/Applications', os.path.join(os.path.expanduser('~'), 'Applications')):
        try:
            out |= {n[:-4] for n in os.listdir(d) if n.endswith('.app')}
        except OSError:
            continue
    return out


def app_of(text, apps):
    """훅 명령이 깔린 앱의 것이면 그 이름: 앱 안의 파일이거나, 홈에 있는 그 앱 이름의 숨은 폴더(~/.이름/). 하나로 정해지지 않으면 None"""
    low = {a.lower(): a for a in apps}
    found = {n for n in re.findall(r'/([^/"\']+)\.app/', text) if n in apps} | {low[n.lower()] for n in re.findall(r'(?<=/)\.([A-Za-z][\w-]*)/', text) if n.lower() in low and n.lower() != 'claude'}
    return found.pop() if len(found) == 1 else None


def owners(config, pdir, store):
    """(때, 명령) → 주인을 알려 주는 함수. 지금 설정에서 찾고, 끈 뒤에도 지난 기록의 주인을 알도록 명령의 지문을 남긴다"""
    cwds = repeats.cwds_of(pdir)
    D.set_user_files(config)         # 계정 설정을 프로젝트 설정으로 보지 않게
    sfiles = D.settings_files_for(config, cwds)
    plugins = D.installed_plugins(os.path.join(config, 'plugins', 'installed_plugins.json'), sfiles)
    hooks, unread = D.registered_hooks(plugins, sfiles, cwds)
    table, apps, names = {}, installed_apps(), {}
    for h in hooks:
        name = None if h['owner'].startswith('plugin:') else app_of(h.get('raw') or h['text'], apps)
        own = h['owner'] if h['owner'].startswith('plugin:') else 'settings:' + name if name else 'settings'
        for text in {h.get('raw') or h['text'], h.get('status') or ''} - {''}:
            fp = D.digest(h['event'] + '\n' + text)
            table[fp] = own if table.get(fp, own) == own else 'shared'      # 같은 명령이 여러 곳에 등록됨: 누구 것인지 모름
    store['owners'].update(table)

    def of(ev, cmd):
        if cmd == 'callback':
            return 'app'                # Claude 앱 안의 훅(명령이 없음)
        own = store['owners'].get(D.digest(ev + '\n' + cmd), 'unknown')
        if own == 'settings':           # 앱이 명령 글을 바꾸면 예전 지문에는 앱 이름이 없다
            if cmd not in names:
                app, name = app_of(cmd, apps), hook_name(cmd)
                names[cmd] = 'settings:' + app if app else 'settings/' + name if name else own
            own = names[cmd]
        return own
    return of, plugins, hooks, unread


def block_owner(title, plugins, hooks, cache):
    """막을 때 나온 글이 든 플러그인 이름(하나뿐일 때만). 막은 곳이라고 단정하지 않는다"""
    found = D.text_found_in(title, plugins, hooks, cache) or D.text_found_prefix(title, plugins, hooks, cache)[1]
    names = {n for f in found for n, P in plugins.items() if any(D._in_dir(f, p) for p in P['paths'])}
    return names.pop() if len(names) == 1 else None


SCRIPT_RE = re.compile(r'([\w.-]+\.(?:py|sh|js|mjs|cjs|ts|rb|pl|cmd|ps1))(?![\w.])')


def hook_name(cmd):
    """내 설정에 넣은 훅의 이름: 화면에 뜨는 안내 글, 없으면 부르는 스크립트 파일 이름(경로는 남기지 않는다)"""
    if '/' not in cmd and len(cmd) <= 60:
        return cmd.strip()
    m = SCRIPT_RE.search(cmd)
    return m.group(1) if m else ''


# ---------- 바꾼 것
def add_change(store, c):
    c['id'] = D.digest(json.dumps([c['kind'], c['name'], c['seen']], ensure_ascii=False))[:10]
    if all(x.get('id') != c['id'] for x in store['changes']):
        store['changes'] = (store['changes'] + [c])[-CHANGES_MAX:]


def note_changes(store, history):
    """지난 검사들의 켠 플러그인을 차례로 견줘 끈 것·켠 것을 찾는다. 바꾼 날은 기록에서 목록에 마지막(처음)으로 뜬 날"""
    seen = store['plans']
    for f in sorted(glob.glob(os.path.join(glob.escape(history), '*', 'plan.json'))) if history else []:
        p = D.load_json(f) or {}
        at, names = str(p.get('now') or ''), p.get('plugins')
        if len(at) < 16 or not isinstance(names, list) or at <= str(seen.get('at') or ''):
            continue
        names = sorted(str(n) for n in names)
        if isinstance(seen.get('plugins'), list):
            a, b = str(seen['at'])[:10], at[:10]
            shown = lambda n: [d for d, x in store['days'].items() if a <= d <= b and n in (x.get('on') or [])]
            for n in sorted(set(seen['plugins']) - set(names)):
                add_change(store, dict(kind='off', name=n, day=max(shown(n) or [b]), seen=at))
            for n in sorted(set(names) - set(seen['plugins'])):
                add_change(store, dict(kind='on', name=n, day=min(shown(n) or [b]), seen=at))
        seen['at'], seen['plugins'] = at, names


def note_rule(store, config, now):
    """오래 걸리는 명령을 뒤에서 돌리는 규칙이 계정 규칙 파일에 있나. 있으면 그 파일을 고친 날에 바꾼 것으로 적고, 지우면 그 표시도 지운다"""
    today = now.astimezone().strftime('%Y-%m-%d')
    hit = repeats.find_rule(WAIT_RULE, config, ())
    if not hit:
        store['changes'] = [c for c in store['changes'] if not c.get('auto')]
    elif 'wait|' in store['info'] and not any(c['kind'] == 'mark' and c['key'] == 'wait|' for c in store['changes']):
        try:
            at = day_of(os.path.getmtime(hit['file']))
        except OSError:
            at = today
        add_change(store, dict(kind='mark', key='wait|', name='', day=min(at, today), seen=now.isoformat(timespec='seconds'), auto=True))
    return bool(hit)


def edited(hooks, of):
    """내 설정에 넣은 훅마다 (명령과 스크립트 내용의 지문, 스크립트를 마지막으로 고친 때). 앱이 넣은 훅은 앱이 스스로 바꾸므로 뺀다"""
    parts, at = defaultdict(set), {}
    for h in hooks:
        raw = h.get('raw') or h['text']
        for key in {'hook|' + of(h['event'], x) for x in (raw, h.get('status')) if x}:
            if not key.startswith('hook|settings/'):
                continue
            parts[key].add(raw)
            at.setdefault(key, 0)
            for f in h['scripts']:
                if SCRIPT_RE.fullmatch(os.path.basename(f)):         # python3 같은 실행 파일은 보지 않는다
                    try:
                        with open(f, 'rb') as fh:
                            parts[key].add(hashlib.sha256(fh.read()).hexdigest())
                        at[key] = max(at[key], os.path.getmtime(f))
                    except OSError:
                        continue
    return {k: (D.digest('\n'.join(sorted(v))), at[k]) for k, v in parts.items()}


def note_edits(store, hooks, unread, of, runs, begin, now):
    """고치거나 설정에서 뺀 훅을 찾아 바꾼 것으로 적는다. 처음 보는 훅은 파일을 고친 때로, 그다음부터는 지문이 달라졌는지로 안다"""
    cur, stamp, known = edited(hooks, of), now.timestamp(), store['scripts']
    mine = lambda k: next((c for c in store['changes'] if c.get('edit') and c['key'] == k), None)
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec='seconds')

    def put(key, kind, t, seen):
        xs = [s for x, s in runs.get(key, []) if x < t]
        if not xs or sum(xs) < EDIT_MIN:
            return
        old = mine(key)
        was = old['was'] if old and old['at'] >= begin else round(statistics.mean(xs), 2)      # 여러 번 고쳤으면 처음 고치기 전과 견준다
        store['changes'] = [c for c in store['changes'] if not (c['kind'] == 'mark' and c['key'] == key)]
        add_change(store, dict(kind='mark', key=key, name=key.split('/', 1)[1], day=day_of(t), seen=iso(seen), edit=kind, at=t, was=was))

    for key, (sig, at) in cur.items():
        was, c = known.get(key), mine(key)
        if c and c['edit'] == 'off':
            store['changes'].remove(c)
        if not was:
            if begin < at <= stamp:
                put(key, 'fix', at, at)
        elif was['sig'] != sig:
            put(key, 'fix', at if was['at'] < at <= stamp else stamp, stamp)
        known[key] = dict(sig=sig, at=round(stamp))
    if not unread:                                  # 읽지 못한 설정이 있으면 뺐는지 알 수 없다
        for key in [k for k in runs if k.startswith('hook|settings/') and k not in cur]:
            c, last = mine(key), max(t for t, _ in runs[key])
            if not c or c['edit'] != 'off':
                put(key, 'off', last + 1, stamp if key in known else last)
            known.pop(key, None)


def after_edit(c, runs, begin):
    """고친 훅 하나: 고친 뒤 돈 횟수, 한 번에 걸린 시간, 처음 고치기 전과 견준 말, 더 권하지 않아도 되나"""
    xs = [s for t, s in runs.get(c['key'], []) if t >= c['at']]
    took = round(statistics.mean(xs), 2) if xs else None
    quick = word(c['was'], took) if len(xs) >= EDIT_RUNS else None
    return dict(edit=c['edit'], was=c['was'], runs=len(xs), took=took, quick=quick, done=c['at'] >= begin and (c['edit'] == 'off' or quick in (None, 'less')))


def side(store, days, key, until='', ran=False):
    """한쪽 기간의 값: 일한 시간, 10시간 일할 때 잃은 분, 원인의 것, 횟수, 열 때 읽는 양. until: 이날까지 연 창에서 한 일은 뺀다. ran: 그 창에서 이 원인이 실제로 돈 날만 뺀다"""
    xs = [store['days'][d] for d in days if d in store['days']]
    old = [o for x in xs for d, o in (x.get('old') or {}).items() if d <= until and (not ran or (o['causes'].get(key) or {}).get('n'))]
    gone = [o['causes'].get(key) or {} for o in old]
    away = sum(o['act'] for o in old)
    act = max(0, sum(x['act'] for x in xs) - away)

    def per(s):
        return round(max(0, s) / 60 / (act / 36000), 1) if act >= 1 else None
    first = [n for x in xs for n in x.get('first') or []]
    c = [x['causes'].get(key) or {} for x in xs]
    return dict(act=round(act), away=round(away), lost=per(sum(x['lost'] for x in xs) - sum(o['lost'] for o in old)), cause=per(sum(v.get('s', 0) for v in c) - sum(v['s'] for v in gone if v)) if key else None,
                n=sum(v.get('n', 0) for v in c) - sum(v['n'] for v in gone if v) if key else None, start=int(statistics.median(first)) if first else None)


def starts(store, before, after):
    """열 때 읽는 양의 앞뒤: 같은 폴더에서 연 세션끼리만. 폴더마다 앞뒤에 같은 몫을 주어, 어디서 더 자주 열었는지로 달라 보이지 않게 한다. 모자라면 (None, None)"""
    def by(days):
        out = defaultdict(list)
        for d in days:
            for k, v in ((store['days'].get(d) or {}).get('at') or {}).items():
                out[k] += v
        return out
    b, a = by(before), by(after)
    part = {k: min(len(b[k]), len(a[k])) for k in b.keys() & a.keys()}
    n = sum(part.values())
    if n < PAIRS:
        return None, None
    return tuple(round(sum(statistics.median(x[k]) * w for k, w in part.items()) / n) for x in (b, a))


def word(b, a):
    if b is None or a is None or not (b or a):
        return None
    return 'less' if a < b * (1 - SAME) else 'more' if a > b * (1 + SAME) else 'same'


def compare(store, c, today):
    d0 = datetime.strptime(c['day'], '%Y-%m-%d')
    at = lambda k: (d0 + timedelta(days=k)).strftime('%Y-%m-%d')
    key = c['key'] if c['kind'] == 'mark' else 'hook|plugin:' + D.norm_server(c['name'])
    if not any(key in x['causes'] for x in store['days'].values()):
        key = None                      # 훅이 없는 플러그인: 읽는 양으로만 견준다
    early, late = [at(k) for k in range(-WINDOW, 0)], [at(k) for k in range(1, WINDOW + 1) if at(k) <= today]      # 바꾼 날은 앞뒤가 섞여 뺀다
    b = side(store, early, key)
    seen = c['kind'] == 'off'      # 끈 플러그인은 그 창에서 아직 도는지 기록으로 안다. 창을 연 날만 보고 옛 설정이라고 여기지 않는다
    a = side(store, late, key, c['day'], seen)
    b['start'], a['start'] = starts(store, early, late)
    state = 'no_before' if b['act'] < ENOUGH else 'ok' if a['act'] >= ENOUGH else 'no_after' if today > at(WINDOW) else 'wait'
    others = sum(1 for x in store['changes'] if x['id'] != c['id'] and at(-WINDOW) <= x['day'] <= at(WINDOW))
    return dict(id=c['id'], auto=bool(c.get('auto')), old=a['away'], ran=seen and a['away'] > 0, kind=c['kind'], name=c['name'], day=c['day'], key=key, state=state, before=b, after=a, left=max(0, ENOUGH - a['act']), others=others,
                words=dict(cause=word(b['cause'], a['cause']), lost=word(b['lost'], a['lost']), start=word(b['start'], a['start'])) if state == 'ok' else {})


TREND_WEEKS = 16      # 이보다 길면 달로 묶는다
TREND_MIN = 3         # 세션을 이만큼은 열어야 그 기간의 값으로 본다


def trend(store):
    """처음 잰 날부터: 주(길면 달)마다 세션을 열 때 읽는 양과 10시간 일할 때 잃은 분"""
    ds = sorted(d for d, x in store['days'].items() if x['act'])
    if not ds:
        return None
    day = lambda d: datetime.strptime(d, '%Y-%m-%d')
    monday = lambda d: (day(d) - timedelta(days=day(d).weekday())).strftime('%Y-%m-%d')
    by = 'month' if (day(ds[-1]) - day(ds[0])).days > TREND_WEEKS * 7 else 'week'
    of = (lambda d: d[:7] + '-01') if by == 'month' else monday
    b = defaultdict(list)
    for d in ds:
        b[of(d)].append(d)
    out = []
    for k, xs in sorted(b.items()):
        s = side(store, xs, None)
        n = sum(len(store['days'][d].get('first') or []) for d in xs)
        out.append(dict(at=k, start=s['start'] if n >= TREND_MIN else None, n=n, lost=s['lost'] if s['act'] >= ENOUGH else None, act=s['act'],
                        changes=[dict(kind=c['kind'], name=c['name'], key=c.get('key'), auto=bool(c.get('auto')), edit=c.get('edit')) for c in store['changes'] if of(c['day']) == k]))
    a = [x for x in out if x['start'] is not None]
    return dict(by=by, from_day=ds[0], rows=out, word=word(a[0]['start'], a[-1]['start']) if len(a) > 1 else None)


def view(store, now, days, plugins, hooks, ruled=False, runs=None, since=0):
    begin, today = ((now - timedelta(days=k)).astimezone().strftime('%Y-%m-%d') for k in (days, 0))
    xs = {d: x for d, x in store['days'].items() if begin <= d <= today}
    tot = defaultdict(lambda: dict(s=0.0, x=0.0, n=0, w=0, last=''))
    for d, x in xs.items():
        for k, c in x['causes'].items():
            t = tot[k]
            t['s'], t['x'], t['n'], t['w'], t['last'] = t['s'] + c['s'], t['x'] + c['x'], t['n'] + c['n'], t['w'] + c.get('w', c['n']), max(t['last'], d)
    cache, causes = {}, []
    marked = {c['key']: c['day'] for c in store['changes'] if c['kind'] == 'mark' and not c.get('edit')}
    fixed = {c['key']: after_edit(c, runs or {}, since) for c in store['changes'] if c.get('edit')}
    on = {D.norm_server(n) for n, P in plugins.items() if D.live(P)}      # 계정에서 껐으면 한 프로젝트에 남아 있어도 끈 것
    for k, t in tot.items():
        i = store['info'].get(k) or {}
        c = dict(key=k, kind=k.split('|', 1)[0], title=i.get('title') or '', owner=i.get('owner'), s=round(t['s']), x=round(t['x']), n=t['n'], w=t['w'], last=t['last'], keep=k in store['keep'], marked=marked.get(k), done=bool((fixed.get(k) or {}).get('done')))
        if c['kind'] == 'wait':
            c['ruled'] = ruled                    # 줄이는 규칙을 이미 넣었다
        if c['kind'] == 'block':
            c['plugin'] = block_owner(c['title'], plugins, hooks, cache)
            if not c['plugin']:                                     # 켜 둔 것에 없으면 꺼 둔 플러그인의 글인지 본다
                gone = D.off_plugins_with(c['title'], c['title'], plugins, cache) if not D.text_found_in(c['title'], plugins, hooks, cache) else []
                c['plugin'], c['off'] = (gone[0], True) if len(gone) == 1 else (None, False)
        if str(c['owner'] or '').startswith('plugin:'):
            c['off'] = D.norm_server(c['owner'][7:]) not in on      # 이미 끈 플러그인
            P = plugins.get(D.norm_server(c['owner'][7:])) or {}
            c['id'] = P['ids'][0] if P.get('user_on') and len(P.get('ids') or []) == 1 else None      # 끄기 명령에 쓸 이름(계정에서 켠 것만)
        causes.append(c)
    causes.sort(key=lambda c: (-c['x'], -c['s'], c['key']))
    first = min(xs) if xs else today
    span_ = (datetime.strptime(today, '%Y-%m-%d') - datetime.strptime(first, '%Y-%m-%d')).days + 1      # 기록이 있는 날부터 오늘까지(검사·진단서와 같은 셈)
    return dict(at=now.isoformat(timespec='seconds'), days=min(days, span_), from_day=min(xs) if xs else None, act=round(sum(x['act'] for x in xs.values())), lost=round(sum(x['lost'] for x in xs.values())),
                causes=causes, trend=trend(store), listing=next((x['list'] for d, x in sorted(xs.items(), reverse=True) if x.get('list')), {}), changes=[dict(compare(store, c, today), seen=c['seen'], **(fixed[c['key']] if c.get('edit') else {})) for c in sorted(store['changes'], key=lambda c: (c['day'], c['seen']), reverse=True)])


def main(argv=None):
    config = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(os.path.expanduser('~'), '.claude')
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--config', default=config)
    ap.add_argument('--store', required=True, help='날짜별 값을 두는 파일')
    ap.add_argument('--history', help='지난 검사 폴더(안의 */plan.json에서 플러그인을 끈 때를 찾음)')
    ap.add_argument('--days', type=int, default=30)
    ap.add_argument('--until')
    ap.add_argument('--mark', help='이 원인을 오늘 바꿨다고 표시(앞뒤를 견주기 시작)')
    ap.add_argument('--unmark', help='표시한 것을 지움(번호)')
    ap.add_argument('--keep', help='이 원인은 그대로 두기로 함')
    ap.add_argument('--unkeep', help='그대로 두기를 되돌림')
    ap.add_argument('--watch-stdin', action='store_true')
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    if a.watch_stdin:
        D.watch_parent()
    now = D.parse_ts(a.until) if a.until else datetime.now(timezone.utc)
    if now is None:
        sys.exit('오류: 기준 시각을 읽지 못했습니다: %r' % a.until)
    pdir = os.path.join(a.config, 'projects')
    store = load_store(a.store)
    of, plugins, hooks, unread = owners(a.config, pdir, store)
    begin = (now.astimezone() - timedelta(days=a.days)).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()   # 날마다 온전한 하루로
    runs = {}
    days, info = collect(pdir, begin, now.timestamp(), of, runs)
    if 'hook|settings' in store['keep']:      # 앱 이름으로 나누기 전에 그대로 두기로 한 것은 나뉜 뒤에도 그대로
        store['keep'] += [k for k in info if k.startswith(('hook|settings:', 'hook|settings/')) and k not in store['info']]
    merge(store, days, info, now)
    note_changes(store, a.history)
    today = now.astimezone().strftime('%Y-%m-%d')
    ruled = note_rule(store, a.config, now)
    note_edits(store, hooks, unread, of, runs, begin, now)
    if a.mark or a.keep:
        if (a.mark or a.keep) not in store['info']:
            sys.exit('오류: 모르는 원인입니다')
    if a.mark:
        i = store['info'][a.mark]
        store['changes'] = [c for c in store['changes'] if not (c['kind'] == 'mark' and c['key'] == a.mark and c['day'] == today)]
        add_change(store, dict(kind='mark', key=a.mark, name=i.get('title') or i.get('owner') or '', day=today, seen=now.isoformat(timespec='seconds')))
    if a.unmark:
        store['changes'] = [c for c in store['changes'] if not (c['kind'] == 'mark' and c['id'] == a.unmark)]
    store['keep'] = sorted((set(store['keep']) | {a.keep or a.unkeep}) - {a.unkeep, None})
    v = view(store, now, a.days, plugins, hooks, ruled, runs, begin)
    save_store(a.store, store)
    print(json.dumps(v, ensure_ascii=False))


if __name__ == '__main__':
    main()
