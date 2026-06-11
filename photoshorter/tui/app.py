"""Aplicación principal de la interfaz TUI."""

from __future__ import annotations

from textual.app import App
from textual.binding import Binding

from photoshorter import __version__
from photoshorter.tui.screens.main_menu import MainMenuScreen


class PhotoShorterApp(App[None]):
    """Aplicación Textual que orquesta las pantallas de PhotoShorter.

    La navegación funciona como una pila: el menú principal se apila al
    arrancar y cada sección se apila encima; la tecla Escape vuelve atrás.
    """

    TITLE = "PhotoShorter"
    SUB_TITLE = f"Organizador de fotografías · v{__version__}"
    CSS_PATH = "styles.tcss"

    BINDINGS = [
        Binding("ctrl+q", "quit", "Salir", priority=True),
    ]

    def on_mount(self) -> None:
        """Muestra el menú principal al arrancar."""
        self.push_screen(MainMenuScreen())
