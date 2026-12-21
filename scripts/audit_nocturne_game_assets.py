"""Read-only integrity audit for NOCTURNE's pinned game-image catalogue.

The audit compares the static catalogue paths with the immutable Git tree snapshot.
It does not download images, alter the catalogue, or claim that a public image is
licensed for redistribution.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR_NAME = "nocturne/data"
ASSET_MANIFEST_NAME = "game_asset_manifest.json"
CATALOGUE_MANIFEST_NAME = "catalogue_manifest.json"
CATALOGUE_FILES = (
    "items.json",
    "wardens.json",
    "lovers.json",
    "warden_promotes.json",
    "conclave_levels.json",
    "courtyard_levels.json",
    "lover_presence_levels.json",
)
ALLOWED_CATEGORIES = {"items", "wardens", "lovers", "skins"}
ALLOWED_SUFFIXES = {".webp", ".png", ".jpg", ".jpeg"}
GIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"Required audit input is missing: {path}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read valid UTF-8 JSON from {path}: {exc}") from exc


def _normalise_icon_path(value: str) -> str:
    """Return a repository-relative icon path or raise ValueError."""
    raw = value.strip().replace("\\", "/")
    prefix = "assets/icons/"
    if raw.startswith(prefix):
        relative = raw[len(prefix):]
    else:
        relative = raw
    path = PurePosixPath(relative)
    if (
        not relative
        or path.is_absolute()
        or any(part in {"", ".", ".."} for part in path.parts)
        or len(path.parts) < 2
        or path.parts[0] not in ALLOWED_CATEGORIES
        or path.suffix.casefold() not in ALLOWED_SUFFIXES
    ):
        raise ValueError(f"Unsafe or unsupported icon_path: {value!r}")
    return prefix + path.as_posix()


def _collect_icon_references(value: Any, source_name: str, references: Counter[str], errors: list[str]) -> None:
    if isinstance(value, list):
        for item in value:
            _collect_icon_references(item, source_name, references, errors)
        return
    if not isinstance(value, dict):
        return

    for key, child in value.items():
        if isinstance(key, str) and key.startswith("icon_path"):
            if child is None or child == "":
                continue
            if not isinstance(child, str):
                errors.append(f"{source_name}: {key} must be a string, got {type(child).__name__}")
            else:
                try:
                    references[_normalise_icon_path(child)] += 1
                except ValueError as exc:
                    errors.append(f"{source_name}: {exc}")
        _collect_icon_references(child, source_name, references, errors)


def audit_game_assets(repository_root: str | Path = REPOSITORY_ROOT) -> dict[str, Any]:
    """Audit catalogue references against the pinned source-image manifest."""
    root = Path(repository_root).expanduser().resolve()
    data_dir = root / DATA_DIR_NAME
    errors: list[str] = []
    references: Counter[str] = Counter()

    try:
        catalogue_manifest = _read_json(data_dir / CATALOGUE_MANIFEST_NAME)
        asset_manifest = _read_json(data_dir / ASSET_MANIFEST_NAME)
    except ValueError as exc:
        return {"ok": False, "errors": [str(exc)]}

    source = asset_manifest.get("source") or {}
    catalogue_source = catalogue_manifest.get("data_source") or {}
    source_commit = str(source.get("commit") or "")
    source_repository = str(source.get("repository") or "")
    if asset_manifest.get("schema_version") != "nocturne-game-assets/1":
        errors.append("Unsupported game asset manifest schema_version")
    if not GIT_SHA_RE.fullmatch(source_commit):
        errors.append("Asset manifest source.commit must be a 40-character Git SHA")
    if source_commit != str(catalogue_source.get("ref") or ""):
        errors.append("Asset manifest source.commit does not match catalogue_manifest.data_source.ref")
    if source_repository.rstrip("/") != str(catalogue_source.get("repository") or "").rstrip("/"):
        errors.append("Asset manifest source.repository does not match catalogue_manifest.data_source.repository")

    asset_rows = asset_manifest.get("assets")
    if not isinstance(asset_rows, list):
        asset_rows = []
        errors.append("Asset manifest assets must be a list")

    asset_by_path: dict[str, dict[str, Any]] = {}
    actual_category_counts: Counter[str] = Counter()
    duplicate_manifest_paths: list[str] = []
    for index, row in enumerate(asset_rows):
        if not isinstance(row, dict):
            errors.append(f"Asset manifest entry {index} must be an object")
            continue
        path = row.get("path")
        if not isinstance(path, str):
            errors.append(f"Asset manifest entry {index} has no string path")
            continue
        try:
            normalised = _normalise_icon_path(path.removeprefix("assets/icons/"))
        except ValueError as exc:
            errors.append(f"Asset manifest entry {index}: {exc}")
            continue
        if normalised in asset_by_path:
            duplicate_manifest_paths.append(normalised)
            continue
        category = normalised.split("/")[2]
        if row.get("category") != category:
            errors.append(f"{normalised}: category field does not match its path")
        blob_sha = str(row.get("git_blob_sha") or "")
        if not GIT_SHA_RE.fullmatch(blob_sha):
            errors.append(f"{normalised}: git_blob_sha must be a 40-character Git SHA")
        size_bytes = row.get("size_bytes")
        if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or size_bytes <= 0:
            errors.append(f"{normalised}: size_bytes must be a positive integer")
        asset_by_path[normalised] = row
        actual_category_counts[category] += 1

    if duplicate_manifest_paths:
        errors.append("Duplicate paths in asset manifest: " + ", ".join(sorted(set(duplicate_manifest_paths))[:12]))
    if asset_manifest.get("total_assets") != len(asset_by_path):
        errors.append("Asset manifest total_assets does not match its unique path count")

    declared_counts = {
        str(key): value
        for key, value in (catalogue_manifest.get("images") or {}).items()
        if key in ALLOWED_CATEGORIES
    }
    manifest_counts = asset_manifest.get("category_counts") or {}
    if dict(sorted(actual_category_counts.items())) != dict(sorted(manifest_counts.items())):
        errors.append("Asset manifest category_counts do not match its entries")
    if dict(sorted(actual_category_counts.items())) != dict(sorted(declared_counts.items())):
        errors.append("Pinned asset counts do not match catalogue_manifest.images")

    for filename in CATALOGUE_FILES:
        path = data_dir / filename
        try:
            document = _read_json(path)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        _collect_icon_references(document, filename, references, errors)

    referenced_paths = set(references)
    available_paths = set(asset_by_path)
    missing_assets = sorted(referenced_paths - available_paths)
    unreferenced_assets = sorted(available_paths - referenced_paths)
    if missing_assets:
        errors.append(f"{len(missing_assets)} catalogue icon paths are absent from the pinned asset manifest")
    if unreferenced_assets:
        errors.append(f"{len(unreferenced_assets)} pinned assets are not referenced by the audited catalogue files")

    reference_category_counts = Counter(path.split("/")[2] for path in referenced_paths)
    return {
        "ok": not errors,
        "source_repository": source_repository,
        "source_commit": source_commit,
        "source_generated_on": source.get("generated_on"),
        "asset_count": len(asset_by_path),
        "asset_category_counts": dict(sorted(actual_category_counts.items())),
        "catalogue_icon_reference_occurrences": sum(references.values()),
        "unique_catalogue_icon_paths": len(referenced_paths),
        "unique_referenced_category_counts": dict(sorted(reference_category_counts.items())),
        "duplicate_catalogue_references": sum(references.values()) - len(referenced_paths),
        "missing_assets": missing_assets,
        "unreferenced_assets": unreferenced_assets,
        "duplicate_manifest_paths": sorted(set(duplicate_manifest_paths)),
        "errors": errors,
        "scope_note": (
            "Checks JSON icon_path references against a pinned Git tree manifest. "
            "It does not fetch/decode image bytes or assess redistribution rights."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only audit of NOCTURNE's pinned game-image catalogue")
    parser.add_argument("--root", type=Path, default=REPOSITORY_ROOT, help="Repository root (defaults to this checkout)")
    parser.add_argument("--json", action="store_true", help="Print the full machine-readable report")
    args = parser.parse_args(argv)
    report = audit_game_assets(args.root)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"NOCTURNE asset audit: {'PASS' if report['ok'] else 'FAIL'}")
        print(f"Assets: {report.get('asset_count', 0)}; unique catalogue references: {report.get('unique_catalogue_icon_paths', 0)}")
        print(f"Source commit: {report.get('source_commit', 'unknown')}")
        for key in ("missing_assets", "unreferenced_assets", "errors"):
            values = report.get(key) or []
            if values:
                print(f"{key}: {values[:12]}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
