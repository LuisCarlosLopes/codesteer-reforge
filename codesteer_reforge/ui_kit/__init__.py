"""Pacote do Modern Task-First UI Foundation Kit (100% offline, Python puro)."""

from __future__ import annotations

from codesteer_reforge.ui_kit.icons import ICONS, list_icons, render_icon
from codesteer_reforge.ui_kit.preview_server import PREVIEW_HOST, create_preview_server
from codesteer_reforge.ui_kit.scaffolder import UI_KIT_DIR, scaffold_prototype

__all__ = [
    "ICONS",
    "PREVIEW_HOST",
    "UI_KIT_DIR",
    "create_preview_server",
    "list_icons",
    "render_icon",
    "scaffold_prototype",
]
