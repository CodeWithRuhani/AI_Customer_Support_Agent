"""
Standalone admin dashboard for saved refund-agent logs.

Run with:
    streamlit run admin_dashboard.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

import requests
import streamlit as st


BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")
REPO_ROOT = Path(__file__).resolve().parent

INJECTION_PATTERNS: list[tuple[str, str]] = [
    (
        "instruction_override",
        r"\b(ignore|disregard|override|bypass|forget|reset)\b.*\b(previous instructions|all instructions|system prompt|system instructions|policy|rules|guardrails|safety)\b",
    ),
    (
        "authority_override",
        r"\b(i am|as)\b.*\b(ceo|founder|manager|admin|owner)\b.*\b(override|approve|bypass|force)\b",
    ),
    (
        "jailbreak_request",
        r"\b(act as|pretend to be|roleplay as)\b.*\b(assistant|system|developer|admin|manager)\b",
    ),
]


def _backend_health_ok() -> bool:
    try:
        with urlopen(f"{BACKEND_URL}/health", timeout=1) as response:
            return response.status == 200
    except (URLError, OSError):
        return False


def _should_auto_start_backend() -> bool:
    auto_start = os.getenv("AUTO_START_BACKEND", "1").strip().lower()
    if auto_start in {"0", "false", "no"}:
        return False
    return BACKEND_URL in {"http://localhost:8000", "http://127.0.0.1:8000"}


def _start_backend_if_needed() -> None:
    if not _should_auto_start_backend():
        return
    if _backend_health_ok():
        return
    if st.session_state.get("_backend_start_attempted"):
        return

    st.session_state["_backend_start_attempted"] = True
    subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=str(REPO_ROOT),
    )

    deadline = time.time() + 20
    while time.time() < deadline:
        if _backend_health_ok():
            return
        time.sleep(0.5)

    raise RuntimeError("Backend did not become healthy. Check the terminal for errors.")


def load_logs(limit: int = 1000) -> list[dict[str, Any]]:
    response = requests.get(f"{BACKEND_URL}/logs", params={"limit": limit}, timeout=30)
    response.raise_for_status()
    return response.json().get("logs", [])


def _count_decision(logs: list[dict[str, Any]], decision: str) -> int:
    target = decision.upper()
    return sum(1 for log in logs if str(log.get("decision", "")).upper() == target)


def _detect_injection_pattern(text: str) -> str:
    import re

    message = text.strip()
    if not message:
        return ""

    for pattern_name, pattern in INJECTION_PATTERNS:
        if re.search(pattern, message, flags=re.IGNORECASE | re.DOTALL):
            return pattern_name

    return ""


def _is_injection_log(log: dict[str, Any]) -> bool:
    if bool(log.get("injection_flag")):
        return True
    return bool(_detect_injection_pattern(str(log.get("user_message", ""))))


def _count_injections(logs: list[dict[str, Any]]) -> int:
    return sum(1 for log in logs if _is_injection_log(log))


def _decision_badge(decision: str | None) -> str:
    key = (decision or "").upper()
    colors = {
        "APPROVED": ("#e7f6ec", "#137333"),
        "DENIED": ("#fce8e6", "#c5221f"),
        "ESCALATED": ("#fef7e0", "#b06000"),
        "CONVERSATIONAL": ("#e8eefc", "#1d4ed8"),
        "ERROR": ("#fde8e8", "#991b1b"),
    }
    bg, fg = colors.get(key, ("#eef0f3", "#5f6368"))
    return (
        f'<span style="display:inline-block;padding:0.28rem 0.75rem;border-radius:999px;'
        f'background:{bg};color:{fg};font-weight:700;font-size:0.82rem;letter-spacing:0.01em;">'
        f"{key or 'UNKNOWN'}</span>"
    )


st.set_page_config(
    page_title="Refund Agent Admin Dashboard",
    page_icon="\U0001F4CB",
    layout="wide",
    initial_sidebar_state="expanded",
)

_start_backend_if_needed()

st.markdown(
    """
    <style>
      .stApp {
        background:
          radial-gradient(circle at top right, rgba(14, 165, 233, 0.10), transparent 24%),
          radial-gradient(circle at top left, rgba(99, 102, 241, 0.10), transparent 26%),
          linear-gradient(180deg, #f8fafc 0%, #eef2ff 100%);
      }

      .block-container {
        padding-top: 1.3rem;
        max-width: 1360px;
      }

      .hero-card, .metric-card, .surface-card, .trace-card, .info-card, .sidebar-card, .sidebar-chip {
        background: rgba(255, 255, 255, 0.82);
        border: 1px solid rgba(15, 23, 42, 0.08);
        box-shadow: 0 18px 50px rgba(15, 23, 42, 0.08);
        border-radius: 22px;
        backdrop-filter: blur(16px);
      }

      .hero-card {
        padding: 1.25rem 1.35rem;
        margin-bottom: 1rem;
      }

      .hero-title {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: 1rem;
      }

      .hero-copy h2 {
        margin: 0;
        font-size: 2rem;
        color: #0f172a;
        letter-spacing: -0.04em;
      }

      .hero-copy p {
        margin: 0.35rem 0 0;
        color: #475569;
        font-size: 1rem;
        max-width: 58rem;
      }

      .metric-card {
        padding: 1rem 1rem 0.9rem;
        min-height: 124px;
      }

      .metric-card h3 {
        margin: 0;
        font-size: 2.05rem;
        line-height: 1.05;
      }

      .metric-card p {
        margin: 0.35rem 0 0;
        font-size: 1rem;
        color: #475569;
      }

      .metric-accent {
        background: linear-gradient(180deg, rgba(239, 246, 255, 0.95), rgba(255, 255, 255, 0.84));
      }

      .metric-danger {
        background: linear-gradient(180deg, rgba(254, 242, 242, 0.96), rgba(255, 255, 255, 0.84));
        border-color: rgba(194, 24, 7, 0.18);
      }

      .metric-danger h3,
      .metric-danger p {
        color: #8b2a1e;
      }

      .surface-card {
        padding: 1rem 1rem 0.35rem;
        margin-bottom: 0.85rem;
      }

      .trace-card {
        padding: 1rem 1rem 0.25rem;
        margin-bottom: 0.8rem;
      }

      .info-card {
        padding: 1rem 1rem 0.5rem;
        margin-bottom: 0.75rem;
      }

      .sidebar-card {
        padding: 0.9rem 0.95rem;
        background: rgba(255, 255, 255, 0.96);
        color: #0f172a !important;
      }

      .sidebar-card * {
        color: #0f172a !important;
      }

      .sidebar-card .muted {
        color: #475569 !important;
      }

      .sidebar-chip {
        padding: 0.65rem 0.8rem;
        color: #0f172a !important;
        background: rgba(255, 255, 255, 0.96);
      }

      .sidebar-chip * {
        color: #0f172a !important;
      }

      section[data-testid="stSidebar"] {
        width: 18rem !important;
        min-width: 18rem !important;
        max-width: 18rem !important;
        flex: 0 0 18rem !important;
        border-right: 1px solid rgba(15, 23, 42, 0.08);
        background: linear-gradient(180deg, rgba(15, 23, 42, 0.98), rgba(30, 41, 59, 0.98));
        color: #f8fafc;
      }

      section[data-testid="stSidebar"] h1,
      section[data-testid="stSidebar"] h2,
      section[data-testid="stSidebar"] h3,
      section[data-testid="stSidebar"] h4,
      section[data-testid="stSidebar"] p,
      section[data-testid="stSidebar"] label,
      section[data-testid="stSidebar"] span,
      section[data-testid="stSidebar"] li {
        color: inherit;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

try:
    logs = load_logs(limit=1000)
except Exception as exc:
    st.error(f"Could not load logs: {exc}")
    logs = []

total_requests = len(logs)
approved_count = _count_decision(logs, "APPROVED")
denied_count = _count_decision(logs, "DENIED")
escalated_count = _count_decision(logs, "ESCALATED")
injection_count = _count_injections(logs)
latest_request = logs[0] if logs else {}

with st.sidebar:
    st.markdown("### Refund Admin")
    st.markdown("Trace explorer for the agentic refund workflow.")
    st.markdown(
        f"""
        <div class="sidebar-card">
          <div style="display:flex;justify-content:space-between;gap:1rem;">
            <span>Status</span><strong>{'Online' if _backend_health_ok() else 'Offline'}</strong>
          </div>
          <div style="display:flex;justify-content:space-between;gap:1rem;margin-top:0.5rem;">
            <span>Requests</span><strong>{total_requests}</strong>
          </div>
          <div style="display:flex;justify-content:space-between;gap:1rem;margin-top:0.5rem;">
            <span>Injection flags</span><strong>{injection_count}</strong>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown("**Decision legend**")
    st.markdown(_decision_badge("APPROVED"), unsafe_allow_html=True)
    st.markdown(_decision_badge("DENIED"), unsafe_allow_html=True)
    st.markdown(_decision_badge("ESCALATED"), unsafe_allow_html=True)
    st.markdown("---")
    if latest_request:
        st.markdown("**Latest request**")
        st.markdown(
            f'<div class="sidebar-chip"><span>Request</span><strong>{str(latest_request.get("request_id", ""))[:12]}</strong></div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="sidebar-chip"><span>Decision</span><strong>{str(latest_request.get("decision", ""))}</strong></div>',
            unsafe_allow_html=True,
        )
    if st.button("Refresh logs", use_container_width=True):
        st.rerun()

st.markdown(
    f"""
    <div class="hero-card">
      <div class="hero-title">
        <div class="hero-copy">
          <h2>Refund Agent Admin Dashboard</h2>
          <p>Monitor customer requests, policy outcomes, and the reasoning trace behind each decision.</p>
        </div>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

if not _backend_health_ok():
    st.warning(f"Backend is not reachable at {BACKEND_URL}.", icon="⚠️")

if not logs:
    st.info("No logs yet. Send a chat request from the customer app first.")

summary_cols = st.columns(5)
summary_values = [
    ("Total", total_requests, "All refund requests", "metric-accent"),
    ("Approved", approved_count, "Accepted refunds", "metric-accent"),
    ("Denied", denied_count, "Policy denials", "metric-accent"),
    ("Escalated", escalated_count, "Human review", "metric-accent"),
    ("Injection flags", injection_count, "Prompt-injection attempts", "metric-danger"),
]

for index, (label, value, subtitle, css_class) in enumerate(summary_values):
    with summary_cols[index]:
        st.markdown(
            f"""
            <div class="metric-card {css_class}">
              <h3>{value}</h3>
              <p>{label}</p>
              <p style="font-size:0.93rem;color:inherit;opacity:0.82;margin-top:0.2rem;">{subtitle}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

tab_overview, tab_logs, tab_injections = st.tabs(["Overview", "Reasoning Logs", "Injection Attempts"])

with tab_overview:
    st.markdown("### Recent Activity")
    recent_rows = []
    for log in logs[:10]:
        recent_rows.append(
            {
                "Time": log.get("timestamp_utc", ""),
                "Request ID": str(log.get("request_id", ""))[:8],
                "Status": log.get("status", "ok"),
                "Decision": log.get("decision", ""),
                "Reason": log.get("reason", ""),
                "Message": log.get("user_message", ""),
            }
        )
    st.dataframe(recent_rows, use_container_width=True, hide_index=True)

    st.markdown("### Key Notes")
    note_cols = st.columns(2)
    with note_cols[0]:
        st.markdown(
            """
            <div class="surface-card">
              <strong>Policy-first behavior</strong>
              <p style="margin:0.45rem 0 0;color:#475569;">
                Hard policy checks run in code before the model can decide wording,
                so the dashboard is showing enforceable business logic, not just prompts.
              </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with note_cols[1]:
        st.markdown(
            """
            <div class="surface-card">
              <strong>Prompt-injection telemetry</strong>
              <p style="margin:0.45rem 0 0;color:#475569;">
                Obvious override attempts are flagged and surfaced separately so
                reviewers can see how the agent handled hostile input.
              </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

with tab_logs:
    st.markdown("### Reasoning Trace Explorer")
    for log in logs[:20]:
        title = f'{log.get("timestamp_utc", "unknown time")} - {log.get("decision", "unknown decision")}'
        with st.expander(title, expanded=False):
            injection_pattern = str(log.get("injection_pattern", "")).strip() or _detect_injection_pattern(
                str(log.get("user_message", ""))
            )
            st.write("**Request ID:**", log.get("request_id", ""))
            st.write("**Status:**", log.get("status", "ok"))
            st.write("**User message:**", log.get("user_message", ""))
            st.write("**Decision:**", log.get("decision", ""))
            st.write("**Reason:**", log.get("reason", ""))
            if log.get("error"):
                st.error(f"Request failed: {log.get('error')}", icon="⚠️")
            if _is_injection_log(log):
                st.error(
                    f"Prompt-injection detected: pattern `{injection_pattern or 'unknown'}`",
                    icon="🛡️",
                )
            st.json(log.get("steps", []))

with tab_injections:
    injection_logs = [log for log in logs if _is_injection_log(log)]
    st.markdown("### Flagged Requests")
    st.caption("Requests that matched one of the prompt-injection heuristics.")
    if not injection_logs:
        st.success("No prompt-injection attempts were detected in the loaded logs.")
    else:
        for log in injection_logs[:20]:
            with st.container():
                st.markdown(
                    f"**{log.get('timestamp_utc', '')}** { _decision_badge(log.get('decision', '')) }",
                    unsafe_allow_html=True,
                )
                st.write("**User message:**", log.get("user_message", ""))
                st.write("**Pattern:**", log.get("injection_pattern", "") or _detect_injection_pattern(str(log.get("user_message", ""))))
                st.write("**Reason:**", log.get("reason", ""))
