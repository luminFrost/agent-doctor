#!/usr/bin/env python3
"""이번 주 한 일: Claude와 일한 저장소에서 끝낸 것(기본 브랜치에 합친 PR·커밋), 내보낸 버전, 아직 합치지 않은 커밋을 모은다.
  - 어느 저장소인지는 대화를 연 폴더가 아니라 Claude가 고치고 명령을 돌린 폴더로 안다.
  - 내 것만: 커밋의 이메일이 그 저장소의 user.email과 같거나, 이 PC의 대화에서 올린 PR.
  - 커밋하지 않은 대화는 제목(없으면 처음 시킨 말의 첫 줄)과 시간으로 보인다. 끝난 일인지는 사람이 고른다.
  기록과 저장소를 읽기만 한다. 원격에서 새로 받지 않고, 밖으로 보내지 않는다.
  python3 worklog.py [--until ISO]"""
import argparse
import glob
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import diagnose as D
import gains
import repeats

TALK_MIN = 300         # 이보다 짧은 대화는 한 일로 적지 않는다(초)
ITEMS_MAX = 200
TITLE_MAX = 160
ASK_LINE = 80          # 제목이 없는 대화에서 보일 글자
ASK_MIN = 10           # 처음 시킨 말로 삼을 길이("시작해 줘" 같은 짧은 말보다 뒤의 긴 말이 낫다)
COMMITS = re.compile(r'\bgit\b[^\n;&|]*\s(?:commit|merge)\b|\bgh\s+pr\s+(?:create|merge)\b')
EDITS = ('Edit', 'Write', 'MultiEdit', 'NotebookEdit')
CD = re.compile(r'(?:^|[;&|(\n])\s*(?:cd|git\s+-C)\s+("[^"]+"|\'[^\']+\'|[^\s;&|)]+)')
PR_MERGE = re.compile(r'Merge pull request #(\d+)')
SQUASH = re.compile(r'\s*\(#(\d+)\)\s*$')
PULLED = re.compile(r"Merge (?:remote-tracking )?branch '(?:origin/)?(?:main|master)'|Merge branch '[^']+' of ")


def git(where, *args):
    """읽기만 하는 git 한 번. 저장소 설정이 다른 프로그램을 띄우거나 원격에서 받아 오지 않게 한다"""
    try:
        p = subprocess.run(['git', '-c', 'core.fsmonitor=false', '-c', 'log.showSignature=false', '-C', where, *args], capture_output=True, text=True, errors='replace', timeout=20,
                           env=dict(os.environ, GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0', GIT_NO_LAZY_FETCH='1'))
        return p.stdout if p.returncode == 0 else ''
    except (OSError, subprocess.SubprocessError):
        return ''


def title(t):
    return re.sub(r'\s+', ' ', repeats.mask(t)).strip()[:TITLE_MAX]


# ---------- 어느 저장소에서 일했나
class Repos:
    def __init__(self, home):
        self.dirs, self.tops, self.home = {}, {}, os.path.realpath(home)
        self.temps = [os.path.realpath(x) for x in ('/tmp', '/var/folders', tempfile.gettempdir())]

    def of(self, path):
        """경로가 든 저장소의 열쇠(워크트리가 여럿이어도 하나). 저장소가 아니거나 임시 폴더면 None"""
        d = os.path.realpath(path)
        seen = []
        while d not in self.dirs:
            seen.append(d)
            if os.path.exists(os.path.join(d, '.git')):
                self.dirs[d] = self._common(d)
                break
            up = os.path.dirname(d)
            if up == d:
                self.dirs[d] = None
                break
            d = up
        for x in seen:
            self.dirs[x] = self.dirs[d]
        return self.dirs[d]

    def _common(self, top):
        if not D._in_dir(top, self.home) and any(D._in_dir(top, t) for t in self.temps):
            return None
        g = git(top, 'rev-parse', '--git-common-dir').strip()
        if not g:
            return None
        key = os.path.realpath(os.path.join(top, g))
        self.tops.setdefault(key, top)
        return key


def places(name, inp):
    """도구 호출이 가리키는 폴더들(고친 파일, cd, git -C)"""
    if name in EDITS:
        p = str(inp.get('file_path') or inp.get('notebook_path') or '')
        return [os.path.dirname(p)] if os.path.isabs(p) else []
    if name != 'Bash':
        return []
    out = []
    for m in CD.finditer(str(inp.get('command') or '')):
        p = os.path.expanduser(m.group(1).strip('"\'').replace('$HOME', '~', 1))
        if os.path.isabs(p):
            out.append(p)
    return out


def talk_titles(pdir, begin):
    """세션마다 Claude Code가 붙인 제목(마지막 것)"""
    out = {}
    for f in glob.glob(os.path.join(glob.escape(pdir), '*', '*.jsonl')):
        try:
            if os.path.getmtime(f) < begin:
                continue
            with open(f, encoding='utf8', errors='replace') as fh:
                for line in fh:
                    if '-title"' not in line[:200]:
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    t = e.get('customTitle') or e.get('aiTitle') if isinstance(e, dict) else None
                    if t and (e.get('type') == 'custom-title' or not out.get(e.get('sessionId'), ('', False))[1]):
                        out[e.get('sessionId')] = (title(str(t)), e.get('type') == 'custom-title')     # 사람이 붙인 제목이 먼저
        except OSError:
            continue
    return {k: v[0] for k, v in out.items()}


def ask_line(e):
    """사람이 친 말의 첫 줄(가린 것). 사람이 친 말이 아니면 None"""
    c = e['message'].get('content') if isinstance(e.get('message'), dict) and repeats.human(e) else None
    if repeats.clean(c) is None:
        return None
    if isinstance(c, list):
        c = '\n'.join(str(b.get('text') or '') for b in c if isinstance(b, dict) and b.get('type') == 'text')
    c = repeats.SYSTEM.sub('\n', repeats.PASTED.sub('\n', repeats.mask(str(c))))      # 여러 줄짜리 키도 가리도록 나누기 전에 가린다
    t = next((x for x in map(repeats.clean, c.split('\n')) if x), None) or repeats.clean(c)
    return t if not t or len(t) <= ASK_LINE else t[:ASK_LINE - 1].rstrip() + '…'


def walk(pdir, weeks, repos):
    """(주, 저장소, 세션) → 일한 초, 이 PC에서 올린 PR {(저장소 이름, 번호)}, (주, 세션) → 처음 시킨 말, 커밋한 (주, 세션)"""
    act, prs, asks, made = defaultdict(float), set(), {}, set()
    week = lambda t: next((i for i, x in enumerate(weeks) if x['begin'] <= t < x['end']), None)
    for rows, _ in gains.read_sessions(pdir, weeks[-1]['begin'], weeks[0]['end']):
        cur, cwd, last, sid = None, None, None, None
        for t, e in rows:
            if e.get('type') == 'pr-link':
                prs.add((str(e.get('prRepository') or '').lower(), str(e.get('prNumber') or '')))
                continue
            sid = e.get('sessionId') or sid
            at = (week(t), sid)
            if len(asks.get(at) or '') < ASK_MIN:
                asks[at] = max(asks.get(at) or '', ask_line(e) or '', key=len)
            c = str(e.get('cwd') or '')
            if c and c != cwd:
                cwd, cur = c, repos.of(c)
            m = e.get('message')
            for b in m['content'] if e.get('type') == 'assistant' and isinstance(m, dict) and isinstance(m.get('content'), list) else []:
                if isinstance(b, dict) and b.get('type') == 'tool_use' and isinstance(b.get('input'), dict):
                    if b.get('name') == 'Bash' and COMMITS.search(str(b['input'].get('command') or '')):
                        made.add(at)
                    for p in places(str(b.get('name') or ''), b['input']):
                        cur = repos.of(p) or cur
            if last is not None and t - last <= gains.IDLE:
                w = week(last)
                if w is not None:
                    act[(w, cur, sid)] += t - last
            last = t
    return act, prs, asks, made


# ---------- 저장소에서 한 일
def repo_work(top, common, weeks, prs):
    url = git(top, 'config', '--get', 'remote.origin.url').strip()
    slug = re.sub(r'\.git$', '', re.sub(r'^.*[:/]([^/:]+/[^/]+)$', r'\1', url.rstrip('/'))).lower() if url else ''
    base = re.sub(r'\.git$', '', os.path.basename(url.rstrip('/'))) if url else ''
    name = base or os.path.basename(os.path.dirname(common) if os.path.basename(common) == '.git' else common)
    me = {x.strip().lower() for x in git(top, 'config', '--get-all', 'user.email').splitlines() if x.strip()}      # 계정 설정의 것과 이 저장소의 것 모두
    head = git(top, 'symbolic-ref', '-q', 'refs/remotes/origin/HEAD').strip()
    names = [head.rsplit('/', 1)[-1]] if head else ['main', 'master']
    have = set(git(top, 'for-each-ref', '--format=%(refname)', 'refs/heads', 'refs/remotes').split())
    refs = [r for n in names for r in ('refs/remotes/origin/' + n, 'refs/heads/' + n) if r in have]
    mine = lambda mail: mail.lower() in me
    hashes = set()                    # 내가 끝낸 일의 커밋(태그가 내 것인지 볼 때 씀)
    since = '--since=%d' % (weeks[-1]['begin'] - 86400)
    out = [dict(done=[], doing=[], rel=[]) for _ in weeks]

    def week(ts):
        return next((i for i, x in enumerate(weeks) if x['begin'] <= ts < x['end']), None)

    def rows(*args):
        for x in git(top, 'log', '--format=%H%x1f%ct%x1f%ae%x1f%P%x1f%s%x1f%b%x1e', since, *args).split('\x1e'):
            v = x.strip('\n').split('\x1f')
            if len(v) == 6 and v[1].isdigit():
                yield v[0], int(v[1]), v[2], v[3].split(), v[4], v[5]
    for sha, ts, mail, parents, subj, body in rows('--first-parent', *refs, '--') if refs else ():
        w = week(ts)
        if w is None:
            continue
        n, t = None, subj
        if len(parents) > 1:
            m = PR_MERGE.match(subj)
            if not m and PULLED.match(subj):
                continue                              # 최신 것을 받아 온 합치기
            n = m.group(1) if m else None
            inside = git(top, 'log', '--no-merges', '--format=%ae%x1f%s', '%s..%s' % (parents[0], parents[1])).splitlines()
            if not ((slug, n) in prs or any(mine(x.split('\x1f', 1)[0]) for x in inside)):
                continue                              # 남의 PR을 합쳐 준 것
            if m:
                t = next((x.strip() for x in body.splitlines() if x.strip()), '') or subj
            elif len(inside) == 1:
                t = inside[0].split('\x1f', 1)[-1]
        else:
            m = SQUASH.search(subj)
            if m:
                n, t = m.group(1), subj[:m.start()]
            if not (mine(mail) or (n and (slug, n) in prs)):
                continue
        hashes.add(sha)
        out[w]['done'].append(dict(t=title(t), n=int(n) if n else None, day=gains.day_of(ts)))
    seen = {x['t'] for o in out for x in o['done']}
    for _, ts, mail, _p, subj, _b in rows('--no-merges', '--branches', '--remotes', *(['--not'] + refs if refs else []), '--'):
        w, t = week(ts), title(subj)
        if w is not None and mine(mail) and t not in seen:      # 다시 얹은 같은 커밋은 한 번만
            seen.add(t)
            out[w]['doing'].append(dict(t=t, day=gains.day_of(ts)))
    for x in git(top, 'for-each-ref', '--sort=-creatordate', '--format=%(creatordate:unix)%1f%(refname:short)%1f%(objectname) %(*objectname) %(authoremail)%(*authoremail)', 'refs/tags').splitlines():
        v = x.split('\x1f')
        if len(v) == 3 and v[0].isdigit() and week(int(v[0])) is not None and (hashes & set(v[2].split()) or any('<%s>' % x in v[2].lower() for x in me)):
            out[week(int(v[0]))]['rel'].append(title(v[1]))
    return name, bool(me), out


def weeks_of(now):
    """이번 주(월요일부터 지금까지)와 지난주. 이 PC의 시각"""
    n = now.astimezone().replace(tzinfo=None)
    mon = (n - timedelta(days=n.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    f = lambda d: d.strftime('%Y-%m-%d')
    return [dict(id='this', begin=mon.timestamp(), end=now.timestamp() + 1, first=f(mon), last=f(n)),
            dict(id='last', begin=(mon - timedelta(days=7)).timestamp(), end=mon.timestamp(), first=f(mon - timedelta(days=7)), last=f(mon - timedelta(days=1)))]


def report(pdir, now, home):
    weeks, repos = weeks_of(now), Repos(home)
    act, prs, asks, made = walk(pdir, weeks, repos)
    titles = talk_titles(pdir, weeks[-1]['begin'])
    work = {k: repo_work(repos.tops[k], k, weeks, prs) for k in sorted({k for _, k, _s in act if k})}
    out = []
    for i, w in enumerate(weeks):
        projects, talks = [], defaultdict(lambda: dict(act=0, dup=0, repo=None))
        for k, (name, me, ws) in work.items():
            secs = {s: v for (wi, kk, s), v in act.items() if wi == i and kk == k}
            x = ws[i]
            if x['done'] or x['doing'] or x['rel']:
                projects.append(dict(key=D.digest(k)[:10], name=name, act=round(sum(secs.values())), me=me, **{q: x[q][:ITEMS_MAX] for q in ('done', 'doing', 'rel')}))
            for s, v in secs.items():
                if not (x['done'] or x['doing'] or x['rel']):
                    talks[s]['act'] += v
                elif (i, s) not in made:              # 커밋이 있는 저장소에서 커밋하지 않은 대화
                    talks[s].update(act=talks[s]['act'] + v, dup=talks[s]['dup'] + v, repo=name)
        for (wi, k, s), v in act.items():
            if wi == i and k is None:
                talks[s]['act'] += v
        projects.sort(key=lambda p: (-len(p['done']), -p['act'], p['name']))
        tl = [dict(t=titles.get(s) or asks.get((i, s)), ask=not titles.get(s), repo=x['repo'], act=round(x['act']), dup=round(x['dup'])) for s, x in talks.items() if x['act'] >= TALK_MIN]
        tl = sorted((x for x in tl if x['t']), key=lambda x: (-x['act'], x['t']))
        out.append(dict(id=w['id'], first=w['first'], last=w['last'], act=round(sum(v for (wi, _, _s), v in act.items() if wi == i)), projects=projects,
                        talks=tl[:ITEMS_MAX], no_me=sorted(work[k][0] for k in work if not work[k][1])))
    return dict(at=now.isoformat(timespec='seconds'), weeks=out)


def main(argv=None):
    home = os.path.expanduser('~')
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--config', default=os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(home, '.claude'))
    ap.add_argument('--until')
    ap.add_argument('--watch-stdin', action='store_true')
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    if a.watch_stdin:
        D.watch_parent()
    now = D.parse_ts(a.until) if a.until else datetime.now(timezone.utc)
    if now is None:
        sys.exit('오류: 기준 시각을 읽지 못했습니다: %r' % a.until)
    print(json.dumps(report(os.path.join(a.config, 'projects'), now, home), ensure_ascii=False))


if __name__ == '__main__':
    main()
