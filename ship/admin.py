from __future__ import annotations

import html
import json
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, quote, unquote, urlparse

from .service import build_service


class AdminPortalDataSource:
    def __init__(self, service):
        self.service = service

    def config(self):
        return self.service.config_store.all()

    def inventory_rows(self, folder: str | None = None, item: str | None = None) -> list[dict[str, Any]]:
        query = (
            'select folder_name, item_name, quantity, source_file, updated_at '
            'from inventory_index'
        )
        clauses: list[str] = []
        params: list[Any] = []
        if folder:
            clauses.append('folder_name = ?')
            params.append(folder)
        if item:
            clauses.append('item_name = ?')
            params.append(item)
        if clauses:
            query += ' where ' + ' and '.join(clauses)
        query += ' order by updated_at desc, folder_name asc, item_name asc'
        with closing(sqlite3.connect(self.service.inventory_index.db_path)) as connection:
            rows = connection.execute(query, params).fetchall()
        return [
            {
                'folder_name': row[0],
                'item_name': row[1],
                'quantity': row[2],
                'source_file': row[3],
                'updated_at': row[4],
            }
            for row in rows
        ]

    def audit_events(
        self,
        event_type: str | None = None,
        activity_id: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        events = list(reversed(self.service.audit_logger.read_all()))
        if event_type:
            events = [event for event in events if event.get('event_type') == event_type]
        if activity_id:
            events = [event for event in events if (event.get('payload') or {}).get('attempt_id') == activity_id]
        return events[: max(1, min(limit, 1000))]

    def activity_rows(self, limit: int = 200) -> list[dict[str, Any]]:
        activities: dict[str, dict[str, Any]] = {}
        for event in self.service.audit_logger.read_all():
            payload = event.get('payload') or {}
            activity_id = payload.get('attempt_id')
            if not activity_id:
                continue
            activity = activities.setdefault(activity_id, {
                'activity_id': activity_id,
                'started_at': event.get('timestamp'),
                'completed_at': None,
                'event_count': 0,
                'tool': payload.get('tool') or ('ship.md webhook' if payload.get('source_file') else None),
                'endpoint': payload.get('endpoint'),
                'http_status': None,
                'outcome': 'pending',
            })
            activity['event_count'] += 1
            activity['endpoint'] = payload.get('endpoint') or activity['endpoint']
            activity['tool'] = payload.get('tool') or activity['tool']
            if event.get('event_type') in {'webhook_succeeded', 'webhook_failed'}:
                status = payload.get('http_status')
                activity['completed_at'] = event.get('timestamp')
                activity['http_status'] = status
                activity['outcome'] = _http_outcome(status, event.get('event_type'))
        rows = sorted(activities.values(), key=lambda item: item.get('started_at') or '', reverse=True)
        return rows[: max(1, min(limit, 1000))]

    def activity_events(self, activity_id: str) -> list[dict[str, Any]]:
        return [
            event for event in self.service.audit_logger.read_all()
            if (event.get('payload') or {}).get('attempt_id') == activity_id
        ]

    def summary(self) -> dict[str, Any]:
        config = self.config()
        inventory_rows = self.inventory_rows()
        audit_events = self.service.audit_logger.read_all()
        subscriber_count = sum(len(location.subscribers) for location in config.locations.values())
        latest_event = audit_events[-1] if audit_events else None
        inventory_total = sum(int(row['quantity']) for row in inventory_rows)
        return {
            'root_path': config.root_path,
            'support_dir': config.support_dir,
            'vision_model': config.vision_model,
            'folder_count': len(config.folders),
            'location_count': len(config.locations),
            'subscriber_count': subscriber_count,
            'inventory_row_count': len(inventory_rows),
            'inventory_quantity_total': inventory_total,
            'audit_event_count': len(audit_events),
            'latest_event_type': latest_event.get('event_type') if latest_event else None,
            'latest_event_timestamp': latest_event.get('timestamp') if latest_event else None,
        }


class ShipAdminPortal:
    def __init__(self, service):
        self.service = service
        self.data = AdminPortalDataSource(service)

    def create_server(self, host: str = '127.0.0.1', port: int = 8765) -> ThreadingHTTPServer:
        portal = self

        class ShipAdminHandler(BaseHTTPRequestHandler):
            server_version = 'ShipAdminPortal/0.1'

            def do_GET(self):
                parsed = urlparse(self.path)
                query = parse_qs(parsed.query)
                if parsed.path == '/':
                    return self._send_html(portal.render_dashboard())
                if parsed.path == '/inventory':
                    folder = _first(query, 'folder')
                    item = _first(query, 'item')
                    return self._send_html(portal.render_inventory(folder=folder, item=item))
                if parsed.path == '/logs':
                    event_type = _first(query, 'event_type')
                    activity_id = _first(query, 'activity_id')
                    limit = _int_param(query, 'limit', 200)
                    return self._send_html(portal.render_logs(event_type=event_type, activity_id=activity_id, limit=limit))
                if parsed.path == '/activity':
                    limit = _int_param(query, 'limit', 200)
                    return self._send_html(portal.render_activity(limit=limit))
                if parsed.path.startswith('/activity/'):
                    activity_id = unquote(parsed.path.removeprefix('/activity/'))
                    events = portal.data.activity_events(activity_id)
                    if not events:
                        return self._send_html(portal.render_not_found(parsed.path), status=404)
                    return self._send_html(portal.render_activity_detail(activity_id, events))
                if parsed.path == '/config':
                    return self._send_html(portal.render_config())
                if parsed.path == '/api/health':
                    return self._send_json({'status': 'ok'})
                if parsed.path == '/api/summary':
                    return self._send_json(portal.data.summary())
                if parsed.path == '/api/inventory':
                    folder = _first(query, 'folder')
                    item = _first(query, 'item')
                    rows = portal.data.inventory_rows(folder=folder, item=item)
                    return self._send_json({'rows': rows, 'count': len(rows)})
                if parsed.path == '/api/logs':
                    event_type = _first(query, 'event_type')
                    activity_id = _first(query, 'activity_id')
                    limit = _int_param(query, 'limit', 200)
                    events = portal.data.audit_events(event_type=event_type, activity_id=activity_id, limit=limit)
                    return self._send_json({'events': events, 'count': len(events)})
                if parsed.path == '/api/activity':
                    limit = _int_param(query, 'limit', 200)
                    rows = portal.data.activity_rows(limit=limit)
                    return self._send_json({'activities': rows, 'count': len(rows)})
                if parsed.path == '/api/config':
                    return self._send_json(portal.service.config_store.all().to_dict())
                return self._send_html(portal.render_not_found(parsed.path), status=404)

            def log_message(self, format, *args):
                return

            def _send_html(self, content: str, status: int = 200):
                body = content.encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _send_json(self, payload: dict[str, Any], status: int = 200):
                body = json.dumps(payload, indent=2).encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer((host, port), ShipAdminHandler)
        server.portal = self
        return server

    def serve(self, host: str = '127.0.0.1', port: int = 8765) -> None:
        self.service.bootstrap()
        with self.create_server(host=host, port=port) as server:
            print(f'ship admin portal listening on http://{host}:{server.server_port}')
            server.serve_forever()

    def render_dashboard(self) -> str:
        summary = self.data.summary()
        inventory_rows = self.data.inventory_rows()[:10]
        events = self.data.audit_events(limit=10)
        cards = ''.join(
            _stat_card(title, value)
            for title, value in [
                ('Folders', summary['folder_count']),
                ('Locations', summary['location_count']),
                ('Subscribers', summary['subscriber_count']),
                ('Inventory rows', summary['inventory_row_count']),
                ('Inventory total qty', summary['inventory_quantity_total']),
                ('Audit events', summary['audit_event_count']),
            ]
        )
        latest = 'None yet' if not summary['latest_event_type'] else f"{summary['latest_event_type']} @ {summary['latest_event_timestamp']}"
        body = f'''        <h1>ship.md admin portal</h1>
        <p class="muted">SQLite inventory, config, and audit log visibility for the watcher service.</p>
        <div class="stats">{cards}</div>
        <div class="panel">
          <h2>Paths</h2>
          <ul>
            <li><strong>Root path:</strong> <code>{_escape(summary['root_path'])}</code></li>
            <li><strong>Support dir:</strong> <code>{_escape(summary['support_dir'])}</code></li>
            <li><strong>Vision model:</strong> <code>{_escape(summary['vision_model'])}</code></li>
            <li><strong>Latest event:</strong> {_escape(latest)}</li>
          </ul>
        </div>
        <div class="grid-two">
          <div class="panel">
            <div class="panel-header"><h2>Recent inventory</h2><a href="/inventory">View all</a></div>
            {_render_table(inventory_rows, ['folder_name', 'item_name', 'quantity', 'source_file', 'updated_at'])}
          </div>
          <div class="panel">
            <div class="panel-header"><h2>Recent logs</h2><a href="/logs">View all</a></div>
            {_render_event_table(events)}
          </div>
        </div>
        '''
        return _page('Dashboard', body)

    def render_inventory(self, folder: str | None = None, item: str | None = None) -> str:
        rows = self.data.inventory_rows(folder=folder, item=item)
        subtitle = []
        if folder:
            subtitle.append(f'folder={folder}')
        if item:
            subtitle.append(f'item={item}')
        subtitle_text = ' | '.join(subtitle) if subtitle else 'All indexed inventory rows from SQLite.'
        body = f'''        <h1>Inventory index</h1>
        <p class="muted">{_escape(subtitle_text)}</p>
        <div class="panel">
          <form method="get" action="/inventory" class="filters">
            <label>Folder <input type="text" name="folder" value="{_escape(folder or '')}" /></label>
            <label>Item <input type="text" name="item" value="{_escape(item or '')}" /></label>
            <button type="submit">Filter</button>
          </form>
          <p><strong>{len(rows)}</strong> row(s)</p>
          {_render_table(rows, ['folder_name', 'item_name', 'quantity', 'source_file', 'updated_at'])}
        </div>
        '''
        return _page('Inventory', body)

    def render_logs(self, event_type: str | None = None, activity_id: str | None = None, limit: int = 200) -> str:
        events = self.data.audit_events(event_type=event_type, activity_id=activity_id, limit=limit)
        known_types = sorted({event.get('event_type') for event in self.service.audit_logger.read_all() if event.get('event_type')})
        options = ['<option value="">All</option>']
        for value in known_types:
            selected = ' selected' if value == event_type else ''
            options.append(f'<option value="{_escape(value)}"{selected}>{_escape(value)}</option>')
        body = f'''        <h1>Audit logs</h1>
        <p class="muted">Most recent events first. Backed by the SQLite <code>audit_events</code> table.</p>
        {f'<p>Activity filter: {_activity_link(activity_id)}</p>' if activity_id else ''}
        <div class="panel">
          <form method="get" action="/logs" class="filters">
            <label>Event type
              <select name="event_type">{''.join(options)}</select>
            </label>
            <label>Limit <input type="number" name="limit" min="1" max="1000" value="{limit}" /></label>
            <button type="submit">Filter</button>
          </form>
          <p><strong>{len(events)}</strong> event(s)</p>
          {_render_event_table(events, include_payload=True)}
        </div>
        '''
        return _page('Logs', body)

    def render_activity(self, limit: int = 200) -> str:
        rows = self.data.activity_rows(limit=limit)
        body = f'''        <h1>Webhook activity</h1>
        <p class="muted">Correlated webhook attempts and outcomes, including HTTP 2xx, 4xx, and 5xx responses.</p>
        <div class="panel">
          <form method="get" action="/activity" class="filters">
            <label>Limit <input type="number" name="limit" min="1" max="1000" value="{limit}" /></label>
            <button type="submit">Apply</button>
          </form>
          <p><strong>{len(rows)}</strong> activity record(s)</p>
          {_render_table(
              rows,
              ['started_at', 'activity_id', 'tool', 'endpoint', 'http_status', 'outcome', 'event_count'],
              cell_renderers={
                  'activity_id': lambda value, _row: _activity_link(value),
                  'http_status': lambda value, row: _status_badge(value, row.get('outcome')),
                  'outcome': lambda value, _row: _status_badge(None, value),
              },
          )}
        </div>
        '''
        return _page('Activity', body)

    def render_activity_detail(self, activity_id: str, events: list[dict[str, Any]]) -> str:
        outcome_event = next(
            (event for event in reversed(events) if event.get('event_type') in {'webhook_succeeded', 'webhook_failed'}),
            None,
        )
        payload = (outcome_event or events[-1]).get('payload') or {}
        outcome = _http_outcome(payload.get('http_status'), (outcome_event or {}).get('event_type'))
        body = f'''        <h1>Webhook activity</h1>
        <p><code>{_escape(activity_id)}</code> {_status_badge(payload.get('http_status'), outcome)}</p>
        <p><a href="/logs?activity_id={quote(activity_id, safe='')}">View these entries in Logs</a></p>
        <div class="panel">
          <h2>Related log entries</h2>
          {_render_event_table(events, include_payload=True)}
        </div>
        '''
        return _page('Activity detail', body)

    def render_config(self) -> str:
        config = self.service.config_store.all()
        folders = [folder.to_dict() for folder in config.folders.values()]
        locations: list[dict[str, Any]] = []
        for location in config.locations.values():
            item = location.to_dict()
            item['subscriber_count'] = len(location.subscribers)
            locations.append(item)
        body = f'''        <h1>Configuration</h1>
        <p class="muted">Current watcher configuration loaded from SQLite.</p>
        <div class="panel">
          <h2>App config</h2>
          <pre>{_escape(json.dumps({
              'root_path': config.root_path,
              'support_dir': config.support_dir,
              'default_email_endpoint': config.default_email_endpoint,
              'default_whatsapp_endpoint': config.default_whatsapp_endpoint,
              'default_call_endpoint': config.default_call_endpoint,
              'vision_model': config.vision_model,
          }, indent=2))}</pre>
        </div>
        <div class="grid-two">
          <div class="panel">
            <div class="panel-header"><h2>Folders</h2><span>{len(folders)} total</span></div>
            {_render_table(folders, ['name', 'path', 'location', 'owner_email', 'created_at', 'status'])}
          </div>
          <div class="panel">
            <div class="panel-header"><h2>Locations</h2><span>{len(locations)} total</span></div>
            {_render_table(locations, ['name', 'email_endpoint', 'whatsapp_endpoint', 'call_endpoint', 'subscriber_count', 'subscribers'])}
          </div>
        </div>
        '''
        return _page('Config', body)

    def render_not_found(self, path: str) -> str:
        return _page('Not Found', f'<h1>Not found</h1><p class="muted">No route for <code>{_escape(path)}</code>.</p>')


def run_admin_portal(root_path=None, support_dir=None, host: str = '127.0.0.1', port: int = 8765) -> None:
    service = build_service(root_path=root_path, support_dir=support_dir)
    portal = ShipAdminPortal(service)
    portal.serve(host=host, port=port)


def _render_table(
    rows: list[dict[str, Any]],
    columns: list[str],
    cell_renderers: dict[str, Callable[[Any, dict[str, Any]], str]] | None = None,
) -> str:
    if not rows:
        return '<p class="empty">No rows.</p>'
    headers = ''.join(f'<th>{_escape(column)}</th>' for column in columns)
    body_rows = []
    for row in rows:
        cells = []
        for column in columns:
            value = row.get(column)
            renderer = (cell_renderers or {}).get(column)
            if renderer is not None:
                cells.append(f'<td>{renderer(value, row)}</td>')
            elif isinstance(value, (dict, list)):
                formatted = json.dumps(value, indent=2, ensure_ascii=False)
                cells.append(f'<td><pre class="json-cell">{_escape(formatted)}</pre></td>')
            else:
                cells.append(f'<td><div class="cell">{_escape(str(value) if value is not None else "")}</div></td>')
        body_rows.append('<tr>' + ''.join(cells) + '</tr>')
    return '<div class="table-wrap"><table><thead><tr>' + headers + '</tr></thead><tbody>' + ''.join(body_rows) + '</tbody></table></div>'


def _render_event_table(events: list[dict[str, Any]], include_payload: bool = False) -> str:
    rows = []
    for event in events:
        row = {
            'timestamp': event.get('timestamp'),
            'event_type': event.get('event_type'),
            'event_id': event.get('event_id'),
            'activity': (event.get('payload') or {}).get('attempt_id'),
        }
        if include_payload:
            row['payload'] = event.get('payload')
        rows.append(row)
    columns = ['timestamp', 'event_type', 'event_id', 'activity'] + (['payload'] if include_payload else [])
    return _render_table(
        rows,
        columns,
        cell_renderers={'activity': lambda value, _row: _activity_link(value) if value else ''},
    )


def _page(title: str, body: str) -> str:
    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{_escape(title)} · ship admin</title>
  <style>
    :root {{ color-scheme: light dark; }}
    body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; margin: 0; background: #0b1020; color: #e5e7eb; }}
    a {{ color: #7dd3fc; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    code, pre {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
    .shell {{ max-width: 1400px; margin: 0 auto; padding: 24px; }}
    .nav {{ display: flex; gap: 16px; margin-bottom: 24px; flex-wrap: wrap; }}
    .nav a {{ padding: 8px 12px; border: 1px solid #334155; border-radius: 999px; background: #111827; }}
    .muted {{ color: #94a3b8; }}
    .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 12px; margin: 20px 0; }}
    .stat {{ background: #111827; border: 1px solid #334155; border-radius: 16px; padding: 16px; }}
    .stat .label {{ color: #94a3b8; font-size: 13px; }}
    .stat .value {{ font-size: 28px; font-weight: 700; margin-top: 8px; }}
    .panel {{ background: #111827; border: 1px solid #334155; border-radius: 16px; padding: 18px; margin-top: 16px; overflow: hidden; }}
    .panel-header {{ display: flex; justify-content: space-between; align-items: baseline; gap: 16px; }}
    .grid-two {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 16px; }}
    .filters {{ display: flex; gap: 12px; align-items: end; flex-wrap: wrap; margin-bottom: 12px; }}
    label {{ display: grid; gap: 6px; font-size: 14px; }}
    input, select, button {{ background: #020617; color: #e5e7eb; border: 1px solid #475569; border-radius: 10px; padding: 10px 12px; }}
    button {{ cursor: pointer; }}
    .table-wrap {{ overflow-x: auto; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ text-align: left; vertical-align: top; border-bottom: 1px solid #243041; padding: 10px; font-size: 14px; }}
    th {{ color: #93c5fd; position: sticky; top: 0; background: #111827; }}
    .cell {{ white-space: pre-wrap; word-break: break-word; max-width: 480px; }}
    .json-cell {{
      box-sizing: border-box;
      width: max-content;
      min-width: 320px;
      max-width: min(720px, 70vw);
      max-height: 560px;
      margin: 0;
      overflow: auto;
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      tab-size: 2;
      font-size: 12px;
      line-height: 1.5;
    }}
    .status {{ display: inline-block; padding: 3px 8px; border-radius: 999px; font-weight: 700; white-space: nowrap; }}
    .status-success {{ color: #86efac; background: #14532d; }}
    .status-client-error {{ color: #fde68a; background: #78350f; }}
    .status-server-error, .status-error {{ color: #fecaca; background: #7f1d1d; }}
    .status-pending {{ color: #cbd5e1; background: #334155; }}
    .empty {{ color: #94a3b8; }}
    pre {{ white-space: pre-wrap; word-break: break-word; background: #020617; padding: 14px; border-radius: 12px; border: 1px solid #243041; }}
  </style>
</head>
<body>
  <div class="shell">
    <nav class="nav">
      <a href="/">Dashboard</a>
      <a href="/inventory">Inventory</a>
      <a href="/activity">Activity</a>
      <a href="/logs">Logs</a>
      <a href="/config">Config</a>
      <a href="/api/summary">API summary</a>
    </nav>
    {body}
  </div>
</body>
</html>
'''


def _stat_card(title: str, value: Any) -> str:
    return f'<div class="stat"><div class="label">{_escape(title)}</div><div class="value">{_escape(str(value))}</div></div>'


def _activity_link(activity_id: Any) -> str:
    value = str(activity_id)
    href = quote(value, safe='')
    return f'<a href="/activity/{href}"><code>{_escape(value)}</code></a>'


def _http_outcome(status: Any, event_type: str | None = None) -> str:
    if isinstance(status, int):
        if 200 <= status < 300:
            return 'success'
        if 400 <= status < 500:
            return 'client-error'
        if status >= 500:
            return 'server-error'
    if event_type == 'webhook_failed':
        return 'error'
    return 'pending'


def _status_badge(status: Any, outcome: str | None) -> str:
    normalized = (outcome or _http_outcome(status)).replace('_', '-').replace(' ', '-')
    label = str(status) if status is not None else normalized
    return f'<span class="status status-{_escape(normalized)}">{_escape(label)}</span>'


def _escape(value: str) -> str:
    return html.escape(value, quote=True)


def _first(query: dict[str, list[str]], key: str) -> str | None:
    values = query.get(key) or []
    value = values[0].strip() if values else ''
    return value or None


def _int_param(query: dict[str, list[str]], key: str, default: int) -> int:
    raw = _first(query, key)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default
