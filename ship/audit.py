from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

from .models import utc_now_iso
from .version import APP_VERSION


class AuditLogger:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute(
                """
                create table if not exists audit_events (
                    sequence integer primary key autoincrement,
                    event_id text not null unique,
                    timestamp text not null,
                    event_type text not null,
                    payload_json text not null,
                    app_version text not null
                )
                """
            )
            connection.execute('create index if not exists idx_audit_type_time on audit_events(event_type, timestamp)')
            connection.commit()

    def append(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        event = {
            'event_id': str(uuid.uuid4()),
            'timestamp': utc_now_iso(),
            'event_type': event_type,
            'payload': payload,
        }
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute(
                'insert into audit_events(event_id, timestamp, event_type, payload_json, app_version) values (?, ?, ?, ?, ?)',
                (event['event_id'], event['timestamp'], event_type, json.dumps(payload), APP_VERSION),
            )
            connection.commit()
        return event

    def read_all(self) -> list[dict[str, Any]]:
        with closing(sqlite3.connect(self.path)) as connection:
            rows = connection.execute(
                'select event_id, timestamp, event_type, payload_json from audit_events order by sequence'
            ).fetchall()
        return [
            {'event_id': row[0], 'timestamp': row[1], 'event_type': row[2], 'payload': json.loads(row[3])}
            for row in rows
        ]
