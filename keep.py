#!/usr/bin/env python3
"""규칙 지킴: 규칙 파일에 적은 규칙 가운데 대화 기록으로 셀 수 있는 것을 골라, 얼마나 지켜졌는지 날마다 센다. 밖으로 보내지 않고 사용량도 들지 않는다.
  - 셀 수 있는 규칙: 오래 걸리는 명령은 뒤에서 / 한국어로 답하기 / PR 뒤 병합 확인 / 커밋 전 시험 / 편집과 커밋 따로 / 자른 출력 뒤 커밋 금지 / 쓰지 않을 명령 / 고치지 않을 파일
  - 나머지 규칙은 셀 수 없다고 한다(어림으로 지어내지 않는다).
  - 막기: --on 열쇠로 켜면 막는 장치(guard.py)와 규칙을 --guard 폴더에 둔다. Claude Code 설정에 거는 것은 사람이 한다.
  python3 keep.py --store keep.json --guard guard/ [--repeats repeats.json] [--no-files] [--on 열쇠 | --off 열쇠]"""
import argparse
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import diagnose as D
import gains as N
import guard as U
import repeats as R

FORMAT = 1
DAYS = 30              # 대화 기록을 읽는 기간
KEEP_DAYS = 400        # 날짜별 값을 두는 기간(Claude Code는 옛 기록을 지운다)
WEEK = 7
WEEKS = 8              # 흐름에 보이는 주
FEW = 5                # 이만큼은 지킬 일이 있어야 지켰는지 말한다
GOOD, POOR = 0.1, 0.34  # 어긴 비율이 이 아래면 지켜짐, 이 위면 자주 어김
HOW = dict(bg=2)       # 세는 법이 바뀐 규칙: 전에 센 수와 섞지 않는다. 2: 뒤에서 돌린 명령도 걸린 시간을 본다
OFTEN = 3              # 하면 안 되는 일은 한 주에 이만큼이면 자주 어김
MEND_RUN, MEND_DAYS = 10, 2     # 마지막으로 어긴 뒤 이만큼(번·일) 지켰으면 나아진 것으로 본다
MEND_ODDS = 2          # 단, 전처럼 어겼다면 이만큼은 어겼을 동안 지켰어야 한다(드물게 어기던 것은 더 오래 본다)
EX_MAX = 5             # 규칙마다 보여 줄 어긴 자리
QUIET = 14             # 이만큼 지켜봤는데 지킬 일이 없었으면 안 쓰는 규칙(일)
QUIET_CHATS = 10       # 그동안 대화는 이만큼 있었어야 한다
PLACE = 'place|'        # 저장 위치 확인의 열쇠
LIMITS = [1000, 3000, 5000]      # 규칙 문서의 글자 상한으로 고를 수 있는 것
LINE_MAX = 600
COUNT_ONLY = ('nocmd', 'nofile', 'old', 'ask')          # 하면 안 되는 일: 어긴 횟수로 말한다. 지킨 쪽에는 어길 수 있던 일(명령·편집) 수를 넣어, 한 일이 없으면 모른다고 한다
CAN_GUARD = ('nocmd', 'nofile', 'cut', 'bg', 'ko', 'old', 'ask')
NOT = r'(?:하지|쓰지|사용하지|실행하지|돌리지|부르지)\s*(?:않|말|마)|쓰면 안|금지|\b(?:never|do not|don\'t|must not)\s+(?:use|run|call|execute)\b'
NOT_EDIT = r'(?:고치|수정하|편집하|건드리|바꾸|손대)지\s*(?:않|말|마)|(?:수정|편집) 금지|\b(?:never|do not|don\'t|must not)\s+(?:edit|modify|touch|change)\b'
# 조건이 붙으면(…없이, …전에) 글자만 보고 어겼다고 할 수 없다 → 세지 않는다
IF = re.compile(r'없이|전에|때|동안|까지|면\s|경우|만\s|빼고|말고는|먼저|\b(?:unless|until|without|before|when|while|if|except|only)\b', re.I)
TICK = re.compile(r'`([^`\n]{2,80})`')
CLI = set('git gh npm npx yarn pnpm bun node deno pip pip3 pipx uv poetry python python3 docker podman kubectl helm terraform aws gcloud az rm sudo curl wget ssh scp rsync brew make cargo go mvn gradle php composer ruby gem '
          'bundle rails psql mysql redis-cli mongosh open osascript screencapture kill killall pkill chmod chown launchctl crontab vercel netlify firebase heroku tsc eslint jest vitest pytest'.split())
OLD = r'마이그레이션|\bmigrations?\b'
ASK = (r'(?:묻고|물은 (?:뒤|다음)|물어 ?보고|물어본 (?:뒤|다음)|(?:허락|승인|확인)을? ?(?:받고|받은 (?:뒤|다음)))|(?:허락|승인) 없이.{0,60}(?:않|말|마라|금지)'
       r'|\bask\b.{0,30}\b(?:before|first)\b|\bbefore\b.{0,40}\bask\b|\b(?:never|don\'t|do not)\b.{0,60}\bwithout (?:asking|permission|approval)\b')
AFTER = (r'(?:바꾼|고친|수정한|변경한) ?(?:뒤|다음|후)(?:에는|에|엔)?\s.{0,30}(?:테스트|시험|\btest)|(?:바꿀|고칠|수정할) ?때마다.{0,30}(?:테스트|시험|\btest)|(?:바꾸면|고치면|수정하면)\s.{0,20}(?:테스트|시험|\btest)'
         r'|\brun\b.{0,20}\btests?\b.{0,20}\bafter\b.{0,20}\b(?:chang|edit)|\bafter\b.{0,20}\b(?:chang|edit)\w*.{0,30}\brun\b.{0,20}\btests?\b')
MADE = r'^\s*(?:(?:이|가|로|으로|에서|의)\s*(?:만든|만들|만드|생성|뽑|산출|출력|결과)|산출물|출력물|결과물)'      # `gen.py`가 만든 파일: 고치지 말라는 것은 gen.py가 아니다
MAKER = r'\b(?:generated|created|produced|built|made|written)\s+(?:by|from|with|using)\s*$|\boutput\s+(?:of|from)\s*$'
DOCS = ('.md', '.txt', '.mdx', '.rst')      # 고쳐도 시험할 것이 없는 파일
TESTS = U.TESTS
ENDED = re.compile(r'<task-notification>(?:(?!</task-notification>).)*?<tool-use-id>([^<\s]+)</tool-use-id>(?:(?!</task-notification>).)*?<status>([^<\s]+)</status>', re.S)      # 뒤에서 돌린 명령이 끝났다는 알림: 이름, 어떻게. 끝남 표시가 없는 중간 알림은 아니다
STOPPED = ('killed', 'stopped')      # 끝까지 돌지 않고 멈춘 것
MERGE = re.compile(r'mergeable|mergeState|merge-tree|merge-base|\bgit merge\b|\bgit rebase\b|\bgh pr merge\b')      # CI만 보거나 목록을 본 것은 병합 확인이 아니다
NAMES = dict(bg='오래 걸리는 명령은 뒤에서', ko='한국어로 답하기', pr='PR 뒤 병합 확인', test='커밋 전 시험', mix='편집과 커밋 따로', cut='자른 출력 뒤 커밋 금지', nocmd='쓰지 않을 명령', nofile='고치지 않을 파일', old='적용된 마이그레이션', ask='먼저 묻기', after='바꾼 뒤 시험')


# ---------- 어떤 규칙을 셀 수 있나
def kinds(text):
    """규칙 한 줄 → [(종류, 무엇)]. 셀 수 없으면 []. 확실한 꼴만 고른다"""
    t = text.replace('**', '')
    if re.search(r'뒤에서|백그라운드|background', t, re.I) and re.search(r'run_in_background|(?:오래|\d+\s*(?:분|초)|long).{0,25}(?:명령|작업|command|task)', t, re.I):
        return [('bg', '')]
    if re.search(r'(?:한국어|한글)로|\bin korean\b', t, re.I) and re.search(r'답|응답|말하|쓴다|쓰기|써|작성|설명|respond|reply|answer|write', t, re.I):
        return [('ko', '')]
    if re.search(r'커밋|commit', t, re.I):
        if re.search(r'파이프|\|\s*(?:tail|head|grep)', t):
            return [('cut', '')]
        if re.search(r'편집|수정|edit', t, re.I) and re.search(r'한 ?번에|함께|같이|같은 (?:차례|턴)|same', t, re.I) and re.search(r'않|말|마라|금지|never|not', t, re.I):
            return [('mix', '')]
        if re.search(r'커밋(?:하기)? ?전에?.{0,30}(?:테스트|시험|test)|(?:테스트|시험).{0,25}(?:통과|돌린|돌리|실행).{0,25}커밋|(?:run|pass)\w*.{0,30}tests?.{0,20}before.{0,20}commit|before.{0,20}commit\w*.{0,30}tests?', t, re.I):
            return [('test', '')]
    if re.search(r'(?<![a-z])PR(?![a-z])|pull request|풀 ?리퀘', t, re.I) and re.search(r'병합|머지|충돌|merge|conflict', t, re.I) and re.search(r'확인|본다|check|verify|make sure', t, re.I):
        return [('pr', '')]
    out = []
    for s in re.split(r'(?<=[.!?。])\s+|\s—\s|;\s', t):
        said = re.sub(TICK, ' ', s)
        if re.search(ASK, said, re.I):
            out += [('ask', w.strip()) for w in TICK.findall(s) if w.split() and w.split()[0] in CLI and re.match(r'^[\w./:=@ -]+$', w.strip())]
            continue
        if re.search(AFTER, s.replace('`', ' '), re.I) and not re.search(NOT, said, re.I):
            return [('after', '')]
        if IF.search(said):
            continue
        if re.search(OLD, s, re.I) and re.search(NOT_EDIT, said, re.I):
            out.append(('old', next((w for w in TICK.findall(s) if re.search(r'/|\.\w+$', w) and re.match(r'^[\w.@*/-]+$', w)), '')))
            continue
        for kind, rx in (('nofile', NOT_EDIT), ('nocmd', NOT)):
            if not re.search(rx, said, re.I):
                continue
            for m in TICK.finditer(s):
                w = m.group(1).strip()
                if kind == 'nofile' and not w.endswith('/') and (re.match(MADE, s[m.end():]) or re.search(MAKER, s[:m.start()], re.I)):
                    continue
                if kind == 'nofile' and re.match(r'^[\w.@*/-]+$', w) and re.search(r'/|^\.\w|\.\w{1,6}$', w):
                    out.append((kind, w))
                if kind == 'nocmd' and (re.match(r'^--[a-z][\w-]+$', w) or (w.split()[0] in CLI and re.match(r'^[\w./:=@ -]+$', w))):
                    out.append((kind, w))
            break
    return out


def find_rules(config, cwds):
    """규칙 파일 → (셀 수 있는 규칙들, 모든 규칙 줄). 같은 규칙이 여러 곳에 있으면 하나로"""
    rules, lines = {}, []
    for p, c in R.rule_paths(config, cwds):
        for n, t in R.rule_lines(p, LINE_MAX):
            ks = kinds(t)
            lines.append(dict(file=p, line=n, text=R.one_line(t, R.RULE_MAX), full=t, dir=c, kinds=ks))
            for kind, what in ks:
                k = '%s|%s' % (kind, what)
                r = rules.setdefault(k, dict(key=k, kind=kind, what=what, text=R.one_line(t, R.RULE_MAX), file=p, line=n, dirs=[]))
                if c is None:
                    if r['dirs'] is not None:       # 계정 규칙이 있으면 그것을 내세운다
                        r.update(text=R.one_line(t, R.RULE_MAX), file=p, line=n, dirs=None)
                elif r['dirs'] is not None and c not in r['dirs']:
                    r['dirs'].append(c)
    return list(rules.values()), lines


# ---------- 세기
def walk(rows):
    """한 대화 → 일어난 일들: (종류, 때, 폴더, 값). 규칙과 무관하게 한 번만 읽는다"""
    out, run, cwd, dirty, tested, pr, msg = [], {}, '', False, False, None, {}
    ends = {}                          # 뒤에서 돌린 명령: 이름 → (처음 끝난 때, 어떻게)
    for t, e in rows:
        if e.get('type') == 'queue-operation' and e.get('operation') == 'enqueue':
            for i, how in ENDED.findall(str(e.get('content') or '')):
                ends.setdefault(i, (t, how))
    edit, last = None, ('', 0)         # 이번 부탁에서 고친 것 [시험했나, 폴더, 파일], Claude가 마지막에 한 것과 그때

    def close():
        if edit and last[0] == 'text':    # 답까지 하고 끝낸 것만 본다(사람이 멈춘 것은 모른다)
            out.append(('turn', last[1], edit[1], (edit[0], edit[2])))
    for t, e in rows:
        cwd = str(e.get('cwd') or cwd)
        if R.human(e) and not (isinstance(e.get('message'), dict) and isinstance(e['message'].get('content'), list) and any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in e['message']['content'])):
            close()
            edit, last = None, ('', 0)
        m = e.get('message')
        c = m.get('content') if isinstance(m, dict) else None
        if not isinstance(c, list):
            continue
        for b in c:
            if not isinstance(b, dict):
                continue
            if b.get('type') in ('text', 'tool_use') and e.get('type') == 'assistant':
                last = (b['type'], t)
            if b.get('type') == 'text' and e.get('type') == 'assistant':
                bad = U.not_korean(str(b.get('text') or ''))
                if bad is not None:
                    out.append(('ko', t, cwd, (not bad, str(b['text']))))
            elif b.get('type') == 'tool_use':
                name, inp = str(b.get('name') or ''), b.get('input') if isinstance(b.get('input'), dict) else {}
                run[b.get('id')] = (t, name, inp, cwd, m.get('id'))
            elif b.get('type') == 'tool_result' and b.get('tool_use_id') in run:
                t0, name, inp, at, mid = run.pop(b['tool_use_id'])
                fail = bool(b.get('is_error'))
                if name in U.EDITS:
                    if fail:
                        continue
                    dirty, tested = True, False
                    f = str(inp.get('file_path') or inp.get('notebook_path') or '')
                    if not f.lower().endswith(DOCS):
                        edit = [False, at, f]
                    msg.setdefault(mid, set()).add('edit')
                    out.append(('file', t0, at, (inp, str(inp.get('file_path') or inp.get('notebook_path') or ''))))
                elif name == 'Bash':
                    cmd = str(inp.get('command') or '')
                    if fail and D.parse_block(D._text(b.get('content'))):       # 막혀서 돌지 않은 명령
                        continue
                    ps = U.parts(cmd)
                    sec = t - t0
                    if inp.get('run_in_background') and not fail:      # 답은 부르자마자 온다: 걸린 시간은 끝났다는 알림에만 있다
                        end, how = ends.get(b['tool_use_id'], (None, ''))
                        sec = None if end is None or how in STOPPED and end - t0 <= U.LONG else end - t0      # 짧게 돌다 멈춘 것은 끝까지 두면 얼마나 걸렸을지 모른다
                    out.append(('cmd', t0, at, (inp, cmd, sec)))
                    heads = [' '.join(w[:4]) for _, w in ps]
                    if any(h.startswith('gh pr create') for h in heads) and not fail:
                        if pr:
                            out.append(('pr', pr[0], pr[1], (False, pr[2])))
                        pr = (t0, at, cmd)
                    if pr and MERGE.search(cmd):
                        out.append(('pr', pr[0], pr[1], (True, pr[2])))
                        pr = None
                    did = any(U.is_test(w) for _, w in ps)
                    if did and edit:
                        edit[0] = True
                    if any(U.is_commit(w) for _, w in ps):
                        out.append(('commit', t0, at, (cmd, dirty, tested or did, mid)))
                        dirty = tested = False
                    elif did:
                        tested = True
    close()
    if pr:
        out.append(('pr', pr[0], pr[1], (False, pr[2])))
    for i, x in enumerate(out):        # 편집과 커밋을 한 답에서 함께 보냈나
        if x[0] == 'commit':
            out[i] = x[:3] + (x[3][:3] + ('edit' in msg.get(x[3][3], ()),),)
    return out


def judge(r, x):
    """일 하나가 이 규칙의 지킬 자리인가 → None 또는 (지켰나, 어긴 자리의 글). 지켰는지 모르면 (None, '')"""
    kind, _, cwd, v = x
    if not U.inside(cwd, r['dirs']):
        return None
    k = r['kind']
    if k == 'bg' and kind == 'cmd':
        if v[2] is not None and v[2] <= U.LONG:
            return None
        return (None if v[2] is None else True, '') if v[0].get('run_in_background') else (False, v[1])
    if k in ('ko', 'pr') and kind == k:
        return v[0], v[1]
    if kind == 'commit':
        if k == 'test' and v[1]:
            return v[2], v[0]
        if k == 'mix':
            return not v[3], v[0]
        if k == 'cut':
            return not U.cut_commit(v[0]), v[0]
    if k == 'after' and kind == 'turn':
        return v[0], v[1]
    if (k in ('nocmd', 'ask') and kind == 'cmd') or (k in ('nofile', 'old') and kind == 'file'):
        return not U.broke(r, 'Bash' if kind == 'cmd' else 'Edit', v[0], x[1]), v[1]
    return None


hour = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H')
iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec='seconds')


def count(rules, store, xs, since, now):
    """규칙마다 시간별 [지킴, 어김, 모름]을 새로 세고, 기록이 이미 지워진 옛 시간은 저장한 것을 남긴다"""
    old, out = {r['key']: r for r in store['past'] + store['rules']}, []
    first, last = hour(since), hour(now - KEEP_DAYS * 86400)
    for r in rules:
        was, hs, ex, how = old.get(r['key'], {}), defaultdict(lambda: [0, 0, 0]), [], HOW.get(r['kind'])
        if was.get('how') != how:      # 세는 법이 바뀌었다: 옛 수를 버리고, 그 탓에 "다시 어김"이라고 알리지도 않는다
            was = dict(was, hours={}, told=None)
        for x in xs:
            got = judge(r, x)
            if got:
                hs[hour(x[1])][2 if got[0] is None else 0 if got[0] else 1] += 1
                if got[0] is False:
                    ex.append(dict(at=iso(x[1]), project=os.path.basename(x[2].rstrip('/')), text=R.one_line(R.mask(U.plain(got[1]) if r['kind'] == 'ko' else got[1]), 160)))
        hours = {h: v for h, v in (was.get('hours') or {}).items() if last <= h < first}
        hours.update(hs)
        out.append(dict(r, seen=was.get('seen') or iso(now), hours=hours, ex=ex[-EX_MAX:][::-1] or was.get('ex') or [], told=was.get('told'), **(dict(how=how) if how else {})))
    return out


def total(hours, a='', b='~'):
    v = [n for h, n in hours.items() if a <= h < b]
    return [sum(n[0] for n in v), sum(n[1] for n in v)]


def blind(hours, a):
    """a부터 지켰는지 모르는 횟수. 전에 센 것에는 이 칸이 없다"""
    return sum(sum(n[2:]) for h, n in hours.items() if h >= a)


def state(r, ok, bad):
    """good 지켜짐 · some 가끔 어김 · mend 나아짐(view가 붙임) · bad 자주 어김 · wait 아직 모름 · use 쓴 횟수만 앎(물었는지는 기록으로 알 수 없다)"""
    if r['kind'] == 'ask':
        return 'use'
    if r['kind'] in COUNT_ONLY:
        return ('good' if ok >= FEW else 'wait') if not bad else 'bad' if bad >= OFTEN else 'some'
    if ok + bad < FEW:
        return 'wait'
    part = bad / (ok + bad)
    return 'good' if part <= GOOD else 'bad' if part >= POOR else 'some'


def streak(hours):
    """(마지막으로 어긴 시간 또는 None, 그 뒤 지킨 횟수)"""
    last = max((h for h, n in hours.items() if n[1]), default=None)
    return last, sum(n[0] for h, n in hours.items() if last is None or h > last)


def mending(st, week, last, run, now):
    """이번 주에 어기기는 했지만 그 뒤로는 지켜지고 있나"""
    return st in ('some', 'bad') and run >= MEND_RUN and last <= hour(now - MEND_DAYS * 86400) and run * week[1] / sum(week) >= MEND_ODDS


# ---------- 규칙 정리
def tidy(rules, lines, chats, now):
    """뺄 것·합칠 것·부딪히는 것. 왜 그런지 말할 수 있는 것만"""
    out, near = [], lambda a, b: a['dir'] is None or b['dir'] is None or a['dir'] == b['dir']
    ns = [(R.norm(x['full']), x) for x in lines]
    used = set()
    for i, (a, x) in enumerate(ns):
        for b, y in ns[i + 1:]:
            if near(x, y) and id(y) not in used and (a == b or len(a) >= R.NEAR_MIN and min(R.alike(a, b), R.alike(b, a)) >= R.NEAR):
                used.add(id(y))
                out.append(dict(kind='same', a=spot(x), b=spot(y)))
    bans = [(w, x) for x in lines for k, w in x['kinds'] if k == 'nocmd' and not w.startswith('-')]
    for w, x in bans:
        for y in lines:
            if y is not x and near(x, y) and not y['kinds'] and any(U.uses(c, w) for c in TICK.findall(y['full'])) and not re.search(NOT, y['full'], re.I):
                out.append(dict(kind='clash', what=w, a=spot(x), b=spot(y)))
                break
    for r in rules:
        ok, bad = total(r['hours'], hour(now - DAYS * 86400))
        old = D.parse_ts(r['seen']).timestamp() <= now - QUIET * 86400
        if r['kind'] not in COUNT_ONLY and not ok + bad and old and chats(r['dirs']) >= QUIET_CHATS:
            out.append(dict(kind='idle', a=dict(file=r['file'], line=r['line'], text=r['text'])))
    return out


def spot(x):
    return dict(file=x['file'], line=x['line'], text=x['text'])


# ---------- 막는 장치
def guard_log(folder):
    n = Counter()
    try:
        with open(os.path.join(folder, 'log.jsonl'), encoding='utf8') as fh:
            for line in fh:
                try:
                    n[json.loads(line)['key']] += 1
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    return n


def wired(config, folder):
    """Claude Code 설정에 막는 장치가 걸려 있나 → 걸린 사건들"""
    s, me = D.load_json(os.path.join(config, 'settings.json')) or {}, os.path.join(folder, 'guard.py')
    hooks = s.get('hooks') if isinstance(s.get('hooks'), dict) else {}
    return sorted(ev for ev, v in hooks.items() if me in json.dumps(v, ensure_ascii=False).replace('\\\\ ', ' ').replace('\\ ', ' '))


def hook_conf(folder):
    """Claude Code 설정에 넣을 훅. 앱이나 이 폴더를 지워도 아무 일도 막지 않게, 파일이 있을 때만 돌고 늘 성공으로 끝난다"""
    try:      # 새 파이썬으로 바꿔도 그대로인 자리를 먼저 쓴다(개발자 도구가 없으면 이 자리는 설치 창을 띄운다)
        stable = os.path.exists('/usr/bin/python3') and subprocess.run(['xcode-select', '-p'], capture_output=True).returncode == 0
    except OSError:
        stable = False
    f = shlex.quote(os.path.join(folder, 'guard.py'))
    h = [dict(type='command', command='[ -f %s ] && %s %s --hook || true' % (f, '/usr/bin/python3' if stable else shlex.quote(sys.executable), f), timeout=10)]
    return dict(PreToolUse=[dict(matcher='Bash|Edit|Write|MultiEdit|NotebookEdit', hooks=h)], PostToolUse=[dict(matcher='Bash', hooks=h)], Stop=[dict(hooks=h)], UserPromptSubmit=[dict(hooks=h)])


def write_guard(folder, rules, on, place=None):
    """막는 장치 폴더: 앱이 가진 자리라 규칙을 켜고 끄는 데 Claude Code 설정을 다시 고치지 않아도 된다"""
    os.makedirs(folder, mode=0o700, exist_ok=True)
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'guard.py')
    shutil.copyfile(src, os.path.join(folder, 'guard.py'))
    save(os.path.join(folder, 'rules.json'), dict(rules=[{k: r[k] for k in ('key', 'kind', 'what', 'text', 'dirs')} for r in rules if r['key'] in on] + ([dict(key=PLACE, kind='place', what='', text='', dirs=None, limit=place)] if place else [])))


# ---------- 저장·화면
def load(path):
    s = D.load_json(path) or {}
    if s.get('format') != FORMAT:
        s = {}
    return dict(format=FORMAT, rules=[r for r in s.get('rules') or [] if isinstance(r, dict) and r.get('key')], on=list(s.get('on') or []), lines=s.get('lines') or 0, tidy=s.get('tidy') or [], place=s.get('place') if s.get('place') in LIMITS else None, past=[r for r in s.get('past') or [] if isinstance(r, dict) and r.get('key')])


def save(path, s):
    fd, tmp = tempfile.mkstemp(prefix='.keep-', dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd, 'w', encoding='utf8') as fh:
            json.dump(s, fh, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def added_at(repeats, gains=None):
    """앱으로 넣은 규칙이 처음 보인 때: 종류 → 때. '뒤에서 돌리기'는 시간 분석이 적어 둔 때를 쓴다"""
    out = {}
    for c in (D.load_json(gains) or {}).get('changes') or [] if gains else []:
        if isinstance(c, dict) and c.get('auto') and re.match(r'^\d{4}-\d\d-\d\d$', str(c.get('day'))):      # 날짜만 안다: 다음 날부터 넣은 뒤로 센다
            out['bg|'] = iso(datetime.strptime(c['day'], '%Y-%m-%d').replace(hour=23, minute=59, second=59).timestamp())
    for g in (D.load_json(repeats) or {}).get('groups') or [] if repeats else []:
        for k, w in kinds(str(g.get('rule') or '')) if isinstance(g, dict) and g.get('added') else ():
            out['%s|%s' % (k, w)] = g['added']
    return out


def said_in(repeats):
    """'다시 말한 것'의 이름: 규칙 → [넣은 것의 이름], 규칙 → [아직 안 넣은 것의 이름]. 화면마다 같은 규칙에 같은 결과를 보이고, 이미 있는 규칙을 또 권하지 않으려고"""
    out, same = defaultdict(list), defaultdict(list)
    for g in (D.load_json(repeats) or {}).get('groups') or [] if repeats else []:
        for k, w in kinds(str(g.get('rule') or '')) if isinstance(g, dict) and g.get('key') else ():
            (out if g.get('added') else same)['%s|%s' % (k, w)].append(g['key'])
    return out, same


def view(store, repeats, gains, folder, config, now):
    added, (said, same), blocked, on, rules = added_at(repeats, gains), said_in(repeats), guard_log(folder), set(store['on']), []
    for r in store['rules']:
        a = added.get(r['key'])
        h = a and hour(D.parse_ts(a).timestamp())
        week = total(r['hours'], hour(now - WEEK * 86400))
        if h and h > hour(now - WEEK * 86400):         # 넣은 지 한 주가 안 됐으면 넣은 뒤만 본다
            week = total(r['hours'], h + '~')
        st = 'wait' if blind(r['hours'], max(h + '~' if h else '', hour(now - WEEK * 86400))) > sum(week) else state(r, *week)
        last, run = streak({k: v for k, v in r['hours'].items() if not h or k >= h})
        if mending(st, week, last, run, now):
            st = 'mend'
        rules.append(dict({k: r[k] for k in ('key', 'kind', 'what', 'text', 'file', 'line', 'dirs', 'ex')}, name=NAMES[r['kind']], only=r['kind'] in COUNT_ONLY, week=week, unsure=blind(r['hours'], hour(now - DAYS * 86400)), stale=r.get('how') != HOW.get(r['kind']), state=st, last=last and last + ':00:00+00:00', run=run, said=said.get(r['key'], []), same=same.get(r['key'], []), added=a,
                          before=total(r['hours'], '', h) if h else None, after=total(r['hours'], h + '~') if h else None,
                          weeks=[total(r['hours'], hour(now - (i + 1) * WEEK * 86400), hour(now - i * WEEK * 86400)) for i in range(WEEKS)][::-1],
                          can='' if r['kind'] not in CAN_GUARD else {'bg': 'tell', 'ask': 'ask'}.get(r['kind'], 'stop'), caught=total(r['hours'], max(h + '~' if h else '', hour(now - DAYS * 86400)))[1], on=r['key'] in on, blocked=blocked.get(r['key'], 0)))
    rules.sort(key=lambda r: ({'bad': 0, 'some': 1, 'use': 2, 'wait': 3, 'mend': 4, 'good': 5}[r['state']], -r['week'][1], r['key']))
    return dict(made=iso(now), lines=store['lines'], rules=rules, tidy=store['tidy'], place=dict(limit=store['place'], limits=LIMITS, blocked=blocked.get(PLACE, 0), said=blocked.get('say|', 0)), wired=wired(config, folder), guard=os.path.join(folder, 'guard.py'), settings=os.path.join(config, 'settings.json'), hooks=hook_conf(folder))


def relapsed(store, v):
    """지켜지다 다시 자주 어기게 된 규칙. 한 번 알린 것은 다시 지켜질 때까지 알리지 않는다"""
    out, by = [], {r['key']: r for r in store['rules']}
    for r in v['rules']:
        was = by[r['key']].get('told')
        if r['state'] == 'bad' and was == 'good':
            out.append(r['key'])
        if r['state'] in ('good', 'bad'):
            by[r['key']]['told'] = r['state']
    return out


def main(argv=None):
    config = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(os.path.expanduser('~'), '.claude')
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--config', default=config)
    ap.add_argument('--store', required=True)
    ap.add_argument('--guard', required=True, help='막는 장치를 두는 폴더')
    ap.add_argument('--repeats', help='다시 말한 것 파일(규칙을 넣은 때)')
    ap.add_argument('--gains', help='시간 분석 파일(뒤에서 돌리는 규칙을 넣은 때)')
    ap.add_argument('--until')
    ap.add_argument('--no-files', action='store_true', help='규칙 파일을 다시 읽지 않고 지난번에 본 규칙만 센다(저절로 확인)')
    ap.add_argument('--quick', action='store_true', help='대화 기록을 읽지 않고 지난번에 센 것으로 화면만 다시 만든다(켜기·끄기·걸렸는지 확인)')
    ap.add_argument('--on', help='이 규칙을 막는다')
    ap.add_argument('--off', help='막기를 끈다')
    ap.add_argument('--place', type=int, help='저장 위치 확인: 규칙 문서의 글자 상한. 0이면 끈다')
    ap.add_argument('--watch-stdin', action='store_true')
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    if a.watch_stdin:
        D.watch_parent()
    now = (D.parse_ts(a.until) if a.until else datetime.now(timezone.utc)).timestamp()
    pdir, store, since = os.path.join(a.config, 'projects'), load(a.store), now - DAYS * 86400
    if not a.quick:
        sessions = [rows for rows, _ in N.read_sessions(pdir, since, now)]
        xs = sorted((x for rows in sessions for x in walk(rows)), key=lambda x: x[1])
        if a.no_files:
            rules, lines = [{k: r[k] for k in ('key', 'kind', 'what', 'text', 'file', 'line', 'dirs')} for r in store['rules']], None
        else:
            known = {d for r in store['rules'] for d in r['dirs'] or [] if os.path.isdir(d)}      # 대화 기록이 지워진 프로젝트의 규칙도 이어서 본다
            rules, lines = find_rules(a.config, sorted(known | set(R.cwds_of(pdir))))
        keys, was = {r['key'] for r in rules}, store['past'] + store['rules']
        store['rules'] = count(rules, store, xs, min([t for rows in sessions for t, _ in rows[:1]] or [now]), now)
        store['past'] = list({r['key']: r for r in was if r['key'] not in keys and max(r.get('hours') or [''], default='') >= hour(now - KEEP_DAYS * 86400)}.values())      # 뺐다가 다시 넣은 규칙도 전에 센 값을 잇는다
        if lines is not None:
            where = [str(next((e['cwd'] for _, e in rows if e.get('cwd')), '')) for rows in sessions]
            store.update(lines=len({R.norm(x['full']) for x in lines}), tidy=tidy(store['rules'], lines, lambda ds: sum(U.inside(c, ds) for c in where), now))
    keys = {r['key'] for r in store['rules'] if r['kind'] in CAN_GUARD}
    if a.on and a.on not in keys:
        sys.exit('오류: 막을 수 없는 규칙입니다')
    store['on'] = sorted(((set(store['on']) | ({a.on} if a.on else set())) - {a.off}) & keys)
    if a.place is not None:
        if a.place and a.place not in LIMITS:
            sys.exit('오류: 고를 수 없는 상한입니다')
        store['place'] = a.place or None
    if store['on'] or store['place'] or os.path.isdir(a.guard):
        write_guard(a.guard, store['rules'], set(store['on']), store['place'])
    v = view(store, a.repeats, a.gains, a.guard, a.config, now)
    v['relapsed'] = [] if a.quick else relapsed(store, v)
    save(a.store, store)
    print(json.dumps(v, ensure_ascii=False))


if __name__ == '__main__':
    main()
