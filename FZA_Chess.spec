# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec — FZA Chess Database

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

merida_dir = Path.home() / '.fza_chess' / 'pieces' / 'merida'
piece_data = [(str(merida_dir), 'pieces/merida')] if merida_dir.is_dir() else []

# PDF Livro (05/11/2026): o gerador é o do projeto PGN para Livro (fonte única); estilos vão em pgn_livro_dados
livro_dir = Path(SPECPATH).parent / 'PGN para Livro'
livro_data = [(str(livro_dir / 'estilo_livro.toml'), 'pgn_livro_dados'),
              (str(livro_dir / 'estilos'), 'pgn_livro_dados/estilos'),
              # 06/12/2026: fontes de diagrama (Cuernavaca, Tepoztlan, Jiutepec; Unlicense/BSD0)
              (str(livro_dir / 'fontes'), 'pgn_livro_dados/fontes')]

a = Analysis(
    ['pgn_database_qt.py'],
    pathex=['.', str(livro_dir)],
    binaries=[('acessibilidade_libs/Tolk.dll', 'acessibilidade_libs'),
              ('acessibilidade_libs/nvdaControllerClient64.dll', 'acessibilidade_libs'),
              ('acessibilidade_libs/SAAPI64.dll', 'acessibilidade_libs')],
    datas=[
        ('pgn_database.py', '.'),
        ('Alpha.ttf', '.'),
        ('LICENSE.txt', '.'),
        # Fontes Atkinson Hyperlegible (SIL OFL), 07/11/2026
        ('fontes', 'fontes'),
        # Tolk (LGPL): fala pelo NVDA/JAWS (acessibilidade, 06/11/2026)
        ('acessibilidade_libs/LICENSE-Tolk.txt', 'acessibilidade_libs'),
        ('acessibilidade_libs/LICENSE-NVDA.txt', 'acessibilidade_libs'),
    ] + collect_data_files('dateutil', includes=['zoneinfo/*']) + piece_data + livro_data,
    hiddenimports=[
        'PyQt6.sip',
        'pgn_livro',
        'capa_modelos', 'capa_modelos.cover', 'PyQt6.QtSvg',   # capa gerada (06/12/2026)
        'chess.svg',
        'docx',
        'chess',
        'chess.pgn',
        'chess.polyglot',
        'chess.syzygy',
        'acessibilidade',
        'PyQt6.QtTextToSpeech',
        'tomllib',
        'PyQt6.QtSvg',
        'reportlab',
        'reportlab.graphics',
        'reportlab.graphics.barcode',
        'reportlab.pdfbase.cidfonts',
        'reportlab.pdfbase.pdfmetrics',
        'reportlab.pdfbase.ttfonts',
        'matplotlib',
        'matplotlib.backends.backend_agg',
        'matplotlib.backends.backend_svg',
        'sqlite3',
        'zlib',
        'mmap',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PyQt5', 'PySide2', 'PySide6'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='FZA_Chess_Database',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name='FZA_Chess_Database',
)
