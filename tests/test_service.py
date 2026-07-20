from __future__ import annotations

import sqlite3
import shutil
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest import mock

from ship.service import ShipService, build_service, default_paths
from ship.shipfile import parse_ship_markdown
from ship.version import APP_VERSION


class StubPromptProvider:
    def __init__(self):
        self.answers: dict[str, tuple[str, str | None]] = {}
        self.notifications: list[tuple[str, str]] = []

    def ask_folder_metadata(self, folder_name: str) -> tuple[str, str | None]:
        return self.answers[folder_name]

    def notify_local(self, title: str, message: str) -> None:
        self.notifications.append((title, message))


class StubInferenceClient:
    def __init__(self):
        self.classify_calls: list[dict] = []
        self.plan_calls: list[dict] = []

    def classify(self, image_path: Path, folder_name: str, location: str, ship_context: str = ''):
        self.classify_calls.append({
            'image_path': str(image_path),
            'folder_name': folder_name,
            'location': location,
            'ship_context': ship_context,
        })
        return {
            'status': 'ok',
            'result': {
                'inventory_name': 'laptop',
                'confidence': 0.97,
                'category': 'electronics',
                'notes': f'{folder_name}@{location}',
            },
        }

    def plan_move(
        self,
        file_path: Path,
        source_folder: str | None,
        source_location: str | None,
        ship_documents,
        movement_message: str,
        requested_destination: Path | None = None,
        inventory_inference=None,
    ):
        ship_paths = [doc.path for doc in ship_documents]
        self.plan_calls.append({
            'file_path': str(file_path),
            'source_folder': source_folder,
            'source_location': source_location,
            'ship_paths': ship_paths,
            'movement_message': movement_message,
            'requested_destination': str(requested_destination) if requested_destination else None,
            'inventory_inference': inventory_inference,
        })
        target = next((doc for doc in ship_documents if doc.matches_file_name(file_path.name)), ship_documents[0] if ship_documents else None)
        if requested_destination is not None:
            target_path = requested_destination
        elif target is not None:
            target_path = Path(target.path).parent / file_path.name
        else:
            target_path = file_path
        tools = [
            {'tool': 'mv', 'from': str(file_path), 'to': str(target_path), 'reason': 'inventory match'},
            {'tool': 'showToast', 'title': 'ship.md move', 'message': movement_message},
            {'tool': 'sendEmail', 'message': movement_message},
            {'tool': 'sendWhatsapp', 'message': movement_message},
            {'tool': 'makeCall', 'message': movement_message},
        ]
        return {
            'status': 'ok',
            'tools': tools,
            'ship_contexts': [doc.to_dict() for doc in ship_documents],
        }


class StubToolExecutor:
    def __init__(self, prompt_provider: StubPromptProvider):
        self.prompt_provider = prompt_provider
        self.calls: list[dict] = []

    def execute(self, tool_calls, location_cfg, movement_payload, ship_document=None):
        results = []
        for tool_call in tool_calls:
            tool_name = tool_call['tool']
            self.calls.append(tool_call)
            if tool_name == 'mv':
                source = Path(tool_call['from'])
                destination = Path(tool_call['to'])
                destination.parent.mkdir(parents=True, exist_ok=True)
                if source.resolve() != destination.resolve():
                    shutil.move(str(source), str(destination))
                results.append({'tool': 'mv', 'status': 'ok', 'destination': str(destination)})
            elif tool_name == 'showToast':
                self.prompt_provider.notify_local(tool_call.get('title', 'ship.md'), tool_call.get('message', ''))
                results.append({'tool': 'showToast', 'status': 'ok'})
            else:
                results.append({'tool': tool_name, 'status': 'ok'})
        return results


class StubWebhookExecutor:
    def __init__(self):
        self.calls: list[dict] = []

    def execute(self, definition, event, inventory):
        call = {'definition': definition, 'event': event, 'inventory': inventory}
        self.calls.append(call)
        return {'status': 200, 'source_file': definition.source_file}


class ShipWatcherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / 'cp-root'
        self.support = base / 'support'
        self.prompt = StubPromptProvider()
        self.prompt.answers['incoming'] = ('mumbai', 'owner1@example.com')
        self.prompt.answers['warehouse'] = ('delhi', 'owner2@example.com')
        self.prompt.answers['archive'] = ('pune', 'owner3@example.com')
        self.service = ShipService(self.root, self.support, prompt_provider=self.prompt)
        self.service.inference_client = StubInferenceClient()
        self.service.tool_executor = StubToolExecutor(self.prompt)
        self.service.processor.inference_client = self.service.inference_client
        self.service.processor.tool_executor = self.service.tool_executor
        self.service.processor.webhook_executor = StubWebhookExecutor()
        self.service.bootstrap()

    def tearDown(self):
        self.tmp.cleanup()

    def register_folder(self, name: str):
        folder = self.root / name
        folder.mkdir(parents=True, exist_ok=True)
        self.service.processor.process_directory_created(folder)
        return folder

    def fetch_inventory_rows(self) -> list[tuple[str, str, int, str]]:
        db_path = self.support / 'inventory.db'
        with sqlite3.connect(db_path) as connection:
            return connection.execute(
                'select folder_name, item_name, quantity, source_file from inventory_index order by folder_name, item_name, source_file'
            ).fetchall()


    def test_process_directory_created_writes_registration_details_into_ship_md(self):
        incoming = self.root / 'incoming'
        incoming.mkdir(parents=True, exist_ok=True)

        self.service.processor.process_directory_created(incoming)

        ship_md = incoming / 'ship.md'
        self.assertTrue(ship_md.exists())
        contents = ship_md.read_text(encoding='utf-8')
        self.assertIn('## Context', contents)
        self.assertIn('- location: incoming', contents)
        self.assertIn('- area: Incoming Area', contents)
        self.assertIn('- google_pin: https://maps.google.com/?q=incoming', contents)

    def test_bootstrap_seeds_spanish_jersey_without_overwriting_it(self):
        jersey = self.root / 'spanish-jersey.txt'
        self.assertEqual(jersey.read_text(encoding='utf-8'), 'Spanish jersey\n')

        jersey.write_text('user-owned jersey\n', encoding='utf-8')
        self.service.bootstrap()

        self.assertEqual(jersey.read_text(encoding='utf-8'), 'user-owned jersey\n')

    def test_first_bootstrap_builds_versioned_sqlite_from_files_without_audit_or_json(self):
        fresh_root = Path(self.tmp.name) / 'fresh-root'
        fresh_support = fresh_root / '.ship'
        stock_dir = fresh_root / 'warehouse'
        stock_dir.mkdir(parents=True)
        (fresh_root / 'ship.md').write_text(
            '## Webhook\n- url: https://hooks.example/root\n', encoding='utf-8'
        )
        (stock_dir / 'ship.md').write_text(
            '# Warehouse\n\n## Context\n- location: delhi\n', encoding='utf-8'
        )
        stock = stock_dir / 'stock.txt'
        stock.write_text('4 boxes\n', encoding='utf-8')

        service = ShipService(fresh_root, fresh_support, prompt_provider=self.prompt)
        service.bootstrap()

        self.assertFalse((fresh_support / 'config.json').exists())
        self.assertFalse((fresh_support / 'audit-trail.json').exists())
        self.assertEqual(service.audit_logger.read_all(), [])
        self.assertEqual(service.config_store.get_folder('warehouse').path, str(stock_dir))
        self.assertEqual(service.config_store.get_folder('warehouse').location, 'delhi')
        self.assertEqual(service.inventory_index.rows_for_file(stock), [{'item_name': 'boxes', 'quantity': 4}])
        self.assertEqual(len(service.webhook_index.applicable_to(stock)), 1)

        with closing(sqlite3.connect(fresh_support / 'inventory.db')) as connection:
            versioned_tables = ['app_config', 'folders', 'locations', 'inventory_index', 'webhooks']
            for table in versioned_tables:
                versions = {row[0] for row in connection.execute(f'select app_version from {table}')}
                self.assertEqual(versions, {APP_VERSION}, table)

    def test_process_directory_created_preserves_existing_ship_md_and_adds_context(self):
        incoming = self.root / 'incoming'
        incoming.mkdir(parents=True, exist_ok=True)
        existing = '# Incoming ship.md\n\n## Inventory\n- laptop\n'
        (incoming / 'ship.md').write_text(existing, encoding='utf-8')

        self.service.processor.process_directory_created(incoming)

        contents = (incoming / 'ship.md').read_text(encoding='utf-8')
        self.assertIn('## Inventory', contents)
        self.assertIn('- laptop', contents)
        self.assertIn('## Context', contents)
        self.assertIn('- location: incoming', contents)

    def test_process_directory_created_does_not_prompt_and_registers_folder_automatically(self):
        self.prompt.answers.clear()
        incoming = self.root / 'incoming'
        incoming.mkdir(parents=True, exist_ok=True)
        (incoming / 'ship.md').write_text('# Incoming ship.md\n\n## Contacts\n- email: owner@example.com\n', encoding='utf-8')

        event = self.service.processor.process_directory_created(incoming)

        self.assertIsNotNone(event)
        folder = self.service.config_store.get_folder('incoming')
        self.assertIsNotNone(folder)
        self.assertEqual(folder.location, 'incoming')
        self.assertEqual(folder.owner_email, 'owner@example.com')

    def test_process_directory_created_backfills_existing_files_without_removing_unknowns(self):
        incoming = self.root / 'incoming'
        nested = incoming / 'nested'
        nested.mkdir(parents=True, exist_ok=True)
        known_text = incoming / 'stock.txt'
        unknown_binary = nested / 'mystery.bin'
        known_text.write_text('we have 7 apples', encoding='utf-8')
        unknown_binary.write_bytes(b'raw-bytes')

        event = self.service.processor.process_directory_created(incoming)

        self.assertIsNotNone(event)
        self.assertTrue(known_text.exists())
        self.assertTrue(unknown_binary.exists())
        self.assertEqual(
            self.fetch_inventory_rows(),
            [('incoming', 'apples', 7, str(known_text))],
        )

    def test_backfill_existing_state_creates_ship_md_for_leaf_folders(self):
        eg1 = self.root / 'eg1'
        home = eg1 / 'home'
        office = eg1 / 'office'
        home.mkdir(parents=True, exist_ok=True)
        office.mkdir(parents=True, exist_ok=True)
        (eg1 / 'ship.md').write_text(
            '# eg1 ship.md\n\n## Contacts\n- email: parent@example.com\n',
            encoding='utf-8',
        )

        self.service.backfill_existing_state()

        home_ship = (home / 'ship.md').read_text(encoding='utf-8')
        office_ship = (office / 'ship.md').read_text(encoding='utf-8')
        self.assertIn('- location: eg1/home', home_ship)
        self.assertIn('- email: parent@example.com', home_ship)
        self.assertIn('- location: eg1/office', office_ship)
        self.assertIn('- email: parent@example.com', office_ship)

    def test_backfill_existing_state_registers_and_indexes_preexisting_tree(self):
        incoming = self.root / 'incoming'
        warehouse = self.root / 'warehouse'
        incoming.mkdir(parents=True, exist_ok=True)
        warehouse.mkdir(parents=True, exist_ok=True)
        stock = incoming / 'stock.txt'
        ship_doc = warehouse / 'ship.md'
        stock.write_text('we have 9 bananas', encoding='utf-8')
        ship_doc.write_text('# Warehouse ship.md\n\n## Inventory\n- laptop\n', encoding='utf-8')

        events = self.service.backfill_existing_state()

        self.assertGreaterEqual(len(events), 2)
        self.assertTrue(stock.exists())
        self.assertTrue(ship_doc.exists())
        ship_contents = ship_doc.read_text(encoding='utf-8')
        self.assertIn('- location: warehouse', ship_contents)
        self.assertIn('- area: Warehouse Area', ship_contents)
        self.assertIn('- google_pin: https://maps.google.com/?q=warehouse', ship_contents)
        self.assertEqual(
            self.fetch_inventory_rows(),
            [('incoming', 'bananas', 9, str(stock))],
        )
        event_types = [entry['event_type'] for entry in self.service.audit_logger.read_all()]
        self.assertIn('folder_registered', event_types)
        self.assertIn('ship_updated', event_types)
        self.assertIn('file_observed', event_types)

    def test_parse_ship_markdown_extracts_inventory_and_contacts(self):
        ship_path = self.root / 'warehouse' / 'ship.md'
        ship_path.parent.mkdir(parents=True, exist_ok=True)
        ship_path.write_text(
            "# ship.md\n\n## Inventory\n- laptop\n- monitor\n\n## Contacts\n- email: ops@example.com\n- whatsapp: +15551234567\n- call: +15557654321\n",
            encoding='utf-8',
        )
        document = parse_ship_markdown(ship_path, location='delhi')
        self.assertEqual(document.inventory_items, ['laptop', 'monitor'])
        self.assertEqual(document.emails, ['ops@example.com'])
        self.assertEqual(document.whatsapps, ['+15551234567'])
        self.assertEqual(document.calls, ['+15557654321'])

    def test_zip_drop_unzips_and_moves_matching_inventory_files(self):
        incoming = self.register_folder('incoming')
        warehouse = self.register_folder('warehouse')
        self.service.config_store.set_location_endpoints('delhi', 'https://email.example/send', 'https://wa.example/send', 'https://call.example/send')
        (warehouse / 'ship.md').write_text(
            "# Warehouse ship.md\n\n## Inventory\n- laptop\n\n## Contacts\n- email: ops@example.com\n- whatsapp: +15550001111\n- call: +15550002222\n",
            encoding='utf-8',
        )

        zip_path = incoming / 'shipment.zip'
        with zipfile.ZipFile(zip_path, 'w') as archive:
            archive.writestr('laptop.jpg', b'fake-image-data')
            archive.writestr('notes.txt', 'packing slip')

        event = self.service.processor.process_file_arrival(zip_path)
        self.assertIsNotNone(event)
        self.assertTrue((warehouse / 'laptop.jpg').exists())
        self.assertTrue((incoming / 'shipment' / 'notes.txt').exists())
        self.assertGreaterEqual(len(self.service.inference_client.plan_calls), 1)
        self.assertIn(str(warehouse / 'ship.md'), self.service.inference_client.plan_calls[0]['ship_paths'])
        tool_names = [call['tool'] for call in self.service.tool_executor.calls]
        self.assertIn('mv', tool_names)
        self.assertIn('showToast', tool_names)
        self.assertTrue(any(title == 'ship.md moved' and 'incoming → warehouse' in message for title, message in self.prompt.notifications))
        self.assertIn('sendEmail', tool_names)
        self.assertIn('sendWhatsapp', tool_names)
        self.assertIn('makeCall', tool_names)
        event_types = [entry['event_type'] for entry in self.service.audit_logger.read_all()]
        self.assertIn('zip_extracted', event_types)
        self.assertIn('movement_executed', event_types)

    def test_manual_move_uses_requested_destination_and_ship_context(self):
        incoming = self.register_folder('incoming')
        archive = self.register_folder('archive')
        (archive / 'ship.md').write_text(
            "# Archive ship.md\n\n## Inventory\n- contract\n\n## Contacts\n- email: archive@example.com\n",
            encoding='utf-8',
        )
        source = incoming / 'contract.pdf'
        source.write_text('contract body', encoding='utf-8')
        destination = archive / 'contract.pdf'

        result = self.service.manual_move(source, destination, message='operator requested move')
        self.assertTrue(destination.exists())
        self.assertFalse(source.exists())
        self.assertEqual(result['payload']['final_path'], str(destination))
        self.assertEqual(self.service.inference_client.plan_calls[-1]['requested_destination'], str(destination))
        self.assertIn(str(archive / 'ship.md'), self.service.inference_client.plan_calls[-1]['ship_paths'])

    def test_external_move_shows_toast(self):
        incoming = self.register_folder('incoming')
        warehouse = self.register_folder('warehouse')
        (warehouse / 'ship.md').write_text("# Inventory\n- laptop\n", encoding='utf-8')
        source = incoming / 'laptop.jpg'
        source.write_bytes(b'fake-image-data')
        destination = warehouse / 'laptop.jpg'
        source.rename(destination)

        event = self.service.processor.process_file_move(incoming / 'laptop.jpg', destination)
        self.assertIsNotNone(event)
        self.assertTrue(any(title == 'ship.md moved' and 'incoming → warehouse' in message for title, message in self.prompt.notifications))
        movement_events = [entry for entry in self.service.audit_logger.read_all() if entry['event_type'] == 'movement_executed']
        self.assertGreaterEqual(len(movement_events), 1)
        self.assertEqual(movement_events[-1]['payload']['event_kind'], 'moved')

    def test_text_inventory_is_indexed_in_sqlite(self):
        incoming = self.register_folder('incoming')
        inventory_file = incoming / 'stock.txt'
        inventory_file.write_text('we have 10 apples and 4 bananas', encoding='utf-8')

        self.service.processor.process_file_arrival(inventory_file)

        self.assertEqual(
            self.fetch_inventory_rows(),
            [('incoming', 'apples', 10, str(inventory_file)), ('incoming', 'bananas', 4, str(inventory_file))],
        )

    def test_text_inventory_moves_between_folders(self):
        incoming = self.register_folder('incoming')
        warehouse = self.register_folder('warehouse')
        inventory_file = incoming / 'stock.txt'
        inventory_file.write_text('we have 10 apples', encoding='utf-8')
        self.service.processor.process_file_arrival(inventory_file)

        destination = warehouse / 'stock.txt'
        inventory_file.rename(destination)
        self.service.processor.process_file_move(incoming / 'stock.txt', destination)

        self.assertEqual(
            self.fetch_inventory_rows(),
            [('warehouse', 'apples', 10, str(destination))],
        )

    def test_deleted_file_is_removed_from_inventory_and_audited(self):
        incoming = self.register_folder('incoming')
        inventory_file = incoming / 'stock.txt'
        inventory_file.write_text('8 oranges', encoding='utf-8')
        self.service.processor.process_file_arrival(inventory_file)
        inventory_file.unlink()

        event = self.service.processor.process_file_deleted(inventory_file)

        self.assertEqual(self.fetch_inventory_rows(), [])
        self.assertEqual(event['event_type'], 'file_deleted')
        self.assertEqual(event['payload']['inventory_rows_removed'], 1)

    def test_backfill_prunes_inventory_for_deletions_missed_while_stopped(self):
        incoming = self.register_folder('incoming')
        inventory_file = incoming / 'stock.txt'
        inventory_file.write_text('5 pears', encoding='utf-8')
        self.service.inventory_index.reindex_file(inventory_file, 'incoming')
        inventory_file.unlink()

        events = self.service.backfill_existing_state()

        self.assertEqual(self.fetch_inventory_rows(), [])
        reconciled = [event for event in events if event['event_type'] == 'index_reconciled']
        self.assertEqual(reconciled[-1]['payload']['missing_inventory_files'], [str(inventory_file)])

    def test_deleted_directory_removes_all_nested_inventory_rows(self):
        incoming = self.register_folder('incoming')
        nested = incoming / 'nested'
        nested.mkdir()
        first = nested / 'first.txt'
        second = nested / 'second.txt'
        first.write_text('2 hats', encoding='utf-8')
        second.write_text('3 scarves', encoding='utf-8')
        self.service.inventory_index.reindex_file(first, 'incoming')
        self.service.inventory_index.reindex_file(second, 'incoming')
        shutil.rmtree(nested)

        event = self.service.processor.process_file_deleted(nested, is_directory=True)

        self.assertEqual(self.fetch_inventory_rows(), [])
        self.assertEqual(event['event_type'], 'directory_deleted')
        self.assertEqual(event['payload']['inventory_rows_removed'], 2)

    def test_live_event_calls_hierarchical_webhooks_parent_first(self):
        root_ship = self.root / 'ship.md'
        root_ship.write_text('## Webhook\n- url: https://hooks.example/root\n', encoding='utf-8')
        self.service.processor.process_file_arrival(root_ship)
        incoming = self.register_folder('incoming')
        child_ship = incoming / 'ship.md'
        child_ship.write_text('## Webhook\n- url: https://hooks.example/incoming\n', encoding='utf-8')
        self.service.processor.process_file_arrival(child_ship, event_kind='updated')

        parcel = incoming / 'parcel.txt'
        parcel.write_text('3 boxes', encoding='utf-8')
        event = self.service.processor.process_file_arrival(parcel)

        calls = self.service.processor.webhook_executor.calls
        self.assertEqual(
            [call['definition'].url for call in calls],
            ['https://hooks.example/root', 'https://hooks.example/incoming'],
        )
        self.assertEqual(calls[0]['inventory'], [{'item_name': 'boxes', 'quantity': 3}])
        self.assertEqual(len(event['payload']['webhook_results']), 2)

    def test_support_files_are_ignored_by_event_processor(self):
        support_file = self.support / 'audit-trail.json'
        support_file.write_text('[]', encoding='utf-8')
        before = len(self.service.audit_logger.read_all())

        result = self.service.processor.process_file_arrival(support_file)

        self.assertIsNone(result)
        self.assertEqual(len(self.service.audit_logger.read_all()), before)


class DefaultPathTests(unittest.TestCase):
    def test_default_support_directory_is_hidden_inside_root(self):
        with mock.patch.dict('os.environ', {}, clear=True):
            root, support = default_paths()
        self.assertEqual(support, root / '.ship')

    def test_custom_root_uses_its_own_hidden_support_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'custom-root'
            with mock.patch.dict('os.environ', {}, clear=True):
                service = build_service(root_path=root, prompt_provider=StubPromptProvider())
            self.assertEqual(service.support_dir, root / '.ship')


if __name__ == '__main__':
    unittest.main()
