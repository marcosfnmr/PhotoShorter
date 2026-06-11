"""Pantalla de comparación directa entre dos fotografías."""

from __future__ import annotations

from pathlib import Path

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Input, Label, Static

from photoshorter.core.hashing import file_hash
from photoshorter.core.metadata import get_capture_date
from photoshorter.tui.screens.dialogs import PathPickerDialog


class CompareScreen(Screen[None]):
    """Compara dos archivos por contenido (hash SHA-256).

    El veredicto distingue los dos casos que interesan al organizar fotos:
    archivos idénticos aunque se llamen distinto, y archivos con el mismo
    nombre pero contenido diferente.
    """

    BINDINGS = [Binding("escape", "app.pop_screen", "Volver")]

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="compare-form"):
            yield Label("Comparar dos fotografías", classes="screen-title")
            with Horizontal(classes="field-row"):
                yield Input(placeholder="Primera fotografía", id="first-input")
                yield Button("Examinar", id="browse-first", classes="browse")
            with Horizontal(classes="field-row"):
                yield Input(placeholder="Segunda fotografía", id="second-input")
                yield Button("Examinar", id="browse-second", classes="browse")
            with Horizontal(classes="field-row"):
                yield Button("Comparar", variant="primary", id="compare")
                yield Button("Volver", id="back")
        yield Static("Seleccione dos archivos y pulse Comparar.", id="compare-result")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "browse-first":
            self._browse_into("#first-input")
        elif event.button.id == "browse-second":
            self._browse_into("#second-input")
        elif event.button.id == "compare":
            self._start_comparison()
        elif event.button.id == "back":
            self.app.pop_screen()

    def _browse_into(self, input_selector: str) -> None:
        """Abre el selector en modo archivo y vuelca la ruta en el campo."""

        def apply(path: Path | None) -> None:
            if path is not None:
                self.query_one(input_selector, Input).value = str(path)

        self.app.push_screen(
            PathPickerDialog("Seleccione una fotografía", select_file=True), apply
        )

    def _start_comparison(self) -> None:
        first = Path(self.query_one("#first-input", Input).value.strip())
        second = Path(self.query_one("#second-input", Input).value.strip())
        for path in (first, second):
            if not path.is_file():
                self.notify(f"No es un archivo válido: {path}", severity="error")
                return
        self.query_one("#compare-result", Static).update("Comparando…")
        self._compare(first, second)

    @work(thread=True, exclusive=True)
    def _compare(self, first: Path, second: Path) -> None:
        """Calcula hashes y metadatos en un hilo aparte y muestra el informe."""
        try:
            report = self._build_report(first, second)
        except OSError as exc:
            self.app.call_from_thread(self.notify, f"Error al leer: {exc}",
                                      severity="error")
            return
        self.app.call_from_thread(
            self.query_one("#compare-result", Static).update, report
        )

    @staticmethod
    def _build_report(first: Path, second: Path) -> str:
        """Construye el informe de comparación con marcado de Rich."""
        hash_first = file_hash(first)
        hash_second = file_hash(second)
        identical = hash_first == hash_second
        same_name = first.name == second.name

        def describe(path: Path, digest: str) -> str:
            stat = path.stat()
            capture = get_capture_date(path)
            origin = "EXIF" if capture.source == "exif" else "fecha de archivo"
            return (
                f"[bold]{path}[/bold]\n"
                f"  Tamaño:   {stat.st_size:,} bytes\n"
                f"  Fecha:    {capture.value:%d/%m/%Y %H:%M:%S} ({origin})\n"
                f"  SHA-256:  {digest}"
            )

        if identical:
            verdict = "[bold green]Las fotografías son idénticas[/bold green]"
            if not same_name:
                verdict += " aunque sus nombres de archivo difieren."
            else:
                verdict += "."
        else:
            verdict = "[bold red]Las fotografías son distintas[/bold red]"
            if same_name:
                verdict += (
                    " a pesar de compartir nombre de archivo: el contenido "
                    "no coincide."
                )
            else:
                verdict += "."

        return (
            f"{describe(first, hash_first)}\n\n"
            f"{describe(second, hash_second)}\n\n"
            f"{verdict}"
        )
