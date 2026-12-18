from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable, Optional

from app.models import BackgroundMode, GarmentCategory, RuntimeCredentials


LogCallback = Callable[[str], None]


class BaseVTONProvider(ABC):
    """Abstract interface for Stage 1: Virtual Try-On (Optional)."""

    @abstractmethod
    async def run_tryon(
        self,
        person_image: Path,
        garment_image: Path,
        output_path: Path,
        category: GarmentCategory,
        creds: RuntimeCredentials,
        log: LogCallback,
    ) -> Path:
        """Apply garment onto person_image and save result to output_path."""


class BaseMotionProvider(ABC):
    """Abstract interface for Stage 2: Video Dance Motion Transfer / Character Swap."""

    @abstractmethod
    async def run_motion(
        self,
        character_image: Path,
        driving_video: Path,
        output_path: Path,
        background_mode: BackgroundMode,
        resolution: str,
        prompt: str,
        creds: RuntimeCredentials,
        log: LogCallback,
    ) -> Path:
        """Animate or swap character_image using driving_video and save MP4 to output_path."""
