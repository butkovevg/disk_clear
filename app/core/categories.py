"""Справочник категорий форматов.

Единственное место, которое нужно править, чтобы изменить классификацию:
добавить/убрать расширение или целую категорию. Логика группировки
(`group_by_category`) от содержимого этого файла не зависит.

Правила:
* расширения пишутся в нижнем регистре, без точки;
* одно расширение не должно встречаться в двух категориях — это проверяет
  `validate_catalog()` (вызывается в тестах);
* файлы без расширения попадают в CATEGORY_NO_EXTENSION, незнакомые — в OTHER.
"""

from __future__ import annotations

import logging
from functools import lru_cache

logger = logging.getLogger(__name__)

CATEGORY_NO_EXTENSION = "no_extension"
OTHER = "other"

# Порядок словаря = порядок категорий в ответе (важно для читаемости).
CATEGORY_NAMES: dict[str, str] = {
    "images": "Изображения",
    "video": "Видео",
    "audio": "Аудио",
    "documents": "Документы",
    "spreadsheets": "Таблицы",
    "presentations": "Презентации",
    "ebooks": "Электронные книги",
    "archives": "Архивы и сжатые данные",
    "executables": "Исполняемые и библиотеки",
    "code": "Исходный код и скрипты",
    "web": "Веб-файлы",
    "data": "Данные и конфиги",
    "fonts": "Шрифты",
    "databases": "Базы данных",
    "disk_images": "Образы дисков",
    "cad_3d": "CAD и 3D",
    CATEGORY_NO_EXTENSION: "Без расширения",
    OTHER: "Прочее",
}

CATEGORY_EXTENSIONS: dict[str, frozenset[str]] = {
    "images": frozenset({
        "jpg", "jpeg", "jpe", "jfif", "png", "gif", "bmp", "tif", "tiff", "webp",
        "heic", "heif", "avif", "svg", "ico", "psd", "raw", "cr2", "nef", "dng",
        "tga", "exr", "hdr",
    }),
    "video": frozenset({
        "mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v", "mpg", "mpeg",
        "mpe", "3gp", "mts", "vob", "ogv",
    }),
    "audio": frozenset({
        "mp3", "wav", "flac", "aac", "ogg", "oga", "opus", "wma", "m4a", "aiff",
        "aif", "alac", "mid", "midi", "amr",
    }),
    "documents": frozenset({
        "pdf", "doc", "docx", "odt", "rtf", "txt", "text", "md", "markdown",
        "tex", "djvu", "pages",
    }),
    "spreadsheets": frozenset({"xls", "xlsx", "xlsm", "ods", "csv", "tsv", "numbers"}),
    "presentations": frozenset({"ppt", "pptx", "pps", "ppsx", "odp", "key"}),
    "ebooks": frozenset({"epub", "fb2", "mobi", "azw", "azw3", "cbz", "cbr"}),
    "archives": frozenset({
        "zip", "rar", "7z", "tar", "gz", "tgz", "bz2", "tbz2", "xz", "txz",
        "zst", "lz", "lzma", "cab", "z", "jar", "war",
    }),
    "executables": frozenset({
        "exe", "dll", "msi", "msix", "appx", "com", "bat", "cmd", "ps1",
        "sh", "bash", "bin", "elf", "so", "dylib", "app", "apk", "deb", "rpm",
        "dmg", "pkg", "scr", "vbs",
    }),
    "code": frozenset({
        # .ts здесь, а не в video: на диске разработчика это почти всегда TypeScript,
        # а не MPEG transport stream (см. комментарий ниже про неоднозначные расширения)
        "py", "pyw", "pyi", "js", "mjs", "cjs", "ts", "tsx", "jsx", "java",
        "kt", "kts", "c", "h", "cpp", "cc", "cxx", "hpp", "cs", "go", "rs",
        "rb", "php", "swift", "m", "mm", "scala", "lua", "pl", "r", "jl",
        "dart", "vue", "svelte", "sql", "ipynb", "pas", "asm", "f90", "vb",
        # байткод и объектные файлы — тоже «код», иначе .pyc уезжает в «прочее»
        "pyc", "pyo", "class", "o", "pdb",
    }),
    "web": frozenset({"html", "htm", "xhtml", "css", "scss", "sass", "less", "map"}),
    "data": frozenset({
        "json", "jsonl", "ndjson", "xml", "yaml", "yml", "toml", "ini", "cfg",
        "conf", "env", "properties", "plist", "parquet", "avro", "arrow",
        "feather", "pickle", "pkl", "npy", "npz", "h5", "hdf5", "sav", "dta",
        "log", "lock",
    }),
    "fonts": frozenset({"ttf", "otf", "woff", "woff2", "eot", "fon"}),
    "databases": frozenset({
        "db", "sqlite", "sqlite3", "mdb", "accdb", "dbf", "frm", "ibd", "mdf",
        "ldf", "dmp",
    }),
    "disk_images": frozenset({"iso", "img", "vhd", "vhdx", "vmdk", "qcow2", "dsk"}),
    "cad_3d": frozenset({
        "dwg", "dxf", "step", "stp", "iges", "igs", "stl", "obj", "fbx", "dae",
        "3ds", "blend", "skp", "3mf", "gltf", "glb",
    }),
}


# Расширения, которые означают разное в разных мирах. Выбран один вариант —
# если у вас на диске преобладает другой смысл, поменяйте здесь:
#   ts   -> TypeScript (не MPEG-TS)
#   m    -> Objective-C/MATLAB (code)
#   key  -> Keynote (presentations), а не лицензионный ключ
#   bin  -> бинарник (executables), а не образ диска
#   dat  -> в «прочее» (слишком неспецифично)

def category_order() -> list[str]:
    """Порядок категорий для ответа: как объявлено в CATEGORY_NAMES."""
    return list(CATEGORY_NAMES)


@lru_cache(maxsize=1)
def _build_extension_map() -> tuple[dict[str, str], dict[str, list[str]]]:
    """Строит карту расширение -> категория.

    Возвращает (mapping, conflicts). Дубль НЕ роняет приложение: файл должен
    попасть хоть в какую-то категорию, поэтому побеждает первое вхождение
    (порядок объявления в CATEGORY_EXTENSIONS), а конфликт логируется и
    возвращается наружу — чтобы его поймали тесты и CI, а не пользователь.
    """
    mapping: dict[str, str] = {}
    conflicts: dict[str, list[str]] = {}
    for category, extensions in CATEGORY_EXTENSIONS.items():
        for ext in extensions:
            if ext in mapping:
                conflicts.setdefault(ext, [mapping[ext]]).append(category)
                logger.warning(
                    "extension listed in several categories",
                    extra={"extension": ext, "kept": mapping[ext],
                           "ignored": category},
                )
                continue
            mapping[ext] = category
    return mapping, conflicts


def extension_to_category() -> dict[str, str]:
    """Расширение -> категория (безопасно, не бросает)."""
    return _build_extension_map()[0]


def find_conflicts() -> dict[str, list[str]]:
    """Расширения, объявленные в нескольких категориях (должно быть пусто)."""
    return _build_extension_map()[1]


def validate_catalog() -> None:
    """Бросает ValueError, если справочник противоречив или неполон.

    Вызывается из тестов, поэтому опечатка в категориях ломает CI, а не прод.
    """
    conflicts = find_conflicts()
    if conflicts:
        raise ValueError(f"extensions listed in several categories: {conflicts}")
    unknown = set(CATEGORY_EXTENSIONS) - set(CATEGORY_NAMES)
    if unknown:
        raise ValueError(f"categories without a display name: {sorted(unknown)}")
    unused = set(CATEGORY_NAMES) - set(CATEGORY_EXTENSIONS) - {CATEGORY_NO_EXTENSION, OTHER}
    if unused:
        raise ValueError(f"categories without extensions: {sorted(unused)}")
