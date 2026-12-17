"""Thin Uvicorn entrypoint for the Enterprise Customer Support Chatbot."""

from __future__ import annotations

from api.app import create_app

application = create_app()

if __name__ == "__main__":
    import uvicorn

    from config import SETTINGS

    uvicorn.run(
        "app:application",
        host=SETTINGS.host,
        port=SETTINGS.port,
        reload=SETTINGS.debug,
    )
