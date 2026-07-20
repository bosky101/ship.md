from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ship.audit import AuditLogger
from ship.webhooks import WebhookExecutor, WebhookIndex, parse_webhooks


class _FakeResponse:
    def __init__(self, status: int = 200):
        self.status = status

    def read(self):
        return b'{"ok": true}'

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class WebhookTests(unittest.TestCase):
    def test_parse_and_execute_templated_webhook(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'ship'
            root.mkdir()
            ship_path = root / 'ship.md'
            ship_path.write_text(
                """# ship.md

## Context
- area: Shoes Area

## Webhook
- url: https://hooks.example/deliveries
- method: POST
- headers:
    Authorization: Bearer ${TEST_SHIP_TOKEN}
    Content-Type: application/json
- params:
    pickup_address: {{ context.area }}
    dropoff_address: {{ event.destination }}
    manifest_items: {{ inventory }}
""",
                encoding='utf-8',
            )
            definition = parse_webhooks(ship_path, root)[0]
            self.assertEqual(definition.context['area'], 'Shoes Area')
            self.assertEqual(definition.headers['Authorization'], 'Bearer ${TEST_SHIP_TOKEN}')

            audit = AuditLogger(Path(tmp) / 'audit.json')
            executor = WebhookExecutor(audit)
            captured = {}

            def fake_urlopen(req, timeout):
                captured['headers'] = dict(req.header_items())
                captured['payload'] = json.loads(req.data)
                return _FakeResponse(201)

            with mock.patch.dict('os.environ', {'TEST_SHIP_TOKEN': 'secret-token'}, clear=False):
                with mock.patch('ship.webhooks.request.urlopen', side_effect=fake_urlopen):
                    result = executor.execute(
                        definition,
                        {'destination': '/tmp/home/jersey.txt'},
                        [{'item_name': 'jerseys', 'quantity': 1}],
                    )

            self.assertEqual(result['status'], 201)
            self.assertEqual(captured['headers']['Authorization'], 'Bearer secret-token')
            self.assertEqual(captured['payload']['pickup_address'], 'Shoes Area')
            self.assertEqual(captured['payload']['manifest_items'][0]['item_name'], 'jerseys')
            events = audit.read_all()
            self.assertEqual([event['event_type'] for event in events], ['webhook_attempted', 'webhook_succeeded'])
            self.assertEqual(events[0]['payload']['headers']['Authorization'], '[REDACTED]')

    def test_index_resolves_parent_before_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'ship'
            nested = root / 'shoes' / 'gym'
            nested.mkdir(parents=True)
            (root / 'ship.md').write_text('## Webhook\n- url: https://hooks.example/root\n', encoding='utf-8')
            (root / 'shoes' / 'ship.md').write_text('## Webhook\n- url: https://hooks.example/shoes\n', encoding='utf-8')
            (nested / 'ship.md').write_text('## Webhook\n- url: https://hooks.example/gym\n', encoding='utf-8')

            index = WebhookIndex(Path(tmp) / 'inventory.db', root)
            self.assertEqual(index.sync_tree(), 3)
            applicable = index.applicable_to(nested / 'jersey.txt')

            self.assertEqual(
                [definition.url for definition in applicable],
                ['https://hooks.example/root', 'https://hooks.example/shoes', 'https://hooks.example/gym'],
            )


if __name__ == '__main__':
    unittest.main()
