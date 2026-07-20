from __future__ import annotations

import os
import shutil
import time
import zipfile
from pathlib import Path

from .audit import AuditLogger
from .assets import demo_seed_archive_path, spanish_jersey_seed_path
from .config_store import ConfigStore
from .dialogs import MacPromptProvider
from .inference import InventoryInferenceClient
from .inventory import InventoryIndex
from .models import AppConfig
from .tools import MovementToolExecutor
from .watcher import EventProcessor, folder_name_from_path, make_watchdog_handler
from .webhooks import WebhookExecutor, WebhookIndex


class ShipService:
    def __init__(self, root_path: Path, support_dir: Path, prompt_provider=None):
        root_path = root_path.expanduser()
        support_dir = support_dir.expanduser()
        default_config = AppConfig(
            root_path=str(root_path),
            support_dir=str(support_dir),
            default_email_endpoint=os.environ.get('SHIP_EMAIL_ENDPOINT') or os.environ.get('CP_EMAIL_ENDPOINT'),
            default_whatsapp_endpoint=os.environ.get('SHIP_WHATSAPP_ENDPOINT') or os.environ.get('CP_WHATSAPP_ENDPOINT'),
            default_call_endpoint=os.environ.get('SHIP_CALL_ENDPOINT') or os.environ.get('CP_CALL_ENDPOINT'),
            vision_model=os.environ.get('SHIP_VISION_MODEL') or os.environ.get('CP_VISION_MODEL') or 'anthropic/claude-sonnet-5',
        )
        self.root_path = root_path
        self.support_dir = support_dir
        self.prompt_provider = prompt_provider or MacPromptProvider()
        database_path = support_dir / 'inventory.db'
        self.config_store = ConfigStore(database_path, default_config)
        self._needs_initial_index = not self.config_store.has_config()
        self._initialized_this_bootstrap = False
        self.audit_logger = AuditLogger(database_path)
        self.inventory_index = InventoryIndex(database_path)
        self.webhook_index = WebhookIndex(database_path, root_path)
        self.inference_client = InventoryInferenceClient(model=default_config.vision_model)
        self.tool_executor = MovementToolExecutor(
            prompt_provider=self.prompt_provider,
            audit_logger=self.audit_logger,
        )
        self.processor = EventProcessor(
            root_path=root_path,
            config_store=self.config_store,
            audit_logger=self.audit_logger,
            prompt_provider=self.prompt_provider,
            inference_client=self.inference_client,
            tool_executor=self.tool_executor,
            inventory_index=self.inventory_index,
            webhook_index=self.webhook_index,
            webhook_executor=WebhookExecutor(self.audit_logger),
        )
        self.observer = None

    def bootstrap(self) -> AppConfig:
        self.inventory_index.bootstrap()
        config = self.config_store.load()
        config.root_path = str(self.root_path)
        config.support_dir = str(self.support_dir)
        self.root_path.mkdir(parents=True, exist_ok=True)
        self.support_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_seed_files()
        config = self.config_store.save(config)
        self._initialized_this_bootstrap = self._needs_initial_index
        if self._needs_initial_index:
            self._initialize_database_from_filesystem()
            self._needs_initial_index = False
            config = self.config_store.load()
        return config

    def _ensure_seed_files(self) -> None:
        if self.root_path.resolve() == Path('~/ship').expanduser().resolve():
            archive_path = demo_seed_archive_path()
            if archive_path.is_file():
                with zipfile.ZipFile(archive_path) as archive:
                    for info in archive.infolist():
                        member = Path(info.filename)
                        if info.is_dir() or member.is_absolute() or '..' in member.parts:
                            continue
                        destination = self.root_path / member
                        if destination.exists():
                            continue
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        with archive.open(info) as source, destination.open('wb') as target:
                            shutil.copyfileobj(source, target)
        destination = self.root_path / 'spanish-jersey.txt'
        source = spanish_jersey_seed_path()
        if not destination.exists() and source.is_file():
            shutil.copyfile(source, destination)

    def _initialize_database_from_filesystem(self) -> None:
        """Build canonical runtime state without generating events or invoking actions."""
        self.inventory_index.clear()
        self.webhook_index.clear()
        for child in sorted(self.root_path.iterdir()):
            if child.is_dir() and not child.name.startswith('.'):
                self.processor._auto_register_folder(child)
        for path in sorted(self.root_path.rglob('*')):
            if not path.is_file() or path.name.startswith('.') or self.processor._is_support_path(path):
                continue
            if path.name.lower() == 'ship.md':
                self.webhook_index.reindex_file(path)
                continue
            folder_name = folder_name_from_path(self.root_path, path)
            if folder_name is not None:
                self.inventory_index.reindex_file(path, folder_name)

    def backfill_existing_state(self) -> list[dict]:
        return self.processor.backfill_tree()

    def manual_move(self, source_path: Path, destination_path: Path, message: str | None = None):
        return self.processor.process_manual_move(Path(source_path), Path(destination_path), message=message)

    def start(self) -> None:
        self.bootstrap()
        initial_start = self._initialized_this_bootstrap
        if not initial_start:
            self.backfill_existing_state()
        from watchdog.observers import Observer
        handler = make_watchdog_handler(self.processor)
        observer = Observer()
        observer.schedule(handler, str(self.root_path), recursive=True)
        observer.start()
        self.observer = observer
        if not initial_start:
            self.audit_logger.append('service_started', {
                'root_path': str(self.root_path), 'support_dir': str(self.support_dir)
            })

    def stop(self) -> None:
        if self.observer is not None:
            self.observer.stop()
            self.observer.join(timeout=5)
            self.audit_logger.append('service_stopped', {'root_path': str(self.root_path)})
            self.observer = None

    def run_forever(self) -> None:
        self.start()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            self.stop()


def default_paths() -> tuple[Path, Path]:
    root = Path(os.environ.get('SHIP_ROOT_PATH') or os.environ.get('CP_ROOT_PATH') or '~/ship').expanduser()
    support_override = os.environ.get('SHIP_SUPPORT_DIR') or os.environ.get('CP_SUPPORT_DIR')
    support = Path(support_override).expanduser() if support_override else root / '.ship'
    return root, support


def build_service(root_path: Path | str | None = None, support_dir: Path | str | None = None, prompt_provider=None) -> ShipService:
    default_root, default_support = default_paths()
    resolved_root = Path(root_path).expanduser() if root_path is not None else default_root
    if support_dir is not None:
        resolved_support = Path(support_dir).expanduser()
    elif os.environ.get('SHIP_SUPPORT_DIR') or os.environ.get('CP_SUPPORT_DIR'):
        resolved_support = default_support
    else:
        resolved_support = resolved_root / '.ship'
    return ShipService(resolved_root, resolved_support, prompt_provider=prompt_provider)
