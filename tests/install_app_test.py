#!/usr/bin/env python3
"""설치 명령(install-app.sh) 시험: 이 PC 안에 가짜 GitHub Release(최신 판 정보 + dmg)를 띄우고 스크립트를 돌린다.
실제 응용 프로그램 폴더·실행 중인 앱은 건드리지 않는다(설치 폴더·홈을 임시 폴더로 바꿈, 앱 끄기·열기 끔).
  python3 tests/install_app_test.py   → 하나라도 실패하면 종료 코드 1"""
import hashlib, http.server, json, os, subprocess, sys, tempfile, threading
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'install-app.sh')
APP = 'Agent Doctor.app'


def make_dmg(tmp, marker):
    """마커 파일이 든 가짜 'Agent Doctor.app'을 담은 dmg"""
    src = os.path.join(tmp, 'src-' + marker)
    os.makedirs(os.path.join(src, APP, 'Contents'))
    open(os.path.join(src, APP, 'Contents', 'marker'), 'w').write(marker)
    dmg = os.path.join(tmp, marker + '.dmg')
    subprocess.run(['hdiutil', 'create', '-quiet', '-fs', 'HFS+', '-volname', 'Agent Doctor', '-srcfolder', src, '-format', 'UDZO', dmg], check=True)
    return dmg


class Fake:
    """mode: ok | baddigest | noasset | down"""
    def __init__(self, dmg):
        self.dmg, self.mode = dmg, 'ok'
        fake = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if fake.mode == 'down':
                    self.send_response(500); self.end_headers(); return
                if self.path.startswith('/api'):
                    data = open(fake.dmg, 'rb').read()
                    dig = hashlib.sha256(data).hexdigest() if fake.mode != 'baddigest' else '0' * 64
                    name = 'agent-doctor-9.9.9-arm64.dmg' if fake.mode != 'noasset' else 'agent-doctor-9.9.9-x64.dmg'
                    body = json.dumps({'tag_name': 'v9.9.9', 'assets': [
                        {'name': 'notes.txt', 'browser_download_url': f'http://127.0.0.1:{port}/dl/notes.txt', 'digest': 'sha256:' + '1' * 64},
                        {'name': name, 'browser_download_url': f'http://127.0.0.1:{port}/dl/{name}', 'digest': 'sha256:' + dig}]}).encode()
                    self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(body); return
                if self.path.startswith('/dl/'):
                    self.send_response(200); self.end_headers(); self.wfile.write(open(fake.dmg, 'rb').read()); return
                self.send_response(404); self.end_headers()
        self.srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        port = self.srv.server_address[1]
        self.api = f'http://127.0.0.1:{port}/api'
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


def run(env):
    e = dict(os.environ, AD_NO_OPEN='1', AD_NO_QUIT='1', **env)
    return subprocess.run(['bash', SCRIPT], env=e, capture_output=True, text=True, timeout=180)


def marker(d):
    p = os.path.join(d, APP, 'Contents', 'marker')
    return open(p).read() if os.path.exists(p) else None


def put(d, name, text):
    os.makedirs(os.path.join(d, APP, 'Contents'), exist_ok=True)
    open(os.path.join(d, APP, 'Contents', name), 'w').write(text)


def quarantined(d):
    r = subprocess.run(['xattr', '-r', os.path.join(d, APP)], capture_output=True, text=True)
    return 'com.apple.quarantine' in r.stdout


def mounted(scratch):
    """스크립트가 쓴 임시 폴더(TMPDIR)의 dmg가 아직 붙어 있는지 — 사람이 따로 연 dmg는 세지 않는다"""
    real = os.path.realpath(scratch)
    info = subprocess.run(['hdiutil', 'info'], capture_output=True, text=True).stdout
    return scratch in info or real in info


def detach_all(scratch):
    """시험이 끝나면 이 시험의 임시 폴더에 붙은 dmg를 뗀다(스크립트가 못 뗀 경우에도 임시 폴더를 지울 수 있게)"""
    info = subprocess.run(['hdiutil', 'info'], capture_output=True, text=True).stdout
    for line in info.splitlines():
        m = line.split('\t')[-1].strip()
        if m.endswith('/mnt') and (scratch in m or os.path.realpath(scratch) in m):
            subprocess.run(['hdiutil', 'detach', '-force', '-quiet', m])


def main():
    res = []
    out = lambda r: (r.stdout + r.stderr).strip()[-200:]
    with tempfile.TemporaryDirectory() as tmp:
        fake = Fake(make_dmg(tmp, 'new'))
        apps, home = os.path.join(tmp, 'Applications'), os.path.join(tmp, 'home')
        os.makedirs(apps); os.makedirs(home)
        scratch = os.path.join(tmp, 'scratch')
        os.makedirs(scratch)
        base = {'TMPDIR': scratch + '/', 'AD_API': fake.api, 'AD_APPS_DIR': apps, 'HOME': home, 'AD_ARCH': 'arm64', 'AD_OSVER': '15.1'}

        r = run(base)
        res.append(('I1', '설치: 최신 판 dmg를 받아 지문을 확인하고 응용 프로그램 폴더에 넣음, "인터넷에서 받음" 표시 없음, 다 쓴 dmg는 떼어 냄',
                    r.returncode == 0 and marker(apps) == 'new' and not quarantined(apps) and not mounted(scratch) and '9.9.9' in r.stdout, out(r)))

        put(apps, 'marker', 'old')
        put(apps, 'old-only', 'x')
        r = run(base)
        res.append(('I2', '업데이트: 같은 명령을 다시 돌리면 옛 판을 통째로 새 판으로 바꿈(옛 판에만 있던 파일 없음)',
                    r.returncode == 0 and marker(apps) == 'new' and not os.path.exists(os.path.join(apps, APP, 'Contents', 'old-only')), out(r)))

        put(apps, 'marker', 'old')
        fake.mode = 'baddigest'
        r = run(base)
        res.append(('I3', '받은 파일의 지문이 Release에 적힌 것과 다르면 멈추고 깔린 앱은 그대로',
                    r.returncode != 0 and marker(apps) == 'old' and '지문' in r.stderr and not mounted(scratch), out(r)))
        fake.mode = 'ok'

        r = run(dict(base, AD_ARCH='x86_64'))
        res.append(('I4', 'Intel Mac이면 받지 않고 "지원하지 않음" 안내', r.returncode != 0 and 'Intel' in r.stderr and marker(apps) == 'old', out(r)))

        r = run(dict(base, AD_OSVER='12.7'))
        res.append(('I5', 'macOS 13보다 낮으면 받지 않고 안내', r.returncode != 0 and '13' in r.stderr and marker(apps) == 'old', out(r)))

        fake.mode = 'noasset'
        r = run(base)
        res.append(('I6', 'Release에 Apple Silicon 설치 파일이 없으면 멈춤', r.returncode != 0 and '설치 파일' in r.stderr and marker(apps) == 'old', out(r)))

        fake.mode = 'down'
        r = run(base)
        res.append(('I7', 'GitHub에 연결되지 않으면 이유를 안내하고 멈춤', r.returncode != 0 and '연결' in r.stderr and marker(apps) == 'old', out(r)))
        fake.mode = 'ok'

        ro = os.path.join(tmp, 'ro')
        os.makedirs(ro); os.chmod(ro, 0o555)
        r = run(dict(base, AD_APPS_DIR=ro))
        os.chmod(ro, 0o755)
        homeapps = os.path.join(home, 'Applications')
        res.append(('I8', '응용 프로그램 폴더에 쓸 권한이 없으면(일반 계정) 내 홈의 Applications에 넣고 그 위치를 알려 줌',
                    r.returncode == 0 and marker(homeapps) == 'new' and 'Applications' in r.stdout, out(r)))
        r1 = run(dict(base, AD_XCODE_SELECT='/usr/bin/false', AD_PY_EXTRA=''))
        r2 = run(dict(base, AD_XCODE_SELECT='/usr/bin/true', AD_PY_EXTRA=''))
        res.append(('I9', '설치 뒤 개발자 도구(python3)가 없으면 검사 전에 할 일(xcode-select --install)을 알려 줌, 있으면 말하지 않음',
                    r1.returncode == 0 and 'xcode-select --install' in r1.stdout and r2.returncode == 0 and 'xcode-select' not in r2.stdout, out(r1)))
        fake.srv.shutdown()
        detach_all(scratch)

    for i, d, ok, note in res:
        print(f"{'통과' if ok else '실패'}  {i}  {d}  ({note if not ok else ''})")
    print(f'\n통과 {sum(1 for x in res if x[2])} / {len(res)}')
    return 0 if all(x[2] for x in res) else 1


if __name__ == '__main__':
    sys.exit(main())
