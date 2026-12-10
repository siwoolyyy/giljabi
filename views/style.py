"""Look and feel (Apple-like): page styles, the top header and the privacy footer."""
from __future__ import annotations

import html

import streamlit as st

_CSS = """
<style>
:root {
  --gj-ink: #1d1d1f;
  --gj-muted: #6e6e73;
  --gj-paper: #f5f5f7;
  --gj-line: #d2d2d7;
  --gj-blue: #0071e3;
  --gj-blue-hover: #0077ed;
  --gj-link: #0066cc;
}
html, body, [class*="css"], .stMarkdown, .stTextInput input, .stTextArea textarea,
.stSelectbox, button, h1, h2, h3, h4 {
  font-family: system-ui, -apple-system, BlinkMacSystemFont, "SF Pro Text", "Apple SD Gothic Neo",
               "Malgun Gothic", "Helvetica Neue", sans-serif !important;
}
body, .stMarkdown p, .stMarkdown li { letter-spacing: -0.022em; color: var(--gj-ink); }
.block-container { max-width: 980px; padding-top: 1.2rem; padding-bottom: 2rem; }
header[data-testid="stHeader"] { background: rgba(255,255,255,.72); backdrop-filter: saturate(180%) blur(20px);
  -webkit-backdrop-filter: saturate(180%) blur(20px); border-bottom: 1px solid rgba(0,0,0,.06); }

/* Headlines */
h1, h2, h3 { color: var(--gj-ink); }
h2 { font-size: 40px !important; font-weight: 600 !important; letter-spacing: -0.045em !important;
  line-height: 1.1 !important; margin: 36px 0 6px !important; }
h3 { font-size: 24px !important; font-weight: 600 !important; letter-spacing: -0.035em !important; }
[data-testid="stCaptionContainer"] { color: var(--gj-muted); font-size: 15px; letter-spacing: -0.015em; }

/* Home hero */
.gj-hero { text-align: center; padding: 64px 0 40px; }
.gj-eyebrow { color: var(--gj-muted); font-size: 17px; font-weight: 600; margin-bottom: 12px; }
.gj-title { font-size: clamp(44px, 7vw, 72px); font-weight: 600; letter-spacing: -0.055em; line-height: 1.06;
  color: var(--gj-ink); margin: 0 0 18px; }
.gj-lead { font-size: clamp(19px, 2.6vw, 24px); color: var(--gj-ink); line-height: 1.4; letter-spacing: -0.03em;
  max-width: 640px; margin: 0 auto; }
.gj-points { display: flex; justify-content: center; gap: 28px; flex-wrap: wrap; margin-top: 26px;
  color: var(--gj-muted); font-size: 14px; }

/* Journey bar */
.gj-bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  padding: 10px 0 14px; border-bottom: 1px solid #e8e8ed; margin-bottom: 8px; }
.gj-brand { font-size: 21px; font-weight: 600; letter-spacing: -0.04em; color: var(--gj-ink); }
.gj-goal { font-size: 14px; color: var(--gj-muted); }
.gj-goal b { color: var(--gj-ink); font-weight: 600; }

/* Cards: forms, expanders, bordered containers, metrics */
div[data-testid="stForm"], div[data-testid="stExpander"] details, div[data-testid="stMetric"] {
  background: var(--gj-paper); border: none !important; border-radius: 18px; }
div[data-testid="stForm"] { padding: 28px 28px 20px; }
div[data-testid="stExpander"] summary { font-weight: 600; font-size: 16px; padding: 14px 18px; }
div[data-testid="stVerticalBlockBorderWrapper"] { border-radius: 18px !important; border-color: #e8e8ed !important; }
div[data-testid="stMetric"] { padding: 18px 20px; }
div[data-testid="stMetricValue"] { font-weight: 600; letter-spacing: -0.04em; }

/* Inputs */
.stTextInput input, .stTextArea textarea, .stNumberInput input, div[data-baseweb="select"] > div {
  background: #fff !important; border-radius: 12px !important; border-color: var(--gj-line) !important; }
.stTextInput input:focus, .stTextArea textarea:focus { border-color: var(--gj-blue) !important;
  box-shadow: 0 0 0 4px rgba(0,113,227,.15) !important; }

/* Buttons: blue pill for primary actions, soft gray pill otherwise */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
  border-radius: 980px; padding: 8px 20px; font-size: 15px; font-weight: 500; letter-spacing: -0.01em;
  border: none; background: #e8e8ed; color: var(--gj-ink); box-shadow: none; }
.stButton > button:hover, .stDownloadButton > button:hover { background: #dcdce1; color: var(--gj-ink); }
.stFormSubmitButton > button, .stButton > button[kind="primary"] { background: var(--gj-blue); color: #fff; }
.stFormSubmitButton > button:hover, .stButton > button[kind="primary"]:hover {
  background: var(--gj-blue-hover); color: #fff; }

/* Alerts, tables */
div[data-testid="stAlert"] { border-radius: 14px; border: none; }
div[data-testid="stTable"] table { border-collapse: collapse; font-size: 14px; }
div[data-testid="stTable"] th { background: transparent; color: var(--gj-muted); font-weight: 600; }
div[data-testid="stTable"] td, div[data-testid="stTable"] th { border: none; border-bottom: 1px solid #e8e8ed; }

/* Sidebar */
section[data-testid="stSidebar"] { background: var(--gj-paper); border-right: none; }
section[data-testid="stSidebar"] h2 { font-size: 24px !important; margin-top: 8px !important; }

/* Footer */
.gj-footer { margin-top: 72px; padding: 22px 0 8px; border-top: 1px solid var(--gj-line);
  color: var(--gj-muted); font-size: 12px; line-height: 1.7; letter-spacing: -0.01em; }
.gj-footer b { color: #424245; font-weight: 600; }
.gj-footer ul { margin: 8px 0 0; padding-left: 16px; }
.gj-footer li { margin: 0; }
</style>
"""

PRIVACY_NOTES = (
    "Claude Code 엔진을 쓰면 입력한 기록이 Anthropic으로, Codex를 맡긴 에이전트의 입력은 OpenAI로 전송됩니다.",
    "웹 검색에는 내가 승인한 익명 질문만 보냅니다.",
    "과제를 만들 때 AI가 쓴 테스트와 참고 정답을 검증하려고 내 컴퓨터에서 즉시 실행합니다. "
    "코드 과제 채점 때도 AI가 만든 pytest 테스트를 실행합니다.",
    "연습 파일과 테스트 파일은 열어볼 수 있지만 생성 시 검증은 먼저 실행됩니다.",
    "최소 환경변수와 60초 제한이 적용되며 운영체제 수준 격리는 없습니다.",
)


def apply() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


def hero(goal: str | None = None) -> None:
    if goal:
        st.markdown(
            '<div class="gj-bar"><span class="gj-brand">🧭 길잡이</span>'
            f'<span class="gj-goal">현재 여정 · <b>{html.escape(goal)}</b></span></div>',
            unsafe_allow_html=True)
        return
    st.markdown(
        '<div class="gj-hero"><div class="gj-eyebrow">🧭 길잡이</div>'
        '<div class="gj-title">해보고 싶은 일을,<br>2주 뒤 해낸 일로.</div>'
        '<div class="gj-lead">계획은 AI가 짜고, 서로 다른 정보를 가진 검토자가 빨간펜을 긋고, '
        '실제 과제 결과로 다음 계획을 고칩니다.</div>'
        '<div class="gj-points"><span>정보가 분리된 에이전트</span><span>근거 번호가 붙은 빨간펜</span>'
        '<span>pytest로 확인하는 과제</span></div></div>',
        unsafe_allow_html=True)


def footer() -> None:
    items = "".join(f"<li>{html.escape(note)}</li>" for note in PRIVACY_NOTES)
    st.markdown(f'<div class="gj-footer"><b>개인정보와 실행 안내</b><ul>{items}</ul></div>',
                unsafe_allow_html=True)
