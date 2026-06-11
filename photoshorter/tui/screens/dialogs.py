"""Diálogos modales reutilizables: confirmación y selección de rutas."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, DirectoryTree, Label, Static

from photoshorter.core.scanner import is_photo


class ConfirmDialog(ModalScreen[bool]):
    """Diálogo de confirmación con dos botones.

    Devuelve ``True`` si el usuario confirma y ``False`` en caso contrario.
    Se usa antes de cualquier acción que modifique archivos en disco.
    """

    BINDINGS = [Binding("escape", "dismiss(False)", "Cancelar")]

    def __init__(self, message: str, confirm_label: str = "Confirmar") -> None:
        super().__init__()
        self._message = message
        self._confirm_label = confirm_label

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-dialog"):
            yield Label("Confirmación requerida", id="confirm-title")
            yield Static(self._message, id="confirm-message")
            with Horizontal(id="confirm-buttons"):
                yield Button(self._confirm_label, variant="error", id="confirm-yes")
                yield Button("Cancelar", variant="default", id="confirm-no")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "confirm-yes")


class _FilteredTree(DirectoryTree):
    """Árbol de directorios que oculta archivos irrelevantes.

    En modo directorio muestra solo carpetas; en modo archivo muestra además
    los archivos con extensión de fotografía. Las entradas ocultas (con
    nombre que empieza por punto) se omiten siempre.
    """

    def __init__(self, path: Path, select_file: bool) -> None:
        super().__init__(path)
        self._select_file = select_file

    def filter_paths(self, paths: Iterable[Path]) -> Iterable[Path]:
        for path in paths:
            if path.name.startswith("."):
                continue
            if path.is_dir() or (self._select_file and is_photo(path)):
                yield path


class PathPickerDialog(ModalScreen[Path | None]):
    """Selector de rutas basado en un árbol de directorios.

    Según el parámetro ``select_file`` permite elegir una carpeta o un
    archivo de fotografía. Devuelve la ruta elegida o ``None`` si se cancela.
    """

    BINDINGS = [Binding("escape", "dismiss(None)", "Cancelar")]

    def __init__(self, title: str, select_file: bool = False) -> None:
        super().__init__()
        self._title = title
        self._select_file = select_file
        self._selected: Path | None = None

    def compose(self) -> ComposeResult:
        start = Path.home() if Path.home().is_dir() else Path("/")
        with Vertical(id="picker-dialog"):
            yield Label(self._title, id="picker-title")
            yield _FilteredTree(start, select_file=self._select_file)
            yield Static("Sin selección", id="picker-selected")
            with Horizontal(id="picker-buttons"):
                yield Button("Seleccionar", variant="primary", id="picker-ok")
                yield Button("Cancelar", variant="default", id="picker-cancel")

    def _set_selection(self, path: Path) -> None:
        """Guarda la ruta marcada en el árbol y la refleja en pantalla."""
        self._selected = path
        self.query_one("#picker-selected", Static).update(str(path))

    def on_directory_tree_directory_selected(
        self, event: DirectoryTree.DirectorySelected
    ) -> None:
        if not self._select_file:
            self._set_selection(event.path)

    def on_directory_tree_file_selected(
        self, event: DirectoryTree.FileSelected
    ) -> None:
        if self._select_file:
            self._set_selection(event.path)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "picker-ok":
            if self._selected is None:
                self.notify("Marque primero una ruta en el árbol.", severity="warning")
                return
            self.dismiss(self._selected)
        else:
            self.dismiss(None)
