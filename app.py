from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango

from organizer import (
    MovePlanItem,
    build_plan,
    execute_plan,
    format_size,
    load_undo_log,
    summarize_plan,
    total_size,
    undo_last_run,
)

APP_TITLE = "Archimago"
CONFIG_PATH = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "organizador-archivos" / "config.json"


def load_config() -> dict:
    try:
        if CONFIG_PATH.exists():
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def save_config(data: dict) -> None:
    try:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


class OrganizerWindow(Gtk.Window):
    def __init__(self) -> None:
        super().__init__(title=APP_TITLE)
        self._config = load_config()
        width = int(self._config.get("window_width", 1040) or 1040)
        height = int(self._config.get("window_height", 720) or 720)
        self.set_default_size(max(900, width), max(620, height))
        self.set_border_width(12)

        self._plan: list[MovePlanItem] = []
        self._busy = False
        self._ui_ready = False

        # Apply theme early
        settings = Gtk.Settings.get_default()
        prefer_dark = bool(self._config.get("dark_mode", False))
        if settings is not None:
            settings.set_property("gtk-application-prefer-dark-theme", prefer_dark)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add(outer)

        # Header row
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        outer.pack_start(header, False, False, 0)

        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        header.pack_start(title_box, True, True, 0)

        title = Gtk.Label()
        title.set_markup("<span size='large' weight='bold'>Archimago</span>")
        title.set_halign(Gtk.Align.START)
        title_box.pack_start(title, False, False, 0)

        subtitle = Gtk.Label(
            label="Organiza archivos en carpetas por tipo/categoría. Previsualiza antes de aplicar y puedes deshacer."
        )
        subtitle.set_halign(Gtk.Align.START)
        subtitle.set_line_wrap(True)
        subtitle.set_xalign(0)
        subtitle.get_style_context().add_class("dim-label")
        title_box.pack_start(subtitle, False, False, 0)

        self.dark_switch = Gtk.Switch()
        self.dark_switch.set_active(prefer_dark)
        self.dark_switch.set_valign(Gtk.Align.CENTER)
        self.dark_switch.connect("notify::active", self._on_dark_mode_toggled)
        dark_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        dark_box.set_valign(Gtk.Align.CENTER)
        dark_label = Gtk.Label(label="Modo oscuro")
        dark_box.pack_start(dark_label, False, False, 0)
        dark_box.pack_start(self.dark_switch, False, False, 0)
        header.pack_end(dark_box, False, False, 0)

        # Folder selection row
        folder_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        outer.pack_start(folder_row, False, False, 0)

        folder_label = Gtk.Label(label="Carpeta:")
        folder_row.pack_start(folder_label, False, False, 0)

        self.path_entry = Gtk.Entry()
        self.path_entry.set_placeholder_text("Selecciona la carpeta a organizar...")
        self.path_entry.set_hexpand(True)
        self.path_entry.connect("changed", self._on_path_changed)
        folder_row.pack_start(self.path_entry, True, True, 0)

        browse_btn = Gtk.Button(label="Examinar…")
        browse_btn.connect("clicked", self._on_browse)
        folder_row.pack_start(browse_btn, False, False, 0)

        # Options frame
        options_frame = Gtk.Frame(label="Opciones")
        outer.pack_start(options_frame, False, False, 0)
        opts = Gtk.Grid(column_spacing=10, row_spacing=8, margin=10)
        options_frame.add(opts)

        # Row 0
        opts.attach(self._lbl("Modo:"), 0, 0, 1, 1)
        self.action_combo = self._make_combo([
            ("move", "Mover (recomendado)"),
            ("copy", "Copiar (mantiene originales)"),
        ])
        self.action_combo.set_hexpand(True)
        opts.attach(self.action_combo, 1, 0, 1, 1)

        opts.attach(self._lbl("Carpetas por:"), 2, 0, 1, 1)
        self.naming_combo = self._make_combo([
            ("extension", "Extensión (PDF, JPG, XLSX)"),
            ("category", "Categoría (Documentos, Imágenes, Video)"),
        ])
        self.naming_combo.set_hexpand(True)
        opts.attach(self.naming_combo, 3, 0, 1, 1)

        opts.attach(self._lbl("Subcarpeta por fecha:"), 4, 0, 1, 1)
        self.date_combo = self._make_combo([
            ("none", "Sin fecha"),
            ("year", "Año (2026)"),
            ("year_month", "Año-Mes (2026-04)"),
        ])
        self.date_combo.set_hexpand(True)
        opts.attach(self.date_combo, 5, 0, 1, 1)

        # Row 1
        opts.attach(self._lbl("Si ya existe:"), 0, 1, 1, 1)
        self.conflict_combo = self._make_combo([
            ("rename", "Renombrar (agregar sufijo)"),
            ("skip", "Omitir"),
            ("overwrite", "Sobrescribir"),
        ])
        opts.attach(self.conflict_combo, 1, 1, 1, 1)

        self.recursive_check = Gtk.CheckButton(label="Incluir subcarpetas")
        self.recursive_check.set_tooltip_text("Organiza también archivos dentro de subcarpetas.")
        opts.attach(self.recursive_check, 2, 1, 1, 1)

        self.hidden_check = Gtk.CheckButton(label="Incluir ocultos")
        opts.attach(self.hidden_check, 3, 1, 1, 1)

        self.empty_cleanup_check = Gtk.CheckButton(label="Limpiar carpetas vacías al organizar")
        self.empty_cleanup_check.set_tooltip_text("Después de mover, intenta eliminar carpetas vacías que queden (solo en modo recursivo).")
        self.empty_cleanup_check.set_active(bool(self._config.get("clean_empty", False)))
        opts.attach(self.empty_cleanup_check, 4, 1, 2, 1)

        # Row 2 filters
        opts.attach(self._lbl("Solo extensiones:"), 0, 2, 1, 1)
        self.only_entry = Gtk.Entry()
        self.only_entry.set_placeholder_text("ej: pdf, jpg, png (vacío = todas)")
        self.only_entry.set_hexpand(True)
        opts.attach(self.only_entry, 1, 2, 2, 1)

        opts.attach(self._lbl("Excluir extensiones:"), 3, 2, 1, 1)
        self.exclude_entry = Gtk.Entry()
        self.exclude_entry.set_placeholder_text("ej: iso, tmp")
        self.exclude_entry.set_hexpand(True)
        opts.attach(self.exclude_entry, 4, 2, 2, 1)

        # Action buttons
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        outer.pack_start(actions, False, False, 0)

        self.preview_btn = Gtk.Button(label="Previsualizar")
        self.preview_btn.get_style_context().add_class("suggested-action")
        self.preview_btn.connect("clicked", self._on_preview)
        actions.pack_start(self.preview_btn, False, False, 0)

        self.organize_btn = Gtk.Button(label="Organizar archivos")
        self.organize_btn.set_sensitive(False)
        self.organize_btn.connect("clicked", self._on_organize)
        actions.pack_start(self.organize_btn, False, False, 0)

        self.undo_btn = Gtk.Button(label="Deshacer última organización")
        self.undo_btn.connect("clicked", self._on_undo)
        actions.pack_start(self.undo_btn, False, False, 0)

        self.open_btn = Gtk.Button(label="Abrir carpeta")
        self.open_btn.connect("clicked", self._on_open_folder)
        actions.pack_start(self.open_btn, False, False, 0)

        spacer = Gtk.Label()
        spacer.set_hexpand(True)
        actions.pack_start(spacer, True, True, 0)

        self.select_all_btn = Gtk.Button(label="Marcar todo")
        self.select_all_btn.connect("clicked", lambda _b: self._set_all_selected(True))
        actions.pack_start(self.select_all_btn, False, False, 0)

        self.select_none_btn = Gtk.Button(label="Desmarcar todo")
        self.select_none_btn.connect("clicked", lambda _b: self._set_all_selected(False))
        actions.pack_start(self.select_none_btn, False, False, 0)

        self.invert_btn = Gtk.Button(label="Invertir selección")
        self.invert_btn.connect("clicked", self._on_invert_selection)
        actions.pack_start(self.invert_btn, False, False, 0)

        # Filter row for preview
        filter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        outer.pack_start(filter_row, False, False, 0)
        filter_row.pack_start(Gtk.Label(label="Filtrar vista previa:"), False, False, 0)
        self.filter_entry = Gtk.Entry()
        self.filter_entry.set_placeholder_text("Escribe para filtrar por nombre, carpeta o estado...")
        self.filter_entry.set_hexpand(True)
        self.filter_entry.connect("changed", self._on_filter_changed)
        filter_row.pack_start(self.filter_entry, True, True, 0)
        clear_filter = Gtk.Button(label="Limpiar filtro")
        clear_filter.connect("clicked", lambda _b: self.filter_entry.set_text(""))
        filter_row.pack_start(clear_filter, False, False, 0)

        # Summary label
        self.summary_label = Gtk.Label(label="Ninguna carpeta analizada todavía.")
        self.summary_label.set_halign(Gtk.Align.START)
        self.summary_label.set_xalign(0)
        self.summary_label.set_line_wrap(True)
        outer.pack_start(self.summary_label, False, False, 0)

        # Progress bar
        self.progress = Gtk.ProgressBar(show_text=True)
        self.progress.set_text("")
        self.progress.set_fraction(0.0)
        outer.pack_start(self.progress, False, False, 0)

        # Tree view
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)
        scrolled.set_shadow_type(Gtk.ShadowType.IN)
        outer.pack_start(scrolled, True, True, 0)

        # selected, status, filename, dest, size, detail, plan_index
        self.store = Gtk.ListStore(bool, str, str, str, str, str, int)
        self._rows = []  # source of truth for preview rows (dicts)
        self.filter_text = ""
        self.tree = Gtk.TreeView(model=self.store)
        self.tree.set_enable_search(True)
        self.tree.set_search_column(2)
        self.tree.set_grid_lines(Gtk.TreeViewGridLines.HORIZONTAL)

        # Toggle column
        toggle_renderer = Gtk.CellRendererToggle()
        toggle_renderer.set_activatable(True)
        toggle_renderer.connect("toggled", self._on_row_toggled)
        toggle_col = Gtk.TreeViewColumn("", toggle_renderer, active=0)
        toggle_col.set_fixed_width(36)
        toggle_col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
        self.tree.append_column(toggle_col)

        columns = [
            ("Estado", 1, 130),
            ("Archivo", 2, 290),
            ("Carpeta destino", 3, 180),
            ("Tamaño", 4, 90),
            ("Detalle", 5, 280),
        ]
        for title_text, col_idx, width in columns:
            renderer = Gtk.CellRendererText()
            renderer.set_property("ellipsize", Pango.EllipsizeMode.MIDDLE)
            col = Gtk.TreeViewColumn(title_text, renderer, text=col_idx)
            col.set_resizable(True)
            col.set_min_width(70)
            col.set_fixed_width(width)
            col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
            self.tree.append_column(col)

        scrolled.add(self.tree)

        # Status bar
        status_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        outer.pack_start(status_row, False, False, 0)
        self.status_label = Gtk.Label(label="Listo.")
        self.status_label.set_halign(Gtk.Align.START)
        self.status_label.set_xalign(0)
        self.status_label.set_hexpand(True)
        status_row.pack_start(self.status_label, True, True, 0)

        # Restore saved options
        self._restore_config()

        # Connect option changes AFTER restoring config
        for combo in (self.action_combo, self.naming_combo, self.date_combo, self.conflict_combo):
            combo.connect("changed", self._on_options_changed)
        for chk in (self.recursive_check, self.hidden_check, self.empty_cleanup_check):
            chk.connect("toggled", self._on_options_changed)
        for entry in (self.only_entry, self.exclude_entry):
            entry.connect("changed", self._on_options_changed)

        # Drag and drop folder support
        self.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.drag_dest_add_uri_targets()
        self.connect("drag-data-received", self._on_drag_data_received)

        self.connect("size-allocate", self._on_size_allocate)

        self._ui_ready = True
        self._refresh_undo_state()
        self._update_selection_buttons()

    def _on_filter_changed(self, entry: Gtk.Entry) -> None:
        self.filter_text = entry.get_text().strip().lower()
        self._rebuild_store_from_rows()

    def _lbl(self, text: str) -> Gtk.Label:
        lbl = Gtk.Label(label=text)
        lbl.set_halign(Gtk.Align.START)
        return lbl

    def _make_combo(self, items: list[tuple[str, str]]) -> Gtk.ComboBox:
        # Explicit model (id, label) to avoid ComboBoxText rendering issues on some themes.
        store = Gtk.ListStore(str, str)
        for value, label in items:
            store.append([value, label])
        combo = Gtk.ComboBox(model=store)
        renderer = Gtk.CellRendererText()
        renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
        combo.pack_start(renderer, True)
        combo.add_attribute(renderer, "text", 1)
        combo.set_id_column(0)
        combo.set_active(0)
        return combo

    def _combo_value(self, combo: Gtk.ComboBox) -> str:
        val = combo.get_active_id()
        if val:
            return val
        # Fallback: read from model
        idx = combo.get_active()
        model = combo.get_model()
        if idx >= 0 and model is not None:
            return str(model[idx][0])
        return ""

    def _set_combo_value(self, combo: Gtk.ComboBox, value: str) -> None:
        model = combo.get_model()
        if model is None:
            combo.set_active(0)
            return
        for i, row in enumerate(model):
            if str(row[0]) == value:
                combo.set_active(i)
                return
        combo.set_active(0)

    def _restore_config(self) -> None:
        cfg = self._config
        folder = cfg.get("last_folder") or ""
        if not folder:
            downloads = Path.home() / "Descargas"
            if not downloads.exists():
                downloads = Path.home() / "Downloads"
            if downloads.exists():
                folder = str(downloads)
        if folder:
            self.path_entry.set_text(folder)
        self._set_combo_value(self.action_combo, cfg.get("action_mode", "move"))
        self._set_combo_value(self.naming_combo, cfg.get("naming_mode", "extension"))
        self._set_combo_value(self.date_combo, cfg.get("date_mode", "none"))
        self._set_combo_value(self.conflict_combo, cfg.get("conflict_mode", "rename"))
        self.recursive_check.set_active(bool(cfg.get("recursive", False)))
        self.hidden_check.set_active(bool(cfg.get("include_hidden", False)))
        self.only_entry.set_text(cfg.get("only_extensions", ""))
        self.exclude_entry.set_text(cfg.get("exclude_extensions", ""))

    def _persist_config(self) -> None:
        folder = self.path_entry.get_text().strip()
        width, height = self.get_size()
        data = {
            "last_folder": folder,
            "dark_mode": bool(self.dark_switch.get_active()),
            "action_mode": self._combo_value(self.action_combo),
            "naming_mode": self._combo_value(self.naming_combo),
            "date_mode": self._combo_value(self.date_combo),
            "conflict_mode": self._combo_value(self.conflict_combo),
            "recursive": bool(self.recursive_check.get_active()),
            "include_hidden": bool(self.hidden_check.get_active()),
            "only_extensions": self.only_entry.get_text().strip(),
            "exclude_extensions": self.exclude_entry.get_text().strip(),
            "clean_empty": bool(self.empty_cleanup_check.get_active()),
            "window_width": int(width),
            "window_height": int(height),
        }
        save_config(data)
        self._config = data

    def _on_size_allocate(self, _widget, _allocation) -> None:
        # Save size lazily via config when not busy; avoid too-frequent writes by checking change.
        if not self._ui_ready:
            return
        # keep in memory; persisted on option changes / explicit actions
        try:
            w, h = self.get_size()
            self._config["window_width"] = int(w)
            self._config["window_height"] = int(h)
        except Exception:
            pass

    def _on_drag_data_received(self, _widget, _drag_context, _x, _y, data, _info, time) -> None:
        try:
            uris = data.get_uris() or []
            for uri in uris:
                if uri.startswith("file://"):
                    path = GLib.filename_from_uri(uri)[0]
                    p = Path(path)
                    if p.exists() and p.is_dir():
                        self.path_entry.set_text(str(p))
                        Gtk.drag_finish(_drag_context, True, False, time)
                        return
        except Exception:
            pass
        Gtk.drag_finish(_drag_context, False, False, time)

    def _on_dark_mode_toggled(self, switch: Gtk.Switch, _pspec) -> None:
        settings = Gtk.Settings.get_default()
        if settings is not None:
            settings.set_property("gtk-application-prefer-dark-theme", switch.get_active())
        self._persist_config()

    def _set_busy(self, busy: bool, message: str | None = None) -> None:
        self._busy = busy
        for widget in (
            self.preview_btn,
            self.organize_btn,
            self.undo_btn,
            self.path_entry,
            self.recursive_check,
            self.hidden_check,
            self.empty_cleanup_check,
            self.action_combo,
            self.naming_combo,
            self.date_combo,
            self.conflict_combo,
            self.only_entry,
            self.exclude_entry,
            self.select_all_btn,
            self.select_none_btn,
            self.invert_btn,
            self.dark_switch,
            self.filter_entry,
        ):
            widget.set_sensitive(not busy)
        if not busy:
            self._refresh_organize_state()
            self._refresh_undo_state()
        if message:
            self.status_label.set_text(message)

    def _selected_folder(self) -> Path | None:
        text = self.path_entry.get_text().strip()
        if not text:
            return None
        return Path(text).expanduser()

    def _on_path_changed(self, _entry: Gtk.Entry) -> None:
        if not self._ui_ready:
            return
        self._invalidate_plan("La carpeta cambió. Pulsa “Previsualizar” para analizarla.")
        self._persist_config()

    def _on_options_changed(self, *_args) -> None:
        if not self._ui_ready:
            return
        self._persist_config()
        if self._plan:
            self._invalidate_plan("Las opciones cambiaron. Pulsa “Previsualizar” para actualizar el plan.")

    def _invalidate_plan(self, message: str) -> None:
        self._plan = []
        self._rows = []
        self.organize_btn.set_sensitive(False)
        self.summary_label.set_text(message)
        self.store.clear()
        self._set_progress(0, 0, "")
        self._update_selection_buttons()

    def _on_browse(self, _button: Gtk.Button) -> None:
        dialog = Gtk.FileChooserDialog(
            title="Selecciona la carpeta a organizar",
            parent=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        dialog.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        current = self._selected_folder()
        if current and current.exists():
            try:
                dialog.set_current_folder(str(current))
            except Exception:
                dialog.set_current_folder(str(Path.home()))
        else:
            dialog.set_current_folder(str(Path.home()))
        response = dialog.run()
        if response == Gtk.ResponseType.OK:
            folder = dialog.get_filename()
            if folder:
                self.path_entry.set_text(folder)
        dialog.destroy()

    def _on_open_folder(self, _button: Gtk.Button) -> None:
        folder = self._selected_folder()
        if not folder or not folder.exists():
            self._show_message("Carpeta no válida", "Selecciona una carpeta existente.", Gtk.MessageType.WARNING)
            return
        try:
            os.system(f"xdg-open {self._shell_quote(str(folder))} >/dev/null 2>&1 &")
        except Exception as exc:  # noqa: BLE001
            self._show_message("No se pudo abrir la carpeta", str(exc), Gtk.MessageType.ERROR)

    @staticmethod
    def _shell_quote(value: str) -> str:
        return "'" + value.replace("'", "'\\''") + "'"

    def _refresh_undo_state(self) -> None:
        log = load_undo_log()
        has = bool(log and log.get("mode") == "move" and log.get("entries"))
        if not self._busy:
            self.undo_btn.set_sensitive(has)
        if has:
            created = log.get("created_at", "")
            count = len(log.get("entries", []))
            self.undo_btn.set_tooltip_text(f"Deshacer última organización ({count} archivos, {created}).")
        else:
            self.undo_btn.set_tooltip_text("No hay organización para deshacer.")

    def _collect_options(self) -> dict:
        return {
            "recursive": self.recursive_check.get_active(),
            "include_hidden": self.hidden_check.get_active(),
            "naming_mode": self._combo_value(self.naming_combo) or "extension",
            "date_mode": self._combo_value(self.date_combo) or "none",
            "action_mode": self._combo_value(self.action_combo) or "move",
            "conflict_mode": self._combo_value(self.conflict_combo) or "rename",
            "only_extensions": self.only_entry.get_text().strip(),
            "exclude_extensions": self.exclude_entry.get_text().strip(),
        }

    def _on_preview(self, _button: Gtk.Button) -> None:
        folder = self._selected_folder()
        if not folder:
            self._show_message("Falta la carpeta", "Selecciona una carpeta para organizar.", Gtk.MessageType.WARNING)
            return
        folder = folder.expanduser().resolve()
        if not folder.exists() or not folder.is_dir():
            self._show_message("Carpeta no válida", f"La ruta no existe o no es una carpeta:\n{folder}", Gtk.MessageType.ERROR)
            return

        opts = self._collect_options()
        self._persist_config()
        self._set_busy(True, "Analizando archivos…")
        self.store.clear()
        self._set_progress(0, 0, "")

        def work() -> None:
            try:
                plan = build_plan(folder, **opts)
                summary = summarize_plan(plan)
                GLib.idle_add(self._apply_plan, plan, summary, str(folder), None)
            except Exception as exc:  # noqa: BLE001
                GLib.idle_add(self._apply_plan, [], {}, str(folder), str(exc))

        threading.Thread(target=work, daemon=True).start()

    def _apply_plan(self, plan: list[MovePlanItem], summary: dict[str, int], source_dir: str, error: str | None) -> bool:
        self._set_busy(False)
        if error:
            self.status_label.set_text("Error al analizar.")
            self._show_message("Error al analizar la carpeta", error, Gtk.MessageType.ERROR)
            return False

        self._plan = plan
        self._rows = []
        for idx, item in enumerate(plan):
            is_pending = item.action != "skip"
            status = {
                "move": "Listo para mover",
                "copy": "Listo para copiar",
                "rename": "Renombrar",
                "overwrite": "Sobrescribir",
                "skip": "Omitido",
            }.get(item.action, "Pendiente")
            detail = item.reason or str(item.destination)
            size = format_size(item.size)
            folder_label = self._display_dest_folder(item, source_dir)
            self._rows.append({
                "selected": is_pending,
                "status": status,
                "name": item.source.name,
                "dest": folder_label,
                "size": size,
                "detail": detail,
                "plan_index": idx,
            })

        self._rebuild_store_from_rows()

        if not plan:
            self.summary_label.set_text("No se encontraron archivos para organizar en esa carpeta (con los filtros actuales).")
            self.status_label.set_text("Sin archivos para organizar.")
            self.organize_btn.set_sensitive(False)
            return False

        self._refresh_summary()
        self.status_label.set_text("Vista previa lista. Revisa y pulsa “Organizar archivos” para aplicar.")
        self._refresh_organize_state()
        return False

    def _display_dest_folder(self, item: MovePlanItem, source_dir: str) -> str:
        try:
            src = Path(source_dir)
            rel = item.destination_dir.relative_to(src)
            return str(rel) + "/"
        except Exception:
            return item.destination_dir.name + "/"

    def _rebuild_store_from_rows(self) -> None:
        self.store.clear()
        text = (self.filter_text or "").strip().lower()
        for row in self._rows:
            if text:
                haystack = " ".join([
                    str(row.get("status", "")),
                    str(row.get("name", "")),
                    str(row.get("dest", "")),
                    str(row.get("detail", "")),
                ]).lower()
                if text not in haystack:
                    continue
            self.store.append([
                bool(row.get("selected", False)),
                str(row.get("status", "")),
                str(row.get("name", "")),
                str(row.get("dest", "")),
                str(row.get("size", "")),
                str(row.get("detail", "")),
                int(row.get("plan_index", -1)),
            ])
        self._update_selection_buttons()

    def _refresh_summary(self) -> None:
        if not self._plan:
            return
        selected = self._selected_plan_items()
        selected_bytes = sum(i.size for i in selected)
        summary: dict[str, int] = {}
        source = self._selected_folder()
        for item in selected:
            try:
                name = str(item.destination_dir.relative_to(Path(source or ".")))
            except Exception:
                name = item.destination_dir.name
            summary[name] = summary.get(name, 0) + 1
        summary = dict(sorted(summary.items(), key=lambda kv: (-kv[1], kv[0].lower())))
        parts = [f"{count} → {name}/" for name, count in summary.items()]
        mode = self._combo_value(self.action_combo)
        mode_label = "copiarán" if mode == "copy" else "moverán"
        total_pending = len([p for p in self._plan if p.action != "skip"])
        summary_text = (
            f"Seleccionados: {len(selected)}/{total_pending} archivo(s) ({format_size(selected_bytes)}) "
            f"en {len(summary)} carpeta(s). Se {mode_label} al aplicar."
        )
        if parts:
            summary_text += "  " + " · ".join(parts[:8])
            if len(parts) > 8:
                summary_text += f" · (+{len(parts) - 8} más)"
        skipped = len([p for p in self._plan if p.action == "skip"])
        if skipped:
            summary_text += f"  |  {skipped} omitido(s)."
        self.summary_label.set_text(summary_text)

    def _selected_plan_items(self) -> list[MovePlanItem]:
        selected: list[MovePlanItem] = []
        for row in self._rows:
            if not row.get("selected"):
                continue
            idx = int(row.get("plan_index", -1))
            if 0 <= idx < len(self._plan):
                item = self._plan[idx]
                if item.action != "skip":
                    selected.append(item)
        return selected

    def _refresh_organize_state(self) -> None:
        if self._busy:
            return
        self.organize_btn.set_sensitive(bool(self._selected_plan_items()))

    def _update_selection_buttons(self) -> None:
        has_rows = len(self._rows) > 0
        if not self._busy:
            self.select_all_btn.set_sensitive(has_rows)
            self.select_none_btn.set_sensitive(has_rows)
            self.invert_btn.set_sensitive(has_rows)

    def _on_row_toggled(self, _renderer: Gtk.CellRendererToggle, path) -> None:
        if self._busy:
            return
        # No filter/sort model: path maps directly to the ListStore.
        # IMPORTANT: avoid calling get_iter on invalid/empty paths because GTK asserts fatally.
        try:
            if isinstance(path, Gtk.TreePath):
                if path.get_depth() < 1:
                    return
                indices = path.get_indices()
                if not indices:
                    return
                row_index = int(indices[0])
            else:
                path_str = str(path).strip()
                if not path_str:
                    return
                # path_str can be "3" or "3:0" (unlikely for flat list)
                row_index = int(path_str.split(":")[0])
        except Exception:
            return

        if row_index < 0 or row_index >= len(self.store):
            return

        try:
            store_iter = self.store.iter_nth_child(None, row_index)
        except Exception:
            return
        if store_iter is None:
            return

        try:
            idx = int(self.store.get_value(store_iter, 6))
        except Exception:
            return
        if idx < 0 or idx >= len(self._plan) or self._plan[idx].action == "skip":
            return

        new_value = not bool(self.store.get_value(store_iter, 0))
        self.store.set_value(store_iter, 0, new_value)
        for row in self._rows:
            if int(row.get("plan_index", -1)) == idx:
                row["selected"] = new_value
                break

        self._refresh_summary()
        self._refresh_organize_state()

    def _set_all_selected(self, value: bool) -> None:
        if self._busy:
            return
        for row in self._rows:
            idx = int(row.get("plan_index", -1))
            if 0 <= idx < len(self._plan) and self._plan[idx].action != "skip":
                row["selected"] = bool(value)
        self._rebuild_store_from_rows()
        self._refresh_summary()
        self._refresh_organize_state()

    def _on_invert_selection(self, _button: Gtk.Button) -> None:
        if self._busy:
            return
        for row in self._rows:
            idx = int(row.get("plan_index", -1))
            if 0 <= idx < len(self._plan) and self._plan[idx].action != "skip":
                row["selected"] = not bool(row.get("selected", False))
        self._rebuild_store_from_rows()
        self._refresh_summary()
        self._refresh_organize_state()

    def _set_progress(self, current: int, total: int, text: str) -> None:
        fraction = (current / total) if total > 0 else 0.0
        self.progress.set_fraction(max(0.0, min(1.0, fraction)))
        self.progress.set_text(text)

    def _on_organize(self, _button: Gtk.Button) -> None:
        selected = self._selected_plan_items()
        if not selected:
            self._show_message("Nada que organizar", "No hay archivos seleccionados para organizar.", Gtk.MessageType.INFO)
            return

        folder = self._selected_folder()
        folder_text = str(folder) if folder else "(carpeta seleccionada)"
        mode = self._combo_value(self.action_combo)
        action_word = "copiarán" if mode == "copy" else "moverán"
        conflict = self._combo_value(self.conflict_combo)
        conflict_note = {
            "rename": "Si un nombre ya existe, se agregará un sufijo.",
            "skip": "Si un nombre ya existe en destino, se omitirá ese archivo.",
            "overwrite": "Si un nombre ya existe en destino, se SOBRESCRIBIRÁ.",
        }.get(conflict, "")

        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.WARNING if conflict == "overwrite" else Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text="¿Organizar estos archivos?",
        )
        dialog.format_secondary_text(
            f"Se {action_word} {len(selected)} archivo(s) dentro de:\n{folder_text}\n\n"
            f"{conflict_note}\n\n"
            + ("Puedes deshacer esta acción después (solo en modo Mover)." if mode == "move" else "El modo Copiar no mueve los originales.")
        )
        dialog.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "Organizar", Gtk.ResponseType.OK)
        response = dialog.run()
        dialog.destroy()
        if response != Gtk.ResponseType.OK:
            return

        self._set_busy(True, "Organizando archivos…")
        plan_snapshot = list(selected)
        action_mode = mode
        source_dir = folder.expanduser().resolve() if folder else None
        total = len(plan_snapshot)
        self._set_progress(0, total, f"0 / {total}")

        def work() -> None:
            def on_progress(current: int, total_n: int, item, status: str) -> None:
                GLib.idle_add(self._on_progress_update, current, total_n, item, status)

            result = execute_plan(plan_snapshot, on_progress=on_progress, source_dir=source_dir, action_mode=action_mode)
            # Optional: clean empty dirs in recursive mode when moving
            cleaned = 0
            if self.empty_cleanup_check.get_active() and action_mode == "move" and source_dir:
                cleaned = self._cleanup_empty_dirs(source_dir)
            GLib.idle_add(self._finish_organize, result, action_mode, cleaned)

        threading.Thread(target=work, daemon=True).start()

    def _cleanup_empty_dirs(self, source_dir: Path) -> int:
        # Best-effort cleanup of empty dirs under source_dir (bottom-up)
        cleaned = 0
        try:
            dirs = sorted([p for p in source_dir.rglob("*") if p.is_dir()], key=lambda p: len(p.parts), reverse=True)
            for d in dirs:
                try:
                    if d.exists() and not any(d.iterdir()):
                        d.rmdir()
                        cleaned += 1
                except Exception:
                    pass
        except Exception:
            pass
        return cleaned

    def _on_progress_update(self, current: int, total: int, item: MovePlanItem, status: str) -> bool:
        status_map = {
            "moved": "Movido",
            "copied": "Copiado",
            "skipped": "Omitido",
            "error": "Error",
            "overwritten": "Sobrescrito",
        }
        label = status_map.get(status, status)
        # update row state by matching plan source
        for row in self._rows:
            idx = int(row.get("plan_index", -1))
            if 0 <= idx < len(self._plan) and self._plan[idx].source == item.source:
                row["status"] = label
                row["detail"] = str(item.destination)
                if status in ("moved", "copied", "overwritten", "skipped"):
                    row["selected"] = False
                break
        self._rebuild_store_from_rows()
        self._set_progress(current, total, f"{current} / {total}")
        self.status_label.set_text(f"{label}: {item.source.name}")
        return False

    def _finish_organize(self, result, action_mode: str, cleaned: int) -> bool:
        self._set_busy(False)
        self._plan = []
        moved = len(result.moved)
        skipped = len(result.skipped)
        errors = len(result.errors)

        verb = "copiado(s)" if action_mode == "copy" else "movido(s)"
        parts = [f"{moved} {verb}"]
        if skipped:
            parts.append(f"{skipped} omitido(s)")
        if errors:
            parts.append(f"{errors} error(es)")
        if cleaned:
            parts.append(f"{cleaned} carpeta(s) vacía(s) limpiada(s)")
        summary = "Resultado: " + ", ".join(parts) + "."
        if result.undo_log_path and action_mode == "move":
            summary += " Puedes deshacer esta organización con el botón 'Deshacer'."
        self.summary_label.set_text(summary)
        self._set_progress(1, 1, "Completado")

        if errors:
            self.status_label.set_text("Completado con errores.")
            lines = [f"• {item.source.name}: {err}" for item, err in result.errors[:10]]
            if len(result.errors) > 10:
                lines.append(f"… y {len(result.errors) - 10} más.")
            self._show_message("Organización completada con errores", summary + "\n\n" + "\n".join(lines), Gtk.MessageType.WARNING)
        else:
            self.status_label.set_text("Organización completada.")
            self._show_message("Organización completada", summary, Gtk.MessageType.INFO)

        # Clear plan/rows to avoid stale indices; user can preview again.
        self._plan = []
        self._rows = []
        self.store.clear()
        self.organize_btn.set_sensitive(False)
        self._refresh_undo_state()
        self._update_selection_buttons()
        return False

    def _on_undo(self, _button: Gtk.Button) -> None:
        log = load_undo_log()
        if not log or not log.get("entries"):
            self._show_message("Nada que deshacer", "No hay una organización reciente para deshacer.", Gtk.MessageType.INFO)
            self._refresh_undo_state()
            return

        count = len(log.get("entries", []))
        source = log.get("source_dir", "")
        created = log.get("created_at", "")
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text="¿Deshacer la última organización?",
        )
        dialog.format_secondary_text(
            f"Se intentarán restaurar {count} archivo(s) a su ubicación original.\n\nCarpeta: {source}\nFecha: {created}"
        )
        dialog.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "Deshacer", Gtk.ResponseType.OK)
        response = dialog.run()
        dialog.destroy()
        if response != Gtk.ResponseType.OK:
            return

        self._set_busy(True, "Deshaciendo organización…")
        self._set_progress(0, count, f"0 / {count}")

        def work() -> None:
            def on_progress(current: int, total: int, name: str, status: str) -> None:
                GLib.idle_add(self._on_undo_progress, current, total, name, status)

            try:
                result = undo_last_run(on_progress=on_progress)
                GLib.idle_add(self._finish_undo, result, None)
            except Exception as exc:  # noqa: BLE001
                GLib.idle_add(self._finish_undo, None, str(exc))

        threading.Thread(target=work, daemon=True).start()

    def _on_undo_progress(self, current: int, total: int, name: str, status: str) -> bool:
        self._set_progress(current, total, f"{current} / {total}")
        self.status_label.set_text(f"Deshaciendo: {name}")
        return False

    def _finish_undo(self, result: dict | None, error: str | None) -> bool:
        self._set_busy(False)
        if error:
            self.status_label.set_text("Error al deshacer.")
            self._show_message("No se pudo deshacer", error, Gtk.MessageType.ERROR)
            return False
        assert result is not None
        restored = result.get("restored", 0)
        skipped = result.get("skipped", 0)
        errors = result.get("errors", [])
        cleaned = result.get("cleaned_dirs", 0)
        parts = [f"{restored} restaurado(s)"]
        if skipped:
            parts.append(f"{skipped} omitido(s)")
        if errors:
            parts.append(f"{len(errors)} problema(s)")
        if cleaned:
            parts.append(f"{cleaned} carpeta(s) vacía(s) limpiada(s)")
        summary = "Deshacer: " + ", ".join(parts) + "."
        self.summary_label.set_text(summary)
        self._set_progress(1, 1, "Completado")
        self.status_label.set_text("Deshacer completado.")
        msg = summary
        if errors:
            msg += "\n\n" + "\n".join(f"• {e}" for e in errors[:10])
            if len(errors) > 10:
                msg += f"\n… y {len(errors) - 10} más."
        self._show_message("Deshacer completado", msg, Gtk.MessageType.INFO if not errors else Gtk.MessageType.WARNING)
        self._refresh_undo_state()
        self._plan = []
        self.store.clear()
        self._update_selection_buttons()
        return False

    def _show_message(self, title: str, message: str, message_type: Gtk.MessageType) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=message_type,
            buttons=Gtk.ButtonsType.OK,
            text=title,
        )
        dialog.format_secondary_text(message)
        dialog.run()
        dialog.destroy()


def main() -> None:
    win = OrganizerWindow()
    def _on_destroy(*_args):
        try:
            win._persist_config()
        except Exception:
            pass
        Gtk.main_quit()
    win.connect("destroy", _on_destroy)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
