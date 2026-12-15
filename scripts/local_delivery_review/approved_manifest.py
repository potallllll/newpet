"""Read an externally approved NewPet handoff manifest, never the candidate's expectations."""
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat

REVISION = "75f051d0fba8456160112dbb0cc626d79ea4f333"
SCHEMA = "newpet-local-delivery/1"
PAGE_CHECKS = 118
INVENTORY_KEYS = ("source", "server", "mini", "source_index", "server_index", "mini_index",
                  "start", "review", "sums", "r32", "index",
                  "local_backend", "local_gates", "local_mini")
RECEIPT_KEYS = ("local_backend", "local_gates", "local_mini", "local_page_note")
MAX_PIN_BYTES = 128 * 1024 * 1024
MAX_RECEIPT_BYTES = MAX_MANIFEST_BYTES = 65536
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
DEVICE = re.compile(r"(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)", re.IGNORECASE)


class Rejected(Exception):
    """Static diagnostics only; callers must not serialize exception details from inputs."""


def need(condition, code):
    if not condition:
        raise Rejected(code)


def is_sha256(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None and value != "0" * 64


def plain(path, folder):
    meta = path.lstat()
    need(not stat.S_ISLNK(meta.st_mode) and
         not getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT, "link")
    need((stat.S_ISDIR if folder else stat.S_ISREG)(meta.st_mode), "file_type")
    return meta


def local_path(raw):
    need(isinstance(raw, (str, Path)), "local_absolute_path")
    path = Path(raw)
    need(path.is_absolute() and ".." not in path.parts and
         not str(raw).startswith(("//", "\\")), "local_absolute_path")
    if os.name == "nt":
        import ctypes
        need(len(path.drive) == 2 and path.drive[1] == ":" and
             not any(":" in part for part in path.parts[1:]), "local_drive")
        # The Windows check does not claim to detect nonlocal POSIX mounts.
        need(ctypes.windll.kernel32.GetDriveTypeW(path.anchor) in (2, 3), "local_drive")
    return path


def check_components(path, folder):
    for item in reversed(path.parents):
        plain(item, True)
    return plain(path, folder)


def relative_parts(raw):
    need(isinstance(raw, str) and len(raw) <= 500, "manifest_path")
    parts = raw.split("/")
    need(all(part not in ("", ".", "..") and part.strip() == part and not part.endswith(".")
             and not any(c in '\\:*?"<>|' or ord(c) < 32 or ord(c) == 127 for c in part)
             and not DEVICE.match(part) for part in parts), "manifest_path")
    return parts


def unique_members(pairs):
    obj = {}
    for key, value in pairs:
        need(key not in obj, "manifest_duplicate")
        obj[key] = value
    return obj


def parse_manifest(raw):
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_members)
    need(type(obj) is dict and set(obj) == {"schema", "revision", "snapshot_date", "server_jar_sha256",
                                           "page_summary_marker", "files"}, "manifest_fields")
    need(obj["schema"] == SCHEMA and obj["revision"] == REVISION, "manifest_revision")
    snapshot = obj["snapshot_date"]
    need(isinstance(snapshot, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", snapshot) is not None
         and date.fromisoformat(snapshot).isoformat() == snapshot, "manifest_date")
    need(is_sha256(obj["server_jar_sha256"]), "manifest_jar_digest")
    marker = obj["page_summary_marker"]
    need(isinstance(marker, str) and 16 <= len(marker) <= 512
         and marker.startswith(f"{PAGE_CHECKS} ")
         and all(c.isprintable() for c in marker), "manifest_page_summary")
    rows = obj["files"]
    need(type(rows) is dict and set(rows) == set(INVENTORY_KEYS + RECEIPT_KEYS), "manifest_file_keys")
    files, paths = {}, set()
    for key, entry in rows.items():
        need(type(entry) is dict and set(entry) == {"path", "bytes", "sha256"}, "manifest_file_fields")
        relative, length, expected = entry["path"], entry["bytes"], entry["sha256"]
        parts = relative_parts(relative)
        casefolded = tuple(part.casefold() for part in parts)
        need(casefolded not in paths, "manifest_duplicate_path")
        limit = MAX_RECEIPT_BYTES if key in RECEIPT_KEYS else MAX_PIN_BYTES
        need(type(length) is int and 0 < length <= limit and is_sha256(expected), "manifest_pin")
        files[key] = (relative, length, expected)
        paths.add(casefolded)
    return files, obj["server_jar_sha256"], snapshot, marker


def load_manifest(raw_root, manifest_path, expected_sha256):
    need(manifest_path is not None and expected_sha256 is not None, "manifest_required")
    need(is_sha256(expected_sha256), "manifest_expected_digest")
    root, path = local_path(raw_root), local_path(manifest_path)
    need(path != root and not path.is_relative_to(root), "manifest_inside_input")
    checkout = Path(__file__).resolve().parents[2]
    need(not path.is_relative_to(checkout), "manifest_inside_checkout")
    meta = check_components(path, False)
    need(0 < meta.st_size <= MAX_MANIFEST_BYTES, "manifest_size")
    with path.open("rb") as handle:
        raw = handle.read(MAX_MANIFEST_BYTES + 1)
    need(len(raw) == meta.st_size and sha256(raw).hexdigest() == expected_sha256, "manifest_digest")
    files, jar, day, marker = parse_manifest(raw)
    check_components(root, True)
    return root, files, jar, day, marker


def pinned(root, pin):
    relative, length, expected = pin
    path = root.joinpath(*relative_parts(relative))
    need(check_components(path, False).st_size == length, "length")
    with path.open("rb") as handle:
        data = handle.read(length + 1)
    need(len(data) == length and sha256(data).hexdigest() == expected, "digest")
    return data
