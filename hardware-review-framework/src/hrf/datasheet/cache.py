"""Datasheet cache management.

Stores downloaded PDFs in cache/datasheets/ and maintains an index
in a local SQLite database for fast lookups.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional


@dataclass
class CachedDatasheet:
    lcsc_id: str
    url: str
    file_path: str
    downloaded_at: str
    text_extracted: bool = False


class DatasheetCache:
    """Manages local cache of datasheet PDFs and their extracted text."""

    def __init__(self, cache_dir: str | Path = "cache/datasheets"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._db_path = self.cache_dir / "index.db"
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(str(self._db_path))
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS datasheets (
                lcsc_id TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                file_path TEXT NOT NULL,
                downloaded_at TEXT NOT NULL,
                text_extracted INTEGER DEFAULT 0
            )
        """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS datasheet_texts (
                lcsc_id TEXT PRIMARY KEY,
                text_content TEXT NOT NULL,
                extracted_at TEXT NOT NULL
            )
        """
        )
        conn.commit()
        conn.close()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def get(self, lcsc_id: str) -> Optional[CachedDatasheet]:
        conn = self._conn()
        cur = conn.execute(
            "SELECT * FROM datasheets WHERE lcsc_id = ?", (lcsc_id,)
        )
        row = cur.fetchone()
        conn.close()
        if row:
            return CachedDatasheet(
                lcsc_id=row["lcsc_id"],
                url=row["url"],
                file_path=row["file_path"],
                downloaded_at=row["downloaded_at"],
                text_extracted=bool(row["text_extracted"]),
            )
        return None

    def put(
        self,
        lcsc_id: str,
        url: str,
        file_path: str,
    ):
        conn = self._conn()
        conn.execute(
            """
            INSERT OR REPLACE INTO datasheets (lcsc_id, url, file_path, downloaded_at, text_extracted)
            VALUES (?, ?, ?, ?, 0)
            """,
            (lcsc_id, url, file_path, datetime.now().isoformat()),
        )
        conn.commit()
        conn.close()

    def mark_text_extracted(self, lcsc_id: str):
        conn = self._conn()
        conn.execute(
            "UPDATE datasheets SET text_extracted = 1 WHERE lcsc_id = ?",
            (lcsc_id,),
        )
        conn.commit()
        conn.close()

    def store_text(self, lcsc_id: str, text: str):
        conn = self._conn()
        conn.execute(
            """
            INSERT OR REPLACE INTO datasheet_texts (lcsc_id, text_content, extracted_at)
            VALUES (?, ?, ?)
            """,
            (lcsc_id, text, datetime.now().isoformat()),
        )
        conn.commit()
        conn.close()
        self.mark_text_extracted(lcsc_id)

    def get_text(self, lcsc_id: str) -> Optional[str]:
        conn = self._conn()
        cur = conn.execute(
            "SELECT text_content FROM datasheet_texts WHERE lcsc_id = ?",
            (lcsc_id,),
        )
        row = cur.fetchone()
        conn.close()
        return row["text_content"] if row else None

    def list_all(self) -> list[CachedDatasheet]:
        conn = self._conn()
        cur = conn.execute("SELECT * FROM datasheets ORDER BY downloaded_at DESC")
        rows = cur.fetchall()
        conn.close()
        return [
            CachedDatasheet(
                lcsc_id=r["lcsc_id"],
                url=r["url"],
                file_path=r["file_path"],
                downloaded_at=r["downloaded_at"],
                text_extracted=bool(r["text_extracted"]),
            )
            for r in rows
        ]

    def get_stats(self) -> dict:
        conn = self._conn()
        cur = conn.execute("SELECT COUNT(*) as c FROM datasheets")
        total = cur.fetchone()["c"]
        cur = conn.execute(
            "SELECT COUNT(*) as c FROM datasheets WHERE text_extracted = 1"
        )
        with_text = cur.fetchone()["c"]
        conn.close()
        return {"total": total, "with_text": with_text}
