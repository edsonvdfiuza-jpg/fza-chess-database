# -*- coding: utf-8 -*-
"""Acessibilidade do FZA Chess Database (06/11/2026): fala, sons e o Leitor de estudo.

Pedido de um cliente cego do Edson: navegar na partida pelo teclado ouvindo os lances,
um bipe quando o lance tem comentário (tecla C lê) e outro quando há variante (número
entra; Backspace volta ao pai; Esc à linha principal; setas ↑/↓ = variantes irmãs),
e as peças por cor, coluna e fileira, como no WinBoard. O lance nulo Z0 dos livros
não é falado: só o texto dele.
"""
import io, os, re, math, struct, wave

import chess
import chess.pgn
from PyQt6.QtCore import Qt, QLocale
from PyQt6.QtGui import QFont, QAction, QKeySequence, QActionGroup
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
                             QSlider, QPushButton, QDialogButtonBox, QFormLayout)

# ── Configuração ──────────────────────────────────────────────────────────────
OPCOES = [
    ('falar_lances',        'Falar os lances', True),
    ('falar_numero',        'Dizer o número do lance', True),
    ('bipe_comentario',     'Bipe quando o lance tem comentário (C lê)', True),
    ('ler_comentario_auto', 'Ler o comentário automaticamente', False),
    ('ler_texto_livro',     'Ler sozinho o texto do livro (lance nulo Z0)', True),
    ('bipe_variante',       'Bipe quando há variante', True),
    ('falar_variantes',     'Dizer quantas variantes há', True),
    ('falar_nags',          'Dizer os símbolos (! ? ±) por extenso', True),
    ('sons_navegacao',      'Sons ao entrar e sair de variante e no fim da linha', True),
    ('falar_lista',         'Falar a partida selecionada na lista', True),
    ('evento_primeiro',     'Na lista, dizer o evento primeiro', False),
    ('letras_foneticas',    'Dizer as colunas como nomes (Ana, Bela, César...)', False),
    ('enter_leitor',        'Enter na lista abre o Leitor de estudo', True),
]

_cfg_load = lambda: {}
_cfg_save = lambda d: None

def init(cfg_load, cfg_save):
    global _cfg_load, _cfg_save
    _cfg_load, _cfg_save = cfg_load, cfg_save

def config():
    a = dict(_cfg_load().get('acess', {}))
    a.setdefault('ativo', False)
    for k, _, padrao in OPCOES: a.setdefault(k, padrao)
    a.setdefault('velocidade', 0); a.setdefault('volume', 100)
    a.setdefault('voz_pt', ''); a.setdefault('voz_en', '')
    a.setdefault('saida', 'voz')   # 'voz' = voz do Windows; 'leitor' = NVDA/JAWS pela Tolk
    return a

def gravar(a):
    cfg = _cfg_load(); cfg['acess'] = a; _cfg_save(cfg)

def ativo(): return config()['ativo']
def opcao(k): return config().get(k)

# ── Sons (gerados uma vez em ~/.fza_chess/sons) ───────────────────────────────
_SONS = {
    'comentario': [(1046, 70)],
    'variante':   [(660, 60), (0, 20), (880, 60)],
    'entrar':     [(523, 45), (659, 45), (784, 70)],
    'sair':       [(784, 45), (659, 45), (523, 70)],
    'fim':        [(330, 180)],
    'erro':       [(196, 130)],
    'certo':      [(523, 60), (0, 20), (784, 110)],
}
_PASTA_SONS = os.path.join(os.path.expanduser('~'), '.fza_chess', 'sons')

def _arquivo_som(nomes):
    """WAV com os sons em sequência (um arquivo por combinação, para tocar de uma vez)."""
    chave = '_'.join(nomes)
    path = os.path.join(_PASTA_SONS, chave + '.wav')
    if os.path.isfile(path): return path
    os.makedirs(_PASTA_SONS, exist_ok=True)
    taxa = 22050; dados = bytearray()
    tons = []
    for i, n in enumerate(nomes):
        if i: tons.append((0, 70))
        tons += _SONS[n]
    for freq, ms in tons:
        n = int(taxa * ms / 1000); fade = min(n // 4, int(taxa * 0.008))
        for j in range(n):
            v = 0.0
            if freq:
                env = min(1.0, j / fade if fade else 1, (n - j) / fade if fade else 1)
                v = 0.35 * env * math.sin(2 * math.pi * freq * j / taxa)
            dados += struct.pack('<h', int(v * 32767))
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(taxa); w.writeframes(bytes(dados))
    return path

def tocar(*nomes):
    nomes = [n for n in nomes if n]
    if not nomes: return
    try:
        import winsound
        winsound.PlaySound(_arquivo_som(nomes), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception:
        pass

# ── Fala (voz do Windows pelo QtTextToSpeech) ─────────────────────────────────
class Fala:
    """Duas vozes (português e inglês). dizer() interrompe o que está falando; uma
    sequência [(texto, idioma)] fala um trecho depois do outro."""

    def __init__(self):
        from PyQt6.QtTextToSpeech import QTextToSpeech
        self._motores = {}
        # cada idioma no motor que tem voz nele: WinRT (vozes novas) primeiro, depois SAPI
        # (no Windows em português a voz inglesa costuma existir só no SAPI, a Zira)
        motores = [m for m in ('winrt', 'sapi') if m in QTextToSpeech.availableEngines()]
        for idioma, lingua in (('pt', QLocale.Language.Portuguese), ('en', QLocale.Language.English)):
            t = None
            for m in motores:
                cand = QTextToSpeech(m)
                locs = [l for l in cand.availableLocales() if l.language() == lingua]
                if locs:
                    cand.setLocale(locs[0]); t = cand; break
            if t is None:
                if idioma == 'pt': t = QTextToSpeech()
                else: self._motores['en'] = self._motores['pt']; continue
            t.stateChanged.connect(lambda st, m=t: self._estado(m, st))
            self._motores[idioma] = t
        self._fila = []; self._atual = None; self._esperando = False
        self.ultimo = ''
        self.aplicar_config()

    def vozes(self, idioma):
        return [v.name() for v in self._motores[idioma].availableVoices()]

    def aplicar_config(self):
        a = config()
        for idioma, t in self._motores.items():
            if idioma == 'en' and t is self._motores['pt']: continue
            nome = a.get('voz_' + idioma, '')
            for v in t.availableVoices():
                if v.name() == nome: t.setVoice(v); break
            t.setRate(max(-1.0, min(1.0, a['velocidade'] / 10.0)))
            t.setVolume(max(0.0, min(1.0, a['volume'] / 100.0)))

    def dizer(self, texto, idioma='pt'):
        self.sequencia([(texto, idioma)])

    def sequencia(self, partes):
        partes = [(t.strip(), i if i in self._motores else 'pt') for t, i in partes if t and t.strip()]
        self.parar()
        if not partes: return
        self.ultimo = ' '.join(t for t, _ in partes)
        if _pelo_leitor():
            # o leitor de tela enfileira: o 1º trecho interrompe, os outros seguem
            for n, (t, _) in enumerate(partes):
                if not leitor_tela().dizer(t, n == 0): break
            else:
                return
        self._fila = partes; self._proximo()

    def parar(self):
        if config().get('saida') == 'leitor': leitor_tela().parar()
        self._fila = []
        for t in set(self._motores.values()): t.stop()
        self._atual = None

    def _proximo(self):
        if not self._fila: self._atual = None; return
        texto, idioma = self._fila.pop(0)
        self._atual = self._motores[idioma]; self._esperando = True
        self._atual.say(texto)

    def _estado(self, motor, st):
        from PyQt6.QtTextToSpeech import QTextToSpeech
        if motor is not self._atual: return
        if st == QTextToSpeech.State.Speaking:
            self._esperando = False
        elif st in (QTextToSpeech.State.Ready, QTextToSpeech.State.Error) and not self._esperando:
            self._proximo()

class LeitorTela:
    """NVDA, JAWS e outros leitores pela biblioteca Tolk (LGPL, github.com/ndarilek/tolk),
    em acessibilidade_libs (no executável, dentro de _internal)."""

    def __init__(self):
        import sys, ctypes
        base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
        pasta = os.path.join(base, 'acessibilidade_libs')
        self._t = None
        try:
            os.add_dll_directory(pasta)
            t = ctypes.CDLL(os.path.join(pasta, 'Tolk.dll'))
            t.Tolk_DetectScreenReader.restype = ctypes.c_wchar_p
            t.Tolk_Output.argtypes = [ctypes.c_wchar_p, ctypes.c_bool]; t.Tolk_Output.restype = ctypes.c_bool
            t.Tolk_Load(); self._t = t
        except Exception:
            self._t = None

    def nome(self):
        """Nome do leitor de tela ativo (ex.: 'NVDA', 'JAWS') ou None."""
        try: return self._t.Tolk_DetectScreenReader() if self._t else None
        except Exception: return None

    def dizer(self, texto, interromper=True):
        try: return bool(self._t and self._t.Tolk_Output(texto, interromper))
        except Exception: return False

    def parar(self):
        try:
            if self._t: self._t.Tolk_Silence()
        except Exception: pass

_LEITOR = None
def leitor_tela():
    global _LEITOR
    if _LEITOR is None:
        # a Tolk muda o modo COM da thread: carregada antes, o SAPI (voz inglesa) some e o
        # QtTextToSpeech pode derrubar o programa. Por isso as vozes nascem primeiro.
        fala()
        _LEITOR = LeitorTela()
    return _LEITOR

def _pelo_leitor():
    return config().get('saida') == 'leitor' and leitor_tela().nome() is not None

_FALA = None
def fala():
    global _FALA
    if _FALA is None: _FALA = Fala()
    return _FALA

# ── Lances e comentários em palavras ──────────────────────────────────────────
PECAS = {'pt': {'K': 'Rei', 'Q': 'Dama', 'R': 'Torre', 'B': 'Bispo', 'N': 'Cavalo', 'P': 'Peão'},
         'en': {'K': 'King', 'Q': 'Queen', 'R': 'Rook', 'B': 'Bishop', 'N': 'Knight', 'P': 'Pawn'}}
PECAS_PLURAL = {'K': 'Rei', 'Q': 'Damas', 'R': 'Torres', 'B': 'Bispos', 'N': 'Cavalos', 'P': 'Peões'}
LETRAS = {'pt': dict(zip('abcdefgh', ['a', 'bê', 'cê', 'dê', 'é', 'éfe', 'gê', 'agá'])),
          'en': {c: c for c in 'abcdefgh'}}
FONETICAS = dict(zip('abcdefgh', ['Ana', 'Bela', 'César', 'Davi', 'Eva', 'Félix', 'Gustavo', 'Hector']))

def letra(c, idioma='pt'):
    """Nome falado da coluna; com a opção ligada, em português: Ana, Bela, César... (08/11/2026)."""
    return FONETICAS[c] if idioma == 'pt' and opcao('letras_foneticas') else LETRAS[idioma][c]
_TXT = {
    'pt': {'toma': 'toma', 'xeque': 'xeque', 'mate': 'xeque-mate', 'oo': 'roque pequeno',
           'ooo': 'roque grande', 'promove': 'promove a', 'pretas': 'pretas'},
    'en': {'toma': 'takes', 'xeque': 'check', 'mate': 'checkmate', 'oo': 'castles kingside',
           'ooo': 'castles queenside', 'promove': 'promotes to', 'pretas': 'black'},
}
NAGS = {
    'pt': {1: 'bom lance', 2: 'erro', 3: 'lance brilhante', 4: 'erro grave', 5: 'lance interessante',
           6: 'lance duvidoso', 7: 'lance forçado', 10: 'posição igual', 13: 'posição incerta',
           14: 'brancas um pouco melhor', 15: 'pretas um pouco melhor', 16: 'brancas melhor',
           17: 'pretas melhor', 18: 'brancas ganhando', 19: 'pretas ganhando', 22: 'zugzwang',
           23: 'zugzwang', 32: 'vantagem de desenvolvimento', 33: 'vantagem de desenvolvimento',
           36: 'com iniciativa', 37: 'com iniciativa', 40: 'com ataque', 41: 'com ataque',
           44: 'com compensação', 45: 'com compensação', 132: 'com contrajogo', 133: 'com contrajogo',
           138: 'apuro de tempo', 139: 'apuro de tempo', 140: 'com a ideia', 142: 'melhor é',
           145: 'comentário editorial', 146: 'novidade'},
    'en': {1: 'good move', 2: 'mistake', 3: 'brilliant move', 4: 'blunder', 5: 'interesting move',
           6: 'dubious move', 7: 'forced move', 10: 'equal position', 13: 'unclear position',
           14: 'white slightly better', 15: 'black slightly better', 16: 'white better',
           17: 'black better', 18: 'white winning', 19: 'black winning', 146: 'novelty'},
}
_SIMBOLOS = {'pt': {'±': 'brancas melhor', '∓': 'pretas melhor', '⩲': 'brancas um pouco melhor',
                    '⩱': 'pretas um pouco melhor', '∞': 'posição incerta', '+-': 'brancas ganhando',
                    '-+': 'pretas ganhando', '+/-': 'brancas melhor', '-/+': 'pretas melhor',
                    '+/=': 'brancas um pouco melhor', '=/+': 'pretas um pouco melhor'},
             'en': {'±': 'white better', '∓': 'black better', '⩲': 'white slightly better',
                    '⩱': 'black slightly better', '∞': 'unclear', '+-': 'white winning',
                    '-+': 'black winning', '+/-': 'white better', '-/+': 'black better',
                    '+/=': 'white slightly better', '=/+': 'black slightly better'}}

def casa(sq, idioma='pt'):
    return '{} {}'.format(letra(sq[0], idioma), sq[1])

_RE_SAN = re.compile(r'^([KQRBN])?([a-h])?([1-8])?(x)?([a-h][1-8])(?:=?([QRBN]))?$')

def san_em_palavras(san, idioma='pt'):
    T = _TXT[idioma]; P = PECAS[idioma]
    s = san.rstrip('!?')
    mate = s.endswith('#'); xeque = s.endswith('+'); s = s.rstrip('+#')
    if s in ('O-O', '0-0'): t = T['oo']
    elif s in ('O-O-O', '0-0-0'): t = T['ooo']
    else:
        m = _RE_SAN.match(s)
        if not m: return san
        peca, col, fil, cap, dest, promo = m.groups()
        partes = []
        if peca: partes.append(P[peca])
        if col and (peca or cap): partes.append(letra(col, idioma))
        if fil and peca: partes.append(fil)
        if cap: partes.append(T['toma'])
        partes.append(casa(dest, idioma))
        if promo: partes.append('{} {}'.format(T['promove'], P[promo]))
        t = ' '.join(partes)
    if mate: t += ', ' + T['mate']
    elif xeque: t += ', ' + T['xeque']
    return t

_STOP_PT = set('de que e o a do da em um uma para com não os as no na se mais lance brancas pretas é por mas'.split())
_STOP_EN = set('the and of to is in it that this with for white black move but on be by an was are'.split())

def idioma_texto(txt):
    pal = re.findall(r"[a-záéíóúâêôãõç]+", txt.lower())
    pt = sum(1 for p in pal if p in _STOP_PT); en = sum(1 for p in pal if p in _STOP_EN)
    return 'en' if en > pt else 'pt'

_RE_LANCE_TXT = re.compile(
    r'(?<![\w.])(?:(\d+)\s*(\.\.\.|…|\.)\s*)?'
    r'((?:[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8]|[a-h][1-8])(?:=?[QRBN])?[+#]?|O-O-O|O-O)'
    r'(?![\w])')
_FIGURINOS = str.maketrans({'♔': 'K', '♕': 'Q', '♖': 'R', '♗': 'B', '♘': 'N',
                            '♚': 'K', '♛': 'Q', '♜': 'R', '♝': 'B', '♞': 'N'})

def limpar_comentario(txt):
    txt = re.sub(r'\[%[^\]]*\]', ' ', txt or '').replace('[#]', ' ')
    txt = txt.translate(_FIGURINOS)
    return re.sub(r'\s+', ' ', txt).strip()

def comentario_em_fala(txt, idioma=None):
    """Texto do comentário pronto para a voz: lances por extenso no idioma do texto."""
    txt = limpar_comentario(txt)
    if not txt: return '', 'pt'
    idioma = idioma or idioma_texto(txt)
    T = _TXT[idioma]
    def troca(m):
        num, pontos, san = m.groups()
        fala_lance = san_em_palavras(san, idioma)
        if num:
            return ' {}, {}{} '.format(num, (T['pretas'] + ', ') if pontos != '.' else '', fala_lance)
        return ' ' + fala_lance + ' '
    txt = _RE_LANCE_TXT.sub(troca, txt)
    for simb, palavra in sorted(_SIMBOLOS[idioma].items(), key=lambda x: -len(x[0])):
        txt = re.sub(r'(?<!\S){}(?!\S)'.format(re.escape(simb)), palavra, txt)
    return re.sub(r'\s+', ' ', txt).strip(), idioma

def resultado_em_palavras(r):
    return {'1-0': 'vitória das brancas', '0-1': 'vitória das pretas',
            '1/2-1/2': 'empate'}.get(r, 'sem resultado')

# ── Navegação na árvore ───────────────────────────────────────────────────────
def _nulo(no): return no.move is not None and not no.move

def _inicio_variante(no):
    """Primeiro nó da variante em que `no` está (o filho que não é o 1º do pai); a raiz se
    `no` está na linha principal."""
    while no.parent is not None and no.parent.variations[0] is no:
        no = no.parent
    return no

def _nivel(no):
    n = 0
    while no.parent is not None:
        if no.parent.variations[0] is not no: n += 1
        no = no.parent
    return n

# ── Editor (07/11/2026): o Editor também fala, com as mesmas opções do Leitor ──
_GLIFOS = {'!': 1, '?': 2, '!!': 3, '??': 4, '!?': 5, '?!': 6}

def falar_lance_editor(san, ply, comentario='', n_variantes=0, prefixo='', sons_extra=()):
    """Fala o lance que o Editor mostra. ply = meio-lance (0 = 1º das brancas);
    san None = posição sem lance (início da partida ou origem da variante)."""
    sons = list(sons_extra); texto = prefixo
    s = (san or '').strip()
    nulo = s in ('--', 'Z0', '0000')
    nags = []
    m = re.match(r'^(.*?)([!?]{1,2})?$', s)
    if m.group(2) in _GLIFOS: nags.append(_GLIFOS[m.group(2)])
    # os $n que vêm no texto do comentário
    cmt = re.sub(r'\$(\d+)', lambda x: nags.append(int(x.group(1))) or ' ', comentario or '')
    if san and not nulo and opcao('falar_lances'):
        t = san_em_palavras(m.group(1))
        if opcao('falar_numero'):
            t = ('{}, {}' if ply % 2 == 0 else '{} pretas, {}').format(ply // 2 + 1, t)
        if opcao('falar_nags'):
            ditos = [NAGS['pt'][n] for n in nags if n in NAGS['pt']]
            if ditos: t += ', ' + ', '.join(ditos)
        texto += t
    elif nulo and not opcao('ler_texto_livro'): texto += 'Texto do livro'
    if n_variantes:
        if opcao('bipe_variante'): sons.append('variante')
        if opcao('falar_variantes'):
            texto += '. {} variante{}'.format(n_variantes, 's' if n_variantes > 1 else '')
    partes = [(texto, 'pt')]
    t, i = comentario_em_fala(cmt)
    if t:
        if nulo and opcao('ler_texto_livro') or opcao('ler_comentario_auto'): partes.append((t, i))
        elif opcao('bipe_comentario'): sons.append('comentario')
    tocar(*sons); fala().sequencia(partes)

def fim_da_linha_editor(na_variante, resultado):
    msg = 'Fim da variante' if na_variante else 'Fim da partida. ' + resultado_em_palavras(resultado)
    tocar('fim' if opcao('sons_navegacao') else ''); fala().dizer(msg)

def _sem_linha_em_branco(pgn):
    """Tira as linhas em branco do meio dos lances (08/11/2026). O python-chess entende linha em
    branco como fim da partida, e livros traduzidos têm linha em branco depois dos comentários."""
    m = re.match(r'((?:[ \t]*\[[^\n]*\][ \t]*\r?\n)*)(.*)', pgn, re.S)
    return m.group(1) + '\n' + re.sub(r'\n[ \t\r]*(?=\n)', '', m.group(2).strip())

# ── Leitor de estudo ──────────────────────────────────────────────────────────
AJUDA = ('Teclas do Leitor de estudo. Seta direita: próximo lance. Seta esquerda: lance anterior. '
         'Home: início da linha. End: fim da linha. C: lê o comentário. '
         'Números de 1 a 9: entra na variante. Zero: volta à linha do lance. '
         'Seta para cima e para baixo: variantes vizinhas. Backspace: sai da variante. '
         'Esc: volta à linha principal. B: peças brancas. P: peças pretas. '
         'Alt, Shift e uma letra de a até h: peças da coluna. Control e um número de 1 a 8: peças da fileira. '
         'N: onde estou. H: cabeçalho da partida. Espaço: repete. T ou Control T: treino, adivinhe o lance. '
         'Como no SK Chess: Alt P fala a posição, Alt A o comentário, Alt M o último lance, '
         'Alt N os lances até aqui. '
         'F1: esta ajuda. Alt F4: fecha.')
AJUDA_TREINO = ('Treino. Digite o lance em português: R rei, D dama, T torre, B bispo, C cavalo; '
                'peão só a casa. Por exemplo: C f 3, D toma d 5, e 4, O traço O. Enter confere. '
                'Backspace apaga uma letra. F2: dica. F3: mostra o lance. Espaço: repete. '
                'Esc: sai do treino e diz o placar.')

# ── Lance digitado em português (treino, 07/11/2026) ─────────────────────────
_PT_EN = {'R': 'K', 'D': 'Q', 'T': 'R', 'B': 'B', 'C': 'N'}

def lance_digitado(txt, board):
    """'Cf3', 'cf3', 'Dxd5', 'exd5', 'O-O', 'e8=D' → chess.Move legal, ou None. Minúscula tenta
    peão primeiro ('bxc3', 'dxe5'); maiúscula tenta peça primeiro ('Bxc3', 'Dxe5')."""
    s = txt.strip().replace(' ', '').rstrip('+#!?')
    if s.upper().replace('0', 'O') in ('O-O', 'O-O-O'):
        cands = [s.upper().replace('0', 'O')]
    else:
        promo = ''
        m = re.match(r'^(.*[1-8])=?([DTBCdtbc])$', s)
        if m: s, promo = m.group(1), '=' + _PT_EN[m.group(2).upper()]
        peca = [_PT_EN[s[0].upper()] + s[1:] + promo] if s and s[0].upper() in _PT_EN else []
        peao = [s[:1].lower() + s[1:] + promo]
        cands = peao + peca if s[:1].islower() else peca + peao
    for c in cands:
        try: return board.parse_san(c)
        except ValueError: pass
    try: return board.parse_uci(txt.strip().lower())
    except ValueError: return None

def soletrar(txt):
    """Fala o que foi digitado: 'Cf3' → 'Cavalo, éfe, 3'."""
    def um(c):
        if c in _PT_EN: return PECAS['pt'][_PT_EN[c]]
        if c.lower() in LETRAS['pt']: return letra(c.lower())
        return {'x': 'toma', '-': 'traço', '=': 'promove', 'O': 'ó', '0': 'zero'}.get(c, c)
    return ', '.join(um(c) for c in txt)

class LeitorEstudo(QDialog):
    """Janela só de teclado: cada tecla fala. O tabuleiro e o texto em letra grande
    servem para quem enxerga pouco ou para quem acompanha ao lado."""

    def __init__(self, parent, pgn_text, board_widget_cls):
        super().__init__(parent)
        self.game = chess.pgn.read_game(io.StringIO(_sem_linha_em_branco(pgn_text))) or chess.pgn.Game()
        self.no = self.game
        self._treino = None
        h = self.game.headers
        self.setWindowTitle('Leitor de estudo — {} x {}'.format(h.get('White', '?'), h.get('Black', '?')))
        self.resize(620, 720)
        lay = QVBoxLayout(self)
        self._tab = board_widget_cls(self, sq=56)
        self._tab.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lay.addWidget(self._tab, 0, Qt.AlignmentFlag.AlignHCenter)
        self._txt = QLabel(''); self._txt.setWordWrap(True)
        self._txt.setFont(QFont('Atkinson Hyperlegible', 16)); self._txt.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._txt.setMinimumHeight(160)
        self._txt.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self._txt, 1)
        dica = QLabel('F1: lista de teclas'); dica.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lay.addWidget(dica)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._desenhar()
        partes = [('Leitor de estudo. {} contra {}. {}. F1 para a lista de teclas.'.format(
            h.get('White', '?'), h.get('Black', '?'), h.get('Event', '')), 'pt')]
        self._falar(partes, ['comentario'] if self._tem_comentario(self.game) and opcao('bipe_comentario') else [])

    # saída
    def _falar(self, partes, sons=()):
        tocar(*sons)
        self._txt.setText(' '.join(t for t, _ in partes if t))
        fala().sequencia(partes)

    def _desenhar(self):
        b = self.no.board(); pos = {}
        for sq, p in b.piece_map().items():
            pos[(chess.square_file(sq), 7 - chess.square_rank(sq))] = p.symbol()
        de = para = None
        if self.no.move:
            m = self.no.move
            de = (chess.square_file(m.from_square), 7 - chess.square_rank(m.from_square))
            para = (chess.square_file(m.to_square), 7 - chess.square_rank(m.to_square))
        self._tab.set_position(pos, de, para, side='w' if b.turn else 'b', interactive=False)

    # textos
    def _tem_comentario(self, no):
        return bool(limpar_comentario(no.comment) or limpar_comentario(getattr(no, 'starting_comment', '')))

    def _comentarios(self, no):
        partes = []
        for c in (getattr(no, 'starting_comment', ''), no.comment):
            t, i = comentario_em_fala(c)
            if t: partes.append((t, i))
        return partes

    def _lance(self, no):
        if _nulo(no): return ''
        antes = no.parent.board()
        san = antes.san(no.move)
        t = san_em_palavras(san)
        if opcao('falar_numero'):
            t = ('{}, {}' if antes.turn else '{} pretas, {}').format(antes.fullmove_number, t)
        if opcao('falar_nags'):
            nags = [NAGS['pt'][n] for n in sorted(no.nags) if n in NAGS['pt']]
            if nags: t += ', ' + ', '.join(nags)
        return t

    def _ir(self, no, prefixo='', sons_extra=()):
        """Vai ao nó e fala: lance, variantes e comentário, conforme as opções."""
        self.no = no; self._desenhar()
        self._falar(*self._partes_no(no, prefixo, sons_extra))

    def _partes_no(self, no, prefixo='', sons_extra=(), comentario=False):
        """O que se fala ao chegar no nó. comentario=True lê o comentário mesmo sem a opção."""
        partes = []; sons = list(sons_extra)
        nulo = _nulo(no)
        texto = prefixo
        if opcao('falar_lances') and not nulo: texto += self._lance(no)
        elif nulo and not opcao('ler_texto_livro'): texto += 'Texto do livro'
        irmaos = no.parent.variations if no.parent is not None else []
        if len(irmaos) > 1 and irmaos[0] is no:
            if opcao('bipe_variante'): sons.append('variante')
            if opcao('falar_variantes'):
                k = len(irmaos) - 1
                nome = 'variante' if no.is_mainline() else 'subvariante'
                texto += '. {} {}{}'.format(k, nome, 's' if k > 1 else '')
        partes.append((texto, 'pt'))
        if self._tem_comentario(no):
            if comentario or nulo and opcao('ler_texto_livro') or opcao('ler_comentario_auto'):
                partes += self._comentarios(no)
            elif opcao('bipe_comentario'):
                sons.append('comentario')
        return partes, sons

    # ── Treino: adivinhe o lance (07/11/2026) ─────────────────────────────────
    def _treino_iniciar(self):
        if not self.no.variations: self._falar([('Não há lances depois desta posição', 'pt')], ['erro']); return
        cor = self.no.board().turn
        self._treino = {'cor': cor, 'buf': '', 'tent': 0, 'dica': 0, 'certos': 0, 'total': 0}
        self._treino_seguir([('Treino. Você joga de {}. Digite o lance e aperte Enter. '
                              'F1 explica as teclas.'.format('brancas' if cor else 'pretas'), 'pt')], [])

    def _treino_seguir(self, partes, sons):
        """Joga sozinho os lances do outro lado e os textos do livro até a vez do aluno."""
        t = self._treino
        while self.no.variations:
            prox = self.no.variations[0]
            if not _nulo(prox) and self.no.board().turn == t['cor']: break
            p, s = self._partes_no(prox); partes += p; sons += s; self.no = prox
        self._desenhar()
        if self.no.variations:
            b = self.no.board()
            partes.append(('Sua vez. Lance {} das {}.'.format(b.fullmove_number, 'brancas' if b.turn else 'pretas'), 'pt'))
            t.update(buf='', tent=0, dica=0)
        else:
            partes.append(('Fim da partida. ' + self._treino_placar(), 'pt')); self._treino = None
        self._falar(partes, sons)

    def _treino_placar(self):
        t = self._treino
        return 'Acertou {} de {} lances na primeira tentativa.'.format(t['certos'], t['total'])

    def _treino_responder(self):
        t = self._treino; txt = t['buf']; t['buf'] = ''
        if not txt: self._falar([('Digite o lance primeiro', 'pt')]); return
        certo = self.no.variations[0]
        lance = lance_digitado(txt, self.no.board())
        if lance is None:
            self._falar([('Lance inválido: {}. Tente de novo.'.format(soletrar(txt)), 'pt')], ['erro']); return
        t['tent'] += 1
        if lance == certo.move:
            t['total'] += 1
            if t['tent'] == 1 and not t['dica']: t['certos'] += 1
            p, s = self._partes_no(certo, 'Certo! ', ['certo'], comentario=True)
            self.no = certo; self._treino_seguir(p, s); return
        msg = 'Não é {}.'.format(san_em_palavras(self.no.board().san(lance)))
        if t['tent'] >= 3: self._treino_mostrar(msg + ' '); return
        self._falar([(msg + ' Tente de novo.', 'pt')], ['erro'])

    def _treino_mostrar(self, prefixo=''):
        certo = self.no.variations[0]; self._treino['total'] += 1
        p, s = self._partes_no(certo, prefixo + 'O lance era: ', comentario=True)
        self.no = certo; self._treino_seguir(p, s)

    def _treino_dica(self):
        t = self._treino; m = self.no.variations[0].move; b = self.no.board()
        t['dica'] += 1
        nome = PECAS['pt'][b.piece_at(m.from_square).symbol().upper()].lower()
        art = 'a' if nome in ('dama', 'torre') else 'o'
        if t['dica'] == 1: msg = 'Dica: mexa {} {}.'.format(art, nome)
        elif t['dica'] == 2: msg = 'Dica: {} {} que está em {}.'.format(art, nome, casa(chess.square_name(m.from_square)))
        else: msg = 'Dica: {} {} de {} vai para {}.'.format(art, nome, casa(chess.square_name(m.from_square)),
                                                          casa(chess.square_name(m.to_square)))
        self._falar([(msg, 'pt')])

    def _treino_sair(self):
        msg = 'Treino encerrado. ' + self._treino_placar(); self._treino = None
        self._falar([(msg, 'pt')])

    def _treino_tecla(self, e):
        """Teclas durante o treino; devolve True quando a tecla foi usada."""
        K = Qt.Key; k = e.key(); t = self._treino
        if e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            return False   # Ctrl/Alt + tecla: peças, posição, último lance
        if k in (K.Key_Return, K.Key_Enter): self._treino_responder()
        elif k == K.Key_Backspace:
            if t['buf']:
                t['buf'] = t['buf'][:-1]
                self._falar([('Apagou. ' + (soletrar(t['buf']) if t['buf'] else 'Vazio'), 'pt')])
        elif k == K.Key_Escape: self._treino_sair()
        elif k == K.Key_F1: self._falar([(AJUDA_TREINO, 'pt')])
        elif k == K.Key_F2: self._treino_dica()
        elif k == K.Key_F3: self._treino_mostrar()
        elif k == K.Key_Space and not t['buf']: fala().dizer(fala().ultimo)
        elif e.text() and (e.text().isalnum() or e.text() in '-=x+#'):
            t['buf'] += e.text(); self._falar([(soletrar(e.text()), 'pt')])
            self._txt.setText('Seu lance: ' + t['buf'])
        else: self._falar([('No treino, digite o lance. Esc sai do treino.', 'pt')])
        return True

    def _erro(self, msg):
        self._falar([(msg, 'pt')], ['erro'])

    # navegação
    def _avancar(self):
        if not self.no.variations:
            if self.no.is_mainline() and self.game.errors:
                # 08/11/2026: a leitura parou num lance impossível gravado no arquivo
                m = re.search(r"illegal san: '([^']+)'", str(self.game.errors[0]))
                msg = ('A partida para aqui: o arquivo tem um lance impossível nesta posição' +
                       (', {}.'.format(san_em_palavras(m.group(1))) if m else '.'))
            elif self.no.is_mainline():
                msg = 'Fim da partida. ' + resultado_em_palavras(self.game.headers.get('Result', '*'))
            else:
                msg = 'Fim da variante. Backspace volta.'
            self._falar([(msg, 'pt')], ['fim'] if opcao('sons_navegacao') else [])
            return
        self._ir(self.no.variations[0])

    def _voltar(self):
        p = self.no.parent
        if p is None: self._erro('Início da partida'); return
        saiu = p.variations[0] is not self.no
        sons = ['sair'] if saiu and opcao('sons_navegacao') else []
        if p.parent is None:
            self.no = p; self._desenhar()
            self._falar([('Início da partida', 'pt')], sons); return
        self._ir(p, 'Saiu da variante. ' if saiu else '', sons)

    def _inicio(self):
        s = _inicio_variante(self.no)
        if s.parent is None:
            self.no = s; self._desenhar(); self._falar([('Início da partida', 'pt')]); return
        self._ir(s, 'Início da variante. ')

    def _fim(self):
        no = self.no
        while no.variations: no = no.variations[0]
        if no is self.no: self._avancar(); return
        self._ir(no, 'Fim da linha. ')

    def _entrar(self, k):
        p = self.no.parent
        irmaos = p.variations if p is not None else []
        if k == 0:
            if not irmaos or irmaos[0] is self.no: self._erro('Já está na linha'); return
            self._ir(irmaos[0], 'Linha. ', ['sair'] if opcao('sons_navegacao') else []); return
        if len(irmaos) <= k:
            n = len(irmaos) - 1
            self._erro('Não há variante {}'.format(k) if n <= 0 else
                       'Só há {} variante{}'.format(n, 's' if n > 1 else '')); return
        self._ir(irmaos[k], 'Variante {}. '.format(k), ['entrar'] if opcao('sons_navegacao') else [])

    def _vizinha(self, passo):
        p = self.no.parent
        if p is None or len(p.variations) < 2: self._erro('Sem variantes aqui'); return
        i = p.variations.index(self.no) + passo
        if not 0 <= i < len(p.variations): self._erro('Não há mais variantes'); return
        self._ir(p.variations[i], 'Linha. ' if i == 0 else 'Variante {}. '.format(i))

    def _sair(self, ate_principal=False):
        if self.no.is_mainline(): self._erro('Já está na linha principal'); return
        no = self.no
        while True:
            s = _inicio_variante(no)
            no = s.parent.variations[0]
            if not ate_principal or no.is_mainline(): break
        prefixo = 'Linha principal. ' if no.is_mainline() else 'Volta à variante. '
        self._ir(no, prefixo, ['sair'] if opcao('sons_navegacao') else [])

    # informação
    def _ler_comentario(self):
        partes = self._comentarios(self.no)
        if not partes: self._falar([('Sem comentário', 'pt')]); return
        self._falar(partes)

    def _onde(self):
        b = self.no.board()
        if self.no.parent is None: t = 'Início da partida'
        elif _nulo(self.no): t = 'Texto do livro'
        else:
            antes = self.no.parent.board()
            t = 'Lance {} das {}'.format(antes.fullmove_number, 'brancas' if antes.turn else 'pretas')
        n = _nivel(self.no)
        t += ', na linha principal' if n == 0 else (', na variante' if n == 1 else ', na variante de nível {}'.format(n))
        t += '. Jogam as {}.'.format('brancas' if b.turn else 'pretas')
        self._falar([(t, 'pt')])

    def _cabecalho(self):
        h = self.game.headers; partes = []
        for k, nome in (('White', 'Brancas'), ('Black', 'Pretas'), ('Event', 'Evento'), ('Site', 'Local'),
                        ('Date', 'Data'), ('Round', 'Rodada'), ('ECO', 'ECO'), ('Opening', 'Abertura'),
                        ('Annotator', 'Comentários de')):
            v = h.get(k, '')
            if v and v not in ('?', '????.??.??', '-'): partes.append('{}: {}'.format(nome, v.replace('.??', '')))
        partes.append('Resultado: ' + resultado_em_palavras(h.get('Result', '*')))
        self._falar([('. '.join(partes), 'pt')])

    def _pecas_cor(self, cor):
        self._falar([(self._texto_pecas(cor), 'pt')])

    def _posicao(self):
        """Alt+P, como no SK Chess: as peças das duas cores e quem joga (10/11/2026)."""
        b = self.no.board()
        self._falar([('{}. {}. Jogam as {}.'.format(self._texto_pecas(chess.WHITE), self._texto_pecas(chess.BLACK),
                                                    'brancas' if b.turn else 'pretas'), 'pt')])

    def _ultimo_lance(self):
        """Alt+M, como no SK Chess: o lance que levou à posição atual, com o número."""
        if self.no.parent is None: self._falar([('Início da partida', 'pt')]); return
        if _nulo(self.no): self._falar([('Texto do livro', 'pt')]); return
        antes = self.no.parent.board()
        t = ('{}, {}' if antes.turn else '{} pretas, {}').format(antes.fullmove_number, san_em_palavras(antes.san(self.no.move)))
        self._falar([('Último lance: ' + t, 'pt')])

    def _lances_ate_aqui(self):
        """Alt+N, como no SK Chess: os lances do início da partida até a posição atual."""
        nos = []; no = self.no
        while no.parent is not None:
            if not _nulo(no): nos.append(no)
            no = no.parent
        if not nos: self._falar([('Início da partida, nenhum lance', 'pt')]); return
        itens = []
        for no in reversed(nos):
            antes = no.parent.board(); san = san_em_palavras(antes.san(no.move))
            if antes.turn: san = '{}, {}'.format(antes.fullmove_number, san)
            elif not itens: san = '{} pretas, {}'.format(antes.fullmove_number, san)
            itens.append(san)
        self._falar([('Lances: ' + '; '.join(itens), 'pt')])

    def _texto_pecas(self, cor):
        b = self.no.board(); partes = []
        for tipo in (chess.KING, chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN):
            sqs = sorted(b.pieces(tipo, cor), key=lambda s: (chess.square_file(s), chess.square_rank(s)))
            if not sqs: continue
            letra = chess.piece_symbol(tipo).upper()
            nome = PECAS['pt'][letra] if len(sqs) == 1 else PECAS_PLURAL[letra]
            casas = [casa(chess.square_name(s)) for s in sqs]
            lista = casas[0] if len(casas) == 1 else ', '.join(casas[:-1]) + ' e ' + casas[-1]
            partes.append('{} {}'.format(nome, lista))
        return ('Brancas: ' if cor else 'Pretas: ') + ('. '.join(partes) if partes else 'nenhuma peça')

    def _linha(self, coluna=None, fileira=None):
        b = self.no.board(); itens = []
        if coluna is not None:
            sqs = [chess.square(coluna, r) for r in range(8)]
            nome = 'Coluna ' + letra('abcdefgh'[coluna])
        else:
            sqs = [chess.square(f, fileira) for f in range(8)]
            nome = 'Fileira {}'.format(fileira + 1)
        for s in sqs:
            p = b.piece_at(s)
            if p:
                itens.append('{} {} {}'.format(PECAS['pt'][p.symbol().upper()],
                                               'branco' if p.color else 'preto', casa(chess.square_name(s))))
        self._falar([('{}: {}'.format(nome, ', '.join(itens)) if itens else nome + ' vazia', 'pt')])

    # teclado
    def keyPressEvent(self, e):
        k = e.key(); mod = e.modifiers()
        ctrl = bool(mod & Qt.KeyboardModifier.ControlModifier)
        alt = bool(mod & Qt.KeyboardModifier.AltModifier); shift = bool(mod & Qt.KeyboardModifier.ShiftModifier)
        K = Qt.Key
        if self._treino is not None and self._treino_tecla(e): return
        # 10/11/2026: coluna passou de Ctrl+letra para Alt+Shift+letra; Ctrl+A, C, E, F e G são do SK Chess
        if alt and shift and not ctrl and K.Key_A <= k <= K.Key_H: self._linha(coluna=k - K.Key_A); return
        if alt and not shift and not ctrl:   # teclas do SK Chess
            sk = {K.Key_P: self._posicao, K.Key_A: self._ler_comentario, K.Key_M: self._ultimo_lance,
                  K.Key_N: self._lances_ate_aqui}
            if k in sk: sk[k](); return
        vk = e.nativeVirtualKey()   # teclado ABNT2: Ctrl+6 chega como trema (¨), por isso o código da tecla
        if ctrl and 0x31 <= vk <= 0x38: self._linha(fileira=vk - 0x31); return
        if ctrl and k == K.Key_T and self._treino is None: self._treino_iniciar(); return
        if ctrl or alt: return super().keyPressEvent(e)
        acoes = {K.Key_Right: self._avancar, K.Key_Left: self._voltar, K.Key_Home: self._inicio,
                 K.Key_End: self._fim, K.Key_C: self._ler_comentario, K.Key_Up: lambda: self._vizinha(-1),
                 K.Key_Down: lambda: self._vizinha(1), K.Key_Backspace: self._sair,
                 K.Key_Escape: lambda: self._sair(True), K.Key_B: lambda: self._pecas_cor(chess.WHITE),
                 K.Key_P: lambda: self._pecas_cor(chess.BLACK), K.Key_N: self._onde,
                 K.Key_H: self._cabecalho, K.Key_T: self._treino_iniciar, K.Key_Space: lambda: fala().dizer(fala().ultimo),
                 K.Key_F1: lambda: self._falar([(AJUDA, 'pt')])}
        if k in acoes: acoes[k](); return
        if K.Key_0 <= k <= K.Key_9: self._entrar(k - K.Key_0); return
        super().keyPressEvent(e)

    def closeEvent(self, e):
        fala().parar(); super().closeEvent(e)

# ── Diálogo de voz ────────────────────────────────────────────────────────────
class DialogoVoz(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('Voz e sons')
        a = config(); f = fala()
        form = QFormLayout(self)
        self._voz = {}
        for idioma, rotulo in (('pt', 'Voz em português:'), ('en', 'Voz em inglês:')):
            cb = QComboBox(); cb.addItems(f.vozes(idioma) or ['(nenhuma instalada)'])
            if a['voz_' + idioma]: cb.setCurrentText(a['voz_' + idioma])
            cb.setAccessibleName(rotulo); form.addRow(rotulo, cb); self._voz[idioma] = cb
        self._vel = QSlider(Qt.Orientation.Horizontal); self._vel.setRange(-10, 10)
        self._vel.setValue(a['velocidade']); self._vel.setAccessibleName('Velocidade da fala')
        form.addRow('Velocidade:', self._vel)
        self._volume = QSlider(Qt.Orientation.Horizontal); self._volume.setRange(10, 100)
        self._volume.setValue(a['volume']); self._volume.setAccessibleName('Volume da fala')
        form.addRow('Volume:', self._volume)
        bt = QPushButton('Testar'); bt.clicked.connect(self._testar); form.addRow(bt)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject); form.addRow(bb)

    def _guardar(self):
        a = config()
        for idioma, cb in self._voz.items(): a['voz_' + idioma] = cb.currentText()
        a['velocidade'] = self._vel.value(); a['volume'] = self._volume.value()
        gravar(a); fala().aplicar_config()

    def _testar(self):
        self._guardar()
        fala().sequencia([('12, Cavalo éfe 3, xeque. 2 variantes.', 'pt'),
                          ('The knight on f3 controls the centre.', 'en')])

    def _ok(self):
        self._guardar(); self.accept()

# ── Menu ──────────────────────────────────────────────────────────────────────
def montar_menu(janela, menubar, abrir_leitor):
    """Menu Acessibilidade: 'Ativar' liga tudo; cada recurso é uma caixa de marcar."""
    m = menubar.addMenu('Acessibilidade')
    a = config()
    act_ativo = QAction('Ativar acessibilidade', janela, checkable=True)
    act_ativo.setChecked(a['ativo']); act_ativo.setShortcut(QKeySequence('Ctrl+Alt+A'))
    m.addAction(act_ativo)
    m.addSeparator()
    act_leitor = QAction('Abrir a partida no Leitor de estudo', janela)
    act_leitor.setShortcut(QKeySequence('Ctrl+L')); act_leitor.triggered.connect(abrir_leitor)
    m.addAction(act_leitor)
    m.addSeparator()
    dependentes = [act_leitor]
    for chave, rotulo, _ in OPCOES:
        act = QAction(rotulo, janela, checkable=True); act.setChecked(a[chave])
        act.toggled.connect(lambda v, c=chave: _set(c, v))
        m.addAction(act); dependentes.append(act)
    m.addSeparator()
    grupo = QActionGroup(janela); grupo.setExclusive(True)
    for valor, rotulo in (('voz', 'Fala pela voz do Windows'),
                          ('leitor', 'Fala pelo leitor de tela (NVDA, JAWS...)')):
        act = QAction(rotulo, janela, checkable=True); act.setChecked(a['saida'] == valor)
        act.triggered.connect(lambda _, v=valor: _set_saida(v))
        grupo.addAction(act); m.addAction(act); dependentes.append(act)
    act_voz = QAction('Voz e sons...', janela); act_voz.triggered.connect(lambda: DialogoVoz(janela).exec())
    m.addAction(act_voz); dependentes.append(act_voz)

    def ligar(v):
        _set('ativo', v)
        for d in dependentes: d.setEnabled(v)
        try:
            fala().dizer('Acessibilidade ligada' if v else 'Acessibilidade desligada')
        except Exception:
            pass
    act_ativo.toggled.connect(ligar)
    for d in dependentes: d.setEnabled(a['ativo'])
    return m

def _set(chave, valor):
    a = config(); a[chave] = bool(valor); gravar(a)

def _set_saida(valor):
    a = config(); a['saida'] = valor; gravar(a)
    if valor == 'leitor':
        nome = leitor_tela().nome()
        fala().dizer('Fala pelo leitor de tela: {}'.format(nome) if nome else
                     'Nenhum leitor de tela aberto. Enquanto isso, uso a voz do Windows.')
    else:
        fala().dizer('Fala pela voz do Windows')
