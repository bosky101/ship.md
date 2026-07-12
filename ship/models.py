from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class Subscriber:
    email: str | None = None
    whatsapp: str | None = None
    phone: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {'email': self.email, 'whatsapp': self.whatsapp, 'phone': self.phone}

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> 'Subscriber':
        return cls(
            email=payload.get('email'),
            whatsapp=payload.get('whatsapp'),
            phone=payload.get('phone'),
        )


@dataclass
class LocationConfig:
    name: str
    email_endpoint: str | None = None
    whatsapp_endpoint: str | None = None
    call_endpoint: str | None = None
    subscribers: list[Subscriber] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'email_endpoint': self.email_endpoint,
            'whatsapp_endpoint': self.whatsapp_endpoint,
            'call_endpoint': self.call_endpoint,
            'subscribers': [subscriber.to_dict() for subscriber in self.subscribers],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> 'LocationConfig':
        return cls(
            name=payload['name'],
            email_endpoint=payload.get('email_endpoint'),
            whatsapp_endpoint=payload.get('whatsapp_endpoint'),
            call_endpoint=payload.get('call_endpoint'),
            subscribers=[Subscriber.from_dict(item) for item in payload.get('subscribers', [])],
        )


@dataclass
class FolderRegistration:
    name: str
    path: str
    location: str
    owner_email: str | None = None
    created_at: str = field(default_factory=utc_now_iso)
    status: str = 'active'

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> 'FolderRegistration':
        return cls(**payload)


@dataclass
class AppConfig:
    root_path: str
    support_dir: str
    default_email_endpoint: str | None = None
    default_whatsapp_endpoint: str | None = None
    default_call_endpoint: str | None = None
    vision_model: str = 'anthropic/claude-sonnet-5'
    locations: dict[str, LocationConfig] = field(default_factory=dict)
    folders: dict[str, FolderRegistration] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            'root_path': self.root_path,
            'support_dir': self.support_dir,
            'default_email_endpoint': self.default_email_endpoint,
            'default_whatsapp_endpoint': self.default_whatsapp_endpoint,
            'default_call_endpoint': self.default_call_endpoint,
            'vision_model': self.vision_model,
            'locations': {name: location.to_dict() for name, location in self.locations.items()},
            'folders': {name: folder.to_dict() for name, folder in self.folders.items()},
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> 'AppConfig':
        return cls(
            root_path=payload['root_path'],
            support_dir=payload['support_dir'],
            default_email_endpoint=payload.get('default_email_endpoint'),
            default_whatsapp_endpoint=payload.get('default_whatsapp_endpoint'),
            default_call_endpoint=payload.get('default_call_endpoint'),
            vision_model=payload.get('vision_model', 'anthropic/claude-sonnet-5'),
            locations={name: LocationConfig.from_dict(item) for name, item in payload.get('locations', {}).items()},
            folders={name: FolderRegistration.from_dict(item) for name, item in payload.get('folders', {}).items()},
        )
