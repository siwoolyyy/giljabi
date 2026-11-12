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
