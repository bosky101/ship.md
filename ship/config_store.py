from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from .models import AppConfig, FolderRegistration, LocationConfig, Subscriber
from .models import utc_now_iso
from .version import APP_VERSION


class ConfigStore:
    def __init__(self, path: Path, default_config: AppConfig):
        self.path = path
        self.default_config = default_config
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.bootstrap_schema()

    def bootstrap_schema(self) -> None:
        with closing(sqlite3.connect(self.path)) as connection:
            connection.executescript(
                """
                create table if not exists app_config (
                    id integer primary key check (id = 1),
                    root_path text not null,
                    support_dir text not null,
                    default_email_endpoint text,
                    default_whatsapp_endpoint text,
                    default_call_endpoint text,
                    vision_model text not null,
                    app_version text not null,
                    updated_at text not null
                );
                create table if not exists folders (
                    name text primary key,
                    path text not null,
                    location text not null,
                    owner_email text,
                    created_at text not null,
                    status text not null,
                    app_version text not null
                );
                create table if not exists locations (
                    name text primary key,
                    email_endpoint text,
                    whatsapp_endpoint text,
                    call_endpoint text,
                    app_version text not null
                );
                create table if not exists subscribers (
                    id integer primary key autoincrement,
                    location_name text not null,
                    email text,
                    whatsapp text,
                    phone text,
                    app_version text not null,
                    foreign key (location_name) references locations(name) on delete cascade
                );
                """
            )
            connection.commit()

    def has_config(self) -> bool:
        with closing(sqlite3.connect(self.path)) as connection:
            return connection.execute('select 1 from app_config where id = 1').fetchone() is not None

    def load(self) -> AppConfig:
        with closing(sqlite3.connect(self.path)) as connection:
            row = connection.execute(
                'select root_path, support_dir, default_email_endpoint, default_whatsapp_endpoint, '
                'default_call_endpoint, vision_model from app_config where id = 1'
            ).fetchone()
            if row is None:
                return self.default_config
            locations = {
                item[0]: LocationConfig(
                    name=item[0], email_endpoint=item[1], whatsapp_endpoint=item[2], call_endpoint=item[3]
                )
                for item in connection.execute(
                    'select name, email_endpoint, whatsapp_endpoint, call_endpoint from locations order by name'
                )
            }
            for item in connection.execute(
                'select location_name, email, whatsapp, phone from subscribers order by id'
            ):
                if item[0] in locations:
                    locations[item[0]].subscribers.append(Subscriber(email=item[1], whatsapp=item[2], phone=item[3]))
            folders = {
                item[0]: FolderRegistration(
                    name=item[0], path=item[1], location=item[2], owner_email=item[3], created_at=item[4], status=item[5]
                )
                for item in connection.execute(
                    'select name, path, location, owner_email, created_at, status from folders order by name'
                )
            }
        return AppConfig(
            root_path=row[0], support_dir=row[1], default_email_endpoint=row[2],
            default_whatsapp_endpoint=row[3], default_call_endpoint=row[4], vision_model=row[5],
            locations=locations, folders=folders,
        )

    def save(self, config: AppConfig) -> AppConfig:
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute('pragma foreign_keys = on')
            connection.execute(
                """
                insert into app_config(
                    id, root_path, support_dir, default_email_endpoint,
                    default_whatsapp_endpoint, default_call_endpoint,
                    vision_model, app_version, updated_at
                ) values (1, ?, ?, ?, ?, ?, ?, ?, ?)
                on conflict(id) do update set
                    root_path=excluded.root_path, support_dir=excluded.support_dir,
                    default_email_endpoint=excluded.default_email_endpoint,
                    default_whatsapp_endpoint=excluded.default_whatsapp_endpoint,
                    default_call_endpoint=excluded.default_call_endpoint,
                    vision_model=excluded.vision_model, app_version=excluded.app_version,
                    updated_at=excluded.updated_at
                """,
                (config.root_path, config.support_dir, config.default_email_endpoint,
                 config.default_whatsapp_endpoint, config.default_call_endpoint,
                 config.vision_model, APP_VERSION, utc_now_iso()),
            )
            connection.execute('delete from subscribers')
            connection.execute('delete from folders')
            connection.execute('delete from locations')
            for location in config.locations.values():
                connection.execute(
                    'insert into locations values (?, ?, ?, ?, ?)',
                    (location.name, location.email_endpoint, location.whatsapp_endpoint,
                     location.call_endpoint, APP_VERSION),
                )
                for subscriber in location.subscribers:
                    connection.execute(
                        'insert into subscribers(location_name, email, whatsapp, phone, app_version) values (?, ?, ?, ?, ?)',
                        (location.name, subscriber.email, subscriber.whatsapp, subscriber.phone, APP_VERSION),
                    )
            for folder in config.folders.values():
                connection.execute(
                    'insert into folders values (?, ?, ?, ?, ?, ?, ?)',
                    (folder.name, folder.path, folder.location, folder.owner_email,
                     folder.created_at, folder.status, APP_VERSION),
                )
            connection.commit()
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
