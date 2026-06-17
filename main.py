#!/usr/bin/env python3
"""Negative Lab Automator — entry point.

Run with:  python main.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure the package root is importable regardless of invocation directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import main

if __name__ == "__main__":
    sys.exit(main())
