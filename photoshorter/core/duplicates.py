"""Detección de fotografías duplicadas por contenido.

La búsqueda agrupa archivos idénticos byte a byte aunque tengan nombres,
rutas o fechas distintas. Para no calcular el hash completo de toda la
colección, la detección se hace en tres fases de filtrado:

1. Agrupar por tamaño: archivos de tamaño distinto no pueden ser iguales.
2. Dentro de cada grupo, agrupar por hash rápido (primeros 64 KiB).
3. Confirmar con el hash SHA-256 completo, que es el que se muestra.

Solo llegan a la fase cara (leer el archivo entero) los candidatos que han
superado las dos primeras.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from photoshorter.core.hashing import file_hash, quick_hash
from photoshorter.core.scanner import PhotoFile


@dataclass(frozen=True, slots=True)
class DuplicateGroup:
    """Conjunto de archivos con contenido idéntico.

    ``files`` siempre contiene al menos dos rutas, ordenadas alfabéticamente
    para que el resultado sea estable entre ejecuciones.
    """

    content_hash: str
    size: int
    files: tuple[Path, ...]

    @property
    def wasted_bytes(self) -> int:
        """Bytes ocupados por las copias redundantes (todas menos una)."""
        return self.size * (len(self.files) - 1)


def find_duplicates(
    photos: list[PhotoFile],
    on_progress: Callable[[int, int], None] | None = None,
) -> list[DuplicateGroup]:
    """Busca grupos de fotografías duplicadas dentro de ``photos``.

    Args:
        photos: Fotografías a analizar, normalmente el resultado de
            ``scanner.scan_directory``.
        on_progress: Llamada opcional ``(procesadas, total)`` que se invoca
            durante la fase de hashing para informar del avance.

    Returns:
        Lista de grupos de duplicados ordenada por espacio desperdiciado, de
        mayor a menor, para que lo más rentable de limpiar aparezca primero.
    """
    # Fase 1: agrupar por tamaño exacto.
    by_size: dict[int, list[PhotoFile]] = defaultdict(list)
    for photo in photos:
        by_size[photo.size].append(photo)
    size_candidates = [group for group in by_size.values() if len(group) > 1]

    # Fase 2: dentro de cada grupo de tamaño, agrupar por hash rápido.
    hash_candidates: list[list[PhotoFile]] = []
    for group in size_candidates:
        by_quick: dict[str, list[PhotoFile]] = defaultdict(list)
        for photo in group:
            try:
                by_quick[quick_hash(photo.path)].append(photo)
            except OSError:
                continue  # Archivo ilegible o desaparecido: se descarta.
        hash_candidates.extend(g for g in by_quick.values() if len(g) > 1)

    # Fase 3: confirmar con el hash completo.
    total = sum(len(group) for group in hash_candidates)
    processed = 0
    groups: list[DuplicateGroup] = []
    for group in hash_candidates:
        by_full: dict[str, list[PhotoFile]] = defaultdict(list)
        for photo in group:
            try:
                by_full[file_hash(photo.path)].append(photo)
            except OSError:
                continue
            processed += 1
            if on_progress is not None:
                on_progress(processed, total)
        for content_hash, members in by_full.items():
            if len(members) > 1:
                groups.append(
                    DuplicateGroup(
                        content_hash=content_hash,
                        size=members[0].size,
                        files=tuple(sorted(m.path for m in members)),
                    )
                )

    groups.sort(key=lambda g: g.wasted_bytes, reverse=True)
    return groups
