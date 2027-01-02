# agent-doctor 개발자 문서

사용자 안내는 [README](../README.md)와 [사용 안내](GUIDE.md)에 있다. 여기는 명령줄 판, 점검 기준, 결과 파일, 시험, 내보내기.

## 구성
| 부분 | 파일 |
|---|---|
| 점검 엔진(파이썬 표준 라이브러리만, 3.9 이상) | `agent_doctor.py`, `structure.py` |
| 규칙 관리·막는 장치 | `repeats.py`(되풀이한 요청), `keep.py`(지킴 세기), `guard.py`(Claude Code 훅으로 막기) |
| 문서 관리 | `docs.py`, `layout.py`(전체 구조), `habits.py`(대화 기록에서 되풀이한 절차와 역할), `meaning.py`(규칙 뜻 분석: 보낼 글과 답 거르기), `readers.py`(문서를 읽는 훅·시험·도구 찾기), `relations.py`(문서가 한 말을 코드·파일·git과 견주기), `layout_rules.json`(전체 구조의 기준표) |
| 시간 분석·작업 기록 | `gains.py`, `worklog.py` |
| 진단서 | `diagnose.py`, `report.py` |
| Mac 앱(Electron 45) — 엔진을 `python3`로 돌리고 결과를 보여 줌 | `app/main.js`, `app/preload.js`, `app/since.js`(마지막 검사 뒤 바뀐 것), `app/tidy.js`(용량·정리), `app/renderer/` |
| 명령줄 판 만들기·설치 | `tools/build.sh`, `install.sh` |
| 의견 | `app/feedback.js`(무엇을 담나), `relay/`(받는 창구. 비공개 저장소에 글로 올림) |
| 내보내기 | `tools/release.sh` |
| 시험 | `tests/` |

## 명령줄 판
사용자에게는 앱만 나눠 준다. 앱 없이 터미널에서 같은 검사를 돌리려면:
```sh
python3 agent_doctor.py                          # 결과: ~/agent-doctor-reports/<날짜-시각>/
python3 agent_doctor.py --out <폴더> --open       # 결과 폴더를 정하고 끝나면 브라우저로
python3 agent_doctor.py --compare <지난 결과 폴더>  # 점검별 증감
python3 agent_doctor.py --until 2026-12-14T00:00  # 이 시각 뒤 대화 기록은 보지 않음(같은 결과 다시 내기, 시간대가 없으면 현지 시각)
python3 agent_doctor.py --ai-report <결과 폴더> --scope red|yellow|gray|all|act   # AI에게 맡길 보고서만 다시 만들기
```
- 파일 하나로 묶기: `bash tools/build.sh` → `dist/agent-doctor`. 설치: `bash install.sh` → `~/.local/bin/agent-doctor`(지우려면 그 파일만).
- 나머지 옵션은 `python3 agent_doctor.py --help`.

## 점검 기준 바꾸기
`agent-doctor.example.json`을 `agent-doctor.json`(또는 `~/.agent-doctor.json`)으로 복사해 고치면 기준이 바뀐다(`--config`로 다른 파일). 앱은 앱 데이터 폴더의 `config.json`을 쓴다(설정 화면).

| 점검 | 구분 | 바꿀 수 있는 것 |
|---|---|---|
| 쓰지 않음 | **필수**(끌 수 없음) | `min_sessions`·`min_replies`(근거가 이보다 적으면 판정하지 않음) |
| 중복 | **필수** | `threshold`(같다고 볼 비율, 기본 0.6), `min_chars`(비교할 최소 글자, 기본 25), `min_same`(글자가 똑같은 규칙 줄은 이보다 짧지 않으면 잡음, 기본 10), `min_rule`(늘 읽는 규칙 파일의 줄은 이만큼만 길어도 잡음, 기본 6 — 진단서와 같은 기준) |
| 정확하지 않음 | **필수** | — |
| 모호함 | 선택, 기본 끔(정밀도 40~60%) | 켜기, `words_add`·`words_remove` |
| 정리 후보 | 선택 | 끄기, `max_rule_lines`(기본 200), `history_pattern` |
| 사용자 점검 | 추가 | `custom`: id·name·pattern(정규식)·kinds·why·recommend |

그 밖에 `exclude`(빼고 볼 경로 glob), `skip_dirs_add`, `correction_words_add`, `targets_include`·`targets_exclude`. 이번 검사에 쓴 기준 전부는 결과의 `details/criteria.html`.

## 결과 파일
| 파일 | 내용 |
|---|---|
| `index.html` | 요약 한 장(카드·먼저 볼 3곳·읽지 못한 것·꺼 둔 점검) |
| `fixplan.html` | 해결 계획(묶음별 할 일·줄어드는 양) |
| `guides/<번호>.html` | 항목마다 해결 방법(앱의 "브라우저로 크게 보기") |
| `ai-report.md` | AI에게 맡길 보고서(조치 필요·확인 권장) |
| `tree.html`, `files/` | 구조 보기, 파일별 페이지 |
| `details/<점검>.html`·`.csv` | 점검별 전체 목록, `criteria.html`(기준), `usage.html`(프로젝트별 사용량), `targets.html`(점검 대상), `accounting.csv`(파일 회계) |
| `guide.html` | 권장과 공식 참고 문서 |
| `plan.json` | 앱이 읽는 결과(형식 번호 `format`, 항목 번호 `id`, 건너뛴 수 `skipped`) |
| `summary.json`, `report.md` | 비교용 요약, md 요약 |

## 무엇을 재나
| 항목 | 뜻 | 어디서 |
|---|---|---|
| 자동으로 실리는 글 | 세션마다 들어가는 skill 목록·hook 글·규칙 파일의 크기와 응답마다 다시 읽힌 양(글자 ÷ 2.5로 추정) | 기록의 `skill_listing`·`hook_additional_context`·`instructions` |
| 쓰지 않는 기능 | 플러그인·skill·에이전트별 사용 횟수 | `Skill`·`Agent` 호출, 슬래시 명령 |
| hook | 실행할 스크립트가 실제로 있나(실행 기록은 출력이 있는 hook만 남아 "안 쓰는 hook"은 판정하지 않음), 차단 횟수 | settings.json·hooks.json, 오류로 끝난 도구 결과 |
| 겹치는 규칙 | 세션마다 실리는 규칙 파일 사이의 거의 같은 줄 | 규칙 파일 원문 |
| 없는 것을 가리킴 | 규칙·문서가 가리키는 파일·npm 명령이 실제로 있나 | 파일·package.json |
| 다시 읽지 않은 문서 | 대화에서 읽힌 적 없는 문서 폴더 | `Read`·셸 읽기 명령 |

한계: 토큰은 추정, 사람이 편집기로 연 문서는 "읽음"으로 세지 못함, 기록 형식은 Claude Code 판마다 바뀔 수 있음(모양이 다른 줄·파일은 건너뛰고 "읽지 못한 것"으로 센다).

## 전체 구조의 기준 고치기
기준은 `layout_rules.json`에 한 줄씩 있습니다. 찾는 법(`find`)은 `layout.py`의 `FIND`에 있는 함수이고, `how`는 정규식·알고리즘·AI 중 무엇으로 찾는지, `sure`는 확신도(확실·권장·참고), `source`는 출처와 확인한 날입니다. `group`은 무슨 일이 생기는지의 묶음이고, 파일 앞쪽 `groups`의 차례가 고칠 차례입니다. `check`는 고친 뒤 볼 것입니다. `proof`는 짚은 파일이 그대로여도 고쳐졌다고 볼 수 있는 기준에만 적습니다. `exists`는 가리키던 파일이나 명령이 생기면, `new`는 새 지침·skill·agent가 생기면입니다.
1. 틀린 결과를 알게 되면 지어낸 예로 바꿔 `tests/layout_cases.json`에 더합니다. 실제 이름과 글은 넣지 않습니다.
2. 기준이나 찾는 법을 고치고 `python3 tests/run_layout.py`를 돌립니다. 다른 예를 새로 틀리면 실패합니다. 아직 가리지 못하는 예는 `"miss": true`로 적어 둡니다.
되풀이를 찾는 두 기준(`repeat-steps`, `repeat-role`)은 조건도 기준표에 있습니다. `least` 명령 가지 수, `own` 그중 git이 아닌 것, `times` 횟수, `days` 날 수, `span` 보는 기간, `alike` 시킨 글이 겹치는 몫입니다. 시험 자료에는 `works`로 일감을 적습니다.

문서와 실제를 견주는 기준은 찾는 법이 `relations.py`에 있습니다. 양쪽을 모두 확인할 수 있는 것만 더합니다. 낱말로 글의 뜻을 맞히는 기준은 처음 보는 글에서 절반 넘게 틀려 넣지 않았습니다. 다른 프로젝트의 코드에서 꺼낸 식은 시간을 재며 돌립니다. 시험 자료의 `commit`은 `shop`에 남길 커밋, `side`는 그 저장소의 다른 작업 폴더에 둘 파일입니다.
뜻으로 찾는 두 기준(`same-meaning`, `rules-clash`)은 `how`가 `ai`입니다. 묻는 글과 답을 거르는 조건은 `meaning.py`에 있습니다. 시험 자료에는 `answer`로 가짜 답을 적고, 줄 번호 대신 그 줄의 앞부분을 씁니다. 묻는 글을 바꾸면 진짜 답이 나아졌는지는 사람 허락을 받고 따로 돌려 봅니다.
3. 기준을 바꾸면 `version`을 올립니다. 의견에 이 번호가 함께 옵니다.

## 시험
| 명령 | 무엇을 |
|---|---|
| `python3 tests/run_all.py [이름]` | 저장소 상태와 창 없는 시험 전부(약 2분). 작업을 시작할 때와 끝낼 때 돌려 "정상"인지 본다 |
| `python3 tests/run_docs.py` | 문서 관리(`docs.py`) — 이력·겹친 규칙·긴 문서 찾기, 정리한 뒤 줄마다 견주기, 저장 위치 확인 |
| `python3 tests/run_layout.py` | 전체 구조(`layout.py`) — 기준마다 맞힘·헛짚음·놓침, 지금 구조와 권하는 구조, 되풀이한 절차와 역할, 규칙 뜻 분석(동의한 것만 보내기, 답 거르기. 가짜 claude), 문서를 읽는 프로그램, 문서와 실제 견주기, 정한 것 저장, 고칠 차례와 고쳐졌는지 다시 보기. `--sources`는 출처를 확인한 지 90일이 넘은 기준을 알림 |
| `python3 tests/run_golden.py` | 정답 시험 — 가짜 PC(`tests/build_fixture.py`)에 문제를 심어 잡는지, 반복 실행이 같은지, 항목 번호(`tests/expected_ids.txt`), AI 보고서, 이상한 입력 |
| `python3 tests/e2e_install.py` | 명령줄 판: 만들기 → 설치 → 실행 → 고치기 → 다시 검사 → Mac 기본 파이썬 |
| `python3 tests/run_ui.py` | 화면 시험(1초쯤) — 앱 화면을 헤드리스 Chrome에서 가짜 응답으로 눌러 봄(단추 잠금·계획·공유 시트). 앱 창·클립보드를 쓰지 않음 |
| `python3 tests/run_worklog.py` | 한 일(`worklog.py`) — 진짜 git 저장소를 임시로 만들어 끝낸 일·내 것만·주의 경계·저장소 찾기·커밋 없는 작업 |
| `python3 tests/run_gains.py` | 시간 분석(`gains.py`) — 막힘·훅·답 다시 쓰기·명령에 막힌 말의 초를 손으로 셈한 값과 견줌, 겹침·자리 비움·복사본, 바꾼 날 앞뒤, 고치거나 뺀 훅 알아보기, 처음부터의 추이, 실린 목록에서 플러그인의 몫 |
| `python3 tests/run_keep.py` | 지킴 현황(`keep.py`)과 막는 장치(`guard.py`) — 규칙마다 지킴·어김을 손으로 셈한 값과 견줌, 세기와 막기가 같은 판정인지, 넣은 날 앞뒤, 겹침·부딪힘, 장치가 고장 나도 막지 않기 |
| `python3 tests/run_accuracy.py` | 조치 필요의 정확도 — 없을 수 있는 파일, skill 설명, 지난 결정, 동기화 부작용, 도구가 만든 파일, 버전이 다른 비교, 숨김이 풀리는 기준 |
| `python3 tests/run_repeats.py` | 규칙 관리(`repeats.py`) — 사람이 친 말만 모으기·가리기·동의한 것만 보내기·규칙 줄 고르기와 비슷한 규칙 찾기·규칙을 넣은 뒤 다시 세기(가짜 claude) |
| `node tests/verdict_test.cjs` | 결론·전후 비교 시험(1초) — 홈·점검·지난 검사·진단서가 함께 쓰는 `app/renderer/verdict.js` |
| `node tests/since_test.cjs` | 마지막 검사 뒤 바뀐 것(`app/since.js`) — 켠·끈 플러그인, 규칙·훅의 바뀜, 저절로 바뀌는 설정은 빼기(1초) |
| `node tests/claudelink_test.cjs` | Claude Code를 여는 주소(`app/claudelink.js`) — 보인 글 그대로, 점검 대상 안의 폴더만, 너무 긴 글·제어 글자 거절(1초) |
| `node tests/tidy_test.cjs` | 앱이 쌓아 둔 것 정리(`app/tidy.js`) — 최근 셋과 건수는 남기고, 링크 밖은 건드리지 않음(1초) |
| `node tests/week_test.cjs` | 주간 보고 글(`app/renderer/week.js`) — 일마다 넣고 빼기, 고친 줄은 그대로(1초) |
| `python3 tests/app_e2e.py [--packaged]` | 앱을 숨긴 창으로 띄워 사람이 누르는 순서대로(검사·결과·AI 보고서·보안·오류·업데이트 확인·의견 보내기) |
| `node tests/feedback_test.cjs` | 의견(`app/feedback.js`)과 받는 창구(`relay/worker.js`) — 스스로 찾는 어긋남, 담는 근거와 가리기, 거절하는 것, 하루 한도(1초) |
| `python3 tests/check_public.py` | 공개 전 개인정보(개인 경로·메일·`~/.config/agent-doctor/private-words.txt`의 낱말) |
| `python3 tests/check_docs.py` | README·사용 안내의 순서와 필요한 사실·옛 문구 없음·링크·버전마다 한 줄 요약 |
| `python3 tests/install_app_test.py` | 사용자 설치 명령(`install-app.sh`): 가짜 Release로 설치·업데이트·지문 불일치·Intel·낮은 macOS·설치 파일 없음·연결 안 됨·권한 없는 계정 |
| `python3 tests/release_test.py` | 내보내기 스크립트의 확인 단계(저장소 복제본에서) |

바꾼 뒤에는 고친 줄을 일부러 되돌려 시험이 실패하는지 본다.

자동 시험: PR·main에 올릴 때마다 GitHub Actions(`.github/workflows/test.yml`)가 깨끗한 Mac에서 개인정보·문서·정답(파이썬 3.9와 최신)·설치판·설치 명령·내보내기 시험을 돌린다. 앱 화면 시험은 화면·클립보드가 필요해 개발 PC에서 돌린다(시험이 끝나면 클립보드를 되돌린다).

## 내보내기
`bash tools/release.sh --notes <바뀐 것.md>` — `CHANGELOG.md`의 그 버전 한 줄(Release 제목이 됨)·바뀐 것 메모·커밋 안 한 고침·버전 세 곳(엔진 `VERSION`·`app/package.json`·잠금 파일)·같은 태그를 확인하고, 전체 시험 → 설치 파일(`agent-doctor-버전-arm64.dmg`) → GitHub Release. main 브랜치에서, GitHub와 같은 상태일 때만. 먼저 `--dry-run`. 시험판 표시는 하지 않는다(앱의 업데이트 확인이 최신 판을 못 찾음).

## 문제를 받았을 때
같은 상황을 가짜 PC 사례로 시험에 먼저 넣어 실패를 보고 → 고치고 → 전체 시험 → 새 판으로 내보내고 → 이슈·의견 저장소에 "몇 판에서 고침"을 답한다.
