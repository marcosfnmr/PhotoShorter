"""Menú principal de la aplicación."""

from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Center, Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Static

from photoshorter.core import journal
from photoshorter.tui.screens.compare import CompareScreen
from photoshorter.tui.screens.dialogs import ConfirmDialog
from photoshorter.tui.screens.duplicates import DuplicatesScreen
from photoshorter.tui.screens.organize import OrganizeScreen

# Logotipo en caracteres de bloque; evita depender de fuentes externas.
_LOGO = (
    "█▀█ █ █ █▀█ ▀█▀ █▀█ █▀ █ █ █▀█ █▀█ ▀█▀ █▀▀ █▀█\n"
    "█▀▀ █▀█ █▄█  █  █▄█ ▄█ █▀█ █▄█ █▀▄  █  █▄▄ █▀▄"
)


class MainMenuScreen(Screen[None]):
    """Pantalla inicial con el acceso a cada sección de la aplicación."""

    def compose(self) -> ComposeResult:
        yield Header()
        with Center(id="menu-center"):
            with Vertical(id="menu-panel"):
                yield Static(_LOGO, id="menu-logo")
                yield Static(
                    "Ordene su colección de fotografías desde la terminal",
                    id="menu-tagline",
                )
                yield Button("Organizar fotografías", variant="primary", id="menu-organize")
                yield Button("Buscar duplicados", id="menu-duplicates")
                yield Button("Comparar dos fotografías", id="menu-compare")
                yield Button("Deshacer última operación", id="menu-undo")
                yield Button("Salir", variant="default", id="menu-quit")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Navega a la sección elegida."""
        if event.button.id == "menu-organize":
            self.app.push_screen(OrganizeScreen())
        elif event.button.id == "menu-duplicates":
            self.app.push_screen(DuplicatesScreen())
        elif event.button.id == "menu-compare":
            self.app.push_screen(CompareScreen())
        elif event.button.id == "menu-undo":
            self._confirm_undo()
        elif event.button.id == "menu-quit":
            self.app.exit()

    def _confirm_undo(self) -> None:
        """Pide confirmación antes de revertir la última operación."""
        last = journal.latest_journal()
        if last is None:
            self.notify("No hay ninguna operación registrada que deshacer.",
                        severity="warning")
            return
        message = (
            "Se revertirá la última operación ejecutada: los archivos movidos "
            "volverán a su origen y las copias creadas se eliminarán.\n\n"
            f"Diario: {last.name}"
        )
        self.app.push_screen(
            ConfirmDialog(message, confirm_label="Deshacer"),
            self._on_undo_confirmed,
        )

    def _on_undo_confirmed(self, confirmed: bool | None) -> None:
        if confirmed:
            self._run_undo()

    @work(thread=True, exclusive=True)
    def _run_undo(self) -> None:
        """Ejecuta el deshacer en un hilo para no bloquear la interfaz."""
        result = journal.undo_last()
        if result is None:
            message = "No hay ninguna operación registrada que deshacer."
            severity = "warning"
        elif result.failed:
            message = (
                f"Revertidas {result.reverted} acciones; {result.failed} no se "
                "pudieron deshacer (archivos movidos o eliminados después)."
            )
            severity = "warning"
        else:
            message = f"Operación deshecha: {result.reverted} acciones revertidas."
            severity = "information"
        self.app.call_from_thread(self.notify, message, severity=severity)
