# T1 기반 계층 구현 보고

## 변경 요약

- `giljabi/engine.py`: 참고 `mafia/game/llm.py`의 mock/Claude Code 호출과 fallback 구조를 길잡이용으로 이식했다. 호출마다 도구 목록과 `--restricted` 여부를 지정하고, web 호출의 stream-json에서 WebFetch URL·WebSearch 쿼리 및 최종 `structured_output`을 추출한다. `AgentResult`에 출력, 실제 도구 사용 기록, 오류를 함께 반환한다.
- `giljabi/isolation.py`: 실행마다 시각과 UUID를 포함한 새 `data/<journey>/runs/<stamp>/<agent>/` 폴더를 만들고 허용한 여정 파일만 복사한다. `받은파일.json`에 에이전트, 복사 파일, 도구, 웹 여부, 엔진을 기록한다.
- `giljabi/store.py`: `GILJABI_DATA`를 지원하는 여정별 JSON/Markdown 저장·불러오기를 구현했다. JSON 저장은 임시 파일 교체 방식이다.
- `giljabi/jobs.py`: 등록된 단계를 `python -m giljabi.jobs run <journey> <stage>` 별도 프로세스에서 실행하고 `status.json`을 갱신한다. 여정별 실행 잠금으로 중복 시작을 막으며 테스트용 `mock` 단계를 포함한다. 다음 작업에서 `giljabi.stages` 모듈의 등록 데코레이터를 이용할 수 있다.
- `giljabi/schemas.py`: 아래 데이터 계약과 중첩 데이터의 `to_dict`/`from_dict`, 각 dataclass의 JSON Schema 생성기를 제공한다.
- `scripts/smoke_claude_tools.py`: 실제 Claude Code의 웹 도구 사용 및 격리 폴더 밖 파일 읽기 거부를 수동 확인하는 스크립트다. 자동 테스트에는 포함하지 않았다.
- `app.py`, `requirements.txt`, `.env.example`, `README.md`, `.gitignore`: 최소 엔진 선택 화면, 설치·실행 방법, 기본 mock 설정, 개인정보 안내 및 로컬 데이터 Git 제외를 추가했다.
- `tests/test_foundation.py`: 격리 매니페스트, Claude CLI 인자 및 fallback, stream-json 파싱, 별도 프로세스와 중복 실행, 데이터 계약 왕복 검증을 추가했다.

## 데이터 계약

`Journey`는 목표와 처음 질문 답, `ConditionCheck`는 날짜별 컨디션을 보관한다. `FootprintReport`는 번호·내용·근거 날짜를 가진 항목과 익명 질문 초안을, `ResearchReport`는 번호·URL·유형·작성시기·인용문이 있는 항목과 실패 사례·표본 수를 가진다. `Plan`은 버전·목표·주차별 근거 번호 항목, `RedPen`은 검토자·대상·지적·근거 번호다. `Task`, `TaskResult`, `WeekSummary`, `PathEntry`는 과제 완료 기준, 관측 결과, 주간 집계, 2주 길 표시를 담는다.

## 검증

```text
python -m pytest -q
..............                                                           [100%]
14 passed in 1.08s
```

`python -c "import giljabi.engine, giljabi.isolation, giljabi.store, giljabi.jobs, giljabi.schemas"`도 성공했다. 테스트는 mock과 가짜 subprocess만 사용했으며 네트워크 및 Claude CLI를 호출하지 않았다.

## 확인하지 못한 사항

실제 로그인된 Claude Code CLI에서 `--restricted`와 도구 허용 목록이 기대대로 적용되는지, WebSearch/WebFetch 출력 이벤트가 현재 파서와 일치하는지는 실행하지 않았다. 수동 스크립트 `python -m scripts.smoke_claude_tools`로 확인할 수 있다. 에이전트별 프롬프트·파이프라인 단계, 본격 Streamlit 화면은 후속 작업 범위다.

## 리뷰 반영

- **B1:** Windows npm `claude.CMD`를 직접 실행하지 않고 같은 npm 설치의 `bin/claude.exe`를 찾아 사용한다. 네이티브 실행 파일이 없으면 명확한 오류를 낸다. 시스템 프롬프트는 stdin으로 전달하고, JSON 스키마는 네이티브 실행 파일의 `--json-schema` 인자로 전달한다. 응답은 CLI의 `structured_output`에서 읽는다. 수동 smoke 스크립트는 실제 호출 argv와 `--restricted`/`--tools` 보존 여부를 출력한다.
- **B2:** 계획·빨간펜 근거를 `F3`/`R2` 형식의 `evidence_refs`로 구분하고 형식 검증 및 JSON Schema 패턴을 추가했다.
- **S1:** 부모가 자식 pid를 상태에 기록하고 자식은 기록을 기다린 후 실행한다. 자식 초기화까지 try/finally로 감싸 오류 상태와 잠금 해제를 보장하며 `job.log`에 stderr를 남긴다. 오래된 pid 없는 잠금은 회수한다.
- **S2:** 기본 `data/`는 패키지 루트 기준 절대경로이며, 부모가 해석한 경로를 자식의 `GILJABI_DATA`에 전달한다.
- **S3:** Windows 작업 프로세스에 새 프로세스 그룹과 분리 플래그를, POSIX에는 새 세션을 지정한다.
- **S4:** 받은 파일 매니페스트를 에이전트 작업 폴더 밖 `runs/<stamp>/<agent>.manifest.json`에 저장하고 제한 여부·시작 시각을 추가했다.
- **S5:** WebFetch `tool_use_id`에 대응하는 오류 없는 `tool_result`가 있을 때만 URL을 실제 열람 목록에 넣는다.
- **S6:** `PlanItem.id`, `RedPen.id`/`target_item_id`/검토자 타입, `Task.id`/`week`/`test_file`, `RedPenReport`, `TaskSheet`, 질문 목록과 제외 정보 목록을 계약에 추가했다. 빨간펜은 최대 3개로 제한한다.
- **NIT 및 테스트 공백:** 정수 Literal JSON 타입, `-`로 시작하는 여정 ID, Windows 예약 에이전트 이름, 오래된 잠금 회수 때의 `FileNotFoundError`, 실제 stream-json 결과 형태를 정리했다. CLI shim·개행·따옴표 인자, 실패한 WebFetch, 프로세스 실패, 경로 일치, 오류 fallback 등 회귀 테스트를 추가했다.

검증: `python -m pytest -q` → **23 passed in 2.37s** (첫 리뷰 반영 시점). 실제 Claude Code 모델 호출과 Windows 콘솔 종료 후 백그라운드 작업 생존은 이번 자동 테스트에서 실행하지 않았다.

## 재리뷰 반영

- **N1:** 네이티브 `claude.exe` 호출 argv에 `--json-schema`와 정확한 스키마 JSON을 복원했다. 개행·따옴표가 있는 시스템 프롬프트와 사용자 요청은 stdin에만 보낸다. 결과는 `structured_output`이 없으면 fallback으로 처리한다.
- **N2:** Windows에서 Claude Code 자식 호출에 `CREATE_NO_WINDOW`를 준다. 작업 실행기의 분리 플래그는 유지한다.
- **N3:** 현실 검토자는 `P1` 형식, 경험 검토자는 `E1` 형식의 `RedPen.id`를 쓴다. 계획의 `applied_red_pens`는 해당 문자열 ID를 참조한다. 검토자와 접두사 일치 및 보고서 내 중복을 검사한다.
- **N4:** `status.json` 및 여정 JSON 파일 교체에서 `PermissionError`가 나면 짧은 간격으로 최대 5회 재시도한다.

검증: `python -m pytest -q` → **25 passed in 2.78s**. 실제 Claude 모델 호출과 Windows 화면 표시 여부는 자동 테스트에서 확인하지 않았다.
