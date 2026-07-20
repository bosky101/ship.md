from __future__ import annotations

import mimetypes
import zipfile
from urllib.parse import quote_plus
from pathlib import Path
from typing import Any

from .audit import AuditLogger
from .config_store import ConfigStore
from .inference import InventoryInferenceClient
from .inventory import InventoryIndex
from .models import FolderRegistration
from .shipfile import ShipDocument, build_ship_context_text, collect_ship_documents, parse_ship_markdown
from .tools import MovementToolExecutor
from .webhooks import WebhookExecutor, WebhookIndex

IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.tif', '.tiff', '.webp', '.heic'}


def folder_name_from_path(root_path: Path, path: Path | None) -> str | None:
    if path is None:
        return None
    normalized_root = root_path.expanduser().resolve()
    normalized_path = path.expanduser().resolve()
    try:
        relative = normalized_path.relative_to(normalized_root)
    except ValueError:
        return None
    if not relative.parts:
        return None
    return relative.parts[0]


def is_direct_child(root_path: Path, path: Path) -> bool:
    normalized_root = root_path.expanduser().resolve()
    normalized_path = path.expanduser().resolve()
    try:
        relative = normalized_path.relative_to(normalized_root)
    except ValueError:
        return False
    return len(relative.parts) == 1


class EventProcessor:
    def __init__(
        self,
        root_path: Path,
        config_store: ConfigStore,
        audit_logger: AuditLogger,
        prompt_provider,
        inference_client: InventoryInferenceClient,
        tool_executor: MovementToolExecutor,
        inventory_index: InventoryIndex,
        webhook_index: WebhookIndex,
        webhook_executor: WebhookExecutor,
    ):
        self.root_path = root_path
        self.config_store = config_store
        self.audit_logger = audit_logger
        self.prompt_provider = prompt_provider
        self.inference_client = inference_client
        self.tool_executor = tool_executor
        self.inventory_index = inventory_index
        self.webhook_index = webhook_index
        self.webhook_executor = webhook_executor
        self.support_dir = inventory_index.db_path.parent.expanduser().resolve()

    def backfill_tree(self, detected_via: str = 'backfill') -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        self.root_path.mkdir(parents=True, exist_ok=True)
        missing_inventory = self.inventory_index.prune_missing_files()
        missing_webhooks = self.webhook_index.prune_missing_files()
        if missing_inventory or missing_webhooks:
            events.append(self.audit_logger.append('index_reconciled', {
                'missing_inventory_files': missing_inventory,
                'missing_ship_files': missing_webhooks,
                'detected_via': detected_via,
            }))
        webhook_count = self.webhook_index.sync_tree()
        if webhook_count:
            events.append(self.audit_logger.append('webhooks_indexed', {
                'root_path': str(self.root_path),
                'webhook_count': webhook_count,
                'detected_via': detected_via,
            }))
        for child in sorted(self.root_path.iterdir()):
            if not child.is_dir() or child.name.startswith('.'):
                continue
            registration_event = self.process_directory_created(child, detected_via=detected_via)
            if registration_event is not None:
                events.append(registration_event)
            events.extend(self._scan_folder_contents(child, detected_via=detected_via, event_kind='backfill'))
        return events

    def _scan_folder_contents(self, folder_path: Path, detected_via: str, event_kind: str) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        if not folder_path.exists():
            return events
        for candidate in sorted(folder_path.rglob('*')):
            if candidate.is_dir() or candidate.name.startswith('.'):
                continue
            event = self.process_file_arrival(candidate, detected_via=detected_via, event_kind=event_kind)
            if event is not None:
                events.append(event)
        return events

    def process_directory_created(self, path: Path, detected_via: str = 'filesystem') -> dict[str, Any] | None:
        if not is_direct_child(self.root_path, path):
            return None
        if path.name.startswith('.'):
            return None
        folder = self.config_store.get_folder(path.name)
        if folder is None:
            folder = self._auto_register_folder(path)
            event = self.audit_logger.append('folder_registered', {
                'folder_name': folder.name,
                'folder_path': folder.path,
                'location': folder.location,
                'owner_email': folder.owner_email,
                'detected_via': detected_via,
            })
            self.prompt_provider.notify_local('ship.md folder registered', f'{path.name} @ {folder.location}')
        else:
            event = None
        self._persist_registration_ship_file(path, folder.location, folder.owner_email)
        self._ensure_leaf_ship_files(path)
        self._scan_folder_contents(path, detected_via=detected_via, event_kind='folder_backfill')
        return event

    def process_file_arrival(
        self,
        path: Path,
        source_path: Path | None = None,
        detected_via: str = 'filesystem',
        event_kind: str = 'created',
    ) -> dict[str, Any] | None:
        if self._is_support_path(path):
            return None
        if path.is_dir():
            return None
        if path.name.lower() == 'ship.md':
            webhook_count = self.webhook_index.reindex_file(path, previous_path=source_path)
            folder_name = folder_name_from_path(self.root_path, path.parent)
            folder = self.config_store.get_folder(folder_name) if folder_name else None
            return self.audit_logger.append('ship_updated', {
                'folder_name': folder.name if folder else (folder_name or self.root_path.name),
                'location': folder.location if folder else None,
                'path': str(path),
                'previous_path': str(source_path) if source_path else None,
                'webhook_count': webhook_count,
                'detected_via': detected_via,
            })
        folder = self._ensure_folder_registration(path, detected_via)
        if folder is None:
            return None
        if path.suffix.lower() == '.zip':
            return self._handle_zip_file(folder, path, detected_via=detected_via, event_kind=event_kind)
        return self._route_file(
            folder=folder,
            path=path,
            source_path=source_path,
            detected_via=detected_via,
            event_kind=event_kind,
        )

    def process_file_move(self, source_path: Path, destination_path: Path, detected_via: str = 'filesystem') -> dict[str, Any] | None:
        if self._is_support_path(destination_path):
            return None
        return self.process_file_arrival(destination_path, source_path=source_path, detected_via=detected_via, event_kind='moved')

    def process_manual_move(self, source_path: Path, destination_path: Path, message: str | None = None) -> dict[str, Any] | None:
        folder = self._ensure_folder_registration(source_path, 'manual')
        if folder is None:
            destination_folder = folder_name_from_path(self.root_path, destination_path)
            if destination_folder is None:
                return None
            folder = self.config_store.get_folder(destination_folder)
            if folder is None:
                self.process_directory_created(self.root_path / destination_folder, detected_via='manual')
                folder = self.config_store.get_folder(destination_folder)
            if folder is None:
                return None
        return self._route_file(
            folder=folder,
            path=source_path,
            source_path=source_path,
            detected_via='manual',
            event_kind='manual_move',
            requested_destination=destination_path,
            explicit_message=message,
        )

    def _persist_registration_ship_file(
        self,
        folder_path: Path,
        location: str,
        owner_email: str | None,
        contacts: dict[str, list[str]] | None = None,
    ) -> None:
        ship_path = folder_path / 'ship.md'
        if ship_path.exists():
            text = ship_path.read_text(encoding='utf-8')
        else:
            text = f'# {folder_path.name} ship.md\n'

        context_lines = [
            f'- location: {location}',
            f'- area: {self._default_area_value(folder_path.name)}',
            f'- google_pin: {self._default_google_pin(location)}',
        ]
        if '## Context' not in text:
            text = text.rstrip() + '\n\n## Context\n' + '\n'.join(context_lines) + '\n'
        else:
            for line in context_lines:
                if line not in text:
                    text = text.rstrip() + f'\n{line}\n'

        contact_lines: list[str] = []
        if owner_email:
            contact_lines.append(f'- email: {owner_email}')
        if contacts:
            for email in contacts.get('emails', []):
                line = f'- email: {email}'
                if line not in contact_lines:
                    contact_lines.append(line)
            for whatsapp in contacts.get('whatsapps', []):
                line = f'- whatsapp: {whatsapp}'
                if line not in contact_lines:
                    contact_lines.append(line)
            for call in contacts.get('calls', []):
                line = f'- call: {call}'
                if line not in contact_lines:
                    contact_lines.append(line)

        if contact_lines:
            if '## Contacts' not in text:
                text = text.rstrip() + '\n\n## Contacts\n' + '\n'.join(contact_lines) + '\n'
            else:
                for line in contact_lines:
                    if line not in text:
                        text = text.rstrip() + f'\n{line}\n'

        ship_path.write_text(text.rstrip() + '\n', encoding='utf-8')

    def _ensure_leaf_ship_files(self, top_folder_path: Path) -> None:
        for folder_path in self._iter_leaf_directories(top_folder_path):
            location = self._leaf_location_value(folder_path)
            contacts = self._inherited_contacts(folder_path)
            owner_email = contacts['emails'][0] if contacts.get('emails') else None
            self._persist_registration_ship_file(folder_path, location, owner_email, contacts=contacts)

    def _iter_leaf_directories(self, top_folder_path: Path) -> list[Path]:
        leaf_dirs: list[Path] = []
        for candidate in [top_folder_path, *sorted(top_folder_path.rglob('*'))]:
            if not candidate.is_dir() or candidate.name.startswith('.'):
                continue
            child_dirs = [child for child in candidate.iterdir() if child.is_dir() and not child.name.startswith('.')]
            if not child_dirs:
                leaf_dirs.append(candidate)
        return leaf_dirs

    def _leaf_location_value(self, folder_path: Path) -> str:
        try:
            return folder_path.relative_to(self.root_path).as_posix()
        except ValueError:
            return folder_path.name

    def _inherited_contacts(self, folder_path: Path) -> dict[str, list[str]]:
        current = folder_path.parent
        while True:
            ship_path = current / 'ship.md'
            if ship_path.exists():
                try:
                    document = parse_ship_markdown(ship_path, location=self._leaf_location_value(current))
                    return {
                        'emails': document.emails,
                        'whatsapps': document.whatsapps,
                        'calls': document.calls,
                    }
                except Exception:
                    pass
            if current == self.root_path or current.parent == current:
                break
            current = current.parent
        return {'emails': [], 'whatsapps': [], 'calls': []}

    @staticmethod
    def _default_area_value(folder_name: str) -> str:
        words = folder_name.replace('-', ' ').replace('_', ' ').split()
        pretty = ' '.join(word.capitalize() for word in words) if words else folder_name
        return f'{pretty} Area'

    @staticmethod
    def _default_google_pin(label: str) -> str:
        return f"https://maps.google.com/?q={quote_plus(label.replace('_', ' '))}"

    def _auto_register_folder(self, path: Path) -> FolderRegistration:
        ship_path = path / 'ship.md'
        owner_email = None
        if ship_path.exists():
            try:
                document = parse_ship_markdown(ship_path)
                owner_email = document.emails[0] if document.emails else None
            except Exception:
                owner_email = None
                document = None
        else:
            document = None
        location = document.location if document and document.location else path.name
        return self.config_store.register_folder(path.name, str(path), location, owner_email)

    def _handle_zip_file(self, folder: FolderRegistration, path: Path, detected_via: str, event_kind: str) -> dict[str, Any]:
        extract_dir = path.with_suffix('')
        extract_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, 'r') as archive:
            members = [name for name in archive.namelist() if not name.endswith('/')]
            archive.extractall(extract_dir)
        zip_event = self.audit_logger.append('zip_extracted', {
            'folder_name': folder.name,
            'location': folder.location,
            'zip_path': str(path),
            'extract_dir': str(extract_dir),
            'filenames': members,
            'detected_via': detected_via,
            'event_kind': event_kind,
        })
        last_event: dict[str, Any] = zip_event
        for extracted in sorted(candidate for candidate in extract_dir.rglob('*') if candidate.is_file()):
            routed = self.process_file_arrival(extracted, source_path=path, detected_via='unzipped', event_kind='unzipped')
            if routed is not None:
                last_event = routed
        return last_event

    def _route_file(
        self,
        folder: FolderRegistration,
        path: Path,
        source_path: Path | None,
        detected_via: str,
        event_kind: str,
        requested_destination: Path | None = None,
        explicit_message: str | None = None,
    ) -> dict[str, Any]:
        ship_documents = collect_ship_documents(self.root_path, self.config_store)
        ship_context = build_ship_context_text(ship_documents)
        source_folder = folder_name_from_path(self.root_path, source_path)
        source_registration = self.config_store.get_folder(source_folder) if source_folder else None
        inventory_inference = None
        if path.suffix.lower() in IMAGE_EXTENSIONS and path.exists():
            inventory_inference = self.inference_client.classify(path, folder.name, folder.location, ship_context=ship_context)
        movement_message = explicit_message or self._build_movement_message(path, folder, source_folder, event_kind, detected_via)
        candidate_documents = self._candidate_ships(path.name, ship_documents, requested_destination, inventory_inference)
        observed_event = self.audit_logger.append('file_observed', {
            'event_kind': event_kind,
            'detected_via': detected_via,
            'folder_name': folder.name,
            'folder_path': folder.path,
            'location': folder.location,
            'owner_email': folder.owner_email,
            'file_name': path.name,
            'file_path': str(path),
            'source_path': str(source_path) if source_path else None,
            'source_folder': source_folder,
            'ship_contexts': [document.to_dict() for document in ship_documents],
            'inventory_inference': inventory_inference,
            'movement_message': movement_message,
        })
        if not candidate_documents and requested_destination is None:
            quantities = self._sync_inventory_for_file(path, source_path)
            webhook_results = self._trigger_webhooks(path, source_path, event_kind, detected_via)
            observed_event['payload']['text_inventory'] = [
                {'item_name': item_name, 'quantity': quantity} for item_name, quantity in quantities
            ]
            observed_event['payload']['webhook_results'] = webhook_results
            return observed_event
        plan = self.inference_client.plan_move(
            file_path=path,
            source_folder=source_folder,
            source_location=source_registration.location if source_registration else None,
            ship_documents=ship_documents,
            movement_message=movement_message,
            requested_destination=requested_destination,
            inventory_inference=inventory_inference,
        )
        plan['tools'] = self._ensure_summary_toast(
            tool_calls=plan.get('tools', []),
            file_path=path,
            source_folder=source_folder,
            fallback_folder=folder.name,
            requested_destination=requested_destination,
        )
        location_cfg, selected_ship = self._resolve_target_location(plan, ship_documents, folder)
        tool_results = self.tool_executor.execute(plan.get('tools', []), location_cfg, observed_event['payload'], ship_document=selected_ship)
        final_path = Path(self._extract_final_path(tool_results, requested_destination or path))
        previous_path = source_path if source_path is not None else (path if final_path != path else None)
        quantities = self._sync_inventory_for_file(final_path, previous_path)
        webhook_results = self._trigger_webhooks(final_path, source_path, event_kind, detected_via)
        return self.audit_logger.append('movement_executed', {
            'event_kind': event_kind,
            'detected_via': detected_via,
            'folder_name': folder.name,
            'location': folder.location,
            'file_name': path.name,
            'source_path': str(source_path) if source_path else None,
            'source_folder': source_folder,
            'initial_path': str(path),
            'final_path': str(final_path),
            'movement_message': movement_message,
            'inventory_inference': inventory_inference,
            'text_inventory': [{'item_name': item_name, 'quantity': quantity} for item_name, quantity in quantities],
            'ship_contexts': plan.get('ship_contexts', [document.to_dict() for document in ship_documents]),
            'planned_tools': plan.get('tools', []),
            'tool_results': tool_results,
            'webhook_results': webhook_results,
        })

    def _sync_inventory_for_file(self, file_path: Path, previous_path: Path | None) -> list[tuple[str, int]]:
        folder_name = folder_name_from_path(self.root_path, file_path)
        if folder_name is None:
            if previous_path is not None:
                self.inventory_index.delete_file(previous_path)
            return []
        return self.inventory_index.reindex_file(file_path=file_path, folder_name=folder_name, previous_path=previous_path)

    def _trigger_webhooks(
        self,
        file_path: Path,
        source_path: Path | None,
        event_kind: str,
        detected_via: str,
    ) -> list[dict[str, Any]]:
        if detected_via == 'backfill' or event_kind in {'backfill', 'folder_backfill'}:
            return []
        event = {
            'kind': event_kind,
            'detected_via': detected_via,
            'source': str(source_path) if source_path else None,
            'destination': str(file_path),
            'file_name': file_path.name,
        }
        inventory = self.inventory_index.rows_for_file(file_path)
        return [
            self.webhook_executor.execute(definition, event, inventory)
            for definition in self.webhook_index.applicable_to(file_path)
        ]

    def process_file_deleted(self, path: Path, is_directory: bool = False) -> dict[str, Any] | None:
        if self._is_support_path(path):
            return None
        if is_directory:
            inventory_rows_removed = self.inventory_index.delete_under(path)
            webhook_rows_removed = self.webhook_index.delete_under(path)
            return self.audit_logger.append('directory_deleted', {
                'path': str(path),
                'inventory_rows_removed': inventory_rows_removed,
                'webhook_rows_removed': webhook_rows_removed,
                'detected_via': 'filesystem',
            })
        if path.name.lower() == 'ship.md':
            webhook_rows_removed = self.webhook_index.delete_file(path)
            return self.audit_logger.append('ship_removed', {
                'path': str(path),
                'webhook_rows_removed': webhook_rows_removed,
                'detected_via': 'filesystem',
            })
        inventory_rows_removed = self.inventory_index.delete_file(path)
        return self.audit_logger.append('file_deleted', {
            'path': str(path),
            'inventory_rows_removed': inventory_rows_removed,
            'detected_via': 'filesystem',
        })

    def _is_support_path(self, path: Path) -> bool:
        try:
            path.expanduser().resolve().relative_to(self.support_dir)
            return True
        except ValueError:
            return False

    def _ensure_folder_registration(self, path: Path, detected_via: str) -> FolderRegistration | None:
        folder_name = folder_name_from_path(self.root_path, path)
        if folder_name is None:
            return None
        folder = self.config_store.get_folder(folder_name)
        if folder is None:
            self.process_directory_created(self.root_path / folder_name, detected_via=detected_via)
            folder = self.config_store.get_folder(folder_name)
        return folder

    @staticmethod
    def _candidate_ships(
        file_name: str,
        ship_documents: list[ShipDocument],
        requested_destination: Path | None,
        inventory_inference: dict[str, Any] | None,
    ) -> list[ShipDocument]:
        candidates: list[ShipDocument] = []
        inferred_name = None
        if inventory_inference and isinstance(inventory_inference.get('result'), dict):
            inferred_name = inventory_inference['result'].get('inventory_name')
        for document in ship_documents:
            if requested_destination is not None and Path(document.path).parent.resolve() == requested_destination.parent.resolve():
                candidates.append(document)
                continue
            if document.matches_file_name(file_name):
                candidates.append(document)
                continue
            if inferred_name and document.matches_file_name(str(inferred_name)):
                candidates.append(document)
        unique: list[ShipDocument] = []
        seen: set[str] = set()
        for document in candidates:
            if document.path not in seen:
                seen.add(document.path)
                unique.append(document)
        return unique

    def _resolve_target_location(
        self,
        plan: dict[str, Any],
        ship_documents: list[ShipDocument],
        default_folder: FolderRegistration,
    ) -> tuple[Any, ShipDocument | None]:
        chosen_path = plan.get('chosen_ship_path')
        target_document = None
        if chosen_path:
            for document in ship_documents:
                if document.path == chosen_path:
                    target_document = document
                    break
        if target_document is None:
            for tool_call in plan.get('tools', []):
                if tool_call.get('tool') == 'mv' and tool_call.get('to'):
                    destination_parent = Path(tool_call['to']).expanduser().resolve().parent
                    for document in ship_documents:
                        if Path(document.path).expanduser().resolve().parent == destination_parent:
                            target_document = document
                            break
                if target_document is not None:
                    break
        if target_document and target_document.location:
            return self.config_store.get_location(target_document.location), target_document
        return self.config_store.get_location(default_folder.location), target_document

    def _ensure_summary_toast(
        self,
        tool_calls: list[dict[str, Any]],
        file_path: Path,
        source_folder: str | None,
        fallback_folder: str,
        requested_destination: Path | None,
    ) -> list[dict[str, Any]]:
        planned_final = Path(self._extract_final_path(tool_calls, requested_destination or file_path))
        destination_folder = folder_name_from_path(self.root_path, planned_final) or fallback_folder
        origin_folder = source_folder or fallback_folder
        summary_title = 'ship.md moved'
        summary_message = f'{file_path.name}: {origin_folder} → {destination_folder}'

        updated: list[dict[str, Any]] = []
        has_toast = False
        for tool_call in tool_calls:
            if tool_call.get('tool') == 'showToast':
                patched = dict(tool_call)
                patched['title'] = summary_title
                patched['message'] = summary_message
                updated.append(patched)
                has_toast = True
            else:
                updated.append(tool_call)
        if not has_toast and planned_final != file_path:
            updated.append({'tool': 'showToast', 'title': summary_title, 'message': summary_message})
        return updated

    @staticmethod
    def _extract_final_path(tool_results: list[dict[str, Any]], fallback: Path) -> str:
        for result in tool_results:
            if result.get('tool') == 'mv' and result.get('to'):
                return str(result['to'])
            if result.get('tool') == 'mv' and result.get('destination'):
                return str(result['destination'])
        return str(fallback)

    @staticmethod
    def _build_movement_message(path: Path, folder: FolderRegistration, source_folder: str | None, event_kind: str, detected_via: str) -> str:
        return (
            f'ship.md flow observed {event_kind} for {path.name} in {folder.name} '
            f'(source={source_folder or "unknown"}, location={folder.location}, via={detected_via}).'
        )


def make_watchdog_handler(processor: EventProcessor):
    from watchdog.events import FileSystemEventHandler

    class ShipWatchdogHandler(FileSystemEventHandler):
        def on_created(self, event):
            path = Path(event.src_path)
            if event.is_directory:
                processor.process_directory_created(path)
            else:
                processor.process_file_arrival(path, event_kind='created')

        def on_moved(self, event):
            destination = Path(event.dest_path)
            if event.is_directory:
                if is_direct_child(processor.root_path, destination):
                    processor.process_directory_created(destination)
            else:
                processor.process_file_move(Path(event.src_path), destination)

        def on_modified(self, event):
            path = Path(event.src_path)
            if not event.is_directory and path.name.lower() == 'ship.md':
                processor.process_file_arrival(path, event_kind='updated')

        def on_deleted(self, event):
            processor.process_file_deleted(Path(event.src_path), is_directory=event.is_directory)

    return ShipWatchdogHandler()
