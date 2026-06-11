"""Pantalla de organización: previsualiza y ejecuta el ordenamiento."""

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
    RadioButton,
    RadioSet,
    Select,
    Static,
)

from photoshorter.core.organizer import (
    SCHEMES,
    ActionKind,
    Operation,
    PlannedAction,
    build_plan,
    execute_plan,
    scheme_by_key,
)
from photoshorter.core.scanner import scan_directory
from photoshorter.tui.screens.dialogs import ConfirmDialog, PathPickerDialog

# Texto mostrado en la columna "Acción" de la previsualización.
_ACTION_LABELS = {
    ActionKind.TRANSFER: "Transferir",
    ActionKind.SKIP_DUPLICATE: "Omitir (duplicado)",
    ActionKind.SKIP_IN_PLACE: "Omitir (ya ordenada)",
}


class OrganizeScreen(Screen[None]):
    """Configura el ordenamiento, muestra el plan y lo ejecuta bajo demanda.

    El flujo tiene dos pasos explícitos: "Analizar" construye el plan sin
    tocar el disco y lo vuelca en la tabla; "Ejecutar" aplica ese plan tras
    una confirmación. Mientras no haya plan, el botón de ejecutar permanece
    deshabilitado.
    """

    BINDINGS = [Binding("escape", "app.pop_screen", "Volver")]

    def __init__(self) -> None:
        super().__init__()
        self._plan: list[PlannedAction] | None = None

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="organize-form"):
            yield Label("Organizar fotografías", classes="screen-title")
            with Horizontal(classes="field-row"):
                yield Input(placeholder="Carpeta de origen", id="source-input")
                yield Button("Examinar", id="browse-source", classes="browse")
            with Horizontal(classes="field-row"):
                yield Input(placeholder="Carpeta de destino", id="dest-input")
                yield Button("Examinar", id="browse-dest", classes="browse")
            with Horizontal(classes="field-row"):
                yield Select(
                    [(f"{s.label}  ({s.example})", s.key) for s in SCHEMES],
                    value="year_month",
                    allow_blank=False,
                    id="scheme-select",
                )
                with RadioSet(id="operation-set"):
                    yield RadioButton("Mover", value=True, id="op-move")
                    yield RadioButton("Copiar", id="op-copy")
                yield Checkbox("Incluir subcarpetas", value=True, id="recursive-check")
                yield Checkbox("Omitir duplicados", value=True, id="skip-dup-check")
            with Horizontal(classes="field-row"):
                yield Button("Analizar", variant="primary", id="analyze")
                yield Button("Ejecutar plan", variant="success", id="execute",
                             disabled=True)
                yield Button("Volver", id="back")
        yield DataTable(id="plan-table")
        with Horizontal(id="organize-status"):
            yield Static("Configure las carpetas y pulse Analizar.", id="summary")
            yield ProgressBar(id="progress", show_eta=False)
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#plan-table", DataTable)
        table.add_columns("Archivo", "Destino", "Acción", "Fecha")
        table.cursor_type = "row"
        table.zebra_stripes = True

    # ------------------------------------------------------------------
    # Manejo de botones y diálogos
    # ------------------------------------------------------------------

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "browse-source":
            self._browse_into("#source-input", "Seleccione la carpeta de origen")
        elif event.button.id == "browse-dest":
            self._browse_into("#dest-input", "Seleccione la carpeta de destino")
        elif event.button.id == "analyze":
            self._start_analysis()
        elif event.button.id == "execute":
            self._confirm_execution()
        elif event.button.id == "back":
            self.app.pop_screen()

    def _browse_into(self, input_selector: str, title: str) -> None:
        """Abre el selector de carpetas y vuelca el resultado en el campo."""

        def apply(path: Path | None) -> None:
            if path is not None:
                self.query_one(input_selector, Input).value = str(path)

        self.app.push_screen(PathPickerDialog(title), apply)

    # ------------------------------------------------------------------
    # Fase 1: análisis (sin efectos en disco)
    # ------------------------------------------------------------------

    def _start_analysis(self) -> None:
        """Valida la configuración y lanza el análisis en segundo plano."""
        source = Path(self.query_one("#source-input", Input).value.strip())
        dest_raw = self.query_one("#dest-input", Input).value.strip()

        if not source.is_dir():
            self.notify("La carpeta de origen no existe.", severity="error")
            return
        if not dest_raw:
            self.notify("Indique una carpeta de destino.", severity="error")
            return

        self._plan = None
        self.query_one("#execute", Button).disabled = True
        self.query_one("#plan-table", DataTable).clear()
        self._set_summary("Analizando…")

        scheme = scheme_by_key(str(self.query_one("#scheme-select", Select).value))
        recursive = self.query_one("#recursive-check", Checkbox).value
        skip_duplicates = self.query_one("#skip-dup-check", Checkbox).value
        self._analyze(source, Path(dest_raw), scheme.key, recursive, skip_duplicates)

    @work(thread=True, exclusive=True)
    def _analyze(self, source: Path, dest: Path, scheme_key: str,
                 recursive: bool, skip_duplicates: bool) -> None:
        """Escanea el origen y construye el plan; corre en un hilo aparte."""
        try:
            photos = scan_directory(source, recursive=recursive)
            self.app.call_from_thread(
                self._set_summary, f"{len(photos)} fotografías encontradas. Planificando…"
            )
            plan = build_plan(
                photos,
                dest,
                scheme_by_key(scheme_key),
                skip_duplicates=skip_duplicates,
                on_progress=lambda done, total: self.app.call_from_thread(
                    self._set_progress, done, total
                ),
            )
        except Exception as exc:  # Errores imprevistos: se informan, no se propagan.
            self.app.call_from_thread(self.notify, f"Error durante el análisis: {exc}",
                                      severity="error")
            self.app.call_from_thread(self._set_summary, "El análisis falló.")
            return
        self.app.call_from_thread(self._show_plan, plan)

    def _show_plan(self, plan: list[PlannedAction]) -> None:
        """Vuelca el plan en la tabla y habilita la ejecución si procede."""
        self._plan = plan
        table = self.query_one("#plan-table", DataTable)
        table.clear()
        for action in plan:
            label = _ACTION_LABELS[action.kind]
            if action.renamed:
                label += " · renombrada"
            table.add_row(
                action.source.name,
                str(action.destination) if action.destination else "—",
                label,
                "EXIF" if action.date_source == "exif" else "Fecha de archivo",
            )

        transfers = sum(1 for a in plan if a.kind is ActionKind.TRANSFER)
        duplicates = sum(1 for a in plan if a.kind is ActionKind.SKIP_DUPLICATE)
        in_place = sum(1 for a in plan if a.kind is ActionKind.SKIP_IN_PLACE)
        self._set_summary(
            f"Plan listo: {transfers} a transferir, {duplicates} duplicados, "
            f"{in_place} ya ordenadas. Revise la tabla y pulse Ejecutar."
        )
        self.query_one("#execute", Button).disabled = transfers == 0

    # ------------------------------------------------------------------
    # Fase 2: ejecución
    # ------------------------------------------------------------------

    def _confirm_execution(self) -> None:
        """Pide confirmación explícita antes de modificar el disco."""
        if not self._plan:
            return
        operation = self._selected_operation()
        transfers = sum(1 for a in self._plan if a.kind is ActionKind.TRANSFER)
        verb = "moverán" if operation is Operation.MOVE else "copiarán"
        message = (
            f"Se {verb} {transfers} fotografías a la estructura de destino. "
            "La operación quedará registrada y podrá deshacerse desde el menú "
            "principal."
        )
        self.app.push_screen(
            ConfirmDialog(message, confirm_label="Ejecutar"),
            self._on_execution_confirmed,
        )

    def _on_execution_confirmed(self, confirmed: bool | None) -> None:
        if confirmed and self._plan:
            self.query_one("#execute", Button).disabled = True
            self.query_one("#analyze", Button).disabled = True
            self._set_summary("Ejecutando…")
            self._execute(self._plan, self._selected_operation())

    def _selected_operation(self) -> Operation:
        """Lee la operación elegida en el grupo de botones de radio."""
        move_selected = self.query_one("#op-move", RadioButton).value
        return Operation.MOVE if move_selected else Operation.COPY

    @work(thread=True, exclusive=True)
    def _execute(self, plan: list[PlannedAction], operation: Operation) -> None:
        """Aplica el plan en un hilo aparte y comunica el resultado."""
        result = execute_plan(
            plan,
            operation,
            on_progress=lambda done, total: self.app.call_from_thread(
                self._set_progress, done, total
            ),
        )
        self.app.call_from_thread(self._on_execution_finished, result)

    def _on_execution_finished(self, result) -> None:
        """Resume la ejecución y deja la pantalla lista para otra tanda."""
        self._plan = None
        self.query_one("#analyze", Button).disabled = False
        summary = (
            f"Hecho: {result.transferred} transferidas, {result.skipped} omitidas."
        )
        if result.errors:
            summary += f" {len(result.errors)} errores."
            self.notify(
                "Algunos archivos no se pudieron procesar:\n"
                + "\n".join(result.errors[:5]),
                severity="error",
            )
        else:
            self.notify("Organización completada.", severity="information")
        self._set_summary(summary + " Puede deshacerla desde el menú principal.")

    # ------------------------------------------------------------------
    # Utilidades de presentación
    # ------------------------------------------------------------------

    def _set_summary(self, text: str) -> None:
        self.query_one("#summary", Static).update(text)

    def _set_progress(self, done: int, total: int) -> None:
        self.query_one("#progress", ProgressBar).update(total=total, progress=done)
