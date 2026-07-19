from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from .models import utc_now_iso


class AuditLogger:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        events = self.read_all()
        event = {
            'event_id': str(uuid.uuid4()),
            'timestamp': utc_now_iso(),
            'event_type': event_type,
            'payload': payload,
        }
        events.append(event)
        self.path.write_text(json.dumps(events, indent=2), encoding='utf-8')
        return event

    def read_all(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        content = self.path.read_text(encoding='utf-8').strip()
        if not content:
            return []
        return json.loads(content)
