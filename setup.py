from cx_Freeze import setup, Executable

build_exe_options = {
    "packages": [
        "os",
        "sys",
        "csv",
        "time",
        "datetime",
        "unicodedata",
        "PyQt5.QtQml",
        "sqlite3",
        "requests",      # ← adicional
        "bs4",           # ← BeautifulSoup
        "lxml",          # ← parser XML/HTML usado pelo backend
    ],
    "includes": [
        "backend",
        "database",
    ],
    "include_files": [
        "denuncia.ico"
    ],
    "include_msvcr": True,
}

base = "gui"

executables = [
    Executable(
        script="interface.py",
        base=base,
        target_name="SistemaDeDenuncias.exe",
        icon="denuncia.ico"
    )
]

setup(
    name="Sistema de Denúncias",
    version="1.3",
    description="Sistema de gerenciamento e extração de denúncias",
    options={"build_exe": build_exe_options},
    executables=executables
)