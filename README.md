# 🧭 길잡이

해보고 싶은 일을 2주 계획과 확인 가능한 과제로 바꾸는 로컬 앱입니다. 제품 설계는 [docs/SPEC.md](docs/SPEC.md)에 있습니다. 현재 저장소에는 에이전트 실행, 격리, 저장, 백그라운드 작업의 기반과 최소 시작 화면이 있습니다.

## 실행

Python 3.11 이상이 필요합니다. 기본 엔진은 비용과 외부 호출이 없는 `mock`입니다.

```powershell
# Windows PowerShell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:LLM_PROVIDER = "mock"
python -m streamlit run app.py
```

```sh
# macOS / Linux
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
LLM_PROVIDER=mock python -m streamlit run app.py
```

`LLM_PROVIDER=claude-code`는 설치되고 로그인된 Claude Code CLI를 사용합니다. 데이터를 다른 위치에 저장하려면 `GILJABI_DATA`를 설정하세요. `python -m pytest -q`로 기반 테스트를 실행합니다. 실제 Claude 도구 권한을 수동 확인하려면 `python -m scripts.smoke_claude_tools`를 실행합니다. 이 스크립트는 Claude Code를 호출합니다.

## 개인정보

여정 기록과 에이전트 실행 기록은 기본적으로 로컬 `data/`에 저장되며 Git에서 제외됩니다. Claude Code를 선택하면 에이전트에 전달된 기록이 Anthropic으로 전송됩니다. 웹 검색 에이전트에는 사람이 승인한 익명 질문만 전달하도록 설계되어 있습니다. 현재 화면은 준비 중이며 전체 여정 흐름은 아직 구현되지 않았습니다.
