from __future__ import annotations

import json
from pathlib import Path

from .models import AppConfig, FolderRegistration, LocationConfig, Subscriber


class ConfigStore:
    def __init__(self, path: Path, default_config: AppConfig):
        self.path = path
        self.default_config = default_config
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> AppConfig:
        if not self.path.exists():
            return self.default_config
        payload = json.loads(self.path.read_text(encoding='utf-8'))
        return AppConfig.from_dict(payload)

    def save(self, config: AppConfig) -> AppConfig:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(config.to_dict(), indent=2), encoding='utf-8')
        return config

    def bootstrap(self) -> AppConfig:
        config = self.load()
        Path(config.root_path).mkdir(parents=True, exist_ok=True)
        Path(config.support_dir).mkdir(parents=True, exist_ok=True)
        return self.save(config)

    def register_folder(self, folder_name: str, folder_path: str, location: str, owner_email: str | None) -> FolderRegistration:
        config = self.load()
        folder = FolderRegistration(name=folder_name, path=folder_path, location=location, owner_email=(owner_email or None))
        config.folders[folder_name] = folder
        location_cfg = config.locations.get(location)
        if location_cfg is None:
            location_cfg = self._default_location(config, location)
            config.locations[location] = location_cfg
        self._ensure_subscriber(location_cfg, owner_email, None, None)
        self.save(config)
        return folder

    def set_location_endpoints(
        self,
        location: str,
        email_endpoint: str | None,
        whatsapp_endpoint: str | None,
        call_endpoint: str | None,
    ) -> LocationConfig:
        config = self.load()
        location_cfg = config.locations.get(location)
        if location_cfg is None:
            location_cfg = self._default_location(config, location)
            config.locations[location] = location_cfg
        if email_endpoint is not None:
            location_cfg.email_endpoint = email_endpoint
        if whatsapp_endpoint is not None:
            location_cfg.whatsapp_endpoint = whatsapp_endpoint
        if call_endpoint is not None:
            location_cfg.call_endpoint = call_endpoint
        self.save(config)
        return location_cfg

    def add_subscriber(
        self,
        location: str,
        email: str | None = None,
        whatsapp: str | None = None,
        phone: str | None = None,
    ) -> LocationConfig:
        config = self.load()
        location_cfg = config.locations.get(location)
        if location_cfg is None:
            location_cfg = self._default_location(config, location)
            config.locations[location] = location_cfg
        self._ensure_subscriber(location_cfg, email, whatsapp, phone)
        self.save(config)
        return location_cfg

    def get_folder(self, folder_name: str) -> FolderRegistration | None:
        return self.load().folders.get(folder_name)

    def get_location(self, location: str) -> LocationConfig | None:
        return self.load().locations.get(location)

    def all(self) -> AppConfig:
        return self.load()

    @staticmethod
    def _default_location(config: AppConfig, location: str) -> LocationConfig:
        return LocationConfig(
            name=location,
            email_endpoint=config.default_email_endpoint,
            whatsapp_endpoint=config.default_whatsapp_endpoint,
            call_endpoint=config.default_call_endpoint,
        )

    @staticmethod
    def _ensure_subscriber(location_cfg: LocationConfig, email: str | None, whatsapp: str | None, phone: str | None) -> None:
        email = (email or '').strip() or None
        whatsapp = (whatsapp or '').strip() or None
        phone = (phone or '').strip() or None
        if not email and not whatsapp and not phone:
            return
        for subscriber in location_cfg.subscribers:
            if subscriber.email == email and subscriber.whatsapp == whatsapp and subscriber.phone == phone:
                return
        location_cfg.subscribers.append(Subscriber(email=email, whatsapp=whatsapp, phone=phone))
