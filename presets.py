"""Built-in Rich Presence presets for /panel."""

from __future__ import annotations

from typing import Any

PRESETS: dict[str, dict[str, Any]] = {
    "blush": {
        "label": "/blush (Staff)",
        "description": "Official /blush listening presence with links",
        "presence": {
            "activity_type": "listening",
            "status_display_type": "details",
            "name": "/blush",
            "details": "Your cozy corner to unwind.",
            "state": "bloom.theveo.wtf",
            "state_url": "https://bloom.theveo.wtf",
            "large_image": "https://bloom.theveo.wtf/assets/blush-staff.jpg",
            "large_text": "/blush",
            "small_image": "",
            "small_text": "",
            "buttons": [
                {"label": "Join /blush", "url": "https://discord.gg/bJwEeK4wuZ"},
                {"label": "Bloom | Stay Online", "url": "https://bloom.theveo.wtf/"},
            ],
            "elapsed": True,
        },
    },
    "minecraft": {
        "label": "Minecraft",
        "description": "Classic Minecraft Rich Presence preset",
        "presence": {
            "activity_type": "playing",
            "status_display_type": "details",
            "details": "Minecraft",
            "state": "Survival World",
            "large_image": "https://raw.githubusercontent.com/github/explore/main/topics/minecraft/minecraft.png",
            "large_text": "Minecraft",
            "small_image": "",
            "small_text": "",
            "buttons": [],
            "elapsed": True,
        },
    },
    "coding": {
        "label": "Coding in Python",
        "description": "Developer / coding session presence",
        "presence": {
            "activity_type": "playing",
            "status_display_type": "details",
            "details": "Coding in Python",
            "state": "Building something cool",
            "large_image": "https://raw.githubusercontent.com/github/explore/main/topics/python/python.png",
            "large_text": "Python",
            "small_image": "",
            "small_text": "",
            "buttons": [],
            "elapsed": True,
        },
    },
    "valorant": {
        "label": "Valorant",
        "description": "Competitive match presence",
        "presence": {
            "activity_type": "playing",
            "status_display_type": "details",
            "details": "VALORANT",
            "state": "In Competitive Queue",
            "large_image": "",
            "large_text": "VALORANT",
            "small_image": "",
            "small_text": "",
            "buttons": [],
            "elapsed": True,
        },
    },
    "music": {
        "label": "Listening / Chill",
        "description": "Late night listening vibes",
        "presence": {
            "activity_type": "listening",
            "status_display_type": "details",
            "details": "Late Night Vibes",
            "state": "On Repeat",
            "large_image": "",
            "large_text": "Now Playing",
            "small_image": "",
            "small_text": "",
            "buttons": [],
            "elapsed": True,
        },
    },
    "minimal": {
        "label": "Clean Minimal",
        "description": "Simple two-line presence with timer",
        "presence": {
            "activity_type": "playing",
            "status_display_type": "details",
            "details": "Online 24/7",
            "state": "RPC-NT Cloud",
            "large_image": "",
            "large_text": "",
            "small_image": "",
            "small_text": "",
            "buttons": [],
            "elapsed": True,
        },
    },
}
