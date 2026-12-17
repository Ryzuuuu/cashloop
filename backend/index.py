"""Entry point for hosts that look for a top-level ASGI `app` (such as Vercel)."""

from app.api import app

__all__ = ["app"]
