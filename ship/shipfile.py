from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
PHONE_RE = re.compile(r'\+?[0-9][0-9()\- ]{6,}[0-9]')
NORMALIZE_RE = re.compile(r'[^a-z0-9]+')


@dataclass
class ShipDocument:
    path: str
    folder_name: str
    location: str | None
    inventory_items: list[str]
    emails: list[str]
    whatsapps: list[str]
    calls: list[str]
    raw_text: str

    def matches_file_name(self, file_name: str) -> bool:
        file_tokens = {normalize_token(Path(file_name).stem), normalize_token(Path(file_name).name)}
        for item in self.inventory_items:
            token = normalize_token(item)
            if not token:
                continue
            if any(token in candidate or candidate in token for candidate in file_tokens if candidate):
                return True
        return False

    def to_dict(self) -> dict:
        return {
            'path': self.path,
            'folder_name': self.folder_name,
            'location': self.location,
            'inventory_items': self.inventory_items,
            'emails': self.emails,
            'whatsapps': self.whatsapps,
            'calls': self.calls,
            'raw_text': self.raw_text,
        }


def normalize_token(value: str) -> str:
    return NORMALIZE_RE.sub('', value.lower())


def parse_ship_markdown(path: Path, location: str | None = None) -> ShipDocument:
    raw_text = path.read_text(encoding='utf-8')
    inventory_items: list[str] = []
    emails: list[str] = []
    whatsapps: list[str] = []
    calls: list[str] = []
    detected_location: str | None = None
    section: str | None = None

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        lower = line.lower()
        if lower.startswith('#'):
            header = lower.lstrip('#').strip()
            if 'inventory' in header or 'item' in header:
                section = 'inventory'
            elif 'contact' in header:
                section = 'contacts'
            elif 'context' in header:
                section = 'context'
            else:
                section = None
            continue
        if not line:
            continue
        if section == 'context' and line.lstrip('-').strip().lower().startswith('location:'):
            value = line.lstrip('-').strip().split(':', 1)[1].strip()
            if value:
                detected_location = value
        if section == 'inventory' and (line.startswith('-') or line.startswith('*')):
            inventory_items.append(line[1:].strip())
            continue
        if section == 'contacts' or any(token in lower for token in ('email:', 'whatsapp:', 'call:', 'phone:')):
            if 'email:' in lower:
                emails.extend(EMAIL_RE.findall(line))
            if 'whatsapp:' in lower:
                whatsapps.extend(PHONE_RE.findall(line))
            if 'call:' in lower or 'phone:' in lower:
                calls.extend(PHONE_RE.findall(line))

    if not emails:
        emails.extend(EMAIL_RE.findall(raw_text))

    return ShipDocument(
        path=str(path),
        folder_name=path.parent.name,
        location=location or detected_location,
        inventory_items=dedupe(inventory_items),
        emails=dedupe(emails),
        whatsapps=dedupe([value.strip() for value in whatsapps]),
        calls=dedupe([value.strip() for value in calls]),
        raw_text=raw_text,
    )


def collect_ship_documents(root_path: Path, config_store) -> list[ShipDocument]:
    root = root_path.expanduser()
    documents: list[ShipDocument] = []
    for ship_path in sorted(root.rglob('ship.md')):
        folder_name = ship_path.parent.name
        folder = config_store.get_folder(folder_name)
        location = folder.location if folder is not None else None
        documents.append(parse_ship_markdown(ship_path, location=location))
    return documents


def build_ship_context_text(documents: Iterable[ShipDocument]) -> str:
    chunks = []
    for document in documents:
        chunks.append(
            f"[ship.md path={document.path} folder={document.folder_name} location={document.location}]\n{document.raw_text.strip()}"
        )
    return "\n\n".join(chunks)


def find_matching_ship(documents: list[ShipDocument], file_name: str, requested_destination: Path | None = None) -> ShipDocument | None:
    if requested_destination is not None:
        for document in documents:
            if Path(document.path).parent.resolve() == requested_destination.parent.resolve():
                return document
    for document in documents:
        if document.matches_file_name(file_name):
            return document
    return documents[0] if len(documents) == 1 else None


def dedupe(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            ordered.append(value)
    return ordered
