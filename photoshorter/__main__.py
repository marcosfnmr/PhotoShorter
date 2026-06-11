"""Punto de entrada de la aplicación.

Permite ejecutar la interfaz con ``python -m photoshorter`` o, si el paquete
está instalado, con el comando ``photoshorter``.
"""

from __future__ import annotations

import argparse
import sys

from photoshorter import __version__


def main(argv: list[str] | None = None) -> int:
    """Procesa los argumentos de línea de comandos y lanza la interfaz TUI."""
    parser = argparse.ArgumentParser(
        prog="photoshorter",
        description="Organizador de fotografías para terminal con interfaz TUI.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"photoshorter {__version__}",
    )
    parser.parse_args(argv)

    # La importación se hace aquí para que `--version` responda al instante
    # sin cargar Textual.
    from photoshorter.tui.app import PhotoShorterApp

    PhotoShorterApp().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
