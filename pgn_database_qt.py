# FZA Chess Database — Interface gráfica principal (PyQt6)
# Copyright (C) 2026  Edson Fiuza
# Licenca: GNU GPL v3 — https://www.gnu.org/licenses/gpl-3.0.html
import sys, os, re, html as _html_mod, threading, math, random, json
os.environ.setdefault('QT_LOGGING_RULES', 'qt.qpa.fonts=false')
import zlib, sqlite3, array as _array, hashlib as _hashlib
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QSplitter, QTextBrowser, QTextEdit, QLineEdit, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QFrame, QDialog, QComboBox,
    QFileDialog, QMessageBox, QSlider, QSpinBox, QAbstractItemView,
    QGridLayout, QSizePolicy, QScrollArea, QToolButton, QMenu, QProgressBar,
    QInputDialog, QTableWidget, QTableWidgetItem, QHeaderView
)
from PyQt6.QtCore import Qt, QUrl, QTimer, pyqtSignal, QObject, QSize, QRect, QPoint, QByteArray
from PyQt6.QtGui import (
    QPainter, QColor, QPen, QBrush, QFont, QFontMetrics, QFontMetricsF,
    QPolygon, QAction, QActionGroup, QKeySequence, QGuiApplication, QPainterPath, QPixmap, QIcon
)
from PyQt6.QtCore import QBuffer, QIODevice
from PyQt6.QtSvg import QSvgRenderer

# ── Backend (importa funções puras; tkinter é side-effect inofensivo) ─────────
from pgn_database import (
    parse_clean_pgn, parse_pgn_completo, split_pgn_file, extract_headers,
    fen_to_board, apply_san, build_positions, _can_reach, _sq,
    _wrap, _reflow, _san_to_fig, _parse_subvar_str,
    INIT_FEN, SAN_RE, NUM_PAT, RESULT_PAT
)

# ── Helpers ───────────────────────────────────────────────────────────────────
def _he(s): return _html_mod.escape(str(s))

# ── Cores ─────────────────────────────────────────────────────────────────────
BG        = '#FFFFFF'; BG_DARK   = '#F1F3F4'; ACCENT    = '#1A73E8'
TEXT      = '#202124'; TEXT_DIM  = '#5F6368'; BORDER    = '#DADCE0'
BTN_FACE  = '#F8F9FA'; BTN_ACT   = '#E8F0FE'
SQ_LIGHT  = '#E7EEE5'; SQ_DARK   = '#487568'; SQ_HI     = '#CDD26A'
SQ_SELECT = '#F6F669'; SQ_LEGAL  = '#B4C8A0'

# ── Esquemas de cores do tabuleiro (inspirados no Scid vs PC) ─────────────────
BOARD_COLOR_SCHEMES = {
    'marble':     ('#E7EEE5', '#487568', 'Mármore verde (PDF)'),
    'default':    ('#F0D9B5', '#B58863', 'Padrão (madeira)'),
    'scid_green': ('#FFFFCC', '#5D8A3C', 'Verde (Scid clássico)'),
    'blue':       ('#DEE6F0', '#4A7BA7', 'Azul'),
    'arctic':     ('#EEF6FF', '#5B97D6', 'Ártico'),
    'walnut':     ('#E8D5A3', '#7D4E24', 'Nogueira escura'),
    'gray':       ('#D3D3D3', '#808080', 'Cinza'),
    'coral':      ('#F8C8A0', '#C05020', 'Coral'),
    'tournament': ('#EEEEEE', '#444444', 'Torneio (P&B)'),
    'tan':        ('#F4E4C4', '#CA8B4B', 'Bege claro'),
}
BOARD_COLOR = 'marble'

def _apply_board_color(name):
    global SQ_LIGHT, SQ_DARK, BOARD_COLOR, _PIECE_CACHE
    if name not in BOARD_COLOR_SCHEMES: return
    BOARD_COLOR = name
    SQ_LIGHT, SQ_DARK, _ = BOARD_COLOR_SCHEMES[name]
    _PIECE_CACHE.clear()

# ── Tema do tabuleiro ─────────────────────────────────────────────────────────
BOARD_THEME      = 'merida'   # 'modern' | set_id
_PIECE_SVGS      = {}         # (set_id, fname) → bytes
_PIECE_CACHE     = {}         # (set_id, piece_char, sq) → QPixmap
_PIECES_BASE_DIR = os.path.join(os.path.expanduser('~'), '.fza_chess', 'pieces')
_PIECE_FILE_MAP  = {
    'K':'wK','Q':'wQ','R':'wR','B':'wB','N':'wN','P':'wP',
    'k':'bK','q':'bQ','r':'bR','b':'bB','n':'bN','p':'bP',
}
_LICHESS_URL = 'https://raw.githubusercontent.com/lichess-org/lila/master/public/piece/{}/{}.svg'

# ── Configuração persistente ──────────────────────────────────────────────────
_CONFIG_PATH = os.path.join(os.path.expanduser('~'), '.fza_chess', 'config.json')

def _cfg_load():
    try:
        with open(_CONFIG_PATH, 'r', encoding='utf-8') as f: return json.load(f)
    except Exception: return {}

def _cfg_save(data):
    try:
        os.makedirs(os.path.dirname(_CONFIG_PATH), exist_ok=True)
        with open(_CONFIG_PATH, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception: pass

# Acessibilidade (06/11/2026): fala, sons e Leitor de estudo, em acessibilidade.py
import acessibilidade as _AC
_AC.init(_cfg_load, _cfg_save)

# ── Livro de aberturas Polyglot e tablebases Syzygy (06/11/2026) ──────────────
# Config: 'polyglot_book' (arquivo .bin), 'syzygy_path' (pasta .rtbw/.rtbz),
# 'tb_online' (consulta a tablebase da Lichess, até 7 peças, quando a pasta não cobre).
_BOOK_READERS = {}

def _pasta_programa():
    """Pasta do executável (ou do .py): ali o pacote pode trazer 'livros' e 'syzygy'."""
    if getattr(sys, 'frozen', False): return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

def _cfg_livro():
    """Livro Polyglot: o escolhido no menu; sem escolha, o 1º .bin de <programa>\\livros.
    '' = desligado pelo menu."""
    v = _cfg_load().get('polyglot_book')
    if v is not None: return v
    pasta = os.path.join(_pasta_programa(), 'livros')
    try:
        bins = sorted(f for f in os.listdir(pasta) if f.lower().endswith('.bin'))
    except OSError:
        return ''
    return os.path.join(pasta, bins[0]) if bins else ''

def _cfg_syzygy():
    """Pasta Syzygy: a escolhida no menu; sem escolha, <programa>\\syzygy se existir."""
    v = _cfg_load().get('syzygy_path')
    if v is not None: return v
    pasta = os.path.join(_pasta_programa(), 'syzygy')
    return pasta if os.path.isdir(pasta) else ''
_TB_LOCAL = {'path': None, 'tb': None}
_TB_ONLINE_URL = 'https://tablebase.lichess.ovh/standard?fen={}'

def _book_moves(book_path, sans):
    """Lances do livro Polyglot depois da sequência `sans` (desde a posição inicial).
    Devolve [(san, peso, fração)] em ordem de peso; [] se não houver livro ou lance."""
    if not book_path or not os.path.isfile(book_path): return []
    import chess, chess.polyglot
    try:
        b = chess.Board()
        for s in sans: b.push_san(s)
        r = _BOOK_READERS.get(book_path)
        if r is None:
            r = _BOOK_READERS[book_path] = chess.polyglot.open_reader(book_path)
        pesos = {}
        for e in r.find_all(b):
            pesos[e.move] = pesos.get(e.move, 0) + e.weight
    except Exception:
        return []
    total = sum(pesos.values())
    out = [(b.san(m), w, (w / total if total else 0)) for m, w in pesos.items()]
    return sorted(out, key=lambda x: -x[1])

def _tb_resultado(wdl):
    """WDL do lado a jogar -> (categoria, texto)."""
    return {2: ('win', 'vence'), 1: ('cursed-win', 'vence, mas empata pela regra dos 50 lances'),
            0: ('draw', 'empata'), -1: ('blessed-loss', 'perde, mas salva pela regra dos 50 lances'),
            -2: ('loss', 'perde')}[wdl]

def _tb_probe_local(fen):
    """Consulta a pasta Syzygy. Devolve dict como o da Lichess (category, dtz, moves[])
    ou None se a pasta não estiver configurada ou não tiver a tabela da posição."""
    path = _cfg_syzygy()
    if not path or not os.path.isdir(path): return None
    import chess, chess.syzygy
    try:
        if _TB_LOCAL['path'] != path:
            if _TB_LOCAL['tb']: _TB_LOCAL['tb'].close()
            _TB_LOCAL['tb'] = chess.syzygy.open_tablebase(path); _TB_LOCAL['path'] = path
        tb = _TB_LOCAL['tb']
        b = chess.Board(fen)
        if b.castling_rights or not b.is_valid(): return None
        res = {'category': _tb_resultado(tb.probe_wdl(b))[0], 'dtz': None, 'dtm': None,
               'moves': [], 'fonte': 'local'}
        try: res['dtz'] = tb.probe_dtz(b)
        except Exception: pass
        for m in b.legal_moves:
            san = b.san(m); b.push(m)
            try:
                mate = b.is_checkmate()
                w = -tb.probe_wdl(b)
                try: d = -tb.probe_dtz(b)
                except Exception: d = None
            finally:
                b.pop()
            res['moves'].append({'san': san, 'category': _tb_resultado(w)[0], 'dtz': d,
                                 'checkmate': mate})
        return res
    except (KeyError, chess.syzygy.MissingTableError, ValueError, OSError):
        return None

def _tb_probe_online(fen):
    """Tablebase da Lichess (até 7 peças). Os lances vêm do ponto de vista do lado
    a jogar depois do lance; aqui são convertidos para o lado que joga agora."""
    import urllib.request, urllib.parse
    url = _TB_ONLINE_URL.format(urllib.parse.quote(fen.replace(' ', '_'), safe='/_-'))
    req = urllib.request.Request(url, headers={'User-Agent': 'FZA-Chess-Database'})
    with urllib.request.urlopen(req, timeout=8) as f:
        d = json.load(f)
    inv = {'win': 'loss', 'loss': 'win', 'cursed-win': 'blessed-loss',
           'blessed-loss': 'cursed-win', 'draw': 'draw'}
    res = {'category': d.get('category'), 'dtz': d.get('dtz'), 'dtm': d.get('dtm'),
           'moves': [], 'fonte': 'Lichess'}
    for m in d.get('moves', []):
        res['moves'].append({'san': m['san'], 'category': inv.get(m.get('category'), m.get('category')),
                             'dtz': -m['dtz'] if m.get('dtz') is not None else None,
                             'dtm': -m['dtm'] if m.get('dtm') is not None else None,
                             'checkmate': m.get('checkmate', False)})
    return res

def _tb_n_pecas(fen):
    return sum(1 for c in fen.split()[0] if c.isalpha())

_TB_ORDEM = {'win': 0, 'cursed-win': 1, 'draw': 2, 'blessed-loss': 3, 'loss': 4}

def _tb_ordenar(moves):
    """Melhor primeiro: mate, vitória com menor DTZ, empate, derrota mais demorada."""
    def chave(m):
        c = _TB_ORDEM.get(m['category'], 5); d = abs(m.get('dtz') or 0)
        return (0 if m.get('checkmate') else 1, c, d if c < 2 else -d)
    return sorted(moves, key=chave)

# ── Leitura lazy de PGN (offsets em vez de texto em RAM) ─────────────────────
def _scan_pgn_offsets(path):
    """Escaneia arquivo PGN retornando lista de (start, end) bytes por partida.
    Usa mmap — nunca carrega o arquivo inteiro na RAM."""
    import mmap as _mmap
    size = os.path.getsize(path)
    if size == 0:
        return []
    starts = []
    with open(path, 'rb') as f:
        mm = _mmap.mmap(f.fileno(), 0, access=_mmap.ACCESS_READ)
        bom = 3 if mm[:3] == b'\xef\xbb\xbf' else 0
        if mm[bom:bom + 7] == b'[Event ':
            starts.append(bom)
        nl = b'\n' if mm.find(b'\n') != -1 else b'\r'   # 08/11/2026: arquivo só com CR (Mac antigo)
        pos = 0
        while True:
            pos = mm.find(nl + b'[Event ', pos)
            if pos == -1:
                break
            starts.append(pos + 1)
            pos += 1
        mm.close()
    offsets = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else size
        offsets.append((s, e))
    return offsets


def _texto_partida(b):
    t = b.decode('utf-8', errors='replace')
    return t if '\n' in t else t.replace('\r', '\n')   # arquivo só com CR

class _PGNStore:
    """Lista lazy de partidas PGN.
    Cada slot é (start, end) de bytes no arquivo ou str inline (modificada/nova)."""

    __slots__ = ('_path', '_slots')

    def __init__(self, path=None, slots=None):
        self._path = path
        self._slots = slots if slots is not None else []

    @classmethod
    def from_file(cls, path):
        """Cria store escaneando offsets — sem carregar texto na RAM."""
        return cls(path=path, slots=_scan_pgn_offsets(path))

    @classmethod
    def from_list(cls, games):
        """Cria store a partir de lista de strings já em RAM."""
        return cls(path=None, slots=list(games))

    def _read(self, start, end):
        with open(self._path, 'rb') as f:
            f.seek(start)
            return _texto_partida(f.read(end - start))

    def __len__(self):
        return len(self._slots)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self._read(*s) if isinstance(s, tuple) else s
                    for s in self._slots[i]]
        s = self._slots[i]
        return self._read(*s) if isinstance(s, tuple) else s

    def __setitem__(self, i, text):
        self._slots[i] = text

    def __delitem__(self, i):
        del self._slots[i]

    def insert(self, i, text):
        self._slots.insert(i, text)

    def append(self, text):
        self._slots.append(text)

    def extend(self, texts):
        self._slots.extend(texts)

    def __iter__(self):
        """Itera abrindo o arquivo origem uma única vez (eficiente para scan sequencial)."""
        if self._path:
            with open(self._path, 'rb') as f:
                for s in self._slots:
                    if isinstance(s, tuple):
                        start, end = s
                        f.seek(start)
                        yield _texto_partida(f.read(end - start))
                    else:
                        yield s
        else:
            yield from self._slots

    def snapshot_slots(self):
        """Cópia rasa dos slots para thread de cache (sem materializar textos)."""
        return list(self._slots)


# ── Cache de posições (CRC32 hashes + SQLite no SSD) ─────────────────────────
_POS_DB_PATH = os.path.join(os.path.expanduser('~'), '.fza_chess', 'pos_cache.db')

def _pos_hash(board):
    """Hash CRC32 determinístico de uma posição de xadrez."""
    s = ''.join('{}{}{}'.format(c, r, p) for (c, r), p in sorted(board.items())).encode()
    return zlib.crc32(s) & 0xFFFFFFFF

def _posdb_key(path):
    """Chave única baseada em caminho + mtime + tamanho do arquivo."""
    try:
        st = os.stat(path)
        raw = '{}|{}|{}'.format(os.path.abspath(path), st.st_mtime, st.st_size)
        return _hashlib.sha1(raw.encode()).hexdigest()
    except Exception:
        return None

def _posdb_load(cache_key, n_games):
    """Carrega cache do SQLite. Retorna (pos_cache, preview, moves_c, counts, n_indexed) ou None.
    n_indexed < n_games indica cache parcial — retomar a partir de n_indexed."""
    try:
        conn = sqlite3.connect(_POS_DB_PATH, timeout=5)
        try:
            row = conn.execute('SELECT n_games, n_indexed FROM pos_cache_meta WHERE cache_key=?',
                               (cache_key,)).fetchone()
        except Exception:
            conn.close(); return None  # schema antigo — invalida, força rebuild
        if not row or row[0] != n_games:
            conn.close(); return None
        n_indexed = row[1] if row[1] is not None else row[0]
        pos_cache = {}; preview_cache = {}; moves_cache = {}; counts = {}
        for gid, blob, preview, count, moves_json in conn.execute(
                'SELECT game_id,hashes,preview,move_count,moves_json '
                'FROM pos_cache_data WHERE cache_key=?', (cache_key,)):
            arr = _array.array('I'); arr.frombytes(blob)
            pos_cache[gid] = list(arr)
            preview_cache[gid] = preview or ''
            counts[gid] = count
            try: moves_cache[gid] = json.loads(moves_json or '[]')
            except Exception: moves_cache[gid] = []
        conn.close()
        return pos_cache, preview_cache, moves_cache, counts, n_indexed
    except Exception:
        return None

def _posdb_save_chunk(cache_key, n_games, n_indexed, chunk_cache, chunk_preview,
                       chunk_moves, chunk_counts, is_first=False):
    """Persiste um chunk de posições no SQLite. is_first=True limpa caches antigos e cria meta."""
    try:
        os.makedirs(os.path.dirname(_POS_DB_PATH), exist_ok=True)
        conn = sqlite3.connect(_POS_DB_PATH, timeout=15)
        conn.execute('''CREATE TABLE IF NOT EXISTS pos_cache_meta
                        (cache_key TEXT PRIMARY KEY, n_games INTEGER, n_indexed INTEGER DEFAULT 0)''')
        conn.execute('''CREATE TABLE IF NOT EXISTS pos_cache_data
                        (cache_key TEXT, game_id INTEGER, hashes BLOB,
                         preview TEXT, move_count INTEGER, moves_json TEXT,
                         PRIMARY KEY(cache_key, game_id))''')
        try: conn.execute('ALTER TABLE pos_cache_meta ADD COLUMN n_indexed INTEGER DEFAULT 0')
        except Exception: pass
        if is_first:
            old = [r[0] for r in conn.execute(
                'SELECT cache_key FROM pos_cache_meta ORDER BY rowid DESC').fetchall()[9:]]
            for ok in old:
                conn.execute('DELETE FROM pos_cache_data WHERE cache_key=?', (ok,))
                conn.execute('DELETE FROM pos_cache_meta WHERE cache_key=?', (ok,))
            conn.execute('INSERT OR REPLACE INTO pos_cache_meta VALUES (?,?,0)', (cache_key, n_games))
        rows = []
        for gid, hashes in chunk_cache.items():
            arr = _array.array('I', hashes)
            rows.append((cache_key, gid, arr.tobytes(),
                         chunk_preview.get(gid, ''), chunk_counts.get(gid, 0),
                         json.dumps(chunk_moves.get(gid, []))))
        conn.executemany('INSERT OR REPLACE INTO pos_cache_data VALUES (?,?,?,?,?,?)', rows)
        conn.execute('UPDATE pos_cache_meta SET n_indexed=? WHERE cache_key=?', (n_indexed, cache_key))
        conn.commit(); conn.close()
    except Exception:
        pass

PIECE_SETS = [
    ('merida',      'Merida (Scid)'),
    ('cburnett',    'CBurnett (Lichess)'),
    ('leipzig',     'Leipzig'),
    ('staunton',    'Staunton'),
    ('tatiana',     'Tatiana'),
    ('california',  'California'),
    ('maestro',     'Maestro'),
    ('alpha',       'Alpha'),
]

# ── Busca por material (07/11/2026) ───────────────────────────────────────────
# Índice: por partida, os trechos de material igual (o material só muda em captura ou promoção):
# bytes = [meio-lance (2 bytes) + 10 contagens 'QRBNPqrbnp'] por trecho + total de posições (2 bytes).
# Guardado em ~/.fza_chess/material_<chave>.bin; a chave muda quando o arquivo PGN muda.
_MAT_ORDEM = 'QRBNPqrbnp'
_LETRA_PT = {'D': 'q', 'T': 'r', 'B': 'b', 'C': 'n'}

def _material_trechos(pgn):
    h, moves, *_ = parse_pgn_completo(pgn)   # parse_clean_pgn mistura variantes aninhadas na linha principal
    try: posicoes = build_positions(moves, h.get('FEN') or INIT_FEN)
    except Exception: return b''
    saida = bytearray(); ant = None
    for i, b in enumerate(posicoes):
        cnt = [0] * 10
        for pc in b.values():
            k = _MAT_ORDEM.find(pc) if pc else -1
            if k >= 0: cnt[k] += 1
        assin = bytes(min(c, 255) for c in cnt)
        if assin != ant:
            saida += min(i, 65535).to_bytes(2, 'little') + assin; ant = assin
    return bytes(saida + min(len(posicoes), 65535).to_bytes(2, 'little'))

def _material_arquivo(chave):
    return os.path.join(os.path.expanduser('~'), '.fza_chess', 'material_{}.bin'.format(chave))

def _material_carregar(chave, n):
    import pickle
    try:
        with open(_material_arquivo(chave), 'rb') as f: dados = pickle.loads(zlib.decompress(f.read()))
        return dados if len(dados) == n else None
    except Exception: return None

def _material_gravar(chave, dados):
    import pickle
    try:
        os.makedirs(os.path.dirname(_material_arquivo(chave)), exist_ok=True)
        with open(_material_arquivo(chave), 'wb') as f: f.write(zlib.compress(pickle.dumps(dados), 6))
    except Exception: pass

def _material_pedido(txt):
    """'TB' → {'q':0,'r':1,'b':1,'n':0}; None se houver letra que não é D, T, B ou C."""
    cont = {'q': 0, 'r': 0, 'b': 0, 'n': 0}
    for c in txt.upper().replace(' ', '').replace('+', ''):
        if c not in _LETRA_PT: return None
        cont[_LETRA_PT[c]] += 1
    return cont

def _material_confere(a, br, pr, peoes):
    """a = 10 contagens; br/pr = peças pedidas; peoes = ('qualquer',) | ('exatos', b, p) | ('diferenca', d)."""
    if (a[0], a[1], a[2], a[3]) != (br['q'], br['r'], br['b'], br['n']): return False
    if (a[5], a[6], a[7], a[8]) != (pr['q'], pr['r'], pr['b'], pr['n']): return False
    if peoes[0] == 'exatos': return a[4] == peoes[1] and a[9] == peoes[2]
    if peoes[0] == 'diferenca': return a[4] - a[9] == peoes[1]
    return True

def _material_acha(trechos, br, pr, peoes, min_pos, ambas):
    """Índice da 1ª posição em que o material pedido dura min_pos posições (ou vai até o fim), ou None."""
    if len(trechos) < 14: return None
    if peoes[0] == 'exatos': inv = ('exatos', peoes[2], peoes[1])
    elif peoes[0] == 'diferenca': inv = ('diferenca', -peoes[1])
    else: inv = peoes
    n = (len(trechos) - 2) // 12; total = int.from_bytes(trechos[-2:], 'little')
    seq = None   # início da sequência de trechos seguidos que batem (um peão a menos corta o trecho)
    for k in range(n):
        o = k * 12; ini = int.from_bytes(trechos[o:o + 2], 'little'); a = trechos[o + 2:o + 12]
        fim = int.from_bytes(trechos[o + 12:o + 14], 'little') if k + 1 < n else total
        if _material_confere(a, br, pr, peoes) or ambas and _material_confere(a[5:10] + a[0:5], br, pr, inv):
            if seq is None: seq = ini
            if fim - seq >= min_pos or k + 1 == n: return seq
        else: seq = None
    return None

def _get_piece_svg(set_id, fname):
    """Retorna bytes do SVG para fname no conjunto set_id (baixa se necessário)."""
    key = (set_id, fname)
    if key in _PIECE_SVGS:
        return _PIECE_SVGS[key]
    local = os.path.join(_PIECES_BASE_DIR, set_id, fname + '.svg')
    if not os.path.isfile(local):
        bundled = os.path.join(getattr(sys, '_MEIPASS', os.path.dirname(__file__)),
                               'pieces', set_id, fname + '.svg')
        if os.path.isfile(bundled): local = bundled
    if os.path.isfile(local):
        with open(local, 'rb') as f:
            data = f.read()
        _PIECE_SVGS[key] = data; return data
    try:
        import urllib.request
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with urllib.request.urlopen(_LICHESS_URL.format(set_id, fname), timeout=10) as r:
            data = r.read()
        with open(local, 'wb') as f: f.write(data)
        _PIECE_SVGS[key] = data; return data
    except Exception:
        _PIECE_SVGS[key] = None; return None

def _get_piece_pixmap(piece, sq, set_id=None):
    """Retorna QPixmap para a peça no tamanho sq×sq."""
    sid = set_id or BOARD_THEME
    key = (sid, piece, sq)
    if key in _PIECE_CACHE:
        return _PIECE_CACHE[key]
    fname = _PIECE_FILE_MAP.get(piece)
    if not fname:
        _PIECE_CACHE[key] = None; return None
    svg_data = _get_piece_svg(sid, fname)
    if not svg_data:
        _PIECE_CACHE[key] = None; return None
    renderer = QSvgRenderer(QByteArray(svg_data))
    px = QPixmap(sq, sq)
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    renderer.render(painter)
    painter.end()
    _PIECE_CACHE[key] = px; return px

def _prefetch_piece_set(set_id):
    """Baixa todas as 12 peças de um conjunto em thread de fundo."""
    def _dl():
        for fname in _PIECE_FILE_MAP.values():
            _get_piece_svg(set_id, fname)
    threading.Thread(target=_dl, daemon=True).start()

def _piece_to_png_bytes(piece, set_id, size):
    """Renderiza SVG de peça para bytes PNG (usado no PDF)."""
    fname = _PIECE_FILE_MAP.get(piece)
    if not fname: return None
    svg_data = _get_piece_svg(set_id, fname)
    if not svg_data: return None
    renderer = QSvgRenderer(QByteArray(svg_data))
    px = QPixmap(size, size)
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    renderer.render(painter)
    painter.end()
    buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly)
    px.save(buf, 'PNG')
    data = bytes(buf.data()); buf.close()
    return data

PIECE_SYMS = {                          # glifos sólidos (usados com piece.lower())
    'k':'♚','q':'♛','r':'♜','b':'♝','n':'♞','p':'♟',
}
PIECE_DETAIL = {                        # glifos ocos — linhas internas de detalhe
    'k':'♔','q':'♕','r':'♖','b':'♗','n':'♘','p':'♙',
}

# Códigos NAG padrão do PGN (os mesmos do ChessBase, Lichess e do leitor de celular).
_NAG_INLINE = {
    '$1':'!','$2':'?','$3':'!!','$4':'??','$5':'!?','$6':'?!','$7':'□','$8':'□',
    '$10':'=','$11':'=','$12':'=','$13':'∞','$14':'+=','$15':'=+','$16':'±','$17':'∓',
    '$18':'+-','$19':'-+','$22':'⊙','$23':'⊙','$32':'⟳','$33':'⟳','$36':'↑','$37':'↑',
    '$40':'→','$41':'→','$44':'=∞','$45':'=∞','$132':'⇆','$133':'⇆','$138':'⊕','$139':'⊕',
    '$140':'∆','$142':'⌓','$145':'RR','$146':'N',
}
_NAG_PAT = re.compile(r'^\$\d+')
_NAG_TOKEN = re.compile(r'(\$\d+)')

def _nags_to_html(text, esc=_he, sym_font=None):
    """Troca cada $n inteiro pelo símbolo em negrito; o resto é escapado.
    sym_font: fonte do PDF para símbolos fora do Latin-1 (⊙, ⇄, □…)."""
    def nag(p):
        s = esc(_NAG_INLINE.get(p, p))
        if sym_font and any(ord(c) > 255 for c in s):
            s = '<font name="{}">{}</font>'.format(sym_font, s)
        return '<b>{}</b>'.format(s)
    return ''.join(nag(p) if _NAG_TOKEN.fullmatch(p) else esc(p)
                   for p in _NAG_TOKEN.split(text))

def _strip_nags_html(cmt):
    remainder = cmt.strip(); parts = []
    while remainder:
        m = _NAG_PAT.match(remainder)
        if not m: break
        parts.append('<b>{}</b>'.format(_he(_NAG_INLINE.get(m.group(0), m.group(0)))))
        remainder = remainder[m.end():].lstrip()
    return ''.join(parts), remainder

# ── Análise ───────────────────────────────────────────────────────────────────
class _AnalysisList(list):
    _from_analysis = True

class _RefDBList(list):
    _from_refdb = True

# ── DB de Referência (global, índice em memória) ──────────────────────────────
_G_REF_INDEX: dict = {}   # pos_hash → {san: count}
_G_REF_DB_NAME: str = ''
_G_REF_CALLBACKS: list = []

def _load_ref_db(path):
    """Indexa DB de referência em background.
    Formato: pos_hash → {san → (white, black, year, cont_moves[8])}
    Primeira partida encontrada por (pos_hash, san) é guardada."""
    global _G_REF_INDEX, _G_REF_DB_NAME
    if not path or not os.path.isfile(path): return
    _G_REF_DB_NAME = os.path.splitext(os.path.basename(path))[0]
    def worker():
        global _G_REF_INDEX
        idx = {}
        try:
            store = _PGNStore.from_file(path)
            for i in range(len(store)):
                try:
                    hdrs, moves, *_ = parse_pgn_completo(store[i])
                    white = hdrs.get('White', '?')
                    black = hdrs.get('Black', '?')
                    date  = hdrs.get('Date', '')
                    year  = date[:4] if date and len(date) >= 4 and date[:4].isdigit() else ''
                    board, side, castling, ep = fen_to_board(hdrs.get('FEN') or INIT_FEN)
                    h = _pos_hash(board)
                    for j, san in enumerate(moves[:20]):
                        if h not in idx: idx[h] = {}
                        if san not in idx[h]:
                            idx[h][san] = (white, black, year, moves[j:j+8])
                        try: board, castling, ep = apply_san(board, san, side, castling, ep)
                        except Exception: break
                        h = _pos_hash(board)
                        side = 'b' if side == 'w' else 'w'
                except Exception: continue
        except Exception: pass
        _G_REF_INDEX = idx
        for cb in list(_G_REF_CALLBACKS):
            QTimer.singleShot(0, cb)
        _G_REF_CALLBACKS.clear()
    threading.Thread(target=worker, daemon=True).start()

class _SFSignals(QObject):
    sf_line      = pyqtSignal(str)
    sf_status    = pyqtSignal(str, str)
    sf_depth     = pyqtSignal(str)
    sf_turn      = pyqtSignal(str)
    game_add     = pyqtSignal(int, object)
    game_refresh = pyqtSignal()
    game_go      = pyqtSignal(int)
    game_status  = pyqtSignal(str, str)
    game_done    = pyqtSignal()
    game_progress = pyqtSignal(int, int)
    tb_result    = pyqtSignal(str, object)

def _make_app_icon():
    """Ícone 32×32 com mini-tabuleiro de xadrez."""
    px = QPixmap(32, 32)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    sq = 8
    for r in range(4):
        for c in range(4):
            dark = (r + c) % 2 == 1
            p.fillRect(c * sq, r * sq, sq, sq,
                       QColor('#B58863') if dark else QColor('#F0D9B5'))
    p.setFont(QFont('Segoe UI Symbol', 18))
    p.setPen(QColor('#1A1A1A'))
    p.drawText(QRect(0, 0, 32, 32), Qt.AlignmentFlag.AlignCenter, '♞')
    p.end()
    return QIcon(px)

# ── Barra tricolor de resultado ───────────────────────────────────────────────
class _Aviso(QObject):
    """Leva uma função da thread para a janela (07/11/2026): QTimer.singleShot chamado de
    threading.Thread não dispara, porque a thread não tem laço de eventos."""
    chamar = pyqtSignal(object)

class _StatsBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(18)
        self._w = self._d = self._b = 0

    def set_results(self, w, d, b):
        self._w = w; self._d = d; self._b = b; self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        n = self._w + self._d + self._b
        if n == 0:
            p.fillRect(self.rect(), QColor('#E8EAED')); return
        W = self.width(); H = self.height()
        xw = round(W * self._w / n); xd = round(W * (self._w + self._d) / n)
        f = QFont('Atkinson Hyperlegible', 9, QFont.Weight.Bold)
        p.setFont(f)
        def seg(x0, w2, col_hex, pct):
            if w2 <= 0: return
            p.fillRect(x0, 0, w2, H, QColor(col_hex))
            if w2 > 24:
                p.setPen(QColor('#202124') if col_hex == '#EEF0D8' else QColor('#FFFFFF'))
                p.drawText(QRect(x0, 0, w2, H), Qt.AlignmentFlag.AlignCenter,
                           '{:.0%}'.format(pct))
        seg(0, xw, '#EEF0D8', self._w/n)
        seg(xw, xd-xw, '#9E9E9E', self._d/n)
        seg(xd, W-xd, '#424242', self._b/n)
        p.end()

# ── Tabuleiro ─────────────────────────────────────────────────────────────────
class BoardWidget(QWidget):
    SQ = 52

    def __init__(self, parent=None, on_move=None, sq=None):
        super().__init__(parent)
        self.SQ = sq if sq is not None else self.__class__.SQ
        self.setFixedSize(self.SQ * 8, self.SQ * 8)
        self._board = {}; self._last_from = None; self._last_to = None
        self._selected = None; self._legal_dsts = set()
        self._on_move = on_move; self._side = 'w'
        self._interactive = False; self._flipped = False

    def set_position(self, board, last_from=None, last_to=None, side='w', interactive=False):
        self._board = board; self._last_from = last_from; self._last_to = last_to
        self._selected = None; self._legal_dsts = set()
        self._side = side; self._interactive = interactive; self.update()

    def _vis(self, col, row):
        if self._flipped: return ((7-col)*self.SQ, (7-row)*self.SQ)
        return (col*self.SQ, row*self.SQ)

    def toggle_flip(self): self._flipped = not self._flipped; self.update()

    def _sq_from_pos(self, x, y):
        col = x // self.SQ; row = y // self.SQ
        if 0 <= col < 8 and 0 <= row < 8:
            return (7-col, 7-row) if self._flipped else (col, row)
        return None

    def _compute_legal(self, sq, piece):
        return {(c,r) for c in range(8) for r in range(8)
                if _can_reach(self._board, piece, sq[0], sq[1], c, r, '-', 'KQkq')}

    def mousePressEvent(self, event):
        if not self._interactive or event.button() != Qt.MouseButton.LeftButton: return
        sq = self._sq_from_pos(int(event.position().x()), int(event.position().y()))
        if sq is None: return
        if self._selected is None:
            piece = self._board.get(sq)
            if piece and (piece.isupper() == (self._side == 'w')):
                self._selected = sq; self._legal_dsts = self._compute_legal(sq, piece); self.update()
        else:
            if sq == self._selected:
                self._selected = None; self._legal_dsts = set(); self.update()
            else:
                piece = self._board.get(sq)
                if piece and (piece.isupper() == (self._side == 'w')):
                    self._selected = sq; self._legal_dsts = self._compute_legal(sq, piece); self.update()
                else:
                    frm = self._selected; self._selected = None; self._legal_dsts = set()
                    if self._on_move: self._on_move(frm, sq)

    def _draw_marble(self, p, x, y, SQ, is_light, ci, ri):
        """Casa com veios de mármore — mesma fórmula do SvgPieceDiagram do PDF."""
        p.fillRect(x, y, SQ, SQ, QColor(SQ_LIGHT if is_light else SQ_DARK))
        p.save()
        p.setClipRect(x, y, SQ, SQ)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor('#DAE4DB' if is_light else '#557F72'), max(0.6, SQ * 0.0095)))
        for vein in range(3):
            path = QPainterPath()
            for step in range(17):
                u = step / 16
                yy = y + SQ - (vein/3 + 0.16*u + 0.045*math.sin(u*9 + ri + ci + vein)) * SQ
                if step == 0: path.moveTo(x, yy)
                else: path.lineTo(x + u*SQ, yy)
            p.drawPath(path)
        p.restore()

    def _draw_wood(self, p, x, y, SQ, is_light, ci, ri):
        """Fill one square with a wood-grain texture."""
        if BOARD_COLOR == 'marble':
            self._draw_marble(p, x, y, SQ, is_light, ci, ri); return
        base = QColor(SQ_LIGHT if is_light else SQ_DARK)
        p.fillRect(x, y, SQ, SQ, base)
        rng = random.Random(ci * 31 + ri * 17)
        p.save()
        p.setClipRect(x, y, SQ, SQ)
        if is_light:
            grain_colors = [
                QColor(220, 185, 145, 60),
                QColor(200, 160, 110, 45),
                QColor(240, 210, 165, 50),
                QColor(180, 140,  90, 35),
            ]
        else:
            grain_colors = [
                QColor(140,  95,  55, 70),
                QColor(120,  75,  35, 55),
                QColor(160, 110,  65, 60),
                QColor(100,  60,  20, 45),
            ]
        n_lines = rng.randint(6, 11)
        for _ in range(n_lines):
            angle_deg = rng.uniform(-12, 12)
            angle_rad = math.radians(angle_deg)
            yoff = rng.uniform(-SQ * 0.3, SQ * 1.3)
            col  = rng.choice(grain_colors)
            width = rng.uniform(0.7, 2.2)
            pen = QPen(col, width)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            span = SQ * 2
            cx = x + SQ / 2
            cy = y + yoff
            x1 = int(cx - span * math.cos(angle_rad) - span * math.sin(angle_rad))
            y1 = int(cy - span * math.sin(angle_rad) + span * math.cos(angle_rad))
            x2 = int(cx + span * math.cos(angle_rad) + span * math.sin(angle_rad))
            y2 = int(cy + span * math.sin(angle_rad) - span * math.cos(angle_rad))
            p.drawLine(x1, y1, x2, y2)
        p.restore()

    def paintEvent(self, event):
        p = QPainter(self); SQ = self.SQ
        dirs8 = ((-1,-1),(-1,0),(-1,1),(0,-1),(0,1),(1,-1),(1,0),(1,1))
        for r in range(8):
            for c in range(8):
                x, y = self._vis(c, r); sq = (c, r)
                if sq == self._selected:            col = QColor(SQ_SELECT)
                elif sq in self._legal_dsts:        col = QColor(SQ_LEGAL)
                elif sq in (self._last_from, self._last_to): col = QColor(SQ_HI)
                else:                               col = None
                if col is not None:
                    p.fillRect(x, y, SQ, SQ, col)
                else:
                    self._draw_wood(p, x, y, SQ, (r+c) % 2 == 0, c, r)
                cc = SQ_DARK if (r+c)%2==0 else SQ_LIGHT
                p.setPen(QColor(cc)); p.setFont(QFont('Atkinson Hyperlegible', 9, QFont.Weight.Bold))
                if (not self._flipped and c==0) or (self._flipped and c==7):
                    lbl = str(r+1) if self._flipped else str(8-r)
                    p.drawText(QRect(x, y, SQ//2, SQ//2), Qt.AlignmentFlag.AlignCenter, lbl)
                if (not self._flipped and r==7) or (self._flipped and r==0):
                    lbl = chr(ord('h')-c) if self._flipped else chr(ord('a')+c)
                    p.drawText(QRect(x+SQ//2, y+SQ//2, SQ//2, SQ//2),
                               Qt.AlignmentFlag.AlignCenter, lbl)
                if sq in self._legal_dsts and sq not in self._board:
                    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor('#3a8a3a'))
                    r2 = SQ//6; cx2 = x+SQ//2; cy2 = y+SQ//2
                    p.drawEllipse(cx2-r2, cy2-r2, r2*2, r2*2); p.setBrush(Qt.BrushStyle.NoBrush)

        if self._last_from and self._last_to:
            fx, fy = self._vis(*self._last_from); tx, ty = self._vis(*self._last_to)
            fx += SQ//2; fy += SQ//2; tx += SQ//2; ty += SQ//2
            aw = max(3, SQ//14)
            pen = QPen(QColor('#F5A623'), aw); pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen); p.drawLine(fx, fy, tx, ty)
            dx = tx-fx; dy = ty-fy; lg = math.sqrt(dx*dx+dy*dy)
            if lg > 0:
                ux = dx/lg; uy = dy/lg; px = -uy; py = ux
                ah = SQ//3; aw2 = SQ//8
                tip = QPoint(tx, ty)
                b1  = QPoint(int(tx-ux*ah+px*aw2), int(ty-uy*ah+py*aw2))
                b2  = QPoint(int(tx-ux*ah-px*aw2), int(ty-uy*ah-py*aw2))
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor('#F5A623'))
                p.drawPolygon(QPolygon([tip, b1, b2])); p.setBrush(Qt.BrushStyle.NoBrush)

        fsize = int(SQ * 0.62)
        for (col, row), piece in self._board.items():
            x, y = self._vis(col, row)
            if BOARD_THEME != 'modern':
                px = _get_piece_pixmap(piece, SQ)
                if px:
                    p.drawPixmap(x, y, px); continue
            sym  = PIECE_SYMS.get(piece.lower(), piece)        # glifo sólido
            dsym = PIECE_DETAIL.get(piece.lower(), sym)        # glifo oco (detalhes)
            is_w = piece.isupper()
            out_c  = QColor('#111111') if is_w else QColor('#DDDDDD')
            fill_c = QColor('#FFFFFF') if is_w else QColor('#111111')
            det_c  = QColor('#1A1A1A') if is_w else QColor('#CCCCCC')
            pf = int(fsize*0.88) if piece.lower()=='b' else fsize
            p.setFont(QFont('Segoe UI Symbol', pf))
            rect = QRect(x, y, SQ, SQ)
            p.setPen(out_c)
            if is_w:
                # brancas: contorno fino 1px
                for dx,dy in dirs8:
                    p.drawText(QRect(x+dx,y+dy,SQ,SQ), Qt.AlignmentFlag.AlignCenter, sym)
            else:
                # pretas: duplo passe 2px + 1px
                for dx,dy in dirs8:
                    p.drawText(QRect(x+dx*2,y+dy*2,SQ,SQ), Qt.AlignmentFlag.AlignCenter, sym)
                for dx,dy in dirs8:
                    p.drawText(QRect(x+dx,y+dy,SQ,SQ), Qt.AlignmentFlag.AlignCenter, sym)
            # preenchimento sólido
            p.setPen(fill_c); p.drawText(rect, Qt.AlignmentFlag.AlignCenter, sym)
            # detalhe interno (somente brancas)
            if is_w:
                p.setPen(det_c); p.drawText(rect, Qt.AlignmentFlag.AlignCenter, dsym)
        p.end()

# ═══════════════════════════════════════════════════════════════════
# BoardViewer — editor de partida
# ═══════════════════════════════════════════════════════════════════
class BoardViewer(QMainWindow):

    NAG_TABLE = [   # códigos padrão do PGN — ver _NAG_INLINE
        (1,'!','Bom lance'),(2,'?','Erro'),(3,'!!','Lance brilhante'),
        (4,'??','Erro grave'),(5,'!?','Lance interessante'),(6,'?!','Lance duvidoso'),
        (7,'□','Lance único'),(10,'=','Posição igual'),(13,'∞','Pouco clara'),
        (14,'+=','Brancas um pouco melhor'),(15,'=+','Pretas um pouco melhor'),
        (16,'±','Brancas estão melhores'),(17,'∓','Pretas estão melhores'),
        (18,'+-','Brancas: vantagem decisiva'),(19,'-+','Pretas: vantagem decisiva'),
        (22,'⊙','Zugzwang'),(32,'⟳','Desenvolvimento'),(36,'↑','Iniciativa'),
        (40,'→','Ataque'),(44,'=∞','Compensação'),(132,'⇆','Contrajogo'),
        (138,'⊕','Apuro de tempo'),(140,'∆','Com a ideia'),(142,'⌓','Melhor é'),(146,'N','Novidade'),
    ]

    def __init__(self, parent_app, moves, headers):
        super().__init__()
        self.setWindowTitle("Visualizador de Tabuleiro")
        self.resize(1100, 750)

        self._app        = parent_app
        self._headers    = headers
        self._moves      = moves
        self._positions  = build_positions(moves, headers.get('FEN') or INIT_FEN)
        self._idx        = 0
        self._intro      = ''
        self._comments   = {}
        self._variants   = {}
        self._var_comments = {}

        self._var_active    = False
        self._var_moves     = []
        self._var_positions = []
        self._var_idx       = 0
        self._var_origin    = 0
        self._var_vi        = 0
        self._var_side_base = 0

        self._sub_var_data  = {}
        self._edit_mode     = True
        self._editing_var_cmt = None
        self._last_var_key  = None
        self._on_save_callback = None
        self._source_filepath  = None

        self._undo_stack = []
        self._redo_stack = []

        self._sf_running   = False
        self._sf_proc      = None
        self._sf_ignorar   = 0
        self._sf_syz_enviado = ''
        self._analysis_running = False
        self._analysis_proc    = None
        self._analysis_errors  = {}
        self._analysis_scores  = {}
        self._sf_multipv   = {}
        self._sf_signals   = _SFSignals()

        self._build_ui(headers)
        self._connect_sf_signals()
        self._update()

    def _connect_sf_signals(self):
        sig = self._sf_signals
        sig.sf_line.connect(self._sf_process_line)
        sig.sf_status.connect(self._on_sf_status)
        sig.tb_result.connect(self._tb_show)
        sig.sf_depth.connect(self._sf_depth_lbl.setText)
        sig.sf_turn.connect(self._sf_turn_lbl.setText)
        sig.game_add.connect(self._on_game_add_var)
        sig.game_refresh.connect(lambda: (
            self._populate_moves_panel(), self._highlight_move(self._idx)))
        sig.game_go.connect(lambda i: self._go(i))
        sig.game_status.connect(self._on_sf_status)
        sig.game_done.connect(self._analysis_done)
        sig.game_progress.connect(self._on_game_progress)

    def _vsep(self):
        f = QFrame(); f.setFrameShape(QFrame.Shape.VLine)
        f.setStyleSheet('color:{}'.format(BORDER)); return f

    def _make_action(self, shortcut, slot):
        a = QAction(self); a.setShortcut(shortcut); a.triggered.connect(slot); return a

    def _build_ui(self, headers):
        white  = headers.get('White',  '?')
        black  = headers.get('Black',  '?')
        result = headers.get('Result', '*')
        event  = headers.get('Event',  '')
        date   = headers.get('Date',   '')

        # ── Menu bar ──────────────────────────────────────────────────────────
        mb = self.menuBar()
        def mact(menu, label, slot, shortcut=None):
            a = QAction(label, self); a.triggered.connect(slot)
            if shortcut: a.setShortcut(QKeySequence(shortcut))
            menu.addAction(a)

        m_edit = mb.addMenu('Editar')
        mact(m_edit, 'Inserir comentário antes do lance', self._insert_before)
        mact(m_edit, 'Inserir comentário após o lance',  self._insert_after)
        mact(m_edit, 'Apagar comentário',                self._delete_comment)
        m_edit.addSeparator()
        mact(m_edit, 'Apagar remanescentes',             self._apagar_remanescentes)
        mact(m_edit, 'Apagar variante selecionada',      self._apagar_variante_selecionada)
        mact(m_edit, 'Apagar todos os comentários',      self._apagar_todos_comentarios)
        m_edit.addSeparator()
        mact(m_edit, 'Desfazer', self._undo, 'Ctrl+Z')
        mact(m_edit, 'Refazer',  self._redo, 'Ctrl+Y')

        m_exp = mb.addMenu('Exportar')
        mact(m_exp, 'Inserir diagrama no comentário', self._insert_diagram)
        m_exp.addSeparator()
        mact(m_exp, 'Exportar PDF…',  self._export_pdf)
        mact(m_exp, 'Copiar PGN',     self._copy_edited_pgn)
        mact(m_exp, 'Copiar FEN',     self._copy_fen)

        m_view2 = mb.addMenu('Visualizar')
        m_cores2 = m_view2.addMenu('Cores do Tabuleiro')
        _cores_ag2 = QActionGroup(self); _cores_ag2.setExclusive(True)
        for cid,(cl,cd,clabel) in BOARD_COLOR_SCHEMES.items():
            ca = QAction(clabel, self, checkable=True)
            ca.setChecked(cid == BOARD_COLOR)
            ca.triggered.connect(lambda chk, c=cid: (
                _apply_board_color(c), self._board_w.update()))
            _cores_ag2.addAction(ca); m_cores2.addAction(ca)

        cw = QWidget(); self.setCentralWidget(cw)
        root = QVBoxLayout(cw); root.setContentsMargins(6,4,6,4); root.setSpacing(2)

        hdr = QWidget(); hdr.setStyleSheet('background:{}'.format(BG_DARK))
        hl = QHBoxLayout(hdr); hl.setContentsMargins(8,2,8,2)
        self._hdr_lbl = QLabel('  {} x {}  ({})'.format(white, black, result))
        self._hdr_lbl.setStyleSheet('font:bold 11pt Atkinson Hyperlegible; color:{}'.format(TEXT))
        hl.addWidget(self._hdr_lbl)
        self._info_lbl = QLabel('{}   {}'.format(event, date).strip())
        self._info_lbl.setStyleSheet('font:10pt Atkinson Hyperlegible; color:{}'.format(TEXT_DIM))
        hl.addWidget(self._info_lbl, 1, Qt.AlignmentFlag.AlignRight)
        root.addWidget(hdr)
        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet('color:{}'.format(BORDER)); root.addWidget(sep)

        # Toolbar
        tb = QWidget(); tb.setStyleSheet('background:{}'.format(BG_DARK))
        tl = QHBoxLayout(tb); tl.setContentsMargins(4,2,4,2); tl.setSpacing(2)

        def tbtn2(text, cmd, bg='#F1F3F4', fg=ACCENT):
            b = QPushButton(text); b.setStyleSheet(
                'QPushButton{{background:{};color:{};border:1px solid #ccc;'
                'border-radius:3px;padding:2px 6px;font:10pt Atkinson Hyperlegible;}}'
                'QPushButton:hover{{background:#E8F0FE;}}'.format(bg, fg))
            b.clicked.connect(cmd); return b

        tl.addWidget(tbtn2('📄 Nova', self._nova_partida_board, '#E8F0FE', ACCENT))
        tl.addWidget(self._vsep())
        tl.addWidget(tbtn2('↩', self._undo, '#E8EAED', ACCENT))
        tl.addWidget(tbtn2('↪', self._redo, '#E8EAED', ACCENT))
        tl.addWidget(self._vsep())
        tl.addWidget(tbtn2('NAG ♟', self._open_nag_picker, '#FEF3C7', '#92400E'))
        tl.addWidget(self._vsep())
        tl.addWidget(tbtn2('◀ Partida anterior', lambda: self._trocar_partida(-1)))
        tl.addWidget(tbtn2('Próxima partida ▶', lambda: self._trocar_partida(+1)))
        tl.addWidget(self._vsep())
        tl.addWidget(tbtn2('💾 Salvar', self._save_comment_to_pgn))
        tl.addWidget(tbtn2('📋 Copiar', self._copy_edited_pgn))
        tl.addWidget(tbtn2('📄 PDF',    self._export_pdf, '#FEF3C7', '#92400E'))
        tl.addStretch()
        self._edit_status_lbl = QLabel('')
        self._edit_status_lbl.setStyleSheet('color:{};font:10pt Atkinson Hyperlegible'.format(TEXT_DIM))
        tl.addWidget(self._edit_status_lbl)
        root.addWidget(tb)

        main = QWidget(); ml = QHBoxLayout(main); ml.setContentsMargins(0,0,0,0); ml.setSpacing(4)
        root.addWidget(main, 1)

        # Coluna esquerda
        left = QWidget(); ll = QVBoxLayout(left); ll.setContentsMargins(0,0,0,0); ll.setSpacing(3)
        bf = QFrame(); bf.setFrameShape(QFrame.Shape.Box)
        bf.setStyleSheet('border:2px solid {}'.format(BORDER))
        bfl = QVBoxLayout(bf); bfl.setContentsMargins(0,0,0,0)
        self._board_w = BoardWidget(bf, on_move=self._on_board_move)
        bfl.addWidget(self._board_w)
        ll.addWidget(bf)

        self._move_lbl = QLabel('')
        self._move_lbl.setStyleSheet('font:bold 11pt Atkinson Hyperlegible;color:{}'.format(ACCENT))
        ll.addWidget(self._move_lbl)

        nav = QWidget(); nav.setStyleSheet('background:{}'.format(BG_DARK))
        nl = QHBoxLayout(nav); nl.setContentsMargins(4,3,4,3); nl.setSpacing(3)
        self._tip_lbl = QLabel('← → Home End')
        self._tip_lbl.setStyleSheet('font:9pt Atkinson Hyperlegible;color:{}'.format(TEXT_DIM))
        for sym, cmd, tip in [('|<',self._first,'Início'),('<<',self._prev,'Lance anterior'),
                               ('>>',self._next,'Próximo lance'),('>|',self._last,'Final')]:
            b = QPushButton(sym); b.setFixedSize(36,28)
            b.setStyleSheet('QPushButton{{font:bold 12pt "Atkinson Hyperlegible Mono";background:{};'
                            'color:{};border:2px outset #ccc;}}'
                            'QPushButton:hover{{background:{}}}'.format(BG_DARK,ACCENT,BTN_ACT))
            b.clicked.connect(cmd)
            b.enterEvent = lambda e,t=tip: self._tip_lbl.setText(t)
            b.leaveEvent = lambda e: self._tip_lbl.setText('← → Home End')
            nl.addWidget(b)
        nl.addWidget(self._vsep())
        flip_btn = QPushButton('⇅'); flip_btn.setFixedSize(32,28)
        flip_btn.setStyleSheet('QPushButton{{background:{};color:{};border:1px solid #ccc;}}'
                               'QPushButton:hover{{background:{}}}'.format(BG_DARK,TEXT_DIM,BTN_ACT))
        flip_btn.clicked.connect(self._flip_board); nl.addWidget(flip_btn)
        nl.addStretch()
        self._pos_lbl = QLabel('')
        self._pos_lbl.setStyleSheet('font:bold 10pt Atkinson Hyperlegible;color:{}'.format(ACCENT))
        nl.addWidget(self._pos_lbl); nl.addWidget(self._tip_lbl)
        ll.addWidget(nav)

        self._exit_var_btn = QPushButton('<< Voltar à linha principal')
        self._exit_var_btn.setStyleSheet(
            'background:#DDA0DD;color:#4B004B;font:bold 10pt Atkinson Hyperlegible;border:2px outset #ccc;')
        self._exit_var_btn.clicked.connect(self._exit_variant)
        self._exit_var_btn.setVisible(False)
        ll.addWidget(self._exit_var_btn)
        ll.addStretch()
        ml.addWidget(left)

        sep2 = QFrame(); sep2.setFrameShape(QFrame.Shape.VLine)
        sep2.setStyleSheet('color:{}'.format(BORDER)); ml.addWidget(sep2)

        # Coluna direita — splitter
        right = QWidget(); rl = QVBoxLayout(right); rl.setContentsMargins(0,0,0,0)
        self._right_split = QSplitter(Qt.Orientation.Vertical)
        rl.addWidget(self._right_split, 1)
        ml.addWidget(right, 1)

        # Painel lances
        lances_w = QWidget(); lances_l = QVBoxLayout(lances_w)
        lances_l.setContentsMargins(0,0,0,0); lances_l.setSpacing(2)
        lh = QWidget(); lh.setStyleSheet('background:{}'.format(BG_DARK))
        lhlay = QHBoxLayout(lh); lhlay.setContentsMargins(8,2,8,2)
        lbl2 = QLabel('Lances'); lbl2.setStyleSheet('font:bold 11pt Atkinson Hyperlegible;color:{}'.format(ACCENT))
        lhlay.addWidget(lbl2)
        lhlay.addWidget(QLabel('(clique para navegar)'))
        eco_txt = headers.get('Opening','') or headers.get('ECO','')
        self._eco_lbl = QLabel(eco_txt)
        self._eco_lbl.setStyleSheet('font:italic 10pt Atkinson Hyperlegible;color:{}'.format(TEXT_DIM))
        lhlay.addWidget(self._eco_lbl, 1, Qt.AlignmentFlag.AlignRight)
        lances_l.addWidget(lh)
        self._moves_browser = QTextBrowser()
        self._moves_browser.setOpenLinks(False)
        self._moves_browser.anchorClicked.connect(self._on_anchor_clicked)
        self._moves_browser.setStyleSheet(
            'font:12pt Atkinson Hyperlegible;background:#FFFFFF;border:none;')
        lances_l.addWidget(self._moves_browser, 1)
        self._right_split.addWidget(lances_w)

        # Painel comentário
        comment_w = QWidget(); cl = QVBoxLayout(comment_w)
        cl.setContentsMargins(0,0,0,0); cl.setSpacing(2)
        ch = QWidget(); ch.setStyleSheet('background:{}'.format(BG_DARK))
        chlay = QHBoxLayout(ch); chlay.setContentsMargins(8,2,4,2)
        lbl3 = QLabel('Editar comentário')
        lbl3.setStyleSheet('font:bold 11pt Atkinson Hyperlegible')
        chlay.addWidget(lbl3)
        self._cmt_lbl = QLabel('')
        self._cmt_lbl.setStyleSheet('color:{}'.format(ACCENT))
        chlay.addWidget(self._cmt_lbl, 1)
        chlay.addWidget(tbtn2('✕ Var',  self._apagar_variante_selecionada, '#FEE2E2','#B91C1C'))
        chlay.addWidget(tbtn2('✕ Tudo', self._apagar_todos_comentarios,    '#B91C1C','#FFFFFF'))
        cl.addWidget(ch)
        self._comment_box = QTextEdit()
        self._comment_box.setStyleSheet('font:11pt Atkinson Hyperlegible;background:#FFFFFF;')
        self._orig_focusout = self._comment_box.focusOutEvent
        self._comment_box.focusOutEvent = self._comment_focus_out
        cl.addWidget(self._comment_box, 1)
        self._right_split.addWidget(comment_w)

        # Painel SF
        sf_w = QWidget(); sf_w.setStyleSheet('background:{}'.format(BG_DARK))
        self._sf_widget = sf_w
        self._build_sf_panel(sf_w)
        self._right_split.addWidget(sf_w)

        QTimer.singleShot(200, lambda: self._right_split.setSizes([208, 156, 350]))

        self.addAction(self._make_action(QKeySequence(Qt.Key.Key_Right), self._next_move))
        self.addAction(self._make_action(QKeySequence(Qt.Key.Key_Left),  self._prev_move))
        self.addAction(self._make_action(QKeySequence(Qt.Key.Key_Home),  self._first))
        self.addAction(self._make_action(QKeySequence(Qt.Key.Key_End),   self._last))
        self.addAction(self._make_action(QKeySequence('Ctrl+Z'), self._undo))
        self.addAction(self._make_action(QKeySequence('Ctrl+Y'), self._redo))
        self.addAction(self._make_action(QKeySequence('Ctrl+Space'), self._sf_btn.toggle))   # como no SK Chess
        self.addAction(self._make_action(QKeySequence('F8'), lambda: self._sf_ir_erro(1)))
        self.addAction(self._make_action(QKeySequence('Shift+F8'), lambda: self._sf_ir_erro(-1)))
        QTimer.singleShot(0, self._sf_pre_carregar)

    def _next_move(self): self._go(self._var_idx+1 if self._var_active else self._idx+1)
    def _prev_move(self): self._go(self._var_idx-1 if self._var_active else self._idx-1)
    def _prev(self): self._prev_move()
    def _next(self): self._next_move()
    def _first(self): self._go(0)
    def _last(self):
        n = len(self._moves)
        self._go(n if n else 0)

    def _build_sf_panel(self, parent):
        pl = QVBoxLayout(parent); pl.setContentsMargins(4,2,4,4); pl.setSpacing(2)
        hdr = QWidget(); hl = QHBoxLayout(hdr); hl.setContentsMargins(4,2,4,2)
        lbl = QLabel('♟ Stockfish'); lbl.setStyleSheet('font:bold 11pt Atkinson Hyperlegible')
        hl.addWidget(lbl)
        self._sf_turn_lbl = QLabel('')
        self._sf_turn_lbl.setStyleSheet('color:{};font:10pt Atkinson Hyperlegible'.format(TEXT_DIM))
        hl.addWidget(self._sf_turn_lbl); hl.addStretch()
        self._sf_depth_lbl = QLabel('')
        self._sf_depth_lbl.setStyleSheet('color:{};font:bold 10pt Atkinson Hyperlegible'.format(ACCENT))
        hl.addWidget(self._sf_depth_lbl)
        self._sf_status_lbl = QLabel('Pronto')
        self._sf_status_lbl.setStyleSheet('color:{};font:10pt Atkinson Hyperlegible'.format(TEXT_DIM))
        hl.addWidget(self._sf_status_lbl)
        self._ref_db_lbl = QLabel('')
        self._ref_db_lbl.setStyleSheet('color:#E37400;font:italic 10pt Atkinson Hyperlegible;margin-left:8px')
        hl.addWidget(self._ref_db_lbl)
        pl.addWidget(hdr)
        self._update_ref_lbl()

        ctrl = QWidget(); cl2 = QHBoxLayout(ctrl); cl2.setContentsMargins(2,0,2,0); cl2.setSpacing(4)
        cl2.addWidget(QLabel('Prof:'))
        self._sf_depth_spin = QSpinBox(); self._sf_depth_spin.setRange(5,50)
        self._sf_depth_spin.setValue(20); self._sf_depth_spin.setFixedWidth(55)
        cl2.addWidget(self._sf_depth_spin)
        cl2.addWidget(self._vsep())
        cl2.addWidget(QLabel('seg/lance:'))
        self._sf_game_ms_spin = QSpinBox(); self._sf_game_ms_spin.setRange(1,30)
        self._sf_game_ms_spin.setValue(3); self._sf_game_ms_spin.setFixedWidth(50)
        cl2.addWidget(self._sf_game_ms_spin)
        cl2.addWidget(self._vsep())
        cl2.addWidget(QLabel('SF:'))
        self._sf_path_edit = QLineEdit()
        saved = self._sf_load_saved_path() or self._find_stockfish_path() or ''
        self._sf_path_edit.setText(saved); self._sf_path_edit.setFixedWidth(180)
        cl2.addWidget(self._sf_path_edit)
        btn_br = QPushButton('...'); btn_br.setFixedWidth(28)
        btn_br.clicked.connect(self._sf_browse); cl2.addWidget(btn_br)
        cl2.addStretch()
        btn_stop = QPushButton('■ Parar')
        btn_stop.setStyleSheet('background:#FEE2E2;color:#B91C1C;font:bold 10pt Atkinson Hyperlegible;')
        btn_stop.clicked.connect(self._sf_stop); cl2.addWidget(btn_stop)
        btn_game = QPushButton('🔬 Analisar jogo')
        btn_game.setStyleSheet('background:#E8F0FE;color:#1A73E8;font:bold 10pt Atkinson Hyperlegible;')
        btn_game.clicked.connect(self._sf_analyze_game); cl2.addWidget(btn_game)
        # 10/11/2026: o motor abre desligado (o processo fica carregado); liga/desliga aqui ou Ctrl+Espaço
        self._sf_btn = QPushButton(); self._sf_btn.setCheckable(True)
        self._sf_btn.toggled.connect(self._sf_ligar); cl2.addWidget(self._sf_btn)
        self._sf_btn_texto()
        pl.addWidget(ctrl)

        self._sf_progress = QProgressBar()
        self._sf_progress.setFixedHeight(6)
        self._sf_progress.setTextVisible(False)
        self._sf_progress.setVisible(False)
        self._sf_progress.setStyleSheet(
            'QProgressBar{border:none;background:#E8EAED;border-radius:3px;}'
            'QProgressBar::chunk{background:#1A73E8;border-radius:3px;}')
        pl.addWidget(self._sf_progress)

        self._tb_box = QTextBrowser()
        self._tb_box.setOpenLinks(False)
        self._tb_box.setMaximumHeight(110)
        self._tb_box.setStyleSheet(
            "font:11pt 'Segoe UI Symbol';background:#FFFBEA;border:1px solid {}".format(BORDER))
        self._tb_box.setVisible(False)
        pl.addWidget(self._tb_box)
        self._tb_fen = None

        self._sf_lines_box = QTextBrowser()
        self._sf_lines_box.setOpenLinks(False)
        self._sf_lines_box.setStyleSheet(
            "font:12pt 'Segoe UI Symbol';background:#FFFFFF;border:1px solid {}".format(BORDER))
        pl.addWidget(self._sf_lines_box, 1)

    # ── Painel de lances (HTML) ────────────────────────────────────────────────
    def load_comments(self, intro, move_comments, variants=None, var_comments=None):
        self._intro    = intro
        self._comments = move_comments
        self._variants = variants or {}
        if var_comments is not None:
            self._var_comments = var_comments
        self._acess_chave = None
        self._populate_moves_panel()
        self._update()

    def _populate_moves_panel(self):
        moves    = self._moves
        comments = self._comments
        variants = self._variants
        intro    = self._intro
        vcomms   = self._var_comments
        cur      = self._idx

        parts = ['<html><body style="font-family:Atkinson Hyperlegible;font-size:12pt;margin:4px 8px;line-height:1.5;">']

        if intro:
            parts.append('<a href="cmt:-1"><i style="color:#5F6368;">{}</i></a><br><br>'.format(_he(intro)))

        move_num = 1; is_white = True
        self._sub_var_data = {}

        for idx, san in enumerate(moves):
            fig = _san_to_fig(san)
            if is_white:
                parts.append('<span style="color:#5F6368;font-size:10pt;">{}.</span>&nbsp;'.format(move_num))

            selected = (not self._var_active) and (cur > 0) and (idx == cur - 1)
            href = 'move:{}'.format(idx + 1)
            if selected:
                parts.append('<a name="sel"></a>'
                    '<span style="background-color:#1A73E8;border-radius:2px;padding:0 2px;">'
                    '<a href="{}" style="color:#FFFFFF;font-weight:bold;text-decoration:none;">{}</a>'
                    '</span>'.format(href, _he(fig)))
            else:
                parts.append('<a href="{}" style="color:#202124;font-weight:bold;text-decoration:none;">{}</a>'.format(href, _he(fig)))

            err = self._analysis_errors.get(idx + 1)
            if err:
                ecols = {'err_blunder':'#B91C1C','err_mistake':'#B45309','err_inaccuracy':'#B45309'}
                ec = ecols.get(err['tag'], '#B91C1C')
                parts.append('<span style="color:{};font-weight:bold;">{}</span>'.format(ec, _he(err['sym'])))

            cmt = comments.get(idx, '')
            nag_html, remainder = _strip_nags_html(cmt) if cmt else ('', '')
            if nag_html:
                parts.append('&nbsp;' + nag_html)
            parts.append('&nbsp; ')

            if remainder:
                parts.append('<br><a href="cmt:{}"><i style="color:#5F6368;margin-left:8px;">{}</i></a><br>'.format(
                    idx, _he(remainder)))
                if is_white:
                    parts.append('<span style="color:#5F6368;font-size:10pt;">{}...</span>&nbsp;'.format(move_num))

            # Variantes
            if idx in variants:
                for vi, var_sans in enumerate(variants[idx]):
                    if not var_sans: continue
                    parts.append('<br>&nbsp;&nbsp;<span style="color:#1A73E8;font-weight:bold;">▸</span>&nbsp;')
                    var_mn = move_num; var_white = is_white
                    intro_key = (idx, vi, -1)
                    if intro_key in vcomms:
                        parts.append('<i style="color:#5F6368;">{}</i>&nbsp;'.format(_he(vcomms[intro_key])))
                    for mi, vsan in enumerate(var_sans):
                        vfig = _san_to_fig(vsan)
                        if var_white:
                            parts.append('<span style="color:#5F6368;font-size:10pt;">{}.</span>&nbsp;'.format(var_mn))
                        vhref = 'var:{}_{}_{}'.format(idx, vi, mi)
                        # highlight if in this variant
                        if (self._var_active and self._var_origin == idx and
                                self._var_vi == vi and self._var_idx == mi + 1):
                            parts.append('<a name="sel"></a>'
                                '<span style="background-color:#1A73E8;border-radius:2px;padding:0 2px;">'
                                '<a href="{}" style="color:#FFFFFF;font-style:italic;text-decoration:none;">{}</a>'
                                '</span>&nbsp;'.format(vhref, _he(vfig)))
                        else:
                            parts.append('<a href="{}" style="color:#1A73E8;font-style:italic;text-decoration:none;">{}</a>&nbsp;'.format(vhref, _he(vfig)))

                        vcomm_key = (idx, vi, mi)
                        if vcomm_key in vcomms:
                            v_txt = vcomms[vcomm_key]
                            if v_txt.startswith('('):
                                sv_tokens = _parse_subvar_str(v_txt)
                                sv_sans_list = [val for tp,val in sv_tokens if tp=='san']
                                parts.append('<br>&nbsp;&nbsp;&nbsp;&nbsp;<span style="color:#C5221F;font-weight:bold;">↳</span>&nbsp;')
                                sv_mi = 0
                                for tok_tipo, tok_val in sv_tokens:
                                    if tok_tipo == 'comment':
                                        parts.append('<i style="color:#5F6368;">{}</i>&nbsp;'.format(_he(tok_val)))
                                    elif tok_tipo == 'num':
                                        parts.append('<span style="color:#5F6368;font-size:10pt;">{}</span>&nbsp;'.format(_he(tok_val)))
                                    elif tok_tipo == 'san':
                                        sv_href = 'sv:{}_{}_{}_{}'.format(idx, vi, mi, sv_mi)
                                        self._sub_var_data[(idx, vi, mi, sv_mi)] = {
                                            'parent_idx': idx, 'parent_vi': vi,
                                            'parent_mi': mi, 'sv_sans': sv_sans_list,
                                            'sv_mi': sv_mi, 'sv_start_is_white': var_white,
                                        }
                                        parts.append('<a href="{}" style="color:#C5221F;text-decoration:none;">{}</a>&nbsp;'.format(
                                            sv_href, _he(_san_to_fig(tok_val))))
                                        sv_mi += 1
                                    elif tok_tipo in ('text','subvar'):
                                        parts.append('<i style="color:#5F6368;">{}</i>&nbsp;'.format(_he(tok_val)))
                            else:
                                parts.append('<br>&nbsp;&nbsp;&nbsp;&nbsp;<i style="color:#5F6368;">{}</i>'.format(_he(v_txt)))
                        if not var_white: var_mn += 1
                        var_white = not var_white
                    parts.append('<br>')
                if is_white:
                    parts.append('<span style="color:#5F6368;font-size:10pt;">{}...</span>&nbsp;'.format(move_num))

            if not is_white: move_num += 1
            is_white = not is_white

        result = self._headers.get('Result','*')
        if result and result != '*':
            parts.append('&nbsp;&nbsp;<b>{}</b>'.format(_he(result)))

        parts.append('</body></html>')
        self._moves_browser.setHtml(''.join(parts))
        QTimer.singleShot(60, lambda: self._moves_browser.scrollToAnchor('sel'))

    def _on_anchor_clicked(self, url):
        try:
            href = url.toString()
            # Qt may percent-encode or restructure the URL; normalise
            from urllib.parse import unquote
            href = unquote(href)
            if ':' not in href: return
            scheme, _, rest = href.partition(':')
            # strip any leading slashes Qt may insert (e.g. var://0_1_2)
            rest = rest.lstrip('/')
            self._presave_comment()
            if scheme == 'move':
                self._click_move_idx(int(rest))
            elif scheme == 'var':
                p = rest.split('_')
                self._click_var_data(int(p[0]), int(p[1]), int(p[2]))
            elif scheme == 'sv':
                p = rest.split('_')
                self._click_subvar_data(int(p[0]), int(p[1]), int(p[2]), int(p[3]))
            elif scheme == 'cmt':
                self._click_comment_idx(int(rest))
        except Exception as e:
            import traceback
            self._set_status('Erro ao clicar: {} — {}'.format(type(e).__name__, e), error=True)
            traceback.print_exc()

    # ── Navegação ──────────────────────────────────────────────────────────────
    def _click_move_idx(self, idx):
        self._var_active = False
        self._exit_var_btn.setVisible(False)
        self._editing_var_cmt = None
        self._idx = idx
        self._update()

    def _click_var_data(self, idx, vi, mi):
        self._last_var_key = (idx, vi)
        self._var_vi = vi
        var_sans = self._variants[idx][vi]
        board = dict(self._positions[idx])
        side = 'w' if idx % 2 == 0 else 'b'
        castling = 'KQkq'; ep = '-'
        var_positions = [dict(board)]
        for vsan in var_sans:
            try:
                board, castling, ep = apply_san(board, vsan, side, castling, ep)
                var_positions.append(dict(board)); side = 'b' if side=='w' else 'w'
            except Exception: break
        self._var_active    = True
        self._var_moves     = var_sans
        self._var_positions = var_positions
        self._var_idx       = mi + 1
        self._var_origin    = idx
        self._var_side_base = idx
        QTimer.singleShot(0, self._update_var)
        QTimer.singleShot(0, lambda: self._load_var_comment(idx, vi, mi))
        if not self._analysis_running:
            QTimer.singleShot(100, self._sf_analyze)

    def _click_subvar_data(self, idx, vi, mi, sv_mi):
        key = (idx, vi, mi, sv_mi)
        if key not in self._sub_var_data: return
        info = self._sub_var_data[key]
        parent_idx = info['parent_idx']; parent_vi = info['parent_vi']
        parent_mi  = info['parent_mi'];  sv_sans   = info['sv_sans']
        self._last_var_key = (parent_idx, parent_vi)
        var_sans = self._variants[parent_idx][parent_vi]
        sv_start_is_white = info.get('sv_start_is_white')
        if (self._var_active and self._var_moves is var_sans
                and parent_mi < len(self._var_positions)):
            board = dict(self._var_positions[parent_mi])
        else:
            board = dict(self._positions[parent_idx])
            side_tmp = 'w' if parent_idx%2==0 else 'b'
            castling = 'KQkq'; ep = '-'
            for vsan in var_sans[:parent_mi]:
                try:
                    board, castling, ep = apply_san(board, vsan, side_tmp, castling, ep)
                    side_tmp = 'b' if side_tmp=='w' else 'w'
                except Exception: break
        if sv_start_is_white is None:
            sv_start_is_white = (parent_idx + parent_mi) % 2 == 0
        side = 'w' if sv_start_is_white else 'b'
        castling = 'KQkq'; ep = '-'
        sv_positions = [dict(board)]
        for vsan in sv_sans:
            try:
                board, castling, ep = apply_san(board, vsan, side, castling, ep)
                sv_positions.append(dict(board)); side = 'b' if side=='w' else 'w'
            except Exception: break
        sv_base_side = parent_idx + parent_mi
        self._var_active    = True
        self._var_moves     = sv_sans
        self._var_positions = sv_positions
        self._var_idx       = sv_mi + 1
        self._var_origin    = parent_idx
        self._var_side_base = sv_base_side
        QTimer.singleShot(0, self._update_var)
        QTimer.singleShot(0, lambda: self._load_var_comment(parent_idx, parent_vi, parent_mi, subvar=True))
        if not self._analysis_running:
            QTimer.singleShot(100, self._sf_analyze)

    def _click_comment_idx(self, ci):
        self._editing_var_cmt = None
        if ci == -1:
            self._idx = 0; text = self._intro; label = 'Intro'
        else:
            self._idx = ci + 1; text = self._comments.get(ci, '')
            mn = (ci + 2) // 2; dots = '.' if (ci+1)%2==1 else '...'
            label = 'após {}{}'.format(mn, dots)
        self._populate_moves_panel(); self._update()
        self._comment_box.setPlainText(text)
        self._cmt_lbl.setText(label)
        self._comment_box.setFocus()
        self._set_status('Clique em 💾 Salvar para gravar no banco.')

    def _go(self, idx):
        n=len(self._var_moves) if self._var_active else len(self._moves)
        if idx>n and _AC.ativo():
            _AC.fim_da_linha_editor(self._var_active,self._headers.get('Result','*')); return
        if self._var_active:
            self._var_idx = max(0, min(idx, len(self._var_moves)))
            self._update_var()
            self._populate_moves_panel()
            if not self._analysis_running:
                QTimer.singleShot(100, self._sf_analyze)
        else:
            self._idx = max(0, min(idx, len(self._moves)))
            self._update()

    def _update(self):
        idx = self._idx; moves = self._moves
        last_from = last_to = None
        if idx > 0:
            prev = self._positions[idx-1]; cur = self._positions[idx]
            all_sq = set(prev.keys()) | set(cur.keys())
            froms = [s for s in all_sq if prev.get(s) and not cur.get(s)]
            tos   = [s for s in all_sq if cur.get(s)  and not prev.get(s)]
            if froms: last_from = froms[0]
            if tos:   last_to   = tos[0]
        side_str = 'w' if idx%2==0 else 'b'
        self._board_w.set_position(self._positions[idx], last_from, last_to,
                                   side=side_str, interactive=self._edit_mode)
        if idx == 0:
            move_txt = 'Posicao inicial'
        else:
            mn = (idx+1)//2; dots = '.' if idx%2==1 else '...'
            turn = 'Brancas' if idx%2==1 else 'Pretas'
            move_txt = 'Lance {}{}  {}   [{}]'.format(mn, dots, moves[idx-1], turn)
        self._move_lbl.setText(move_txt)
        self._move_lbl.setStyleSheet('font:bold 11pt Atkinson Hyperlegible;color:{}'.format(ACCENT))
        comment = self._intro if idx==0 else self._comments.get(idx-1,'')
        self._comment_box.setPlainText(comment)
        self._editing_var_cmt = None
        self._pos_lbl.setText('{}/{}'.format(idx, len(moves)))
        for tag, visible in []:  pass
        self._populate_moves_panel()
        self._acess_falar()
        if not self._analysis_running:
            QTimer.singleShot(100, self._sf_analyze)

    def _highlight_move(self, idx):
        self._populate_moves_panel()

    def _update_var(self):
        self._exit_var_btn.setVisible(True)
        idx = self._var_idx; sans = self._var_moves; pos = self._var_positions
        last_from = last_to = None
        if idx > 0 and idx < len(pos):
            prev = pos[idx-1]; cur = pos[idx]
            all_sq = set(prev.keys())|set(cur.keys())
            froms = [s for s in all_sq if prev.get(s) and not cur.get(s)]
            tos   = [s for s in all_sq if cur.get(s)  and not prev.get(s)]
            if froms: last_from = froms[0]
            if tos:   last_to   = tos[0]
        board = pos[min(idx, len(pos)-1)]
        side_base = getattr(self, '_var_side_base', self._var_origin)
        var_side = 'w' if (side_base+idx)%2==0 else 'b'
        self._board_w.set_position(board, last_from, last_to,
                                   side=var_side, interactive=self._edit_mode)
        origin_mn = (self._var_origin//2)+1
        if idx == 0:
            move_txt = '[VARIANTE] pos. origem (após {}.)'.format(origin_mn)
        else:
            san = sans[idx-1] if idx-1 < len(sans) else '?'
            side = 'Brancas' if (side_base+idx)%2==1 else 'Pretas'
            move_txt = '[VAR]  {}  [{}]  {}/{}'.format(san, side, idx, len(sans))
        self._move_lbl.setText(move_txt)
        self._move_lbl.setStyleSheet('font:bold 11pt Atkinson Hyperlegible;color:#8B008B')
        self._pos_lbl.setText('VAR {}/{}'.format(idx, len(sans)))
        self._acess_falar()

    def _acess_falar(self):
        """Acessibilidade (07/11/2026): fala o lance mostrado e toca os bipes, como o Leitor."""
        if not _AC.ativo(): return
        chave=('v',self._var_origin,self._var_vi,self._var_idx) if self._var_active else ('p',self._idx)
        ant=getattr(self,'_acess_chave',None)
        if chave==ant: return
        self._acess_chave=chave
        sons=[]
        if ant is not None and ant[0]!=chave[0] and _AC.opcao('sons_navegacao'):
            sons.append('entrar' if chave[0]=='v' else 'sair')
        if self._var_active:
            i=self._var_idx; base=getattr(self,'_var_side_base',self._var_origin)
            if i==0: _AC.falar_lance_editor(None,0,prefixo='Origem da variante',sons_extra=sons); return
            _AC.falar_lance_editor(self._var_moves[i-1],base+i-1,
                self._var_comments.get((self._var_origin,self._var_vi,i-1),''),sons_extra=sons)
        else:
            i=self._idx
            if i==0: _AC.falar_lance_editor(None,0,self._intro,prefixo='Início da partida',sons_extra=sons); return
            _AC.falar_lance_editor(self._moves[i-1],i-1,self._comments.get(i-1,''),
                len(self._variants.get(i-1,[])),sons_extra=sons)

    def _exit_variant(self):
        self._var_active = False
        self._exit_var_btn.setVisible(False)
        self._update()
        if not self._analysis_running:
            QTimer.singleShot(100, self._sf_analyze)

    def _flip_board(self): self._board_w.toggle_flip()

    # ── Carrega comentário de variante no editor ───────────────────────────────
    def _load_var_comment(self, idx, vi, mi, subvar=False):
        self._presave_comment()
        key = (idx, vi, mi); self._editing_var_cmt = key
        text = self._var_comments.get(key, '')
        if subvar and text.startswith('('):
            inner = re.findall(r'\{([^}]*)\}', text)
            text = ' / '.join(inner) if inner else text
        self._comment_box.setPlainText(text)
        prefix = 'Sub-var' if subvar else 'VAR {}'.format(vi+1)
        self._cmt_lbl.setText('{} — após lance {}'.format(prefix, mi+1))
        self._comment_box.setFocus()
        self._set_status('Clique em 💾 Salvar para gravar no banco.')

    # ── Comentários ────────────────────────────────────────────────────────────
    def _comment_focus_out(self, event):
        self._presave_comment()
        self._orig_focusout(event)

    def _get_typed_comment(self):
        return self._comment_box.toPlainText().strip()

    def _presave_comment(self):
        txt = self._get_typed_comment()
        if self._editing_var_cmt is not None:
            key = self._editing_var_cmt
            if txt: self._var_comments[key] = txt
            else:   self._var_comments.pop(key, None)
            return
        idx = self._idx
        if idx == 0:
            self._intro = txt
        else:
            if txt: self._comments[idx-1] = txt
            else:   self._comments.pop(idx-1, None)

    def _insert_before(self):
        idx = self._idx
        if idx == 0:    self._set_status('Selecione um lance primeiro.', error=True); return
        txt = self._get_typed_comment()
        if not txt:     self._set_status('Digite um comentario.', error=True); return
        self._push_undo()
        if idx == 1:    self._intro = txt
        else:           self._comments[idx-2] = txt
        self._populate_moves_panel(); self._idx = idx; self._update()
        self._set_status('Comentario inserido antes do lance {}.'.format((idx+1)//2))

    def _insert_after(self):
        idx = self._idx
        if idx == 0:    self._set_status('Selecione um lance primeiro.', error=True); return
        txt = self._get_typed_comment()
        if not txt:     self._set_status('Digite um comentario.', error=True); return
        self._push_undo()
        self._comments[idx-1] = txt
        self._populate_moves_panel(); self._idx = idx; self._update()
        mn = (idx+1)//2; dots = '.' if idx%2==1 else '...'
        self._set_status('Comentario inserido apos lance {}{}.'.format(mn, dots))

    def _delete_comment(self):
        self._push_undo()
        idx = self._idx
        if idx == 0: self._intro = ''
        else:        self._comments.pop(idx-1, None)
        self._comment_box.clear()
        self._populate_moves_panel(); self._idx = idx; self._update()
        self._do_save_pgn(); self._set_status('Comentário removido.')

    def _apagar_remanescentes(self):
        self._push_undo()
        if self._var_active:
            cut = self._var_idx; vi = self._var_vi
            orig_idx = self._var_origin
            vlist = self._variants.get(orig_idx)
            if vlist is None or vi >= len(vlist): return
            if cut >= len(vlist[vi]): return
            vs = vlist[vi]; vlist[vi] = type(vs)(list(vs)[:cut])
            self._var_moves = list(vlist[vi])
            self._var_positions = self._var_positions[:cut+1]
            self._populate_moves_panel()
            QTimer.singleShot(0, lambda c=cut: self._go(c))
        else:
            cut = self._idx
            if cut >= len(self._moves): return
            self._moves     = self._moves[:cut]
            self._positions = self._positions[:cut+1]
            self._comments  = {k:v for k,v in self._comments.items()  if k < cut}
            self._variants  = {k:v for k,v in self._variants.items()  if k < cut}
            self._var_comments = {k:v for k,v in self._var_comments.items() if k[0] < cut}
            self._analysis_errors = {k:v for k,v in self._analysis_errors.items() if k <= cut}
            self._populate_moves_panel(); self._highlight_move(self._idx); self._update()

    def _apagar_variante_selecionada(self):
        self._push_undo()
        key = self._last_var_key
        if key is None:
            QMessageBox.information(self,'Apagar variante','Clique em uma variante antes de apagar.'); return
        idx, vi = key
        vlist = self._variants.get(idx,[])
        if vi < len(vlist):
            del vlist[vi]
            if not vlist: del self._variants[idx]
            self._last_var_key = None
            to_del = [k for k in self._var_comments if k[0]==idx and k[1]==vi]
            for k in to_del: del self._var_comments[k]
            self._editing_var_cmt = None
            self._populate_moves_panel(); self._highlight_move(self._idx)

    def _apagar_todos_comentarios(self):
        self._push_undo()
        r = QMessageBox.question(self,'Apagar tudo',
            'Apagar TODOS os comentários, variantes e anotações?\nEsta ação não pode ser desfeita.')
        if r != QMessageBox.StandardButton.Yes: return
        self._intro=''; self._comments={}; self._variants={}; self._var_comments={}
        self._analysis_errors={}; self._analysis_scores={}
        self._editing_var_cmt=None; self._last_var_key=None
        self._comment_box.clear(); self._cmt_lbl.setText('')
        self._populate_moves_panel(); self._highlight_move(self._idx)

    def _save_comment_to_pgn(self):
        self._presave_comment(); self._populate_moves_panel()
        self._do_save_pgn(); self._set_status('Partida salva no banco de dados.')
        self._marcar_salvo()

    # ── Partida anterior / próxima e aviso de alteração (05/11/2026) ─────────
    def _marcar_salvo(self):
        """Guarda o PGN como está agora: é a referência para saber se a partida foi alterada."""
        try:
            self._pgn_base = self._build_edited_pgn()
        except Exception:
            self._pgn_base = None

    def _foi_alterada(self):
        if getattr(self, '_pgn_base', None) is None:
            return False
        self._presave_comment()
        return self._build_edited_pgn() != self._pgn_base

    def _confirma_salvar(self):
        """True = pode seguir (salvou ou descartou); False = o usuário cancelou."""
        if not self._foi_alterada():
            return True
        r = QMessageBox.question(self, 'Partida alterada', 'A partida foi alterada. Deseja salvar?',
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No |
                                 QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Yes)
        if r == QMessageBox.StandardButton.Cancel:
            return False
        if r == QMessageBox.StandardButton.Yes:
            self._save_comment_to_pgn()
        return True

    def _trocar_partida(self, passo):
        app = self._app
        lista = list(getattr(app, '_filtered', []) or [])
        if not hasattr(app, '_abrir_no_editor') or getattr(self, '_game_idx', None) not in lista:
            self._set_status('Abra a partida pela lista do banco para navegar.', error=True)
            return
        pos = lista.index(self._game_idx) + passo
        if not 0 <= pos < len(lista):
            self._set_status('Esta é a {} partida da lista.'.format('primeira' if passo < 0 else 'última'))
            return
        if not self._confirma_salvar():
            return
        app._abrir_no_editor(lista[pos], perguntar=False)

    def closeEvent(self, event):
        if not self._confirma_salvar():
            event.ignore()
            return
        self._sf_stop(); self._sf_fechar_motor()
        super().closeEvent(event)

    def _copy_edited_pgn(self):
        QGuiApplication.clipboard().setText(self._build_edited_pgn())
        self._set_status('PGN copiado!')

    def _copy_fen(self):
        if self._var_active:
            board = dict(self._var_positions[self._var_idx])
            side  = 'w' if (self._var_origin+self._var_idx)%2==0 else 'b'
            move_n = max(1, self._var_idx//2+1)
        else:
            board = dict(self._positions[self._idx])
            side  = 'w' if self._idx%2==0 else 'b'
            move_n = max(1, self._idx//2+1)
        rows=[]
        for r in range(8):
            empty=0; row_str=''
            for c in range(8):
                p2=board.get((c,r))
                if p2:
                    if empty: row_str+=str(empty); empty=0
                    row_str+=p2
                else: empty+=1
            if empty: row_str+=str(empty)
            rows.append(row_str)
        fen='{} {} - - 0 {}'.format('/'.join(rows),side,move_n)
        QGuiApplication.clipboard().setText(fen)
        self._set_status('FEN copiado!')

    def _set_status(self, msg, error=False):
        color = '#B91C1C' if error else ACCENT
        self._edit_status_lbl.setText(msg)
        self._edit_status_lbl.setStyleSheet('color:{};font:10pt Atkinson Hyperlegible'.format(color))
        QTimer.singleShot(4000, lambda: self._edit_status_lbl.setText(''))

    def _update_header_display(self):
        h = self._headers
        w = h.get('White', '?'); b = h.get('Black', '?'); r = h.get('Result', '*')
        self._hdr_lbl.setText('  {} x {}  ({})'.format(w, b, r))
        ev = h.get('Event', ''); dt = h.get('Date', '')
        self._info_lbl.setText('{}   {}'.format(ev, dt).strip())

    def _nova_partida_board(self):
        if self._app and hasattr(self._app, '_games'):
            template = ('[Event "?"]\n[Site "?"]\n[Date "????.??.??"]\n'
                        '[Round "?"]\n[White "?"]\n[Black "?"]\n'
                        '[Result "*"]\n[ECO "?"]\n\n*\n')
            self._app._games.append(template)
            self._app._modified = True
            novo_idx = len(self._app._games) - 1
            self._game_idx = novo_idx
            self._on_save_callback = lambda pgn_novo, i=novo_idx: self._app._on_save_from_editor(pgn_novo, i)
        self._moves = []
        self._positions = build_positions([], INIT_FEN)
        self._headers = {'Event': '?', 'Site': '?', 'Date': '????.??.??',
                         'Round': '?', 'White': '?', 'Black': '?', 'Result': '*', 'ECO': '?'}
        self._idx = 0
        self._var_active = False
        self._var_moves = []; self._var_positions = []
        self._var_idx = 0; self._var_origin = 0; self._var_vi = 0; self._var_side_base = 0
        self._sub_var_data = {}; self._editing_var_cmt = None; self._last_var_key = None
        self._undo_stack = []; self._redo_stack = []
        self._analysis_errors = {}; self._analysis_scores = {}
        self.load_comments('', {}, {}, {})
        self._go(0)
        self._update_header_display()
        self.setWindowTitle('Nova Partida')
        self._set_status('Nova partida criada. Cole um PGN com Ctrl+V.')

    def _colar_pgn(self, text):
        try:
            h, moves, result, intro, comments, variants, var_comments = parse_pgn_completo(text)
        except Exception:
            self._set_status('PGN inválido — não foi possível colar.', error=True)
            return
        self._moves = moves
        self._positions = build_positions(moves, h.get('FEN') or INIT_FEN)
        self._headers = h
        self._idx = 0
        self._var_active = False
        self._var_moves = []; self._var_positions = []
        self._var_idx = 0; self._var_origin = 0; self._var_vi = 0; self._var_side_base = 0
        self._sub_var_data = {}; self._editing_var_cmt = None; self._last_var_key = None
        self._undo_stack = []; self._redo_stack = []
        self._analysis_errors = {}; self._analysis_scores = {}
        self.load_comments(intro, comments, variants, var_comments)
        self._go(0)
        self._update_header_display()
        w = h.get('White', '?'); b = h.get('Black', '?')
        self.setWindowTitle('Editor — {} vs {}'.format(w, b))
        self._set_status('PGN colado: {} vs {} ({} lances).'.format(w, b, len(moves)))

    def keyPressEvent(self, event):
        if (event.modifiers() == Qt.KeyboardModifier.ControlModifier and
                event.key() == Qt.Key.Key_V and
                not self._comment_box.hasFocus()):
            text = QApplication.clipboard().text().strip()
            if text:
                self._colar_pgn(text)
                return
        super().keyPressEvent(event)

    def _on_sf_status(self, text, color):
        self._sf_status_lbl.setText(text)
        self._sf_status_lbl.setStyleSheet('color:{};font:10pt Atkinson Hyperlegible'.format(color))

    def _do_save_pgn(self):
        pgn = self._build_edited_pgn()
        if self._on_save_callback: self._on_save_callback(pgn); return
        app = self._app
        if hasattr(app,'_on_save_from_editor') and hasattr(self,'_game_idx'):
            app._on_save_from_editor(pgn, self._game_idx)

    def _build_edited_pgn(self):
        headers=self._headers; moves=self._moves; comments=self._comments
        variants=self._variants; intro=self._intro; vcomms=self._var_comments
        lines=[]
        for k,v in headers.items(): lines.append('[{} "{}"]'.format(k,v))
        lines.append('')
        if intro: lines.append(_wrap('{'+intro+'}'))
        total_hm=len(moves); parts=[]; move_num=1; white=True
        for idx,san in enumerate(moves):
            if white: parts.append('{}.'.format(move_num))
            parts.append(san)
            if idx in comments:
                parts.append('{'+comments[idx]+'}')
                if white and idx+1<total_hm: parts.append('{}...'.format(move_num))
            if idx in variants:
                for vi,var_sans in enumerate(variants[idx]):
                    if not var_sans: continue
                    var_parts=[]; var_mn=move_num; var_white=white; first=True
                    vc_intro=vcomms.get((idx,vi,-1),'')
                    if vc_intro:
                        var_parts.append(vc_intro if vc_intro.startswith('(') else '{'+vc_intro+'}')
                    for mi,vsan in enumerate(var_sans):
                        if var_white or first:
                            dots='..' if not var_white else '.'
                            var_parts.append('{}{}'.format(var_mn,'.' if var_white else '...')); first=False
                        var_parts.append(vsan)
                        vc=vcomms.get((idx,vi,mi),'')
                        if vc:
                            var_parts.append(vc if vc.startswith('(') else '{'+vc+'}')
                            if var_white and mi+1<len(var_sans): var_parts.append('{}...'.format(var_mn))
                        if not var_white: var_mn+=1
                        var_white=not var_white
                    parts.append('('+' '.join(var_parts)+')')
                if white and idx+1<total_hm and idx not in comments:
                    parts.append('{}...'.format(move_num))
            if not white: move_num+=1
            white=not white
        result=headers.get('Result','*'); parts.append(result)
        lines.append(_reflow(' '.join(parts)))
        return '\n'.join(lines)

    # ── NAG Picker ────────────────────────────────────────────────────────────
    def _open_nag_picker(self):
        idx=self._idx
        if idx==0: self._set_status('Selecione um lance primeiro.', error=True); return
        dlg=QDialog(self); dlg.setWindowTitle('Selecionar NAG')
        dlg.setModal(True)
        vl=QVBoxLayout(dlg)
        mn=(idx+1)//2; dots='.' if idx%2==1 else '...'
        lbl=QLabel('NAG para lance {}{}  —  clique para inserir'.format(mn,dots))
        lbl.setStyleSheet('font:bold 11pt Atkinson Hyperlegible;background:#4a3a00;color:#E37400;padding:6px 8px;')
        vl.addWidget(lbl)
        grid=QWidget(); gl=QGridLayout(grid); gl.setSpacing(4)
        for i,(code,sym,desc) in enumerate(self.NAG_TABLE):
            r=i//4; c=i%4
            nag_str='$'+str(code)
            btn=QPushButton('{}\n{}'.format(sym,desc))
            btn.setStyleSheet('QPushButton{background:#FFFDE7;color:#3a2a00;border:2px raised #ccc;'
                              'font:11pt "Segoe UI Symbol";padding:4px;}'
                              'QPushButton:hover{background:#FFD700;}')
            btn.setFixedSize(165,46)
            btn.clicked.connect(lambda _,s=sym,n=nag_str,d=dlg: (self._insert_nag(s,n),d.accept()))
            gl.addWidget(btn,r,c)
        vl.addWidget(grid)
        cancel=QPushButton('Cancelar'); cancel.clicked.connect(dlg.reject)
        vl.addWidget(cancel)
        dlg.exec()

    def _insert_nag(self, symbol, nag_pgn):
        self._push_undo()
        idx=self._idx
        if idx==0: return
        current=self._get_typed_comment()
        self._comment_box.setPlainText((symbol+' '+current).strip())
        existing=self._comments.get(idx-1,'')
        existing_clean=re.sub(r'\$\d+\s*','',existing).strip()
        self._comments[idx-1]=(nag_pgn+' '+existing_clean).strip()
        self._populate_moves_panel(); self._idx=idx; self._highlight_move(idx)
        self._set_status('NAG {} ({}) inserido.'.format(symbol,nag_pgn))

    def _insert_diagram(self):
        self._push_undo()
        idx=self._idx
        if idx==0: self._set_status('Selecione um lance primeiro.',error=True); return
        existing=self._comments.get(idx-1,'')
        if '[D]' in existing: self._set_status('Diagrama já marcado.',error=True); return
        self._comments[idx-1]=(existing+' [D]').strip()
        self._populate_moves_panel(); self._idx=idx; self._highlight_move(idx)
        self._set_status('Diagrama marcado no lance {}.'.format(idx))

    # ── Export PDF ────────────────────────────────────────────────────────────
    def _export_pdf(self):
        import sys
        try:
            import reportlab
        except ImportError:
            r = QMessageBox.question(self,'Dependência necessária',
                "A biblioteca 'reportlab' não está instalada.\nDeseja instalar agora?")
            if r != QMessageBox.StandardButton.Yes: return
            import subprocess
            self._set_status('Instalando reportlab...')
            QApplication.processEvents()
            try:
                subprocess.check_call([sys.executable,'-m','pip','install','reportlab'],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self._set_status('reportlab instalado!')
            except Exception as e:
                QMessageBox.critical(self,'Erro na instalação',
                    'Não foi possível instalar.\n\npip install reportlab\n\nErro: {}'.format(e)); return

        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QCheckBox, QDialogButtonBox
        dlg = QDialog(self)
        dlg.setWindowTitle('Opções de exportação PDF')
        lay = QVBoxLayout(dlg)
        cb_auto = QCheckBox('Diagramas automáticos (a cada ~20 lances)')
        cb_auto.setChecked(True)
        lay.addWidget(cb_auto)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        lay.addWidget(btns)
        if dlg.exec() != QDialog.DialogCode.Accepted: return
        auto_diag = cb_auto.isChecked()

        path, _ = QFileDialog.getSaveFileName(self,'Salvar PDF','',
                                              'PDF (*.pdf);;Todos (*.*)')
        if not path: return
        self._set_status('Gerando PDF...')
        QApplication.processEvents()
        try:
            self._generate_pdf(path, auto_diag=auto_diag)
            self._set_status('PDF exportado com sucesso!')
            QMessageBox.information(self,'PDF Exportado','Arquivo salvo em:\n{}'.format(path))
        except Exception as e:
            QMessageBox.critical(self,'Erro ao exportar PDF', str(e))

    def _generate_pdf(self, path, auto_diag=True):
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import cm
        from reportlab.lib import colors
        from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame,
                                        Paragraph, Spacer, KeepTogether, HRFlowable,
                                        NextPageTemplate, PageBreak)
        from reportlab.platypus.flowables import Flowable
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER, TA_LEFT
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        import os, sys, html, io as _io

        # ── Fontes ──────────────────────────────────────────────────────────────
        font_dir = '/usr/share/fonts/truetype/dejavu'
        try:
            pdfmetrics.registerFont(TTFont('DvSr',  os.path.join(font_dir,'DejaVuSerif.ttf')))
            pdfmetrics.registerFont(TTFont('DvSrB', os.path.join(font_dir,'DejaVuSerif-Bold.ttf')))
            pdfmetrics.registerFont(TTFont('DvSrI', os.path.join(font_dir,'DejaVuSerif-Italic.ttf')))
            F_BODY='DvSr'; F_BOLD='DvSrB'; F_ITAL='DvSrI'
        except Exception:
            F_BODY='Times-Roman'; F_BOLD='Times-Bold'; F_ITAL='Times-Italic'

        script_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        alpha_path = next((p for p in [os.path.join(script_dir,'Alpha.ttf'),
                          os.path.join(script_dir,'alpha.ttf')] if os.path.isfile(p)), None)
        try:
            pdfmetrics.registerFont(TTFont('ChessAlpha', alpha_path)); has_alpha=True
        except Exception: has_alpha=False

        sym_candidates = [r'C:\Windows\Fonts\seguisym.ttf', os.path.join(script_dir,'seguisym.ttf')]
        sym_path = next((p for p in sym_candidates if os.path.isfile(p)), None)
        try:
            pdfmetrics.registerFont(TTFont('ChessSym', sym_path)); PIECE_FONT='ChessSym'
        except Exception: PIECE_FONT=None

        ALPHA = {None:(None,0xF02B),'K':(0xF06B,0xF04B),'Q':(0xF071,0xF051),
                 'R':(0xF072,0xF052),'B':(0xF062,0xF042),'N':(0xF068,0xF048),'P':(0xF070,0xF050),
                 'k':(0xF06C,0xF04C),'q':(0xF077,0xF057),'r':(0xF074,0xF054),
                 'b':(0xF06E,0xF04E),'n':(0xF06A,0xF04A),'p':(0xF06F,0xF04F)}

        PAGE_W,PAGE_H=A4; M_SIDE=1.8*cm; M_TOP=1.8*cm; M_BOT=1.8*cm
        GAP=0.6*cm; COL_W=(PAGE_W-2*M_SIDE-GAP)/2; SQ=26

        # ── Extrai Autor / Título do nome do arquivo ─────────────────────────────
        src = getattr(self, '_source_filepath', None) or path
        basename = os.path.splitext(os.path.basename(src))[0]
        if ' - ' in basename:
            book_author, book_title = basename.split(' - ', 1)
        else:
            book_author = ''; book_title = basename

        # ── Extrai e remove [%evp ...] do intro ──────────────────────────────────
        def _extract_evp(text):
            m = re.search(r'\[%evp\s+([^\]]+)\]', text)
            if not m: return None, text
            try:
                vals = [int(x.strip()) for x in m.group(1).split(',') if x.strip()]
            except Exception: return None, text
            clean = (text[:m.start()] + text[m.end():]).strip()
            return vals, clean

        def _extract_clk(text):
            def _fmt(match):
                raw = match.group(1)
                parts = raw.split(':')
                try:
                    if len(parts)==3:
                        h,mn,s = int(parts[0]),int(parts[1]),int(parts[2])
                        if h: return ' [{}h {}m]'.format(h,mn)
                        return ' [{}m {}s]'.format(mn,s)
                    return ''
                except Exception: return ''
            return re.sub(r'\[%clk\s+([^\]]+)\]', _fmt, text)

        def _strip_hidden_tags(text):
            return re.sub(r'\[%(?!evp)[a-zA-Z]+\s[^\]]*\]', '', text).strip()

        # ── Gráfico [%evp] via matplotlib ────────────────────────────────────────
        def _make_evp_image(vals, w_cm=14, h_cm=5):
            try:
                import matplotlib
                matplotlib.use('Agg')
                import matplotlib.pyplot as plt
                import matplotlib.patches as mpatches
                fig, ax = plt.subplots(figsize=(w_cm/2.54, h_cm/2.54))
                x = list(range(len(vals)))
                y = [max(-10, min(10, v/100)) for v in vals]
                ax.plot(x, y, color='#1A73E8', linewidth=1.4, zorder=3)
                ax.axhline(0, color='#333333', linewidth=0.6, linestyle='--', zorder=2)
                ax.fill_between(x, y, 0,
                    where=[v >= 0 for v in y], alpha=0.18,
                    color='#AAAAAA', zorder=1)
                ax.fill_between(x, y, 0,
                    where=[v < 0 for v in y], alpha=0.18,
                    color='#333333', zorder=1)
                ax.set_xlabel('Lance', fontsize=7, color='#444444')
                ax.set_ylabel('Vantagem (peões)', fontsize=7, color='#444444')
                ax.tick_params(labelsize=6, colors='#444444')
                ax.set_ylim(-5.5, 5.5)
                ax.spines['top'].set_visible(False)
                ax.spines['right'].set_visible(False)
                ax.grid(axis='y', color='#DDDDDD', linewidth=0.4, zorder=0)
                fig.patch.set_alpha(0)
                ax.set_facecolor('#FAFAFA')
                plt.tight_layout(pad=0.4)
                buf = _io.BytesIO()
                fig.savefig(buf, format='png', dpi=150, bbox_inches='tight',
                            transparent=False)
                plt.close(fig)
                buf.seek(0)
                return buf
            except Exception:
                return None

        # ── Estilos ──────────────────────────────────────────────────────────────
        def S(name,**kw):
            base=dict(fontName=F_BODY,fontSize=11.5,leading=15.5,alignment=TA_JUSTIFY,
                      spaceAfter=0,spaceBefore=0)
            base.update(kw); return ParagraphStyle(name,**base)

        sEvent=S('Ev',fontName=F_BODY,fontSize=10,leading=13,alignment=TA_CENTER,
                 textColor=colors.HexColor('#555555'))
        sOpening=S('Op',fontName=F_ITAL,fontSize=10,leading=13,alignment=TA_CENTER,
                   textColor=colors.HexColor('#555555'))
        sWhite=S('Wh',fontName=F_BOLD,fontSize=14,leading=17,alignment=TA_CENTER,spaceAfter=1)
        sBlack=S('Bl',fontName=F_BOLD,fontSize=14,leading=17,alignment=TA_CENTER,spaceAfter=3)
        sIntro=S('In',fontName=F_ITAL,fontSize=11,leading=15,
                 textColor=colors.HexColor('#222244'),spaceAfter=5)
        sMoves=S('Mo',fontName=F_BOLD,fontSize=12,leading=16,
                 alignment=TA_LEFT,spaceAfter=1,spaceBefore=2)
        sComment=S('Co',fontName=F_ITAL,fontSize=11,leading=15,
                   textColor=colors.HexColor('#0D47A1'),
                   leftIndent=3,rightIndent=3,spaceAfter=2,spaceBefore=1)
        sVariant=S('Va',fontName=F_ITAL,fontSize=12,leading=16,
                   textColor=colors.HexColor('#1B5E20'),leftIndent=10,spaceAfter=1)
        sCaption=S('Ca',fontName=F_ITAL,fontSize=9.5,leading=12,
                   alignment=TA_CENTER,textColor=colors.HexColor('#444444'),spaceAfter=3)
        sResult=S('Re',fontName=F_BOLD,fontSize=13,leading=17,
                  alignment=TA_CENTER,spaceBefore=6)

        # ── Diagrama de tabuleiro ─────────────────────────────────────────────────
        class AlphaDiagram(Flowable):
            def __init__(self,board,sq=SQ,alpha_map=None,font_name='ChessAlpha'):
                super().__init__(); self.board=board; self.sq=sq
                self.alpha_map=alpha_map; self.font_name=font_name
                self.width=sq*8+16; self.height=sq*8+16
            def draw(self):
                c=self.canv; sq=self.sq; ox=12; oy=7
                c.setStrokeColor(colors.black); c.setLineWidth(1.5)
                c.rect(ox-1,oy-1,sq*8+2,sq*8+2)
                for r in range(8):
                    for col in range(8):
                        dark=(r+col)%2==1; piece=self.board.get((col,r))
                        x=ox+col*sq; y=oy+(7-r)*sq
                        cp_pair=self.alpha_map.get(piece,self.alpha_map[None])
                        cp=cp_pair[1] if dark else cp_pair[0]
                        if cp is None:
                            c.setFillColor(colors.white); c.setStrokeColor(colors.black)
                            c.setLineWidth(0.25); c.rect(x,y,sq,sq,fill=1,stroke=1)
                        else:
                            c.setFont(self.font_name,sq); c.setFillColor(colors.black)
                            c.drawString(x,y+sq*0.05,chr(cp))
                            c.setStrokeColor(colors.black); c.setLineWidth(0.25)
                            c.setFillColor(colors.transparent); c.rect(x,y,sq,sq,fill=0,stroke=1)
                c.setFont('Helvetica',5.5); c.setFillColor(colors.black)
                for i in range(8):
                    c.drawCentredString(ox+i*sq+sq/2,oy-6,chr(ord('a')+i))
                    c.drawRightString(ox-3,oy+(7-i)*sq+sq/2-2,str(i+1))

        class HatchDiagram(Flowable):
            PIECE_UNI={'K':'♔','Q':'♕','R':'♖','B':'♗','N':'♘','P':'♙',
                       'k':'♚','q':'♛','r':'♜','b':'♝','n':'♞','p':'♟'}
            def __init__(self,board,sq=20,piece_font=None):
                super().__init__(); self.board=board; self.sq=sq
                self.piece_font=piece_font; self.width=sq*8+14; self.height=sq*8+14
            def draw(self):
                c=self.canv; sq=self.sq; ox=8; oy=6
                c.setStrokeColor(colors.black); c.setLineWidth(1.5)
                c.rect(ox-1,oy-1,sq*8+2,sq*8+2)
                for r in range(8):
                    for col in range(8):
                        x=ox+col*sq; y=oy+(7-r)*sq; dark=(r+col)%2==1
                        c.setFillColor(colors.HexColor('#B58863') if dark else colors.HexColor('#F0D9B5'))
                        c.setStrokeColor(colors.HexColor('#888888')); c.setLineWidth(0.2)
                        c.rect(x,y,sq,sq,fill=1,stroke=1)
                        piece=self.board.get((col,r))
                        if not piece: continue
                        sym2=self.PIECE_UNI.get(piece.lower(),piece); is_wp=piece.isupper()
                        cx2=x+sq/2; cy2=y+sq*0.1
                        if self.piece_font:
                            fs=sq*0.72; c.setFont(self.piece_font,fs)
                            oc=colors.HexColor('#111111') if is_wp else colors.HexColor('#CCCCCC')
                            fc=colors.white if is_wp else colors.HexColor('#111111')
                            c.setFillColor(oc)
                            for dx,dy in ((1.2,1.2),(1.2,-1.2),(-1.2,1.2),(-1.2,-1.2),
                                          (1.2,0),(-1.2,0),(0,1.2),(0,-1.2)):
                                c.drawCentredString(cx2+dx,cy2+dy,sym2)
                            c.setFillColor(fc); c.drawCentredString(cx2,cy2,sym2)
                        else:
                            letter=piece.upper(); fs2=sq*0.5; c.setFont('Helvetica-Bold',fs2)
                            c.setFillColor(colors.black); c.drawCentredString(cx2+0.5,cy2-0.5,letter)
                            c.setFillColor(colors.white if is_wp else colors.HexColor('#222222'))
                            c.drawCentredString(cx2,cy2,letter)
                c.setFont('Helvetica',5.5); c.setFillColor(colors.black)
                for i in range(8):
                    c.drawCentredString(ox+i*sq+sq/2,oy-6,chr(ord('a')+i))
                    c.drawRightString(ox-3,oy+(7-i)*sq+sq/2-2,str(i+1))

        def make_diagram(board):
            if has_alpha: return AlphaDiagram(board,sq=SQ,alpha_map=ALPHA,font_name='ChessAlpha')
            return HatchDiagram(board,sq=20,piece_font=PIECE_FONT)

        # ── Capa ─────────────────────────────────────────────────────────────────
        class CoverPage(Flowable):
            def __init__(self, title, author, f_bold, f_body, pw, ph):
                super().__init__()
                self.title=title; self.author=author
                self.f_bold=f_bold; self.f_body=f_body
                self.width=pw; self.height=ph

            def draw(self):
                c=self.canv; w=self.width; h=self.height
                mg=1.0*cm

                # Fundo levemente acinzentado
                c.setFillColor(colors.HexColor('#FAFAFA'))
                c.rect(0,0,w,h,fill=1,stroke=0)

                # Borda externa
                c.setStrokeColor(colors.HexColor('#2C3E50'))
                c.setLineWidth(2.0)
                c.rect(mg,mg,w-2*mg,h-2*mg,fill=0,stroke=1)

                # Borda interna pontilhada
                c.setLineWidth(0.5)
                c.setDash(4,3)
                c.rect(mg+7,mg+7,w-2*mg-14,h-2*mg-14,fill=0,stroke=1)
                c.setDash()

                # Cantos decorativos (pequenos quadrados)
                csz=6
                for cx_,cy_ in [(mg,mg),(w-mg,mg),(mg,h-mg),(w-mg,h-mg)]:
                    c.setFillColor(colors.HexColor('#2C3E50'))
                    c.rect(cx_-csz/2,cy_-csz/2,csz,csz,fill=1,stroke=0)

                # ── Logo FZA (vetorial minimalista) ──────────────────────────────
                # Tabuleiro 3×3 estilizado no centro superior
                lx=w/2; ly=h*0.62; bsz=12; gap=1.5; n=3
                total=(bsz+gap)*n-gap
                ox_b=lx-total/2; oy_b=ly-total/2
                for row in range(n):
                    for col in range(n):
                        dark=(row+col)%2==1
                        c.setFillColor(colors.HexColor('#2C3E50') if dark
                                       else colors.HexColor('#AABBCC'))
                        c.setStrokeColor(colors.HexColor('#2C3E50'))
                        c.setLineWidth(0.3)
                        rx=ox_b+col*(bsz+gap); ry=oy_b+row*(bsz+gap)
                        c.rect(rx,ry,bsz,bsz,fill=1,stroke=1)

                # Texto "FZA" abaixo do tabuleiro mini
                c.setFont('Helvetica-Bold', 22)
                c.setFillColor(colors.HexColor('#2C3E50'))
                c.drawCentredString(lx, ly-total/2-26, 'FZA')
                # Subtítulo do logo
                c.setFont('Helvetica', 8)
                c.setFillColor(colors.HexColor('#7F8C8D'))
                c.drawCentredString(lx, ly-total/2-37, 'Chess Database')

                # Linha separadora sob o logo
                sep_y=ly-total/2-48
                c.setStrokeColor(colors.HexColor('#AABBCC'))
                c.setLineWidth(0.8)
                c.line(w*0.25, sep_y, w*0.75, sep_y)

                # ── Título do livro ──────────────────────────────────────────────
                title_y=h*0.38
                if self.title:
                    # Quebra longa em duas linhas se necessário
                    words=self.title.split()
                    lines_t=['']; max_w=w-4*mg
                    for wd in words:
                        test=lines_t[-1]+(' ' if lines_t[-1] else '')+wd
                        c.setFont(self.f_bold,26)
                        if c.stringWidth(test,'Helvetica-Bold',26)<max_w:
                            lines_t[-1]=test
                        else:
                            lines_t.append(wd)
                    ln_h=32
                    ty_start=title_y+(len(lines_t)-1)*ln_h/2
                    c.setFont('Helvetica-Bold',26)
                    c.setFillColor(colors.HexColor('#1A2530'))
                    for li,lt in enumerate(lines_t):
                        c.drawCentredString(lx, ty_start-li*ln_h, lt)

                # ── Autor canto inferior direito ─────────────────────────────────
                if self.author:
                    c.setFont('Helvetica', 12)
                    c.setFillColor(colors.HexColor('#555555'))
                    c.drawRightString(w-mg-0.6*cm, mg+0.9*cm, self.author)

        # ── Helpers de comentário ─────────────────────────────────────────────────
        def process_comment(txt):
            txt=_extract_clk(txt)
            txt=re.sub(r'\[%evp\s+[^\]]+\]','',txt)
            txt=_strip_hidden_tags(txt)
            txt=txt.replace('[D]','').replace('[#]','').replace('%#%','').strip()
            return _nags_to_html(txt, html.escape, PIECE_FONT)

        _FIG={'K':'♔','Q':'♕','R':'♖','B':'♗','N':'♘'}
        def san_to_fig(san):
            if not san or not PIECE_FONT or san[0] not in _FIG: return san
            return '<font name="{}">{}</font>{}'.format(PIECE_FONT,_FIG[san[0]],san[1:])

        def fig_raw_pgn(text):
            """Aplica san_to_fig a cada lance em texto PGN cru, escapando o resto."""
            out = []
            for tok in text.split():
                m = re.match(r'^(\d+\.+)(.*)', tok)
                if m:
                    out.append(html.escape(m.group(1)) + (san_to_fig(m.group(2)) if m.group(2) else ''))
                elif tok and tok[0] in 'KQRBNabcdefgh':
                    out.append(san_to_fig(tok))
                else:
                    out.append(_nags_to_html(tok, html.escape, PIECE_FONT))
            return ' '.join(out)

        def format_vcmt(text):
            if not text: return ''
            result=[]; i=0; n=len(text)
            while i<n:
                ch=text[i]
                if ch=='(':
                    depth=1; j=i+1
                    while j<n and depth>0:
                        if text[j]=='(': depth+=1
                        elif text[j]==')': depth-=1
                        j+=1
                    sv=text[i+1:j-1].strip().replace('{','').replace('}','')
                    if sv: result.append('<font color="#B71C1C">{}</font>'.format(fig_raw_pgn(sv)))
                    i=j if j>i else i+1
                elif ch in '{}': i+=1
                elif ch==')': i+=1
                else:
                    j=i
                    while j<n and text[j] not in '(){}': j+=1
                    plain=text[i:j].strip()
                    if plain: result.append(_nags_to_html(plain, html.escape, PIECE_FONT))
                    i=j if j>i else i+1
            return ' '.join(r for r in result if r)

        # ── Dados da partida ──────────────────────────────────────────────────────
        headers=self._headers; moves=self._moves; comments=self._comments
        variants=self._variants; var_comments=self._var_comments; intro=self._intro
        white=headers.get('White','?'); black=headers.get('Black','?')
        event=headers.get('Event','')
        result=headers.get('Result','*')
        opening=headers.get('Opening','') or headers.get('ECO','')
        fen_hdr=headers.get('FEN','').strip()
        is_custom_start=bool(fen_hdr and fen_hdr!=INIT_FEN)
        auto_diag_at=set()
        if auto_diag and len(moves)>=20:
            n_auto=len(moves)//20
            for seg in range(n_auto):
                s0=seg*20; s1=min(s0+20,len(moves))
                best_i=s0+15; best_l=-1
                for mi2 in range(s0,s1):
                    cl=len(comments.get(mi2,''))
                    if cl>best_l: best_l=cl; best_i=mi2
                best_i=max(best_i,s0+10); auto_diag_at.add(best_i)

        # Extrai [%evp] do intro
        evp_vals, intro_clean = _extract_evp(intro)

        # ── Monta story ──────────────────────────────────────────────────────────
        story=[]

        # Capa (somente se há título identificável ou autor)
        if book_title or book_author:
            story.append(NextPageTemplate('twocol'))
            story.append(CoverPage(book_title, book_author, F_BOLD, F_BODY, PAGE_W, PAGE_H))
            story.append(PageBreak())

        # Cabeçalho da partida
        if event:   story.append(Paragraph(html.escape(event),sEvent))
        if opening: story.append(Paragraph(html.escape(opening),sOpening))
        story.append(Spacer(1,4))
        story.append(Paragraph(html.escape(white),sWhite))
        story.append(Paragraph(html.escape(black),sBlack))
        story.append(HRFlowable(width='95%',thickness=1,color=colors.black,spaceAfter=3))
        story.append(Spacer(1,3))

        # Gráfico de avaliação [%evp]
        if evp_vals:
            evp_buf = _make_evp_image(evp_vals)
            if evp_buf:
                from reportlab.platypus import Image as RLImage
                img=RLImage(evp_buf, width=14*cm, height=5*cm)
                sChartCap=S('ChCap',fontName=F_ITAL,fontSize=8.5,leading=11,
                            alignment=TA_CENTER,textColor=colors.HexColor('#555555'),spaceAfter=6)
                story.append(KeepTogether([Spacer(1,4), img, Spacer(1,2),
                    Paragraph('Gráfico de avaliação da partida', sChartCap)]))

        # Texto de introdução (limpo)
        if intro_clean:
            story.append(Paragraph(process_comment(intro_clean), sIntro))
        story.append(Spacer(1,5))

        # Posição inicial customizada
        if is_custom_start:
            try:
                sb,_,_,_=fen_to_board(fen_hdr); diag=make_diagram(sb)
                story.append(KeepTogether([Spacer(1,1),diag,Spacer(1,3),
                    Paragraph('Posição inicial',sCaption),Spacer(1,6)]))
            except Exception: pass

        # Lances
        move_num=1; move_toks=[]
        def flush_moves():
            if move_toks:
                story.append(Paragraph(' '.join(move_toks),sMoves)); move_toks.clear()

        for idx,san in enumerate(moves):
            is_wh=(idx%2==0); cmt=comments.get(idx,'')
            has_diag=('[D]' in cmt or '[#]' in cmt or '%#%' in cmt) or idx in auto_diag_at
            cmt_clean=process_comment(cmt); san_f=san_to_fig(san)
            move_toks.append('{}.{}'.format(move_num,san_f) if is_wh else san_f)
            _var_paragraphs=[]
            if idx in variants:
                for vi,vsans in enumerate(variants[idx]):
                    if not vsans: continue
                    vp=[]; vm=move_num; vw=is_wh; vf=True
                    vc_intro=var_comments.get((idx,vi,-1),'')
                    if vc_intro: vp.append(format_vcmt(vc_intro))
                    for mi3,vs in enumerate(vsans):
                        vs_f=san_to_fig(vs)
                        if vw or vf:
                            vp.append('{}{} {}'.format(vm,'.' if vw else '...',vs_f)); vf=False
                        else: vp.append(vs_f)
                        vc=var_comments.get((idx,vi,mi3),'')
                        if vc: vp.append(format_vcmt(vc))
                        if not vw: vm+=1
                        vw=not vw
                    if vp: _var_paragraphs.append(' '.join(vp))
            if has_diag and idx+1<len(self._positions):
                flush_moves(); board_now=self._positions[idx+1]
                mn_str='{}.{}'.format(move_num,san) if is_wh else '{}...{}'.format(move_num,san)
                diag=make_diagram(board_now)
                story.append(Spacer(1,5))
                story.append(KeepTogether([Spacer(1,1),diag,Spacer(1,3),
                    Paragraph('Diagrama após {}'.format(mn_str),sCaption),Spacer(1,6)]))
            if cmt_clean:
                flush_moves(); story.append(Paragraph(cmt_clean,sComment))
                if is_wh: move_toks.append('{}...'.format(move_num))
            if _var_paragraphs:
                flush_moves()
                for vpar in _var_paragraphs: story.append(Paragraph(vpar,sVariant))
                if is_wh: move_toks.append('{}...'.format(move_num))
            if not is_wh: move_num+=1

        flush_moves(); story.append(Spacer(1,6)); story.append(Paragraph(result,sResult))

        # ── Templates de página ───────────────────────────────────────────────────
        def on_cover(canvas, doc):
            pass  # capa desenha tudo via CoverPage.draw()

        def on_page(canvas, doc):
            canvas.saveState(); canvas.setFont('Helvetica',7)
            canvas.setFillColor(colors.HexColor('#888888'))
            canvas.drawCentredString(PAGE_W/2, M_BOT*0.4, str(doc.page))
            canvas.restoreState()

        doc=BaseDocTemplate(path, pagesize=A4,
            leftMargin=M_SIDE, rightMargin=M_SIDE,
            topMargin=M_TOP, bottomMargin=M_BOT,
            title=book_title or '{} vs {}'.format(white,black),
            author=book_author or 'FZA Chess Database')

        def make_cover_pt(doc):
            f=Frame(0,0,PAGE_W,PAGE_H,id='cover',
                    leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)
            return PageTemplate(id='cover',frames=[f],onPage=on_cover)

        def make_twocol_pt(doc):
            col_h=PAGE_H-M_TOP-M_BOT
            fl=Frame(M_SIDE,M_BOT,COL_W,col_h,id='left',
                     leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)
            fr=Frame(M_SIDE+COL_W+GAP,M_BOT,COL_W,col_h,id='right',
                     leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)
            return PageTemplate(id='twocol',frames=[fl,fr],onPage=on_page)

        doc.addPageTemplates([make_cover_pt(doc), make_twocol_pt(doc)])
        doc.build(story)

    # ── Modo criação de variantes ─────────────────────────────────────────────
    def _refresh_board_interactive(self):
        if self._var_active:
            board=self._var_positions[self._var_idx]
            side='w' if (self._var_origin+self._var_idx)%2==0 else 'b'
        else:
            board=self._positions[self._idx]
            side='w' if self._idx%2==0 else 'b'
        self._board_w.set_position(board, interactive=True, side=side)

    def _on_board_move(self, frm, to):
        self._push_undo()
        if self._var_active:
            board=dict(self._var_positions[self._var_idx])
            side='w' if (self._var_origin+self._var_idx)%2==0 else 'b'
            origin=self._var_origin; base_var=self._var_moves[:self._var_idx]
        else:
            board=dict(self._positions[self._idx])
            side='w' if self._idx%2==0 else 'b'
            origin=self._idx; base_var=[]

        san=self._coords_to_san(board, frm, to, side)
        if san is None:
            self._set_status('Lance invalido.', error=True); self._refresh_board_interactive(); return
        try:
            new_board,_,_=apply_san(board,san,side,'KQkq','-')
        except Exception:
            self._set_status('Lance invalido.', error=True); self._refresh_board_interactive(); return

        new_var_moves=base_var+[san]; key=origin
        existing=self._variants.get(key,[])
        matched=-1
        for vi,vsans in enumerate(existing):
            if vsans[:len(new_var_moves)-1]==new_var_moves[:-1]: matched=vi; break
        if matched>=0:
            if len(existing[matched])<len(new_var_moves): existing[matched]=new_var_moves
            self._variants[key]=existing; vi_used=matched
        else:
            existing.append(new_var_moves); self._variants[key]=existing
            vi_used=len(existing)-1

        var_positions=[dict(self._positions[origin])]
        b2=dict(self._positions[origin]); s2='w' if origin%2==0 else 'b'
        cast2='KQkq'; ep2='-'
        for vsan in new_var_moves:
            try:
                b2,cast2,ep2=apply_san(b2,vsan,s2,cast2,ep2)
                var_positions.append(dict(b2)); s2='b' if s2=='w' else 'w'
            except Exception: break

        self._var_active=True; self._var_moves=new_var_moves
        self._var_positions=var_positions; self._var_idx=len(new_var_moves)
        self._var_origin=origin; self._var_vi=vi_used
        self._populate_moves_panel(); self._update_var(); self._refresh_board_interactive()
        self._set_status('Variante: {}'.format(' '.join(new_var_moves)))
        if not self._analysis_running: QTimer.singleShot(100, self._sf_analyze)

    def _coords_to_san(self, board, frm, to, side):
        fc,fr2=frm; tc,tr2=to; piece=board.get(frm)
        if not piece: return None
        p=piece.upper(); dest=_sq(tc,tr2); is_cap=board.get(to) is not None
        if p=='K' and abs(tc-fc)==2: return 'O-O' if tc>fc else 'O-O-O'
        promo=''
        if p=='P' and (tr2==0 or tr2==7): promo='=Q'
        if p=='P':
            if is_cap or (board.get(to) is None and fc!=tc):
                san=chr(ord('a')+fc)+('x' if is_cap else '')+dest+promo
            else: san=dest+promo
        else:
            same=[(c2,r2) for (c2,r2),pc2 in board.items()
                  if pc2==piece and (c2,r2)!=frm
                  and _can_reach(board,piece,c2,r2,tc,tr2,'-','KQkq')]
            cap='x' if is_cap else ''
            if not same: san=p+cap+dest
            elif all(c2!=fc for c2,r2 in same): san=p+chr(ord('a')+fc)+cap+dest
            elif all(r2!=fr2 for c2,r2 in same): san=p+str(8-fr2)+cap+dest
            else: san=p+chr(ord('a')+fc)+str(8-fr2)+cap+dest
        return san

    # ── Undo / Redo ───────────────────────────────────────────────────────────
    def _state_snapshot(self):
        return (
            list(self._moves),
            dict(self._comments),
            {k: [list(v) for v in vlist] for k, vlist in self._variants.items()},
            dict(self._var_comments),
            self._intro,
        )

    def _state_restore(self, snap):
        moves, comments, variants, var_comments, intro = snap
        self._moves = list(moves)
        self._positions = build_positions(self._moves, self._headers.get('FEN') or INIT_FEN)
        self._comments = dict(comments)
        self._variants = {k: [list(v) for v in vlist] for k, vlist in variants.items()}
        self._var_comments = dict(var_comments)
        self._intro = intro

    def _push_undo(self):
        self._undo_stack.append(self._state_snapshot())
        self._redo_stack.clear()
        if len(self._undo_stack) > 30:
            del self._undo_stack[0]

    def _undo(self):
        if not self._undo_stack:
            self._set_status('Nada para desfazer.'); return
        self._redo_stack.append(self._state_snapshot())
        self._state_restore(self._undo_stack.pop())
        self._var_active = False; self._exit_var_btn.setVisible(False)
        self._populate_moves_panel(); self._update()
        self._set_status('Desfeito.')

    def _redo(self):
        if not self._redo_stack:
            self._set_status('Nada para refazer.'); return
        self._undo_stack.append(self._state_snapshot())
        self._state_restore(self._redo_stack.pop())
        self._var_active = False; self._exit_var_btn.setVisible(False)
        self._populate_moves_panel(); self._update()
        self._set_status('Refeito.')

    # ── SF utilitários ────────────────────────────────────────────────────────
    def _sf_config_path(self):
        script_dir=os.path.dirname(os.path.abspath(sys.argv[0]))
        cfg=os.path.join(script_dir,'.pgn_merger_sf.txt')
        if os.access(script_dir,os.W_OK): return cfg
        return os.path.join(os.path.expanduser('~'),'.pgn_merger_sf.txt')

    def _sf_load_saved_path(self):
        cfg=self._sf_config_path()
        try:
            if os.path.isfile(cfg):
                p=open(cfg,'r',encoding='utf-8').read().strip()
                if p and os.path.isfile(p): return p
        except Exception: pass
        return None

    def _sf_save_path(self, path):
        try:
            with open(self._sf_config_path(),'w',encoding='utf-8') as f: f.write(os.path.abspath(path))
        except Exception: pass

    def _find_stockfish_path(self):
        import shutil
        # 07/11/2026: primeiro o stockfish.exe do pacote; o which devolvia 'stockfish.EXE' sem a pasta
        sf=os.path.join(_pasta_programa(),'stockfish.exe')
        if os.path.isfile(sf): return sf
        sf=shutil.which('stockfish')
        if sf: return os.path.abspath(sf)
        script_dir=os.path.dirname(os.path.abspath(sys.argv[0]))
        for c in [r'C:\stockfish\stockfish.exe',
                  r'C:\stockfish\stockfish-windows-x86-64-avx2.exe',
                  r'C:\Program Files\stockfish\stockfish.exe',
                  os.path.join(script_dir,'stockfish.exe'),
                  os.path.join(script_dir,'stockfish'),
                  '/usr/bin/stockfish','/usr/local/bin/stockfish']:
            if os.path.isfile(c): return c
        return None

    def _sf_browse(self):
        p,_=QFileDialog.getOpenFileName(self,'Selecionar Stockfish','',
                                        'Executável (*.exe stockfish*);;Todos (*.*)')
        if p: self._sf_path_edit.setText(p); self._sf_save_path(p)

    def _on_game_progress(self, current, total):
        self._sf_progress.setMaximum(total)
        self._sf_progress.setValue(current)
        self._sf_progress.setVisible(current < total)

    def _sf_stop(self):
        self._sf_progress.setVisible(False)
        if self._sf_proc and self._sf_running:
            try: self._sf_proc.stdin.write('stop\n'); self._sf_proc.stdin.flush()
            except Exception: pass
        self._analysis_running=False
        if self._analysis_proc:
            try: self._analysis_proc.kill()
            except Exception: pass
            self._analysis_proc=None

    # ── Tablebase Syzygy (06/11/2026) ─────────────────────────────────────────
    @staticmethod
    def _sf_syzygy_opt():
        path=_cfg_syzygy()
        return 'setoption name SyzygyPath value {}\n'.format(path) if path and os.path.isdir(path) else ''

    def _tb_consultar(self, fen):
        """Pasta local primeiro (na hora); se não cobrir e a consulta online estiver ligada,
        pergunta à Lichess numa thread (até 7 peças)."""
        self._tb_fen=fen
        if _tb_n_pecas(fen)>7:
            self._tb_box.setVisible(False); return
        res=_tb_probe_local(fen)
        online=_cfg_load().get('tb_online',True)
        if res is not None:
            self._tb_show(fen,res)
            # só WDL na pasta (sem .rtbz): sabe quem vence, não a vitória mais rápida
            if not online or res['category']=='draw' or res['dtz'] is not None: return
        elif not online:
            self._tb_box.setVisible(False); return
        else:
            self._tb_box.setHtml('<i>Tablebase: consultando a Lichess…</i>'); self._tb_box.setVisible(True)
        sig=self._sf_signals
        def worker():
            try: r=_tb_probe_online(fen)
            except Exception as e: r={'erro':str(e)} if res is None else None
            if r is not None: sig.tb_result.emit(fen,r)
        threading.Thread(target=worker,daemon=True).start()

    _TB_TXT={'win':'vence','cursed-win':'vence*','draw':'empata','blessed-loss':'perde*','loss':'perde'}
    _TB_COR={'win':'#137333','cursed-win':'#5E8C31','draw':'#5F6368','blessed-loss':'#B06000','loss':'#C5221F'}

    def _tb_show(self, fen, res):
        if fen!=self._tb_fen: return
        if not res or res.get('erro') or res.get('category') is None:
            if res and res.get('erro'):
                self._tb_box.setHtml('<span style="color:#888">Tablebase online indisponível ({}).</span>'.format(
                    _he(res['erro'])[:80]))
                self._tb_box.setVisible(True)
            else: self._tb_box.setVisible(False)
            return
        lado='Brancas' if fen.split()[1]=='w' else 'Pretas'
        cat=res['category']
        cab={'win':'{} vencem','cursed-win':'{} vencem, mas a regra dos 50 lances empata',
             'draw':'Empate','blessed-loss':'{} perdem, mas a regra dos 50 lances salva',
             'loss':'{} perdem'}.get(cat,cat).format(lado)
        extra=[]
        if res.get('dtm') is not None and cat in ('win','loss'):
            extra.append('mate em {}'.format((abs(res['dtm'])+1)//2))
        if res.get('dtz') is not None and cat!='draw':
            extra.append('DTZ {}'.format(abs(res['dtz'])))
        partes=['<b style="color:{}">Tablebase ({}, {} peças): {}</b>'.format(
            self._TB_COR.get(cat,'#202124'),res.get('fonte',''),_tb_n_pecas(fen),_he(cab))]
        if extra: partes.append(' <span style="color:#5F6368">— {}</span>'.format(', '.join(extra)))
        partes.append('<br>')
        lances=[]
        for m in _tb_ordenar(res.get('moves',[]))[:12]:
            c=m['category']
            if m.get('checkmate'): info='mate'
            else:
                info=self._TB_TXT.get(c,c)
                if m.get('dtm') is not None and c in ('win','loss'): info+=' M{}'.format((abs(m['dtm'])+1)//2)
                elif m.get('dtz') is not None and c!='draw': info+=' {}'.format(abs(m['dtz']))
            lances.append('<span style="color:{}"><b>{}</b> {}</span>'.format(
                self._TB_COR.get(c,'#202124'),_he(self._figurine(m['san'])),info))
        partes.append(' &nbsp;·&nbsp; '.join(lances))
        self._tb_box.setHtml(''.join(partes)); self._tb_box.setVisible(True)

    # ── SF ligar/desligar (10/11/2026) ────────────────────────────────────────
    def _sf_btn_texto(self):
        on=self._sf_btn.isChecked()
        self._sf_btn.setText('■ Desligar SF' if on else '▶ Ligar SF')
        self._sf_btn.setToolTip('Ctrl+Espaço liga e desliga o Stockfish')
        self._sf_btn.setStyleSheet('background:{};color:{};font:bold 10pt Atkinson Hyperlegible;'.format(
            *(('#FEE2E2','#B91C1C') if on else ('#E6F4EA','#137333'))))

    def _sf_ligar(self, on):
        self._sf_btn_texto()
        if on: self._sf_analyze()
        else:
            if self._sf_proc and self._sf_running:
                try: self._sf_proc.stdin.write('stop\n'); self._sf_proc.stdin.flush(); self._sf_ignorar+=1
                except Exception: pass
                self._sf_running=False
            self._sf_lines_box.clear(); self._sf_multipv={}
            self._sf_signals.sf_depth.emit(''); self._sf_signals.sf_status.emit('Desligado','#5F6368')
        if _AC.ativo(): _AC.fala().dizer('Stockfish ligado' if on else 'Stockfish desligado')

    def _sf_desligar(self):
        """Ao abrir outra partida o motor volta a ficar desligado."""
        if self._sf_btn.isChecked(): self._sf_btn.setChecked(False)

    def _sf_pre_carregar(self):
        """Deixa o processo do Stockfish aberto e parado, para ligar na hora."""
        sf_path=self._sf_path_edit.text().strip() or self._find_stockfish_path()
        if sf_path and os.path.isfile(sf_path):
            try: self._sf_motor(sf_path)
            except Exception: pass
        if not self._sf_btn.isChecked(): self._sf_signals.sf_status.emit('Desligado','#5F6368')

    # ── SF análise ao vivo ────────────────────────────────────────────────────
    def _sf_analyze(self):
        if self._analysis_running: return
        if self._var_active:
            board=self._var_positions[self._var_idx]
            side='w' if (self._var_origin+self._var_idx)%2==0 else 'b'
        else:
            board=self._positions[self._idx]
            side='w' if self._idx%2==0 else 'b'
        fen=self._board_to_fen(board,side)
        self._tb_consultar(fen)
        if not self._sf_btn.isChecked(): return   # desligado: só a tablebase

        sf_path=self._sf_path_edit.text().strip() or self._find_stockfish_path()
        if not sf_path or not os.path.isfile(sf_path):
            self._sf_signals.sf_status.emit('Stockfish não encontrado','#FF9999'); return
        self._sf_save_path(sf_path)

        depth=self._sf_depth_spin.value()
        self._sf_lines_box.clear(); self._sf_multipv={}
        self._sf_signals.sf_turn.emit('Brancas' if side=='w' else 'Pretas')
        self._sf_signals.sf_status.emit('Analisando...','#E37400')
        self._sf_signals.sf_depth.emit('')

        # Um Stockfish só por editor (06/11/2026): antes cada lance abria um processo novo,
        # com janela própria, e o anterior ficava aberto.
        try:
            proc=self._sf_motor(sf_path)
            cmds=''
            if self._sf_running:
                cmds+='stop\n'; self._sf_ignorar+=1   # o bestmove da busca anterior é descartado
            syz=self._sf_syzygy_opt()
            if syz!=self._sf_syz_enviado:
                cmds+=syz or 'setoption name SyzygyPath value <empty>\n'; self._sf_syz_enviado=syz
            cmds+='position fen {}\ngo depth {}\n'.format(fen,depth)
            proc.stdin.write(cmds); proc.stdin.flush()
            self._sf_running=True
        except Exception as e:
            self._sf_signals.sf_status.emit('Erro: {}'.format(e),'#FF9999'); self._sf_fechar_motor()

    def _sf_motor(self, sf_path):
        """Devolve o processo do Stockfish deste editor; abre (sem janela) se ainda não houver."""
        import subprocess
        proc=self._sf_proc
        if proc and proc.poll() is None and getattr(self,'_sf_proc_path',None)==sf_path:
            return proc
        self._sf_fechar_motor()
        proc=subprocess.Popen([sf_path],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,text=True,bufsize=1,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self._sf_proc=proc; self._sf_proc_path=sf_path
        self._sf_running=False; self._sf_ignorar=0; self._sf_syz_enviado=''
        proc.stdin.write('uci\nsetoption name MultiPV value 3\nisready\n'); proc.stdin.flush()
        sig=self._sf_signals
        def reader():
            try:
                for line in proc.stdout: sig.sf_line.emit(line.strip())
            except Exception: pass
        threading.Thread(target=reader,daemon=True).start()
        return proc

    def _sf_fechar_motor(self):
        proc=self._sf_proc; self._sf_proc=None; self._sf_running=False; self._sf_ignorar=0
        if proc:
            try: proc.stdin.write('quit\n'); proc.stdin.flush()
            except Exception: pass
            try: proc.kill()
            except Exception: pass

    def _sf_process_line(self, line):
        if not (line.startswith('info') or line.startswith('bestmove')): return
        if self._sf_ignorar>0:   # linhas da posição anterior, até o bestmove dela
            if line.startswith('bestmove'): self._sf_ignorar-=1
            return
        if self._var_active:
            board_now=self._var_positions[self._var_idx]
            side_now='w' if (self._var_origin+self._var_idx)%2==0 else 'b'
        else:
            board_now=self._positions[self._idx]
            side_now='w' if self._idx%2==0 else 'b'

        if line.startswith('info') and 'score' in line and ' pv ' in line:
            mpv_m=re.search(r'\bmultipv (\d+)',line)
            mpv=int(mpv_m.group(1)) if mpv_m else 1
            dm=re.search(r'\bdepth (\d+)',line); depth=dm.group(1) if dm else ''
            score_txt=''; eval_color='#5F6368'
            sc=re.search(r'score (cp|mate) (-?\d+)',line)
            if sc:
                kind,val=sc.group(1),int(sc.group(2))
                if kind=='cp':
                    pawns=val/100.0; score_txt='{:+.2f}'.format(pawns)
                    eval_color='#137333' if pawns>0.05 else ('#C5221F' if pawns<-0.05 else '#5F6368')
                else:
                    score_txt=('M+{}' if val>0 else 'M{}').format(abs(val))
                    eval_color='#137333' if val>0 else '#C5221F'
            pv_m=re.search(r' pv (.+)',line); pv_alg=''
            if pv_m:
                try: pv_alg=self._pv_to_algebraic(pv_m.group(1).strip(),board_now,side_now)
                except Exception: pv_alg=pv_m.group(1).strip()
            self._sf_multipv[mpv]={'score':score_txt,'color':eval_color,'pv':pv_alg,'depth':depth}
            if depth: self._sf_signals.sf_depth.emit('prof.{}'.format(depth))
            self._sf_redraw_lines()
        elif line.startswith('bestmove'):
            bm=line.split()
            if len(bm)>=2:
                try: fig_best=self._figurine(self._uci_to_san(bm[1],board_now,side_now))
                except Exception: fig_best=bm[1]
                self._sf_signals.sf_status.emit('✓ Melhor: {}'.format(fig_best),'#137333')
            self._sf_running=False

    def _sf_redraw_lines(self):
        parts=['<html><body style="font-family:\'Segoe UI Symbol\';font-size:12pt;margin:4px;">']
        for i in range(1,4):
            d=self._sf_multipv.get(i)
            if not d or not d['pv']: continue
            eval_str='({})&nbsp;&nbsp;'.format(_he(d['score'])) if d['score'] else ''
            parts.append('<span style="color:{};font-weight:bold;">{}</span>'.format(
                d['color'],eval_str))
            parts.append('<span style="color:#202124;">{}</span><br><br>'.format(_he(d['pv'])))
        parts.append('</body></html>')
        self._sf_lines_box.setHtml(''.join(parts))

    # ── SF análise de jogo completo ───────────────────────────────────────────
    def _sf_analyze_game(self):
        import threading
        sf_path=self._sf_path_edit.text().strip() or self._find_stockfish_path()
        if not sf_path or not os.path.isfile(sf_path):
            self._sf_signals.sf_status.emit('Stockfish não encontrado','#B91C1C'); return
        if self._analysis_running: return
        self._sf_stop()
        self._analysis_errors={}; self._analysis_scores={}
        # Recolhe índices (pos, vi) de variantes automáticas antes de removê-las
        _auto_keys = set()
        for k, vlist in self._variants.items():
            for vi, v in enumerate(vlist):
                if getattr(v,'_from_analysis',False) or getattr(v,'_from_refdb',False):
                    _auto_keys.add((k,vi))
        for k in list(self._variants.keys()):
            self._variants[k]=[v for v in self._variants[k]
                               if not getattr(v,'_from_analysis',False)
                               and not getattr(v,'_from_refdb',False)]
            if not self._variants[k]: del self._variants[k]
        self._var_comments={kk:vv for kk,vv in self._var_comments.items()
                            if not (isinstance(kk,tuple) and len(kk)==3
                                    and (kk[0],kk[1]) in _auto_keys)}
        self._analysis_running=True
        self._analysis_saved_idx=self._idx
        movetime_ms=self._sf_game_ms_spin.value()*1000
        threading.Thread(target=self._sf_run_game_analysis,
                         args=(sf_path,movetime_ms),daemon=True).start()

    @staticmethod
    def _score_to_mover_cp(kind, val):
        if kind=='mate': return (10000-val) if val>0 else (-10000+abs(val))
        return val

    def _pv_to_san_list(self, pv_str, board_start, side_start, max_moves=8):
        uci_moves=pv_str.strip().split()[:max_moves]
        board=dict(board_start); side=side_start; castling='KQkq'; ep='-'; sans=[]
        for uci in uci_moves:
            san=self._uci_to_san(uci,board,side,castling,ep)
            if not san: break
            sans.append(san)
            try: board,castling,ep=apply_san(board,san,side,castling,ep)
            except Exception: break
            side='b' if side=='w' else 'w'
        return sans

    def _sf_run_game_analysis(self, sf_path, movetime_ms):
        import subprocess
        BLUNDER=300; MISTAKE=100; INACCURACY=50; MAX_VAR=8
        positions=self._positions; moves=self._moves; n=len(moves)
        sig=self._sf_signals; sig.game_go.emit(n); sig.game_progress.emit(0, n)
        scores={}
        try:
            proc=subprocess.Popen([sf_path],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,text=True,bufsize=1,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            self._analysis_proc=proc
            proc.stdin.write('uci\n{}setoption name MultiPV value 1\nisready\n'.format(self._sf_syzygy_opt()))
            proc.stdin.flush()
            for line in proc.stdout:
                if 'readyok' in line: break
                if not self._analysis_running:
                    try: proc.stdin.close()
                    except OSError: pass
                    proc.kill(); return
        except Exception as exc:
            sig.game_status.emit('Erro SF: {}'.format(exc),'#B91C1C')
            self._analysis_running=False; return

        for idx in range(n,-1,-1):
            if not self._analysis_running: break
            sig.game_progress.emit(n - idx, n)
            sig.game_go.emit(idx)
            sig.game_status.emit('Analisando lance {}/{}…'.format(idx,n),'#E37400')
            if idx>=len(positions):
                scores[idx]=None
            else:
                side='w' if idx%2==0 else 'b'
                fen=self._board_to_fen(positions[idx],side)
                try:
                    proc.stdin.write('position fen {}\ngo movetime {}\n'.format(fen,movetime_ms))
                    proc.stdin.flush()
                except Exception: break
                last_score=None; last_pv=''
                for line in proc.stdout:
                    if not self._analysis_running:
                        try: proc.stdin.close()
                        except OSError: pass
                        proc.kill(); return
                    line=line.strip()
                    if line.startswith('info') and 'score' in line and ' pv ' in line:
                        sc=re.search(r'score (cp|mate) (-?\d+)',line)
                        pv_m2=re.search(r' pv (.+)',line)
                        if sc: last_score=(sc.group(1),int(sc.group(2)))
                        if pv_m2: last_pv=pv_m2.group(1).strip()
                    elif line.startswith('bestmove'): break
                if last_score is None:
                    scores[idx]=None
                else:
                    kind,val=last_score
                    mover_cp=self._score_to_mover_cp(kind,val)
                    white_cp=mover_cp if side=='w' else -mover_cp
                    pv_san=[]
                    if last_pv:
                        try: pv_san=self._pv_to_san_list(last_pv,positions[idx],side,MAX_VAR)
                        except Exception: pass
                    scores[idx]=(mover_cp,white_cp,pv_san,kind)

            if idx<n:
                prev=scores.get(idx); curr=scores.get(idx+1)
                if prev is not None and curr is not None:
                    prev_mover,_,prev_pv,_=prev; curr_mover,_,_,_=curr
                    drop=max(0,prev_mover-(-curr_mover))
                    if drop>BLUNDER:   sym,tag='??','err_blunder'
                    elif drop>MISTAKE: sym,tag='?','err_mistake'
                    elif drop>INACCURACY: sym,tag='?!','err_inaccuracy'
                    else: sym=tag=None
                    if sym:
                        self._analysis_errors[idx+1]={'error_cp':drop,'sym':sym,'tag':tag,
                                                      'best':prev_pv[0] if prev_pv else ''}
                        if prev_pv:
                            def _add(i=idx,pv=list(prev_pv)):
                                lst=_AnalysisList(pv)
                                if i not in self._variants: self._variants[i]=[]
                                if not any(list(v)==pv for v in self._variants[i]):
                                    self._variants[i].append(lst)
                                sig.game_refresh.emit()
                            sig.game_add.emit(idx,prev_pv)
                        else:
                            sig.game_refresh.emit()

        try: proc.stdin.write('quit\n'); proc.stdin.flush()
        except OSError: pass
        try: proc.stdin.close()
        except OSError: pass
        try: proc.wait(timeout=5)
        except Exception:
            try: proc.kill()
            except Exception: pass
        self._analysis_scores=scores
        self._analysis_proc=None; self._analysis_running=False
        sig.game_done.emit()

    # ── Precisão, análise no PGN e ir de erro em erro (10/11/2026) ────────────
    @staticmethod
    def _sf_vitoria(cp):
        """Chance de vitória (0–100) a partir da avaliação em centipeões, como na Lichess."""
        cp=max(-1000,min(1000,cp))
        return 50+50*(2/(1+math.exp(-0.00368208*cp))-1)

    def _sf_precisao(self):
        """(brancas, pretas) em %: média da precisão de cada lance (fórmula da Lichess, média simples)."""
        sc=self._analysis_scores; lados=([],[])
        for i in range(len(self._moves)):
            a,d=sc.get(i),sc.get(i+1)
            if a is None or d is None: continue
            perda=max(0,self._sf_vitoria(a[0])-self._sf_vitoria(-d[0]))
            lados[i%2].append(max(0,min(100,103.1668*math.exp(-0.04354*perda)-3.1669)))
        if not lados[0] or not lados[1]: return None
        return tuple(round(sum(l)/len(l)) for l in lados)

    _SF_NOME={'err_blunder':'erro grave','err_mistake':'erro','err_inaccuracy':'imprecisão'}
    _SF_MARCA=re.compile(r'\s*\(Stockfish:\s[^)]*\)')   # entre parênteses: '[' no começo de linha vira cabeçalho

    def _sf_perda_txt(self, cp):
        if cp>1000: return 'perdeu mais de 10 peões'
        return 'perdeu {} peões'.format('{:.1f}'.format(cp/100).replace('.',','))

    def _sf_gravar_analise(self, prec, nb, nm, ni):
        """Escreve a análise nos comentários, entre (Stockfish: ...); uma análise nova troca a anterior."""
        if not self._analysis_scores: return
        self._push_undo()
        for k in list(self._comments):
            t=self._SF_MARCA.sub('',self._comments[k]).strip()
            if t: self._comments[k]=t
            else: del self._comments[k]
        for k,e in self._analysis_errors.items():
            txt='(Stockfish: {} {}, {}{})'.format(e['sym'],self._SF_NOME[e['tag']],self._sf_perda_txt(e['error_cp']),
                                                 '. Melhor era {}'.format(e['best']) if e.get('best') else '')
            self._comments[k-1]=(self._comments.get(k-1,'')+' '+txt).strip()
        conta=[('{} {}'.format(n,um) if n==1 else '{} {}'.format(n,varios)) for n,um,varios in
               ((nb,'erro grave','erros graves'),(nm,'erro','erros'),(ni,'imprecisão','imprecisões')) if n]
        res=', '.join(conta) if conta else 'sem erros'
        if prec: res='precisão das brancas {}%, das pretas {}%; '.format(*prec)+res
        self._intro=(self._SF_MARCA.sub('',self._intro or '').strip()+' (Stockfish: {})'.format(res)).strip()

    def _sf_ir_erro(self, passo):
        """F8 / Shift+F8: próximo ou anterior lance marcado pela análise, com o que falar."""
        erros=sorted(self._analysis_errors)
        if not erros: msg='Sem análise. Use Analisar jogo primeiro.'
        else:
            atual=self._idx if not self._var_active else self._var_origin
            alvo=[k for k in erros if (k>atual if passo>0 else k<atual)]
            if not alvo: msg='Não há mais erros {}.'.format('depois daqui' if passo>0 else 'antes daqui')
            else:
                k=alvo[0] if passo>0 else alvo[-1]; e=self._analysis_errors[k]
                if self._var_active: self._var_active=False; self._exit_var_btn.setVisible(False)
                self._go(k)
                i=k-1; san=self._moves[i]
                fala=lambda s: _AC.san_em_palavras(s) if _AC.ativo() else s
                msg='Lance {} das {}, {}: {}, {}.'.format(i//2+1,'brancas' if i%2==0 else 'pretas',fala(san),
                                                          self._SF_NOME[e['tag']],self._sf_perda_txt(e['error_cp']))
                if e.get('best'): msg+=' Melhor era {}.'.format(fala(e['best']))
        self._set_status(msg)
        if _AC.ativo(): _AC.fala().dizer(msg)

    def _on_game_add_var(self, idx, pv_sans):
        lst=_AnalysisList(pv_sans)
        if idx not in self._variants: self._variants[idx]=[]
        if not any(list(v)==list(pv_sans) for v in self._variants[idx]):
            self._variants[idx].append(lst)
        self._populate_moves_panel(); self._highlight_move(self._idx)

    def _analysis_done(self):
        self._sf_progress.setVisible(False)
        errors=self._analysis_errors
        nb=sum(1 for e in errors.values() if e['tag']=='err_blunder')
        nm=sum(1 for e in errors.values() if e['tag']=='err_mistake')
        ni=sum(1 for e in errors.values() if e['tag']=='err_inaccuracy')
        parts2=[]
        if nb: parts2.append('{}??'.format(nb))
        if nm: parts2.append('{}?'.format(nm))
        if ni: parts2.append('{}?!'.format(ni))
        summary='  '.join(parts2) if parts2 else 'Sem erros detectados'
        prec=self._sf_precisao()
        if prec: summary+='  · precisão: brancas {}%, pretas {}%'.format(*prec)
        self._sf_gravar_analise(prec, nb, nm, ni)
        # ── Inserir variantes do DB de referência ─────────────────────────────
        ref = _G_REF_INDEX; n_ref = 0
        if ref:
            moves = self._moves; positions = self._positions; n = len(moves)
            for idx in range(n):
                pos_h = _pos_hash(positions[idx])
                if pos_h not in ref: continue
                db_at = ref[pos_h]
                current_san = moves[idx]
                for db_san, (w, b, yr, cont) in db_at.items():
                    if db_san == current_san or not cont: continue
                    label = 'Ref: {} vs {}{}'.format(w, b, ', {}'.format(yr) if yr else '')
                    ref_var = _RefDBList(list(cont))
                    if idx not in self._variants: self._variants[idx] = []
                    if not any(list(v) == list(cont) for v in self._variants[idx]):
                        self._variants[idx].append(ref_var)
                        vi = len(self._variants[idx]) - 1
                        self._var_comments[(idx, vi, -1)] = label
                        n_ref += 1
        if n_ref:
            summary += '  📚 {}ref.'.format(n_ref)
        self._sf_signals.sf_status.emit('✓ '+summary,'#137333')
        saved=getattr(self,'_analysis_saved_idx',0)
        self._go(saved); self._populate_moves_panel(); self._highlight_move(self._idx)

    # ── DB de Referência ─────────────────────────────────────────────────────
    def _update_ref_lbl(self):
        if _G_REF_INDEX:
            self._ref_db_lbl.setText('📚 {} ({:,} pos.)'.format(_G_REF_DB_NAME, len(_G_REF_INDEX)))
        else:
            self._ref_db_lbl.setText('')

    def _board_to_fen(self, board, side):
        rows=[]
        for r in range(8):
            empty=0; row_str=''
            for c in range(8):
                p=board.get((c,r))
                if p:
                    if empty: row_str+=str(empty); empty=0
                    row_str+=p
                else: empty+=1
            if empty: row_str+=str(empty)
            rows.append(row_str)
        return '/'.join(rows)+' {} - - 0 1'.format(side)

    _FIGURINE={'K':'♔','Q':'♕','R':'♖','B':'♗','N':'♘',
               'k':'♚','q':'♛','r':'♜','b':'♝','n':'♞'}

    def _uci_to_san(self, uci, board, side, castling='KQkq', ep='-'):
        if not uci or len(uci)<4: return uci
        try:
            fc2=ord(uci[0])-ord('a'); fr2=8-int(uci[1])
            tc2=ord(uci[2])-ord('a'); tr2=8-int(uci[3])
            promo=uci[4].upper() if len(uci)>=5 else None
        except Exception: return uci
        piece=board.get((fc2,fr2))
        if not piece: return uci
        p=piece.upper(); dest=uci[2:4]
        is_cap=bool(board.get((tc2,tr2))) or (p=='P' and fc2!=tc2 and not board.get((tc2,tr2)))
        if p=='K' and abs(tc2-fc2)==2: return 'O-O' if tc2>fc2 else 'O-O-O'
        if p=='P':
            san=chr(ord('a')+fc2)+'x'+dest if fc2!=tc2 else dest
            if promo: san+='='+promo
            return san
        cap_str='x' if is_cap else ''
        same=[(c2,r2) for (c2,r2),pc2 in board.items()
              if pc2==piece and (c2,r2)!=(fc2,fr2)
              and _can_reach(board,piece,c2,r2,tc2,tr2,ep,castling)]
        if not same:            return p+cap_str+dest
        elif all(c2!=fc2 for c2,r2 in same): return p+chr(ord('a')+fc2)+cap_str+dest
        elif all(r2!=fr2 for c2,r2 in same): return p+str(8-fr2)+cap_str+dest
        else:                   return p+chr(ord('a')+fc2)+str(8-fr2)+cap_str+dest

    def _figurine(self,san):
        # só a letra maiúscula é peça; 'b5', 'bxc6' são lances de peão (antes saíam como bispo)
        if san and san[0].isupper() and san[0] in self._FIGURINE: return self._FIGURINE[san[0]]+san[1:]
        return san

    def _pv_to_algebraic(self,pv_str,board_start,side_start):
        uci_moves=pv_str.strip().split(); board=dict(board_start); side=side_start
        castling='KQkq'; ep='-'; parts3=[]
        half=(self._var_origin+self._var_idx) if self._var_active else self._idx
        move_num=half//2+1; is_white=(half%2==0)
        for i,uci in enumerate(uci_moves):
            san=self._uci_to_san(uci,board,side,castling,ep)
            if san is None: break
            fig=self._figurine(san)
            if is_white: parts3.append('{}. {}'.format(move_num,fig))
            else:
                if i==0: parts3.append('{}... {}'.format(move_num,fig))
                else: parts3.append(fig)
                move_num+=1
            try: board,castling,ep=apply_san(board,san,side,castling,ep)
            except Exception: parts3.append('(?)'); break
            side='b' if side=='w' else 'w'; is_white=not is_white
        return '  '.join(parts3)



# ═══════════════════════════════════════════════════════════════════
# Geração de PDF — lista de partidas (FZA Chess Database)
# ═══════════════════════════════════════════════════════════════════
def _detect_encyclopedia(games_pgn):
    """Retorna True se o banco tem perfil de enciclopédia de aberturas."""
    if not games_pgn: return False
    sample = games_pgn[:min(40, len(games_pgn))]
    encyc = 0
    for pgn in sample:
        h = extract_headers(pgn)
        has_opening = bool(h.get('Opening','').strip())
        star_result = h.get('Result','*') == '*'
        _,mv,_= parse_clean_pgn(pgn); short = len(mv) <= 30
        if (has_opening or star_result) and short: encyc += 1
    return (encyc / len(sample)) >= 0.60


def _gerar_pdf_encyclopedia(games_pgn, path, source_path=None):
    """PDF em formato de enciclopédia ECO — matriz de variantes com hiperlinks internos."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.lib import colors
    from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame,
                                    Paragraph, Spacer, Table, TableStyle,
                                    PageBreak, KeepTogether)
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from collections import defaultdict
    import os, html as _html

    try:
        pdfmetrics.registerFont(TTFont('DvSr',  '/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf'))
        pdfmetrics.registerFont(TTFont('DvSrB', '/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf'))
        pdfmetrics.registerFont(TTFont('DvSrI', '/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf'))
        F_BODY='DvSr'; F_BOLD='DvSrB'; F_ITAL='DvSrI'
    except Exception:
        F_BODY='Times-Roman'; F_BOLD='Times-Bold'; F_ITAL='Times-Italic'

    PAGE_W, PAGE_H = A4
    M_SIDE=1.6*cm; M_TOP=1.8*cm; M_BOT=1.6*cm
    FULL_W = PAGE_W - 2*M_SIDE
    MAX_COLS = 10  # máximo de lances completos exibidos por linha

    src = source_path or path
    base = os.path.splitext(os.path.basename(src))[0]
    book_author, book_title = (base.split(' - ',1) if ' - ' in base else ('', base))

    def S(name, **kw):
        b = dict(fontName=F_BODY, fontSize=9, leading=12, spaceAfter=0, spaceBefore=0)
        b.update(kw); return ParagraphStyle(name, **b)

    sTitle  = S('T',  fontName=F_BOLD, fontSize=20, leading=26, alignment=TA_CENTER, spaceAfter=6)
    sAuthor = S('Au', fontName=F_ITAL, fontSize=12, leading=16, alignment=TA_CENTER, spaceAfter=14)
    sEcoHdr = S('EH', fontName=F_BOLD, fontSize=10.5, leading=14, spaceAfter=2, spaceBefore=10,
                textColor=colors.HexColor('#1A2530'), backColor=colors.HexColor('#E8EAED'), borderPad=3)
    sTrunk  = S('Tr', fontName=F_ITAL, fontSize=8.5, leading=11, spaceAfter=1,
                textColor=colors.HexColor('#555555'))
    sFoot   = S('Fn', fontName=F_BODY, fontSize=7.5, leading=10, spaceAfter=1,
                textColor=colors.HexColor('#333333'), leftIndent=6)

    # Estilos pré-criados para células da tabela (evita criar objeto por célula)
    _sc = {}
    def _sc_get(bold=False, italic=False, color='#202124', align=TA_CENTER, size=7.5):
        key = (bold, italic, color, align, size)
        if key not in _sc:
            fn = F_BOLD if bold else (F_ITAL if italic else F_BODY)
            _sc[key] = ParagraphStyle('', fontName=fn, fontSize=size, leading=size+2,
                                      alignment=align, textColor=colors.HexColor(color),
                                      spaceAfter=0, spaceBefore=0)
        return _sc[key]

    def pc(text, bold=False, italic=False, color='#202124', align=TA_CENTER, size=7.5):
        """Célula com texto escapado."""
        return Paragraph(_html.escape(str(text)) if text else '',
                         _sc_get(bold, italic, color, align, size))

    def pc_raw(markup, bold=False, color='#202124', align=TA_CENTER, size=7.5):
        """Célula com markup HTML literal (sem escape)."""
        return Paragraph(str(markup) if markup else '',
                         _sc_get(bold, False, color, align, size))

    # Helpers
    def lcp_moves(lists):
        if not lists: return []
        out = []
        for i in range(min(len(l) for l in lists)):
            if len({l[i] for l in lists}) == 1:
                out.append(lists[0][i])
            else:
                break
        return out

    def fmt_moves(moves):
        parts = []
        for i, m in enumerate(moves):
            parts.append(('{}. '.format(i//2+1) if i%2==0 else '') + m)
        return ' '.join(parts)

    def eval_sym(result):
        return {'1-0': '±', '0-1': '∓', '1/2-1/2': '='}.get(result, '∞')

    # Parse
    parsed = []
    for pgn_txt in games_pgn:
        try:
            h, moves, result, *_ = parse_pgn_completo(pgn_txt)
        except Exception:
            h = extract_headers(pgn_txt); moves = []; result = '*'
        eco = (h.get('ECO') or '?').strip() or '?'
        parsed.append((eco, moves, result, h))

    eco_groups = defaultdict(list)
    for eco, moves, result, h in parsed:
        eco_groups[eco].append((moves, result, h))

    story = []

    def on_page(c, d):
        c.saveState(); c.setFont('Helvetica', 7); c.setFillColor(colors.HexColor('#888888'))
        c.drawCentredString(PAGE_W/2, M_BOT*0.4, str(d.page)); c.restoreState()

    col_h = PAGE_H - M_TOP - M_BOT
    f_full = Frame(M_SIDE, M_BOT, FULL_W, col_h, id='full',
                   leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc = BaseDocTemplate(path, pagesize=A4,
                          leftMargin=M_SIDE, rightMargin=M_SIDE,
                          topMargin=M_TOP, bottomMargin=M_BOT,
                          title=book_title or 'Enciclopédia de Aberturas')
    doc.addPageTemplates([PageTemplate(id='full', frames=[f_full], onPage=on_page)])

    if book_title:
        story.append(Spacer(1, PAGE_H*0.28))
        story.append(Paragraph(_html.escape(book_title), sTitle))
        if book_author:
            story.append(Paragraph(_html.escape(book_author), sAuthor))
        story.append(PageBreak())

    fn_global = 0  # contador global de notas de rodapé (único por PDF)

    for eco in sorted(eco_groups.keys()):
        games = eco_groups[eco]
        move_lists = [g[0] for g in games]

        # Tronco comum; garante que termina em lance completo (par de meios-lances)
        trunk = lcp_moves(move_lists)
        if len(trunk) % 2 == 1:
            trunk = trunk[:-1]
        trunk_len = len(trunk)
        start_move = trunk_len // 2 + 1  # primeiro número de lance na tabela

        # Cabeçalho ECO
        opn = next((g[2].get('Opening') or g[2].get('Variation') or ''
                    for g in games if g[2].get('Opening') or g[2].get('Variation')), '')
        hdr_parts = [eco]
        if opn:    hdr_parts.append(opn)
        if trunk:  hdr_parts.append(fmt_moves(trunk))
        sec = [Paragraph('  |  '.join(hdr_parts), sEcoHdr)]

        # Número de colunas necessárias
        max_tail = max((len(m) - trunk_len for m in move_lists), default=0)
        n_cols = min((max_tail + 1) // 2, MAX_COLS)
        if n_cols == 0:
            story.extend(sec); story.append(Spacer(1, 6)); continue

        LINHA_W = 0.7*cm; EVAL_W = 0.85*cm
        col_w = (FULL_W - LINHA_W - EVAL_W) / n_cols

        # Linha de cabeçalho da tabela
        hdr_row = [pc('', bold=True)]
        for i in range(n_cols):
            hdr_row.append(pc(str(start_move + i), bold=True, color='#5F6368', size=7))
        hdr_row.append(pc('', bold=True))

        tdata = [hdr_row]
        span_cmds = []
        prev_w = []; prev_b = []
        footnotes = []  # [(fn_id, texto)]

        for li, (moves, res, h) in enumerate(games):
            tail = moves[trunk_len:]
            wp = (tail[0::2] + ['']*n_cols)[:n_cols]  # meios-lances brancos
            bp = (tail[1::2] + ['']*n_cols)[:n_cols]  # meios-lances pretos

            def apply_dots(cur, prev):
                return ['...' if (m and j < len(prev) and m == prev[j]) else m
                        for j, m in enumerate(cur)]

            wd = apply_dots(wp, prev_w)
            bd = apply_dots(bp, prev_b)
            prev_w = wp; prev_b = bp

            # Referência para nota de rodapé
            wb = ' – '.join(filter(None, [h.get('White','').strip(), h.get('Black','').strip()]))
            ev = h.get('Event','').strip()
            dt = (h.get('Date') or '')[:4]
            fn_text = ', '.join(p for p in [wb, ev, dt] if p)

            ev_str = eval_sym(res)
            if fn_text:
                fn_global += 1
                fn_id = f'fn{fn_global}'
                footnotes.append((fn_id, fn_global, fn_text))
                # Avaliação com sobrescrito-hiperlink para a nota
                ev_cell = pc_raw(
                    f'{_html.escape(ev_str)} <a href="#{fn_id}" color="#1A73E8">'
                    f'<super><b>{fn_global}</b></super></a>',
                    bold=True, color='#1A2530')
            else:
                ev_cell = pc(ev_str, bold=True, color='#1A2530')

            r = len(tdata)
            row_w = [pc(str(li+1), bold=True, color='#888888', size=7)] + \
                    [pc(m, size=7.5) for m in wd] + [pc('')]
            row_b = [pc('')] + \
                    [pc(m, size=7.5) for m in bd] + [ev_cell]
            tdata.append(row_w)
            tdata.append(row_b)
            span_cmds.append(('SPAN', (0, r), (0, r+1)))  # "Linha N" abrange as 2 linhas

        # Estilo da tabela
        alt_bg = []
        for li in range(len(games)):
            r = 1 + li*2
            bg = colors.HexColor('#F8F9FA' if li%2==0 else '#FFFFFF')
            alt_bg.append(('BACKGROUND', (1, r), (-2, r+1), bg))

        tbl = Table(tdata, colWidths=[LINHA_W] + [col_w]*n_cols + [EVAL_W], repeatRows=1)
        tbl.setStyle(TableStyle([
            ('ALIGN',         (0,0), (-1,-1), 'CENTER'),
            ('VALIGN',        (0,0), (-1,-1), 'MIDDLE'),
            ('TOPPADDING',    (0,0), (-1,-1), 1.5),
            ('BOTTOMPADDING', (0,0), (-1,-1), 1.5),
            ('LEFTPADDING',   (0,0), (-1,-1), 2),
            ('RIGHTPADDING',  (0,0), (-1,-1), 2),
            ('LINEBELOW',     (0,0), (-1,0), 0.5, colors.HexColor('#999999')),
            ('BOX',           (0,0), (-1,-1), 0.5, colors.HexColor('#DADCE0')),
            ('GRID',          (0,1), (-1,-1), 0.3, colors.HexColor('#EEEEEE')),
            *alt_bg, *span_cmds,
        ]))

        sec.append(tbl)

        # Notas de rodapé com âncoras PDF (destino dos hiperlinks)
        if footnotes:
            sec.append(Spacer(1, 3))
            for fn_id, fn_num, fn_text in footnotes:
                # <a name="fn_id"/> marca o destino do hiperlink
                sec.append(Paragraph(
                    f'<a name="{fn_id}"/><b>{fn_num}</b>  {_html.escape(fn_text)}',
                    sFoot))

        sec.append(Spacer(1, 10))
        story.append(KeepTogether(sec[:2]))   # cabeçalho + início da tabela juntos
        story.extend(sec[2:])

    doc.build(story)


def _gerar_pdf_lista(games_pgn, path, source_path=None, colored_diag=False, auto_diag=True,
                     piece_set='merida'):
    # SVG pieces require a Qt application, also when exporting from a script.
    _pdf_app = QApplication.instance() or QApplication([])
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.lib import colors
    from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame,
                                    Paragraph, Spacer, KeepTogether,
                                    HRFlowable, PageBreak, NextPageTemplate,
                                    Table, TableStyle)
    from reportlab.platypus.flowables import Flowable
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER, TA_LEFT
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus.tableofcontents import TableOfContents
    import os, sys, html as _html, io as _io

    def _prepare_pdf_pgn(text):
        # Null placeholders outside comments are not prose or playable moves.
        # Preserve literal Z0 inside author comments and all PGN headers.
        return re.sub(r'(\{[^}]*\}|\[[^\]\r\n]*\])|(?<!\w)Z0(?!\w)',
                      lambda m: m.group(1) or '', text)

    def _header_text(value):
        value=str(value or '').strip()
        if value in ('?', '-', '—', '????', '*'): return ''
        if re.fullmatch(r'Texto(?:\s+\d+/\d+|\s+do\s+livro)?',value,re.I): return ''
        return value

    def _original_diagram(headers):
        for key in ('White','Black','Annotator'):
            m=re.fullmatch(r'diagrama\s+(\d+[a-z]?)[.]?',headers.get(key,'').strip(),re.I)
            if m: return 'Diagrama '+m.group(1)
        return ''

    def _record_title(headers, number):
        parts=[_header_text(headers.get(k)) for k in ('White','Black')]
        parts=[p for p in parts if p]
        return ' - '.join(parts) or _header_text(headers.get('Opening')) or 'Posição {}'.format(number)

    _parsed_games=[parse_pgn_completo(_prepare_pdf_pgn(p)) for p in games_pgn]
    _all_headers=[g[0] for g in _parsed_games]
    _book_index=any('texto' in h.get('Stage','').lower() or h.get('SourceTitle')
                    for h in _all_headers)
    _pdf_piece_images={}

    # ── Fontes ──────────────────────────────────────────────────────
    font_dir = '/usr/share/fonts/truetype/dejavu'
    try:
        pdfmetrics.registerFont(TTFont('DvSr',  os.path.join(font_dir,'DejaVuSerif.ttf')))
        pdfmetrics.registerFont(TTFont('DvSrB', os.path.join(font_dir,'DejaVuSerif-Bold.ttf')))
        pdfmetrics.registerFont(TTFont('DvSrI', os.path.join(font_dir,'DejaVuSerif-Italic.ttf')))
        F_BODY='DvSr'; F_BOLD='DvSrB'; F_ITAL='DvSrI'
    except Exception:
        F_BODY='Times-Roman'; F_BOLD='Times-Bold'; F_ITAL='Times-Italic'

    script_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
    alpha_path = next((p for p in [os.path.join(script_dir,'Alpha.ttf'),
                      os.path.join(script_dir,'alpha.ttf')] if os.path.isfile(p)), None)
    try:
        pdfmetrics.registerFont(TTFont('ChessAlpha', alpha_path)); has_alpha=True
    except Exception: has_alpha=False

    sym_candidates = [r'C:\Windows\Fonts\seguisym.ttf', os.path.join(script_dir,'seguisym.ttf')]
    sym_path = next((p for p in sym_candidates if os.path.isfile(p)), None)
    try:
        pdfmetrics.registerFont(TTFont('ChessSym', sym_path)); PIECE_FONT='ChessSym'
    except Exception: PIECE_FONT=None

    ALPHA = {None:(None,0xF02B),'K':(0xF06B,0xF04B),'Q':(0xF071,0xF051),
             'R':(0xF072,0xF052),'B':(0xF062,0xF042),'N':(0xF068,0xF048),'P':(0xF070,0xF050),
             'k':(0xF06C,0xF04C),'q':(0xF077,0xF057),'r':(0xF074,0xF054),
             'b':(0xF06E,0xF04E),'n':(0xF06A,0xF04A),'p':(0xF06F,0xF04F)}

    PAGE_W,PAGE_H=A4; M_SIDE=1.8*cm; M_TOP=1.8*cm; M_BOT=1.8*cm
    GAP=0.6*cm; COL_W=(PAGE_W-2*M_SIDE-GAP)/2; FULL_W=PAGE_W-2*M_SIDE; SQ=26

    # ── Autor / Título do nome do arquivo ───────────────────────────
    src_name = source_path or path
    basename = os.path.splitext(os.path.basename(src_name))[0]
    if ' - ' in basename:
        book_author, book_title = basename.split(' - ', 1)
    else:
        book_author=''; book_title=basename

    # ── Tags ocultas do PGN ─────────────────────────────────────────
    def _extract_evp(text):
        m = re.search(r'\[%evp\s+([^\]]+)\]', text)
        if not m: return None, text
        try: vals=[int(x.strip()) for x in m.group(1).split(',') if x.strip()]
        except Exception: return None, text
        return vals, (text[:m.start()]+text[m.end():]).strip()

    def _fmt_clk(match):
        parts=match.group(1).split(':')
        try:
            if len(parts)==3:
                h,mn,s=int(parts[0]),int(parts[1]),int(parts[2])
                return ' [{}h {}m]'.format(h,mn) if h else ' [{}m {}s]'.format(mn,s)
        except Exception: pass
        return ''

    def _clean_hidden(txt):
        txt=re.sub(r'\[%clk\s+([^\]]+)\]',_fmt_clk,txt)
        txt=re.sub(r'\[%evp\s+[^\]]+\]','',txt)
        txt=re.sub(r'\[%[a-zA-Z]+\s[^\]]*\]','',txt)
        return txt.strip()

    # ── Gráfico [%evp] ──────────────────────────────────────────────
    def _make_evp_image(vals, w_cm=7, h_cm=4):
        try:
            import matplotlib; matplotlib.use('Agg')
            import matplotlib.pyplot as plt
            fig,ax=plt.subplots(figsize=(w_cm/2.54,h_cm/2.54))
            n=len(vals); x=list(range(n))
            y=[max(-10,min(10,v/100)) for v in vals]
            ax.plot(x,y,color='#1A73E8',linewidth=1.2,zorder=3)
            ax.axhline(0,color='#333333',linewidth=0.6,linestyle='--',zorder=2)
            ax.fill_between(x,y,0,where=[v>=0 for v in y],alpha=0.18,color='#AAAAAA',zorder=1)
            ax.fill_between(x,y,0,where=[v<0 for v in y],alpha=0.18,color='#333333',zorder=1)
            tick_pos=list(range(0,n,2)); tick_lbl=[str(i//2+1) for i in tick_pos]
            step=max(1,len(tick_pos)//10)
            ax.set_xticks(tick_pos[::step]); ax.set_xticklabels(tick_lbl[::step])
            ax.set_xlabel('Lance',fontsize=7,color='#444444')
            ax.set_ylabel('Vantagem (peões)',fontsize=7,color='#444444')
            ax.tick_params(labelsize=6,colors='#444444')
            ax.set_ylim(-5.5,5.5)
            ax.spines['top'].set_visible(False); ax.spines['right'].set_visible(False)
            ax.grid(axis='y',color='#DDDDDD',linewidth=0.4,zorder=0)
            ax.set_facecolor('#FAFAFA'); plt.tight_layout(pad=0.4)
            buf=_io.BytesIO(); fig.savefig(buf,format='png',dpi=150,bbox_inches='tight')
            plt.close(fig); buf.seek(0); return buf
        except Exception: return None

    # ── Capa ────────────────────────────────────────────────────────
    class CoverPage(Flowable):
        def __init__(self,title,author,n_games,pw,ph):
            super().__init__()
            self.title=title; self.author=author
            self.n_games=n_games; self.width=pw; self.height=ph
        def draw(self):
            c=self.canv; w=self.width; h=self.height; mg=1.0*cm
            c.setFillColor(colors.HexColor('#FAFAFA')); c.rect(0,0,w,h,fill=1,stroke=0)
            c.setStrokeColor(colors.HexColor('#2C3E50')); c.setLineWidth(2.0)
            c.rect(mg,mg,w-2*mg,h-2*mg,fill=0,stroke=1)
            c.setLineWidth(0.5); c.setDash(4,3)
            c.rect(mg+7,mg+7,w-2*mg-14,h-2*mg-14,fill=0,stroke=1); c.setDash()
            csz=6
            for cx_,cy_ in [(mg,mg),(w-mg,mg),(mg,h-mg),(w-mg,h-mg)]:
                c.setFillColor(colors.HexColor('#2C3E50'))
                c.rect(cx_-csz/2,cy_-csz/2,csz,csz,fill=1,stroke=0)
            lx=w/2; ly=h*0.62; bsz=12; gap=1.5; n=3
            total=(bsz+gap)*n-gap; ox_b=lx-total/2; oy_b=ly-total/2
            for row in range(n):
                for col in range(n):
                    dark=(row+col)%2==1
                    c.setFillColor(colors.HexColor('#2C3E50') if dark else colors.HexColor('#AABBCC'))
                    c.setStrokeColor(colors.HexColor('#2C3E50')); c.setLineWidth(0.3)
                    c.rect(ox_b+col*(bsz+gap),oy_b+row*(bsz+gap),bsz,bsz,fill=1,stroke=1)
            c.setFont('Helvetica-Bold',22); c.setFillColor(colors.HexColor('#2C3E50'))
            c.drawCentredString(lx,ly-total/2-26,'FZA')
            c.setFont('Helvetica',8); c.setFillColor(colors.HexColor('#7F8C8D'))
            c.drawCentredString(lx,ly-total/2-37,'Chess Database')
            sep_y=ly-total/2-48
            c.setStrokeColor(colors.HexColor('#AABBCC')); c.setLineWidth(0.8)
            c.line(w*0.25,sep_y,w*0.75,sep_y)
            if self.title:
                words=self.title.split(); lines_t=['']; max_w=w-4*mg
                for wd in words:
                    test=lines_t[-1]+(' ' if lines_t[-1] else '')+wd
                    if c.stringWidth(test,'Helvetica-Bold',26)<max_w: lines_t[-1]=test
                    else: lines_t.append(wd)
                ln_h=32; ty=h*0.38+(len(lines_t)-1)*ln_h/2
                c.setFont('Helvetica-Bold',26); c.setFillColor(colors.HexColor('#1A2530'))
                for li,lt in enumerate(lines_t): c.drawCentredString(lx,ty-li*ln_h,lt)
                if self.n_games>1:
                    c.setFont('Helvetica',10); c.setFillColor(colors.HexColor('#888888'))
                    c.drawCentredString(lx,ty-(len(lines_t))*ln_h,
                        '{} seções e exemplos'.format(self.n_games) if _book_index else '{} partidas'.format(self.n_games))
            if self.author:
                c.setFont('Helvetica',12); c.setFillColor(colors.HexColor('#555555'))
                c.drawRightString(w-mg-0.6*cm,mg+0.9*cm,self.author)

    # ── Âncora para hiperlinks ───────────────────────────────────────
    class _Anchor(Flowable):
        def __init__(self,name,title=None,level=1):
            Flowable.__init__(self); self.name=name; self.width=0; self.height=0
            self.title=title; self.level=level; self.keepWithNext=1
        def draw(self):
            self.canv.bookmarkHorizontal(self.name,0,0)
            if self.title:
                self.canv.addOutlineEntry(self.title,self.name,level=self.level,closed=False)

    class _BookDoc(BaseDocTemplate):
        def afterFlowable(self,flowable):
            if isinstance(flowable,_Anchor) and flowable.title:
                self.notify('TOCEntry',(flowable.level,_html.escape(flowable.title),
                                       self.page,flowable.name))

    # ── ECO → nome em português ─────────────────────────────────────
    _ECO_PT = {
        'A00':'Irregulares','A01':'Larsen','A02':'Ataque Bird','A03':'Ataque Bird',
        'A04':'Reti','A05':'Reti','A06':'Reti','A07':'Reti (Sistema Italiano)',
        'A08':'Reti','A09':'Reti','A10':'Inglesa','A11':'Inglesa (Eslava)',
        'A12':'Inglesa (Londres)','A13':'Inglesa','A14':'Inglesa','A15':'Inglesa',
        'A16':'Inglesa','A17':'Inglesa','A18':'Inglesa (Mikenas)','A19':'Inglesa (Mikenas)',
        'A20':'Inglesa (1...e5)','A25':'Inglesa (Siciliana Invertida)',
        'A30':'Inglesa (Simétrica)','A40':'Defesa Moderna','A41':'Defesa Moderna',
        'A43':'Benoni Antigo','A45':'Ataque Trompowsky','A46':'Sistema Londres',
        'A47':'Índia da Dama','A50':'Índia do Rei','A51':'Defesa Budapest',
        'A52':'Defesa Budapest (Rubinstein)','A53':'Velha Índia','A54':'Velha Índia',
        'A56':'Benoni Tcheco','A57':'Contra-Gambito Benko','A58':'Gambito Benko Aceito',
        'A60':'Benoni Moderno','A65':'Benoni','A70':'Benoni Clássico',
        'A80':'Holandesa','A82':'Holandesa (Gambito Staunton)',
        'A85':'Holandesa','A88':'Holandesa (Leningrado)','A90':'Holandesa (Stonewall)',
        'A96':'Holandesa (Clássica)',
        'B00':'Defesas Irregulares','B01':'Defesa Escandinava','B02':'Defesa Alekhine',
        'B03':'Defesa Alekhine','B04':'Defesa Alekhine (Moderna)',
        'B06':'Defesa Moderna','B07':'Defesa Pirca','B08':'Defesa Pirca (Clássica)',
        'B09':'Defesa Pirca (Ataque Austríaco)','B10':'Defesa Caro-Kann',
        'B11':'Caro-Kann (Dois Cavalos)','B12':'Caro-Kann (Avanço)',
        'B13':'Caro-Kann (Troca)','B14':'Caro-Kann (Panov)','B15':'Caro-Kann',
        'B16':'Caro-Kann (Bronstein-Larsen)','B17':'Caro-Kann (Smyslov)',
        'B18':'Caro-Kann (Clássica)','B19':'Caro-Kann (Clássica)',
        'B20':'Defesa Siciliana','B21':'Siciliana (Grand Prix/Smith-Morra)',
        'B22':'Siciliana (Alapin)','B23':'Siciliana Fechada',
        'B27':'Siciliana','B29':'Siciliana (Nimzovitch)','B30':'Siciliana',
        'B31':'Siciliana (Rossolimo)','B33':'Siciliana (Pelikan/Sveshnikov)',
        'B36':'Siciliana (Maróczy)','B40':'Siciliana','B41':'Siciliana (Kan)',
        'B42':'Siciliana (Kan)','B43':'Siciliana (Kan)',
        'B44':'Siciliana (Taimanov)','B45':'Siciliana (Taimanov)',
        'B46':'Siciliana (Taimanov)','B47':'Siciliana (Taimanov)',
        'B48':'Siciliana (Taimanov)','B50':'Siciliana',
        'B51':'Siciliana (Moscou)','B52':'Siciliana (Moscou)',
        'B57':'Siciliana (Clássica)','B58':'Siciliana (Boleslavsky)',
        'B60':'Siciliana (Richter-Rauzer)','B62':'Siciliana (Richter-Rauzer)',
        'B70':'Siciliana Dragão','B72':'Siciliana Dragão',
        'B73':'Siciliana Dragão (Clássica)','B74':'Siciliana Dragão (Clássica)',
        'B75':'Siciliana Dragão (Iugoslava)','B76':'Siciliana Dragão (Iugoslava)',
        'B77':'Siciliana Dragão (Iugoslava)','B78':'Siciliana Dragão (Iugoslava)',
        'B80':'Siciliana Scheveningen','B81':'Siciliana Scheveningen (Keres)',
        'B85':'Siciliana Scheveningen','B86':'Siciliana (Sozin)',
        'B90':'Siciliana Najdorf','B91':'Siciliana Najdorf','B92':'Siciliana Najdorf',
        'B93':'Siciliana Najdorf','B94':'Siciliana Najdorf','B95':'Siciliana Najdorf',
        'B96':'Siciliana Najdorf (Veneno)','B97':'Siciliana Najdorf',
        'B98':'Siciliana Najdorf','B99':'Siciliana Najdorf',
        'C00':'Defesa Francesa','C01':'Francesa (Troca)','C02':'Francesa (Avanço)',
        'C03':'Francesa (Tarrasch)','C05':'Francesa (Tarrasch)',
        'C10':'Francesa (Rubinstein)','C11':'Francesa (Clássica)',
        'C12':'Francesa (MacCutcheon)','C14':'Francesa (Clássica)',
        'C15':'Francesa (Winawer)','C18':'Francesa (Winawer)',
        'C20':'Abertura do Rei','C21':'Gambito do Centro','C22':'Jogo do Centro',
        'C25':'Gambito de Viena','C26':'Partida de Viena',
        'C30':'Gambito do Rei','C31':'Gambito do Rei (Falkbeer)',
        'C33':'Gambito do Rei Aceito','C37':'Gambito do Rei (Muzio)',
        'C39':'Gambito do Rei (Kieseritzky)','C41':'Defesa Philidor',
        'C42':'Partida Russa (Petrov)','C44':'Abertura Escocesa','C45':'Partida Escocesa',
        'C46':'Três Cavalos','C47':'Quatro Cavalos','C48':'Quatro Cavalos',
        'C50':'Giuoco Piano','C51':'Gambito Evans','C53':'Giuoco Piano',
        'C55':'Italiana (Dois Cavalos)','C57':'Italiana (Dois Cavalos)',
        'C60':'Ruy Lopez','C63':'Ruy Lopez (Schliemann)','C64':'Ruy Lopez (Clássica)',
        'C65':'Ruy Lopez (Berlim)','C67':'Ruy Lopez (Berlim — Final)',
        'C68':'Ruy Lopez (Troca)','C70':'Ruy Lopez (Moderna)',
        'C78':'Ruy Lopez (Arkhangelsk)','C80':'Ruy Lopez (Ruy Aberto)',
        'C84':'Ruy Lopez (Fechado)','C88':'Ruy Lopez (Anti-Marshall)',
        'C89':'Ruy Lopez (Marshall)','C90':'Ruy Lopez (Fechado)',
        'C94':'Ruy Lopez (Breyer)','C96':'Ruy Lopez (Chigorin)',
        'D00':'Gambito da Dama','D01':'Sistema Veresov','D02':'Abertura da Dama',
        'D03':'Sistema Torre','D05':'Sistema Colle','D07':'Gambito da Dama (Chigorin)',
        'D08':'Gambito Albin','D10':'Gambito da Dama (Caro-Kann)',
        'D11':'Sistema Slav','D12':'Sistema Slav','D13':'Sistema Slav',
        'D14':'Sistema Slav (Troca)','D15':'Sistema Slav',
        'D18':'Sistema Slav (Holandesa)','D20':'Gambito da Dama Aceito',
        'D27':'GDA (Clássica)','D30':'Gambito da Dama Recusado',
        'D31':'GDR (Semi-Eslava)','D32':'GDR (Tarrasch)','D35':'Gambito da Dama Recusado',
        'D36':'GDR (Troca)','D38':'GDR (Ragozin)','D40':'GDR (Semi-Tarrasch)',
        'D43':'Semi-Eslava','D44':'Semi-Eslava (Anti-Meran)',
        'D47':'Semi-Eslava (Meran)','D50':'GDR (Defesa Tartakower)',
        'D51':'GDR (Cambridge Springs)','D55':'GDR (Lasker)',
        'D58':'GDR (Tartakower)','D60':'GDR (Ortodoxa)','D67':'GDR (Capablanca)',
        'D70':'Defesa Grünfeld','D71':'Defesa Grünfeld','D80':'Defesa Grünfeld',
        'D82':'Grünfeld (Brinckmann)','D85':'Grünfeld (Troca)',
        'D87':'Grünfeld (Spassky)','D90':'Grünfeld (Taimanov)',
        'D96':'Grünfeld (Sistema Russo)','D97':'Grünfeld (Sistema Russo)',
        'E00':'Índia da Dama','E01':'Catalan','E02':'Catalan Aberta',
        'E06':'Catalan Fechada','E11':'Defesa Bogo-Índia',
        'E12':'Índia da Dama (Londres)','E15':'Índia da Dama (Fiancheto)',
        'E20':'Defesa Nimzo-Índia','E22':'Nimzo-Índia (Zurich)',
        'E24':'Nimzo-Índia (Sämisch)','E30':'Nimzo-Índia (Leningrad)',
        'E32':'Nimzo-Índia (Clássica)','E40':'Defesa Nimzo-Índia',
        'E42':'Nimzo-Índia (Rubinstein)','E43':'Nimzo-Índia (Fischer)',
        'E46':'Nimzo-Índia (Reshevsky)','E60':'Defesa Índia do Rei',
        'E62':'Índia do Rei (Fiancheto)','E70':'Defesa Índia do Rei',
        'E71':'Índia do Rei (Averbakh)','E76':'Índia do Rei (Quatro Peões)',
        'E80':'Índia do Rei (Sämisch)','E90':'Defesa Índia do Rei',
        'E91':'Índia do Rei (Clássica)','E92':'Índia do Rei (Geller)',
        'E97':'Índia do Rei (Mar del Plata)',
    }
    def _eco_nome(code):
        if not code: return ''
        return _ECO_PT.get(code[:3], code)

    def _fmt_date(d):
        m = re.match(r'^(\d{4})\.(\d{2})\.(\d{2})$', d)
        return '{}/{}/{}'.format(m.group(3), m.group(2), m.group(1)) if m else d

    # ── Estilos ─────────────────────────────────────────────────────
    def S(name,**kw):
        base=dict(fontName=F_BODY,fontSize=11.5,leading=15.5,
                  alignment=TA_JUSTIFY,spaceAfter=0,spaceBefore=0)
        base.update(kw); return ParagraphStyle(name,**base)

    sEvent  =S('Ev',fontName=F_BODY,fontSize=10,leading=13,alignment=TA_CENTER,textColor=colors.HexColor('#555555'))
    sOpening=S('Op',fontName=F_ITAL,fontSize=10,leading=13,alignment=TA_CENTER,textColor=colors.HexColor('#555555'))
    sWhite  =S('Wh',fontName=F_BOLD,fontSize=14,leading=17,alignment=TA_CENTER,spaceAfter=1)
    sBlack  =S('Bl',fontName=F_BOLD,fontSize=14,leading=17,alignment=TA_CENTER,spaceAfter=3)
    sDate   =S('Dt',fontName=F_ITAL,fontSize=9.5,leading=12,alignment=TA_CENTER,textColor=colors.HexColor('#666666'),spaceAfter=5)
    sIntro  =S('In',fontName=F_ITAL,fontSize=11,leading=15,textColor=colors.HexColor('#222244'),spaceAfter=5)
    sMoves  =S('Mo',fontName=F_BOLD,fontSize=12,leading=16,alignment=TA_LEFT,spaceAfter=1,spaceBefore=2)
    sComment=S('Co',fontName=F_BODY,fontSize=11,leading=15,textColor=colors.HexColor('#0D47A1'),leftIndent=3,rightIndent=3,spaceAfter=3,spaceBefore=1,alignment=TA_LEFT)
    sVariant=S('Va',fontName=F_BODY,fontSize=11,leading=15,textColor=colors.HexColor('#1B5E20'),leftIndent=10,spaceAfter=2,backColor=colors.HexColor('#F1F8E9'),borderColor=colors.HexColor('#A5D6A7'),borderWidth=0.5,borderPadding=3,alignment=TA_LEFT)
    sCaption=S('Ca',fontName=F_ITAL,fontSize=9.5,leading=12,alignment=TA_CENTER,textColor=colors.HexColor('#444444'),spaceAfter=3)
    sResult =S('Re',fontName=F_BOLD,fontSize=13,leading=17,alignment=TA_CENTER,spaceBefore=6)
    sProse=S('Prose',fontName=F_BODY,fontSize=11,leading=15,alignment=TA_LEFT,
             textColor=colors.HexColor('#222244'),spaceAfter=6,allowWidows=0,allowOrphans=0)
    sSubhead=S('Subhead',fontName=F_BOLD,fontSize=11,leading=15,alignment=TA_LEFT,
               textColor=colors.HexColor('#243F35'),spaceBefore=5,spaceAfter=5,keepWithNext=1)
    sChapter=S('Chapter',fontName=F_BOLD,fontSize=12,leading=16,alignment=TA_LEFT,
               textColor=colors.HexColor('#243F35'),spaceBefore=9,spaceAfter=6,keepWithNext=1)
    for style in (sEvent,sOpening,sWhite,sBlack): style.keepWithNext=1

    # ── Diagramas ───────────────────────────────────────────────────
    class AlphaDiagram(Flowable):
        def __init__(self,board,sq=SQ,alpha_map=None,font_name='ChessAlpha'):
            super().__init__(); self.board=board; self.sq=sq
            self.alpha_map=alpha_map; self.font_name=font_name
            self.width=sq*8+16; self.height=sq*8+16
        def draw(self):
            c=self.canv; sq=self.sq; ox=12; oy=7
            c.setStrokeColor(colors.black); c.setLineWidth(1.5)
            c.rect(ox-1,oy-1,sq*8+2,sq*8+2)
            for r in range(8):
                for col in range(8):
                    dark=(r+col)%2==1; piece=self.board.get((col,r))
                    x=ox+col*sq; y=oy+(7-r)*sq
                    cp_pair=self.alpha_map.get(piece,self.alpha_map[None])
                    cp=cp_pair[1] if dark else cp_pair[0]
                    if cp is None:
                        c.setFillColor(colors.white); c.setStrokeColor(colors.black)
                        c.setLineWidth(0.25); c.rect(x,y,sq,sq,fill=1,stroke=1)
                    else:
                        c.setFont(self.font_name,sq); c.setFillColor(colors.black)
                        c.drawString(x,y+sq*0.05,chr(cp))
                        c.setStrokeColor(colors.black); c.setLineWidth(0.25)
                        c.setFillColor(colors.transparent); c.rect(x,y,sq,sq,fill=0,stroke=1)
            c.setFont('Helvetica',5.5); c.setFillColor(colors.black)
            for i in range(8):
                c.drawCentredString(ox+i*sq+sq/2,oy-6,chr(ord('a')+i))
                c.drawRightString(ox-3,oy+(7-i)*sq+sq/2-2,str(8-i))
            _draw_visual_marks(c,sq,ox,oy,getattr(self,'arrows',None),getattr(self,'squares',None))

    class HatchDiagram(Flowable):
        PIECE_UNI={'K':'♔','Q':'♕','R':'♖','B':'♗','N':'♘','P':'♙',
                   'k':'♚','q':'♛','r':'♜','b':'♝','n':'♞','p':'♟'}
        def __init__(self,board,sq=20,piece_font=None):
            super().__init__(); self.board=board; self.sq=sq
            self.piece_font=piece_font; self.width=sq*8+14; self.height=sq*8+14
        def draw(self):
            c=self.canv; sq=self.sq; ox=8; oy=6
            c.setStrokeColor(colors.black); c.setLineWidth(1.5)
            c.rect(ox-1,oy-1,sq*8+2,sq*8+2)
            for r in range(8):
                for col in range(8):
                    x=ox+col*sq; y=oy+(7-r)*sq; dark=(r+col)%2==1
                    c.setFillColor(colors.HexColor('#B58863') if dark else colors.HexColor('#F0D9B5'))
                    c.setStrokeColor(colors.HexColor('#888888')); c.setLineWidth(0.2)
                    c.rect(x,y,sq,sq,fill=1,stroke=1)
                    piece=self.board.get((col,r))
                    if not piece: continue
                    sym=self.PIECE_UNI.get(piece.lower(),piece); is_wp=piece.isupper()
                    cx2=x+sq/2; cy2=y+sq*0.1
                    if self.piece_font:
                        fs=sq*0.72; c.setFont(self.piece_font,fs)
                        oc=colors.HexColor('#111111') if is_wp else colors.HexColor('#CCCCCC')
                        fc=colors.white if is_wp else colors.HexColor('#111111')
                        c.setFillColor(oc)
                        for dx,dy in ((1.2,1.2),(1.2,-1.2),(-1.2,1.2),(-1.2,-1.2),
                                      (1.2,0),(-1.2,0),(0,1.2),(0,-1.2)):
                            c.drawCentredString(cx2+dx,cy2+dy,sym)
                        c.setFillColor(fc); c.drawCentredString(cx2,cy2,sym)
                    else:
                        letter=piece.upper(); fs2=sq*0.5; c.setFont('Helvetica-Bold',fs2)
                        c.setFillColor(colors.black); c.drawCentredString(cx2+0.5,cy2-0.5,letter)
                        c.setFillColor(colors.white if is_wp else colors.HexColor('#222222'))
                        c.drawCentredString(cx2,cy2,letter)
            c.setFont('Helvetica',5.5); c.setFillColor(colors.black)
            for i in range(8):
                c.drawCentredString(ox+i*sq+sq/2,oy-6,chr(ord('a')+i))
                c.drawRightString(ox-3,oy+(7-i)*sq+sq/2-2,str(8-i))
            _draw_visual_marks(c,sq,ox,oy,getattr(self,'arrows',None),getattr(self,'squares',None))

    # ── Diagrama com peças SVG (Merida/etc.) ────────────────────────────────────
    class SvgPieceDiagram(Flowable):
        def __init__(self, board, set_id, sq=24):
            super().__init__(); self.board=board; self.set_id=set_id; self.sq=sq
            self.width=sq*8+14; self.height=sq*8+14
        def draw(self):
            from reportlab.lib.utils import ImageReader
            import io as _bio
            c=self.canv; sq=self.sq; ox=8; oy=6
            c.setStrokeColor(colors.black); c.setLineWidth(1.5)
            c.rect(ox-1,oy-1,sq*8+2,sq*8+2)
            for r in range(8):
                for col in range(8):
                    x=ox+col*sq; y=oy+(7-r)*sq; dark=(r+col)%2==1
                    c.setFillColor(colors.HexColor('#487568') if dark else colors.HexColor('#E7EEE5'))
                    c.setStrokeColor(colors.HexColor('#888888')); c.setLineWidth(0.2)
                    c.rect(x,y,sq,sq,fill=1,stroke=1)
                    # Fine, deterministic marble veins, clipped to each square.
                    c.saveState()
                    clip=c.beginPath(); clip.rect(x,y,sq,sq)
                    c.clipPath(clip,stroke=0,fill=0)
                    c.setStrokeColor(colors.HexColor('#557F72') if dark else colors.HexColor('#DAE4DB'))
                    c.setLineWidth(0.22)
                    for vein in range(3):
                        p=c.beginPath()
                        for step in range(17):
                            u=step/16
                            yy=y+(vein/3+0.16*u+0.045*math.sin(u*9+r+col+vein))*sq
                            if step==0: p.moveTo(x,yy)
                            else: p.lineTo(x+u*sq,yy)
                        c.drawPath(p,stroke=1,fill=0)
                    c.restoreState()
                    piece=self.board.get((col,r))
                    if not piece: continue
                    key=(piece,self.set_id,sq)
                    if key not in _pdf_piece_images:
                        png=_piece_to_png_bytes(piece,self.set_id,sq*4)
                        _pdf_piece_images[key]=ImageReader(_bio.BytesIO(png)) if png else None
                    if _pdf_piece_images[key]:
                        c.drawImage(_pdf_piece_images[key],x,y,sq,sq,mask='auto')
                    else:
                        sym=HatchDiagram.PIECE_UNI.get(piece.lower(),piece)
                        is_wp=piece.isupper()
                        cx2=x+sq/2; cy2=y+sq*0.1; fs=sq*0.72
                        c.setFont('Helvetica-Bold',fs)
                        c.setFillColor(colors.HexColor('#111111') if is_wp else colors.HexColor('#CCCCCC'))
                        c.drawCentredString(cx2,cy2,sym)
                        c.setFillColor(colors.white if is_wp else colors.HexColor('#111111'))
                        c.drawCentredString(cx2,cy2,sym)
            c.setFont('Helvetica',5.5); c.setFillColor(colors.black)
            for i in range(8):
                c.drawCentredString(ox+i*sq+sq/2,oy-6,chr(ord('a')+i))
                c.drawRightString(ox-3,oy+(7-i)*sq+sq/2-2,str(8-i))
            _draw_visual_marks(c,sq,ox,oy,getattr(self,'arrows',None),getattr(self,'squares',None))

    _MARK_COLOR={'G':'#2E7D32','Y':'#F9A825','R':'#C62828','B':'#1565C0'}
    def _extract_visual_marks(txt):
        arrows=[]; squares=[]
        for raw in re.findall(r'\[%cal\s+([^\]]+)\]',txt or ''):
            for item in raw.split(','):
                m=re.fullmatch(r'([A-Za-z])([a-h][1-8])([a-h][1-8])',item.strip())
                if m: arrows.append((m.group(2),m.group(3),_MARK_COLOR.get(m.group(1).upper(),'#2E7D32')))
        for raw in re.findall(r'\[%csl\s+([^\]]+)\]',txt or ''):
            for item in raw.split(','):
                m=re.fullmatch(r'([A-Za-z])([a-h][1-8])',item.strip())
                if m: squares.append((m.group(2),_MARK_COLOR.get(m.group(1).upper(),'#2E7D32')))
        return arrows,squares

    def _draw_visual_marks(c,sq,ox,oy,arrows,squares):
        def xy(s): return ox+(ord(s[0])-97)*sq, oy+(int(s[1])-1)*sq
        try: c.setFillAlpha(0.28)
        except Exception: pass
        for s,color in squares or []:
            x,y=xy(s); c.setFillColor(colors.HexColor(color)); c.setStrokeColor(colors.HexColor(color)); c.rect(x+1,y+1,sq-2,sq-2,fill=1,stroke=1)
        try: c.setFillAlpha(1)
        except Exception: pass
        for a,b,color in arrows or []:
            x1,y1=xy(a); x2,y2=xy(b); x1+=sq/2; y1+=sq/2; x2+=sq/2; y2+=sq/2
            c.setStrokeColor(colors.HexColor(color)); c.setFillColor(colors.HexColor(color)); c.setLineWidth(2.2)
            c.line(x1,y1,x2,y2)
            ang=math.atan2(y2-y1,x2-x1); ah=6
            p=c.beginPath(); p.moveTo(x2,y2); p.lineTo(x2-ah*math.cos(ang-0.45),y2-ah*math.sin(ang-0.45)); p.lineTo(x2-ah*math.cos(ang+0.45),y2-ah*math.sin(ang+0.45)); p.close(); c.drawPath(p,fill=1,stroke=0)

    def make_diagram(board,arrows=None,squares=None):
        bd={k:v for k,v in board.items()} if isinstance(list(board.keys())[0] if board else '',tuple) else {}
        for k,v in board.items():
            if isinstance(k,tuple): bd[k]=v
            else: bd[(ord(k[0])-ord('a'),int(k[1])-1)]=v
        if piece_set != 'modern':
            d=SvgPieceDiagram(bd,piece_set,sq=24)
            d.arrows,d.squares=arrows,squares; return d
        if colored_diag:
            d=HatchDiagram(bd,sq=20,piece_font=PIECE_FONT)
        elif has_alpha: d=AlphaDiagram(bd,sq=SQ,alpha_map=ALPHA,font_name='ChessAlpha')
        else: d=HatchDiagram(bd,sq=20,piece_font=PIECE_FONT)
        d.arrows,d.squares=arrows,squares; return d

    # ── Helpers de comentário ────────────────────────────────────────
    def process_comment(txt):
        if not txt: return ''
        txt=_clean_hidden(txt); txt=txt.replace('[D]','').replace('[#]','').replace('%#%','').strip()
        txt=txt.replace('\r','')
        txt=re.sub(r'\n\s*\n','<PARA>',txt)
        txt=re.sub(r'\n\s*',' ',txt)
        out=_nags_to_html(txt, _html.escape, PIECE_FONT)
        return out.replace('&lt;PARA&gt;','<br/><br/>')

    _FIG={'K':'♔','Q':'♕','R':'♖','B':'♗','N':'♘'}
    def san_to_fig(san):
        if not san or not PIECE_FONT or san[0] not in _FIG: return san
        return '<font name="{}">{}</font>{}'.format(PIECE_FONT,_FIG[san[0]],san[1:])

    def fig_raw_pgn(text):
        """Aplica san_to_fig a cada lance em texto PGN cru, escapando o resto."""
        out = []
        for tok in text.split():
            m = re.match(r'^(\d+\.+)(.*)', tok)
            if m:
                out.append(_html.escape(m.group(1)) + (san_to_fig(m.group(2)) if m.group(2) else ''))
            elif tok and tok[0] in 'KQRBNabcdefgh':
                out.append(san_to_fig(tok))
            else:
                out.append(_nags_to_html(tok, _html.escape, PIECE_FONT))
        return ' '.join(out)

    def format_vcmt(text):
        if not text: return ''
        text=_clean_hidden(text)
        result=[]; i=0; n=len(text)
        while i<n:
            ch=text[i]
            if ch=='(':
                depth=1; j=i+1
                while j<n and depth>0:
                    if text[j]=='(': depth+=1
                    elif text[j]==')': depth-=1
                    j+=1
                sv=text[i+1:j-1].strip().replace('{','').replace('}','')
                if sv: result.append('<font color="#B71C1C">{}</font>'.format(fig_raw_pgn(sv)))
                i=j if j>i else i+1
            elif ch in '{}': i+=1
            elif ch==')': i+=1
            else:
                j=i
                while j<n and text[j] not in '(){}': j+=1
                plain=text[i:j].strip()
                if plain: result.append(_nags_to_html(plain, _html.escape, PIECE_FONT))
                i=j if j>i else i+1
        return ' '.join(r for r in result if r)

    # ── Coleta cabeçalhos ────────────────────────────────────────────
    # ── Story: capa ──────────────────────────────────────────────────
    story=[]
    story.append(NextPageTemplate('singlecol'))
    story.append(CoverPage(book_title,book_author,len(games_pgn),PAGE_W,PAGE_H))
    story.append(PageBreak())

    _chapter_state={'key':None,'count':0}
    def _add_chapter(title):
        m=re.search(r'cap[ií]tulo\s+([IVXLCDM]+)\b',title,re.I)
        key=m.group(1).upper() if m else title
        if key==_chapter_state['key']: return
        _chapter_state['key']=key
        _chapter_state['count']+=1
        story.append(_Anchor('chapter_{}'.format(_chapter_state['count']),title,0))

    def append_prose(text,style):
        # Only existing blank lines establish paragraphs. Soft line wraps do not.
        blocks=re.split(r'\n[ \t]*\n+',text.replace('\r',''))
        for block in blocks:
            rendered=process_comment(block)
            if not rendered: continue
            plain=' '.join(_clean_hidden(block).split())
            heading=re.sub(r'^\[página PDF [^\]]+\]\s*','',plain,flags=re.I)
            is_chapter=bool(re.match(r'^CAP[IÍ]TULO\s+[IVXLCDM]+\b',heading,re.I)) and len(heading)<160
            is_heading=(len(blocks)>1 and len(heading)<100 and
                        ((heading.isupper() and any(c.isalpha() for c in heading)) or
                         re.match(r'^(?:[IVXLCDM]+|\d+)\s+[—–-]\s+\D',heading) or
                         re.fullmatch(r'(?:O|A|Os|As)\s+(?:Peão|Peões|Cavalo|Cavalos|Bispo|Bispos|Torre|Torres|Dama|Damas|Rei|Reis)',heading)))
            if is_chapter:
                if _book_index: _add_chapter(heading)
                story.append(Paragraph(_html.escape(heading),sChapter))
            else:
                story.append(Paragraph(rendered,sSubhead if is_heading else style))

    # ── Índice de Partidas ───────────────────────────────────────────
    sIdx =ParagraphStyle('idx_t',fontName=F_BOLD,fontSize=13,leading=17,
                         alignment=TA_CENTER,spaceBefore=0,spaceAfter=8)
    sLnk =ParagraphStyle('idx_l',fontName=F_BODY,fontSize=8,leading=10,
                         textColor=colors.HexColor('#1A73E8'))
    sCell=ParagraphStyle('idx_c',fontName=F_BODY,fontSize=8,leading=10)
    sHdr =ParagraphStyle('idx_h',fontName=F_BOLD,fontSize=9,leading=11)

    if len(games_pgn)>1 and _book_index:
        story.append(Paragraph('Sumário por capítulos e assuntos',sIdx))
        story.append(Paragraph('Os números à direita indicam as páginas desta edição. '
            'Clique no assunto para ir ao conteúdo. Assuntos consecutivos iguais aparecem uma única vez.',sProse))
        story.append(Paragraph('Os diagramas identificados no PGN conservam sua numeração original. '
            'As posições acrescentadas pelo exportador usam a legenda “Posição após…”.',sProse))
        toc=TableOfContents()
        toc.levelStyles=[
            ParagraphStyle('toc_chapter',fontName=F_BOLD,fontSize=11,leading=15,
                           spaceBefore=8,spaceAfter=4,keepWithNext=1),
            ParagraphStyle('toc_subject',fontName=F_BODY,fontSize=10,leading=14,
                           leftIndent=12,firstLineIndent=0,rightIndent=30,spaceAfter=2)]
        toc.dotsMinLevel=0
        story.append(toc)
        story.append(NextPageTemplate('twocol'))
        story.append(PageBreak())

    if len(games_pgn)>1 and not _book_index:
        story.append(Paragraph('Índice de Partidas',sIdx))
        story.append(Spacer(1,6))
        tdata=[[Paragraph('<b>#</b>',sHdr),Paragraph('<b>Brancas</b>',sHdr),
                Paragraph('<b>Pretas</b>',sHdr),Paragraph('<b>Res</b>',sHdr),
                Paragraph('<b>ECO</b>',sHdr)]]
        for gn,hi in enumerate(_all_headers):
            anc='game_{}'.format(gn+1)
            tdata.append([
                Paragraph('<a href="#{}" color="#1A73E8"><b>{}</b></a>'.format(anc,gn+1),sLnk),
                Paragraph(_html.escape(str(hi.get('White','') or '')[:30] if hi.get('White') not in ('?','-') else ''),sCell),
                Paragraph(_html.escape(str(hi.get('Black','') or '')[:30] if hi.get('Black') not in ('?','-') else ''),sCell),
                Paragraph(_html.escape('' if hi.get('Result','*')=='*' else str(hi.get('Result','') or '')),sCell),
                Paragraph(_html.escape(hi.get('ECO','')),sCell),
            ])
        cw=[18,145,145,28,32]; tot=sum(cw)
        t=Table(tdata,colWidths=[w*(FULL_W/tot) for w in cw])
        t.setStyle(TableStyle([
            ('ROWBACKGROUNDS',(0,0),(-1,-1),[colors.HexColor('#F5F5F5'),colors.white]),
            ('LINEBELOW',(0,0),(-1,0),0.5,colors.HexColor('#AAAAAA')),
            ('VALIGN',(0,0),(-1,-1),'MIDDLE'),
            ('TOPPADDING',(0,0),(-1,-1),2),('BOTTOMPADDING',(0,0),(-1,-1),2),
            ('LEFTPADDING',(0,0),(-1,-1),3),('RIGHTPADDING',(0,0),(-1,-1),3),
        ]))
        story.append(t); story.append(Spacer(1,16))

        # Índice ECO
        eco_map={}
        for gn,hi in enumerate(_all_headers):
            eco=hi.get('ECO','').strip()
            if eco: eco_map.setdefault(eco,[]).append(gn+1)
        if eco_map:
            story.append(HRFlowable(width='100%',thickness=0.5,
                                    color=colors.HexColor('#AAAAAA'),spaceAfter=8))
            story.append(Paragraph('Índice de Aberturas (ECO)',sIdx))
            story.append(Spacer(1,6))
            sEco=ParagraphStyle('eco_r',fontName=F_BODY,fontSize=8,leading=11)
            sEcoL=ParagraphStyle('eco_l',fontName=F_BODY,fontSize=8,leading=11,
                                 textColor=colors.HexColor('#1A73E8'))
            eco_td=[[Paragraph('<b>ECO</b>',sHdr),
                     Paragraph('<b>Abertura</b>',sHdr),
                     Paragraph('<b>Partidas</b>',sHdr)]]
            for code in sorted(eco_map.keys()):
                nome=_eco_nome(code)
                links='  '.join('<a href="#game_{0}" color="#1A73E8">{0}</a>'.format(g)
                                for g in eco_map[code])
                eco_td.append([Paragraph(_html.escape(code),sEco),
                               Paragraph(_html.escape(nome),sEco),
                               Paragraph(links,sEcoL)])
            cw_eco=[28,180,max(10,FULL_W-28-180)]
            te=Table(eco_td,colWidths=cw_eco)
            te.setStyle(TableStyle([
                ('ROWBACKGROUNDS',(0,0),(-1,-1),[colors.HexColor('#F5F5F5'),colors.white]),
                ('LINEBELOW',(0,0),(-1,0),0.5,colors.HexColor('#AAAAAA')),
                ('VALIGN',(0,0),(-1,-1),'MIDDLE'),
                ('TOPPADDING',(0,0),(-1,-1),2),('BOTTOMPADDING',(0,0),(-1,-1),2),
            ('LEFTPADDING',(0,0),(-1,-1),3),('RIGHTPADDING',(0,0),(-1,-1),3),
            ]))
            story.append(te)
        story.append(NextPageTemplate('twocol'))
        story.append(PageBreak())

    # ── Loop de partidas ─────────────────────────────────────────────
    _last_index_title=None
    for game_num,pgn_text in enumerate(games_pgn):
        h,moves,result,intro,comments,variants,var_comments=_parsed_games[game_num]
        if not [m for m in moves if m not in ('Z0','*')]:
            moves=[]; result=''
        white=_header_text(h.get('White')); black=_header_text(h.get('Black'))
        event=_header_text(h.get('Event'))
        result=_header_text(h.get('Result',result)) if moves else ''
        opening=_header_text(h.get('Opening')) or _header_text(h.get('ECO'))
        annotator=_header_text(h.get('Annotator'))
        original_label=_original_diagram(h)
        if original_label and re.fullmatch(r'diagrama\s+\d+[a-z]?[.]?',annotator,re.I):
            annotator=''
        fen_hdr=h.get('FEN','').strip()
        is_custom_start=bool(fen_hdr and fen_hdr!=INIT_FEN)
        try: positions=build_positions(moves, fen_hdr or INIT_FEN)
        except Exception: positions=[]
        auto_diag_at=set()
        if auto_diag and len(moves)>=20:
            n_auto=len(moves)//20
            for seg in range(n_auto):
                s0=seg*20; s1=min(s0+20,len(moves))
                best_i,best_l=s0+15,-1
                for mi in range(s0,s1):
                    cl=len(comments.get(mi,''))
                    if cl>best_l: best_l=cl; best_i=mi
                best_i=max(best_i,s0+10); auto_diag_at.add(best_i)

        header_start=len(story)
        if _book_index:
            chapter=re.search(r'cap[ií]tulo\s+([IVXLCDM]+)\b',event,re.I)
            if chapter:
                chapter_title='Capítulo '+chapter.group(1).upper()
                if not re.fullmatch(r'cap[ií]tulo\s+[IVXLCDM]+',white,re.I):
                    chapter_title+=' - '+white if white else ''
                elif black:
                    chapter_title+=' - '+black
                _add_chapter(chapter_title)
            elif _chapter_state['key'] is None:
                _add_chapter('Textos introdutórios' if 'material inicial' in event.lower() else 'Textos e assuntos')
        title=_record_title(h,game_num+1)
        index_title=(_chapter_state['key'],title)
        show_in_index=_book_index and index_title!=_last_index_title
        story.append(_Anchor('game_{}'.format(game_num+1),title if show_in_index else None))
        _last_index_title=index_title
        if game_num>0:
            story.extend([Spacer(1,8),HRFlowable(width='100%',thickness=1.0,color=colors.HexColor('#777777')),
                          Spacer(1,3),HRFlowable(width='100%',thickness=1.0,color=colors.HexColor('#777777')),
                          Spacer(1,8)])
        if event:    story.append(Paragraph(_html.escape(event),sEvent))
        if opening:  story.append(Paragraph(_html.escape(opening),sOpening))
        if annotator:story.append(Paragraph(_html.escape('[{}]'.format(annotator)),sOpening))
        story.append(Spacer(1,4))
        if white: story.append(Paragraph(_html.escape(white),sWhite))
        if black: story.append(Paragraph(_html.escape(black),sBlack))
        story.append(HRFlowable(width='95%',thickness=1,color=colors.black,spaceAfter=3))
        story.append(Spacer(1,3))
        # Chain separator, metadata and title to the first content block.
        for flow in story[header_start:]: flow.keepWithNext=1

        intro_start=len(story)
        evp_vals,intro_clean=_extract_evp(intro)
        if evp_vals:
            evp_buf=_make_evp_image(evp_vals)
            if evp_buf:
                from reportlab.platypus import Image as _RLImg
                sChCap=ParagraphStyle('chcap',fontName=F_ITAL,fontSize=8.5,leading=11,
                    alignment=TA_CENTER,textColor=colors.HexColor('#555555'),spaceAfter=6)
                img=_RLImg(evp_buf,width=7*cm,height=4*cm)
                story.append(KeepTogether([Spacer(1,4),img,Spacer(1,2),
                    Paragraph('Gráfico de avaliação',sChCap)]))
        if intro_clean:
            append_prose(intro_clean,sProse if not moves else sIntro)
        story.append(Spacer(1,5))
        if is_custom_start:
            try:
                sb,_,_,_=fen_to_board(fen_hdr)
                intro_arrows,intro_squares=_extract_visual_marks(intro)
                diag=make_diagram(sb,intro_arrows,intro_squares)
                # A short diagram introduction belongs with its figure.
                if len(intro_clean.split())<=90 and not evp_vals:
                    for flow in story[intro_start:]: flow.keepWithNext=1
                diagram_flows=[Spacer(1,1),diag,Spacer(1,3),
                    Paragraph(_html.escape(original_label+' (original)' if original_label else 'Posição inicial'),sCaption)]
                for flow in diagram_flows[:-1]: flow.keepWithNext=1
                story.extend(diagram_flows)
                story.append(Spacer(1,6))
            except Exception: pass

        move_num=1; move_toks=[]
        def flush_moves(keep_next=False):
            if move_toks:
                flow=Paragraph(' '.join(move_toks),sMoves)
                flow.keepWithNext=int(keep_next)
                story.append(flow); move_toks.clear()

        for idx,san in enumerate(moves):
            is_white=(idx%2==0); cmt=comments.get(idx,'')
            arrows,squares=_extract_visual_marks(cmt)
            has_diag=('[D]' in cmt or '[#]' in cmt or '%#%' in cmt or arrows or squares) or idx in auto_diag_at
            cmt_clean=process_comment(cmt); san_f=san_to_fig(san)
            move_toks.append('{}.{}'.format(move_num,san_f) if is_white else san_f)
            _var_paragraphs=[]
            if idx in variants:
                for vi,vsans in enumerate(variants[idx]):
                    if not vsans: continue
                    vp=[]; vm=move_num; vw=is_white; vf=True
                    vc_intro=var_comments.get((idx,vi,-1),'')
                    if vc_intro: vp.append(format_vcmt(vc_intro))
                    for mi,vs in enumerate(vsans):
                        vs_f=san_to_fig(vs)
                        if vw or vf:
                            vp.append('{}{} {}'.format(vm,'.' if vw else '...',vs_f)); vf=False
                        else: vp.append(vs_f)
                        vc=var_comments.get((idx,vi,mi),'')
                        if vc: vp.append(format_vcmt(vc))
                        if not vw: vm+=1
                        vw=not vw
                    if vp: _var_paragraphs.append(' '.join(vp))
            if has_diag and idx+1<len(positions):
                flush_moves(keep_next=True); board_now=positions[idx+1]
                san_caption=({'K':'R','Q':'D','R':'T','B':'B','N':'C'}.get(san[:1],san[:1])+san[1:])
                mn_str='{}.{}'.format(move_num,san_caption) if is_white else '{}...{}'.format(move_num,san_caption)
                caption='Posição após {}'.format(mn_str)
                numbered=re.match(r'^\s*Diagrama\s+(\d+[a-z]?)\s*[:.-]',cmt,re.I)
                if numbered and any(tag in cmt for tag in ('[D]','[#]','%#%')):
                    caption='Diagrama {} (original)'.format(numbered.group(1))
                diag=make_diagram(board_now,arrows,squares)
                story.append(Spacer(1,5))
                story[-1].keepWithNext=1
                diagram_flows=[Spacer(1,1),diag,Spacer(1,3),
                    Paragraph(_html.escape(caption),sCaption)]
                for flow in diagram_flows[:-1]: flow.keepWithNext=1
                story.extend(diagram_flows)
                story.append(Spacer(1,6))
            if cmt_clean:
                flush_moves(); append_prose(cmt,sComment)
                if is_white and idx+1<len(moves): move_toks.append('{}...'.format(move_num))
            if _var_paragraphs:
                flush_moves()
                for vpar in _var_paragraphs: story.append(Paragraph(vpar,sVariant))
                if is_white and idx+1<len(moves): move_toks.append('{}...'.format(move_num))
            if not is_white: move_num+=1

        flush_moves(); story.append(Spacer(1,6))
        if result: story.append(Paragraph(_html.escape(result),sResult))

    # ── Templates de página ──────────────────────────────────────────
    def on_page(canvas,doc):
        canvas.saveState(); canvas.setFont('Helvetica',7)
        canvas.setFillColor(colors.HexColor('#888888'))
        canvas.drawCentredString(PAGE_W/2,M_BOT*0.4,str(doc.page))
        canvas.restoreState()

    doc=_BookDoc(path,pagesize=A4,
        leftMargin=M_SIDE,rightMargin=M_SIDE,topMargin=M_TOP,bottomMargin=M_BOT,
        title=book_title or 'FZA Chess Database',
        author=book_author or 'FZA Chess Database')

    def make_cover_pt(doc):
        f=Frame(0,0,PAGE_W,PAGE_H,id='cover',
                leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)
        return PageTemplate(id='cover',frames=[f],onPage=lambda c,d:None)

    def make_singlecol_pt(doc):
        col_h=PAGE_H-M_TOP-M_BOT
        f=Frame(M_SIDE,M_BOT,FULL_W,col_h,id='single',
                leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)
        return PageTemplate(id='singlecol',frames=[f],onPage=on_page)

    def make_twocol_pt(doc):
        col_h=PAGE_H-M_TOP-M_BOT
        fl=Frame(M_SIDE,M_BOT,COL_W,col_h,id='left',
                 leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)
        fr=Frame(M_SIDE+COL_W+GAP,M_BOT,COL_W,col_h,id='right',
                 leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)
        return PageTemplate(id='twocol',frames=[fl,fr],onPage=on_page)

    doc.addPageTemplates([make_cover_pt(doc),make_singlecol_pt(doc),make_twocol_pt(doc)])
    if _book_index and len(games_pgn)>1:
        doc.multiBuild(story)
    else:
        doc.build(story)


# ═══════════════════════════════════════════════════════════════════
# Exportação HTML interativa
# ═══════════════════════════════════════════════════════════════════
_HTML_TMPL_VIEWER = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title><<<PAGE_TITLE>>></title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:'Segoe UI',Arial,sans-serif;background:#F8F9FA;color:#202124;height:100vh;display:flex;flex-direction:column;overflow:hidden}
#hdr{background:#1A73E8;color:#fff;padding:8px 14px;display:flex;align-items:center;gap:10px;flex-shrink:0;min-height:40px}
#hdr-title{font-size:14px;font-weight:600;flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#hdr-author{font-size:11px;opacity:.85;white-space:nowrap}
#body{display:flex;flex:1;overflow:hidden}
#sidebar{width:204px;flex-shrink:0;background:#fff;border-right:1px solid #DADCE0;display:flex;flex-direction:column;overflow:hidden}
#sidebar.hidden{display:none}
#sb-title{padding:7px 10px;font-size:10px;font-weight:700;color:#5F6368;text-transform:uppercase;letter-spacing:.5px;border-bottom:1px solid #DADCE0;flex-shrink:0}
#game-list{overflow-y:auto;flex:1}
.gi{padding:7px 10px;cursor:pointer;border-bottom:1px solid #F1F3F4;transition:background .12s}
.gi:hover{background:#F1F3F4}.gi.active{background:#D2E3FC}
.gi-num{font-size:9px;color:#5F6368;margin-bottom:1px}
.gi-players{font-size:11px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#202124}
.gi.active .gi-players{color:#1A73E8}
.gi-meta{font-size:9px;color:#5F6368;margin-top:1px}
#main{flex:1;display:flex;gap:10px;padding:10px;overflow:hidden;min-width:0}
#bp{display:flex;flex-direction:column;gap:6px;flex-shrink:0}
.pbox{font-size:11px;font-weight:500;padding:4px 8px;background:#fff;border:1px solid #DADCE0;border-radius:4px;width:176px;text-align:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#board{display:grid;grid-template-columns:repeat(8,44px);grid-template-rows:repeat(8,44px);border:2px solid #2C3E50;cursor:default}
.sq{position:relative;display:flex;align-items:center;justify-content:center;width:44px;height:44px}
.sq.light{background-color:#F0D9B5;background-image:repeating-linear-gradient(11deg,transparent 0,transparent 5px,rgba(175,135,80,.16) 5px,rgba(175,135,80,.16) 6px,transparent 6px,transparent 13px,rgba(195,158,100,.11) 13px,rgba(195,158,100,.11) 14px),repeating-linear-gradient(-6deg,transparent 0,transparent 20px,rgba(155,115,65,.09) 20px,rgba(155,115,65,.09) 21.5px)}
.sq.dark{background-color:#B58863;background-image:repeating-linear-gradient(11deg,transparent 0,transparent 5px,rgba(80,48,18,.22) 5px,rgba(80,48,18,.22) 6px,transparent 6px,transparent 13px,rgba(100,62,25,.16) 13px,rgba(100,62,25,.16) 14px),repeating-linear-gradient(-6deg,transparent 0,transparent 20px,rgba(70,40,12,.12) 20px,rgba(70,40,12,.12) 21.5px)}
.sq.hl{background:#F6F669 !important;background-image:none !important}
.piece{font-size:30px;line-height:1;z-index:1;pointer-events:none}
.piece.wp{color:#fff;text-shadow:-1px -1px 0 #222,1px -1px 0 #222,-1px 1px 0 #222,1px 1px 0 #222,0 -1.5px 0 #222,0 1.5px 0 #222,-1.5px 0 0 #222,1.5px 0 0 #222}
.piece.bp{color:#111;text-shadow:-1px -1px 0 #999,1px -1px 0 #999,-1px 1px 0 #999,1px 1px 0 #999}
.rl{position:absolute;top:1px;left:2px;font-size:8px;font-weight:700;pointer-events:none}
.sq.light .rl{color:#B58863}.sq.dark .rl{color:#F0D9B5}
.fl{position:absolute;bottom:1px;right:2px;font-size:8px;font-weight:700;pointer-events:none}
.sq.light .fl{color:#B58863}.sq.dark .fl{color:#F0D9B5}
#ctrls{display:flex;gap:3px;justify-content:center}
.btn{background:#F1F3F4;border:1px solid #DADCE0;border-radius:4px;padding:4px 9px;cursor:pointer;font-size:13px;color:#202124;transition:background .12s;font-family:inherit}
.btn:hover{background:#E8EAED}.btn.acc{background:#1A73E8;color:#fff;border-color:#1A73E8}.btn.acc:hover{background:#1557B0}
#hint{font-size:9px;color:#9AA0A6;text-align:center;letter-spacing:.3px}
#mp{flex:1;display:flex;flex-direction:column;overflow:hidden;background:#fff;border:1px solid #DADCE0;border-radius:6px;min-width:0}
#gh{padding:6px 10px;border-bottom:1px solid #DADCE0;font-size:10px;color:#5F6368;flex-shrink:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#ml{flex:1;overflow-y:auto;padding:10px 12px;font-size:13px;line-height:2;word-break:break-word}
.mn{color:#9AA0A6;font-size:11px;margin-right:1px}
.mv{cursor:pointer;padding:2px 3px;border-radius:3px;transition:background .1s;display:inline}
.mv:hover{background:#E8EAED}.mv.active{background:#D2E3FC;color:#1A73E8;font-weight:600}
.mv.main{color:#202124}.mv.var{color:#5F6368;font-size:12px}
.cm{color:#137333;font-style:italic;font-size:12px;margin:0 4px}
.vb{color:#555;font-size:12px;background:#F8F9FA;border:1px solid #E8EAED;border-radius:3px;margin:0 2px;padding:0 2px;display:inline}
.intro{color:#555;font-style:italic;font-size:12px;margin-bottom:6px;display:block;border-left:3px solid #DADCE0;padding-left:8px}
.res{font-weight:700;color:#202124;margin-left:4px;font-size:13px}
#cb{padding:6px 10px;border-top:1px solid #DADCE0;font-size:12px;color:#137333;font-style:italic;flex-shrink:0}
</style>
</head>
<body>
<div id="hdr"><div id="hdr-title">FZA Chess Database</div><div id="hdr-author"></div></div>
<div id="body">
  <div id="sidebar">
    <div id="sb-title">Partidas</div>
    <div id="game-list"></div>
  </div>
  <div id="main">
    <div id="bp">
      <div class="pbox" id="pt">—</div>
      <div id="board"></div>
      <div class="pbox" id="pb">—</div>
      <div id="ctrls">
        <button class="btn" onclick="navFirst()" title="Início (Home)">⏮</button>
        <button class="btn" onclick="navPrev()" title="Anterior (←)">◀</button>
        <button class="btn" onclick="navNext()" title="Próximo (→)">▶</button>
        <button class="btn" onclick="navLast()" title="Fim (End)">⏭</button>
        <button class="btn acc" onclick="toggleFlip()" title="Virar (F)">⇅</button>
      </div>
      <div id="hint">← → Home End &nbsp;|&nbsp; F = virar</div>
    </div>
    <div id="mp">
      <div id="gh"></div>
      <div id="ml"></div>
      <div id="cb"></div>
    </div>
  </div>
</div>
<script>
const GAMES=/*<<<GAMES>>>*/;
const BOOK_TITLE=/*<<<BOOK_TITLE>>>*/;
const BOOK_AUTHOR=/*<<<BOOK_AUTHOR>>>*/;
const PIECE_SVGS=/*<<<PIECE_SVGS>>>*/;
const PU={'K':'♚','Q':'♛','R':'♜','B':'♝','N':'♞','P':'♟','k':'♚','q':'♛','r':'♜','b':'♝','n':'♞','p':'♟'};
let NM={},curId=0,gIdx=0,flipped=false,nc=0,seqIds=[];

function mk(p,t,c,tx){const e=document.createElement(t);if(c)e.className=c;if(tx!=null)e.textContent=tx;if(p)p.appendChild(e);return e;}

function buildMap(pg,pid){
  const id=nc++;
  NM[id]={id,parent:pid,fen:pg.fen,comment:pg.comment||'',san:pg.san||'',
           nag:pg.nag||'',mn:pg.move_num||0,white:pg.white!==false,children:[]};
  (pg.variations||[]).forEach((v,i)=>{const cid=buildMap(v,id);NM[id].children.push(cid);NM[cid].isMain=(i===0);});
  return id;
}

function getSeq(id){const s=[id];let n=NM[id];while(n.children.length){id=n.children[0];s.push(id);n=NM[id];}return s;}

function loadGame(idx){
  gIdx=idx;NM={};nc=0;
  const g=GAMES[idx];
  const rid=buildMap(g.root,-1);
  seqIds=getSeq(rid);curId=rid;
  renderHdrs(g.headers);
  renderMoveList(rid,g.headers.Result||'');
  renderBoard(NM[rid].fen,null);
  showCmt('');updSidebar();
}

function parseFen(fen){
  return fen.split(' ')[0].split('/').map(r=>{
    const row=[];for(const ch of r){if(ch>='1'&&ch<='8')for(let i=0;i<+ch;i++)row.push('');else row.push(ch);}return row;
  });
}

function renderBoard(fen,prevFen){
  const bd=parseFen(fen),prev=prevFen?parseFen(prevFen):null,chg=new Set();
  if(prev)for(let r=0;r<8;r++)for(let c=0;c<8;c++)if(bd[r][c]!==prev[r][c])chg.add(r+','+c);
  const el=document.getElementById('board');el.innerHTML='';
  for(let ri=0;ri<8;ri++){
    for(let ci=0;ci<8;ci++){
      const rank=flipped?7-ri:ri,file=flipped?7-ci:ci,piece=bd[rank][file];
      const dark=(rank+file)%2===1,hl=chg.has(rank+','+file);
      const sq=mk(el,'div','sq '+(dark?'dark':'light')+(hl?' hl':''));
      if(piece){
        if(PIECE_SVGS){
          const k=(piece===piece.toUpperCase()?'w':'b')+piece.toUpperCase();
          const img=document.createElement('img');img.src=PIECE_SVGS[k]||'';
          img.style.cssText='width:100%;height:100%;position:absolute;top:0;left:0;pointer-events:none;filter:drop-shadow(1px 1.5px 1px rgba(0,0,0,0.35))';
          sq.appendChild(img);
        } else {
          const wp=piece===piece.toUpperCase(),ns='http://www.w3.org/2000/svg';
          const sv=document.createElementNS(ns,'svg');sv.setAttribute('viewBox','0 0 44 44');
          sv.style.cssText='width:100%;height:100%;position:absolute;top:0;left:0;pointer-events:none;overflow:visible;filter:drop-shadow(1px 1.5px 1.5px rgba(0,0,0,'+(wp?'0.4':'0.2')+'))';
          const tx=document.createElementNS(ns,'text');
          tx.setAttribute('x','22');tx.setAttribute('y','38');tx.setAttribute('text-anchor','middle');
          tx.setAttribute('font-size','34');
          tx.setAttribute('font-family',"'Segoe UI Symbol','Noto Sans Symbols','Apple Symbols',sans-serif");
          tx.setAttribute('paint-order','stroke fill');
          tx.setAttribute('stroke',wp?'#111111':'#bbbbbb');
          tx.setAttribute('stroke-width',wp?'2.5':'1.8');
          tx.setAttribute('stroke-linejoin','round');
          tx.setAttribute('fill',wp?'#ffffff':'#111111');
          tx.textContent=PU[piece]||piece;sv.appendChild(tx);sq.appendChild(sv);
        }
      }
      if(ci===0){const r2=mk(sq,'span','rl');r2.textContent=flipped?ri+1:8-ri;}
      if(ri===7){const f2=mk(sq,'span','fl');f2.textContent=String.fromCharCode(97+(flipped?7-ci:ci));}
    }
  }
}

function fmtDt(d){const m=d.match(/^(\d{4})\.(\d{2})\.(\d{2})$/);return m?m[3]+'/'+m[2]+'/'+m[1]:d;}

function renderHdrs(h){
  const w=h.White||'?',bl=h.Black||'?',ev=h.Event||'',dt=h.Date||'',eco=h.ECO||'',res=h.Result||'';
  document.getElementById('pt').textContent=(flipped?w:bl)+' ('+(flipped?'Brancas':'Pretas')+')';
  document.getElementById('pb').textContent=(flipped?bl:w)+' ('+(flipped?'Pretas':'Brancas')+')';
  let info=w+' vs '+bl;
  if(ev&&ev!='?')info+=' · '+ev;
  if(dt&&dt!='?'&&dt!='????.??.??')info+=' · '+fmtDt(dt);
  if(eco&&eco!='?')info+=' ['+eco+']';
  if(res&&res!='*')info+=' '+res;
  document.getElementById('gh').textContent=info;
}

function goTo(id){
  const prev=NM[curId]?.fen;curId=id;
  const n=NM[id];renderBoard(n.fen,prev);showCmt(n.comment);hilite();
}
function navFirst(){goTo(seqIds[0]);}
function navLast(){goTo(seqIds[seqIds.length-1]);}
function navPrev(){const p=NM[curId].parent;if(p>=0)goTo(p);}
function navNext(){const ch=NM[curId].children;if(ch.length)goTo(ch[0]);}
function toggleFlip(){flipped=!flipped;renderBoard(NM[curId].fen,null);renderHdrs(GAMES[gIdx].headers);}
function showCmt(t){const cb=document.getElementById('cb');cb.textContent=t||'';cb.style.display=t?'block':'none';}

function renderMoveList(rid,result){
  const el=document.getElementById('ml');el.innerHTML='';
  const root=NM[rid];
  if(root.comment)mk(el,'span','intro',root.comment);
  if(root.children.length)renderLine(el,root.children,false);
  if(result&&result!='*')mk(el,'span','res',result);
}

function renderLine(el,cids,forceNum){
  if(!cids||!cids.length)return;
  const mainId=cids[0],altIds=cids.slice(1);
  renderMove(el,mainId,false,forceNum);
  for(const aid of altIds){const vb=mk(el,'span','vb','(');renderLine(vb,[aid],true);mk(vb,'span',null,')');}
  const mn=NM[mainId];
  if(mn.children.length){const nf=!!mn.comment||altIds.length>0;renderLine(el,mn.children,nf);}
}

function renderMove(el,id,isVar,forceNum){
  const n=NM[id];if(!n.san)return;
  if(n.white)mk(el,'span','mn',n.mn+'. ');
  else if(forceNum)mk(el,'span','mn',n.mn+'… ');
  const sp=mk(el,'span','mv '+(isVar?'var':'main'));
  sp.dataset.id=id;sp.textContent=n.san+n.nag;sp.onclick=()=>goTo(id);
  if(n.comment)mk(el,'span','cm',' {'+n.comment+'} ');
}

function hilite(){
  document.querySelectorAll('.mv.active').forEach(e=>e.classList.remove('active'));
  const el=document.querySelector('.mv[data-id="'+curId+'"]');
  if(el){el.classList.add('active');el.scrollIntoView({block:'nearest'});}
}

function buildSidebar(){
  const gl=document.getElementById('game-list');
  if(GAMES.length<=1){document.getElementById('sidebar').classList.add('hidden');return;}
  GAMES.forEach((g,i)=>{
    const h=g.headers,div=mk(gl,'div','gi');
    mk(div,'div','gi-num','#'+(i+1));
    mk(div,'div','gi-players',(h.White||'?')+' vs '+(h.Black||'?'));
    const info=[];if(h.Event&&h.Event!='?')info.push(h.Event);if(h.Result&&h.Result!='*')info.push(h.Result);
    mk(div,'div','gi-meta',info.join(' · ')||'—');
    div.onclick=()=>loadGame(i);
  });
}
function updSidebar(){document.querySelectorAll('.gi').forEach((e,i)=>e.classList.toggle('active',i===gIdx));}

function initHdr(){
  const t=BOOK_TITLE||'FZA Chess Database';
  document.getElementById('hdr-title').textContent=t;document.title=t;
  if(BOOK_AUTHOR)document.getElementById('hdr-author').textContent=BOOK_AUTHOR;
}

document.addEventListener('keydown',e=>{
  if(['INPUT','TEXTAREA'].includes(e.target.tagName))return;
  if(e.key==='ArrowLeft'||e.key==='ArrowUp'){navPrev();e.preventDefault();}
  else if(e.key==='ArrowRight'||e.key==='ArrowDown'){navNext();e.preventDefault();}
  else if(e.key==='Home'){navFirst();e.preventDefault();}
  else if(e.key==='End'){navLast();e.preventDefault();}
  else if(e.key==='f'||e.key==='F')toggleFlip();
});

initHdr();buildSidebar();loadGame(0);
</script>
</body>
</html>"""

_HTML_TMPL_MOBILE = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title><<<PAGE_TITLE>>></title>
<style>
:root{--sq:44px}
*{box-sizing:border-box;margin:0;padding:0;-webkit-tap-highlight-color:transparent}
body{font-family:'Segoe UI',Arial,sans-serif;background:#F8F9FA;color:#202124;height:100dvh;display:flex;flex-direction:column;overflow:hidden;touch-action:manipulation}
#hdr{background:#1A73E8;color:#fff;padding:9px 12px;flex-shrink:0;display:flex;align-items:center;min-height:42px}
#hdr-title{font-size:13px;font-weight:600;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#gs-wrap{padding:4px 8px;background:#fff;border-bottom:1px solid #DADCE0;flex-shrink:0;display:none}
#gs{width:100%;padding:7px 8px;border:1px solid #DADCE0;border-radius:5px;font-size:12px;background:#fff;color:#202124}
#ba{flex-shrink:0;display:flex;flex-direction:column;align-items:center;background:#fff;padding:4px 0 2px;border-bottom:1px solid #DADCE0;gap:2px}
.pbox{font-size:11px;font-weight:500;color:#5F6368;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:95vw;text-align:center;padding:1px 6px}
#board{display:grid;grid-template-columns:repeat(8,var(--sq));grid-template-rows:repeat(8,var(--sq));border:2px solid #2C3E50;cursor:default;touch-action:none}
.sq{position:relative;display:flex;align-items:center;justify-content:center;width:var(--sq);height:var(--sq)}
.sq.light{background-color:#F0D9B5;background-image:repeating-linear-gradient(11deg,transparent 0,transparent 5px,rgba(175,135,80,.16) 5px,rgba(175,135,80,.16) 6px,transparent 6px,transparent 13px,rgba(195,158,100,.11) 13px,rgba(195,158,100,.11) 14px),repeating-linear-gradient(-6deg,transparent 0,transparent 20px,rgba(155,115,65,.09) 20px,rgba(155,115,65,.09) 21.5px)}
.sq.dark{background-color:#B58863;background-image:repeating-linear-gradient(11deg,transparent 0,transparent 5px,rgba(80,48,18,.22) 5px,rgba(80,48,18,.22) 6px,transparent 6px,transparent 13px,rgba(100,62,25,.16) 13px,rgba(100,62,25,.16) 14px),repeating-linear-gradient(-6deg,transparent 0,transparent 20px,rgba(70,40,12,.12) 20px,rgba(70,40,12,.12) 21.5px)}
.sq.hl{background:#F6F669 !important;background-image:none !important}
.piece{font-size:calc(var(--sq) * 0.68);line-height:1;pointer-events:none}
.piece.wp{color:#fff;text-shadow:-1px -1px 0 #222,1px -1px 0 #222,-1px 1px 0 #222,1px 1px 0 #222,0 -1.5px 0 #222,0 1.5px 0 #222,-1.5px 0 0 #222,1.5px 0 0 #222}
.piece.bp{color:#111;text-shadow:-1px -1px 0 #999,1px -1px 0 #999,-1px 1px 0 #999,1px 1px 0 #999}
.rl{position:absolute;top:1px;left:2px;font-size:calc(var(--sq)*0.18);font-weight:700;pointer-events:none}
.sq.light .rl{color:#B58863}.sq.dark .rl{color:#F0D9B5}
.fl{position:absolute;bottom:1px;right:2px;font-size:calc(var(--sq)*0.18);font-weight:700;pointer-events:none}
.sq.light .fl{color:#B58863}.sq.dark .fl{color:#F0D9B5}
#ctrls{display:flex;gap:4px;padding:6px 8px;flex-shrink:0;background:#F8F9FA;border-bottom:1px solid #DADCE0}
.btn{flex:1;padding:11px 2px;font-size:18px;border:1px solid #DADCE0;background:#fff;border-radius:6px;cursor:pointer;color:#202124;transition:background .1s}
.btn:active{background:#D2E3FC}.btn.acc{background:#1A73E8;color:#fff;border-color:#1A73E8}.btn.acc:active{background:#1557B0}
#hint{font-size:9px;color:#9AA0A6;text-align:center;padding:2px 0 3px;flex-shrink:0}
#mp{flex:1;overflow-y:auto;-webkit-overflow-scrolling:touch;background:#fff}
#gh{padding:5px 10px;font-size:10px;color:#5F6368;border-bottom:1px solid #F1F3F4;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#ml{padding:10px 12px;font-size:13px;line-height:2.2;word-break:break-word}
.mn{color:#9AA0A6;font-size:11px;margin-right:1px}
.mv{cursor:pointer;padding:3px 4px;border-radius:3px;display:inline}
.mv:active{background:#E8EAED}.mv.active{background:#D2E3FC;color:#1A73E8;font-weight:600}
.mv.main{color:#202124}.mv.var{color:#5F6368;font-size:12px}
.cm{color:#137333;font-style:italic;font-size:12px;margin:0 3px}
.vb{color:#555;font-size:11px;background:#F8F9FA;border:1px solid #E8EAED;border-radius:3px;margin:0 2px;padding:0 2px;display:inline}
.intro{color:#555;font-style:italic;font-size:12px;margin-bottom:6px;display:block;border-left:3px solid #DADCE0;padding-left:8px}
.res{font-weight:700;color:#202124;margin-left:4px;font-size:13px}
#cb{padding:5px 10px;font-size:11px;color:#137333;font-style:italic;border-top:1px solid #F1F3F4;background:#FAFFFE}
</style>
</head>
<body>
<div id="hdr"><div id="hdr-title">FZA Chess Database</div></div>
<div id="gs-wrap"><select id="gs" onchange="loadGame(+this.value)"></select></div>
<div id="ba">
  <div class="pbox" id="pt">—</div>
  <div id="board"></div>
  <div class="pbox" id="pb">—</div>
</div>
<div id="ctrls">
  <button class="btn" onclick="navFirst()">⏮</button>
  <button class="btn" onclick="navPrev()">◀</button>
  <button class="btn" onclick="navNext()">▶</button>
  <button class="btn" onclick="navLast()">⏭</button>
  <button class="btn acc" onclick="toggleFlip()">⇅</button>
</div>
<div id="hint">← deslize no tabuleiro →</div>
<div id="mp"><div id="gh"></div><div id="ml"></div><div id="cb"></div></div>
<script>
const GAMES=/*<<<GAMES>>>*/;
const BOOK_TITLE=/*<<<BOOK_TITLE>>>*/;
const BOOK_AUTHOR=/*<<<BOOK_AUTHOR>>>*/;
const PIECE_SVGS=/*<<<PIECE_SVGS>>>*/;
const PU={'K':'♚','Q':'♛','R':'♜','B':'♝','N':'♞','P':'♟','k':'♚','q':'♛','r':'♜','b':'♝','n':'♞','p':'♟'};
let NM={},curId=0,gIdx=0,flipped=false,nc=0,seqIds=[];

function mk(p,t,c,tx){const e=document.createElement(t);if(c)e.className=c;if(tx!=null)e.textContent=tx;if(p)p.appendChild(e);return e;}

function resizeBrd(){
  const sq=Math.max(28,Math.min(Math.floor((window.innerWidth-4)/8),Math.floor(window.innerHeight*0.5/8),56));
  document.documentElement.style.setProperty('--sq',sq+'px');
}
window.addEventListener('resize',resizeBrd);resizeBrd();

function buildMap(pg,pid){
  const id=nc++;
  NM[id]={id,parent:pid,fen:pg.fen,comment:pg.comment||'',san:pg.san||'',
           nag:pg.nag||'',mn:pg.move_num||0,white:pg.white!==false,children:[]};
  (pg.variations||[]).forEach((v,i)=>{const cid=buildMap(v,id);NM[id].children.push(cid);NM[cid].isMain=(i===0);});
  return id;
}
function getSeq(id){const s=[id];let n=NM[id];while(n.children.length){id=n.children[0];s.push(id);n=NM[id];}return s;}

function loadGame(idx){
  gIdx=idx;NM={};nc=0;
  const g=GAMES[idx],rid=buildMap(g.root,-1);
  seqIds=getSeq(rid);curId=rid;
  renderHdrs(g.headers);
  renderMoveList(rid,g.headers.Result||'');
  renderBoard(NM[rid].fen,null);
  showCmt('');updSel();
}

function parseFen(fen){
  return fen.split(' ')[0].split('/').map(r=>{
    const row=[];for(const ch of r){if(ch>='1'&&ch<='8')for(let i=0;i<+ch;i++)row.push('');else row.push(ch);}return row;
  });
}

function renderBoard(fen,prevFen){
  const bd=parseFen(fen),prev=prevFen?parseFen(prevFen):null,chg=new Set();
  if(prev)for(let r=0;r<8;r++)for(let c=0;c<8;c++)if(bd[r][c]!==prev[r][c])chg.add(r+','+c);
  const el=document.getElementById('board');el.innerHTML='';
  for(let ri=0;ri<8;ri++){
    for(let ci=0;ci<8;ci++){
      const rank=flipped?7-ri:ri,file=flipped?7-ci:ci,piece=bd[rank][file];
      const dark=(rank+file)%2===1,hl=chg.has(rank+','+file);
      const sq=mk(el,'div','sq '+(dark?'dark':'light')+(hl?' hl':''));
      if(piece){
        if(PIECE_SVGS){
          const k=(piece===piece.toUpperCase()?'w':'b')+piece.toUpperCase();
          const img=document.createElement('img');img.src=PIECE_SVGS[k]||'';
          img.style.cssText='width:100%;height:100%;position:absolute;top:0;left:0;pointer-events:none;filter:drop-shadow(1px 1.5px 1px rgba(0,0,0,0.35))';
          sq.appendChild(img);
        } else {
          const wp=piece===piece.toUpperCase(),ns='http://www.w3.org/2000/svg';
          const sv=document.createElementNS(ns,'svg');sv.setAttribute('viewBox','0 0 44 44');
          sv.style.cssText='width:100%;height:100%;position:absolute;top:0;left:0;pointer-events:none;overflow:visible;filter:drop-shadow(1px 1.5px 1.5px rgba(0,0,0,'+(wp?'0.4':'0.2')+'))';
          const tx=document.createElementNS(ns,'text');
          tx.setAttribute('x','22');tx.setAttribute('y','38');tx.setAttribute('text-anchor','middle');
          tx.setAttribute('font-size','34');
          tx.setAttribute('font-family',"'Segoe UI Symbol','Noto Sans Symbols','Apple Symbols',sans-serif");
          tx.setAttribute('paint-order','stroke fill');
          tx.setAttribute('stroke',wp?'#111111':'#bbbbbb');
          tx.setAttribute('stroke-width',wp?'2.5':'1.8');
          tx.setAttribute('stroke-linejoin','round');
          tx.setAttribute('fill',wp?'#ffffff':'#111111');
          tx.textContent=PU[piece]||piece;sv.appendChild(tx);sq.appendChild(sv);
        }
      }
      if(ci===0){const r2=mk(sq,'span','rl');r2.textContent=flipped?ri+1:8-ri;}
      if(ri===7){const f2=mk(sq,'span','fl');f2.textContent=String.fromCharCode(97+(flipped?7-ci:ci));}
    }
  }
}

function fmtDt(d){const m=d.match(/^(\d{4})\.(\d{2})\.(\d{2})$/);return m?m[3]+'/'+m[2]+'/'+m[1]:d;}

function renderHdrs(h){
  const w=h.White||'?',bl=h.Black||'?',ev=h.Event||'',dt=h.Date||'',eco=h.ECO||'',res=h.Result||'';
  document.getElementById('pt').textContent=(flipped?w:bl)+' ('+(flipped?'Brancas':'Pretas')+')';
  document.getElementById('pb').textContent=(flipped?bl:w)+' ('+(flipped?'Pretas':'Brancas')+')';
  let info=w+' vs '+bl;
  if(ev&&ev!='?')info+=' · '+ev;
  if(dt&&dt!='?'&&dt!='????.??.??')info+=' · '+fmtDt(dt);
  if(eco&&eco!='?')info+=' ['+eco+']';
  if(res&&res!='*')info+=' '+res;
  document.getElementById('gh').textContent=info;
}

function goTo(id){const prev=NM[curId]?.fen;curId=id;const n=NM[id];renderBoard(n.fen,prev);showCmt(n.comment);hilite();}
function navFirst(){goTo(seqIds[0]);}
function navLast(){goTo(seqIds[seqIds.length-1]);}
function navPrev(){const p=NM[curId].parent;if(p>=0)goTo(p);}
function navNext(){const ch=NM[curId].children;if(ch.length)goTo(ch[0]);}
function toggleFlip(){flipped=!flipped;renderBoard(NM[curId].fen,null);renderHdrs(GAMES[gIdx].headers);}
function showCmt(t){const cb=document.getElementById('cb');cb.textContent=t||'';cb.style.display=t?'block':'none';}

function renderMoveList(rid,result){
  const el=document.getElementById('ml');el.innerHTML='';
  const root=NM[rid];
  if(root.comment)mk(el,'span','intro',root.comment);
  if(root.children.length)renderLine(el,root.children,false);
  if(result&&result!='*')mk(el,'span','res',result);
}
function renderLine(el,cids,forceNum){
  if(!cids||!cids.length)return;
  const mainId=cids[0],altIds=cids.slice(1);
  renderMove(el,mainId,false,forceNum);
  for(const aid of altIds){const vb=mk(el,'span','vb','(');renderLine(vb,[aid],true);mk(vb,'span',null,')');}
  const mn=NM[mainId];
  if(mn.children.length){const nf=!!mn.comment||altIds.length>0;renderLine(el,mn.children,nf);}
}
function renderMove(el,id,isVar,forceNum){
  const n=NM[id];if(!n.san)return;
  if(n.white)mk(el,'span','mn',n.mn+'. ');
  else if(forceNum)mk(el,'span','mn',n.mn+'… ');
  const sp=mk(el,'span','mv '+(isVar?'var':'main'));
  sp.dataset.id=id;sp.textContent=n.san+n.nag;sp.onclick=()=>goTo(id);
  if(n.comment)mk(el,'span','cm',' {'+n.comment+'} ');
}
function hilite(){
  document.querySelectorAll('.mv.active').forEach(e=>e.classList.remove('active'));
  const el=document.querySelector('.mv[data-id="'+curId+'"]');
  if(el){el.classList.add('active');el.scrollIntoView({block:'nearest'});}
}

function buildSel(){
  const wrap=document.getElementById('gs-wrap'),sel=document.getElementById('gs');
  if(GAMES.length<=1)return;
  GAMES.forEach((g,i)=>{
    const h=g.headers,op=document.createElement('option');
    op.value=i;op.textContent='#'+(i+1)+' '+(h.White||'?')+' vs '+(h.Black||'?');
    sel.appendChild(op);
  });
  wrap.style.display='block';
}
function updSel(){document.getElementById('gs').value=gIdx;}

function initHdr(){
  const t=BOOK_TITLE||'FZA Chess Database';
  document.getElementById('hdr-title').textContent=t;document.title=t;
}

// Swipe no tabuleiro
let tx0=0,ty0=0;
const brd=document.getElementById('board');
brd.addEventListener('touchstart',e=>{tx0=e.touches[0].clientX;ty0=e.touches[0].clientY;},{passive:true});
brd.addEventListener('touchend',e=>{
  const dx=e.changedTouches[0].clientX-tx0,dy=e.changedTouches[0].clientY-ty0;
  if(Math.abs(dx)>Math.abs(dy)&&Math.abs(dx)>35){e.preventDefault();dx>0?navPrev():navNext();}
},{passive:false});

// Teclado (quando aberto no desktop tb)
document.addEventListener('keydown',e=>{
  if(['INPUT','TEXTAREA','SELECT'].includes(e.target.tagName))return;
  if(e.key==='ArrowLeft')navPrev();else if(e.key==='ArrowRight')navNext();
  else if(e.key==='Home')navFirst();else if(e.key==='End')navLast();
  else if(e.key==='f'||e.key==='F')toggleFlip();
});

initHdr();buildSel();loadGame(0);
</script>
</body>
</html>"""

def _gerar_html(games_pgn, path, source_path=None, mobile=False):
    """Gera HTML autocontido com tabuleiro interativo."""
    try:
        import chess as _ch, chess.pgn as _pgn
    except ImportError:
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.critical(None,'Módulo ausente','Instale: pip install chess'); return
    import json, io as _sio, os as _os

    book_title=''; book_author=''
    if source_path:
        base=_os.path.splitext(_os.path.basename(source_path))[0]
        if ' - ' in base: book_author,book_title=base.split(' - ',1)
        else: book_title=base

    _NAG={int(k[1:]):v for k,v in _NAG_INLINE.items()}

    def node_to_dict(node, board, mn, wtm):
        result={'fen':board.fen(),'comment':node.comment.strip(),'variations':[]}
        for var in node.variations:
            b=board.copy(); san=b.san(var.move)
            nag=''.join(_NAG.get(n,'') for n in sorted(var.nags))
            b.push(var.move); nmn=mn+(0 if wtm else 1)
            child={'san':san,'nag':nag,'move_num':mn,'white':wtm}
            child.update(node_to_dict(var,b,nmn,not wtm))
            result['variations'].append(child)
        return result

    games_data=[]
    for pgn_txt in games_pgn:
        try:
            game=_pgn.read_game(_sio.StringIO(pgn_txt))
            if not game: continue
            board=game.board()
            root=node_to_dict(game,board,1,board.turn==_ch.WHITE)
            games_data.append({'headers':dict(game.headers),'root':root})
        except Exception: continue

    if not games_data: return

    # Embutir SVGs do conjunto ativo (base64) ou null para glifos
    import base64 as _b64
    if BOARD_THEME != 'modern':
        _svg_dict = {}
        for pchar, fname in _PIECE_FILE_MAP.items():
            data = _get_piece_svg(BOARD_THEME, fname)
            if data:
                _svg_dict[fname] = 'data:image/svg+xml;base64,' + _b64.b64encode(data).decode()
        piece_svgs_js = json.dumps(_svg_dict, ensure_ascii=False) if len(_svg_dict)==12 else 'null'
    else:
        piece_svgs_js = 'null'

    tmpl=_HTML_TMPL_MOBILE if mobile else _HTML_TMPL_VIEWER
    gj=json.dumps(games_data,ensure_ascii=False,separators=(',',':'))
    te=(book_title or 'FZA Chess Database').replace('<','&lt;').replace('>','&gt;')
    html=(tmpl
          .replace('/*<<<GAMES>>>*/',gj)
          .replace('/*<<<PIECE_SVGS>>>*/',piece_svgs_js)
          .replace('/*<<<BOOK_TITLE>>>*/',json.dumps(book_title,ensure_ascii=False))
          .replace('/*<<<BOOK_AUTHOR>>>*/',json.dumps(book_author,ensure_ascii=False))
          .replace('<<<PAGE_TITLE>>>',te))
    with open(path,'w',encoding='utf-8') as f: f.write(html)


# ═══════════════════════════════════════════════════════════════════
# PGNDatabaseApp — janela principal
# ═══════════════════════════════════════════════════════════════════
class EncyclopediaDialog(QDialog):
    """Diálogo centralizado para abrir, configurar e exportar enciclopédias de aberturas."""

    def __init__(self, app):
        super().__init__(app)
        self._app = app
        self.setWindowTitle('Enciclopédia de Aberturas')
        self.setMinimumWidth(460)
        self.setModal(False)
        self._build()

    # ── estilos locais ───────────────────────────────────────────────
    _SS_GROUP = ('QGroupBox{font:bold 11pt Atkinson Hyperlegible;border:1px solid #DADCE0;'
                 'border-radius:5px;margin-top:8px;padding-top:6px;background:#FAFAFA}'
                 'QGroupBox::title{subcontrol-origin:margin;left:8px;padding:0 4px}')
    _SS_BTN   = ('QPushButton{background:#F1F3F4;border:1px solid #DADCE0;border-radius:4px;'
                 'padding:4px 12px;font:10pt Atkinson Hyperlegible;color:#202124}'
                 'QPushButton:hover{background:#E8EAED}')
    _SS_ABTN  = ('QPushButton{background:#1A73E8;border:none;border-radius:4px;'
                 'padding:4px 12px;font:10pt Atkinson Hyperlegible;color:#fff}'
                 'QPushButton:hover{background:#1557B0}')

    def _grp(self, title):
        from PyQt6.QtWidgets import QGroupBox
        g = QGroupBox(title); g.setStyleSheet(self._SS_GROUP); return g

    def _btn(self, text, slot, accent=False):
        b = QPushButton(text); b.setStyleSheet(self._SS_ABTN if accent else self._SS_BTN)
        b.clicked.connect(slot); return b

    def _build(self):
        lay = QVBoxLayout(self); lay.setSpacing(10); lay.setContentsMargins(14,14,14,14)

        # ── Cabeçalho ────────────────────────────────────────────────
        hdr = QLabel('📖  Enciclopédia de Aberturas')
        hdr.setStyleSheet('font:bold 15pt Atkinson Hyperlegible;color:#1A2530;padding-bottom:4px')
        lay.addWidget(hdr)

        # ── Arquivo ──────────────────────────────────────────────────
        g1 = self._grp('Arquivo')
        gl = QVBoxLayout(g1); gl.setSpacing(6)
        hl = QHBoxLayout()
        self._file_lbl = QLabel(self._fmt_path())
        self._file_lbl.setStyleSheet('font:10pt Atkinson Hyperlegible;color:#5F6368')
        self._file_lbl.setWordWrap(True)
        hl.addWidget(self._btn('📂  Abrir enciclopédia…', self._abrir_arq, accent=True))
        hl.addWidget(self._btn('⊕  Importar (adicionar)', self._importar_arq))
        gl.addLayout(hl)
        gl.addWidget(self._file_lbl)
        self._status_lbl = QLabel(self._fmt_status())
        self._status_lbl.setStyleSheet('font:italic 10pt Atkinson Hyperlegible;color:#137333')
        gl.addWidget(self._status_lbl)
        lay.addWidget(g1)

        # ── Exibição ─────────────────────────────────────────────────
        from PyQt6.QtWidgets import QRadioButton, QButtonGroup
        g2 = self._grp('Modo de exibição da lista')
        g2l = QVBoxLayout(g2); g2l.setSpacing(4)
        self._rb_auto  = QRadioButton('Detectar automaticamente')
        self._rb_encyc = QRadioButton('Forçar enciclopédia  (ECO + Nome da abertura)')
        self._rb_normal= QRadioButton('Forçar modo normal  (Brancas × Pretas)')
        self._rb_group = QButtonGroup(self)
        for rb in (self._rb_auto, self._rb_encyc, self._rb_normal):
            rb.setStyleSheet('font:10pt Atkinson Hyperlegible'); self._rb_group.addButton(rb); g2l.addWidget(rb)
        self._rb_auto.setChecked(True)
        self._rb_auto.toggled.connect(self._apply_display)
        self._rb_encyc.toggled.connect(self._apply_display)
        self._rb_normal.toggled.connect(self._apply_display)
        lay.addWidget(g2)

        # ── Exportar ─────────────────────────────────────────────────
        g3 = self._grp('Exportar')
        g3l = QVBoxLayout(g3); g3l.setSpacing(8)

        # faixa ECO
        eco_row = QHBoxLayout()
        eco_row.addWidget(QLabel('Faixa ECO:'))
        self._eco_de = QLineEdit(); self._eco_de.setPlaceholderText('A00')
        self._eco_de.setFixedWidth(55)
        eco_row.addWidget(self._eco_de)
        eco_row.addWidget(QLabel('até'))
        self._eco_ate = QLineEdit(); self._eco_ate.setPlaceholderText('E99')
        self._eco_ate.setFixedWidth(55)
        eco_row.addWidget(self._eco_ate)
        eco_row.addStretch()
        g3l.addLayout(eco_row)

        # botões de exportação
        exp_row = QHBoxLayout(); exp_row.setSpacing(6)
        exp_row.addWidget(self._btn('⤓ PDF Enciclopédia', self._exp_pdf_encyc, accent=True))
        exp_row.addWidget(self._btn('⤓ PDF Normal',       self._exp_pdf_normal))
        exp_row.addWidget(self._btn('⤓ HTML',             self._exp_html))
        exp_row.addWidget(self._btn('📱 HTML Mobile',      self._exp_html_mob))
        exp_row.addStretch()
        g3l.addLayout(exp_row)
        lay.addWidget(g3)

        # ── Fechar ───────────────────────────────────────────────────
        lay.addStretch()
        close_row = QHBoxLayout()
        close_row.addStretch()
        close_row.addWidget(self._btn('Fechar', self.close))
        lay.addLayout(close_row)

    # ── helpers ─────────────────────────────────────────────────────
    def _fmt_path(self):
        p = getattr(self._app, '_pgn_path', None)
        return os.path.basename(p) if p else '(nenhum arquivo aberto)'

    def _fmt_status(self):
        app = self._app; n = len(app._games)
        if not n: return ''
        mode = 'Enciclopédia' if app._is_encyc else 'Banco normal'
        return '{} partida(s) carregada(s) — modo: {}'.format(n, mode)

    def _refresh(self):
        self._file_lbl.setText(self._fmt_path())
        self._status_lbl.setText(self._fmt_status())

    def _get_eco_range(self):
        d = self._eco_de.text().strip().upper() or 'A00'
        a = self._eco_ate.text().strip().upper() or 'E99'
        return d, a

    def _filtered_games(self):
        d, a = self._get_eco_range()
        games = []
        for pgn in self._app._games:
            eco = extract_headers(pgn).get('ECO','').upper().strip()
            if d <= eco <= a:
                games.append(pgn)
        return games or self._app._games

    # ── ações de arquivo ─────────────────────────────────────────────
    def _abrir_arq(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Abrir enciclopédia PGN', '',
                                               'PGN (*.pgn);;Todos (*.*)')
        if not path: return
        try:
            self._app._games = _PGNStore.from_file(path)
            self._app._pgn_path = path; self._app._modified = False
            self._app._is_encyc = _detect_encyclopedia(self._app._games)
            self._app._filtrar(); self._app._update_title()
            self._app._save_config(); self._refresh()
            self._apply_display(); self._app._build_pos_cache_async()
        except Exception as e:
            QMessageBox.critical(self, 'Erro ao abrir', str(e))

    def _importar_arq(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Importar PGN', '', 'PGN (*.pgn);;Todos (*.*)')
        if not path: return
        try:
            with open(path, 'r', encoding='utf-8-sig', errors='replace') as f:
                conteudo = f.read()
            novos = split_pgn_file(conteudo)
            self._app._games.extend(novos); self._app._modified = True
            self._app._is_encyc = _detect_encyclopedia(self._app._games)
            self._app._filtrar(); self._app._update_title()
            self._refresh(); self._apply_display(); self._app._build_pos_cache_async()
        except Exception as e:
            QMessageBox.critical(self, 'Erro ao importar', str(e))

    # ── modo de exibição ─────────────────────────────────────────────
    def _apply_display(self):
        if self._rb_encyc.isChecked():
            self._app._is_encyc = True
        elif self._rb_normal.isChecked():
            self._app._is_encyc = False
        else:
            self._app._is_encyc = _detect_encyclopedia(self._app._games)
        self._app._popular_lista()
        self._status_lbl.setText(self._fmt_status())

    # ── exportações ──────────────────────────────────────────────────
    def _ask_path(self, title):
        p, _ = QFileDialog.getSaveFileName(self, title, '', 'PDF (*.pdf);;Todos (*.*)')
        return p

    def _ask_html_path(self, title):
        p, _ = QFileDialog.getSaveFileName(self, title, '', 'HTML (*.html);;Todos (*.*)')
        return p

    def _exp_pdf_encyc(self):
        path = self._ask_path('Exportar PDF Enciclopédia')
        if not path: return
        games = self._filtered_games()
        if not games:
            QMessageBox.information(self, 'Exportar', 'Nenhuma partida na faixa selecionada.'); return
        try:
            _gerar_pdf_encyclopedia(games, path, source_path=self._app._pgn_path)
            if sys.platform == 'win32': os.startfile(path)
        except ImportError:
            QMessageBox.critical(self, 'ReportLab ausente', 'pip install reportlab')
        except Exception as e:
            QMessageBox.critical(self, 'Erro ao gerar PDF', str(e))

    def _exp_pdf_normal(self):
        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QCheckBox, QDialogButtonBox
        dlg = QDialog(self)
        dlg.setWindowTitle('Opções de exportação PDF')
        lay = QVBoxLayout(dlg)
        cb_auto = QCheckBox('Diagramas automáticos (a cada ~20 lances)')
        cb_auto.setChecked(True)
        lay.addWidget(cb_auto)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        lay.addWidget(btns)
        if dlg.exec() != QDialog.DialogCode.Accepted: return
        auto_diag = cb_auto.isChecked()

        path = self._ask_path('Exportar PDF Normal')
        if not path: return
        games = self._filtered_games()
        try:
            _gerar_pdf_lista(games, path, source_path=self._app._pgn_path, auto_diag=auto_diag)
            if sys.platform == 'win32': os.startfile(path)
        except ImportError:
            QMessageBox.critical(self, 'ReportLab ausente', 'pip install reportlab')
        except Exception as e:
            QMessageBox.critical(self, 'Erro ao gerar PDF', str(e))

    def _exp_html(self):
        path = self._ask_html_path('Exportar HTML Interativo')
        if not path: return
        games = self._filtered_games()
        try:
            _gerar_html(games, path, source_path=self._app._pgn_path, mobile=False)
            if sys.platform == 'win32': os.startfile(path)
        except Exception as e:
            QMessageBox.critical(self, 'Erro ao gerar HTML', str(e))

    def _exp_html_mob(self):
        path = self._ask_html_path('Exportar HTML Mobile')
        if not path: return
        games = self._filtered_games()
        try:
            _gerar_html(games, path, source_path=self._app._pgn_path, mobile=True)
            if sys.platform == 'win32': os.startfile(path)
        except Exception as e:
            QMessageBox.critical(self, 'Erro ao gerar HTML', str(e))


# ── PDF Livro (PGN para Livro, 05/11/2026) ────────────────────────────────────
# O gerador vive em ..\PGN para Livro\pgn_livro.py (fonte única: o que melhorar lá vale aqui no próximo build);
# no executável o módulo vai junto e os estilos ficam em <_MEIPASS>\pgn_livro_dados.
def _pasta_livro():
    if getattr(sys, 'frozen', False):
        return os.path.join(getattr(sys, '_MEIPASS', os.path.dirname(sys.executable)), 'pgn_livro_dados')
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'PGN para Livro'))


def _pgn_livro():
    pasta = _pasta_livro()
    if not getattr(sys, 'frozen', False) and pasta not in sys.path:
        sys.path.insert(0, pasta)
    import pgn_livro
    return pgn_livro


class PGNDatabaseApp(QMainWindow):

    BG='#FFFFFF'; BG2='#F1F3F4'; BG3='#E8EAED'; ACCENT='#1A73E8'
    TEXT='#202124'; TEXT_DIM='#5F6368'; BORDER='#DADCE0'; SEL_BG='#D2E3FC'

    def __init__(self, initial_path=None, master_path=None, on_close=None):
        super().__init__()
        self.setWindowTitle('PGN Database Editor')
        self.resize(1400, 820)
        self.setMinimumSize(900, 600)

        self._initial_path      = initial_path
        self._master_path       = master_path
        self._on_close_callback = on_close

        self._games        = []
        self._filtered     = []
        self._selected_idx = None
        self._pgn_path     = None
        self._modified     = False
        self._viewer_win   = None
        self._is_encyc     = False
        self._encyc_dlg    = None
        self._move_seq_pos = None  # frozenset for move sequence filter

        _ib,_is,_ic,_ie = fen_to_board(INIT_FEN)
        self._explorer_board    = dict(_ib)
        self._explorer_side     = _is
        self._explorer_castling = _ic
        self._explorer_ep       = _ie
        self._explorer_moves    = []
        self._explorer_pos      = None
        self._pos_cache         = {}
        self._material_achados  = None   # busca por material: {partida: meio-lance}
        self._material_indice   = None; self._material_gen = 0
        self._aviso = _Aviso(); self._aviso.chamar.connect(lambda f: f())
        self._moves_cache       = {}
        self._preview_cache     = {}
        self._sort_col          = None
        self._sort_asc          = True
        self._full_move_counts  = {}
        self._cache_gen         = 0
        self._header_cache      = {}

        self._build_ui()
        self.setWindowIcon(_make_app_icon())
        self._update_title()
        self._explorer_reset()
        self._restore_config()
        if BOARD_THEME != 'modern':
            _prefetch_piece_set(BOARD_THEME)

    def _build_ui(self):
        cw=QWidget(); self.setCentralWidget(cw)
        root=QVBoxLayout(cw); root.setContentsMargins(0,0,0,0); root.setSpacing(0)

        # Menubar
        mb=self.menuBar()

        def menu(title):
            m=mb.addMenu(title); return m
        def act(m,label,slot,shortcut=None):
            a=QAction(label,self); a.triggered.connect(slot)
            if shortcut: a.setShortcut(QKeySequence(shortcut))
            m.addAction(a)

        m_arq=menu('Arquivo')
        act(m_arq,'Abrir PGN...', self._abrir,'Ctrl+O')
        act(m_arq,'Importar (adicionar)...', self._importar)
        act(m_arq,'Abrir Enciclopédia...', self._abrir_encyclopedia)
        self._menu_recentes = m_arq.addMenu('Abrir recente')
        m_arq.addSeparator()
        act(m_arq,'Salvar', self._salvar,'Ctrl+S')
        act(m_arq,'Salvar como...', self._salvar_como,'Ctrl+Shift+S')
        m_arq.addSeparator()
        act(m_arq,'Exportar selecionadas → PGN...', self._exportar_sel)
        act(m_arq,'Exportar selecionadas → PDF...', self._exportar_pdf_sel)
        act(m_arq,'Exportar selecionadas → Livro PDF/EPUB/Word (PGN para Livro)...', self._exportar_pdf_livro_sel)
        act(m_arq,'Exportar selecionadas → HTML interativo...', self._exportar_html_sel)
        act(m_arq,'Exportar selecionadas → HTML Mobile...', self._exportar_html_mobile_sel)
        m_arq.addSeparator()
        act(m_arq,'Sair', self._sair)

        m_edit=menu('Editar')
        act(m_edit,'Nova partida', self._nova_partida)
        act(m_edit,'Duplicar partida', self._duplicar)
        m_edit.addSeparator()
        act(m_edit,'Mover para cima', self._mover_cima,'Alt+Up')
        act(m_edit,'Mover para baixo', self._mover_baixo,'Alt+Down')
        m_edit.addSeparator()
        act(m_edit,'Excluir selecionada', self._excluir,'Del')
        m_edit.addSeparator()
        act(m_edit,'Selecionar todas', self._sel_todas,'Ctrl+A')
        m_edit.addSeparator()
        act(m_edit,'Editar campo em lote...', self._editar_campo_lote)
        m_edit.addSeparator()
        act(m_edit,'Deduplicar banco...', self._deduplicar)
        act(m_edit,'Estatísticas do banco...', self._mostrar_estatisticas)

        m_view=menu('Visualizar')
        act(m_view,'Abrir no Editor', self._abrir_por_enter,'Return')
        act(m_view,'Informações da partida', self._info_partida)
        m_view.addSeparator()
        act(m_view,'🔍 Busca por lances...', self._busca_lances)
        act(m_view,'♜ Busca por material...', self._dialogo_material)
        act(m_view,'👤 Localizador de Jogadores...', self._player_finder)
        act(m_view,'⊞ Cruzamento (H2H)...', self._crosstable)
        m_view.addSeparator()
        self._act_stats = QAction('Mostrar Estatísticas', self, checkable=True)
        self._act_stats.setChecked(False)
        self._act_stats.toggled.connect(lambda v: self._stats_section.setVisible(v))
        m_view.addAction(self._act_stats)
        self._act_cont = QAction('Mostrar Continuações', self, checkable=True)
        self._act_cont.setChecked(False)
        self._act_cont.toggled.connect(lambda v: self._cont_section.setVisible(v))
        m_view.addAction(self._act_cont)

        # Livro Polyglot e tablebases Syzygy (06/11/2026)
        m_ana=menu('Análise')
        act(m_ana,'Livro de aberturas (Polyglot .bin)...', self._escolher_livro_polyglot)
        act(m_ana,'Desligar o livro de aberturas', self._desligar_livro_polyglot)
        m_ana.addSeparator()
        act(m_ana,'Pasta das tablebases Syzygy...', self._escolher_pasta_syzygy)
        self._act_tb_online=QAction('Consultar tablebase online (Lichess, até 7 peças)', self, checkable=True)
        self._act_tb_online.setChecked(_cfg_load().get('tb_online',True))
        self._act_tb_online.toggled.connect(self._set_tb_online)
        m_ana.addAction(self._act_tb_online)
        _AC.montar_menu(self, mb, self._abrir_leitor)
        m_view.addSeparator()
        m_tema=m_view.addMenu('Peças do Tabuleiro')
        self._tema_ag=QActionGroup(self); self._tema_ag.setExclusive(True)
        self._tema_acts={}
        a0=QAction('Moderno (glifos)', self, checkable=True); a0.setChecked(BOARD_THEME == 'modern')
        a0.triggered.connect(lambda: self._set_board_theme('modern'))
        self._tema_ag.addAction(a0); m_tema.addAction(a0); self._tema_acts['modern']=a0
        m_tema.addSeparator()
        for sid,slabel in PIECE_SETS:
            a=QAction(slabel, self, checkable=True); a.setChecked(sid == BOARD_THEME)
            a.triggered.connect(lambda chk, s=sid: self._set_board_theme(s))
            self._tema_ag.addAction(a); m_tema.addAction(a); self._tema_acts[sid]=a
        m_cores=m_view.addMenu('Cores do Tabuleiro')
        self._cores_ag=QActionGroup(self); self._cores_ag.setExclusive(True)
        self._cores_acts={}
        for cid,(cl,cd,clabel) in BOARD_COLOR_SCHEMES.items():
            ca=QAction(clabel, self, checkable=True)
            ca.setChecked(cid == BOARD_COLOR)
            ca.triggered.connect(lambda chk, c=cid: self._set_board_color(c))
            self._cores_ag.addAction(ca); m_cores.addAction(ca); self._cores_acts[cid]=ca

        # Toolbar
        tb_w=QWidget(); tb_w.setStyleSheet('background:{}'.format(self.BG2))
        tbl=QHBoxLayout(tb_w); tbl.setContentsMargins(4,3,4,3); tbl.setSpacing(2)

        def tbtn(text,cmd,accent=False,danger=False):
            b=QPushButton(text)
            bg=self.ACCENT if accent else ('#C5221F' if danger else self.BG3)
            fg='#FFFFFF' if (accent or danger) else self.TEXT
            b.setStyleSheet('QPushButton{{background:{};color:{};border:none;border-radius:3px;'
                            'padding:3px 10px;font:10pt Atkinson Hyperlegible;}}'
                            'QPushButton:hover{{background:#1557B0;color:#fff;}}'.format(bg,fg))
            b.clicked.connect(cmd); return b

        tbl.addWidget(tbtn('📂 Abrir',self._abrir,accent=True))
        tbl.addWidget(tbtn('💾 Salvar',self._salvar,accent=True))
        tbl.addWidget(self._vsep2())
        tbl.addWidget(tbtn('▶ Editar',self._abrir_editor,accent=True))
        tbl.addWidget(self._vsep2())
        tbl.addWidget(tbtn('✕ Excluir',self._excluir,danger=True))
        if self._master_path:
            tbl.addWidget(self._vsep2())
            self._master_btn=tbtn('★ Master DB',self._abrir_master,accent=True)
            tbl.addWidget(self._master_btn)
        tbl.addStretch()
        self._lbl_count=QLabel(''); self._lbl_count.setStyleSheet('font:bold 10pt Atkinson Hyperlegible')
        tbl.addWidget(self._lbl_count)
        root.addWidget(tb_w)

        # Área central
        main=QWidget(); ml=QHBoxLayout(main); ml.setContentsMargins(6,4,6,4); ml.setSpacing(6)
        root.addWidget(main,1)

        # Esquerda: filtro + lista
        left=QWidget(); ll=QVBoxLayout(left); ll.setContentsMargins(0,0,0,0); ll.setSpacing(2)

        # Barra de busca
        busca_w=QWidget(); busca_w.setStyleSheet('background:{}'.format(self.BG2))
        bl=QHBoxLayout(busca_w); bl.setContentsMargins(6,4,6,4); bl.setSpacing(4)
        bl.addWidget(QLabel('🔍'))
        self._busca_edit=QLineEdit(); self._busca_edit.setPlaceholderText('Buscar...')
        self._busca_edit.textChanged.connect(lambda _: self._filtrar())
        self._busca_edit.setStyleSheet('border:1px solid {};border-radius:3px;padding:2px 6px;font:11pt Atkinson Hyperlegible'.format(self.BORDER))
        bl.addWidget(self._busca_edit,1)
        self._campo_combo=QComboBox()
        self._campo_combo.addItems(['Todos','Brancas','Pretas','Evento','Local','Anotador','ECO','Resultado','Ano'])
        self._campo_combo.currentTextChanged.connect(lambda _: self._filtrar())
        bl.addWidget(self._campo_combo)
        btn_clear=QPushButton('✕'); btn_clear.setFixedSize(24,24)
        btn_clear.clicked.connect(self._limpar_busca); bl.addWidget(btn_clear)

        bl.addWidget(self._vsep2())
        bl.addWidget(QLabel('ECO:'))
        self._eco_edit=QLineEdit(); self._eco_edit.setFixedWidth(80)
        self._eco_edit.setPlaceholderText('B06 ou B06-B10')
        self._eco_edit.textChanged.connect(lambda _: self._filtrar()); bl.addWidget(self._eco_edit)
        btn_eco_clear=QPushButton('✕'); btn_eco_clear.setFixedSize(20,24)
        btn_eco_clear.clicked.connect(lambda: self._eco_edit.clear()); bl.addWidget(btn_eco_clear)

        bl.addWidget(self._vsep2())
        bl.addWidget(QLabel('Res:'))
        self._res_combo=QComboBox()
        self._res_combo.addItems(['Todos','1-0','0-1','1/2-1/2','*'])
        self._res_combo.currentTextChanged.connect(lambda _: self._filtrar()); bl.addWidget(self._res_combo)

        bl.addWidget(self._vsep2())
        bl.addWidget(QLabel('Lances:'))
        self._lmin_edit=QLineEdit(); self._lmin_edit.setFixedWidth(40)
        self._lmin_edit.textChanged.connect(lambda _: self._filtrar()); bl.addWidget(self._lmin_edit)
        bl.addWidget(QLabel('–'))
        self._lmax_edit=QLineEdit(); self._lmax_edit.setFixedWidth(40)
        self._lmax_edit.textChanged.connect(lambda _: self._filtrar()); bl.addWidget(self._lmax_edit)
        ll.addWidget(busca_w)

        # Cabeçalho da lista (colunas clicáveis para ordenar)
        hdr_w=QWidget(); hdr_w.setStyleSheet('background:{}'.format(self.BG3))
        hl2=QHBoxLayout(hdr_w); hl2.setContentsMargins(4,2,4,2); hl2.setSpacing(0)
        # larguras pela letra da fonte da lista (07/11/2026): a linha é '{:>4}  {:<14}  {:<14}  {:<4}  {:<4}  ...'
        fonte_lista=QFont('Atkinson Hyperlegible Mono',11); cw=QFontMetricsF(fonte_lista).horizontalAdvance('0'*100)/100
        lbl_num=QLabel('#'); lbl_num.setFixedWidth(round(6*cw))
        lbl_num.setStyleSheet('font:bold 10pt Atkinson Hyperlegible;color:{}'.format(self.TEXT)); hl2.addWidget(lbl_num)
        self._sort_hdrs={}
        for col_name,col_w in [('Brancas',round(22*cw)-round(6*cw)),('Pretas',round(38*cw)-round(22*cw)),('Res',round(44*cw)-round(38*cw)),
                               ('ECO',round(50*cw)-round(44*cw)),('Lances',300)]:
            btn=QPushButton(col_name); btn.setFixedWidth(col_w); btn.setFlat(True)
            btn.setStyleSheet(
                'QPushButton{{font:bold 10pt Atkinson Hyperlegible;color:{};background:transparent;border:none;'
                'text-align:left;padding:0 2px;}}'
                'QPushButton:hover{{color:{}}}'.format(self.TEXT, self.ACCENT))
            btn.clicked.connect(lambda chk,c=col_name: self._sort_by(c))
            hl2.addWidget(btn); self._sort_hdrs[col_name]=btn
        hl2.addStretch(); ll.addWidget(hdr_w)

        self._listbox=QListWidget()
        self._listbox.setFont(fonte_lista)
        self._listbox.setStyleSheet(
            'QListWidget{{background:#fff;border:none;}}'
            'QListWidget::item:selected{{background:{};color:{}}}'.format(self.SEL_BG,self.ACCENT))
        self._listbox.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._listbox.itemSelectionChanged.connect(self._on_select)
        self._listbox.itemDoubleClicked.connect(lambda _: self._abrir_editor())
        self._listbox.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._listbox.customContextMenuRequested.connect(self._menu_contexto)
        ll.addWidget(self._listbox,1)
        ml.addWidget(left,1)

        # Direita: explorador
        right=QWidget(); right.setStyleSheet('background:{}'.format(self.BG2))
        right.setFixedWidth(330)
        rl=QVBoxLayout(right); rl.setContentsMargins(0,0,0,0); rl.setSpacing(0)

        exp_hdr=QLabel(' Explorador de Aberturas')
        exp_hdr.setStyleSheet('background:{};color:#fff;font:bold 11pt Atkinson Hyperlegible;padding:6px'.format(self.ACCENT))
        rl.addWidget(exp_hdr)

        board_f=QFrame(); board_f.setStyleSheet('border:1px solid {}'.format(self.BORDER))
        bfl2=QVBoxLayout(board_f); bfl2.setContentsMargins(0,0,0,0)
        self._explorer_widget=BoardWidget(board_f,on_move=self._on_explorer_move,sq=36)
        bfl2.addWidget(self._explorer_widget)
        rl.addWidget(board_f,0,Qt.AlignmentFlag.AlignHCenter)

        ctrl2=QWidget(); cl3=QHBoxLayout(ctrl2); cl3.setContentsMargins(6,2,6,2)
        btn_rst=QPushButton('⌂ Início'); btn_rst.clicked.connect(self._explorer_reset)
        btn_und=QPushButton('← Desfazer'); btn_und.clicked.connect(self._explorer_undo)
        for b in [btn_rst,btn_und]:
            b.setStyleSheet('QPushButton{{background:{};border:none;border-radius:3px;'
                            'padding:2px 8px;font:10pt Atkinson Hyperlegible;}}'.format(self.BG3))
        cl3.addWidget(btn_rst); cl3.addWidget(btn_und); cl3.addStretch()
        self._explorer_filter_lbl=QLabel('')
        self._explorer_filter_lbl.setStyleSheet('color:{};font:bold 9pt Atkinson Hyperlegible'.format(self.ACCENT))
        cl3.addWidget(self._explorer_filter_lbl)
        rl.addWidget(ctrl2)

        lbl_seq=QLabel('Sequência'); lbl_seq.setStyleSheet(
            'background:{};font:bold 10pt Atkinson Hyperlegible;padding:3px 8px'.format(self.BG3)); rl.addWidget(lbl_seq)
        self._explorer_notation=QTextBrowser()
        self._explorer_notation.setFixedHeight(58)
        self._explorer_notation.setStyleSheet('font:11pt Atkinson Hyperlegible;border:none;background:#fff')
        rl.addWidget(self._explorer_notation)

        # Estatísticas (toggleável)
        self._stats_section=QWidget()
        ssl=QVBoxLayout(self._stats_section); ssl.setContentsMargins(0,0,0,0); ssl.setSpacing(0)
        lbl_st=QLabel('Estatísticas'); lbl_st.setStyleSheet(
            'background:{};font:bold 10pt Atkinson Hyperlegible;padding:3px 8px'.format(self.BG3))
        ssl.addWidget(lbl_st)
        stats_f=QWidget(); stl=QVBoxLayout(stats_f); stl.setContentsMargins(6,4,6,4)
        self._stats_count_lbl=QLabel('—'); self._stats_count_lbl.setStyleSheet('font:bold 11pt Atkinson Hyperlegible')
        stl.addWidget(self._stats_count_lbl)
        self._stats_bar=_StatsBar(); stl.addWidget(self._stats_bar)
        self._stats_pct_lbl=QLabel(''); self._stats_pct_lbl.setStyleSheet('font:10pt Atkinson Hyperlegible;color:{}'.format(self.TEXT_DIM))
        self._stats_pct_lbl.setWordWrap(True); stl.addWidget(self._stats_pct_lbl)
        self._stats_elo_lbl=QLabel(''); self._stats_elo_lbl.setStyleSheet('font:10pt Atkinson Hyperlegible;color:{}'.format(self.TEXT_DIM))
        stl.addWidget(self._stats_elo_lbl)
        ssl.addWidget(stats_f)
        self._stats_section.setVisible(False)
        rl.addWidget(self._stats_section)

        # Continuações (toggleável)
        self._cont_section=QWidget()
        self._cont_section.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        csl=QVBoxLayout(self._cont_section); csl.setContentsMargins(0,0,0,0); csl.setSpacing(0)
        lbl_cont=QLabel('Continuações'); lbl_cont.setStyleSheet(
            'background:{};font:bold 10pt Atkinson Hyperlegible;padding:3px 8px'.format(self.BG3))
        csl.addWidget(lbl_cont)
        self._tree_txt=QTextBrowser()
        self._tree_txt.setStyleSheet("font:10pt 'Atkinson Hyperlegible Mono';border:none;background:#fff")
        self._tree_txt.setOpenLinks(False); self._tree_txt.anchorClicked.connect(self._on_tree_link)
        csl.addWidget(self._tree_txt,1)
        self._cont_section.setVisible(False)
        rl.addWidget(self._cont_section,1)
        ml.addWidget(right)

        # Status bar
        self._status_bar=self.statusBar()
        self._status_bar.showMessage('Pronto. Abra um arquivo PGN.')

    def _vsep2(self):
        f=QFrame(); f.setFrameShape(QFrame.Shape.VLine)
        f.setStyleSheet('color:{}'.format(self.BORDER)); return f

    # ── Título / status ───────────────────────────────────────────────────────
    def _update_title(self):
        nome=os.path.basename(self._pgn_path) if self._pgn_path else 'Sem título'
        mod=' *' if self._modified else ''
        n_total=len(self._games); n_filt=len(self._filtered)
        if n_total>0:
            count=' ({}/{})'.format(n_filt,n_total) if n_filt!=n_total else ' ({})'.format(n_total)
        else:
            count=''
        self.setWindowTitle('PGN Database Editor — {}{}{}'.format(nome,count,mod))

    def _set_status(self,msg): self._status_bar.showMessage(msg)

    # ── Abertura ──────────────────────────────────────────────────────────────
    def _abrir(self):
        if self._modified:
            r=QMessageBox.question(self,'Descartar alterações?',
                'Há alterações não salvas. Deseja abrir um novo arquivo?')
            if r!=QMessageBox.StandardButton.Yes: return
        path,_=QFileDialog.getOpenFileName(self,'Abrir banco de dados PGN','',
                                            'PGN (*.pgn);;Todos (*.*)')
        if not path: return
        try:
            self._games = _PGNStore.from_file(path)
            self._pgn_path = path; self._modified = False
            self._is_encyc = _detect_encyclopedia(self._games)
            self._filtrar(); self._update_title()
            tag = ' [Enciclopédia]' if self._is_encyc else ''
            self._set_status('Aberto: {} — {} partida(s){} — indexando…'.format(
                os.path.basename(path), len(self._games), tag))
            self._add_recent_file(path); self._save_config()
            self._build_pos_cache_async()
        except Exception as e: QMessageBox.critical(self,'Erro ao abrir',str(e))

    def _importar(self):
        path,_=QFileDialog.getOpenFileName(self,'Importar PGN','','PGN (*.pgn);;Todos (*.*)')
        if not path: return
        try:
            with open(path,'r',encoding='utf-8-sig',errors='replace') as f: conteudo=f.read()
            novos=split_pgn_file(conteudo); self._games.extend(novos); self._modified=True
            self._filtrar(); self._update_title()
            self._set_status('Importado: {} partida(s) de {} — indexando…'.format(len(novos),os.path.basename(path)))
            self._build_pos_cache_async()
        except Exception as e: QMessageBox.critical(self,'Erro ao importar',str(e))

    # ── Salvar ────────────────────────────────────────────────────────────────
    def _salvar(self):
        if not self._pgn_path: self._salvar_como(); return
        self._escrever_arquivo(self._pgn_path)

    def _salvar_como(self):
        path,_=QFileDialog.getSaveFileName(self,'Salvar banco de dados PGN','',
                                            'PGN (*.pgn);;Todos (*.*)')
        if not path: return
        self._pgn_path=path; self._escrever_arquivo(path)

    def _escrever_arquivo(self,path):
        try:
            if os.path.isfile(path):
                import shutil
                backup=os.path.splitext(path)[0]+'_backup.pgn'
                try: shutil.copy2(path,backup)
                except Exception: pass
            with open(path, 'w', encoding='utf-8') as f:
                first = True
                for pgn in self._games:
                    if not first:
                        f.write('\n\n')
                    f.write(pgn.strip())
                    first = False
                f.write('\n')
            self._games = _PGNStore.from_file(path)
            self._modified = False; self._update_title()
            self._set_status('Salvo: {} — {} partida(s)'.format(os.path.basename(path), len(self._games)))
        except Exception as e: QMessageBox.critical(self,'Erro ao salvar',str(e))

    def _exportar_sel(self):
        idxs=self._get_selecao()
        if not idxs: QMessageBox.information(self,'Exportar','Nenhuma partida selecionada.'); return
        path,_=QFileDialog.getSaveFileName(self,'Exportar {} partida(s)'.format(len(idxs)),'',
                                            'PGN (*.pgn);;Todos (*.*)')
        if not path: return
        try:
            conteudo='\n\n'.join(self._games[i].strip() for i in idxs)+'\n'
            with open(path,'w',encoding='utf-8') as f: f.write(conteudo)
            self._set_status('Exportado: {} partida(s) → {}'.format(len(idxs),os.path.basename(path)))
        except Exception as e: QMessageBox.critical(self,'Erro ao exportar',str(e))

    def _restore_config(self):
        global BOARD_THEME
        cfg = _cfg_load()
        if not cfg.get('visual_pdf'):
            # Primeira abertura desta versão: adota o visual dos diagramas do PDF.
            cfg.update({'board_theme': 'merida', 'board_color': 'marble', 'visual_pdf': True})
            _cfg_save(cfg)
        g = cfg.get('geometry', {})
        if g.get('w') and g.get('h'):
            self.resize(g['w'], g['h'])
        if g.get('x') is not None and g.get('y') is not None:
            self.move(g['x'], g['y'])
        theme = cfg.get('board_theme', 'merida')
        if theme != BOARD_THEME:
            BOARD_THEME = theme
            act = self._tema_acts.get(theme)
            if act: act.setChecked(True)
        color = cfg.get('board_color', 'marble')
        if color != BOARD_COLOR:
            _apply_board_color(color)
            ca = self._cores_acts.get(color)
            if ca: ca.setChecked(True)
        self._rebuild_recentes_menu(cfg.get('recent_files', []))
        path_to_open = self._initial_path or cfg.get('last_file', '')
        if path_to_open and os.path.isfile(path_to_open):
            try:
                self._games = _PGNStore.from_file(path_to_open)
                self._pgn_path = path_to_open; self._modified = False
                self._filtrar(); self._update_title()
                self._set_status('Reaberto: {} — {} partida(s) — indexando…'.format(
                    os.path.basename(path_to_open), len(self._games)))
                self._build_pos_cache_async()
            except Exception: pass

    def _escolher_livro_polyglot(self):
        atual=_cfg_livro()
        path,_=QFileDialog.getOpenFileName(self,'Livro de aberturas Polyglot',
                                           os.path.dirname(atual) if atual else '',
                                           'Livro Polyglot (*.bin);;Todos (*.*)')
        if not path: return
        if not _book_moves(path,[]):
            QMessageBox.warning(self,'Livro de aberturas',
                'Este arquivo não parece um livro Polyglot (nenhum lance na posição inicial).'); return
        cfg=_cfg_load(); cfg['polyglot_book']=path; _cfg_save(cfg)
        self._act_cont.setChecked(True)
        self._update_opening_tree()
        self._set_status('Livro de aberturas: {}'.format(os.path.basename(path)))

    def _desligar_livro_polyglot(self):
        cfg=_cfg_load(); cfg['polyglot_book']=''; _cfg_save(cfg)
        self._update_opening_tree(); self._set_status('Livro de aberturas desligado.')

    def _escolher_pasta_syzygy(self):
        atual=_cfg_syzygy()
        path=QFileDialog.getExistingDirectory(self,'Pasta das tablebases Syzygy (.rtbw / .rtbz)',atual)
        if not path: return
        n=sum(1 for f in os.listdir(path) if f.lower().endswith(('.rtbw','.rtbz')))
        if not n:
            QMessageBox.warning(self,'Tablebases Syzygy','Nenhum arquivo .rtbw/.rtbz nesta pasta.'); return
        cfg=_cfg_load(); cfg['syzygy_path']=path; _cfg_save(cfg)
        self._set_status('Tablebases Syzygy: {} arquivos em {}'.format(n,path))

    def _set_tb_online(self, v):
        cfg=_cfg_load(); cfg['tb_online']=bool(v); _cfg_save(cfg)

    def _save_config(self):
        cfg = _cfg_load()
        g = self.geometry()
        cfg.update({'last_file': self._pgn_path or '',
                    'board_theme': BOARD_THEME,
                    'board_color': BOARD_COLOR,
                    'geometry': {'w': g.width(), 'h': g.height(),
                                 'x': g.x(), 'y': g.y()}})
        _cfg_save(cfg)

    def closeEvent(self, event):
        self._save_config()
        if self._on_close_callback:
            self._on_close_callback()
        event.accept()

    def _abrir_encyclopedia(self):
        if self._encyc_dlg is None:
            self._encyc_dlg = EncyclopediaDialog(self)
        self._encyc_dlg.show()
        self._encyc_dlg.raise_()
        self._encyc_dlg.activateWindow()

    def _set_board_theme(self, theme):
        global BOARD_THEME, _PIECE_CACHE
        BOARD_THEME = theme
        _PIECE_CACHE.clear()
        for tid, act in self._tema_acts.items():
            act.setChecked(tid == theme)
        self._explorer_widget.update()
        if self._viewer_win and hasattr(self._viewer_win, '_board_w'):
            self._viewer_win._board_w.update()
        if theme != 'modern':
            _prefetch_piece_set(theme)
        self._save_config()

    def _set_board_color(self, color_id):
        _apply_board_color(color_id)
        for cid, act in self._cores_acts.items():
            act.setChecked(cid == color_id)
        self._explorer_widget.update()
        if self._viewer_win and hasattr(self._viewer_win, '_board_w'):
            self._viewer_win._board_w.update()
        self._save_config()

    def _sair(self):
        if self._modified:
            r=QMessageBox.question(self,'Sair',
                'Há alterações não salvas. Deseja salvar antes de sair?',
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No|QMessageBox.StandardButton.Cancel)
            if r==QMessageBox.StandardButton.Cancel: return
            if r==QMessageBox.StandardButton.Yes: self._salvar()
        self.close()

    # ── Filtro e lista ────────────────────────────────────────────────────────
    def _filtrar(self):
        termo=self._busca_edit.text().strip().lower()
        campo=self._campo_combo.currentText()
        eco_filtro=self._eco_edit.text().strip().upper()
        res_val=self._res_combo.currentText()
        try: lmin=int(self._lmin_edit.text()) if self._lmin_edit.text().strip() else None
        except ValueError: lmin=None
        try: lmax=int(self._lmax_edit.text()) if self._lmax_edit.text().strip() else None
        except ValueError: lmax=None
        explorer_pos=self._explorer_pos; pos_cache=self._pos_cache; result=[]

        for i,pgn in enumerate(self._games):
            h=extract_headers(pgn)
            if termo:
                campos_busca={'Todos':' '.join(h.values()).lower(),
                              'Brancas':h.get('White','').lower(),'Pretas':h.get('Black','').lower(),
                              'Evento':h.get('Event','').lower(),'Local':h.get('Site','').lower(),
                              'Anotador':h.get('Annotator','').lower(),
                              'ECO':h.get('ECO','').lower(),'Resultado':h.get('Result','').lower(),
                              'Ano':h.get('Date','').lower()}
                if termo not in campos_busca.get(campo,campos_busca['Todos']): continue
            if eco_filtro:
                eco_game=h.get('ECO','').upper().strip()
                if '-' in eco_filtro:
                    eco_s,_,eco_e=eco_filtro.partition('-')
                    eco_s=eco_s.strip(); eco_e=eco_e.strip()
                    if not (eco_s<=eco_game<=eco_e): continue
                else:
                    if not eco_game.startswith(eco_filtro): continue
            if res_val and res_val!='Todos':
                if h.get('Result','')!=res_val: continue
            if lmin is not None or lmax is not None:
                _,moves_list,_=parse_clean_pgn(pgn); n=len(moves_list)
                if lmin is not None and n<lmin: continue
                if lmax is not None and n>lmax: continue
            if self._material_achados is not None and i not in self._material_achados: continue
            if explorer_pos is not None:
                cache=pos_cache.get(i)
                if not cache or explorer_pos not in cache: continue
            result.append(i)

        self._filtered=result; self._apply_sort(); self._popular_lista()
        n_total=len(self._games); n_filt=len(result)
        txt='{} partida(s)'.format(n_total)
        if n_filt!=n_total: txt+='  —  {} encontrada(s)'.format(n_filt)
        self._lbl_count.setText(txt)
        self._update_stats(); self._update_opening_tree()

    @staticmethod
    def _shorten_name(name):
        name=name.strip()
        if ',' in name:
            last,_,rest=name.partition(','); first=rest.strip()
            ini=first[0] if first else ''
            return '{},{}'.format(last.strip(),ini) if ini else last.strip()
        parts=name.split()
        if len(parts)>=2: return '{},{}'.format(parts[-1],parts[0][0])
        return name

    _RESULT_SHORT={'1-0':'1-0','0-1':'0-1','1/2-1/2':'½-½','*':'?'}

    def _popular_lista(self):
        # Preserva índice selecionado antes de limpar
        cur_row = self._listbox.currentRow()
        sel_game_idx = self._filtered[cur_row] if 0 <= cur_row < len(self._filtered) else -1

        self._listbox.clear()
        prev=self._preview_cache
        hdr=getattr(self,'_header_cache',{})
        is_e=getattr(self,'_is_encyc',False)
        for i in self._filtered:
            h = hdr.get(i) or extract_headers(self._games[i])
            num='{:>4}'.format(i+1)
            if is_e:
                eco=h.get('ECO','')[:4]
                opn=(h.get('Opening','') or h.get('Variation','') or '—')[:34]
                linha='{:}  [{:<4}] {}'.format(num,eco,opn)
            else:
                brancas=self._shorten_name(h.get('White','?'))[:14]
                pretas=self._shorten_name(h.get('Black','?'))[:14]
                result=self._RESULT_SHORT.get(h.get('Result','*'),'?')
                eco=h.get('ECO','')[:4]
                lances=prev.get(i,'')
                linha='{:}  {:<14}  {:<14}  {:<4}  {:<4}  {}'.format(num,brancas,pretas,result,eco,lances)
            self._listbox.addItem(linha)

        # Restaura seleção
        if sel_game_idx >= 0 and sel_game_idx in self._filtered:
            new_row = self._filtered.index(sel_game_idx)
            self._listbox.setCurrentRow(new_row)

    def _update_stats(self):
        idxs=self._filtered; n=len(idxs)
        if n==0:
            self._stats_count_lbl.setText('Nenhuma partida')
            self._stats_pct_lbl.setText(''); self._stats_elo_lbl.setText('')
            self._stats_bar.set_results(0,0,0); return
        w=d=b=0; elo_vals=[]
        hdr=getattr(self,'_header_cache',{})
        for i in idxs:
            h=hdr.get(i) or extract_headers(self._games[i]); r=h.get('Result','*')
            if r=='1-0': w+=1
            elif r=='0-1': b+=1
            elif r=='1/2-1/2': d+=1
            for key in ('WhiteElo','BlackElo'):
                try:
                    v=int(h.get(key,''))
                    if v>0: elo_vals.append(v)
                except ValueError: pass
        label='{} partida{}'.format(n,'s' if n!=1 else '')
        if self._explorer_pos is not None: label+=' nesta posição'
        self._stats_count_lbl.setText(label)
        self._stats_bar.set_results(w,d,b)
        if elo_vals: self._stats_elo_lbl.setText('Elo médio: {:.0f}'.format(sum(elo_vals)/len(elo_vals)))
        else: self._stats_elo_lbl.setText('Elo médio: —')
        wp=w/n; dp=d/n; bp=b/n; outros=n-w-d-b
        l1='⬜ {} ({:.0%})   = {} ({:.0%})   ⬛ {} ({:.0%})'.format(w,wp,d,dp,b,bp)
        l2='Sem resultado: {}'.format(outros) if outros else ''
        self._stats_pct_lbl.setText(l1+('\n'+l2 if l2 else ''))

    def _get_selecao(self):
        return [self._filtered[i.row()] for i in self._listbox.selectedIndexes()
                if i.row()<len(self._filtered)]

    def _seleciona_na_lista(self, idx):
        for s,fi in enumerate(self._filtered):
            if fi==idx:
                self._listbox.clearSelection()
                self._listbox.item(s).setSelected(True)
                self._listbox.scrollToItem(self._listbox.item(s))
                self._selected_idx=idx; break

    def _on_select(self):
        sel=self._listbox.selectedIndexes()
        if not sel: return
        row=sel[-1].row()
        if row<len(self._filtered):
            self._selected_idx=self._filtered[row]
            if _AC.ativo() and _AC.opcao('falar_lista'): self._falar_partida(self._selected_idx, row)

    def _falar_partida(self, idx, row):
        h=getattr(self,'_header_cache',{}).get(idx) or extract_headers(self._games[idx])
        partes=['Partida {} de {}'.format(row+1,len(self._filtered))]
        w,b=h.get('White','?'),h.get('Black','?')
        if w not in ('','?') or b not in ('','?'): partes.append('{} contra {}'.format(w,b))
        partes.append(_AC.resultado_em_palavras(h.get('Result','*')))
        ano=h.get('Date','')[:4]
        if ano.isdigit(): partes.append(ano)
        ev=h.get('Event','')
        if ev and ev!='?':
            if _AC.opcao('evento_primeiro'): partes.insert(0,ev)
            else: partes.append(ev)
        _AC.fala().dizer('. '.join(partes))

    def _abrir_por_enter(self):
        if _AC.ativo() and _AC.opcao('enter_leitor'): self._abrir_leitor()
        else: self._abrir_editor()

    def _abrir_leitor(self):
        idxs=self._get_selecao()
        if not idxs:
            if _AC.ativo(): _AC.fala().dizer('Selecione uma partida primeiro')
            return
        try:
            dlg=_AC.LeitorEstudo(self,self._games[idxs[-1]],BoardWidget)
        except Exception as e:
            QMessageBox.critical(self,'Leitor de estudo','Não foi possível abrir a partida:\n{}'.format(e)); return
        self._leitor=dlg; dlg.show(); dlg.raise_(); dlg.activateWindow(); dlg.setFocus()

    # ── Operações de edição ───────────────────────────────────────────────────
    def _nova_partida(self):
        template=('[Event "?"]\n[Site "?"]\n[Date "????.??.??"]\n'
                  '[Round "?"]\n[White "?"]\n[Black "?"]\n'
                  '[Result "*"]\n[ECO "?"]\n\n*\n')
        self._games.append(template); self._modified=True; self._filtrar()
        novo_idx=len(self._games)-1
        for s,fi in enumerate(self._filtered):
            if fi==novo_idx:
                self._listbox.clearSelection()
                self._listbox.item(s).setSelected(True)
                self._listbox.scrollToItem(self._listbox.item(s))
                self._selected_idx=novo_idx; break
        self._update_title(); self._set_status('Nova partida criada.')

    def _duplicar(self):
        if self._selected_idx is None:
            QMessageBox.information(self,'Duplicar','Selecione uma partida primeiro.'); return
        copia=self._games[self._selected_idx]
        self._games.insert(self._selected_idx+1,copia)
        self._modified=True; self._filtrar(); self._update_title()
        self._set_status('Partida {} duplicada.'.format(self._selected_idx+1))

    def _excluir(self):
        idxs=sorted(self._get_selecao(),reverse=True)
        if not idxs: QMessageBox.information(self,'Excluir','Nenhuma partida selecionada.'); return
        n=len(idxs)
        r=QMessageBox.question(self,'Excluir',
            'Excluir {} partida(s)? Esta ação não pode ser desfeita.'.format(n))
        if r!=QMessageBox.StandardButton.Yes: return
        for i in idxs: del self._games[i]
        self._selected_idx=None; self._modified=True; self._filtrar()
        self._update_title(); self._set_status('{} partida(s) excluída(s).'.format(n))

    def _mover_cima(self):
        idxs=self._get_selecao()
        if not idxs or min(idxs)==0: return
        for i in sorted(idxs):
            self._games[i-1],self._games[i]=self._games[i],self._games[i-1]
        self._modified=True; self._filtrar(); self._update_title()

    def _mover_baixo(self):
        idxs=self._get_selecao()
        if not idxs or max(idxs)>=len(self._games)-1: return
        for i in sorted(idxs,reverse=True):
            self._games[i],self._games[i+1]=self._games[i+1],self._games[i]
        self._modified=True; self._filtrar(); self._update_title()

    def _sel_todas(self): self._listbox.selectAll()

    def _limpar_busca(self):
        self._busca_edit.clear(); self._eco_edit.clear()
        self._res_combo.setCurrentIndex(0)
        self._lmin_edit.clear(); self._lmax_edit.clear()
        self._move_seq_pos = None

    # ── Editor ────────────────────────────────────────────────────────────────
    def _abrir_editor(self):
        idxs=self._get_selecao()
        if not idxs: QMessageBox.information(self,'Editar','Selecione uma partida primeiro.'); return
        self._abrir_no_editor(idxs[-1])

    def _abrir_no_editor(self, idx, perguntar=True):
        """Abre a partida idx no editor (reaproveita a janela aberta). perguntar=False quando quem chama
        já confirmou o salvamento (botões Partida anterior/Próxima do editor)."""
        try:
            pgn_text=self._games[idx]
            h,moves_list,result,intro,move_comments,variants,var_comments=parse_pgn_completo(pgn_text)
            titulo='Editor — {} vs {} ({})'.format(h.get('White','?'),h.get('Black','?'),h.get('Event','?'))

            if self._viewer_win and self._viewer_win.isVisible():
                viewer=self._viewer_win
                if perguntar and not viewer._confirma_salvar(): return
                viewer.setWindowTitle(titulo)
                viewer._headers=h
                viewer._moves=moves_list; viewer._positions=build_positions(moves_list, h.get('FEN') or INIT_FEN)
                viewer._idx=0
                viewer._var_active=False; viewer._var_moves=[]; viewer._var_positions=[]
                viewer._var_idx=0; viewer._var_origin=0; viewer._var_vi=0; viewer._var_side_base=0
                viewer._sub_var_data={}; viewer._editing_var_cmt=None; viewer._last_var_key=None
                viewer._undo_stack=[]; viewer._redo_stack=[]
                viewer._analysis_errors={}; viewer._analysis_scores={}
                viewer._sf_desligar()
                viewer._game_idx=idx; viewer._raw_pgn=pgn_text
                viewer._var_comments=var_comments
                viewer._on_save_callback=lambda pgn_novo,i=idx: self._on_save_from_editor(pgn_novo,i)
                viewer.load_comments(intro,move_comments,variants,var_comments)
                viewer._refresh_board_interactive(); viewer._go(0)
                viewer._update_header_display()
                viewer._marcar_salvo()
                self._seleciona_na_lista(idx)
                self._ir_lance_material(viewer, idx)
                viewer.raise_(); viewer.activateWindow(); return

            viewer=BoardViewer(self,moves_list,h)
            viewer.setWindowTitle(titulo)
            viewer._source_filepath=getattr(self,'_pgn_path',None)
            viewer._game_idx=idx; viewer._raw_pgn=pgn_text
            viewer._var_comments=var_comments
            viewer._on_save_callback=lambda pgn_novo,i=idx: self._on_save_from_editor(pgn_novo,i)
            viewer.load_comments(intro,move_comments,variants)
            viewer._refresh_board_interactive()
            viewer._marcar_salvo()
            self._viewer_win=viewer; viewer.show()
            self._ir_lance_material(viewer, idx)
        except Exception as e:
            import traceback
            QMessageBox.critical(self,'Erro ao abrir editor',
                '{}: {}\n\n{}'.format(type(e).__name__,e,traceback.format_exc()[-400:]))

    def _on_save_from_editor(self,pgn_novo,idx):
        self._games[idx]=pgn_novo; self._modified=True
        self._filtrar(); self._update_title()
        self._set_status('Partida {} atualizada pelo editor.'.format(idx+1))

    def _exportar_pdf_sel(self):
        idxs=self._get_selecao()
        if not idxs: QMessageBox.information(self,'Exportar PDF','Nenhuma partida selecionada.'); return
        games=[self._games[i] for i in idxs]
        path,_=QFileDialog.getSaveFileName(self,'Exportar {} partida(s) como PDF'.format(len(idxs)),'',
                                            'PDF (*.pdf);;Todos (*.*)')
        if not path: return
        src=getattr(self,'_pgn_path',None)
        is_encyc=_detect_encyclopedia(games)
        if is_encyc:
            resp=QMessageBox.question(self,'Enciclopédia de aberturas detectada',
                'Este banco parece ser uma enciclopédia de aberturas.\n\n'
                'Deseja exportar no formato Enciclopédia (layout compacto por ECO)\n'
                'ou no formato Partidas normal?',
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes)
            use_encyc=(resp==QMessageBox.StandardButton.Yes)
        else:
            use_encyc=False
        if not use_encyc:
            resp2=QMessageBox.question(self,'Diagrama colorido',
                'Deseja usar diagramas coloridos no PDF?',
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            use_color=(resp2==QMessageBox.StandardButton.Yes)
        try:
            if use_encyc:
                _gerar_pdf_encyclopedia(games,path,source_path=src)
            else:
                _gerar_pdf_lista(games,path,source_path=src,colored_diag=use_color)
            self._set_status('PDF gerado: {} partida(s) → {}'.format(len(idxs),os.path.basename(path)))
            import subprocess
            if sys.platform=='win32': os.startfile(path)
            elif sys.platform=='darwin': subprocess.call(['open',path])
            else: subprocess.call(['xdg-open',path])
        except ImportError:
            QMessageBox.critical(self,'ReportLab não encontrado','Instale com: pip install reportlab')
        except Exception as e:
            QMessageBox.critical(self,'Erro ao gerar PDF',str(e))

    def _exportar_pdf_livro_sel(self):
        """PDF com cara de livro pelo PGN para Livro (05/11/2026): capa, sumário, duas colunas, diagramas,
        quadro da partida; o visual vem do arquivo de estilo (.toml) escolhido."""
        from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QFormLayout, QDialogButtonBox, QCheckBox
        idxs=self._get_selecao()
        if not idxs:
            if not self._filtered:
                QMessageBox.information(self,'Exportar PDF Livro','Nenhuma partida no banco.'); return
            r=QMessageBox.question(self,'Exportar PDF Livro',
                'Nenhuma partida selecionada. Exportar todas as {} partidas da lista?'.format(len(self._filtered)))
            if r!=QMessageBox.StandardButton.Yes: return
            idxs=list(self._filtered)
        try:
            pl=_pgn_livro()
        except Exception as e:
            QMessageBox.critical(self,'PGN para Livro','Não foi possível carregar o módulo do livro:\n{}'.format(e)); return
        pasta=_pasta_livro()
        estilos=[('Padrão', os.path.join(pasta,'estilo_livro.toml'))]
        d_est=os.path.join(pasta,'estilos')
        if os.path.isdir(d_est):
            estilos+=[(os.path.splitext(f)[0], os.path.join(d_est,f)) for f in sorted(os.listdir(d_est)) if f.endswith('.toml')]
        src=getattr(self,'_pgn_path',None)
        nome_base=os.path.splitext(os.path.basename(src))[0] if src else 'Livro'

        dlg=QDialog(self); dlg.setWindowTitle('Exportar PDF Livro — {} partida(s)'.format(len(idxs)))
        lay=QVBoxLayout(dlg); form=QFormLayout(); lay.addLayout(form)
        cb_est=QComboBox(); [cb_est.addItem(n,p) for n,p in estilos]
        ed_tit=QLineEdit(); ed_aut=QLineEdit(); ed_capa=QLineEdit()
        ed_tit.setPlaceholderText('(o do estilo ou o nome do arquivo)'); ed_aut.setPlaceholderText('(o do estilo)')
        ed_capa.setPlaceholderText('(sem capa, ou a do estilo)')
        # 06/12/2026 (PGN-To-HTML-2): capa gerada por modelo, fonte de diagrama
        cb_modelo=QComboBox(); cb_modelo.addItem('(não gerar: usar a imagem acima)','')
        try:
            from capa_modelos import cover as _cv
            [cb_modelo.addItem(l.name, l.id) for l in _cv.LAYOUTS if not l.uses_image]
        except Exception:
            pass
        ed_sub=QLineEdit(); ed_sub.setPlaceholderText('(subtítulo da capa gerada, opcional)')
        cb_fonte=QComboBox()
        for n,v in (('Desenho próprio (o do estilo)',''),('Cuernavaca','cuernavaca'),('Tepoztlan','tepoztlan'),('Jiutepec','jiutepec')):
            cb_fonte.addItem(n,v)
        def _preenche():
            try:
                E=pl.carregar_estilo(cb_est.currentData()); lv=E.get('livro',{})
            except Exception:
                return
            ed_tit.setText(lv.get('titulo','') or ''); ed_aut.setText(lv.get('autor','') or '')
            capa=lv.get('capa','') or ''
            if capa.lower().startswith('modelo:'):
                i=cb_modelo.findData(capa[7:].split('.')[0]); cb_modelo.setCurrentIndex(max(i,0)); capa=''
            else:
                cb_modelo.setCurrentIndex(0)
            ed_capa.setText(capa); ed_sub.setText(lv.get('subtitulo','') or '')
            i=cb_fonte.findData((E.get('diagramas',{}).get('fonte') or '').lower()); cb_fonte.setCurrentIndex(max(i,0))
        cb_est.currentIndexChanged.connect(lambda _i: _preenche())
        b_capa=QPushButton('…'); b_capa.setFixedWidth(28)
        def _escolhe_capa():
            p,_=QFileDialog.getOpenFileName(dlg,'Imagem da capa','','Imagens (*.jpg *.jpeg *.png);;Todos (*.*)')
            if p: ed_capa.setText(p)
        b_capa.clicked.connect(_escolhe_capa)
        lin_capa=QWidget(); lc=QHBoxLayout(lin_capa); lc.setContentsMargins(0,0,0,0); lc.addWidget(ed_capa); lc.addWidget(b_capa)
        form.addRow('Estilo:',cb_est); form.addRow('Título:',ed_tit); form.addRow('Autor:',ed_aut); form.addRow('Capa:',lin_capa)
        form.addRow('Capa gerada:',cb_modelo); form.addRow('Subtítulo:',ed_sub); form.addRow('Fonte do diagrama:',cb_fonte)
        cb_abrir=QCheckBox('Abrir o livro ao terminar'); cb_abrir.setChecked(True); lay.addWidget(cb_abrir)
        bb=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject); lay.addWidget(bb)
        _preenche()
        if dlg.exec()!=QDialog.DialogCode.Accepted: return
        # EPUB, Word e HTML (06/12/2026): o pgn_livro escolhe o formato pela extensão
        path,filtro=QFileDialog.getSaveFileName(self,'Salvar Livro',(ed_tit.text().strip() or nome_base)+'.pdf',
                                          'PDF (*.pdf);;EPUB (*.epub);;Word (*.docx);;HTML (*.html)')
        if not path: return
        ext={'EPUB':'.epub','Word':'.docx','HTML':'.html'}.get((filtro or '').split(' ')[0],'.pdf')
        if os.path.splitext(path)[1].lower() not in ('.pdf','.epub','.docx','.html','.htm'):
            path=os.path.splitext(path)[0]+ext
        if not path: return
        import tempfile
        tmp=None
        try:
            E=pl.carregar_estilo(cb_est.currentData())
            E['livro']['titulo']=ed_tit.text().strip() or nome_base
            E['livro']['autor']=ed_aut.text().strip()
            capa=ed_capa.text().strip()
            if cb_modelo.currentData(): capa='modelo:'+cb_modelo.currentData()
            if capa: E['livro']['capa']=capa
            else: E['livro'].pop('capa',None)
            E['livro']['subtitulo']=ed_sub.text().strip()
            E['diagramas']['fonte']=cb_fonte.currentData()
            fd,tmp=tempfile.mkstemp(suffix='.pgn'); os.close(fd)
            with open(tmp,'w',encoding='utf-8') as f:
                f.write('\n\n'.join(self._games[i].strip() for i in idxs)+'\n')
            self._set_status('Gerando o livro...'); QApplication.processEvents()
            n,p=pl.gerar(tmp,path,E)
            self._set_status('Livro: {} entradas, {} partidas → {}'.format(n,p,os.path.basename(path)))
            av=getattr(pl,'ULTIMA_VALIDACAO',[])          # validador (06/12/2026)
            if av:
                QMessageBox.warning(self,'Validação do PGN',pl.relatorio_validacao(av))
            if cb_abrir.isChecked():
                import subprocess
                if sys.platform=='win32': os.startfile(path)
                elif sys.platform=='darwin': subprocess.call(['open',path])
                else: subprocess.call(['xdg-open',path])
        except Exception as e:
            import traceback
            QMessageBox.critical(self,'Erro ao gerar PDF Livro','{}\n\n{}'.format(e,traceback.format_exc()[-600:]))
        finally:
            if tmp and os.path.exists(tmp):
                try: os.remove(tmp)
                except OSError: pass

    def _exportar_html_sel(self):
        self._exportar_html_impl(mobile=False)

    def _exportar_html_mobile_sel(self):
        self._exportar_html_impl(mobile=True)

    def _exportar_html_impl(self, mobile=False):
        idxs=self._get_selecao()
        label='HTML Mobile' if mobile else 'HTML'
        if not idxs:
            QMessageBox.information(self,'Exportar '+label,'Nenhuma partida selecionada.'); return
        path,_=QFileDialog.getSaveFileName(self,
            'Exportar {} partida(s) como {}'.format(len(idxs),label),'','HTML (*.html);;Todos (*.*)')
        if not path: return
        try:
            games=[self._games[i] for i in idxs]
            _gerar_html(games,path,source_path=getattr(self,'_pgn_path',None),mobile=mobile)
            self._set_status('{} gerado: {} partida(s) → {}'.format(label,len(idxs),os.path.basename(path)))
            if sys.platform=='win32': os.startfile(path)
            elif sys.platform=='darwin': import subprocess; subprocess.call(['open',path])
            else: import subprocess; subprocess.call(['xdg-open',path])
        except Exception as e:
            QMessageBox.critical(self,'Erro ao gerar '+label,str(e))

    # ── Info / menu contexto ──────────────────────────────────────────────────
    def _info_partida(self):
        if self._selected_idx is None:
            QMessageBox.information(self,'Informações','Nenhuma partida selecionada.'); return
        pgn=self._games[self._selected_idx]; h=extract_headers(pgn)
        body=re.sub(r'\[.*?\]\s*','',pgn,flags=re.DOTALL)
        n_lances=len(re.findall(r'\b\d+\.',body))
        n_coments=len(re.findall(r'\{[^}]*\}',pgn))
        n_var=len(re.findall(r'\(',pgn))
        info='\n'.join('{}: {}'.format(k,v) for k,v in h.items())
        info+='\n\nNúmero de lances: ~{}\nComentários: {}\nVariantes: {}'.format(n_lances,n_coments,n_var)
        QMessageBox.information(self,'Partida {}'.format(self._selected_idx+1),info)

    def _menu_contexto(self,pos):
        menu=QMenu(self)
        menu.addAction('▶ Abrir no editor', self._abrir_editor)
        menu.addAction('📋 Detalhes...', self._mostrar_detalhes_popup)
        menu.addAction('✏ Editar cabeçalhos...', self._editar_cabecalhos_popup)
        menu.addAction('✏ Editar campo em lote...', self._editar_campo_lote)
        menu.addSeparator()
        menu.addAction('⧉ Duplicar', self._duplicar)
        menu.addAction('↑ Mover para cima', self._mover_cima)
        menu.addAction('↓ Mover para baixo', self._mover_baixo)
        menu.addSeparator()
        menu.addAction('⤓ Exportar seleção', self._exportar_sel)
        menu.addSeparator()
        menu.addAction('✕ Excluir', self._excluir)
        menu.exec(self._listbox.mapToGlobal(pos))

    def _mostrar_detalhes_popup(self):
        idx=self._selected_idx
        if idx is None: return
        pgn=self._games[idx]; h=extract_headers(pgn)
        dlg=QDialog(self); dlg.setWindowTitle('Detalhes — Partida {}'.format(idx+1))
        dlg.resize(420,380); dlg.setModal(True)
        vl=QVBoxLayout(dlg)
        lbl=QLabel('Partida {}'.format(idx+1))
        lbl.setStyleSheet('background:{};color:#fff;font:bold 12pt Atkinson Hyperlegible;padding:6px 12px'.format(self.ACCENT))
        vl.addWidget(lbl)
        txt=QTextBrowser()
        for k,v in h.items():
            txt.append('<b>{}:</b> {}'.format(_he(k),_he(v)))
        vl.addWidget(txt,1)
        btn=QPushButton('Fechar'); btn.clicked.connect(dlg.accept)
        btn.setStyleSheet('background:{};color:#fff;padding:4px'.format(self.ACCENT))
        vl.addWidget(btn); dlg.exec()

    def _editar_cabecalhos_popup(self):
        idx=self._selected_idx
        if idx is None: return
        pgn=self._games[idx]; h=extract_headers(pgn)
        dlg=QDialog(self); dlg.setWindowTitle('Editar cabeçalhos — Partida {}'.format(idx+1))
        dlg.resize(400,400); dlg.setModal(True)
        vl=QVBoxLayout(dlg)
        lbl=QLabel('Editar cabeçalhos')
        lbl.setStyleSheet('background:{};color:#fff;font:bold 12pt Atkinson Hyperlegible;padding:6px 12px'.format(self.ACCENT))
        vl.addWidget(lbl)
        campos_f=QWidget(); cl4=QGridLayout(campos_f); vl.addWidget(campos_f)
        fields={}
        for row,campo in enumerate(['White','Black','Event','Site','Date','Round','Result','ECO','Annotator']):
            lbl2=QLabel('{}:'.format(campo)); lbl2.setStyleSheet('font:10pt Atkinson Hyperlegible;color:{}'.format(self.TEXT_DIM))
            e=QLineEdit(h.get(campo,'')); e.setStyleSheet('font:11pt Atkinson Hyperlegible')
            cl4.addWidget(lbl2,row,0); cl4.addWidget(e,row,1); fields[campo]=e
        btns_w=QWidget(); bl2=QHBoxLayout(btns_w)
        def aplicar():
            pgn_novo=self._games[idx]; h_atual=extract_headers(pgn_novo)
            for campo,e in fields.items():
                novo=e.text(); antigo=h_atual.get(campo)
                if antigo is not None:
                    pgn_novo=pgn_novo.replace('[{} "{}"]'.format(campo,antigo),
                                              '[{} "{}"]'.format(campo,novo))
                elif novo:
                    pgn_novo='[{} "{}"]\n'.format(campo,novo)+pgn_novo
            self._games[idx]=pgn_novo; self._modified=True
            self._pos_cache.pop(idx,None); self._filtrar(); self._update_title(); dlg.accept()
        btn_ok=QPushButton('Aplicar'); btn_ok.clicked.connect(aplicar)
        btn_ok.setStyleSheet('background:{};color:#fff;padding:4px'.format(self.ACCENT))
        btn_cancel=QPushButton('Cancelar'); btn_cancel.clicked.connect(dlg.reject)
        bl2.addWidget(btn_ok,1); bl2.addWidget(btn_cancel,1)
        vl.addWidget(btns_w); dlg.exec()

    # ── Ordenação por coluna ──────────────────────────────────────────────────
    def _sort_by(self, col):
        if self._sort_col == col:
            self._sort_asc = not self._sort_asc
        else:
            self._sort_col = col; self._sort_asc = True
        self._update_sort_indicators()
        self._apply_sort(); self._popular_lista()

    def _update_sort_indicators(self):
        for name, btn in self._sort_hdrs.items():
            if name == self._sort_col:
                btn.setText(name + (' ▲' if self._sort_asc else ' ▼'))
                btn.setStyleSheet(
                    'QPushButton{{font:bold 10pt Atkinson Hyperlegible;color:{};background:transparent;'
                    'border:none;text-align:left;padding:0 2px;}}'.format(self.ACCENT))
            else:
                btn.setText(name)
                btn.setStyleSheet(
                    'QPushButton{{font:bold 10pt Atkinson Hyperlegible;color:{};background:transparent;'
                    'border:none;text-align:left;padding:0 2px;}}'
                    'QPushButton:hover{{color:{}}}'.format(self.TEXT, self.ACCENT))

    def _apply_sort(self):
        if not self._sort_col: return
        col = self._sort_col
        def key(i):
            h = extract_headers(self._games[i])
            if col == 'Brancas': return h.get('White','').lower()
            if col == 'Pretas':  return h.get('Black','').lower()
            if col == 'Res':     return h.get('Result','*')
            if col == 'ECO':     return h.get('ECO','').upper()
            if col == 'Lances':  return self._full_move_counts.get(i, 0)
            return ''
        self._filtered.sort(key=key, reverse=not self._sort_asc)

    # ── Arquivos recentes ─────────────────────────────────────────────────────
    def _add_recent_file(self, path):
        cfg = _cfg_load()
        recentes = cfg.get('recent_files', [])
        if path in recentes: recentes.remove(path)
        recentes.insert(0, path)
        cfg['recent_files'] = recentes[:10]
        _cfg_save(cfg)
        self._rebuild_recentes_menu(cfg['recent_files'])

    def _rebuild_recentes_menu(self, recentes=None):
        if recentes is None:
            recentes = _cfg_load().get('recent_files', [])
        self._menu_recentes.clear()
        if not recentes:
            a = self._menu_recentes.addAction('(Nenhum arquivo recente)')
            a.setEnabled(False); return
        for path in recentes:
            self._menu_recentes.addAction(os.path.basename(path),
                                          lambda p=path: self._abrir_recente(p))

    def _abrir_recente(self, path):
        if not os.path.isfile(path):
            QMessageBox.warning(self, 'Arquivo não encontrado',
                                'O arquivo não existe mais:\n{}'.format(path))
            cfg = _cfg_load()
            cfg['recent_files'] = [p for p in cfg.get('recent_files', []) if p != path]
            _cfg_save(cfg); self._rebuild_recentes_menu(cfg['recent_files']); return
        if self._modified:
            r = QMessageBox.question(self, 'Descartar alterações?',
                                     'Há alterações não salvas. Deseja abrir outro arquivo?')
            if r != QMessageBox.StandardButton.Yes: return
        try:
            self._games = _PGNStore.from_file(path)
            self._pgn_path = path; self._modified = False
            self._is_encyc = _detect_encyclopedia(self._games)
            self._filtrar(); self._update_title()
            self._set_status('Aberto: {} — {} partida(s) — indexando…'.format(
                os.path.basename(path), len(self._games)))
            self._add_recent_file(path); self._save_config()
            self._build_pos_cache_async()
        except Exception as e:
            QMessageBox.critical(self, 'Erro ao abrir', str(e))

    # ── Edição em lote ────────────────────────────────────────────────────────
    def _editar_campo_lote(self):
        idxs = self._get_selecao()
        if len(idxs) < 2:
            QMessageBox.information(self, 'Editar em lote',
                                    'Selecione 2 ou mais partidas para editar em lote.'); return
        dlg = QDialog(self); dlg.setWindowTitle('Editar campo em lote')
        dlg.setModal(True); dlg.resize(360, 170); vl = QVBoxLayout(dlg)
        lbl_h = QLabel('Editar campo em {} partidas selecionadas'.format(len(idxs)))
        lbl_h.setStyleSheet('background:{};color:#fff;font:bold 11pt Atkinson Hyperlegible;padding:6px 10px'.format(self.ACCENT))
        vl.addWidget(lbl_h)
        gw = QWidget(); gl = QGridLayout(gw)
        gl.addWidget(QLabel('Campo:'), 0, 0)
        campo_combo = QComboBox()
        campo_combo.addItems(['White','Black','Event','Site','Round','Result','ECO','Annotator'])
        gl.addWidget(campo_combo, 0, 1)
        gl.addWidget(QLabel('Novo valor:'), 1, 0)
        valor_edit = QLineEdit(); gl.addWidget(valor_edit, 1, 1)
        vl.addWidget(gw)
        btns = QWidget(); bl = QHBoxLayout(btns)
        btn_ok = QPushButton('Aplicar a {} partidas'.format(len(idxs)))
        btn_ok.setStyleSheet('background:{};color:#fff;padding:4px 10px'.format(self.ACCENT))
        btn_cancel = QPushButton('Cancelar')
        bl.addWidget(btn_ok); bl.addWidget(btn_cancel); vl.addWidget(btns)
        btn_cancel.clicked.connect(dlg.reject)
        def aplicar():
            campo = campo_combo.currentText(); novo_val = valor_edit.text()
            for i in idxs:
                pgn = self._games[i]; h = extract_headers(pgn); antigo = h.get(campo)
                if antigo is not None:
                    pgn = pgn.replace('[{} "{}"]'.format(campo, antigo),
                                      '[{} "{}"]'.format(campo, novo_val))
                elif novo_val:
                    pgn = '[{} "{}"]\n'.format(campo, novo_val) + pgn
                self._games[i] = pgn; self._pos_cache.pop(i, None)
            self._modified = True; self._filtrar(); self._update_title()
            self._set_status('{} partidas: {} = "{}"'.format(len(idxs), campo, novo_val))
            dlg.accept()
        btn_ok.clicked.connect(aplicar); dlg.exec()

    # ── Busca por lances ──────────────────────────────────────────────────────
    def _busca_lances(self):
        texto, ok = QInputDialog.getText(self, 'Busca por lances',
            'Digite a sequência de lances (ex: 1.e4 e5 2.Nf3 Nc6):')
        if not ok or not texto.strip():
            return
        # Parse the move sequence into a position frozenset
        try:
            board, side, castling, ep = fen_to_board(INIT_FEN)
            tokens = re.sub(r'\d+\.+', ' ', texto).split()
            moves_parsed = [t.strip() for t in tokens if t.strip() and not re.match(r'^[\*\d]', t)]
            for san in moves_parsed:
                board, castling, ep = apply_san(board, san, side, castling, ep)
                side = 'b' if side == 'w' else 'w'
            pos_h = _pos_hash(board)
            self._move_seq_pos = pos_h
            self._explorer_pos = pos_h
            self._filtrar()
            n = len(self._filtered)
            self._set_status('Busca por lances: "{}" → {} partida(s) encontrada(s)'.format(texto.strip(), n))
            self._explorer_filter_lbl.setText('Lance')
        except Exception as e:
            QMessageBox.warning(self, 'Busca por lances',
                'Não foi possível processar a sequência.\nErro: {}'.format(str(e)))

    # ── Busca por material (07/11/2026) ───────────────────────────────────────
    def _dialogo_material(self):
        if not len(self._games): QMessageBox.information(self,'Busca por material','Abra um banco primeiro.'); return
        from PyQt6.QtWidgets import QFormLayout, QCheckBox, QDialogButtonBox
        dlg=QDialog(self); dlg.setWindowTitle('Busca por material'); f=QFormLayout(dlg)
        f.addRow(QLabel('Peças além do rei: D dama, T torre, B bispo, C cavalo.\n'
                        'Ex.: brancas T e pretas T, peões "diferença" 1 = torre contra torre com peão a mais.'))
        ed_b=QLineEdit(); ed_b.setPlaceholderText('ex.: T   (vazio = só o rei)')
        ed_p=QLineEdit(); ed_p.setPlaceholderText('ex.: T')
        cb=QComboBox(); cb.addItems(['qualquer número','exatos','diferença'])
        sp_b=QSpinBox(); sp_b.setRange(0,8); sp_p=QSpinBox(); sp_p.setRange(0,8)
        sp_d=QSpinBox(); sp_d.setRange(-8,8); sp_d.setValue(1)
        chk=QCheckBox('Qualquer cor (acha também com as cores trocadas)'); chk.setChecked(True)
        sp_n=QSpinBox(); sp_n.setRange(0,20); sp_n.setValue(1)
        f.addRow('Peças das brancas:',ed_b); f.addRow('Peças das pretas:',ed_p); f.addRow('Peões:',cb)
        f.addRow('Peões das brancas (exatos):',sp_b); f.addRow('Peões das pretas (exatos):',sp_p)
        f.addRow('Peões a mais das brancas (diferença):',sp_d); f.addRow(chk)
        f.addRow('Durante pelo menos quantos lances:',sp_n)
        def ajustar():
            m=cb.currentIndex(); sp_b.setEnabled(m==1); sp_p.setEnabled(m==1); sp_d.setEnabled(m==2)
        cb.currentIndexChanged.connect(ajustar); ajustar()
        bb=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject); f.addRow(bb)
        if dlg.exec()!=QDialog.DialogCode.Accepted: return
        br=_material_pedido(ed_b.text()); pr=_material_pedido(ed_p.text())
        if br is None or pr is None:
            QMessageBox.warning(self,'Busca por material','Use só as letras D, T, B e C (o rei não se escreve).'); return
        peoes=[('qualquer',),('exatos',sp_b.value(),sp_p.value()),('diferenca',sp_d.value())][cb.currentIndex()]
        nome=lambda d: ''.join(l*d[k] for l,k in (('D','q'),('T','r'),('B','b'),('C','n'))) or 'R'
        descr='{} x {}'.format(nome(br),nome(pr))
        if peoes[0]=='exatos': descr+=', peões {} x {}'.format(peoes[1],peoes[2])
        elif peoes[0]=='diferenca': descr+=', brancas com {} peão(ões) a mais'.format(peoes[1])
        self._rodar_material(br,pr,peoes,max(1,2*sp_n.value()),chk.isChecked(),descr)

    def _rodar_material(self, br, pr, peoes, min_pos, ambas, descr):
        """Monta o índice (só na 1ª vez para este arquivo) e busca, numa thread."""
        self._material_gen+=1; gen=self._material_gen
        slots=self._games.snapshot_slots(); n=len(slots); path=self._pgn_path
        chave=_posdb_key(path) if path else None
        indice=self._material_indice if self._material_indice and self._material_indice[0]==chave else None
        def worker():
            dados=indice[1] if indice else (_material_carregar(chave,n) if chave else None)
            if dados is None:
                dados=[]; leitor=_PGNStore(path=path,slots=slots)
                for i,pgn in enumerate(leitor):
                    if gen!=self._material_gen: return
                    try: dados.append(_material_trechos(pgn))
                    except Exception: dados.append(b'')
                    if (i+1)%2000==0:
                        self._aviso.chamar.emit(lambda d=i+1: self._set_status(
                            'Criando o índice de material (só na 1ª vez): {:,} / {:,}'.format(d,n).replace(',','.')))
                if chave: _material_gravar(chave,dados)
            self._material_indice=(chave,dados)
            achados={}
            for i,s in enumerate(slots):
                tr=dados[i] if isinstance(s,tuple) else _material_trechos(s)   # partida editada: na hora
                ply=_material_acha(tr,br,pr,peoes,min_pos,ambas)
                if ply is not None: achados[i]=ply
            self._aviso.chamar.emit(lambda: self._fim_material(gen,achados,descr))
        self._set_status('Busca por material: {}…'.format(descr))
        threading.Thread(target=worker,daemon=True).start()

    def _fim_material(self, gen, achados, descr):
        if gen!=self._material_gen: return
        self._material_achados=achados; self._filtrar()
        self._explorer_filter_lbl.setText('Material')
        msg='Busca por material: {} → {:,} partida(s). O Editor abre no lance em que o material aparece. ⌂ Início limpa.'.format(
            descr,len(self._filtered)).replace('{:,}'.format(len(self._filtered)),'{:,}'.format(len(self._filtered)).replace(',','.'))
        self._set_status(msg)
        if _AC.ativo(): _AC.fala().dizer('{} partidas encontradas'.format(len(self._filtered)))

    def _ir_lance_material(self, viewer, idx):
        ply=(self._material_achados or {}).get(idx)
        if ply: viewer._go(ply)

    # ── Localizador de Jogadores ──────────────────────────────────────────────
    def _collect_players(self):
        players = {}  # name → {jogos, v, d, e, elos, years}
        for pgn in self._games:
            h = extract_headers(pgn)
            res = h.get('Result', '*')
            try: year = int(h.get('Date', '????')[:4])
            except ValueError: year = None
            for color in ('White', 'Black'):
                name = h.get(color, '').strip()
                if not name or name == '?': continue
                if name not in players:
                    players[name] = {'jogos': 0, 'v': 0, 'd': 0, 'e': 0, 'elos': [], 'years': []}
                p = players[name]
                p['jogos'] += 1
                if color == 'White':
                    if res == '1-0': p['v'] += 1
                    elif res == '0-1': p['d'] += 1
                    elif res == '1/2-1/2': p['e'] += 1
                    elo_key = 'WhiteElo'
                else:
                    if res == '0-1': p['v'] += 1
                    elif res == '1-0': p['d'] += 1
                    elif res == '1/2-1/2': p['e'] += 1
                    elo_key = 'BlackElo'
                try:
                    elo = int(h.get(elo_key, ''))
                    if elo > 0: p['elos'].append(elo)
                except ValueError: pass
                if year: p['years'].append(year)
        return players

    def _player_finder(self):
        players = self._collect_players()
        if not players:
            QMessageBox.information(self, 'Jogadores', 'Nenhum jogador encontrado.'); return

        dlg = QDialog(self); dlg.setWindowTitle('Localizador de Jogadores')
        dlg.resize(700, 500); dlg.setModal(True)
        vl = QVBoxLayout(dlg)

        lbl = QLabel(' Jogadores ({})'.format(len(players)))
        lbl.setStyleSheet('background:{};color:#fff;font:bold 11pt Atkinson Hyperlegible;padding:6px'.format(self.ACCENT))
        vl.addWidget(lbl)

        search = QLineEdit(); search.setPlaceholderText('Filtrar jogador...')
        search.setStyleSheet('border:1px solid {};border-radius:3px;padding:3px 6px;font:11pt Atkinson Hyperlegible'.format(self.BORDER))
        vl.addWidget(search)

        tbl = QTableWidget(); tbl.setColumnCount(7)
        tbl.setHorizontalHeaderLabels(['Jogador','Jogos','V%','E%','D%','Elo médio','Período'])
        tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in range(1, 7): tbl.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tbl.setSortingEnabled(True)
        tbl.setStyleSheet('QTableWidget{border:none;font:11pt Atkinson Hyperlegible;}')
        vl.addWidget(tbl, 1)

        sorted_players = sorted(players.items(), key=lambda x: -x[1]['jogos'])

        def _pct(n, total): return '{:.0f}%'.format(100*n/total) if total else '0%'
        def _populate(filtro=''):
            tbl.setSortingEnabled(False)
            tbl.setRowCount(0)
            for name, p in sorted_players:
                if filtro and filtro.lower() not in name.lower(): continue
                j = p['jogos']; v = p['v']; d = p['d']; e = p['e']
                elo = '{:.0f}'.format(sum(p['elos'])/len(p['elos'])) if p['elos'] else '—'
                periodo = '{}-{}'.format(min(p['years']), max(p['years'])) if p['years'] else '—'
                r = tbl.rowCount(); tbl.insertRow(r)
                tbl.setItem(r,0,QTableWidgetItem(name))
                for c,val in enumerate([str(j),_pct(v,j),_pct(e,j),_pct(d,j),elo,periodo],1):
                    it = QTableWidgetItem(val)
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    tbl.setItem(r,c,it)
            tbl.setSortingEnabled(True)
        _populate()
        search.textChanged.connect(_populate)

        def _on_double_click(row, _col):
            name_item = tbl.item(row, 0)
            if name_item:
                name = name_item.text()
                self._busca_edit.setText(name)
                self._campo_combo.setCurrentText('Todos')
                self._filtrar()
                dlg.accept()
        tbl.cellDoubleClicked.connect(_on_double_click)

        btn_fechar = QPushButton('Fechar')
        btn_fechar.setStyleSheet('background:{};color:#fff;padding:4px 16px'.format(self.ACCENT))
        btn_fechar.clicked.connect(dlg.accept)
        vl.addWidget(btn_fechar, 0, Qt.AlignmentFlag.AlignRight)
        dlg.exec()

    # ── Cruzamento (H2H) ──────────────────────────────────────────────────────
    def _crosstable(self):
        all_players = sorted({
            h.get('White','').strip() for pgn in self._games
            for h in [extract_headers(pgn)] if h.get('White','').strip() and h.get('White','') != '?'
        } | {
            h.get('Black','').strip() for pgn in self._games
            for h in [extract_headers(pgn)] if h.get('Black','').strip() and h.get('Black','') != '?'
        })

        dlg = QDialog(self); dlg.setWindowTitle('Cruzamento (Head-to-Head)')
        dlg.resize(680, 520); dlg.setModal(True)
        vl = QVBoxLayout(dlg)

        lbl = QLabel(' Cruzamento de Jogadores')
        lbl.setStyleSheet('background:{};color:#fff;font:bold 11pt Atkinson Hyperlegible;padding:6px'.format(self.ACCENT))
        vl.addWidget(lbl)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel('Jogador 1:'))
        cb1 = QComboBox(); cb1.setEditable(True); cb1.addItems(all_players)
        cb1.setStyleSheet('font:11pt Atkinson Hyperlegible'); row1.addWidget(cb1, 1)
        row1.addWidget(QLabel('  vs  '))
        cb2 = QComboBox(); cb2.setEditable(True); cb2.addItems(all_players)
        cb2.setStyleSheet('font:11pt Atkinson Hyperlegible'); row1.addWidget(cb2, 1)
        btn_calc = QPushButton('Calcular')
        btn_calc.setStyleSheet('background:{};color:#fff;padding:4px 10px'.format(self.ACCENT))
        row1.addWidget(btn_calc)
        vl.addLayout(row1)

        summary_lbl = QLabel('')
        summary_lbl.setStyleSheet('font:bold 11pt Atkinson Hyperlegible;padding:4px 0;color:{}'.format(self.TEXT))
        vl.addWidget(summary_lbl)

        tbl = QTableWidget(); tbl.setColumnCount(6)
        tbl.setHorizontalHeaderLabels(['#','Brancas','Pretas','Res','ECO','Data'])
        tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for c in [3,4,5]: tbl.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tbl.setStyleSheet('QTableWidget{border:none;font:11pt Atkinson Hyperlegible;}')
        vl.addWidget(tbl, 1)

        def calcular():
            p1 = cb1.currentText().strip(); p2 = cb2.currentText().strip()
            if not p1 or not p2 or p1 == p2:
                QMessageBox.warning(dlg, 'Cruzamento', 'Selecione dois jogadores diferentes.'); return
            tbl.setRowCount(0)
            v1=d1=e1=0  # p1 wins, draws, losses
            for i, pgn in enumerate(self._games):
                h = extract_headers(pgn)
                w = h.get('White','').strip(); b = h.get('Black','').strip()
                match = (w==p1 and b==p2) or (w==p2 and b==p1)
                if not match: continue
                res = h.get('Result','*')
                p1_white = (w == p1)
                if res == '1-0':
                    if p1_white: v1 += 1
                    else: e1 += 1
                elif res == '0-1':
                    if not p1_white: v1 += 1
                    else: e1 += 1
                elif res == '1/2-1/2': d1 += 1
                r = tbl.rowCount(); tbl.insertRow(r)
                items = [str(i+1), w, b, res, h.get('ECO',''), h.get('Date','')[:4]]
                for c, val in enumerate(items):
                    it = QTableWidgetItem(val)
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter if c != 1 and c != 2 else Qt.AlignmentFlag.AlignLeft)
                    tbl.setItem(r, c, it)
            total = v1 + d1 + e1
            if total == 0:
                summary_lbl.setText('Nenhuma partida encontrada entre {} e {}.'.format(p1, p2))
            else:
                summary_lbl.setText('{} vs {} — {} partidas: {} vitórias, {} empates, {} derrotas de {}'.format(
                    p1, p2, total, v1, d1, e1, p1))

        btn_calc.clicked.connect(calcular)

        def _on_double(row, _col):
            it = tbl.item(row, 0)
            if it:
                idx = int(it.text()) - 1
                self._selected_idx = idx
                self._abrir_editor()
        tbl.cellDoubleClicked.connect(_on_double)

        btn_fechar = QPushButton('Fechar')
        btn_fechar.setStyleSheet('background:{};color:#fff;padding:4px 16px'.format(self.ACCENT))
        btn_fechar.clicked.connect(dlg.accept)
        vl.addWidget(btn_fechar, 0, Qt.AlignmentFlag.AlignRight)
        dlg.exec()

    def _abrir_master(self):
        if self._master_path and os.path.isfile(self._master_path):
            win = PGNDatabaseApp(initial_path=self._master_path)
            win.setWindowTitle('★ Master DB — {}'.format(os.path.basename(self._master_path)))
            win.show()

    # ── Estatísticas ──────────────────────────────────────────────────────────
    def _mostrar_estatisticas(self):
        idxs=self._filtered; n=len(idxs)
        if n==0: QMessageBox.information(self,'Estatísticas','Nenhuma partida no filtro atual.'); return
        w=d=b=outros=0; elo_vals=[]; move_counts=[]; years=[]; players={}; ecos={}
        for i in idxs:
            pgn=self._games[i]; h=extract_headers(pgn)
            r=h.get('Result','*')
            if r=='1-0': w+=1
            elif r=='0-1': b+=1
            elif r=='1/2-1/2': d+=1
            else: outros+=1
            for key in ('WhiteElo','BlackElo'):
                try:
                    v=int(h.get(key,''))
                    if v>0: elo_vals.append(v)
                except ValueError: pass
            for key in ('White','Black'):
                p=h.get(key,'').strip()
                if p and p!='?': players[p]=players.get(p,0)+1
            eco=h.get('ECO','').strip()
            if eco: ecos[eco]=ecos.get(eco,0)+1
            date=h.get('Date','')
            if date and len(date)>=4 and date[:4].isdigit(): years.append(int(date[:4]))
            _,moves_list,_=parse_clean_pgn(pgn)
            if moves_list: move_counts.append(len(moves_list))

        lines=['Total de partidas: {}'.format(n)]
        if years: lines.append('Período: {} – {}'.format(min(years),max(years)))
        lines+=['','Resultados:',
                '  Brancas vencem: {} ({:.1%})'.format(w,w/n),
                '  Empates:        {} ({:.1%})'.format(d,d/n),
                '  Pretas vencem:  {} ({:.1%})'.format(b,b/n)]
        if outros: lines.append('  Sem resultado:  {}'.format(outros))
        if move_counts:
            lines+=['','Lances: média {:.1f}  (mín {}, máx {})'.format(
                sum(move_counts)/len(move_counts),min(move_counts),max(move_counts))]
        if elo_vals: lines.append('Elo médio: {:.0f}'.format(sum(elo_vals)/len(elo_vals)))
        if players:
            lines+=['','Jogadores mais frequentes:']
            for name,cnt in sorted(players.items(),key=lambda x:-x[1])[:5]:
                lines.append('  {}: {}'.format(name,cnt))
        if ecos:
            lines+=['','Aberturas mais comuns (ECO):']
            for eco2,cnt in sorted(ecos.items(),key=lambda x:-x[1])[:5]:
                lines.append('  {}: {}'.format(eco2,cnt))

        dlg=QDialog(self); dlg.setWindowTitle('Estatísticas do banco')
        dlg.setModal(True); vl=QVBoxLayout(dlg)
        lbl=QLabel('Estatísticas'); lbl.setStyleSheet('font:bold 13pt Atkinson Hyperlegible;color:{};padding:10px'.format(self.ACCENT))
        vl.addWidget(lbl)
        txt=QTextBrowser(); txt.setPlainText('\n'.join(lines))
        txt.setFont(QFont('Atkinson Hyperlegible Mono',11)); vl.addWidget(txt,1)
        btn=QPushButton('Fechar'); btn.clicked.connect(dlg.accept); vl.addWidget(btn)
        dlg.resize(450,400); dlg.exec()

    def _deduplicar(self):
        from collections import defaultdict
        fingerprints=defaultdict(list)
        for i,pgn in enumerate(self._games):
            h=extract_headers(pgn); _,moves_list,_=parse_clean_pgn(pgn)
            key=(h.get('White','').strip().lower(),h.get('Black','').strip().lower(),
                 h.get('Date','').strip(),tuple(moves_list[:10]))
            fingerprints[key].append(i)
        duplicates={k:v for k,v in fingerprints.items() if len(v)>1}
        if not duplicates:
            QMessageBox.information(self,'Deduplicar','Nenhuma partida duplicada encontrada.'); return
        dup_count=sum(len(v)-1 for v in duplicates.values())
        total_groups=len(duplicates)
        r=QMessageBox.question(self,'Deduplicar',
            'Encontrados {} grupo(s) de duplicatas ({} partida(s) extra).\n\n'
            'Manter apenas a primeira ocorrência de cada grupo?'.format(total_groups,dup_count))
        if r!=QMessageBox.StandardButton.Yes: return
        to_remove=set()
        for idxs2 in duplicates.values():
            for idx in idxs2[1:]: to_remove.add(idx)
        for i in sorted(to_remove, reverse=True):
            del self._games[i]
        self._modified = True
        self._filtered=list(range(len(self._games)))
        self._popular_lista(); self._update_stats(); self._update_opening_tree()
        self._lbl_count.setText('{} partida(s)'.format(len(self._games)))
        QMessageBox.information(self,'Deduplicar',
            '{} partida(s) duplicada(s) removida(s).\nUse Salvar para gravar o resultado.'.format(len(to_remove)))

    # ── Explorador de aberturas ───────────────────────────────────────────────
    def _explorer_reset(self):
        board,side,castling,ep=fen_to_board(INIT_FEN)
        self._explorer_board=dict(board); self._explorer_side=side
        self._explorer_castling=castling; self._explorer_ep=ep
        self._explorer_moves=[]; self._explorer_pos=None; self._move_seq_pos=None
        self._material_achados=None
        self._explorer_filter_lbl.setText('')
        self._update_explorer_display(); self._filtrar()

    def _explorer_undo(self):
        if not self._explorer_moves: return
        self._explorer_moves.pop()
        board,side,castling,ep=fen_to_board(INIT_FEN)
        for san in self._explorer_moves:
            try:
                board,castling,ep=apply_san(board,san,side,castling,ep)
                side='b' if side=='w' else 'w'
            except Exception: break
        self._explorer_board=dict(board); self._explorer_side=side
        self._explorer_castling=castling; self._explorer_ep=ep
        self._explorer_pos=_pos_hash(board) if self._explorer_moves else None
        self._update_explorer_display(); self._filtrar()

    def _on_explorer_move(self,frm,to):
        san=self._explorer_coords_to_san(frm,to)
        if not san: return
        try:
            new_board,new_castling,new_ep=apply_san(
                self._explorer_board,san,self._explorer_side,
                self._explorer_castling,self._explorer_ep)
        except Exception: return
        self._explorer_board=new_board; self._explorer_castling=new_castling
        self._explorer_ep=new_ep; self._explorer_moves.append(san)
        self._explorer_side='b' if self._explorer_side=='w' else 'w'
        self._explorer_pos=_pos_hash(new_board)
        self._update_explorer_display(); self._filtrar()

    def _explorer_coords_to_san(self,frm,to):
        board=self._explorer_board; castling=self._explorer_castling; ep=self._explorer_ep
        fc,fr2=frm; tc,tr2=to; piece=board.get(frm)
        if not piece: return None
        p=piece.upper(); dest=_sq(tc,tr2); is_cap=board.get(to) is not None
        if p=='K' and abs(tc-fc)==2: return 'O-O' if tc>fc else 'O-O-O'
        promo=''
        if p=='P' and (tr2==0 or tr2==7): promo='=Q'
        if p=='P':
            if is_cap or (board.get(to) is None and fc!=tc):
                san=chr(ord('a')+fc)+('x' if is_cap else '')+dest+promo
            else: san=dest+promo
        else:
            same=[(c2,r2) for (c2,r2),pc2 in board.items()
                  if pc2==piece and (c2,r2)!=frm
                  and _can_reach(board,piece,c2,r2,tc,tr2,ep,castling)]
            cap='x' if is_cap else ''
            if not same: san=p+cap+dest
            elif all(c2!=fc for c2,r2 in same): san=p+chr(ord('a')+fc)+cap+dest
            elif all(r2!=fr2 for c2,r2 in same): san=p+str(8-fr2)+cap+dest
            else: san=p+chr(ord('a')+fc)+str(8-fr2)+cap+dest
        return san

    def _update_explorer_display(self):
        self._explorer_widget.set_position(
            self._explorer_board,side=self._explorer_side,interactive=True)
        moves=self._explorer_moves
        if moves:
            parts=[]
            for i,san in enumerate(moves):
                if i%2==0: parts.append('{}. {}'.format(i//2+1,san))
                else: parts[-1]+='  '+san
            self._explorer_notation.setPlainText('  '.join(parts))
        else:
            self._explorer_notation.setPlainText('Jogue um lance para filtrar…')
        self._explorer_filter_lbl.setText(
            '🔍 {} lance(s)'.format(len(moves)) if moves else '')

    def _update_opening_tree(self):
        txt=self._tree_txt; txt.clear()
        cur_pos=self._explorer_pos; depth=len(self._explorer_moves)
        filtered=self._filtered; pos_cache=self._pos_cache
        moves_cache=self._moves_cache
        counts={}
        for i in filtered:
            fsets=pos_cache.get(i,[]); moves=moves_cache.get(i,[])
            if cur_pos is None:
                if moves:
                    san=moves[0]
                    if san not in counts: counts[san]=[0,0,0,0]
                    h=extract_headers(self._games[i]); r=h.get('Result','*')
                    counts[san][0]+=1
                    if r=='1-0': counts[san][1]+=1
                    elif r=='1/2-1/2': counts[san][2]+=1
                    elif r=='0-1': counts[san][3]+=1
            else:
                try: pos_idx=fsets.index(cur_pos)
                except ValueError: continue
                next_idx=pos_idx+1
                if next_idx<len(moves):
                    san=moves[next_idx]
                    if san not in counts: counts[san]=[0,0,0,0]
                    h=extract_headers(self._games[i]); r=h.get('Result','*')
                    counts[san][0]+=1
                    if r=='1-0': counts[san][1]+=1
                    elif r=='1/2-1/2': counts[san][2]+=1
                    elif r=='0-1': counts[san][3]+=1
        BAR_W=12; html_parts=['<html><body style="font-family:\'Courier New\';font-size:10pt;">']
        mn=depth//2+1; side_pfx=('{}.' if depth%2==0 else '{}…').format(mn)
        if not counts:
            html_parts.append('<span style="color:{}">Sem continuações nos dados filtrados.</span><br>'.format(
                self.TEXT_DIM))
        total_games=sum(v[0] for v in counts.values())
        sorted_moves=sorted(counts.items(),key=lambda x:-x[1][0])
        for san,(total,ww,dd,bb) in sorted_moves[:10]:
            pct=total/total_games if total_games else 0
            wp=ww/total if total else 0; dp=dd/total if total else 0; bp=bb/total if total else 0
            bar_w=int(pct*BAR_W); bar='█'*bar_w+'░'*(BAR_W-bar_w)
            html_parts.append('<a href="lance:{}" style="color:{};font-weight:bold;text-decoration:none;">{}{}</a>{}'.format(
                _he(san),self.ACCENT,side_pfx,_he(san),'&nbsp;'*max(0,6-len(san))))
            html_parts.append('<span style="color:#137333;"> {} </span>'.format(bar))
            html_parts.append('<span style="color:{}">{:>4} ({:>4.0%})  ⬜{:.0%} ={:.0%} ⬛{:.0%}</span><br>'.format(
                self.TEXT_DIM,total,pct,wp,dp,bp))
        # Livro Polyglot (06/11/2026): lances do livro na posição do explorador
        book=_cfg_livro()
        if book:
            livro=_book_moves(book,self._explorer_moves)
            html_parts.append('<div style="background:{};font-weight:bold;padding:2px;margin-top:6px;">'
                              'Livro: {}</div>'.format(self.BG3,_he(os.path.splitext(os.path.basename(book))[0])))
            if not livro:
                html_parts.append('<span style="color:{}">Fora do livro.</span><br>'.format(self.TEXT_DIM))
            for san,peso,fr in livro[:10]:
                bar_w=int(round(fr*BAR_W)); bar='█'*bar_w+'░'*(BAR_W-bar_w)
                html_parts.append('<a href="lance:{}" style="color:{};font-weight:bold;text-decoration:none;">{}{}</a>{}'.format(
                    _he(san),self.ACCENT,side_pfx,_he(san),'&nbsp;'*max(0,6-len(san))))
                html_parts.append('<span style="color:#7B3F00;"> {} </span>'.format(bar))
                html_parts.append('<span style="color:{}">{:>4.0%}  peso {}</span><br>'.format(self.TEXT_DIM,fr,peso))
        html_parts.append('</body></html>'); txt.setHtml(''.join(html_parts))

    def _on_tree_link(self,url):
        """Clique num lance das Continuações ou do livro: joga o lance no explorador."""
        s=url.toString()
        if not s.startswith('lance:'): return
        san=s[len('lance:'):].rstrip('+#!?')
        import chess
        try:
            b=chess.Board()
            for m in self._explorer_moves: b.push_san(m)
        except Exception: b=None
        if b is not None:
            try: b.parse_san(san)
            except ValueError: return
        try:
            new_board,new_castling,new_ep=apply_san(
                self._explorer_board,san,self._explorer_side,
                self._explorer_castling,self._explorer_ep)
        except Exception: return
        self._explorer_board=new_board; self._explorer_castling=new_castling
        self._explorer_ep=new_ep; self._explorer_moves.append(san)
        self._explorer_side='b' if self._explorer_side=='w' else 'w'
        self._explorer_pos=_pos_hash(new_board)
        self._update_explorer_display(); self._filtrar()

    def _build_pos_cache_async(self):
        """Indexa posições em thread de fundo — usa hashes CRC32 + SQLite no SSD."""
        self._cache_gen += 1
        gen = self._cache_gen
        self._pos_cache = {}; self._moves_cache = {}
        self._preview_cache = {}; self._full_move_counts = {}
        self._header_cache = {}
        n = len(self._games)
        slots_snap = self._games.snapshot_slots()
        pgn_path = self._pgn_path

        def worker():
            _CHUNK = 10_000
            cache_key = _posdb_key(pgn_path) if pgn_path else None
            start_from = 0
            cache = {}; preview = {}; moves_c = {}; counts = {}

            if cache_key:
                result = _posdb_load(cache_key, n)
                if result:
                    pos_c, prev_c, mv_c, cts, n_indexed = result
                    if gen != self._cache_gen: return
                    cache = pos_c; preview = prev_c; moves_c = mv_c; counts = cts
                    if n_indexed >= n:
                        self._pos_cache = cache; self._moves_cache = moves_c
                        self._preview_cache = preview; self._full_move_counts = counts
                        QTimer.singleShot(0, lambda: self._on_cache_done(from_disk=True))
                        return
                    start_from = n_indexed
                    QTimer.singleShot(0, lambda s=start_from: self._set_status(
                        'Retomando índice em {:,} / {:,}…'.format(s, n)))

            init_board, _, _, _ = fen_to_board(INIT_FEN)
            init_h = _pos_hash(init_board)
            chunk_c = {}; chunk_p = {}; chunk_m = {}; chunk_ct = {}
            is_first = (start_from == 0)
            _reader = _PGNStore(path=pgn_path, slots=slots_snap)

            for i in range(start_from, n):
                if gen != self._cache_gen: return
                pgn = _reader[i]
                try:
                    hdrs, moves, *_ = parse_pgn_completo(pgn)
                    self._header_cache[i] = hdrs
                    counts[i] = len(moves)
                    start_fen = hdrs.get('FEN') or INIT_FEN
                    board, side, castling, ep = fen_to_board(start_fen)
                    hashes = [_pos_hash(board)]
                    for san in moves[:12]:
                        board, castling, ep = apply_san(board, san, side, castling, ep)
                        hashes.append(_pos_hash(board))
                        side = 'b' if side == 'w' else 'w'
                    cache[i] = hashes; moves_c[i] = moves[:12]
                    parts = []
                    for j, m in enumerate(moves[:20]):
                        if j % 2 == 0: parts.append('{}.{}'.format(j // 2 + 1, m))
                        else: parts[-1] += ' ' + m
                    preview[i] = '  '.join(parts)
                    chunk_c[i] = hashes; chunk_p[i] = preview[i]
                    chunk_m[i] = moves_c[i]; chunk_ct[i] = counts[i]
                except Exception:
                    cache[i] = [init_h]; moves_c[i] = []; preview[i] = ''; counts[i] = 0
                    chunk_c[i] = [init_h]; chunk_p[i] = ''; chunk_m[i] = []; chunk_ct[i] = 0

                done = i + 1
                if done % 1000 == 0 or i == n - 1:
                    QTimer.singleShot(0, lambda d=done: self._set_status(
                        'Indexando… {:,} / {:,} ({:.0f}%)'.format(d, n, d / n * 100)))

                if cache_key and (len(chunk_c) >= _CHUNK or i == n - 1):
                    _posdb_save_chunk(cache_key, n, done,
                                      dict(chunk_c), dict(chunk_p), dict(chunk_m), dict(chunk_ct),
                                      is_first=is_first)
                    is_first = False
                    chunk_c.clear(); chunk_p.clear(); chunk_m.clear(); chunk_ct.clear()

            if gen == self._cache_gen:
                self._pos_cache = cache; self._moves_cache = moves_c
                self._preview_cache = preview; self._full_move_counts = counts
                QTimer.singleShot(0, self._on_cache_done)

        threading.Thread(target=worker, daemon=True).start()
        self._set_status('Verificando cache ({} partidas)…'.format(n))

    def _on_cache_done(self, from_disk=False):
        self._filtrar(); self._update_title()
        src = 'disco' if from_disk else 'reconstruído'
        self._set_status('Índice {} — {} partida(s).'.format(src, len(self._games)))

    def _build_pos_cache(self):
        """Versão síncrona (legado) — usa hashes CRC32, limite 12 lances."""
        init_board, _, _, _ = fen_to_board(INIT_FEN)
        init_h = _pos_hash(init_board)
        cache = {}; preview = {}; moves_c = {}; counts = {}
        for i, pgn in enumerate(self._games):
            try:
                _, moves, *_ = parse_pgn_completo(pgn)
                counts[i] = len(moves)
                board, side, castling, ep = fen_to_board(INIT_FEN)
                hashes = [init_h]
                for san in moves[:12]:
                    board, castling, ep = apply_san(board, san, side, castling, ep)
                    hashes.append(_pos_hash(board)); side = 'b' if side == 'w' else 'w'
                cache[i] = hashes; moves_c[i] = moves[:12]
                parts = []
                for j, m in enumerate(moves[:20]):
                    if j % 2 == 0: parts.append('{}.{}'.format(j // 2 + 1, m))
                    else: parts[-1] += ' ' + m
                preview[i] = '  '.join(parts)
            except Exception:
                cache[i] = [init_h]; moves_c[i] = []; preview[i] = ''; counts[i] = 0
        self._pos_cache = cache; self._moves_cache = moves_c
        self._preview_cache = preview; self._full_move_counts = counts


# ── LaunchScreen ──────────────────────────────────────────────────────────────
class LaunchScreen(QMainWindow):
    """Tela de boas-vindas com atalhos para bancos de dados."""

    _CARD_W = 220; _CARD_H = 140; _COLS = 3
    BG = '#F8F9FA'; ACCENT = '#1A73E8'; TEXT = '#202124'; TEXT_DIM = '#5F6368'
    BORDER = '#DADCE0'; CARD_BG = '#FFFFFF'; MASTER_BG = '#FFF8E1'

    def __init__(self):
        super().__init__()
        self.setWindowTitle('FZA Chess Database')
        self.setWindowIcon(_make_app_icon())
        self.resize(780, 540)
        self.setMinimumSize(600, 400)
        self._shortcuts = []  # list of {name, path, is_master}
        self._load_shortcuts()
        self._build_ui()
        self._refresh_cards()
        self._init_ref_db()

    def _load_shortcuts(self):
        cfg = _cfg_load()
        self._shortcuts = cfg.get('shortcuts', [])
        self._recent = cfg.get('recent_files', [])

    def _save_shortcuts(self):
        cfg = _cfg_load()
        cfg['shortcuts'] = self._shortcuts
        _cfg_save(cfg)

    def _build_ui(self):
        cw = QWidget(); self.setCentralWidget(cw)
        root = QVBoxLayout(cw); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)

        # Header
        hdr = QWidget()
        hdr.setStyleSheet('background:{}'.format(self.ACCENT))
        hl = QHBoxLayout(hdr); hl.setContentsMargins(20, 14, 20, 14)
        logo_lbl = QLabel('♟')
        logo_lbl.setStyleSheet('font-size:28pt;color:#FFFFFF;')
        hl.addWidget(logo_lbl)
        title_lbl = QLabel('FZA Chess Database')
        title_lbl.setStyleSheet('font:bold 16pt Atkinson Hyperlegible;color:#FFFFFF;')
        hl.addWidget(title_lbl)
        hl.addStretch()
        btn_add = QPushButton('+ Adicionar atalho')
        btn_add.setStyleSheet('QPushButton{background:#FFFFFF;color:' + self.ACCENT +
                              ';border:none;border-radius:4px;padding:6px 14px;font:bold 10pt Atkinson Hyperlegible;}'
                              'QPushButton:hover{background:#E8F0FE;}')
        btn_add.clicked.connect(self._add_shortcut)
        hl.addWidget(btn_add)
        root.addWidget(hdr)

        # Subtitle bar
        sub = QLabel('  Seus bancos de dados')
        sub.setStyleSheet('background:#E8EAED;color:{};font:bold 10pt Atkinson Hyperlegible;padding:5px 16px'.format(self.TEXT_DIM))
        root.addWidget(sub)

        # Scroll area for cards
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setStyleSheet('QScrollArea{{border:none;background:{}}}QScrollBar:vertical{{width:8px}}'.format(self.BG))
        self._cards_widget = QWidget()
        self._cards_widget.setStyleSheet('background:{}'.format(self.BG))
        self._cards_layout = QGridLayout(self._cards_widget)
        self._cards_layout.setContentsMargins(20, 16, 20, 16)
        self._cards_layout.setSpacing(14)
        scroll.setWidget(self._cards_widget)
        root.addWidget(scroll, 1)

        # Bottom bar
        bot = QWidget(); bot.setStyleSheet('background:#E8EAED;border-top:1px solid {}'.format(self.BORDER))
        bl = QHBoxLayout(bot); bl.setContentsMargins(16, 8, 16, 8); bl.setSpacing(8)

        # Recent files dropdown
        bl.addWidget(QLabel('Recentes:'))
        self._recent_combo = QComboBox()
        self._recent_combo.setStyleSheet('font:11pt Atkinson Hyperlegible;min-width:260px')
        bl.addWidget(self._recent_combo)
        btn_open_recent = QPushButton('Abrir')
        btn_open_recent.setStyleSheet('background:{};color:#fff;border:none;border-radius:3px;padding:4px 12px;font:10pt Atkinson Hyperlegible'.format(self.ACCENT))
        btn_open_recent.clicked.connect(self._open_recent)
        bl.addWidget(btn_open_recent)

        bl.addStretch()
        btn_browse = QPushButton('📂 Abrir arquivo...')
        btn_browse.setStyleSheet('background:{};color:#fff;border:none;border-radius:3px;padding:4px 12px;font:10pt Atkinson Hyperlegible'.format(self.ACCENT))
        btn_browse.clicked.connect(self._abrir_arquivo)
        bl.addWidget(btn_browse)

        btn_cont = QPushButton('Continuar sem banco')
        btn_cont.setStyleSheet('QPushButton{{background:#F8F9FA;color:{};border:1px solid {};border-radius:3px;'
                               'padding:4px 12px;font:10pt Atkinson Hyperlegible;}}'.format(self.TEXT_DIM, self.BORDER))
        btn_cont.clicked.connect(self._continuar_sem_banco)
        bl.addWidget(btn_cont)
        root.addWidget(bot)

        self.statusBar().showMessage('Selecione um banco de dados para começar.')

    def _refresh_cards(self):
        # Clear existing
        while self._cards_layout.count():
            item = self._cards_layout.takeAt(0)
            if item.widget(): item.widget().deleteLater()

        # Refresh recent combo
        self._recent_combo.clear()
        for p in self._recent:
            if os.path.isfile(p):
                self._recent_combo.addItem(os.path.basename(p), p)

        if not self._shortcuts:
            empty = QLabel('Nenhum atalho ainda.\nClique em "+ Adicionar atalho" para começar.')
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet('color:{};font:11pt Atkinson Hyperlegible'.format(self.TEXT_DIM))
            self._cards_layout.addWidget(empty, 0, 0, 1, self._COLS)
            return

        for idx, sc in enumerate(self._shortcuts):
            row = idx // self._COLS; col = idx % self._COLS
            card = self._make_card(sc, idx)
            self._cards_layout.addWidget(card, row, col)

        # Fill remaining columns in last row
        last_row_items = len(self._shortcuts) % self._COLS
        if last_row_items:
            fill_col = last_row_items
            self._cards_layout.addWidget(QWidget(), len(self._shortcuts) // self._COLS,
                                          fill_col, 1, self._COLS - fill_col)

    def _make_card(self, sc, idx):
        is_master = sc.get('is_master', False)
        is_ref = sc.get('is_reference', False)
        exists = os.path.isfile(sc.get('path', ''))
        bg = self.MASTER_BG if is_master else ('#FFF3E0' if is_ref else self.CARD_BG)
        border_col = '#F9A825' if is_master else ('#E37400' if is_ref else self.BORDER)

        card = QFrame()
        card.setFixedSize(self._CARD_W, self._CARD_H)
        card.setStyleSheet(
            'QFrame{{background:{};border:2px solid {};border-radius:8px;}}'
            'QFrame:hover{{border-color:{};background:#E8F0FE;}}'.format(bg, border_col, self.ACCENT))
        vl = QVBoxLayout(card); vl.setContentsMargins(12, 10, 12, 8); vl.setSpacing(4)

        top_row = QHBoxLayout()
        if is_master:
            star = QLabel('★'); star.setStyleSheet('color:#F9A825;font:bold 13pt Atkinson Hyperlegible')
            top_row.addWidget(star)
        if is_ref:
            ref_lbl = QLabel('📚'); ref_lbl.setStyleSheet('font:bold 12pt Atkinson Hyperlegible')
            top_row.addWidget(ref_lbl)
        name_lbl = QLabel(sc.get('name', '?'))
        name_lbl.setStyleSheet('font:bold 11pt Atkinson Hyperlegible;color:{}'.format(self.TEXT if exists else '#aaa'))
        name_lbl.setWordWrap(True)
        top_row.addWidget(name_lbl, 1)

        # Context menu button
        menu_btn = QToolButton(); menu_btn.setText('⋮')
        menu_btn.setStyleSheet('QToolButton{{border:none;font:bold 12pt;color:{};background:transparent;}}'
                               'QToolButton:hover{{color:{}}}'.format(self.TEXT_DIM, self.ACCENT))
        menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        cmenu = QMenu()
        cmenu.addAction('★ Definir como Master DB', lambda i=idx: self._set_master(i))
        ref_action_label = '📚 Remover como DB de Referência' if is_ref else '📚 Definir como DB de Referência'
        cmenu.addAction(ref_action_label, lambda i=idx: self._toggle_reference(i))
        cmenu.addAction('✎ Renomear', lambda i=idx: self._rename_shortcut(i))
        cmenu.addAction('✕ Remover atalho', lambda i=idx: self._remove_shortcut(i))
        menu_btn.setMenu(cmenu)
        top_row.addWidget(menu_btn)
        vl.addLayout(top_row)

        path_lbl = QLabel(os.path.basename(sc.get('path', '')))
        path_lbl.setStyleSheet('font:9pt Atkinson Hyperlegible;color:{}'.format(self.TEXT_DIM))
        path_lbl.setWordWrap(True)
        vl.addWidget(path_lbl)

        n_games = sc.get('games', '?')
        status_lbl = QLabel('{} partidas'.format(n_games) if isinstance(n_games, int) else ('Arquivo não encontrado' if not exists else ''))
        status_lbl.setStyleSheet('font:9pt Atkinson Hyperlegible;color:{}'.format('#C5221F' if not exists else self.TEXT_DIM))
        vl.addWidget(status_lbl)
        vl.addStretch()

        open_btn = QPushButton('Abrir')
        open_btn.setEnabled(exists)
        open_btn.setStyleSheet('QPushButton{{background:{};color:#fff;border:none;border-radius:4px;'
                               'padding:3px 10px;font:10pt Atkinson Hyperlegible;}}'
                               'QPushButton:hover{{background:#1557B0;}}'
                               'QPushButton:disabled{{background:#ccc;}}'.format(self.ACCENT))
        open_btn.clicked.connect(lambda _, s=sc: self._open_shortcut(s))
        vl.addWidget(open_btn)

        return card

    def _open_shortcut(self, sc):
        path = sc.get('path', '')
        if not os.path.isfile(path):
            QMessageBox.warning(self, 'Arquivo não encontrado',
                                'O arquivo não foi encontrado:\n{}'.format(path))
            return
        master_sc = next((s for s in self._shortcuts if s.get('is_master') and s.get('path') != path), None)
        master_path = master_sc.get('path') if master_sc and os.path.isfile(master_sc.get('path','')) else None
        self._launch_app(path, master_path)

    def _launch_app(self, path, master_path=None):
        self.hide()
        def on_close():
            # Re-update game counts for this path
            self._update_game_count(path)
            self._refresh_cards()
            self.show()
        win = PGNDatabaseApp(initial_path=path, master_path=master_path, on_close=on_close)
        win.setWindowIcon(_make_app_icon())
        win.show()

    def _update_game_count(self, path):
        for sc in self._shortcuts:
            if sc.get('path') == path:
                try:
                    with open(path, 'r', encoding='utf-8-sig', errors='replace') as f:
                        content = f.read()
                    sc['games'] = len(split_pgn_file(content))
                except Exception:
                    pass
        self._save_shortcuts()

    def _add_shortcut(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Adicionar atalho', '',
                                               'PGN Files (*.pgn);;All Files (*)')
        if not path: return
        name, ok = QInputDialog.getText(self, 'Nome do atalho',
                                         'Nome para este banco:', text=os.path.splitext(os.path.basename(path))[0])
        if not ok or not name.strip(): name = os.path.splitext(os.path.basename(path))[0]
        try:
            with open(path, 'r', encoding='utf-8-sig', errors='replace') as f:
                content = f.read()
            n_games = len(split_pgn_file(content))
        except Exception:
            n_games = '?'
        self._shortcuts.append({'name': name.strip(), 'path': path, 'is_master': False, 'games': n_games})
        self._save_shortcuts()
        self._refresh_cards()

    def _set_master(self, idx):
        for i, sc in enumerate(self._shortcuts):
            sc['is_master'] = (i == idx)
        self._save_shortcuts(); self._refresh_cards()

    def _toggle_reference(self, idx):
        sc = self._shortcuts[idx]
        is_ref = sc.get('is_reference', False)
        for s in self._shortcuts:
            s['is_reference'] = False
        if not is_ref:
            sc['is_reference'] = True
            path = sc.get('path', '')
            if os.path.isfile(path):
                _load_ref_db(path)
        self._save_shortcuts(); self._refresh_cards()

    def _init_ref_db(self):
        ref_sc = next((s for s in self._shortcuts
                       if s.get('is_reference') and os.path.isfile(s.get('path', ''))), None)
        if ref_sc:
            _load_ref_db(ref_sc['path'])

    def _rename_shortcut(self, idx):
        sc = self._shortcuts[idx]
        name, ok = QInputDialog.getText(self, 'Renomear', 'Novo nome:', text=sc.get('name', ''))
        if ok and name.strip():
            sc['name'] = name.strip()
            self._save_shortcuts(); self._refresh_cards()

    def _remove_shortcut(self, idx):
        sc = self._shortcuts[idx]
        r = QMessageBox.question(self, 'Remover atalho',
                                 'Remover o atalho "{}"?\n(O arquivo não será excluído.)'.format(sc.get('name','')),
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if r == QMessageBox.StandardButton.Yes:
            del self._shortcuts[idx]
            self._save_shortcuts(); self._refresh_cards()

    def _open_recent(self):
        path = self._recent_combo.currentData()
        if path and os.path.isfile(path):
            self._launch_app(path)
        elif path:
            QMessageBox.warning(self, 'Arquivo não encontrado',
                                'O arquivo não foi encontrado:\n{}'.format(path))

    def _abrir_arquivo(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Abrir arquivo PGN', '',
                                               'PGN Files (*.pgn);;All Files (*)')
        if path:
            self._launch_app(path)

    def _continuar_sem_banco(self):
        self.hide()
        def on_close(): self.show()
        win = PGNDatabaseApp(on_close=on_close)
        win.setWindowIcon(_make_app_icon())
        win.show()


# ── Entry point ───────────────────────────────────────────────────────────────
def _autoteste():
    """FZA_Chess_Database.exe --autoteste (07/11/2026): confere as partes que dependem do computador
    e grava autoteste_FZA.txt na pasta do programa (ou na Área de Trabalho). Não abre janela."""
    import platform, subprocess, shutil, time
    linhas = []; falhas = 0
    def item(nome, ok, info=''):
        nonlocal falhas
        if not ok: falhas += 1
        linhas.append('[{}] {}{}'.format('OK   ' if ok else 'FALHA', nome, (': ' + str(info)) if info else ''))
    linhas.append('FZA Chess Database — autoteste de {}'.format(time.strftime('%d/%m/%Y %H:%M')))
    linhas.append('Windows {} ({}) | Python {} | Qt {}'.format(platform.release(), platform.version(),
                  platform.python_version(), __import__('PyQt6.QtCore', fromlist=['x']).QT_VERSION_STR))
    linhas.append('Pasta do programa: {}'.format(_pasta_programa()))
    linhas.append('')
    try:
        import chess, chess.polyglot, chess.syzygy
        item('python-chess', True, chess.__version__)
    except Exception as e: item('python-chess', False, e)
    # Stockfish
    pasta = _pasta_programa()
    sf = next((c for c in [os.path.join(pasta, 'stockfish.exe'), shutil.which('stockfish')] if c and os.path.isfile(c)), None)
    if not sf: item('Stockfish', False, 'stockfish.exe não encontrado na pasta do programa')
    else:
        try:
            syz = _cfg_syzygy()
            cmd = 'uci\n' + ('setoption name SyzygyPath value {}\n'.format(syz) if syz else '') + \
                  'isready\nposition startpos\ngo depth 12\n'
            p = subprocess.Popen([sf], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            p.stdin.write(cmd); p.stdin.flush()
            saida = []; fim = time.time() + 60
            for l in p.stdout:          # espera o lance da busca (fechar a entrada antes interrompe a busca)
                saida.append(l.strip())
                if l.startswith('bestmove') or time.time() > fim: break
            try: p.stdin.write('quit\n'); p.stdin.flush()
            except OSError: pass
            p.wait(10)
            nome = next((l for l in saida if l.startswith('id name')), '?')[8:]
            best = next((l for l in saida if l.startswith('bestmove')), '')
            tbs = next((l for l in saida if 'tablebase' in l), '')
            item('Stockfish', bool(best), '{} — {}'.format(nome, best or 'sem resposta'))
            if syz: item('Stockfish com tablebases', 'Found 0' not in tbs and bool(tbs), tbs.replace('info string ', ''))
        except Exception as e: item('Stockfish', False, e)
    # livro e tablebases
    livro = _cfg_livro()
    lances = _book_moves(livro, []) if livro else []
    item('Livro de aberturas', bool(lances), '{} — {}'.format(os.path.basename(livro) if livro else 'nenhum',
         ', '.join('{} {:.0%}'.format(s, f) for s, _, f in lances[:4]) or 'não leu'))
    res = _tb_probe_local('8/8/8/8/4k3/8/6R1/4K3 w - - 0 1')
    item('Tablebases no computador', res is not None and res['category'] == 'win',
         '{} — KRvK: {}'.format(_cfg_syzygy() or 'sem pasta', res['category'] if res else 'não leu'))
    try:
        on = _tb_probe_online('8/8/4k3/3pp3/3PP3/4K3/8/8 w - - 0 1')
        item('Tablebase online (Lichess)', on.get('category') == 'draw', on.get('category'))
    except Exception as e: item('Tablebase online (Lichess)', False, 'sem internet? {}'.format(e))
    # fala e leitor de tela
    try:
        f = _AC.fala()
        vpt, ven = f.vozes('pt'), f.vozes('en')
        item('Voz em português', bool(vpt), ', '.join(vpt) or 'nenhuma voz instalada')
        item('Voz em inglês', bool(ven), ', '.join(ven) or 'nenhuma (usa a portuguesa)')
    except Exception as e: item('Vozes do Windows', False, e)
    try:
        lt = _AC.leitor_tela()
        item('Tolk (ponte com NVDA/JAWS)', lt._t is not None, 'leitor de tela aberto: {}'.format(lt.nome() or 'nenhum'))
    except Exception as e: item('Tolk (ponte com NVDA/JAWS)', False, e)
    # PDF
    try:
        import reportlab, matplotlib
        fontes = [x for x in ('times.ttf', 'timesbd.ttf', 'seguisym.ttf', 'georgia.ttf')
                  if not os.path.isfile(os.path.join(r'C:\Windows\Fonts', x))]
        _pgn_livro()
        item('PDF (reportlab, PGN para Livro, fontes)', not fontes,
             'faltam fontes: ' + ', '.join(fontes) if fontes else 'reportlab ' + reportlab.Version)
    except Exception as e: item('PDF (reportlab, PGN para Livro, fontes)', False, e)
    linhas += ['', 'Resultado: {}'.format('tudo certo' if not falhas else '{} item(ns) com falha'.format(falhas))]
    texto = '\n'.join(linhas) + '\n'
    for destino in (pasta, os.path.join(os.path.expanduser('~'), 'Desktop')):
        try:
            with open(os.path.join(destino, 'autoteste_FZA.txt'), 'w', encoding='utf-8') as fh: fh.write(texto)
            break
        except OSError: continue
    return 0 if not falhas else 1

# Fontes (07/11/2026): Atkinson Hyperlegible, do Braille Institute, feita para quem enxerga pouco (SIL OFL).
def _carregar_fontes(app):
    from PyQt6.QtGui import QFontDatabase
    pasta=os.path.join(getattr(sys,'_MEIPASS',os.path.dirname(os.path.abspath(__file__))),'fontes')
    try: arqs=[f for f in os.listdir(pasta) if f.lower().endswith('.ttf')]
    except OSError: arqs=[]
    for f in arqs: QFontDatabase.addApplicationFont(os.path.join(pasta,f))
    app.setFont(QFont('Atkinson Hyperlegible', 11))

if __name__ == '__main__':
    if '--autoteste' in sys.argv:
        app = QApplication(sys.argv)
        sys.exit(_autoteste())
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    _carregar_fontes(app)
    app.setWindowIcon(_make_app_icon())
    w = LaunchScreen()
    w.show()
    sys.exit(app.exec())
