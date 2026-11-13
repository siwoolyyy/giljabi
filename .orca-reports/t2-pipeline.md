# T2: 길잡이 에이전트 파이프라인

## 변경 요약

- `giljabi/pipeline.py`: jobs에 `footprint`, `research`, `plan`, `tasks`, `weekly`, `wrapup`, `next_plan`, `baseline` 등록. 각 호출은 새 격리 폴더를 만들고 매니페스트를 기록한다.
- `giljabi/prompts.py`: 발자국 읽는 이, 앞서 다녀온 이, 길잡이 1·2차, 현실/경험 검토자, 과제 출제자, 비교 기준선 프롬프트.
- `giljabi/mock_data.py`: SPEC의 PyTorch 시나리오(빨간펜 총 4개, v2 반영, 1주차 연습/테스트 3쌍). URL은 mock 예시이며 실제 웹 검증을 주장하지 않는다.
- `giljabi/grading.py`: 제출 파일에 대해 별도 pytest 프로세스를 60초 제한으로 실행, 통과/전체 수와 로그 저장. count/upload/text는 입력 사실만 비교한다.
- `giljabi/jobs.py`: 파이프라인 단계 로드.
- `tests/test_pipeline.py`: 전체 흐름, 매니페스트, 코드 검증, 실제 pytest 채점, 주간 계산 검증.

## 단계별 입출력

| 단계 | 입력 | 저장 출력 |
|---|---|---|
| footprint | `record.json` 및 존재하는 컨디션·과제 결과·선택 일기·결산 기록 | `footprint.json` (익명 질문 초안 포함) |
| research | 사람이 만든 `approved_questions.json` 목록을 프롬프트로만 전달 | `research.json`, `validation/research.json` |
| plan | `footprint.json`, `research.json` → 계획 v1; 현실 검토자는 footprint+v1, 경험 검토자는 research+v1; v2는 v1+두 빨간펜 | `plan_v1.json`, 두 `red_pen_*.json`, `plan_v2.json`, 검증 로그 |
| tasks | 사람이 확정한 `confirmed_plan.json` | `tasks_week1.json`, `exercises/week1/exercise_XX.py`, `exercises/week1/test_exercise_XX.py` |
| weekly | `tasks_week1.json`, `results_week1.json`, `conditions.json` | `week1_facts.json`, `week1_summary.json`, 조정된 `tasks_week2.json` |
| wrapup | 1주차 요약, 2주차 과제/결과, 확정 계획 | `path_entry.json`, `path_history.json`, 사실 집계 `next_two_weeks.json`; `footprint_c2.json` 생성 및 `research_c2.json` 스냅샷 보관 |
| next_plan | 2주기 발자국·조사 스냅샷, 확정 계획, 결산 사실 | 길잡이 에이전트가 작성한 3·4주 `next_plan.json` 초안 |
| baseline | 처음 기록, 발자국보고서, 조사보고서 | 단일 에이전트의 최초 계획·자체 검토·수정 계획을 묶은 `baseline.json` |

모든 에이전트 실행의 입력 파일/도구 권한은 `runs/<시각>/<에이전트>.manifest.json`에 남는다. 조사자는 빈 파일 목록, `WebSearch,WebFetch,Write`만 받는다. 나머지는 `Read,Write`이며 모두 restricted이다. `audit/`에는 웹 URL/검색어 및 엔진 오류를 기록한다. 엔진 오류는 mock 결과를 실제 응답처럼 저장하지 않고 실패로 처리한다.

## 코드 검증과 채점

- 실제 WebFetch 성공 URL 목록 밖의 조사 항목과 인용문이 빈 항목을 제거한다. 실패 사례는 살아남은 R 번호를 인용해야 하며 없으면 `못 찾음`으로 저장한다. 제거 사유와 개수는 `validation/*.json`에 남는다.
- 계획 항목의 F/R 번호가 해당 보고서에 없으면 제거한다. 검토자별 첫 3개까지만 허용하고, 잘못된 F/R 번호·대상·검토자·중복 번호를 제거한다. v2의 존재하지 않는 빨간펜 적용 번호도 제거한다.
- `grade_and_record`는 실제 채점 후 `results_weekN.json`에 결과를 저장한다. weekly는 미완료·미제출 과제, 실제 실패 테스트, 한국어 요일별 미완료·나쁜 컨디션을 코드로 계산한다.
- `fill_demo_results`와 `run_demo_weeks`는 테스트 모드용 가짜 기록을 채워 대기 없이 weekly/wrapup을 실행한다.

## 검증

`python -m pytest -q` → **40 passed in 65.95s**. Mock 전체 흐름에서 모든 파일이 생성되고, 첫 주 과제 3개와 빨간펜 4개를 확인했다. 정답 제출은 실제 pytest `1/1` 통과, 빈칸은 `0/1` 실패했다. 연 적 없는 URL, 근거가 없는 빨간펜, 네 번째 빨간펜 제거와 매니페스트의 입력 분리를 확인했다.

## 확인 못 한 것

- 실제 Claude Code를 호출하는 라이브 통합 흐름과 실제 웹 페이지 내용은 이번 mock 테스트에서 실행하지 않았다.
- `next_plan.json`은 결산 후 길잡이 에이전트의 초안이며, 새 웹 질문 승인과 빨간펜 검토를 거친 다음 주기 계획 확정은 별도 단계로 남는다.

## 리뷰 반영

| 항목 | 반영 내용 | 회귀 확인 |
|---|---|---|
| B1 | 결산에서 MNIST 고정 문구·임의 근거 복사를 제거했다. 결산 사실을 발자국 입력에 합친 뒤 `guide_next`가 초안을 내고, 실제 F/R 번호가 없는 항목을 제거한다. PyTorch 문구는 mock 응답에만 있다. | 기타 목표의 가짜 에이전트 응답을 그대로 저장하고 R99 항목 삭제 확인; 결산 뒤 F3 결과 근거·guide_next 매니페스트 확인 |
| B2 | 모든 파일 읽기 에이전트 요청에 파일 이름과 의미를 명시한다. 결과는 `structured_output`으로만 받으며 작업 폴더에 결과를 쓰라는 지시를 제거했다. SPEC의 도구 표를 유지하려고 Write 권한은 그대로 둔다. | 가짜 LLM으로 각 요청의 파일 이름·설명 검사; 조사자는 승인 질문만 받음 확인 |
| B3 | 출제 즉시 빈칸 실패·참고 정답 통과를 실제 pytest로 검증한다. 한 번 재출제하고 실패하면 test를 text로 강등, 이유와 시도를 `validation/tasks_weekN.json`에 저장한다. 정답은 `private/solutions/weekN/`에 보관하고 공개 실행 출력에서는 제거한다. | 항상 통과하는 가짜 테스트와 정답에서도 실패하는 테스트 모두 재출제 후 강등 확인 |
| S1 | pytest 자식 프로세스 환경을 PATH, SYSTEMROOT, WINDIR, TEMP, TMP 등 최소값으로 만들고 플러그인 자동 로드·cacheprovider를 끄며 rootdir/confcutdir를 임시 폴더로 제한했다. | 테스트에서 부모의 `SECRET_CANARY` 비노출 확인 |
| S2 | 연습·테스트 파일을 `exercises/weekN/`에 저장하고 채점도 같은 주차 폴더를 사용한다. | 2주차에 동일 파일명을 써도 1주차 테스트가 보존됨 확인 |
| S3 | 2주차 출제자에게 `tasks_week1.json`, `results_week1.json`, `week1_facts.json`을 모두 준다. 미제출과 실패 테스트를 나누고, 컨디션 및 미완료 과제 요일을 같은 한국어 이름으로 센다. | 매니페스트/프롬프트와 요일별·미제출별 사실 계산 확인 |
| S4 | 발자국 읽는 이는 존재하는 컨디션, 결과, 사실 집계, 길 이력, 선택 일기를 추가로 받는다. | 결산 후 두 번째 발자국 매니페스트에 해당 파일이 들어 있는지 확인 |
| S5 | 실패 사례 계약에 내용과 R 근거 번호를 넣고, 살아남은 조사 항목을 참조하지 않으면 버린다. | R2가 삭제된 보고서에서 R2 실패 사례 삭제, 전부 삭제되면 `못 찾음` 확인 |
| S6 | 로그 문자열 대신 pytest `--junitxml`의 testcase 결과로 통과/전체 수를 계산한다. | 테스트 출력의 `99 passed` 문자열이 통과 수를 부풀리지 않음 확인 |

코드 실행은 최소 환경과 격리된 임시 cwd에서 수행하지만 운영체제 수준 파일 접근 차단은 제공하지 않는다. 생성 테스트의 사용자 검토 UI와 샌드박스 안내는 이 작업의 `app.py`/README 범위 밖이므로 후속 화면 작업에서 연결해야 한다. 실제 Claude Code CLI와 웹 통합 호출은 여전히 확인하지 않았다.

## R1·R2

- **R1 — 사이클별 근거 고정:** 첫 사이클 보고서를 `footprint_c1.json`·`research_c1.json`으로 보관하고 기존 `footprint.json`·`research.json`도 유지한다. 결산 후 발자국은 `footprint_c2.json`에만 저장한다. 새 웹 질문 승인이 없으므로 조사보고서는 1주기 내용을 `research_c2.json`으로 복사해 출처를 고정한다. `plan_v1.json`, `plan_v2.json`, 두 빨간펜, 기준선은 `source_reports`에 1주기 경로를, `next_plan.json`은 2주기 경로를 기록한다. `resolve_evidence()`는 계획/검토 문서에 기록된 보고서에서 F/R 번호를 찾는다. 계획이 참조하는 스냅샷은 단계 재실행으로 덮어쓰지 않으며, 결산 재실행 시 이미 만든 2주기 초안을 다시 생성하지 않는다. 회귀 테스트에서는 2주기 F2 내용을 의도적으로 바꾸고도 이전 계획과 빨간펜의 F2가 1주기 원래 내용으로 해석되는지 확인했다.
- **R2 — skip은 미완료:** pytest JUnit XML에서 `skipped_count`를 별도로 세어 `TaskResult`에 저장한다. 완료는 종료 코드 0, 테스트 1개 이상, 전부 통과 조건을 모두 만족해야 한다. 전부 skip인 실행은 `0/1`, 통과 1개와 skip 1개는 `1/2`로 기록되며 둘 다 미완료인 회귀 테스트를 추가했다.

최종 검증: `python -m pytest -q` → **40 passed in 65.95s**. 실제 Claude Code 경로와 신규 웹 조사로 2주기 조사보고서를 교체하는 흐름은 실행하지 않았다.
