from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen

from ship.admin import ShipAdminPortal
from ship.service import ShipService


class StubPromptProvider:
    def ask_folder_metadata(self, folder_name: str):
        return ('mumbai', 'owner@example.com')

    def notify_local(self, title: str, message: str) -> None:
        return None


class AdminPortalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / 'cp-root'
        self.support = base / 'support'
        self.service = ShipService(self.root, self.support, prompt_provider=StubPromptProvider())
        self.service.bootstrap()
        incoming = self.root / 'incoming'
        incoming.mkdir(parents=True, exist_ok=True)
        self.service.config_store.register_folder('incoming', str(incoming), 'mumbai', 'owner@example.com')
        self.service.config_store.set_location_endpoints('mumbai', 'https://email.example/send', 'https://wa.example/send', 'https://call.example/send')
        stock = incoming / 'stock.txt'
        stock.write_text('we have 10 apples and 4 bananas', encoding='utf-8')
        self.service.inventory_index.reindex_file(stock, 'incoming')
        self.service.audit_logger.append('folder_registered', {'folder_name': 'incoming', 'location': 'mumbai'})
        self.service.audit_logger.append('movement_executed', {'file_name': 'stock.txt', 'final_path': str(stock)})
        self.service.audit_logger.append('webhook_attempted', {
            'attempt_id': 'attempt-404',
            'tool': 'sendEmail',
            'endpoint': 'https://hooks.example/email',
        })
        self.service.audit_logger.append('webhook_failed', {
            'attempt_id': 'attempt-404',
            'tool': 'sendEmail',
            'endpoint': 'https://hooks.example/email',
            'http_status': 404,
            'response_body': 'not found',
        })

        self.portal = ShipAdminPortal(self.service)
        self.server = self.portal.create_server(host='127.0.0.1', port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def test_dashboard_and_inventory_pages_render(self):
        dashboard = urlopen(self.base_url + '/').read().decode('utf-8')
        inventory = urlopen(self.base_url + '/inventory').read().decode('utf-8')
        logs = urlopen(self.base_url + '/logs').read().decode('utf-8')
        self.assertIn('ship.md admin portal', dashboard)
        self.assertIn('apples', inventory)
        self.assertIn('movement_executed', logs)
        self.assertIn('<pre class="json-cell">{', logs)
        self.assertIn('\n  &quot;file_name&quot;: &quot;stock.txt&quot;', logs)
        self.assertIn('/activity/attempt-404', logs)

    def test_activity_page_links_webhook_attempt_to_4xx_detail(self):
        activity = urlopen(self.base_url + '/activity').read().decode('utf-8')
        detail = urlopen(self.base_url + '/activity/attempt-404').read().decode('utf-8')

        self.assertIn('Webhook activity', activity)
        self.assertIn('/activity/attempt-404', activity)
        self.assertIn('status-client-error', activity)
        self.assertIn('>404<', activity)
        self.assertIn('webhook_attempted', detail)
        self.assertIn('webhook_failed', detail)
        self.assertIn('/logs?activity_id=attempt-404', detail)

    def test_json_endpoints_expose_inventory_and_logs(self):
        inventory_payload = json.loads(urlopen(self.base_url + '/api/inventory').read().decode('utf-8'))
        logs_payload = json.loads(urlopen(self.base_url + '/api/logs?event_type=movement_executed').read().decode('utf-8'))
        summary_payload = json.loads(urlopen(self.base_url + '/api/summary').read().decode('utf-8'))
        activity_payload = json.loads(urlopen(self.base_url + '/api/activity').read().decode('utf-8'))
        self.assertEqual(inventory_payload['count'], 2)
        self.assertEqual(logs_payload['count'], 1)
        self.assertEqual(summary_payload['folder_count'], 1)
        self.assertEqual(summary_payload['inventory_quantity_total'], 14)
        self.assertEqual(activity_payload['count'], 1)
        self.assertEqual(activity_payload['activities'][0]['http_status'], 404)


if __name__ == '__main__':
    unittest.main()
