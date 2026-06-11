"""Pruebas del núcleo: escaneo, hashing, duplicados, ordenamiento y deshacer.

Las pruebas trabajan sobre archivos reales creados en directorios temporales
de pytest; no se simula el sistema de archivos.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from photoshorter.core import journal
from photoshorter.core.duplicates import find_duplicates
from photoshorter.core.hashing import file_hash, files_identical
from photoshorter.core.metadata import get_capture_date
from photoshorter.core.organizer import (
    ActionKind,
    Operation,
    build_plan,
    execute_plan,
    scheme_by_key,
)
from photoshorter.core.scanner import scan_directory


def make_photo(path: Path, content: bytes) -> Path:
    """Crea un archivo de prueba con el contenido indicado."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def set_mtime(path: Path, moment: datetime) -> None:
    """Fija la fecha de modificación de un archivo."""
    stamp = moment.timestamp()
    os.utime(path, (stamp, stamp))


@pytest.fixture(autouse=True)
def isolated_journal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Redirige el diario a un directorio temporal en todas las pruebas."""
    monkeypatch.setattr(journal, "JOURNAL_DIR", tmp_path / "journals")


class TestScanner:
    def test_solo_encuentra_extensiones_de_foto(self, tmp_path: Path) -> None:
        make_photo(tmp_path / "a.jpg", b"jpg")
        make_photo(tmp_path / "b.PNG", b"png")  # Mayúsculas: también cuenta.
        make_photo(tmp_path / "notas.txt", b"texto")
        photos = scan_directory(tmp_path)
        assert sorted(p.path.name for p in photos) == ["a.jpg", "b.PNG"]

    def test_omite_directorios_ocultos_y_respeta_recursividad(
        self, tmp_path: Path
    ) -> None:
        make_photo(tmp_path / "sub" / "c.jpg", b"c")
        make_photo(tmp_path / ".cache" / "d.jpg", b"d")
        assert len(scan_directory(tmp_path, recursive=True)) == 1
        assert len(scan_directory(tmp_path, recursive=False)) == 0


class TestHashing:
    def test_identicos_con_nombres_distintos(self, tmp_path: Path) -> None:
        first = make_photo(tmp_path / "uno.jpg", b"mismo contenido")
        second = make_photo(tmp_path / "dos.jpg", b"mismo contenido")
        assert files_identical(first, second)
        assert file_hash(first) == file_hash(second)

    def test_distintos_con_mismo_nombre_y_tamano(self, tmp_path: Path) -> None:
        first = make_photo(tmp_path / "a" / "foto.jpg", b"contenido A")
        second = make_photo(tmp_path / "b" / "foto.jpg", b"contenido B")
        assert first.stat().st_size == second.stat().st_size
        assert not files_identical(first, second)


class TestDuplicates:
    def test_agrupa_copias_identicas(self, tmp_path: Path) -> None:
        make_photo(tmp_path / "original.jpg", b"foto repetida")
        make_photo(tmp_path / "copia1.jpg", b"foto repetida")
        make_photo(tmp_path / "sub" / "copia2.jpg", b"foto repetida")
        make_photo(tmp_path / "unica.jpg", b"foto irrepetible")

        groups = find_duplicates(scan_directory(tmp_path))

        assert len(groups) == 1
        assert len(groups[0].files) == 3
        assert groups[0].wasted_bytes == 2 * len(b"foto repetida")

    def test_sin_duplicados(self, tmp_path: Path) -> None:
        make_photo(tmp_path / "a.jpg", b"aaa")
        make_photo(tmp_path / "b.jpg", b"bbb")
        assert find_duplicates(scan_directory(tmp_path)) == []


class TestMetadata:
    def test_lee_fecha_exif(self, tmp_path: Path) -> None:
        path = tmp_path / "con_exif.jpg"
        image = Image.new("RGB", (8, 8), "red")
        exif = Image.Exif()
        exif[306] = "2021:07:04 12:30:00"  # 306 = DateTime (IFD principal).
        image.save(path, exif=exif)

        capture = get_capture_date(path)
        assert capture.source == "exif"
        assert capture.value == datetime(2021, 7, 4, 12, 30, 0)

    def test_recurre_a_mtime_sin_exif(self, tmp_path: Path) -> None:
        path = make_photo(tmp_path / "sin_exif.jpg", b"sin metadatos")
        set_mtime(path, datetime(2019, 2, 10, 9, 0, 0))

        capture = get_capture_date(path)
        assert capture.source == "mtime"
        assert capture.value == datetime(2019, 2, 10, 9, 0, 0)


class TestOrganizer:
    def test_plan_usa_el_esquema_elegido(self, tmp_path: Path) -> None:
        photo = make_photo(tmp_path / "origen" / "viaje.jpg", b"viaje")
        set_mtime(photo, datetime(2023, 5, 17, 8, 0, 0))
        dest = tmp_path / "destino"

        plan = build_plan(
            scan_directory(tmp_path / "origen"), dest,
            scheme_by_key("year_month_day"),
        )

        assert plan[0].kind is ActionKind.TRANSFER
        assert plan[0].destination == dest / "2023" / "05" / "17" / "viaje.jpg"

    def test_renombra_colision_de_nombre_con_contenido_distinto(
        self, tmp_path: Path
    ) -> None:
        moment = datetime(2022, 1, 1, 10, 0, 0)
        first = make_photo(tmp_path / "origen" / "a" / "foto.jpg", b"primera")
        second = make_photo(tmp_path / "origen" / "b" / "foto.jpg", b"segunda")
        set_mtime(first, moment)
        set_mtime(second, moment)

        plan = build_plan(
            scan_directory(tmp_path / "origen"), tmp_path / "destino",
            scheme_by_key("year_month"),
        )

        destinations = sorted(str(a.destination) for a in plan)
        assert destinations[0].endswith("foto.jpg")
        assert destinations[1].endswith("foto_1.jpg")
        assert any(a.renamed for a in plan)

    def test_omite_duplicado_exacto_dentro_del_lote(self, tmp_path: Path) -> None:
        moment = datetime(2022, 1, 1, 10, 0, 0)
        first = make_photo(tmp_path / "origen" / "a" / "foto.jpg", b"igual")
        second = make_photo(tmp_path / "origen" / "b" / "foto.jpg", b"igual")
        set_mtime(first, moment)
        set_mtime(second, moment)

        plan = build_plan(
            scan_directory(tmp_path / "origen"), tmp_path / "destino",
            scheme_by_key("year_month"),
        )

        kinds = [a.kind for a in plan]
        assert kinds.count(ActionKind.TRANSFER) == 1
        assert kinds.count(ActionKind.SKIP_DUPLICATE) == 1

    def test_omite_duplicado_con_nombre_distinto(self, tmp_path: Path) -> None:
        moment = datetime(2022, 3, 9, 10, 0, 0)
        first = make_photo(tmp_path / "origen" / "playa.jpg", b"misma foto")
        second = make_photo(tmp_path / "origen" / "playa (copia).jpg", b"misma foto")
        set_mtime(first, moment)
        set_mtime(second, moment)

        plan = build_plan(
            scan_directory(tmp_path / "origen"), tmp_path / "destino",
            scheme_by_key("year_month"), skip_duplicates=True,
        )

        kinds = [a.kind for a in plan]
        assert kinds.count(ActionKind.TRANSFER) == 1
        assert kinds.count(ActionKind.SKIP_DUPLICATE) == 1

    def test_conserva_duplicados_si_se_desactiva_la_opcion(
        self, tmp_path: Path
    ) -> None:
        moment = datetime(2022, 3, 9, 10, 0, 0)
        first = make_photo(tmp_path / "origen" / "playa.jpg", b"misma foto")
        second = make_photo(tmp_path / "origen" / "playa (copia).jpg", b"misma foto")
        set_mtime(first, moment)
        set_mtime(second, moment)

        plan = build_plan(
            scan_directory(tmp_path / "origen"), tmp_path / "destino",
            scheme_by_key("year_month"), skip_duplicates=False,
        )

        assert all(a.kind is ActionKind.TRANSFER for a in plan)

    def test_ejecuta_movimiento_y_lo_deshace(self, tmp_path: Path) -> None:
        photo = make_photo(tmp_path / "origen" / "fiesta.jpg", b"fiesta")
        set_mtime(photo, datetime(2020, 12, 31, 23, 0, 0))
        dest = tmp_path / "destino"

        plan = build_plan(
            scan_directory(tmp_path / "origen"), dest, scheme_by_key("year_month")
        )
        result = execute_plan(plan, Operation.MOVE)

        moved = dest / "2020" / "12" / "fiesta.jpg"
        assert result.transferred == 1
        assert moved.is_file()
        assert not photo.exists()
        assert result.journal is not None

        undo = journal.undo_last()
        assert undo is not None and undo.reverted == 1
        assert photo.is_file()
        assert not moved.exists()

    def test_copia_conserva_el_original(self, tmp_path: Path) -> None:
        photo = make_photo(tmp_path / "origen" / "playa.jpg", b"playa")
        set_mtime(photo, datetime(2024, 8, 15, 12, 0, 0))
        dest = tmp_path / "destino"

        plan = build_plan(
            scan_directory(tmp_path / "origen"), dest, scheme_by_key("year")
        )
        execute_plan(plan, Operation.COPY)

        assert photo.is_file()
        assert (dest / "2024" / "playa.jpg").is_file()
