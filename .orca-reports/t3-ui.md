# Task 3 — Streamlit UI

## 변경 요약

- `app.py`를 길잡이 전체 여정의 Streamlit 진입점으로 교체하고 `views/journey.py`에 시작, 질문 승인, 진행, 계획 검토, 과제, 컨디션, 주간 조정, 결산, 비교 화면을 구현했다.
- `giljabi/ui.py`에 여정 목록·생성, 동기 테스트/백그라운드 단계 실행, 매니페스트 표, 검증 건수, 제출 파일 저장을 위한 화면 보조 함수를 추가했다.
- `tests/test_app.py`에 AppTest 기반 mock 여정 전체 흐름과 건너뛴 테스트 표시 검사를 추가했다.
- `README.md`에 저장소 루트 실행 명령, 엔진 및 개인정보, AI 생성 테스트의 로컬 실행, 화면 흐름과 비교 모드를 설명했다.
- `docs/SPEC.md`와 기존 파이프라인 단계 로직은 수정하지 않았다.

## 화면 목록

1. 첫 화면: 개인정보와 AI 생성 테스트 실행 안내, 웹 챗봇 비교표, mock 기본 엔진, 여정 목록 및 새 여정의 목표·첫 질문 5개.
2. 질문 승인: 익명 질문 체크·수정·삭제, 보내지 않는 정보.
3. 진행: `status.json`의 단계·상태·메시지·오류, 수동/3초 자동 새로고침. 연구가 끝나면 계획 단계 시작.
4. 계획: v1 항목별 검토자 빨간펜, 근거 번호와 해당 사이클 보고서 스냅샷 원문, v2 반영 내역, 검증으로 버린 항목 수, 그대로/직접 수정 확정.
5. 에이전트 권한표: 실제 실행 매니페스트의 파일·도구·웹 여부.
6. 주간 과제: count/test/upload/text 입력과 사실 기반 판정, 코드 연습/테스트 파일 열람·다운로드, pytest 로그, 전체 skip 구분, 검증 강등 사유.
7. 매일 컨디션: 이모지와 선택 메모. 1주 결과·다음 주 조정, 2주 결산·걸어온 길의 마커와 누적 지표.
8. 사이드바 테스트 모드: 가짜 2주 결과로 즉시 조정·결산. 비교 모드: 같은 입력의 단일 에이전트 계획과 길잡이 v2 및 수동 비교 체크란.

## 검증

- `python -m pytest -q tests/test_app.py`: **2 passed**. 새 여정 → 질문 승인 → v1 빨간펜 및 사이클 스냅샷 → 비교 모드 → 계획 확정 → test 정답 통과 → 테스트 모드 결산 → 걸어온 길 → 새 AppTest 세션으로 복구를 확인했다.
- `python -m pytest -q`: **42 passed in 77.33s**.
- `streamlit run app.py --server.headless true --server.port 8765`: 로컬 URL과 네트워크 URL 출력 후 수동 종료. 기동 오류 없음.
- `git diff --check`: 공백 오류 없음 (Windows 줄바꿈 경고만 표시).

## 확인 못 한 것

- 실제 로그인된 Claude Code CLI로 수 분간 실행하는 여정은 확인하지 않았다. mock 전체 흐름과 기존 파이프라인 테스트로 검증했다.
- 실제 브라우저에서의 시각적 배치는 확인하지 않았다. Streamlit AppTest와 headless 기동으로 기능·렌더링 오류를 확인했다.

## 리뷰 반영 (R3)

- **B1:** `python -m giljabi.jobs` 진입점이 정식 `giljabi.jobs` 모듈의 레지스트리로 단계를 실행하도록 수정했다. 실제 `start_job("footprint")` 자식 프로세스에서 `done`과 보고서 파일 생성을 확인하는 회귀 테스트 및 동기 환경변수 없는 AppTest를 추가했다.
- **S1:** `running` 작업의 PID가 죽었으면 화면에서 중단 오류로 표시하고 단계 재시도 버튼을 제공한다.
- **S2:** 과제·걸어온 길을 포함한 모든 화면 상단에 마지막 단계 오류와 재시도를 표시한다. 결산 뒤 `next_plan.json`이 없으면 필요한 선행 파일에 따라 `next_plan` 또는 `wrapup`을 다시 실행할 수 있다.
- **S3:** 테스트 모드는 원본을 복사한 별도 **연습용 여정**을 만들고 `demo` 단계를 실제 백그라운드 프로세스로 시작한다. 원본 제출 결과 보존을 AppTest로 확인했다.
- **S4:** 첫 화면·계획 확정 직전·README에 과제 생성 시 AI 생성 테스트와 참고 정답이 열람 전에 로컬에서 실행된다는 사실과 실행 제한을 명시했다.
- **S5:** 모델의 과제 ID는 저장 전에 안전한 형식으로 정규화하고 중복 ID를 교체한다. 제출 경로에서도 ID 형식과 여정 폴더 포함 여부를 검사한다.
- **S6:** `.streamlit/config.toml`의 기본 주소를 `localhost`로 제한하고 README 실행 명령에도 `--server.address localhost`를 넣었다.
- **S7:** 결산 후 **다음 2주 시작**에서 2주기 발자국보고서 → 질문 승인 → 새 조사 스냅샷 → 계획 v1 → 두 독립 검토자의 빨간펜 → v2 → 사람의 계획 확정으로 이어진다. 결산 초안이 참조한 기존 `research_c2.json`은 보존하고 새 승인 조사는 `research_c2_approved.json`으로 분리했다.

### 재검증

- `python -m pytest -q tests/test_app.py tests/test_background.py`: **7 passed**. 백그라운드 실제 프로세스, 오류 재시도 표시, 연습용 여정 원본 보존, 두 번째 사이클 진입 및 v2 확정을 포함한다.
- `python -m pytest -q`: **47 passed in 79.46s**.
- `streamlit run app.py --server.headless true --server.address localhost --server.port 8766`: **URL `http://localhost:8766`만 출력**, 기동 오류 없음.
- `python -m py_compile app.py views/journey.py giljabi/ui.py giljabi/jobs.py giljabi/cycle2.py giljabi/pipeline.py`: 통과.

### 남은 확인

- 실제 Claude Code 엔진과 사용자 브라우저의 시각적 배치는 확인하지 않았다.
