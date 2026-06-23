"""Datasheet fetcher - downloads datasheet PDFs from LCSC and manufacturer URLs."""

import hashlib
import re
from pathlib import Path
from typing import Optional

import httpx

from .cache import DatasheetCache

DEFAULT_TIMEOUT = 30.0
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

# LCSC part number pattern
LCSC_PART_RE = re.compile(r"(C\d{4,})")


class DatasheetFetcher:
    """Downloads and caches datasheet PDFs.

    Resolution strategy:
    1. atta.szlcsc.com URLs -> direct PDF download
    2. item.szlcsc.com / lcsc.com URLs -> fetch HTML page -> extract actual PDF URL -> download
    3. Other URLs (TI, etc) -> try direct download
    """

    def __init__(self, cache: DatasheetCache):
        self.cache = cache
        self._client = httpx.Client(
            timeout=DEFAULT_TIMEOUT,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )

    def close(self):
        self._client.close()

    def _extract_lcsc_id(self, url: str) -> str:
        """Extract cache key (LCSC part number or URL hash) from a URL."""
        m = LCSC_PART_RE.search(url)
        if m:
            return m.group(1)
        return hashlib.md5(url.encode()).hexdigest()[:16]

    def _resolve_lcsc_url(self, url: str) -> Optional[str]:
        """Fetch LCSC HTML page and extract the actual datasheet PDF URL.

        LCSC pages embed the real PDF URL as:
            https://datasheet.lcsc.com/datasheet/pdf/<hash>.pdf
        """
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            html = resp.text
            m = re.search(
                r"datasheet\.lcsc\.com/datasheet/pdf/[a-f0-9]+\.pdf",
                html,
            )
            if m:
                return f"https://{m.group(0)}"
            return None
        except httpx.HTTPError:
            return None

    def fetch(
        self,
        url: str,
        force: bool = False,
        lcsc_part: Optional[str] = None,
    ) -> Optional[Path]:
        """Download a datasheet PDF and cache it locally.

        Args:
            url: Datasheet URL (LCSC, TI, etc.)
            force: Re-download even if cached
            lcsc_part: Optional LCSC part number (e.g., "C84681") for URL resolution.

        Returns path to cached file, or None on failure.
        """
        lcsc_id = lcsc_part if lcsc_part else self._extract_lcsc_id(url)

        # Check cache
        if not force:
            cached = self.cache.get(lcsc_id)
            if cached:
                cached_path = Path(cached.file_path)
                if cached_path.exists():
                    return cached_path

        url = url.strip()
        data: Optional[bytes] = None
        content_type: str = ""

        try:
            # Strategy 1: atta.szlcsc.com direct PDF
            if "atta.szlcsc.com" in url:
                resp = self._client.get(url)
                resp.raise_for_status()
                content_type = resp.headers.get("content-type", "")
                if "pdf" in content_type:
                    data = resp.content

            # Strategy 2: lcsc.com or item.szlcsc.com HTML page -> extract PDF URL
            elif "lcsc.com" in url or "szlcsc.com" in url:
                pdf_url = self._resolve_lcsc_url(url)
                if not pdf_url:
                    # Use lcsc_part to try www.lcsc.com
                    lcsc_part_candidate = lcsc_part or self._extract_lcsc_id(url)
                    if lcsc_part_candidate.startswith("C"):
                        pdf_url = self._resolve_lcsc_url(
                            f"https://www.lcsc.com/datasheet/{lcsc_part_candidate}.pdf"
                        )
                if pdf_url:
                    resp = self._client.get(pdf_url)
                    resp.raise_for_status()
                    content_type = resp.headers.get("content-type", "")
                    if "pdf" in content_type:
                        data = resp.content

            # Strategy 3: Try direct download, then attempt lcsc.com resolution
            else:
                resp = self._client.get(url)
                resp.raise_for_status()
                content_type = resp.headers.get("content-type", "")
                if "pdf" in content_type:
                    data = resp.content
                elif "html" in content_type:
                    # Might be a TI redirect page
                    pdf_url = self._resolve_lcsc_url(url)
                    if pdf_url:
                        resp = self._client.get(pdf_url)
                        resp.raise_for_status()
                        if "pdf" in resp.headers.get("content-type", ""):
                            data = resp.content

            if data is None:
                return None

            file_path = self.cache.cache_dir / f"{lcsc_id}.pdf"
            file_path.write_bytes(data)
            self.cache.put(lcsc_id, url, str(file_path))
            return file_path

        except (httpx.HTTPError, httpx.TimeoutException) as e:
            return None
