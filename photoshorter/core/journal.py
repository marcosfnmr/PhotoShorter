"""Registro de operaciones ejecutadas (diario) y función de deshacer.

Cada vez que se ejecuta un plan de ordenamiento se guarda un archivo JSON en
``~/.photoshorter/`` con la lista de movimientos o copias realizados. Esto
permite revertir la última operación: los archivos movidos vuelven a su
origen y las copias creadas se eliminan.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# Directorio donde se acumulan los diarios, uno por ejecución.
JOURNAL_DIR = Path.home() / ".photoshorter"


@dataclass(frozen=True, slots=True)
class JournalEntry:
    """Acción individual registrada: un archivo que fue movido o copiado."""

    action: str  # "move" o "copy"
    source: str  # Ruta original del archivo.
    destination: str  # Ruta donde quedó tras la operación.


@dataclass(frozen=True, slots=True)
class UndoResult:
    """Resumen del proceso de deshacer: cuántas acciones se revirtieron."""

    reverted: int
    failed: int
    journal: Path


def save_journal(entries: list[JournalEntry]) -> Path:
    """Guarda el diario de una ejecución y devuelve su ruta.

    El nombre incluye la fecha y hora con microsegundos para que dos
    ejecuciones consecutivas nunca colisionen.
    """
    JOURNAL_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = JOURNAL_DIR / f"journal-{stamp}.json"
    payload = [
        {"action": e.action, "source": e.source, "destination": e.destination}
        for e in entries
    ]
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def latest_journal() -> Path | None:
    """Devuelve la ruta del diario más reciente, o ``None`` si no hay ninguno."""
    if not JOURNAL_DIR.is_dir():
        return None
    journals = sorted(JOURNAL_DIR.glob("journal-*.json"))
    return journals[-1] if journals else None


def undo_last() -> UndoResult | None:
    """Revierte la última operación registrada.

    Los movimientos se deshacen devolviendo cada archivo a su ruta original;
    las copias se deshacen borrando el archivo creado en destino. El diario
    se elimina al terminar para que un segundo "deshacer" actúe sobre la
    operación anterior. Devuelve ``None`` si no hay nada que deshacer.
    """
    journal = latest_journal()
    if journal is None:
        return None

    entries = json.loads(journal.read_text(encoding="utf-8"))
    reverted = 0
    failed = 0
    # Se recorre en orden inverso para deshacer primero lo último que se hizo.
    for entry in reversed(entries):
        source = Path(entry["source"])
        destination = Path(entry["destination"])
        try:
            if entry["action"] == "move":
                # Solo se restaura si el destino sigue existiendo y el origen
                # no ha sido ocupado por otro archivo mientras tanto.
                if destination.is_file() and not source.exists():
                    source.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(destination), str(source))
                    reverted += 1
                else:
                    failed += 1
            elif entry["action"] == "copy":
                if destination.is_file():
                    destination.unlink()
                    reverted += 1
                else:
                    failed += 1
        except OSError:
            failed += 1

    journal.unlink(missing_ok=True)
    return UndoResult(reverted=reverted, failed=failed, journal=journal)
