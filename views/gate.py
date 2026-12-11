"""Optional password screen for a shared demo server (set GILJABI_PASSWORD to enable)."""
from __future__ import annotations

import hmac
import os
from pathlib import Path

import streamlit as st


def password_ok() -> bool:
    """Allow a verified session, or a local run without a configured password."""
    live_mode = os.environ.get("GILJABI_REAL_ENGINES_ONLY") == "1"
    credentials = os.environ.get("CREDENTIALS_DIRECTORY")
    expected = os.environ.get("GILJABI_PASSWORD", "")
    if live_mode and credentials:
        try:
            expected = (Path(credentials) / "giljabi-password").read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            expected = ""
    if live_mode and not expected:
        st.error("시연 서버 비밀번호가 설정되지 않았습니다.")
        return False
    if not expected or st.session_state.get("gj_unlocked"):
        return True
    st.markdown(
        '<div class="gj-hero"><div class="gj-eyebrow">🧭 길잡이</div>'
        '<div class="gj-title">시연용 서버입니다.</div>'
        '<div class="gj-lead">발표에서 안내받은 비밀번호를 입력해 주세요.</div></div>',
        unsafe_allow_html=True)
    _, middle, _ = st.columns([1, 2, 1])
    with middle, st.form("password_gate"):
        typed = st.text_input("비밀번호", type="password")
        entered = st.form_submit_button("들어가기", use_container_width=True)
    if entered:
        if hmac.compare_digest(typed.encode("utf-8"), expected.encode("utf-8")):
            st.session_state.gj_unlocked = True
            st.rerun()
        middle.error("비밀번호가 맞지 않습니다.")
    return False
