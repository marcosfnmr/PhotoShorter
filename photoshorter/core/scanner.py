"""Escaneo de directorios en busca de fotografías.

El escáner recorre un directorio (opcionalmente de forma recursiva) y devuelve
los archivos cuya extensión corresponde a un formato de imagen conocido,
incluidos los formatos RAW más habituales de cámaras digitales.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

# Extensiones reconocidas como fotografía. Se comparan siempre en minúsculas.
SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    {
        # Formatos comunes
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp",
        ".heic", ".heif", ".avif",
        # Formatos RAW de cámara
        ".cr2", ".cr3", ".nef", ".nrw", ".arw", ".dng", ".orf", ".rw2",
        ".raf", ".pef", ".srw", ".x3f",
    }
)


@dataclass(frozen=True, slots=True)
class PhotoFile:
    """Fotografía encontrada durante el escaneo.

    Guarda los datos básicos que necesitan el resto de módulos: ruta, tamaño
    en bytes y fecha de última modificación (timestamp POSIX). El tamaño se
    captura en el momento del escaneo para poder agrupar por tamaño sin
    volver a consultar el disco.
    """

    path: Path
    size: int
    mtime: float


def is_photo(path: Path) -> bool:
    """Indica si la ruta apunta a un archivo con extensión de fotografía."""
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def iter_photos(root: Path, recursive: bool = True) -> Iterator[Path]:
    """Genera las rutas de fotografía contenidas en ``root``.

    Los directorios ocultos (cuyo nombre empieza por punto) se omiten para no
    recorrer papeleras, cachés de miniaturas y similares. Los errores de
    permisos se ignoran de forma silenciosa: un directorio ilegible no debe
    abortar el escaneo completo.
    """
    try:
        entries = sorted(root.iterdir())
    except (PermissionError, OSError):
        return

    for entry in entries:
        if entry.name.startswith("."):
            continue
        if entry.is_dir():
            if recursive:
                yield from iter_photos(entry, recursive=True)
        elif entry.is_file() and is_photo(entry):
            yield entry


def scan_directory(
    root: Path,
    recursive: bool = True,
    on_progress: Callable[[int], None] | None = None,
) -> list[PhotoFile]:
    """Escanea ``root`` y devuelve la lista de fotografías encontradas.

    Args:
        root: Directorio a explorar. Debe existir.
        recursive: Si es ``True`` se recorren también los subdirectorios.
        on_progress: Llamada opcional que recibe el número de fotos
            encontradas hasta el momento; útil para informar a la interfaz
            durante escaneos largos.

    Raises:
        NotADirectoryError: Si ``root`` no existe o no es un directorio.
    """
    if not root.is_dir():
        raise NotADirectoryError(f"No es un directorio válido: {root}")

    photos: list[PhotoFile] = []
    for path in iter_photos(root, recursive=recursive):
        try:
            stat = path.stat()
        except OSError:
            # El archivo pudo desaparecer entre el listado y el stat.
            continue
        photos.append(PhotoFile(path=path, size=stat.st_size, mtime=stat.st_mtime))
        if on_progress is not None:
            on_progress(len(photos))
    return photos
