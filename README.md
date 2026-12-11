# 🧭 길잡이

해보고 싶은 일을 2주 계획으로 바꾸고, 실제 과제 결과로 다음 계획을 고쳐 주는 학습·실행 도우미입니다.
앱을 실행하는 컴퓨터의 `data/` 폴더에 여정 기록과 과제 결과를 저장합니다.
코딩 학습, 영어 발표 연습처럼 시간과 목표가 다른 활동에도 같은 흐름을 사용할 수 있습니다.

- **정보가 분리된 에이전트**: 내 기록을 보는 AI는 웹에 못 나가고, 웹을 검색하는 AI는 내 기록을 못 봅니다.
- **독립 빨간펜 검토**: 서로 다른 정보만 가진 두 검토자가 계획을 따로 검토합니다.
- **사실 기반 확인**: 과제 완료는 AI가 아니라 실제 제출물로 판정합니다 (개수·파일·정리글, 코드 과제는 자동 채점).

## 구성

브라우저에서 접속하는 서비스는 Streamlit 앱 하나입니다. 에이전트 작업과 채점은 앱이 필요할 때 하위 프로세스로 실행합니다. 별도 API 서버나 데이터베이스 없이 실행할 수 있습니다.

| 구성 요소 | 역할 |
|---|---|
| [웹 앱](app.py) | 목표 입력, 익명 질문 승인, 계획 검토, 과제 제출 화면 제공 (`127.0.0.1:8501`) |
| [작업 실행](giljabi/jobs.py) · [에이전트 흐름](giljabi/pipeline.py) | 조사, 계획, 독립 검토, 과제 출제, 주간 조정을 실행하고 파일에 진행 상태 기록 |
| [엔진](giljabi/engine.py) | `mock` 예시 응답 또는 로컬 Claude Code·Codex CLI 호출 |
| [채점](giljabi/grading.py) · [저장](giljabi/store.py) | pytest 실행과 제출 기준으로 완료 판정, 여정별 JSON·Markdown 파일 저장 |

## 설치와 실행

Git과 Python 3.10 이상이 필요합니다. 처음 체험할 때는 앱의 기본 엔진인 `mock`을 사용하면 AI CLI 설치나 계정 로그인 없이 진행할 수 있습니다.

**Windows (PowerShell)**

```powershell
git clone https://github.com/siwoolyyy/giljabi.git
cd giljabi
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

**macOS (Homebrew)**

Homebrew가 설치된 터미널에서 실행하세요. Git과 Python 3.10 이상이 이미 있다면 첫 줄을 건너뛰고 `python3.11` 대신 해당 Python 명령을 사용하세요. [Homebrew Python 패키지 안내](https://formulae.brew.sh/formula/python@3.11)

```bash
brew install git python@3.11
git clone https://github.com/siwoolyyy/giljabi.git
cd giljabi
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py --server.address 127.0.0.1
```

**Linux (Ubuntu 22.04 이상 / Debian 12 이상)**

```bash
sudo apt update
sudo apt install -y git python3 python3-venv
git clone https://github.com/siwoolyyy/giljabi.git
cd giljabi
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py --server.address 127.0.0.1
```

**Linux (Amazon Linux 2023 / EC2)**

Amazon Linux 2023의 기본 `python3`는 3.9이므로 `python3.11`을 지정합니다. [AWS Python 안내](https://docs.aws.amazon.com/linux/al2023/ug/python.html)

```bash
sudo dnf install -y git python3.11 python3.11-pip
git clone https://github.com/siwoolyyy/giljabi.git
cd giljabi
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py --server.address 127.0.0.1 --server.headless true
```

앱을 실행한 컴퓨터에서 [http://127.0.0.1:8501](http://127.0.0.1:8501)을 여세요. 위 명령으로 실행한 앱은 `Ctrl+C`로 종료합니다.

EC2의 앱을 내 컴퓨터의 브라우저에서 보려면, 내 컴퓨터의 터미널에서 기존 SSH 접속 주소를 사용해 포트를 전달하세요. 명령을 실행한 터미널을 열어 둔 채 위 주소를 브라우저에서 열면 됩니다.

```bash
ssh -N -L 127.0.0.1:8501:127.0.0.1:8501 ec2-user@YOUR_EC2_HOST
```

## 엔진 고르기

새 여정을 만들 때 엔진을 고릅니다.

| 엔진 | 필요한 것 | 설명 |
|---|---|---|
| `mock` | 없음 | 예시 응답으로 전체 흐름을 무료로 체험 |
| `claude-code` | [Claude Code](https://code.claude.com/docs/en/setup) 설치·로그인 | 모든 에이전트가 Claude |
| `claude-code+codex` | Claude Code + [Codex CLI](https://learn.chatgpt.com/docs/codex/cli) 설치·로그인 | 기본값은 길잡이·과제 출제자가 Codex, 나머지가 Claude |

정보 분리가 필요한 에이전트(발자국 읽는 이, 웹 조사자, 두 검토자)는 항상 Claude Code를 씁니다.

macOS·Linux에서 실제 AI 엔진을 쓰려면 앱을 실행하는 컴퓨터의 같은 사용자 계정에 필요한 CLI를 설치하고 로그인하세요.

```bash
# Claude Code
curl -fsSL https://claude.ai/install.sh | bash

# Codex CLI (혼합 엔진을 사용하는 경우)
curl -fsSL https://chatgpt.com/codex/install.sh | sh
```

새 터미널에서 `claude auth login`과 필요한 경우 `codex login`을 실행하세요. SSH 서버에서 ChatGPT로 로그인하려면 `codex login --device-auth`를 사용할 수 있습니다. [Codex 원격 로그인 안내](https://learn.chatgpt.com/docs/auth?surface=cli#login-on-headless-devices)

## 사용 흐름

1. 목표와 처음 질문 5개 입력 (건너뛰기 가능)
2. 웹에 보낼 익명 질문 승인
3. 조사 → 계획 v1 → 빨간펜 → 계획 v2 확인 후 확정
4. 이번 주 과제 제출 (코드 과제는 채점 실행), 매일 컨디션 체크
5. 주간 결과로 다음 주 과제 조정 → 2주 결산 → 다음 2주 시작

2주를 기다리지 않으려면 1주차 과제가 생성된 뒤 사이드바의 **테스트 모드 → 연습용 여정에서 가짜 2주 결산**을 눌러 보세요.
**비교 모드**에서는 단일 에이전트가 혼자 짠 계획과 길잡이 계획을 나란히 비교합니다.

## 개인정보와 주의사항

- `claude-code`를 쓰면 입력한 기록이 Anthropic으로, Codex를 맡긴 에이전트의 입력은 OpenAI로 전송됩니다.
- 웹 검색에는 내가 승인한 익명 질문만 나갑니다.
- 각 에이전트가 실제로 받은 파일과 도구는 화면의 **에이전트 권한표**에서 확인할 수 있습니다.
- 코드 과제의 AI 생성 테스트는 앱을 실행하는 컴퓨터에서 최대 60초 동안 실행됩니다. 로컬 기본 모드에서는 신뢰하는 코드만 실행하세요. EC2 시연 설정은 채점 프로세스의 파일과 네트워크 접근을 격리합니다.

## 더 보기

- 테스트: `python -m pytest -q`
- 데이터 위치 변경: 실행 전 환경변수 `GILJABI_DATA`를 설정
- 시연 서버 띄우기 (EC2 + CloudFront, 비밀번호 화면): [배포 안내](docs/DEPLOY.md)
- 상세 설계: [제품 명세](docs/SPEC.md)
