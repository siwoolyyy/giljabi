"""길잡이 Streamlit entry point. Run from the repository root."""
import streamlit as st

from views.journey import render_app

st.set_page_config(page_title="길잡이", page_icon="🧭", layout="wide")
render_app()
