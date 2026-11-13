# T2: 길잡이 에이전트 파이프라인

## 변경 요약

- `giljabi/pipeline.py`: jobs에 `footprint`, `research`, `plan`, `tasks`, `weekly`, `wrapup`, `baseline` 등록. 각 호출은 새 격리 폴더를 만들고 매니페스트를 기록한다.
- `giljabi/prompts.py`: 발자국 읽는 이, 앞서 다녀온 이, 길잡이 1·2차, 현실/경험 검토자, 과제 출제자, 비교 기준선 프롬프트.
- `giljabi/mock_data.py`: SPEC의 PyTorch 시나리오(빨간펜 총 4개, v2 반영, 1주차 연습/테스트 3쌍). URL은 mock 예시이며 실제 웹 검증을 주장하지 않는다.
- `giljabi/grading.py`: 제출 파일에 대해 별도 pytest 프로세스를 60초 제한으로 실행, 통과/전체 수와 로그 저장. count/upload/text는 입력 사실만 비교한다.
- `giljabi/jobs.py`: 파이프라인 단계 로드.
- `tests/test_pipeline.py`: 전체 흐름, 매니페스트, 코드 검증, 실제 pytest 채점, 주간 계산 검증.

## 단계별 입출력

| 단계 | 입력 | 저장 출력 |
|---|---|---|
| footprint | `record.json` | `footprint.json` (익명 질문 초안 포함) |
| research | 사람이 만든 `approved_questions.json` 목록을 프롬프트로만 전달 | `research.json`, `validation/research.json` |
| plan | `footprint.json`, `research.json` → 계획 v1; 현실 검토자는 footprint+v1, 경험 검토자는 research+v1; v2는 v1+두 빨간펜 | `plan_v1.json`, 두 `red_pen_*.json`, `plan_v2.json`, 검증 로그 |
| tasks | 사람이 확정한 `confirmed_plan.json` | `tasks_week1.json`, `exercises/exercise_XX.py`, `exercises/test_exercise_XX.py` |
| weekly | `tasks_week1.json`, `results_week1.json`, `conditions.json` | `week1_facts.json`, `week1_summary.json`, 조정된 `tasks_week2.json` |
| wrapup | 1주차 요약, 2주차 과제/결과, 확정 계획 | `path_entry.json`, `path_history.json`, `next_two_weeks.json`, 3·4주 `next_plan.json` 초안 |
| baseline | 처음 기록, 발자국보고서, 조사보고서 | 단일 에이전트의 최초 계획·자체 검토·수정 계획을 묶은 `baseline.json` |

모든 에이전트 실행의 입력 파일/도구 권한은 `runs/<시각>/<에이전트>.manifest.json`에 남는다. 조사자는 빈 파일 목록, `WebSearch,WebFetch,Write`만 받는다. 나머지는 `Read,Write`이며 모두 restricted이다. `audit/`에는 웹 URL/검색어 및 엔진 오류를 기록한다. 엔진 오류는 mock 결과를 실제 응답처럼 저장하지 않고 실패로 처리한다.

## 코드 검증과 채점

- 실제 WebFetch 성공 URL 목록 밖의 조사 항목과 인용문이 빈 항목을 제거한다. 실패 사례가 비면 `못 찾음`으로 저장한다. 제거 사유와 개수는 `validation/*.json`에 남는다.
- 계획 항목의 F/R 번호가 해당 보고서에 없으면 제거한다. 검토자별 첫 3개까지만 허용하고, 잘못된 F/R 번호·대상·검토자·중복 번호를 제거한다. v2의 존재하지 않는 빨간펜 적용 번호도 제거한다.
- `grade_and_record`는 실제 채점 후 `results_weekN.json`에 결과를 저장한다. weekly는 미완료 과제, 실패 테스트, 나쁜 컨디션이 2회 이상 나온 요일을 코드로 계산한다.
- `fill_demo_results`와 `run_demo_weeks`는 테스트 모드용 가짜 기록을 채워 대기 없이 weekly/wrapup을 실행한다.

## 검증

`python -m pytest -q` → **31 passed in 7.85s**. Mock 전체 흐름에서 모든 파일이 생성되고, 첫 주 과제 3개와 빨간펜 4개를 확인했다. 정답 제출은 실제 pytest `1/1` 통과, 빈칸은 `0/1` 실패했다. 연 적 없는 URL, 근거가 없는 빨간펜, 네 번째 빨간펜 제거와 매니페스트의 입력 분리를 확인했다.

## 확인 못 한 것

- 실제 Claude Code를 호출하는 라이브 통합 흐름과 실제 웹 페이지 내용은 이번 mock 테스트에서 실행하지 않았다.
- `next_plan.json`은 검증된 완료 사실을 반영하는 코드 생성 초안이며 사람의 확정은 별도 단계로 남는다.
