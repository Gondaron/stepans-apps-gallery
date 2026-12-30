"""Scan apps under H:\\p, sync Microsoft Store screenshots, and emit static gallery data.

100% Python standard library — no .venv or external packages required.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import struct
from datetime import datetime, timezone
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
SCREENSHOT_REL_DIRS = (
    "docs/screenshots",
    "store/screenshots",
    "screenshots",
    "store_screenshots",
    "assets/screenshots",
)
IGNORED_TOP_DIRS = {
    "_antigravity",
    "apps_gallery",
    "venv",
    ".venv",
    "models_tts",
    "__pycache__",
}


def natural_key(text: str) -> list[object]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def get_image_size(path: Path) -> tuple[int, int]:
    """Read (width, height) from PNG, JPEG, or WEBP headers using stdlib only."""
    try:
        with open(path, "rb") as fh:
            header = fh.read(32)
            if len(header) >= 24 and header[:8] == b"\x89PNG\r\n\x1a\n" and header[12:16] == b"IHDR":
                w, h = struct.unpack(">II", header[16:24])
                return int(w), int(h)
            if header[:4] == b"RIFF" and header[8:12] == b"WEBP" and len(header) >= 30:
                chunk = header[12:16]
                if chunk == b"VP8X":
                    w = 1 + int.from_bytes(header[24:27], "little")
                    h = 1 + int.from_bytes(header[27:30], "little")
                    return w, h
                if chunk == b"VP8L":
                    b0, b1, b2, b3 = header[21], header[22], header[23], header[24]
                    w = 1 + (((b1 & 0x3F) << 8) | b0)
                    h = 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
                    return w, h
                if chunk == b"VP8 ":
                    w, h = struct.unpack("<HH", header[26:30])
                    return w & 0x3FFF, h & 0x3FFF
            if header[:2] == b"\xff\xd8":
                fh.seek(2)
                while True:
                    marker_prefix = fh.read(1)
                    if not marker_prefix:
                        break
                    if marker_prefix != b"\xff":
                        continue
                    marker = fh.read(1)
                    while marker == b"\xff":
                        marker = fh.read(1)
                    if not marker:
                        break
                    m_code = marker[0]
                    if m_code in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                        fh.read(3)
                        h, w = struct.unpack(">HH", fh.read(4))
                        return int(w), int(h)
                    if m_code in (0xD8, 0xD9):
                        continue
                    seg_len_bytes = fh.read(2)
                    if len(seg_len_bytes) < 2:
                        break
                    seg_len = struct.unpack(">H", seg_len_bytes)[0]
                    fh.seek(seg_len - 2, 1)
    except OSError:
        pass
    return 0, 0


def strip_markdown(text: str) -> str:
    s = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", text)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"\*([^*]+)\*", r"\1", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def clean_title(raw_title: str) -> str:
    title = strip_markdown(raw_title)
    title = re.sub(
        r"\s*[—–-]\s*(?:User Manual|Uživatelský manuál|Manual|Manuál)\s*(?:\((?:EN|CS|CZ)\))?\s*$",
        "",
        title,
        flags=re.IGNORECASE,
    )
    return title.strip()


def extract_md_info(path: Path) -> tuple[str, str]:
    """Return (title, first_summary_paragraph) from a Markdown file."""
    if not path.is_file():
        return "", ""
    try:
        content = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return "", ""

    title = ""
    lines = content.splitlines()
    for line in lines:
        if line.startswith("# "):
            title = clean_title(line[2:].strip())
            break

    # Collect clean paragraph blocks (ignore headings, images, quotes, tables, version lines, code blocks)
    in_code = False
    para_lines: list[str] = []
    paragraphs: list[str] = []
    for raw in lines:
        line = raw.strip()
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if not line:
            if para_lines:
                paragraphs.append(" ".join(para_lines))
                para_lines = []
            continue
        if (
            line.startswith("#")
            or line.startswith(">")
            or line.startswith("![")
            or line.startswith("|")
            or line.startswith("---")
            or line.startswith("- ")
            or line.startswith("* ")
            or re.match(r"^(?:Version|Verze)\s*:", line, re.IGNORECASE)
        ):
            if para_lines:
                paragraphs.append(" ".join(para_lines))
                para_lines = []
            continue
        para_lines.append(line)
    if para_lines:
        paragraphs.append(" ".join(para_lines))

    desc = ""
    for p in paragraphs:
        cleaned = strip_markdown(p)
        if len(cleaned) >= 25:
            desc = cleaned
            break

    if len(desc) > 440:
        head = desc[:440]
        sent_end = max(head.rfind(". "), head.rfind("! "), head.rfind("? "))
        if sent_end >= 120:
            desc = head[: sent_end + 1].strip()
        else:
            cut = desc[:437].rsplit(" ", 1)[0]
            desc = f"{cut}..."
    return title, desc


def human_caption_from_filename(filename: str) -> str:
    stem = Path(filename).stem
    stem = re.sub(r"^\d+[\s._-]+", "", stem)
    tokens = [t for t in re.split(r"[_-]+", stem) if t]
    if not tokens:
        return Path(filename).stem

    acronyms = {
        "en": "(EN)",
        "cs": "(CS)",
        "cz": "(CS)",
        "srt": "SRT",
        "gpu": "GPU",
        "ai": "AI",
        "vhs": "VHS",
        "bpm": "BPM",
        "wav": "WAV",
        "flac": "FLAC",
        "osd": "OSD",
        "tts": "TTS",
        "rtx": "RTX",
    }
    out: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if low in acronyms:
            out.append(acronyms[low])
        elif low in ("and", "or", "for", "of", "to"):
            out.append(low)
        else:
            out.append(tok.capitalize())
    return " ".join(out)


def find_screenshot_dir(app_dir: Path) -> tuple[Path | None, list[Path]]:
    for rel in SCREENSHOT_REL_DIRS:
        cand = app_dir / rel
        if not cand.is_dir():
            continue
        imgs = sorted(
            [p for p in cand.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS],
            key=lambda p: natural_key(p.name),
        )
        if imgs:
            return cand, imgs
    return None, []


def load_override(app_dir: Path) -> dict:
    ov_path = app_dir / "gallery.json"
    if not ov_path.is_file():
        return {}
    try:
        data = json.loads(ov_path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def prettify_folder_name(name: str) -> str:
    cleaned = re.sub(r"[_-]+", " ", name).strip()
    return " ".join(w.capitalize() for w in cleaned.split())


def build_gallery(root_dir: Path, out_dir: Path) -> dict:
    assets_root = out_dir / "assets"
    data_dir = out_dir / "data"
    assets_root.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)

    apps: list[dict] = []
    skipped: list[str] = []
    active_slugs: set[str] = set()

    for entry in sorted(root_dir.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir():
            continue
        name = entry.name
        if name.startswith(".") or name.startswith("_") or name.lower() in IGNORED_TOP_DIRS:
            continue

        shot_dir, images = find_screenshot_dir(entry)
        if not images or shot_dir is None:
            skipped.append(name)
            continue

        slug = re.sub(r"[^a-z0-9_-]+", "_", name.lower()).strip("_")
        active_slugs.add(slug)

        override = load_override(entry)
        en_title, en_desc = extract_md_info(entry / "MANUAL_EN.md")
        rd_title, rd_desc = extract_md_info(entry / "README.md")
        cs_title, cs_desc = extract_md_info(entry / "MANUAL_CS.md")

        title = str(override.get("title") or en_title or rd_title or cs_title or prettify_folder_name(name))
        description_en = str(override.get("description_en") or en_desc or rd_desc or cs_desc or "")
        description_cs = str(override.get("description_cs") or cs_desc or description_en or "")
        caption_overrides = override.get("captions") if isinstance(override.get("captions"), dict) else {}

        dest_dir = assets_root / slug
        dest_dir.mkdir(parents=True, exist_ok=True)
        expected_files: set[str] = set()
        shots_meta: list[dict] = []

        for img_path in images:
            expected_files.add(img_path.name)
            dst_path = dest_dir / img_path.name
            if not dst_path.is_file() or file_sha256(img_path) != file_sha256(dst_path):
                shutil.copy2(img_path, dst_path)

            w, h = get_image_size(img_path)
            raw_cap = caption_overrides.get(img_path.name)
            if isinstance(raw_cap, dict):
                cap_en = str(raw_cap.get("en") or human_caption_from_filename(img_path.name))
                cap_cs = str(raw_cap.get("cs") or cap_en)
            elif isinstance(raw_cap, str) and raw_cap.strip():
                cap_en = raw_cap.strip()
                cap_cs = raw_cap.strip()
            else:
                cap_en = human_caption_from_filename(img_path.name)
                cap_cs = cap_en

            shots_meta.append(
                {
                    "filename": img_path.name,
                    "path": f"assets/{slug}/{img_path.name}",
                    "caption_en": cap_en,
                    "caption_cs": cap_cs,
                    "width": w,
                    "height": h,
                    "size_kb": max(1, round(img_path.stat().st_size / 1024)),
                }
            )

        # Remove stale images no longer present in the source app folder
        for old_file in list(dest_dir.iterdir()):
            if old_file.is_file() and old_file.name not in expected_files:
                old_file.unlink()
            elif old_file.is_dir():
                shutil.rmtree(old_file, ignore_errors=True)

        apps.append(
            {
                "id": slug,
                "folder": name,
                "title": title,
                "description_en": description_en,
                "description_cs": description_cs,
                "source_dir": str(shot_dir.relative_to(entry)).replace("\\", "/"),
                "screenshots": shots_meta,
            }
        )

    # Remove stale app asset directories for removed apps
    for existing in list(assets_root.iterdir()):
        if existing.is_dir() and existing.name not in active_slugs:
            shutil.rmtree(existing, ignore_errors=True)

    apps.sort(key=lambda a: a["title"].lower())
    total_shots = sum(len(a["screenshots"]) for a in apps)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "app_count": len(apps),
        "screenshot_count": total_shots,
        "skipped_no_screenshots": sorted(skipped, key=str.lower),
        "apps": apps,
    }

    (data_dir / "apps.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    (data_dir / "gallery-data.js").write_text(
        "window.GALLERY_DATA = " + json.dumps(payload, indent=2, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build static Microsoft Store screenshot gallery.")
    parser.add_argument("--root", type=Path, default=Path(r"H:\p"), help="Root folder containing app directories.")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent, help="Gallery repo directory.")
    args = parser.parse_args()

    payload = build_gallery(args.root, args.out)
    print(f"Included apps: {payload['app_count']} ({payload['screenshot_count']} screenshots total)")
    for app in payload["apps"]:
        print(f"  - {app['title']} [{app['folder']}]: {len(app['screenshots'])} screenshots ({app['source_dir']})")
    if payload["skipped_no_screenshots"]:
        print("Skipped (no screenshots yet): " + ", ".join(payload["skipped_no_screenshots"]))
    print(f"Generated at: {payload['generated_at']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
