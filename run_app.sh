#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
exec .venv/bin/streamlit run app/Home.py --server.port 8501 --server.headless true
