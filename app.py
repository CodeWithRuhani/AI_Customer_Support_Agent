"""Convenience launcher for the Streamlit frontend.

Run this from the repository root with:

    streamlit run app.py

The real UI lives in ``frontend/app.py`` so Docker can keep using the frontend
folder directly.
"""

from __future__ import annotations

from pathlib import Path
import runpy


FRONTEND_APP = Path(__file__).resolve().parent / "frontend" / "app.py"

runpy.run_path(str(FRONTEND_APP), run_name="__main__")
