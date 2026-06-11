"""Pantalla de detección y limpieza de fotografías duplicadas."""

from __future__ import annotations

from pathlib import Path

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import (
    Button,
    Checkbox,
    DataTable,
    Footer,
    Header,
    Input,
    Label,
    ProgressBar,
    Static,
)

from photoshorter.core.duplicates import DuplicateGroup, find_duplicates
from photoshorter.core.scanner import scan_directory
from photoshorter.tui.screens.dialogs import ConfirmDialog, PathPickerDialog


def _format_size(size: int) -> str:
    """Convierte bytes a una representación legible (KiB, MiB, GiB)."""
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{int(size)} B"  # Inalcanzable; satisface al analizador estático.


class DuplicatesScreen(Screen[None]):
    """Busca archivos con contenido idéntico y permite eliminar las copias.

    Tras la búsqueda, cada grupo de duplicados se numera en la tabla. La
    limpieza conserva el primer archivo de cada grupo (orden alfabético) y
    elimina el resto, siempre tras confirmación.
    """

    BINDINGS = [Binding("escape", "app.pop_screen", "Volver")]

    def __init__(self) -> None:
        super().__init__()
        self._groups: list[DuplicateGroup] | None = None

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="duplicates-form"):
            yield Label("Buscar duplicados", classes="screen-title")
            with Horizontal(classes="field-row"):
                yield Input(placeholder="Carpeta a analizar", id="dup-input")
                yield Button("Examinar", id="browse-dup", classes="browse")
                yield Checkbox("Incluir subcarpetas", value=True, id="dup-recursive")
            with Horizontal(classes="field-row"):
                yield Button("Buscar", variant="primary", id="search")
                yield Button("Eliminar copias redundantes", variant="error",
                             id="clean", disabled=True)
                yield Button("Volver", id="back")
        yield DataTable(id="dup-table")
        with Horizontal(id="duplicates-status"):
            yield Static("Indique una carpeta y pulse Buscar.", id="dup-summary")
            yield ProgressBar(id="dup-progress", show_eta=False)
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#dup-table", DataTable)
        table.add_columns("Grupo", "Archivo", "Tamaño", "SHA-256")
        table.cursor_type = "row"
        table.zebra_stripes = True

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "browse-dup":
            self.app.push_screen(
                PathPickerDialog("Seleccione la carpeta a analizar"),
                self._apply_picked_path,
            )
        elif event.button.id == "search":
            self._start_search()
        elif event.button.id == "clean":
            self._confirm_clean()
        elif event.button.id == "back":
            self.app.pop_screen()

    def _apply_picked_path(self, path: Path | None) -> None:
        if path is not None:
            self.query_one("#dup-input", Input).value = str(path)

    # ------------------------------------------------------------------
    # Búsqueda
    # ------------------------------------------------------------------

    def _start_search(self) -> None:
        root = Path(self.query_one("#dup-input", Input).value.strip())
        if not root.is_dir():
            self.notify("La carpeta indicada no existe.", severity="error")
            return
        self._groups = None
        self.query_one("#clean", Button).disabled = True
        self.query_one("#dup-table", DataTable).clear()
        self._set_summary("Buscando duplicados…")
        recursive = self.query_one("#dup-recursive", Checkbox).value
        self._search(root, recursive)

    @work(thread=True, exclusive=True)
    def _search(self, root: Path, recursive: bool) -> None:
        """Escanea y compara en un hilo aparte; el hashing puede tardar."""
        try:
            photos = scan_directory(root, recursive=recursive)
            self.app.call_from_thread(
                self._set_summary,
                f"{len(photos)} fotografías encontradas. Comparando contenido…",
            )
            groups = find_duplicates(
                photos,
                on_progress=lambda done, total: self.app.call_from_thread(
                    self._set_progress, done, total
                ),
            )
        except Exception as exc:
            self.app.call_from_thread(self.notify, f"Error en la búsqueda: {exc}",
                                      severity="error")
            self.app.call_from_thread(self._set_summary, "La búsqueda falló.")
            return
        self.app.call_from_thread(self._show_groups, groups)

    def _show_groups(self, groups: list[DuplicateGroup]) -> None:
        """Vuelca los grupos en la tabla y habilita la limpieza si hay algo."""
        self._groups = groups
        table = self.query_one("#dup-table", DataTable)
        table.clear()
        for number, group in enumerate(groups, start=1):
            for path in group.files:
                table.add_row(
                    str(number),
                    str(path),
                    _format_size(group.size),
                    group.content_hash[:16] + "…",
                )

        if not groups:
            self._set_summary("No se encontraron duplicados.")
            return
        redundant = sum(len(g.files) - 1 for g in groups)
        wasted = sum(g.wasted_bytes for g in groups)
        self._set_summary(
            f"{len(groups)} grupos de duplicados; {redundant} copias redundantes "
            f"ocupan {_format_size(wasted)}."
        )
        self.query_one("#clean", Button).disabled = False

    # ------------------------------------------------------------------
    # Limpieza
    # ------------------------------------------------------------------

    def _confirm_clean(self) -> None:
        if not self._groups:
            return
        redundant = sum(len(g.files) - 1 for g in self._groups)
        wasted = sum(g.wasted_bytes for g in self._groups)
        message = (
            f"Se eliminarán {redundant} archivos redundantes "
            f"({_format_size(wasted)}), conservando una copia de cada grupo.\n\n"
            "Esta acción no puede deshacerse."
        )
        self.app.push_screen(
            ConfirmDialog(message, confirm_label="Eliminar"),
            self._on_clean_confirmed,
        )

    def _on_clean_confirmed(self, confirmed: bool | None) -> None:
        if confirmed and self._groups:
            self.query_one("#clean", Button).disabled = True
            self._clean(self._groups)

    @work(thread=True, exclusive=True)
    def _clean(self, groups: list[DuplicateGroup]) -> None:
        """Borra las copias redundantes conservando el primer archivo."""
        deleted = 0
        failures = 0
        for group in groups:
            for path in group.files[1:]:
                try:
                    path.unlink()
                    deleted += 1
                except OSError:
                    failures += 1
        self.app.call_from_thread(self._on_clean_finished, deleted, failures)

    def _on_clean_finished(self, deleted: int, failures: int) -> None:
        self._groups = None
        self.query_one("#dup-table", DataTable).clear()
        summary = f"Limpieza completada: {deleted} archivos eliminados."
        if failures:
            summary += f" {failures} no se pudieron borrar."
            self.notify(summary, severity="warning")
        else:
            self.notify(summary, severity="information")
        self._set_summary(summary)

    # ------------------------------------------------------------------
    # Utilidades de presentación
    # ------------------------------------------------------------------

    def _set_summary(self, text: str) -> None:
        self.query_one("#dup-summary", Static).update(text)

    def _set_progress(self, done: int, total: int) -> None:
        self.query_one("#dup-progress", ProgressBar).update(total=total, progress=done)
