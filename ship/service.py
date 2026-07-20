from __future__ import annotations

import os
import time
from pathlib import Path

from .audit import AuditLogger
from .config_store import ConfigStore
from .dialogs import MacPromptProvider
from .inference import InventoryInferenceClient
from .inventory import InventoryIndex
from .models import AppConfig
from .tools import MovementToolExecutor
from .watcher import EventProcessor, make_watchdog_handler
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
        self.config_store = ConfigStore(support_dir / 'config.json', default_config)
        self.audit_logger = AuditLogger(support_dir / 'audit-trail.json')
        self.inventory_index = InventoryIndex(support_dir / 'inventory.db')
        self.webhook_index = WebhookIndex(support_dir / 'inventory.db', root_path)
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
        return self.config_store.save(config)

    def backfill_existing_state(self) -> list[dict]:
        return self.processor.backfill_tree()

    def manual_move(self, source_path: Path, destination_path: Path, message: str | None = None):
        return self.processor.process_manual_move(Path(source_path), Path(destination_path), message=message)

    def start(self) -> None:
        self.bootstrap()
        self.backfill_existing_state()
        from watchdog.observers import Observer
        handler = make_watchdog_handler(self.processor)
        observer = Observer()
        observer.schedule(handler, str(self.root_path), recursive=True)
        observer.start()
        self.observer = observer
        self.audit_logger.append('service_started', {'root_path': str(self.root_path), 'support_dir': str(self.support_dir)})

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
