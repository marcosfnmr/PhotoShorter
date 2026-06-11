"""Cálculo de hashes y comparación de archivos por contenido.

Dos fotografías se consideran idénticas cuando su hash SHA-256 coincide, con
independencia del nombre de archivo. A la inversa, dos archivos con el mismo
nombre pero hash distinto son fotografías diferentes. Para acelerar la
detección de duplicados sobre colecciones grandes existe también un "hash
rápido" que solo lee el principio del archivo y sirve como filtro previo.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

# Tamaño de bloque para la lectura incremental: equilibra memoria y velocidad.
_CHUNK_SIZE = 1024 * 1024  # 1 MiB

# Bytes leídos por el hash rápido. Suficiente para descartar archivos
# distintos sin leerlos enteros.
_QUICK_SAMPLE = 64 * 1024  # 64 KiB


def file_hash(path: Path, algorithm: str = "sha256") -> str:
    """Calcula el hash completo del archivo leyéndolo por bloques.

    La lectura incremental permite procesar archivos de cualquier tamaño con
    un consumo de memoria constante.
    """
    digest = hashlib.new(algorithm)
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def quick_hash(path: Path) -> str:
    """Calcula un hash parcial: tamaño del archivo más sus primeros bytes.

    No demuestra igualdad (dos archivos distintos podrían compartir cabecera),
    pero sí desigualdad: si dos archivos difieren en este hash, difieren con
    certeza. Por eso solo se usa como filtro antes del hash completo.
    """
    digest = hashlib.sha256()
    size = path.stat().st_size
    digest.update(str(size).encode("ascii"))
    with path.open("rb") as handle:
        digest.update(handle.read(_QUICK_SAMPLE))
    return digest.hexdigest()


def files_identical(first: Path, second: Path) -> bool:
    """Comprueba si dos archivos tienen exactamente el mismo contenido.

    La comparación es progresiva para evitar trabajo innecesario: primero el
    tamaño (gratis), después el hash rápido y solo al final el hash completo.
    """
    if first.stat().st_size != second.stat().st_size:
        return False
    if quick_hash(first) != quick_hash(second):
        return False
    return file_hash(first) == file_hash(second)
