"""
Receipt Renamer: local desktop entrypoint.

Everything runs on this computer. Nothing is uploaded anywhere.
"""

from __future__ import annotations

from receipt_app.ui import App, main

__all__ = ["App", "main"]

if __name__ == "__main__":
    main()
