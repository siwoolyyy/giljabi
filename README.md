# 🧭 길잡이

해보고 싶은 일을 2주 계획으로 바꾸고, 실제 과제 결과로 다음 계획을 고쳐 주는 학습·실행 도우미입니다.
내 컴퓨터에서 도는 Streamlit 앱이며, 기록은 내 컴퓨터의 `data/` 폴더에만 저장됩니다.

- **정보가 분리된 에이전트**: 내 기록을 보는 AI는 웹에 못 나가고, 웹을 검색하는 AI는 내 기록을 못 봅니다.
- **독립 빨간펜 검토**: 서로 다른 정보만 가진 두 검토자가 계획을 따로 검토합니다.
- **사실 기반 확인**: 과제 완료는 AI가 아니라 실제 제출물로 판정합니다 (개수·파일·정리글, 코드 과제는 자동 채점).

## 설치와 실행

Python 3.10 이상이 필요합니다. 저장소를 받은 폴더에서 실행하세요.

**Windows (PowerShell)**

```powershell
git clone https://github.com/siwoolyyy/giljabi.git
cd giljabi
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py --server.address localhost
```

**Mac (터미널)**

```bash
git clone https://github.com/siwoolyyy/giljabi.git
cd giljabi
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py --server.address localhost
```

브라우저에서 `http://localhost:8501`이 열립니다. 종료는 터미널에서 `Ctrl + C`입니다.

## 엔진 고르기

새 여정을 만들 때 엔진을 고릅니다.

| 엔진 | 필요한 것 | 설명 |
|---|---|---|
| `mock` | 없음 | 예시 응답으로 전체 흐름을 무료로 체험 |
| `claude-code` | [Claude Code](https://docs.anthropic.com/en/docs/claude-code) 설치·로그인 | 모든 에이전트가 Claude |
| `claude-code+codex` | Claude Code + [Codex CLI](https://github.com/openai/codex) 설치·로그인 | 길잡이·과제 출제자는 Codex, 나머지는 Claude |

정보 분리가 필요한 에이전트(발자국 읽는 이, 웹 조사자, 두 검토자)는 항상 Claude Code를 씁니다.

## 사용 흐름

1. 목표와 처음 질문 5개 입력 (건너뛰기 가능)
2. 웹에 보낼 익명 질문 승인
3. 조사 → 계획 v1 → 빨간펜 → 계획 v2 확인 후 확정
4. 이번 주 과제 제출 (코드 과제는 채점 실행), 매일 컨디션 체크
5. 주간 결과로 다음 주 과제 조정 → 2주 결산 → 다음 2주 시작

2주를 기다리지 않으려면 사이드바의 **테스트 모드**로 가짜 결과를 채워 결산까지 바로 볼 수 있습니다.
**비교 모드**에서는 단일 에이전트가 혼자 짠 계획과 길잡이 계획을 나란히 비교합니다.

## 개인정보와 주의사항

- `claude-code`를 쓰면 입력한 기록이 Anthropic으로, Codex를 맡긴 에이전트의 입력은 OpenAI로 전송됩니다.
- 웹 검색에는 내가 승인한 익명 질문만 나갑니다.
- 각 에이전트가 실제로 받은 파일과 도구는 화면의 **에이전트 권한표**에서 확인할 수 있습니다.
- 코드 과제의 AI 생성 테스트는 내 컴퓨터에서 실행됩니다 (최소 환경변수, 60초 제한, 운영체제 수준 격리는 없음).

## 더 보기

- 테스트: `python -m pytest -q`
- 데이터 위치 변경: 실행 전 환경변수 `GILJABI_DATA`를 설정
- 시연 서버 띄우기 (EC2 + CloudFront, 비밀번호 화면): [배포 안내](docs/DEPLOY.md)
- 상세 설계: [제품 명세](docs/SPEC.md)
