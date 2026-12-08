from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Literal

ActionMode = Literal["move", "copy"]
NamingMode = Literal["extension", "category"]
DateMode = Literal["none", "year", "year_month"]
ConflictMode = Literal["rename", "skip", "overwrite"]


CATEGORY_MAP: dict[str, str] = {
    # Imágenes
    "jpg": "Imagenes",
    "jpeg": "Imagenes",
    "png": "Imagenes",
    "gif": "Imagenes",
    "bmp": "Imagenes",
    "webp": "Imagenes",
    "svg": "Imagenes",
    "heic": "Imagenes",
    "tif": "Imagenes",
    "tiff": "Imagenes",
    "ico": "Imagenes",
    # Documentos
    "pdf": "Documentos",
    "doc": "Documentos",
    "docx": "Documentos",
    "odt": "Documentos",
    "rtf": "Documentos",
    "txt": "Documentos",
    "md": "Documentos",
    # Hojas de cálculo
    "xls": "Hojas_de_calculo",
    "xlsx": "Hojas_de_calculo",
    "ods": "Hojas_de_calculo",
    "csv": "Hojas_de_calculo",
    "tsv": "Hojas_de_calculo",
    # Presentaciones
    "ppt": "Presentaciones",
    "pptx": "Presentaciones",
    "odp": "Presentaciones",
    # Audio
    "mp3": "Audio",
    "wav": "Audio",
    "flac": "Audio",
    "ogg": "Audio",
    "m4a": "Audio",
    "aac": "Audio",
    "opus": "Audio",
    # Video
    "mp4": "Video",
    "mkv": "Video",
    "avi": "Video",
    "mov": "Video",
    "wmv": "Video",
    "webm": "Video",
    "flv": "Video",
    # Comprimidos
    "zip": "Comprimidos",
    "rar": "Comprimidos",
    "7z": "Comprimidos",
    "tar": "Comprimidos",
    "gz": "Comprimidos",
    "bz2": "Comprimidos",
    "xz": "Comprimidos",
    "tgz": "Comprimidos",
    "iso": "Comprimidos",
    # Código
    "py": "Codigo",
    "js": "Codigo",
    "ts": "Codigo",
    "jsx": "Codigo",
    "tsx": "Codigo",
    "html": "Codigo",
    "css": "Codigo",
    "java": "Codigo",
    "c": "Codigo",
    "cpp": "Codigo",
    "rs": "Codigo",
    "go": "Codigo",
    "sh": "Codigo",
    "json": "Codigo",
    "xml": "Codigo",
    "yaml": "Codigo",
    "yml": "Codigo",
    "sql": "Codigo",
    # Ejecutables / paquetes
    "exe": "Ejecutables",
    "msi": "Ejecutables",
    "appimage": "Ejecutables",
    "deb": "Paquetes",
    "rpm": "Paquetes",
    # Fuentes
    "ttf": "Fuentes",
    "otf": "Fuentes",
    "woff": "Fuentes",
    "woff2": "Fuentes",
}


@dataclass
class MovePlanItem:
    source: Path
    destination_dir: Path
    destination: Path
    action: str = "move"  # move | skip | rename | overwrite | copy
    reason: str = ""
    size: int = 0
    conflict: bool = False


@dataclass
class OrganizeResult:
    moved: list[MovePlanItem] = field(default_factory=list)
    skipped: list[MovePlanItem] = field(default_factory=list)
    errors: list[tuple[MovePlanItem, str]] = field(default_factory=list)
    undo_log_path: Path | None = None

    @property
    def total_planned(self) -> int:
        return len(self.moved) + len(self.skipped) + len(self.errors)


def folder_name_for(path: Path, naming_mode: NamingMode = "extension") -> str:
    """Return the destination folder name for a file based on its type/extension."""
    suffix = path.suffix.lower().lstrip(".")
    if not suffix:
        return "SIN_EXTENSION"
    if naming_mode == "category":
        return CATEGORY_MAP.get(suffix, suffix.upper())
    return suffix.upper()


def date_folder_for(path: Path, date_mode: DateMode = "none") -> str | None:
    if date_mode == "none":
        return None
    try:
        mtime = datetime.fromtimestamp(path.stat().st_mtime)
    except OSError:
        mtime = datetime.now()
    if date_mode == "year":
        return str(mtime.year)
    if date_mode == "year_month":
        return mtime.strftime("%Y-%m")
    return None


def unique_destination(dest: Path) -> Path:
    """Return a non-conflicting destination path by adding a numeric suffix."""
    if not dest.exists():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    parent = dest.parent
    counter = 1
    while True:
        candidate = parent / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def _normalize_ext_list(raw: str) -> set[str]:
    items: set[str] = set()
    for part in raw.replace(";", ",").replace(" ", ",").split(","):
        p = part.strip().lower().lstrip(".")
        if p:
            items.add(p)
    return items


def build_plan(
    source_dir: Path,
    *,
    recursive: bool = False,
    include_hidden: bool = False,
    naming_mode: NamingMode = "extension",
    date_mode: DateMode = "none",
    action_mode: ActionMode = "move",
    conflict_mode: ConflictMode = "rename",
    only_extensions: str = "",
    exclude_extensions: str = "",
) -> list[MovePlanItem]:
    """Build a move/copy plan for files in source_dir."""
    source_dir = Path(source_dir).expanduser().resolve()
    if not source_dir.exists():
        raise FileNotFoundError(f"La carpeta no existe: {source_dir}")
    if not source_dir.is_dir():
        raise NotADirectoryError(f"La ruta no es una carpeta: {source_dir}")

    only = _normalize_ext_list(only_extensions)
    exclude = _normalize_ext_list(exclude_extensions)

    iterator = source_dir.rglob("*") if recursive else source_dir.iterdir()
    items: list[MovePlanItem] = []

    for entry in sorted(iterator):
        if not entry.is_file():
            continue
        rel_parts = entry.relative_to(source_dir).parts
        # Skip hidden files unless requested
        if not include_hidden and any(part.startswith(".") for part in rel_parts):
            continue

        suffix = entry.suffix.lower().lstrip(".")
        if only and suffix not in only:
            continue
        if exclude and suffix in exclude:
            continue

        type_folder = folder_name_for(entry, naming_mode=naming_mode)
        date_folder = date_folder_for(entry, date_mode=date_mode)
        dest_dir = source_dir / type_folder
        if date_folder:
            dest_dir = dest_dir / date_folder

        # Avoid moving a file that is already in its correct destination folder at top level.
        try:
            rel = entry.relative_to(source_dir)
        except ValueError:
            continue
        # Already organized check (works for non-date mode; with date mode we check exact parent)
        if date_mode == "none":
            if len(rel.parts) == 2 and rel.parts[0] == type_folder:
                continue
        else:
            expected_parts = (type_folder, date_folder, entry.name)
            if tuple(rel.parts) == expected_parts:
                continue

        dest = dest_dir / entry.name
        action = "copy" if action_mode == "copy" else "move"
        reason = ""
        conflict = False

        if dest.resolve() == entry.resolve():
            action = "skip"
            reason = "Ya está en la ubicación correcta"
        elif dest.exists():
            conflict = True
            if conflict_mode == "skip":
                action = "skip"
                reason = "Ya existe un archivo con ese nombre en destino (se omitirá)"
            elif conflict_mode == "overwrite":
                action = "overwrite"
                reason = "Ya existe en destino; se sobrescribirá"
            else:
                action = "rename"
                reason = "Ya existe en destino; se agregará sufijo"

        try:
            size = entry.stat().st_size
        except OSError:
            size = 0

        items.append(
            MovePlanItem(
                source=entry,
                destination_dir=dest_dir,
                destination=dest,
                action=action,
                reason=reason,
                size=size,
                conflict=conflict,
            )
        )

    return items


def summarize_plan(plan: list[MovePlanItem]) -> dict[str, int]:
    """Return counts per destination folder name."""
    summary: dict[str, int] = {}
    for item in plan:
        if item.action == "skip":
            continue
        name = item.destination_dir.name
        summary[name] = summary.get(name, 0) + 1
    return dict(sorted(summary.items(), key=lambda kv: (-kv[1], kv[0].lower())))


def total_size(plan: list[MovePlanItem], *, only_pending: bool = True) -> int:
    total = 0
    for item in plan:
        if only_pending and item.action == "skip":
            continue
        total += item.size
    return total


def format_size(num_bytes: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(num_bytes)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{num_bytes} B"


def _history_path() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "organizador-archivos" / "last_run.json"


def save_undo_log(entries: list[dict], *, source_dir: str, mode: str) -> Path:
    path = _history_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "source_dir": source_dir,
        "mode": mode,
        "entries": entries,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_undo_log() -> dict | None:
    path = _history_path()
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def clear_undo_log() -> None:
    path = _history_path()
    if path.exists():
        path.unlink()


def execute_plan(
    plan: list[MovePlanItem],
    *,
    on_progress: Callable[[int, int, MovePlanItem, str], None] | None = None,
    source_dir: Path | None = None,
    action_mode: ActionMode = "move",
) -> OrganizeResult:
    """Execute a previously built plan.

    on_progress(current_index, total, item, status) is called around each item.
    status is one of: 'moved', 'copied', 'skipped', 'error', 'overwritten'.
    """
    result = OrganizeResult()
    total = len(plan)
    undo_entries: list[dict] = []

    for index, item in enumerate(plan, start=1):
        if item.action == "skip":
            result.skipped.append(item)
            if on_progress:
                on_progress(index, total, item, "skipped")
            continue

        try:
            item.destination_dir.mkdir(parents=True, exist_ok=True)
            final_dest = item.destination

            if final_dest.resolve() == item.source.resolve():
                result.skipped.append(item)
                if on_progress:
                    on_progress(index, total, item, "skipped")
                continue

            status = "moved"
            if item.action == "overwrite" and final_dest.exists():
                # For overwrite, remove destination first (only for files)
                if final_dest.is_file():
                    final_dest.unlink()
                status = "overwritten"
            elif final_dest.exists():
                if item.action == "rename" or item.conflict:
                    final_dest = unique_destination(final_dest)
                else:
                    final_dest = unique_destination(final_dest)

            if action_mode == "copy":
                shutil.copy2(str(item.source), str(final_dest))
                if status != "overwritten":
                    status = "copied"
            else:
                shutil.move(str(item.source), str(final_dest))
                undo_entries.append(
                    {
                        "from": str(final_dest),
                        "to": str(item.source),
                    }
                )
                if status != "overwritten":
                    status = "moved"

            moved_item = MovePlanItem(
                source=item.source,
                destination_dir=item.destination_dir,
                destination=final_dest,
                action=item.action,
                reason=item.reason,
                size=item.size,
                conflict=item.conflict,
            )
            result.moved.append(moved_item)
            if on_progress:
                on_progress(index, total, moved_item, status)
        except Exception as exc:  # noqa: BLE001 - surface error per file
            result.errors.append((item, str(exc)))
            if on_progress:
                on_progress(index, total, item, "error")

    # Save undo log only for real moves (not copies) and only if something moved
    if undo_entries and action_mode == "move":
        src = str(source_dir) if source_dir else ""
        result.undo_log_path = save_undo_log(undo_entries, source_dir=src, mode="move")
    elif action_mode == "move" and source_dir:
        # Nothing to undo; clear stale log if it belonged to same source? keep it simple: don't clear.
        pass

    return result


def undo_last_run(*, on_progress: Callable[[int, int, str, str], None] | None = None) -> dict:
    """Undo the last move run. Returns a summary dict."""
    log = load_undo_log()
    if not log:
        raise RuntimeError("No hay ninguna organización para deshacer.")

    if log.get("mode") != "move":
        raise RuntimeError("Solo se puede deshacer una organización hecha con modo 'Mover'.")

    entries = log.get("entries", [])
    if not entries:
        raise RuntimeError("El registro de la última organización está vacío.")

    restored = 0
    skipped = 0
    errors: list[str] = []
    total = len(entries)

    # Undo in reverse order
    for index, entry in enumerate(reversed(entries), start=1):
        src = Path(entry["from"])  # current location (destination of original move)
        dst = Path(entry["to"])    # original location
        name = src.name
        try:
            if not src.exists():
                skipped += 1
                if on_progress:
                    on_progress(index, total, name, "skipped")
                continue
            if dst.exists():
                # Don't overwrite; skip
                skipped += 1
                errors.append(f"{name}: ya existe un archivo en la ubicación original")
                if on_progress:
                    on_progress(index, total, name, "skipped")
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            restored += 1
            if on_progress:
                on_progress(index, total, name, "restored")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {exc}")
            if on_progress:
                on_progress(index, total, name, "error")

    # Clean up empty folders left behind (best effort)
    cleaned_dirs = 0
    seen_dirs = set()
    for entry in entries:
        parent = Path(entry["from"]).parent
        if parent in seen_dirs:
            continue
        seen_dirs.add(parent)
        try:
            # only remove if empty
            if parent.exists() and parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
                cleaned_dirs += 1
                # also try to remove grandparent if empty (the type folder)
                gp = parent.parent
                if gp.exists() and gp.is_dir() and not any(gp.iterdir()):
                    gp.rmdir()
                    cleaned_dirs += 1
        except Exception:
            pass

    # Clear log after undo attempt (even partial) to avoid confusing double-undo
    clear_undo_log()

    return {
        "restored": restored,
        "skipped": skipped,
        "errors": errors,
        "cleaned_dirs": cleaned_dirs,
        "total": total,
        "source_dir": log.get("source_dir", ""),
    }
