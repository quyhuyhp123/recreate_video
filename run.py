"""One-command launcher for DanceSwap AI Studio."""
from __future__ import annotations

import uvicorn
from app.config import settings


def main() -> None:
    print("=" * 60)
    print("  DanceSwap AI Studio — TikTok Dance & Outfit Swap")
    print(f"  Truy cập giao diện tại: http://{settings.host}:{settings.port}")
    print("=" * 60)
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=True,
    )


if __name__ == "__main__":
    main()
