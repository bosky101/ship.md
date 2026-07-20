from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib import error, request

from .audit import AuditLogger
from .models import utc_now_iso
from .version import APP_VERSION

ENV_RE = re.compile(r'\$\{([A-Za-z_][A-Za-z0-9_]*)\}')
TEMPLATE_RE = re.compile(r'\{\{\s*([^{}]+?)\s*\}\}')


@dataclass
class WebhookDefinition:
    source_file: str
    position: int
    folder_path: str
    depth: int
    url: str
    method: str
    headers: dict[str, Any]
    params: dict[str, Any]
    context: dict[str, Any]

    def to_row(self) -> tuple[Any, ...]:
        return (
            self.source_file,
            self.position,
            self.folder_path,
            self.depth,
            self.url,
            self.method,
            json.dumps(self.headers),
            json.dumps(self.params),
            json.dumps(self.context),
            utc_now_iso(),
            APP_VERSION,
        )


def parse_webhooks(path: Path, root_path: Path) -> list[WebhookDefinition]:
    text = path.read_text(encoding='utf-8')
    context: dict[str, Any] = {}
    webhook_blocks: list[dict[str, Any]] = []
    section: str | None = None
    current: dict[str, Any] | None = None
    nested_key: str | None = None

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith('## '):
            heading = stripped[3:].strip().lower()
            nested_key = None
            if heading in {'webhook', 'webhooks'}:
                section = 'webhook'
                current = {}
                webhook_blocks.append(current)
            elif heading == 'context':
                section = 'context'
                current = None
            else:
                section = None
                current = None
            continue
        if not stripped or stripped.startswith('#'):
            continue

        if section == 'context':
            parsed = _parse_key_value(stripped.lstrip('-').strip())
            if parsed:
                context[parsed[0]] = parsed[1]
            continue
        if section != 'webhook' or current is None:
            continue

        indentation = len(raw_line) - len(raw_line.lstrip())
        value_line = stripped.lstrip('-').strip()
        parsed = _parse_key_value(value_line)
        if not parsed:
            continue
        key, value = parsed
        if indentation > 2 and nested_key in {'headers', 'params'}:
            current.setdefault(nested_key, {})[key] = value
        else:
            nested_key = key if key in {'headers', 'params'} and value == '' else None
            current[key] = {} if nested_key else value

    try:
        relative_folder = path.parent.resolve().relative_to(root_path.resolve())
        depth = len(relative_folder.parts)
    except ValueError:
        depth = len(path.parent.resolve().parts)

    definitions: list[WebhookDefinition] = []
    for position, block in enumerate(webhook_blocks):
        url = str(block.get('url') or '').strip()
        if not url:
            continue
        definitions.append(WebhookDefinition(
            source_file=str(path),
            position=position,
            folder_path=str(path.parent),
            depth=depth,
            url=url,
            method=str(block.get('method') or 'POST').upper(),
            headers=dict(block.get('headers') or {}),
            params=dict(block.get('params') or {}),
            context=dict(context),
        ))
    return definitions


def _parse_key_value(value: str) -> tuple[str, str] | None:
    if ':' not in value:
        return None
    key, item = value.split(':', 1)
    return key.strip(), item.strip()


class WebhookIndex:
    def __init__(self, db_path: Path, root_path: Path):
        self.db_path = Path(db_path)
        self.root_path = Path(root_path).expanduser()
        self.bootstrap()

    def bootstrap(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute(
                """
                create table if not exists webhooks (
                    source_file text not null,
                    position integer not null,
                    folder_path text not null,
                    hierarchy_depth integer not null,
                    url text not null,
                    method text not null,
                    headers_json text not null,
                    params_json text not null,
                    context_json text not null,
                    updated_at text not null,
                    app_version text not null,
                    primary key (source_file, position)
                )
                """
            )
            columns = {row[1] for row in connection.execute('pragma table_info(webhooks)')}
            if 'app_version' not in columns:
                version = APP_VERSION.replace("'", "''")
                connection.execute(
                    f"alter table webhooks add column app_version text not null default '{version}'"
                )
            connection.execute('create index if not exists idx_webhooks_folder on webhooks(folder_path, hierarchy_depth)')
            connection.commit()

    def sync_tree(self) -> int:
        discovered = {str(path) for path in self.root_path.rglob('ship.md') if path.is_file()}
        root_ship = self.root_path / 'ship.md'
        if root_ship.is_file():
            discovered.add(str(root_ship))
        with closing(sqlite3.connect(self.db_path)) as connection:
            existing = {row[0] for row in connection.execute('select distinct source_file from webhooks')}
        for stale in existing - discovered:
            self.delete_file(Path(stale))
        return sum(self.reindex_file(Path(path)) for path in sorted(discovered))

    def reindex_file(self, path: Path, previous_path: Path | None = None) -> int:
        definitions = parse_webhooks(path, self.root_path) if path.is_file() else []
        with closing(sqlite3.connect(self.db_path)) as connection:
            if previous_path is not None:
                connection.execute('delete from webhooks where source_file = ?', (str(previous_path),))
            connection.execute('delete from webhooks where source_file = ?', (str(path),))
            connection.executemany(
                """
                insert into webhooks(
                    source_file, position, folder_path, hierarchy_depth, url, method,
                    headers_json, params_json, context_json, updated_at, app_version
                ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [definition.to_row() for definition in definitions],
            )
            connection.commit()
        return len(definitions)

    def clear(self) -> None:
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute('delete from webhooks')
            connection.commit()

    def delete_file(self, path: Path) -> int:
        with closing(sqlite3.connect(self.db_path)) as connection:
            cursor = connection.execute('delete from webhooks where source_file = ?', (str(path),))
            connection.commit()
            return cursor.rowcount

    def delete_under(self, directory: Path) -> int:
        prefix = str(directory).rstrip('/') + '/'
        with closing(sqlite3.connect(self.db_path)) as connection:
            sources = [
                row[0]
                for row in connection.execute('select distinct source_file from webhooks')
                if row[0].startswith(prefix)
            ]
            removed = self._delete_sources(connection, sources)
            connection.commit()
        return removed

    def prune_missing_files(self) -> list[str]:
        with closing(sqlite3.connect(self.db_path)) as connection:
            sources = [row[0] for row in connection.execute('select distinct source_file from webhooks')]
            missing = [source for source in sources if not Path(source).is_file()]
            self._delete_sources(connection, missing)
            connection.commit()
        return missing

    @staticmethod
    def _delete_sources(connection, sources: list[str]) -> int:
        removed = 0
        for source in sources:
            cursor = connection.execute('delete from webhooks where source_file = ?', (source,))
            removed += cursor.rowcount
        return removed

    def applicable_to(self, event_path: Path) -> list[WebhookDefinition]:
        event_path = Path(event_path).expanduser().resolve()
        with closing(sqlite3.connect(self.db_path)) as connection:
            rows = connection.execute(
                """
                select source_file, position, folder_path, hierarchy_depth, url, method,
                       headers_json, params_json, context_json
                from webhooks order by hierarchy_depth, source_file, position
                """
            ).fetchall()
        applicable: list[WebhookDefinition] = []
        for row in rows:
            folder_path = Path(row[2]).expanduser().resolve()
            try:
                event_path.relative_to(folder_path)
            except ValueError:
                continue
            applicable.append(WebhookDefinition(
                source_file=row[0], position=row[1], folder_path=row[2], depth=row[3],
                url=row[4], method=row[5], headers=json.loads(row[6]),
                params=json.loads(row[7]), context=json.loads(row[8]),
            ))
        return applicable


class WebhookExecutor:
    def __init__(self, audit_logger: AuditLogger, timeout: float = 15.0):
        self.audit_logger = audit_logger
        self.timeout = timeout

    def execute(self, definition: WebhookDefinition, event: dict[str, Any], inventory: Any) -> dict[str, Any]:
        attempt_id = str(uuid.uuid4())
        values = {'context': definition.context, 'event': event, 'inventory': inventory}
        url = _render(definition.url, values)
        headers = _render(definition.headers, values)
        params = _render(definition.params, values)
        headers = {str(key): str(value) for key, value in headers.items()}
        headers.setdefault('Content-Type', 'application/json')
        headers.setdefault('Accept', 'application/json')
        safe_headers = {key: ('[REDACTED]' if key.lower() == 'authorization' else value) for key, value in headers.items()}
        base_log = {
            'attempt_id': attempt_id,
            'source_file': definition.source_file,
            'position': definition.position,
            'method': definition.method,
            'endpoint': url,
        }
        self.audit_logger.append('webhook_attempted', {**base_log, 'headers': safe_headers, 'request_payload': params})
        try:
            req = request.Request(
                str(url),
                data=json.dumps(params).encode('utf-8'),
                method=definition.method,
                headers=headers,
            )
            with request.urlopen(req, timeout=self.timeout) as response:
                body = response.read().decode('utf-8', errors='replace')
                result = {**base_log, 'http_status': response.status, 'response_body': body}
                self.audit_logger.append('webhook_succeeded', result)
                return {'status': response.status, **result}
        except error.HTTPError as exc:
            body = exc.read().decode('utf-8', errors='replace')
            result = {**base_log, 'http_status': exc.code, 'response_body': body, 'error': str(exc)}
        except Exception as exc:
            result = {**base_log, 'http_status': None, 'response_body': str(exc), 'error': str(exc)}
        self.audit_logger.append('webhook_failed', result)
        return {'status': result['http_status'] or 'error', **result}


def _render(value: Any, values: dict[str, Any]) -> Any:
    if isinstance(value, dict):
        return {key: _render(item, values) for key, item in value.items()}
    if isinstance(value, list):
        return [_render(item, values) for item in value]
    if not isinstance(value, str):
        return value
    expanded = ENV_RE.sub(lambda match: os.environ.get(match.group(1), ''), value)
    whole = TEMPLATE_RE.fullmatch(expanded)
    if whole:
        return _lookup(values, whole.group(1))
    return TEMPLATE_RE.sub(lambda match: str(_lookup(values, match.group(1))), expanded)


def _lookup(values: dict[str, Any], expression: str) -> Any:
    current: Any = values
    for part in expression.strip().split('.'):
        if isinstance(current, dict):
            current = current.get(part)
        else:
            current = None
        if current is None:
            return ''
    return current
