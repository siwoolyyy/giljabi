"""길잡이 Streamlit entry point. Run from the repository root."""
import streamlit as st

from views import gate, style
from views.journey import render_app

st.set_page_config(page_title="길잡이", page_icon="🧭", layout="wide")
style.apply()
if gate.password_ok():
    render_app()
style.footer()
