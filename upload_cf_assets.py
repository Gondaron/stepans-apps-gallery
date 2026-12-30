"""Upload static gallery files to Cloudflare Pages via Direct Upload Assets API.

100% Python standard library — no external packages required.
Reads a short-lived scoped upload JWT from --jwt-file and deletes that file
immediately after reading (never prints the token).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

API_BASE = "https://api.cloudflare.com/client/v4"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".json": "application/json",
    ".js": "application/javascript",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
MAX_BATCH_BYTES = 3_500_000
MAX_BATCH_FILES = 5


def collect_public_files(root: Path) -> list[Path]:
    """Return ONLY the public static gallery files to publish."""
    files: list[Path] = []
    for name in ("index.html", "robots.txt", "data/apps.json", "data/gallery-data.js"):
        candidate = root / name
        if candidate.is_file():
            files.append(candidate)

    assets_dir = root / "assets"
    if assets_dir.is_dir():
        for p in sorted(assets_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                files.append(p)
    return files


def cf_post_json(path: str, token: str, payload: object) -> dict:
    url = f"{API_BASE}{path}"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"POST {path} failed with HTTP {exc.code}: {body}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload static gallery assets to Cloudflare Pages.")
    parser.add_argument("--dir", type=Path, default=Path(r"H:\p\apps_gallery"), help="Gallery directory.")
    parser.add_argument("--jwt-file", type=Path, required=True, help="Temp file containing upload JWT (deleted after read).")
    parser.add_argument("--manifest-out", type=Path, required=True, help="Output path for JSON deployment manifest.")
    args = parser.parse_args()

    try:
        token = args.jwt_file.read_text(encoding="utf-8").strip()
    finally:
        try:
            args.jwt_file.unlink()
        except OSError:
            pass

    if not token:
        print("Error: upload JWT was empty.", file=sys.stderr)
        return 1

    root = args.dir.resolve()
    files = collect_public_files(root)
    if not files:
        print(f"Error: no public gallery files found under {root}", file=sys.stderr)
        return 1

    manifest: dict[str, str] = {}
    by_hash: dict[str, tuple[str, str]] = {}  # hash -> (b64, contentType)

    for fp in files:
        rel = fp.relative_to(root).as_posix()
        key = f"/{rel}"
        ext = fp.suffix.lower()
        mime = MIME_TYPES.get(ext, "application/octet-stream")
        raw = fp.read_bytes()
        b64 = base64.b64encode(raw).decode("ascii")
        digest = hashlib.sha256((b64 + ext).encode("ascii")).hexdigest()[:32]
        manifest[key] = digest
        by_hash.setdefault(digest, (b64, mime))

    unique_hashes = sorted(by_hash.keys())
    check_resp = cf_post_json("/pages/assets/check-missing", token, {"hashes": unique_hashes})
    missing_hashes = list(check_resp.get("result") or [])

    uploaded = 0
    if missing_hashes:
        batch: list[dict] = []
        batch_bytes = 0

        def flush_batch() -> None:
            nonlocal batch, batch_bytes, uploaded
            if not batch:
                return
            cf_post_json("/pages/assets/upload", token, batch)
            uploaded += len(batch)
            batch = []
            batch_bytes = 0

        for h in missing_hashes:
            b64, mime = by_hash[h]
            entry_bytes = len(b64) + 128
            if batch and (batch_bytes + entry_bytes > MAX_BATCH_BYTES or len(batch) >= MAX_BATCH_FILES):
                flush_batch()
            batch.append(
                {
                    "key": h,
                    "value": b64,
                    "metadata": {"contentType": mime},
                    "base64": True,
                }
            )
            batch_bytes += entry_bytes
        flush_batch()

    cf_post_json("/pages/assets/upsert-hashes", token, {"hashes": unique_hashes})

    sorted_manifest = {k: manifest[k] for k in sorted(manifest.keys())}
    args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
    args.manifest_out.write_text(json.dumps(sorted_manifest, indent=2), encoding="utf-8")

    skipped = len(unique_hashes) - uploaded
    print(f"Total files: {len(files)}, Uploaded: {uploaded}, Skipped (cached): {skipped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
