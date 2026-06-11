"""Planificación y ejecución del ordenamiento de fotografías.

El ordenamiento se hace en dos fases deliberadamente separadas:

1. ``build_plan`` calcula, sin tocar el disco, qué se haría con cada foto:
   a qué carpeta iría según su fecha de captura y el esquema elegido, si se
   omitiría por ser un duplicado exacto o si habría que renombrarla por
   chocar con un archivo distinto del mismo nombre.
2. ``execute_plan`` aplica ese plan (moviendo o copiando) y registra cada
   acción en un diario que después permite deshacer la operación.

Esta separación hace posible la previsualización: el usuario revisa el plan
completo antes de confirmar nada.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Callable

from photoshorter.core.hashing import file_hash, files_identical
from photoshorter.core.journal import JournalEntry, save_journal
from photoshorter.core.metadata import get_capture_date
from photoshorter.core.scanner import PhotoFile

# Nombres de mes en español, usados por los esquemas con nombre de mes.
# Se definen aquí para no depender de la configuración regional del sistema.
MONTH_NAMES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)


class Operation(Enum):
    """Tipo de operación sobre los archivos: mover o copiar."""

    MOVE = "move"
    COPY = "copy"


class ActionKind(Enum):
    """Resultado planificado para cada fotografía."""

    TRANSFER = "transfer"  # Se moverá o copiará al destino calculado.
    SKIP_DUPLICATE = "skip_duplicate"  # Ya existe una copia idéntica.
    SKIP_IN_PLACE = "skip_in_place"  # Ya está exactamente donde debe estar.


@dataclass(frozen=True, slots=True)
class Scheme:
    """Esquema de carpetas de destino.

    ``build`` recibe la fecha de captura y devuelve la ruta relativa de la
    carpeta donde debe quedar la foto.
    """

    key: str
    label: str
    example: str
    build: Callable[[datetime], Path]


# Esquemas disponibles, en el orden en que se ofrecen en la interfaz.
SCHEMES: tuple[Scheme, ...] = (
    Scheme(
        key="year",
        label="Año",
        example="2024/",
        build=lambda d: Path(f"{d.year:04d}"),
    ),
    Scheme(
        key="year_month",
        label="Año / Mes",
        example="2024/03/",
        build=lambda d: Path(f"{d.year:04d}") / f"{d.month:02d}",
    ),
    Scheme(
        key="year_month_day",
        label="Año / Mes / Día",
        example="2024/03/15/",
        build=lambda d: Path(f"{d.year:04d}") / f"{d.month:02d}" / f"{d.day:02d}",
    ),
    Scheme(
        key="year_dash_month",
        label="Año-Mes (carpeta única)",
        example="2024-03/",
        build=lambda d: Path(f"{d.year:04d}-{d.month:02d}"),
    ),
    Scheme(
        key="year_month_named",
        label="Año / Mes con nombre",
        example="2024/03 - marzo/",
        build=lambda d: Path(f"{d.year:04d}") / f"{d.month:02d} - {MONTH_NAMES[d.month - 1]}",
    ),
    Scheme(
        key="year_date",
        label="Año / Fecha completa",
        example="2024/2024-03-15/",
        build=lambda d: Path(f"{d.year:04d}") / f"{d.year:04d}-{d.month:02d}-{d.day:02d}",
    ),
)


def scheme_by_key(key: str) -> Scheme:
    """Recupera un esquema por su clave; falla pronto si la clave no existe."""
    for scheme in SCHEMES:
        if scheme.key == key:
            return scheme
    raise KeyError(f"Esquema desconocido: {key}")


@dataclass(frozen=True, slots=True)
class PlannedAction:
    """Decisión tomada para una fotografía concreta dentro del plan."""

    source: Path
    destination: Path | None  # None cuando la foto se omite.
    kind: ActionKind
    date_source: str  # "exif" o "mtime", para mostrarlo en la previsualización.
    renamed: bool  # True si hubo que añadir un sufijo por colisión de nombre.


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    """Resumen de una ejecución: contadores y ruta del diario generado."""

    transferred: int
    skipped: int
    errors: list[str]
    journal: Path | None


def _candidate_names(name: str) -> "Callable[[int], str]":
    """Devuelve una función que genera nombres alternativos para ``name``.

    El índice 0 produce el nombre original; los siguientes añaden un sufijo
    numérico antes de la extensión: ``foto.jpg``, ``foto_1.jpg``, ``foto_2.jpg``…
    """
    stem, dot, suffix = name.rpartition(".")
    if not dot:  # Archivo sin extensión.
        stem, suffix = name, ""

    def candidate(index: int) -> str:
        if index == 0:
            return name
        return f"{stem}_{index}.{suffix}" if suffix else f"{stem}_{index}"

    return candidate


def _duplicate_in_directory(photo: PhotoFile, target_dir: Path) -> bool:
    """Comprueba si en ``target_dir`` ya existe un archivo idéntico a la foto.

    Solo se comparan los archivos del mismo tamaño, de modo que el coste de
    leer contenido queda limitado a los candidatos plausibles.
    """
    if not target_dir.is_dir():
        return False
    for existing in target_dir.iterdir():
        try:
            if (
                existing.is_file()
                and existing != photo.path
                and existing.stat().st_size == photo.size
                and files_identical(photo.path, existing)
            ):
                return True
        except OSError:
            continue
    return False


def build_plan(
    photos: list[PhotoFile],
    destination_root: Path,
    scheme: Scheme,
    skip_duplicates: bool = True,
    on_progress: Callable[[int, int], None] | None = None,
) -> list[PlannedAction]:
    """Calcula el plan de ordenamiento sin modificar nada en disco.

    Para cada fotografía se resuelve su carpeta de destino a partir de la
    fecha de captura y se decide qué hacer ante colisiones:

    - Con ``skip_duplicates`` activo, una foto se omite si su contenido ya
      existe en la carpeta de destino o si otra foto idéntica del mismo lote
      va a parar a esa carpeta, aunque los nombres no coincidan.
    - Si en el destino hay un archivo con el mismo nombre pero contenido
      distinto, se busca un nombre alternativo con sufijo numérico: dos
      fotos diferentes nunca se pisan aunque se llamen igual.

    Args:
        photos: Fotografías a ordenar.
        destination_root: Carpeta raíz bajo la que se crea la estructura.
        scheme: Esquema de carpetas elegido.
        skip_duplicates: Omitir fotos cuyo contenido ya esté en el destino.
        on_progress: Llamada opcional ``(procesadas, total)``.
    """
    plan: list[PlannedAction] = []
    # Destinos ya reservados por el propio plan, para detectar colisiones
    # entre fotos del mismo lote antes de que existan en disco.
    reserved: dict[Path, Path] = {}
    # Contenido ya asignado a cada carpeta de destino: (carpeta, hash).
    planned_hashes: set[tuple[Path, str]] = set()

    for index, photo in enumerate(photos, start=1):
        capture = get_capture_date(photo.path)
        target_dir = destination_root / scheme.build(capture.value)
        candidate = _candidate_names(photo.path.name)

        action: PlannedAction | None = None

        if skip_duplicates:
            try:
                content_hash = file_hash(photo.path)
            except OSError:
                content_hash = None
            if content_hash is not None and (
                (target_dir, content_hash) in planned_hashes
                or _duplicate_in_directory(photo, target_dir)
            ):
                action = PlannedAction(photo.path, None, ActionKind.SKIP_DUPLICATE,
                                       capture.source, renamed=False)
            elif content_hash is not None:
                planned_hashes.add((target_dir, content_hash))
        attempt = 0
        while action is None:
            target = target_dir / candidate(attempt)

            if target == photo.path:
                # La foto ya está exactamente donde le corresponde.
                action = PlannedAction(photo.path, None, ActionKind.SKIP_IN_PLACE,
                                       capture.source, renamed=False)
            elif target in reserved:
                # Otra foto del lote ya reclamó este nombre.
                if files_identical(photo.path, reserved[target]):
                    action = PlannedAction(photo.path, None, ActionKind.SKIP_DUPLICATE,
                                           capture.source, renamed=False)
                else:
                    attempt += 1  # Mismo nombre, contenido distinto: renombrar.
            elif target.exists():
                # Ya hay un archivo en disco con ese nombre.
                if files_identical(photo.path, target):
                    action = PlannedAction(photo.path, None, ActionKind.SKIP_DUPLICATE,
                                           capture.source, renamed=False)
                else:
                    attempt += 1
            else:
                reserved[target] = photo.path
                action = PlannedAction(photo.path, target, ActionKind.TRANSFER,
                                       capture.source, renamed=attempt > 0)

        plan.append(action)
        if on_progress is not None:
            on_progress(index, len(photos))

    return plan


def execute_plan(
    plan: list[PlannedAction],
    operation: Operation,
    on_progress: Callable[[int, int], None] | None = None,
) -> ExecutionResult:
    """Ejecuta un plan generado por ``build_plan``.

    Crea las carpetas necesarias, mueve o copia cada archivo marcado como
    ``TRANSFER`` y guarda un diario con lo realizado para poder deshacerlo.
    Los errores individuales (permisos, disco lleno en un archivo concreto)
    no detienen el resto de la ejecución: se acumulan y se devuelven en el
    resumen.
    """
    transferred = 0
    skipped = 0
    errors: list[str] = []
    entries: list[JournalEntry] = []
    total = len(plan)

    for index, action in enumerate(plan, start=1):
        if action.kind is not ActionKind.TRANSFER or action.destination is None:
            skipped += 1
        else:
            try:
                action.destination.parent.mkdir(parents=True, exist_ok=True)
                if operation is Operation.MOVE:
                    shutil.move(str(action.source), str(action.destination))
                else:
                    # copy2 conserva las marcas de tiempo y metadatos básicos.
                    shutil.copy2(str(action.source), str(action.destination))
                entries.append(
                    JournalEntry(
                        action=operation.value,
                        source=str(action.source),
                        destination=str(action.destination),
                    )
                )
                transferred += 1
            except OSError as exc:
                errors.append(f"{action.source}: {exc}")
        if on_progress is not None:
            on_progress(index, total)

    journal = save_journal(entries) if entries else None
    return ExecutionResult(
        transferred=transferred,
        skipped=skipped,
        errors=errors,
        journal=journal,
    )
