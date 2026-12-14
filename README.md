# agent-doctor — AI 설정 진단

Claude Code의 규칙(CLAUDE.md)·문서·skill·hook·플러그인 설정을 점검하고, 항목마다 고치는 방법을 안내하는 Mac 앱·명령입니다. Anthropic의 공식 도구가 아닙니다.

내 PC의 Claude Code 대화 기록을 읽어, **규칙·문서·플러그인·hook 설정 때문에 생긴 낭비**를 숫자로 보여 준다.
설치할 것은 없다(Python 3.9+ 표준 라이브러리만). 기록은 내 PC 밖으로 나가지 않는다.

## 쓸 수 있는 PC

| 항목 | 필요한 것 |
|---|---|
| 대상 | 터미널을 쓰는 Claude Code 사용자(안내에 터미널 명령이 나온다) |
| PC | **Apple Silicon Mac**(M1 이후). Intel Mac·Windows·Linux는 지원하지 않는다 |
| macOS | 13(Ventura) 이상 |
| Python | python3 3.9 이상(Mac 기본 `/usr/bin/python3`). 없으면 터미널에서 `xcode-select --install` |
| Claude Code | 이 PC에서 써 온 기록(`~/.claude`)이 있어야 검사할 것이 있다 |
| 저장 공간 | 앱 약 260MB(설치 파일 약 120MB) |

내 Mac이 Apple Silicon인지: 메뉴 → 이 Mac에 관하여 → "칩"이 Apple M…이면 된다(터미널 `uname -m` 결과가 `arm64`).

## 실행
```sh
python3 agent_doctor.py                       # 결과: ./agent-doctor-report/index.html, report.md, data.json
python3 agent_doctor.py --out reports/$(date +%F) --samples   # 사람 메시지 앞 90자 표본 포함(개인정보, 기본 끔)
python3 agent_doctor.py --projects-dir /다른/경로 --lang en   # 기록 위치·수정 요청을 찾을 말 바꾸기
```
몇 초면 끝난다(기록 600MB 기준 3초).

## 점검 항목과 기준 바꾸기
`agent-doctor.example.json`을 `agent-doctor.json`으로 복사해 고치면 기준이 바뀐다(`--config`로 다른 파일 지정).

| 점검 | 구분 | 바꿀 수 있는 것 |
|---|---|---|
| 쓰지 않음 | **필수**(끌 수 없음) | — |
| 중복 | **필수** | `threshold`(같다고 볼 비율, 기본 0.6), `min_chars`(비교할 최소 글자, 기본 25) |
| 정확하지 않음 | **필수** | — |
| 모호함 | 선택 | 끄기, `words_add`·`words_remove`(기준 없는 말 목록) |
| 정리 후보 | 선택 | 끄기, `max_rule_lines`(기본 200), `history_pattern`(이력으로 볼 정규식) |
| 사용자 점검 | 추가 | `custom`: id·name·pattern(정규식)·kinds(규칙·skill·에이전트·메모리·문서)·why·recommend |

그 밖에 `exclude`(빼고 볼 경로 glob), `skip_dirs_add`(건너뛸 폴더), `correction_words_add`(수정 요청으로 볼 말). 이번 점검에 쓴 기준 전부는 결과의 **점검 기준** 페이지(`details/criteria.html`)에 나온다. 필수 항목을 끄려고 하면 켠 채로 두고 그렇게 적는다.

## 결과 파일
| 파일 | 내용 |
|---|---|
| `index.html` | 요약 한 장: 파일 수(md·skill·hook·에이전트), 점검 다섯 가지 건수와 상세보기, 지적이 많은 파일, 사용 비용 |
| `details/<점검>.html` · `.csv` | 점검마다 권장·참고 문서·프로젝트별·파일별 그래프와 전체 목록, 내려받기 |
| `details/files.html` · `files.csv` · `hooks.csv` | 대상 파일·플러그인·hook 전체 목록(자동으로 실린 세션, 대화에서 읽힌 횟수) |
| `details/usage.html` · `.csv` | 프로젝트별 토큰·자동 글·hook 차단·수정 요청 |
| `details/criteria.html` | 이번에 쓴 점검 기준과 설정 적용 기록 |
| `guide.html` | 권장과 공식 참고 문서(확인한 사실 인용) |
| `report.md` | 요약 md |

## 무엇을 재나
| 항목 | 뜻 | 어디서 |
|---|---|---|
| 자동으로 실리는 글 | 세션마다 들어가는 skill 목록·hook 글·규칙 파일의 크기, 그리고 그것이 응답마다 다시 읽힌 양(추정) | 기록의 `skill_listing`·`hook_additional_context`·`instructions` |
| 쓰지 않는 skill | skill 목록의 출처(플러그인)별 크기와 실제 사용 횟수 | 가장 긴 skill 목록 + `Skill` 호출 |
| hook 차단 | 도구 실행을 막은 hook(이름은 오류 문구에서 자동으로)과 답을 다시 쓰게 한 Stop hook | 오류로 끝난 도구 결과, `hook_blocking_error` |
| hook 스크립트 | hook이 실행할 스크립트 파일이 실제로 있나(없으면 돌 때마다 실패). 실행 기록은 출력이 있는 hook만 남아 "안 쓰는 hook"은 판정하지 않는다 | settings.json·hooks.json |
| 겹치는 규칙 | 세션마다 실리는 규칙 파일(CLAUDE.md·rules·메모리) 사이에 거의 같은 줄 | `instructions` 첨부의 파일 원문 |
| 다시 읽지 않은 문서 | 대화 중 Write로 만든 md 중 그 뒤 어느 대화에서도 Read하지 않은 것 | `Write`·`Read` 호출 |
| 수정 요청 | 사람 메시지 중 "왜·안돼·이해가 안·wrong…" 같은 말이 든 것(어림) | 사람 메시지 |
| 토큰 | 프로젝트별 작업 토큰(입력+출력+캐시 쓰기)·캐시 읽기 | 응답 `usage` |

프로젝트는 작업 폴더의 git 저장소로 묶는다(같은 저장소의 worktree는 하나).

## 결과 읽는 법
1. `index.html` 맨 위 "발견"과 "바꿀 것(C1~C5)"을 본다.
2. 하나를 고쳐 본다(예: 쓰지 않는 플러그인 끄기, 차단이 많은 hook 다시 보기, 겹친 규칙을 `~/.claude/CLAUDE.md` 한 곳으로).
3. 며칠 쓰고 같은 명령으로 다시 재서 숫자가 줄었는지 본다. 날짜별 `--out`으로 남기면 비교할 수 있다.

## 한계
- 자동 글의 토큰은 글자 ÷ 2.5로 **추정**한다(`--chars-per-token`).
- 재읽기는 캐시가 그대로 다시 읽힌다는 가정이다.
- 차단 비용은 응답 1회의 평균 캐시 읽기 × 차단 수다.
- 수정 요청은 낱말로 찾은 **어림**이다. `--samples`로 표본을 보고 판단한다.
- 사람이 편집기로 직접 연 문서는 "읽음"으로 세지 못한다.
- 기록 형식은 Claude Code 버전에 따라 바뀔 수 있다. 모르는 항목은 건너뛴다.

## 같은 결과 다시 내기
`--until 2026-12-14T00:00`을 주면 그 시각 뒤의 대화 기록은 보지 않습니다. 대화가 계속 쌓이는 중에도 같은 명령은 같은 결과(파일 내용까지)를 냅니다.

## 고칠 계획과 비교
- 결과의 `fixplan.html`(고칠 계획)에서 무엇을 얼마나 고치고, 고치면 얼마나 줄어드는지 정합니다. 체크하면 합계가 바뀝니다.
- 고친 뒤 `--compare <지난 결과 폴더>`를 주고 다시 돌리면 점검별 증감이 요약에 나옵니다.
- `--until`에 시간대가 없으면 이 PC 현지 시각으로 봅니다(대화 기록은 UTC). 화면에는 UTC로 적습니다.
- 모호함 점검은 기본으로 꺼져 있습니다(정밀도 40~60%). 켜려면 설정의 `checks.vague.enabled`를 true로.

## AI에게 맡기기
- 검사하면 결과 폴더에 `ai-report.md`(조치 필요·확인 권장)가 생깁니다. Claude Code·Cursor·Codex·Gemini 등에 "이 파일을 읽고 맨 위 규칙대로 하나씩 처리해 줘"라고 넘기면, AI가 먼저 확인 명령으로 지금 상태를 보고 고치기 전에 승인을 받습니다.
- 다른 묶음으로 다시 만들기: `agent-doctor --ai-report <결과 폴더> --scope red|yellow|gray|all|act [--ignore 예외목록.json] [--report-out 파일]`
- 앱에서는 결과 화면의 **AI에게 맡기기** 버튼(지금 보는 묶음, "전체"면 조치 필요·확인 권장).
- 이 파일에는 PC 경로와 규칙 문장 일부가 들어 있습니다. 회사 밖 서비스에 올리기 전에 확인하세요.

## 명령줄 판 (개발자용)
사용자에게는 앱만 나눠 준다. 아래는 앱 없이 터미널에서 같은 검사를 돌리려는 개발자용이다.

1. `bash tools/build.sh` → `dist/agent-doctor` 실행 파일 하나가 생깁니다(파이썬 표준 기능만 씀, 라이브러리·네트워크 필요 없음).
2. 받는 사람은 `dist/agent-doctor`와 `install.sh`를 같은 폴더에 두고 `bash install.sh` → `~/.local/bin/agent-doctor`에 설치됩니다. 지우려면 그 파일 하나만 지우면 됩니다.
3. Mac 기본 파이썬(3.9)부터 돕니다.

## 쓰는 순서
1. `agent-doctor --open` — 결과가 `~/agent-doctor-reports/<날짜-시각>/`에 생기고 브라우저로 열립니다.
2. 요약 맨 위 **고칠 계획**에서 고칠 것에 체크하고, 만들어진 할 일 목록을 복사해 Claude에게 맡깁니다.
3. 고친 뒤 `agent-doctor --compare <지난 결과 폴더> --open` — 점검별로 얼마나 줄었는지 나옵니다.

## 문제 알리기·의견
- **앱:** 설정 → "문제 알리기"(검사가 실패했을 때는 검사 화면에도). 항목이 틀렸으면 그 항목의 "이 항목이 틀렸어요". 의견 폼(구글 폼, 계정 없이 보냄, 응답은 만든 사람만 봄)이 브라우저로 열리고 진단 정보(판·macOS·마지막 검사 숫자·마지막 오류 줄)가 채워진다. 파일 경로·규칙 내용·대화 내용은 들어가지 않는다.
- **GitHub 이슈:** 이 저장소의 Issues(공개). 경로·규칙 문장은 가리고 쓴다.
- 받은 문제는 같은 상황을 시험에 먼저 넣고 고친 뒤 새 판으로 낸다.

## 내보내기 (관리자용)
`bash tools/release.sh --notes <바뀐 것.md>` — 커밋·버전(엔진·앱·잠금 파일)·태그를 확인하고, 전체 시험 → 설치 파일 → GitHub Release까지 한 번에. 먼저 `--dry-run`으로 확인할 수 있다. main 브랜치에서, GitHub와 같은 상태일 때만 내보낸다.

## 라이선스
MIT — [LICENSE](LICENSE)

## 시험
- `python3 tests/run_golden.py` — 정답 시험(가짜 PC에 문제를 심어 잡는지)
- `python3 tests/check_public.py` — 공개 전 개인정보 시험(올릴 파일에 개인 경로·메일·`~/.config/agent-doctor/private-words.txt`의 낱말이 있으면 실패)
- `python3 tests/e2e_install.py` — 사용 시험(만들기 → 설치 → 실행 → 결과 열기·체크 → 고치기 → 다시 점검 → 오류 경우 → Mac 기본 파이썬)
