"""Extracción de la fecha de captura de una fotografía.

La fecha se obtiene preferentemente de los metadatos EXIF (campo
``DateTimeOriginal`` y alternativas) y, si el archivo no los tiene o el
formato no es legible por Pillow (por ejemplo, muchos RAW), se recurre a la
fecha de modificación del archivo en disco.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import ExifTags, Image, UnidentifiedImageError

# Orden de preferencia de los campos EXIF de fecha. DateTimeOriginal es el
# momento del disparo; DateTimeDigitized, el de digitalización (relevante en
# escaneos); DateTime, la última modificación registrada por la cámara.
_EXIF_DATE_FORMAT = "%Y:%m:%d %H:%M:%S"


@dataclass(frozen=True, slots=True)
class CaptureDate:
    """Fecha de captura resuelta para una fotografía.

    El campo ``source`` indica de dónde salió la fecha: ``"exif"`` cuando se
    leyó de los metadatos o ``"mtime"`` cuando se usó la fecha del sistema de
    archivos como último recurso.
    """

    value: datetime
    source: str


def _parse_exif_datetime(raw: object) -> datetime | None:
    """Convierte un valor EXIF de fecha en ``datetime``.

    Devuelve ``None`` si el valor está vacío o no respeta el formato estándar
    ``YYYY:MM:DD HH:MM:SS`` (hay cámaras y editores que escriben basura).
    """
    if not isinstance(raw, str):
        return None
    try:
        return datetime.strptime(raw.strip(), _EXIF_DATE_FORMAT)
    except ValueError:
        return None


def _read_exif_date(path: Path) -> datetime | None:
    """Lee la fecha de captura desde los metadatos EXIF, si existen."""
    try:
        with Image.open(path) as image:
            exif = image.getexif()
            if not exif:
                return None
            # DateTimeOriginal y DateTimeDigitized viven en el sub-IFD Exif;
            # DateTime, en el IFD principal.
            exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
            candidates = (
                exif_ifd.get(ExifTags.Base.DateTimeOriginal),
                exif_ifd.get(ExifTags.Base.DateTimeDigitized),
                exif.get(ExifTags.Base.DateTime),
            )
    except (UnidentifiedImageError, OSError, ValueError):
        return None

    for raw in candidates:
        parsed = _parse_exif_datetime(raw)
        if parsed is not None:
            return parsed
    return None


def get_capture_date(path: Path) -> CaptureDate:
    """Devuelve la fecha de captura de ``path`` con su procedencia.

    Nunca lanza excepciones por metadatos corruptos: ante cualquier problema
    de lectura, la fecha de modificación del archivo actúa como respaldo.
    """
    exif_date = _read_exif_date(path)
    if exif_date is not None:
        return CaptureDate(value=exif_date, source="exif")
    return CaptureDate(
        value=datetime.fromtimestamp(path.stat().st_mtime),
        source="mtime",
    )
