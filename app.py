"""Minimal Streamlit entry point while the journey UI is built."""
import os

import streamlit as st

from giljabi.engine import ENGINES

st.set_page_config(page_title="길잡이", page_icon="🧭")
st.title("🧭 길잡이")
engine = st.selectbox("엔진", ENGINES, index=ENGINES.index(os.getenv("LLM_PROVIDER", "mock"))
                      if os.getenv("LLM_PROVIDER", "mock") in ENGINES else 0)
st.caption(f"선택한 엔진: {engine} · 준비 중")
st.info("Claude Code를 사용하면 입력한 기록이 Anthropic으로 전송됩니다. 웹 검색에는 승인한 익명 질문만 보냅니다.")
