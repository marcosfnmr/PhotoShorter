# PhotoShorter

Organizador de fotografías para terminal con interfaz TUI, escrito en Python
sobre [Textual](https://textual.textualize.io/). Ordena colecciones de fotos
en estructuras de carpetas por fecha de captura, detecta duplicados por
contenido y permite revertir la última operación.

![Menú principal de PhotoShorter](docs/captura-menu.svg)

## Características

- **Interfaz TUI completa**: toda la aplicación se maneja desde el terminal,
  con navegación por teclado y ratón, selector de carpetas integrado, tablas
  de resultados y barras de progreso. Las tareas pesadas se ejecutan en
  segundo plano sin congelar la interfaz.
- **Varios esquemas de ordenamiento**: `AAAA/`, `AAAA/MM/`, `AAAA/MM/DD/`,
  `AAAA-MM/`, `AAAA/MM - nombre de mes/` y `AAAA/AAAA-MM-DD/`.
- **Fecha de captura real**: la fecha se lee de los metadatos EXIF
  (`DateTimeOriginal`, con alternativas) y solo se recurre a la fecha de
  modificación del archivo cuando no hay metadatos. La previsualización
  indica de dónde salió cada fecha.
- **Previsualización antes de actuar**: el plan completo (qué se mueve,
  qué se omite y por qué) se muestra en una tabla antes de tocar el disco,
  y la ejecución requiere confirmación explícita.
- **Detección de duplicados por hash**: dos fotos se consideran iguales si
  su SHA-256 coincide, aunque tengan nombres o rutas distintas. La búsqueda
  filtra primero por tamaño y por hash parcial para no leer entera toda la
  colección.
- **Colisiones de nombre seguras**: si dos fotos distintas se llaman igual,
  la segunda se renombra con un sufijo numérico (`foto.jpg`, `foto_1.jpg`).
  Una foto nunca sobrescribe a otra.
- **Mover o copiar**: el ordenamiento puede reubicar los archivos o dejar el
  origen intacto y crear copias (conservando marcas de tiempo).
- **Deshacer**: cada ejecución queda registrada en un diario JSON en
  `~/.photoshorter/`; la última operación puede revertirse desde el menú
  principal.
- **Limpieza de duplicados**: tras la búsqueda, las copias redundantes
  pueden eliminarse conservando un archivo de cada grupo, con un resumen
  del espacio recuperado.
- **Comparador de archivos**: una pantalla dedicada compara dos fotos por
  hash y distingue los dos casos relevantes: idénticas con nombres
  distintos, y distintas a pesar de compartir nombre.

![Pantalla de organización](docs/captura-organizar.svg)

## Formatos admitidos

JPEG, PNG, GIF, BMP, TIFF, WebP, HEIC/HEIF, AVIF y los formatos RAW más
comunes (CR2, CR3, NEF, NRW, ARW, DNG, ORF, RW2, RAF, PEF, SRW, X3F). Para
los formatos que Pillow no puede abrir, la fecha se toma del sistema de
archivos.

## Instalación

Requiere Python 3.10 o superior.

```bash
git clone https://github.com/marcosfnmr/PhotoShorter.git
cd PhotoShorter
python -m venv .venv
source .venv/bin/activate
pip install .
```

## Uso

```bash
photoshorter
# o, sin instalar el paquete:
python -m photoshorter
```

### Organizar fotografías

1. Seleccione la carpeta de origen y la de destino (escribiendo la ruta o
   con el botón *Examinar*).
2. Elija el esquema de carpetas, la operación (mover o copiar) y si deben
   incluirse las subcarpetas y omitirse los duplicados.
3. Pulse **Analizar**: el plan aparece en la tabla sin modificar nada.
4. Revise el plan y pulse **Ejecutar plan** para aplicarlo.

### Esquemas de ordenamiento

| Esquema | Resultado |
| --- | --- |
| Año | `2024/foto.jpg` |
| Año / Mes | `2024/03/foto.jpg` |
| Año / Mes / Día | `2024/03/15/foto.jpg` |
| Año-Mes (carpeta única) | `2024-03/foto.jpg` |
| Año / Mes con nombre | `2024/03 - marzo/foto.jpg` |
| Año / Fecha completa | `2024/2024-03-15/foto.jpg` |

### Buscar duplicados

Indique una carpeta y pulse **Buscar**. Los grupos de archivos idénticos se
muestran numerados, con su tamaño y hash. El botón **Eliminar copias
redundantes** conserva el primer archivo de cada grupo (orden alfabético) y
borra el resto, siempre tras confirmación. Esta eliminación no es
reversible.

### Comparar dos fotografías

Seleccione dos archivos y pulse **Comparar**. El informe muestra tamaño,
fecha de captura y SHA-256 de cada uno, junto con el veredicto: idénticas o
distintas, señalando expresamente los casos de mismo contenido con nombres
diferentes y de mismo nombre con contenido diferente.

### Deshacer la última operación

Cada ejecución del organizador genera un diario en `~/.photoshorter/`. La
opción *Deshacer última operación* del menú principal devuelve los archivos
movidos a su origen y elimina las copias creadas. Deshacer varias veces
seguidas revierte operaciones cada vez más antiguas.

## Cómo se detectan los duplicados

La comparación es progresiva para minimizar lecturas de disco:

1. **Tamaño**: archivos de tamaño distinto no pueden ser iguales.
2. **Hash parcial**: SHA-256 del tamaño más los primeros 64 KiB. Si difiere,
   los archivos difieren con certeza.
3. **Hash completo**: SHA-256 de todo el contenido. Solo se calcula para los
   candidatos que superan los dos filtros anteriores, y es el único criterio
   que declara dos archivos como idénticos.

El nombre del archivo no interviene en ningún paso: dos fotos iguales se
detectan aunque se llamen distinto, y dos fotos distintas nunca se
confunden por llamarse igual.

## Estructura del proyecto

```
photoshorter/
├── core/               Lógica independiente de la interfaz
│   ├── scanner.py      Escaneo de directorios y filtrado por extensión
│   ├── metadata.py     Fecha de captura (EXIF con respaldo en mtime)
│   ├── hashing.py      Hashes completos y parciales, comparación
│   ├── duplicates.py   Detección de duplicados en tres fases
│   ├── organizer.py    Planificación y ejecución del ordenamiento
│   └── journal.py      Diario de operaciones y función de deshacer
└── tui/                Interfaz construida con Textual
    ├── app.py          Aplicación y pila de pantallas
    ├── styles.tcss     Hoja de estilos
    └── screens/        Menú, organizar, duplicados, comparar y diálogos
```

La separación entre núcleo e interfaz permite usar `photoshorter.core` desde
scripts propios o pruebas sin arrancar la TUI.

## Desarrollo

```bash
pip install -e ".[dev]"
python -m pytest
```

La batería de pruebas cubre el núcleo completo (escaneo, hashing,
duplicados, planificación, ejecución y deshacer) sobre archivos reales en
directorios temporales.

## Licencia

Distribuido bajo la licencia MIT. Consulte el archivo [LICENSE](LICENSE).
