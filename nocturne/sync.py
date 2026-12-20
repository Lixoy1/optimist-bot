"""Polite, allowlisted source polling with human-reviewed knowledge updates."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser
from typing import Any, Awaitable, Callable

import aiohttp

from .store import SQLiteStore

log = logging.getLogger(__name__)

ALLOWED_HOSTS = {
    "gameofvampires.com",
    "www.gameofvampires.com",
    "gameofvampirestwilightsun.fandom.com",
    "apps.apple.com",
    "ranzo.ru",
    "www.ranzo.ru",
}
MAX_SOURCE_BYTES = 2_000_000
MAX_REDIRECTS = 5
SOURCE_FAILURE_RETRY_HOURS = 6
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
MAX_SOURCE_CHARS = 200_000
MIN_USEFUL_CHARS = 250
FETCH_TIMEOUT = aiohttp.ClientTimeout(total=22, connect=7)


@dataclass(frozen=True)
class FetchResult:
    status: str
    title: str = ""
    body: str = ""
    published_at: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    content_hash: str | None = None
    final_url: str | None = None
    error: str | None = None


class _VisibleTextParser(HTMLParser):
    """Small standard-library extractor; no third-party parser is required."""

    SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "footer", "form"}
    BREAK_TAGS = {"p", "div", "article", "main", "section", "h1", "h2", "h3", "li", "br"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0
        self.title_depth = 0
        self.title_parts: list[str] = []
        self.metadata: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.casefold(): (value or "").strip() for key, value in attrs}
        if tag in self.SKIP_TAGS:
            self.skip_depth += 1
            return
        if tag == "title":
            self.title_depth += 1
        if tag == "meta":
            key = (
                values.get("property")
                or values.get("name")
                or values.get("itemprop")
                or ""
            ).casefold()
            value = values.get("content", "")
            if key and value:
                self.metadata[key] = value[:500]
        if self.skip_depth == 0 and tag in self.BREAK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP_TAGS and self.skip_depth:
            self.skip_depth -= 1
            return
        if tag == "title" and self.title_depth:
            self.title_depth -= 1
        if self.skip_depth == 0 and tag in self.BREAK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.title_depth:
            self.title_parts.append(data)
        if self.skip_depth == 0:
            self.parts.append(data)

    def result(self) -> tuple[str, str, str | None]:
        title = " ".join(" ".join(self.title_parts).split())
        title = self.metadata.get("og:title") or self.metadata.get("twitter:title") or title
        published = (
            self.metadata.get("article:published_time")
            or self.metadata.get("datepublished")
            or self.metadata.get("date")
            or self.metadata.get("pubdate")
        )
        text = unescape("".join(self.parts))
        lines = []
        for line in text.splitlines():
            cleaned = re.sub(r"\s+", " ", line).strip()
            if cleaned and (not lines or cleaned != lines[-1]):
                lines.append(cleaned)
        body = "\n".join(lines)
        return title[:300], body[:MAX_SOURCE_CHARS], published


class GuideSyncEngine:
    """Fetch only explicitly enabled, allowlisted URLs and stage changes for review."""

    def __init__(
        self,
        store: SQLiteStore,
        sources: list[dict[str, Any]],
        *,
        interval_hours: int = 24,
    ) -> None:
        self.store = store
        self.sources = []
        self.policy_blocked_sources: list[str] = []
        for source in sources:
            if not isinstance(source, dict) or source.get("sync_enabled") is not True:
                continue
            # Canonical registry entries must explicitly permit automated polling.
            # Older legacy entries had no sync_policy; keep their previous review-queue
            # behavior for compatibility, but never treat manual/unknown policies as pollable.
            policy = str(source.get("sync_policy") or "stage_for_admin_approval").casefold()
            if policy != "stage_for_admin_approval":
                self.policy_blocked_sources.append(str(source.get("id") or source.get("source_id") or "unknown"))
                continue
            self.sources.append(source)
        self.interval_hours = max(6, min(168, int(interval_hours)))
        self._stop = asyncio.Event()
        self._robots_cache: dict[str, tuple[float, RobotFileParser]] = {}

    @staticmethod
    def _allowed_url(url: str) -> bool:
        try:
            parsed = urlparse(url)
            host = (parsed.hostname or "").casefold()
            return (
                parsed.scheme == "https"
                and not parsed.username
                and not parsed.password
                and any(host == allowed for allowed in ALLOWED_HOSTS)
            )
        except ValueError:
            return False

    @staticmethod
    def _extract_html(raw: str) -> tuple[str, str, str | None]:
        parser = _VisibleTextParser()
        parser.feed(raw)
        parser.close()
        return parser.result()


    @staticmethod
    def _robots_parser(robots_text: str, robots_url: str) -> RobotFileParser:
        parser = RobotFileParser()
        parser.set_url(robots_url)
        parser.parse((robots_text or "").splitlines())
        return parser

    async def _robots_allowed(
        self, url: str, session: aiohttp.ClientSession
    ) -> tuple[bool, str | None]:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        cached = self._robots_cache.get(origin)
        if cached and cached[0] > time.time():
            return cached[1].can_fetch("NOCTURNE-Guide-Sync", url), None

        request_url = f"{origin}/robots.txt"
        try:
            for redirect_count in range(MAX_REDIRECTS + 1):
                if not self._allowed_url(request_url):
                    return False, "robots.txt URL is not on the HTTPS allowlist."
                async with session.get(
                    request_url,
                    headers={"User-Agent": "NOCTURNE-Guide-Sync/1.0"},
                    allow_redirects=False,
                ) as response:
                    response_url = str(response.url)
                    if not self._allowed_url(response_url):
                        return False, "robots.txt response URL left the HTTPS allowlist."
                    if response.status in REDIRECT_STATUSES:
                        location = response.headers.get("Location")
                        if not location:
                            return False, "robots.txt redirect has no Location header."
                        target_url = urljoin(response_url, location)
                        if not self._allowed_url(target_url):
                            return False, "robots.txt redirect target is outside the HTTPS allowlist."
                    else:
                        if response.status == 404:
                            parser = self._robots_parser("", response_url)
                        elif response.status == 200:
                            raw = await response.content.read(128_000)
                            text = raw.decode(response.charset or "utf-8", errors="replace")
                            parser = self._robots_parser(text, response_url)
                        else:
                            return False, f"robots.txt returned HTTP {response.status}; refusing to fetch."
                        break

                if response.status in REDIRECT_STATUSES:
                    if redirect_count >= MAX_REDIRECTS:
                        return False, "robots.txt exceeded the redirect limit."
                    request_url = target_url
            else:
                return False, "robots.txt exceeded the redirect limit."

            self._robots_cache[origin] = (time.time() + 24 * 3600, parser)
            if not parser.can_fetch("NOCTURNE-Guide-Sync", url):
                return False, "robots.txt disallows this URL."
            return True, None
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError) as exc:
            return False, f"Could not verify robots.txt: {type(exc).__name__}."

    async def _fetch(self, source: dict[str, Any], session: aiohttp.ClientSession) -> FetchResult:
        source_id = str(source.get("id") or "")
        url = str(source.get("url") or "")
        if not source_id or not self._allowed_url(url):
            return FetchResult(status="blocked", error="Source URL is not on the HTTPS allowlist.")

        robots_ok, robots_error = await self._robots_allowed(url, session)
        if not robots_ok:
            return FetchResult(status="robots_blocked", error=robots_error or "robots.txt blocked the request.")

        state = self.store.get_sync_source_state(source_id) or {}
        headers = {
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1",
            "User-Agent": "NOCTURNE-Guide-Sync/1.0 (polite, allowlisted reference fetcher)",
        }
        if state.get("etag"):
            headers["If-None-Match"] = str(state["etag"])
        if state.get("last_modified"):
            headers["If-Modified-Since"] = str(state["last_modified"])

        request_url = url
        try:
            for redirect_count in range(MAX_REDIRECTS + 1):
                if not self._allowed_url(request_url):
                    return FetchResult(
                        status="blocked",
                        final_url=request_url,
                        error="Request URL is not on the HTTPS allowlist.",
                    )
                redirect_target = None
                async with session.get(
                    request_url,
                    headers=headers,
                    allow_redirects=False,
                ) as response:
                    final_url = str(response.url)
                    if not self._allowed_url(final_url):
                        return FetchResult(
                            status="blocked",
                            final_url=final_url,
                            error="Response URL is outside the HTTPS allowlist.",
                        )
                    if response.status in REDIRECT_STATUSES:
                        location = response.headers.get("Location")
                        if not location:
                            return FetchResult(
                                status="http_error",
                                final_url=final_url,
                                error=f"HTTP {response.status} without a Location header.",
                            )
                        redirect_target = urljoin(final_url, location)
                        if not self._allowed_url(redirect_target):
                            return FetchResult(
                                status="blocked",
                                final_url=redirect_target,
                                error="Redirect target is outside the HTTPS allowlist.",
                            )
                    else:
                        etag = response.headers.get("ETag")
                        last_modified = response.headers.get("Last-Modified")
                        if response.status == 304:
                            return FetchResult(
                                status="unchanged",
                                etag=etag,
                                last_modified=last_modified,
                                content_hash=state.get("last_content_hash"),
                                final_url=final_url,
                            )
                        if response.status != 200:
                            return FetchResult(
                                status="http_error",
                                etag=etag,
                                last_modified=last_modified,
                                final_url=final_url,
                                error=f"HTTP {response.status}",
                            )
                        content_type = response.headers.get("Content-Type", "").casefold()
                        if not any(
                            accepted in content_type
                            for accepted in ("text/html", "application/xhtml+xml", "text/plain")
                        ):
                            return FetchResult(
                                status="unsupported_content",
                                final_url=final_url,
                                error=f"Unsupported Content-Type: {content_type or 'unknown'}",
                            )
                        if response.content_length and response.content_length > MAX_SOURCE_BYTES:
                            return FetchResult(status="too_large", error="Source exceeds the 2 MB limit.")

                        raw = bytearray()
                        async for chunk in response.content.iter_chunked(32 * 1024):
                            raw.extend(chunk)
                            if len(raw) > MAX_SOURCE_BYTES:
                                return FetchResult(status="too_large", error="Source exceeds the 2 MB limit.")
                        encoding = response.charset or "utf-8"
                        try:
                            decoded = bytes(raw).decode(encoding, errors="replace")
                        except LookupError:
                            decoded = bytes(raw).decode("utf-8", errors="replace")

                        if "text/plain" in content_type:
                            title = str(source.get("title") or source_id)
                            body = decoded[:MAX_SOURCE_CHARS]
                            published = None
                        else:
                            title, body, published = self._extract_html(decoded)
                            title = title or str(source.get("title") or source_id)

                        body = body.strip()
                        if len(body) < MIN_USEFUL_CHARS:
                            return FetchResult(
                                status="empty_or_blocked",
                                final_url=final_url,
                                error="Could not extract enough visible text; page may be blocked or script-rendered.",
                            )
                        digest = hashlib.sha256(
                            (title.strip() + "\n" + body).encode("utf-8")
                        ).hexdigest()
                        return FetchResult(
                            status="changed",
                            title=title,
                            body=body,
                            published_at=published,
                            etag=etag,
                            last_modified=last_modified,
                            content_hash=digest,
                            final_url=final_url,
                        )

                if redirect_target:
                    if redirect_count >= MAX_REDIRECTS:
                        return FetchResult(
                            status="blocked",
                            final_url=redirect_target,
                            error="Source exceeded the redirect limit.",
                        )
                    robots_ok, robots_error = await self._robots_allowed(redirect_target, session)
                    if not robots_ok:
                        return FetchResult(
                            status="robots_blocked",
                            final_url=redirect_target,
                            error=robots_error or "robots.txt blocked the redirected URL.",
                        )
                    request_url = redirect_target
            return FetchResult(
                status="blocked",
                final_url=request_url,
                error="Source exceeded the redirect limit.",
            )
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError) as exc:
            return FetchResult(status="error", error=f"{type(exc).__name__}: {exc}"[:500])

    async def check_all(self, *, force: bool = False) -> dict[str, Any]:
        summary: dict[str, Any] = {
            "checked": 0,
            "unchanged": 0,
            "staged": 0,
            "skipped": 0,
            "errors": [],
            "candidates": [],
        }
        now = time.time()
        async with aiohttp.ClientSession(timeout=FETCH_TIMEOUT) as session:
            for source in self.sources:
                source_id = str(source.get("id") or "")
                url = str(source.get("url") or "")
                state = self.store.get_sync_source_state(source_id) or {}
                interval = max(
                    6,
                    min(720, int(source.get("sync_interval_hours") or self.interval_hours)),
                )
                checked_at = float(state.get("last_checked_at") or 0)
                last_status = str(state.get("last_status") or "")
                last_error = state.get("last_error")
                previous_check_failed = bool(last_error) or (
                    bool(last_status)
                    and last_status not in {"unchanged", "candidate_staged", "duplicate"}
                )
                effective_interval = (
                    min(interval, SOURCE_FAILURE_RETRY_HOURS)
                    if previous_check_failed else interval
                )
                if not force and checked_at and now - checked_at < effective_interval * 3600:
                    summary["skipped"] += 1
                    continue

                result = await self._fetch(source, session)
                summary["checked"] += 1
                status = result.status
                if status in {"unchanged"}:
                    self.store.update_sync_source_state(
                        source_id,
                        url,
                        etag=result.etag,
                        last_modified=result.last_modified,
                        status="unchanged",
                        checked_at=now,
                    )
                    summary["unchanged"] += 1
                elif status == "changed" and result.content_hash:
                    if result.content_hash == state.get("last_content_hash"):
                        self.store.update_sync_source_state(
                            source_id,
                            url,
                            etag=result.etag,
                            last_modified=result.last_modified,
                            content_hash=result.content_hash,
                            status="unchanged",
                            checked_at=now,
                        )
                        summary["unchanged"] += 1
                    else:
                        candidate_id, created = self.store.stage_knowledge_candidate(
                            source_id=source_id,
                            source_url=result.final_url or url,
                            title=result.title or str(source.get("title") or source_id),
                            body=result.body,
                            content_hash=result.content_hash,
                            source_type=str(source.get("source_type") or "unknown"),
                            trust=str(source.get("trust") or "unverified"),
                            published_at=result.published_at or result.last_modified,
                            fetched_at=now,
                        )
                        self.store.update_sync_source_state(
                            source_id,
                            url,
                            etag=result.etag,
                            last_modified=result.last_modified,
                            content_hash=result.content_hash,
                            status="candidate_staged" if created else "duplicate",
                            checked_at=now,
                        )
                        if created:
                            summary["staged"] += 1
                            summary["candidates"].append({
                                "id": candidate_id,
                                "source_id": source_id,
                                "title": result.title,
                            })
                else:
                    message = f"{source_id}: {result.status}: {result.error or 'unknown error'}"
                    self.store.update_sync_source_state(
                        source_id,
                        url,
                        etag=result.etag,
                        last_modified=result.last_modified,
                        status=result.status,
                        error=result.error,
                        checked_at=now,
                    )
                    summary["errors"].append(message)
                    log.warning("Guide sync failed: %s", message)
                # Be polite to the sites and avoid bursty traffic.
                await asyncio.sleep(1.2)
        return summary

    async def run_forever(
        self,
        *,
        run_on_start: bool = True,
        on_result: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    ) -> None:
        self._stop.clear()

        async def run_cycle(label: str) -> None:
            try:
                summary = await self.check_all()
                if on_result:
                    try:
                        await on_result(summary)
                    except Exception:
                        log.exception("Guide sync result callback failed")
            except Exception:
                log.exception("%s guide sync failed", label)

        if run_on_start:
            await run_cycle("Initial")
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.interval_hours * 3600)
            except asyncio.TimeoutError:
                await run_cycle("Scheduled")

    def stop(self) -> None:
        self._stop.set()
