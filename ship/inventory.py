from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from pathlib import Path

from .models import utc_now_iso

TEXT_EXTENSIONS = {'.txt', '.md', '.csv', '.log', '.rtf'}
QUANTITY_RE = re.compile(r'(?<!\d)(\d+)\s+([a-zA-Z][a-zA-Z0-9_-]*)')


class InventoryIndex:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.bootstrap()

    def bootstrap(self) -> None:
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute(
                """
                create table if not exists inventory_index (
                    folder_name text not null,
                    item_name text not null,
                    quantity integer not null,
                    source_file text not null,
                    updated_at text not null,
                    primary key (source_file, item_name)
                )
                """
            )
            connection.execute(
                'create index if not exists idx_inventory_folder_item on inventory_index(folder_name, item_name)'
            )
            connection.commit()

    def reindex_file(self, file_path: Path, folder_name: str, previous_path: Path | None = None) -> list[tuple[str, int]]:
        file_path = Path(file_path)
        previous_path = Path(previous_path) if previous_path is not None else None
        quantities = self.extract_quantities(file_path)
        with closing(sqlite3.connect(self.db_path)) as connection:
            if previous_path is not None and str(previous_path) != str(file_path):
                connection.execute('delete from inventory_index where source_file = ?', (str(previous_path),))
            connection.execute('delete from inventory_index where source_file = ?', (str(file_path),))
            for item_name, quantity in quantities:
                connection.execute(
                    'insert into inventory_index(folder_name, item_name, quantity, source_file, updated_at) values (?, ?, ?, ?, ?)',
                    (folder_name, item_name, quantity, str(file_path), utc_now_iso()),
                )
            connection.commit()
        return quantities

    def delete_file(self, file_path: Path) -> None:
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute('delete from inventory_index where source_file = ?', (str(file_path),))
            connection.commit()

    def rows_for_file(self, file_path: Path) -> list[dict[str, int | str]]:
        with closing(sqlite3.connect(self.db_path)) as connection:
            rows = connection.execute(
                'select item_name, quantity from inventory_index where source_file = ? order by item_name',
                (str(file_path),),
            ).fetchall()
        return [{'item_name': row[0], 'quantity': row[1]} for row in rows]

    def extract_quantities(self, file_path: Path) -> list[tuple[str, int]]:
        if not self.is_text_file(file_path):
            return []
        try:
            content = file_path.read_text(encoding='utf-8')
        except Exception:
            return []
        quantities: list[tuple[str, int]] = []
        seen: set[tuple[str, int]] = set()
        for raw_quantity, raw_item in QUANTITY_RE.findall(content.lower()):
            item_name = raw_item.strip('.,;:!?')
            pair = (item_name, int(raw_quantity))
            if pair not in seen:
                seen.add(pair)
                quantities.append(pair)
        return quantities

    @staticmethod
    def is_text_file(file_path: Path) -> bool:
        if file_path.suffix.lower() in TEXT_EXTENSIONS:
            return True
        try:
            file_path.read_text(encoding='utf-8')
            return True
        except Exception:
            return False
