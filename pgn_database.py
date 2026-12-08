# FZA Chess Database — Backend (parser PGN, motor de xadrez)
# Copyright (C) 2026  Edson Fiuza
# Licenca: GNU GPL v3 — https://www.gnu.org/licenses/gpl-3.0.html
import re
import copy

# ── Padrões regex ─────────────────────────────────────────────────────────────

NUM_PAT     = re.compile(r'^\d+\.+$')
RESULT_PAT  = re.compile(r'^(?:1-0|0-1|1/2-1/2|1/2|½-½|\*)')
SAN_RE      = re.compile(r'^(?:(?:O-O-O|O-O)[+#!?]*|[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?[+#!?]*)$')  # 07/11/2026: roque com xeque (O-O+) era descartado
NUM_LINE_RE = re.compile(r'^(\d+)(\.{1,3})')

def _preprocess(s):
    s = re.sub(r'\b0-0-0\b', 'O-O-O', s)
    s = re.sub(r'\b0-0\b',   'O-O',   s)
    s = re.sub(r'(\d+)(\.{1,3})(\S)', r'\1\2 \3', s)
    return s

def _clean(t):
    return t and not NUM_PAT.match(t) and not RESULT_PAT.match(t)

# ── Parse PGN limpo ───────────────────────────────────────────────────────────

def parse_clean_pgn(text):
    headers = {}; body_lines = []; in_body = False
    for line in text.strip().splitlines():
        s = line.strip()
        if not in_body and s.startswith('['):
            m = re.match(r'\[(\w+)\s+"(.*)"\]', s)
            if m: headers[m.group(1)] = m.group(2)
        else:
            in_body = True; body_lines.append(s)
    body = _preprocess(' '.join(body_lines))
    body = re.sub(r'\{[^}]*\}', ' ', body)
    body = re.sub(r'\([^)]*\)', ' ', body)
    result = '*'
    rm = re.search(r'1-0|0-1|1/2-1/2|\*', body)
    if rm: result = rm.group(0); body = body[:rm.start()]
    moves = [t for t in body.split() if not NUM_PAT.match(t) and SAN_RE.match(t)]
    return headers, moves, result

# ── Parse texto anotado ───────────────────────────────────────────────────────

def parse_annotated(text, total_hm):
    body_lines = []
    in_body = False
    for line in text.strip().splitlines():
        s = line.strip()
        if not in_body and s.startswith('['): pass
        else:
            in_body = True
            if s: body_lines.append(s)

    move_comments = {}
    move_variants = {}
    intro_parts   = []
    last_hm       = -1
    last_white_mn = 0
    found_moves   = False

    def add_comment(hm, txt):
        txt = txt.strip()
        if not txt: return
        move_comments[hm] = (move_comments.get(hm,'') + ' ' + txt).strip()

    def add_variant(hm, txt):
        txt = txt.strip()
        if not txt: return
        move_variants.setdefault(hm, []).append(txt)

    def process_move_line(toks):
        nonlocal last_white_mn
        cur_hm   = last_hm
        i        = 0
        inline_text = []
        while i < len(toks):
            t = toks[i]
            m = NUM_LINE_RE.match(t)
            if m:
                if inline_text and cur_hm >= 0:
                    add_comment(cur_hm, ' '.join(inline_text))
                    inline_text = []
                mn   = int(m.group(1))
                dots = m.group(2)
                hm_w = (mn-1)*2
                hm_b = hm_w+1
                i   += 1
                if len(dots) >= 2:
                    if hm_b < total_hm and i < len(toks) and _clean(toks[i]) and not NUM_LINE_RE.match(toks[i]):
                        cur_hm = hm_b; i += 1
                else:
                    if mn > last_white_mn:
                        last_white_mn = mn
                    if i < len(toks) and _clean(toks[i]) and not NUM_LINE_RE.match(toks[i]):
                        cur_hm = hm_w; i += 1
                    if hm_b < total_hm and i < len(toks) and _clean(toks[i]) and not NUM_LINE_RE.match(toks[i]):
                        cur_hm = hm_b; i += 1
            else:
                inline_text.append(t)
                i += 1
        if inline_text and cur_hm >= 0:
            add_comment(cur_hm, ' '.join(inline_text))
        return cur_hm

    for line in body_lines:
        proc = _preprocess(line)
        toks = [t for t in proc.split() if t and not RESULT_PAT.match(t)]
        if not toks: continue
        m0 = NUM_LINE_RE.match(toks[0])
        if m0:
            mn0   = int(m0.group(1))
            dots0 = m0.group(2)
            is_black = len(dots0) >= 2
            if is_black:
                is_main = (mn0 >= last_white_mn)
            else:
                is_main = (mn0 > last_white_mn)
            if is_main:
                found_moves = True
                last_hm = process_move_line(toks)
            else:
                hm_target = (mn0-1)*2
                variant_body = line.strip()
                add_variant(hm_target, variant_body)
        else:
            if not found_moves:
                intro_parts.append(line)
            else:
                if last_hm >= 0:
                    add_comment(last_hm, line)

    intro = ' '.join(intro_parts).strip()
    return intro, move_comments, move_variants

# ── Mesclagem ─────────────────────────────────────────────────────────────────

def _wrap(text, width=72):
    words = text.split(); lines, cur = [], ''
    for w in words:
        if cur and len(cur)+1+len(w) > width: lines.append(cur); cur = w
        else: cur = (cur+' '+w).strip()
    if cur: lines.append(cur)
    return '\n'.join(lines)

def _reflow(body, width=80):
    toks = body.split(); lines, cur = [], ''
    for t in toks:
        if not t: continue
        if cur and len(cur)+1+len(t) > width: lines.append(cur); cur = t
        else: cur = (cur+' '+t).strip()
    if cur: lines.append(cur)
    return '\n'.join(lines)

def merge_pgns(clean_pgn, annotated_text):
    headers, clean_moves, result = parse_clean_pgn(clean_pgn)
    total_hm = len(clean_moves)
    intro, move_comments, move_variants = parse_annotated(annotated_text, total_hm)
    pgn_lines = []
    for k, v in headers.items():
        pgn_lines.append('[{} "{}"]'.format(k, v))
    pgn_lines.append('')
    if intro:
        pgn_lines.append(_wrap('{' + intro + '}'))
    parts = []; move_num = 1; white = True
    for idx, san in enumerate(clean_moves):
        if white: parts.append('{}.'.format(move_num))
        parts.append(san)
        if idx in move_comments:
            parts.append('{' + move_comments[idx] + '}')
            if white and idx+1 < total_hm:
                parts.append('{}...'.format(move_num))
        if idx in move_variants:
            for var in move_variants[idx]:
                parts.append('(' + var + ')')
            if white and idx+1 < total_hm and idx not in move_comments:
                parts.append('{}...'.format(move_num))
        if not white: move_num += 1
        white = not white
    parts.append(result)
    pgn_lines.append(_reflow(' '.join(parts)))
    return '\n'.join(pgn_lines)


# ── Parser de variantes do PGN mesclado ──────────────────────────────────────

def parse_variants_from_pgn(pgn_text):
    body_lines = []
    in_body = False
    for line in pgn_text.strip().splitlines():
        s = line.strip()
        if not in_body and s.startswith('['): pass
        else:
            in_body = True
            body_lines.append(s)
    # Mantém as quebras de linha dentro dos comentários. O parser de tokens
    # trata-as como whitespace para os lances, mas o exportador pode usar
    # linhas vazias para reconstruir parágrafos do texto original.
    body = ' '.join(body_lines)

    variants = {}

    tokens = re.findall(r'\([^()]*\)|\{[^}]*\}|\S+', body)

    move_idx  = 0
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t.startswith('{'):
            i += 1; continue
        if t.startswith('(') and t.endswith(')'):
            inner = t[1:-1].strip()
            inner = _preprocess(inner)
            inner = re.sub(r'\{[^}]*\}', ' ', inner)
            sans  = [x for x in inner.split()
                     if not NUM_PAT.match(x) and not RESULT_PAT.match(x) and SAN_RE.match(x)]
            if sans:
                key = max(move_idx - 1, 0)
                variants.setdefault(key, []).append(sans)
            i += 1; continue
        if NUM_PAT.match(t) or RESULT_PAT.match(t):
            i += 1; continue
        if SAN_RE.match(t):
            move_idx += 1
        i += 1

    return variants


# ── Motor de xadrez (sem dependencias externas) ───────────────────────────────

INIT_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

def board_to_fen(board, side='w', castling='KQkq', ep='-', move_idx=0):
    """Gera FEN a partir do board {(col,row): piece}. col=0=a, row=0=rank8."""
    rows = []
    for r in range(8):
        s = ''; empty = 0
        for c in range(8):
            p = board.get((c, r))
            if p:
                if empty: s += str(empty); empty = 0
                s += p
            else:
                empty += 1
        if empty: s += str(empty)
        rows.append(s)
    fm = max(1, move_idx // 2 + 1)
    return '{} {} {} {} 0 {}'.format('/'.join(rows), side, castling, ep, fm)

ECO_NAMES = {
    "A00":"Uncommon Opening","A01":"Nimzowitsch-Larsen Attack",
    "A02":"Bird's Opening","A03":"Bird's Opening",
    "A04":"Réti Opening","A05":"Réti Opening",
    "A06":"Réti Opening","A07":"King's Indian Attack",
    "A08":"King's Indian Attack","A09":"Réti Opening",
    "A10":"English Opening","A11":"English, Caro-Kann System",
    "A12":"English with b3","A13":"English Opening",
    "A14":"English, Neo-Catalan Declined","A15":"English Opening",
    "A16":"English Opening","A17":"English Opening",
    "A18":"English, Mikenas-Carls","A19":"English, Mikenas-Carls, Sicilian",
    "A20":"English Opening","A21":"English Opening",
    "A22":"English Opening","A23":"English Opening",
    "A24":"English Opening","A25":"English Opening",
    "A26":"English Opening","A27":"English Opening",
    "A28":"English Four Knights","A29":"English Four Knights, Spanish",
    "A30":"English, Symmetrical","A31":"English, Symmetrical",
    "A32":"English, Symmetrical","A33":"English, Symmetrical",
    "A34":"English, Symmetrical","A35":"English, Symmetrical",
    "A36":"English, Symmetrical","A37":"English, Symmetrical",
    "A38":"English, Symmetrical","A39":"English, Symmetrical",
    "A40":"Queen's Pawn","A41":"Queen's Pawn",
    "A42":"Modern Defense","A43":"Old Benoni",
    "A44":"Old Benoni","A45":"Queen's Pawn",
    "A46":"Queen's Pawn","A47":"Queen's Indian Defense",
    "A48":"King's Indian Defense","A49":"King's Indian Defense",
    "A50":"Queen's Pawn","A51":"Budapest Defense",
    "A52":"Budapest Defense","A53":"Old Indian Defense",
    "A54":"Old Indian Defense","A55":"Old Indian Defense",
    "A56":"Benoni Defense","A57":"Benko Gambit",
    "A58":"Benko Gambit","A59":"Benko Gambit",
    "A60":"Benoni Defense","A61":"Benoni Defense",
    "A62":"Benoni Defense","A63":"Benoni Defense",
    "A64":"Benoni Defense","A65":"Benoni Defense",
    "A66":"Benoni Defense","A67":"Benoni Defense",
    "A68":"Benoni Defense","A69":"Benoni Defense",
    "A70":"Benoni Defense","A71":"Benoni Defense",
    "A72":"Benoni Defense","A73":"Benoni Defense",
    "A74":"Benoni Defense","A75":"Benoni Defense",
    "A76":"Benoni Defense","A77":"Benoni Defense",
    "A78":"Benoni Defense","A79":"Benoni Defense",
    "A80":"Dutch Defense","A81":"Dutch Defense",
    "A82":"Dutch, Staunton Gambit","A83":"Dutch, Staunton Gambit",
    "A84":"Dutch Defense","A85":"Dutch with c4 & Nc3",
    "A86":"Dutch Defense","A87":"Dutch, Leningrad",
    "A88":"Dutch, Leningrad","A89":"Dutch, Leningrad",
    "A90":"Dutch Defense","A91":"Dutch Defense",
    "A92":"Dutch Defense","A93":"Dutch Defense",
    "A94":"Dutch Defense","A95":"Dutch Defense",
    "A96":"Dutch Defense","A97":"Dutch Defense",
    "A98":"Dutch Defense","A99":"Dutch Defense",
    "B00":"Uncommon King's Pawn","B01":"Scandinavian Defense",
    "B02":"Alekhine's Defense","B03":"Alekhine's Defense",
    "B04":"Alekhine's Defense, Modern","B05":"Alekhine's Defense, Modern",
    "B06":"Robatsch/Modern Defense","B07":"Pirc Defense",
    "B08":"Pirc, Classical","B09":"Pirc, Austrian Attack",
    "B10":"Caro-Kann Defense","B11":"Caro-Kann, Two Knights",
    "B12":"Caro-Kann Defense","B13":"Caro-Kann, Exchange",
    "B14":"Caro-Kann, Panov-Botvinnik","B15":"Caro-Kann Defense",
    "B16":"Caro-Kann, Bronstein-Larsen","B17":"Caro-Kann, Steinitz",
    "B18":"Caro-Kann, Classical","B19":"Caro-Kann, Classical",
    "B20":"Sicilian Defense","B21":"Sicilian, Grand Prix Attack",
    "B22":"Sicilian, Alapin","B23":"Sicilian, Closed",
    "B24":"Sicilian, Closed","B25":"Sicilian, Closed",
    "B26":"Sicilian, Closed","B27":"Sicilian Defense",
    "B28":"Sicilian, O'Kelly","B29":"Sicilian, Nimzovich-Rubinstein",
    "B30":"Sicilian Defense","B31":"Sicilian, Nimzovich-Rossolimo",
    "B32":"Sicilian Defense","B33":"Sicilian Defense",
    "B34":"Sicilian, Accelerated Dragon","B35":"Sicilian, Accelerated Dragon",
    "B36":"Sicilian, Accelerated Dragon","B37":"Sicilian, Accelerated Dragon",
    "B38":"Sicilian, Accelerated Dragon","B39":"Sicilian, Accelerated Dragon",
    "B40":"Sicilian Defense","B41":"Sicilian, Kan",
    "B42":"Sicilian, Kan","B43":"Sicilian, Kan",
    "B44":"Sicilian Defense","B45":"Sicilian Defense",
    "B46":"Sicilian Defense","B47":"Sicilian Defense",
    "B48":"Sicilian Defense","B49":"Sicilian Defense",
    "B50":"Sicilian Defense","B51":"Sicilian, Canal-Sokolsky",
    "B52":"Sicilian, Canal-Sokolsky","B53":"Sicilian Defense",
    "B54":"Sicilian Defense","B55":"Sicilian Defense",
    "B56":"Sicilian Defense","B57":"Sicilian Defense",
    "B58":"Sicilian Defense","B59":"Sicilian Defense",
    "B60":"Sicilian, Richter-Rauzer","B61":"Sicilian, Richter-Rauzer",
    "B62":"Sicilian, Richter-Rauzer","B63":"Sicilian, Richter-Rauzer",
    "B64":"Sicilian, Richter-Rauzer","B65":"Sicilian, Richter-Rauzer",
    "B66":"Sicilian, Richter-Rauzer","B67":"Sicilian, Richter-Rauzer",
    "B68":"Sicilian, Richter-Rauzer","B69":"Sicilian, Richter-Rauzer",
    "B70":"Sicilian, Dragon","B71":"Sicilian, Dragon",
    "B72":"Sicilian, Dragon","B73":"Sicilian, Dragon",
    "B74":"Sicilian, Dragon","B75":"Sicilian, Dragon",
    "B76":"Sicilian, Dragon","B77":"Sicilian, Dragon",
    "B78":"Sicilian, Dragon","B79":"Sicilian, Dragon",
    "B80":"Sicilian, Scheveningen","B81":"Sicilian, Scheveningen",
    "B82":"Sicilian, Scheveningen","B83":"Sicilian, Scheveningen",
    "B84":"Sicilian, Scheveningen","B85":"Sicilian, Scheveningen",
    "B86":"Sicilian, Sozin","B87":"Sicilian, Sozin",
    "B88":"Sicilian, Sozin","B89":"Sicilian, Sozin",
    "B90":"Sicilian, Najdorf","B91":"Sicilian, Najdorf",
    "B92":"Sicilian, Najdorf","B93":"Sicilian, Najdorf",
    "B94":"Sicilian, Najdorf","B95":"Sicilian, Najdorf",
    "B96":"Sicilian, Najdorf","B97":"Sicilian, Najdorf",
    "B98":"Sicilian, Najdorf","B99":"Sicilian, Najdorf",
    "C00":"French Defense","C01":"French, Exchange",
    "C02":"French, Advance","C03":"French Defense",
    "C04":"French Defense","C05":"French Defense",
    "C06":"French Defense","C07":"French Defense",
    "C08":"French Defense","C09":"French Defense",
    "C10":"French Defense","C11":"French Defense",
    "C12":"French Defense","C13":"French Defense",
    "C14":"French, Classical","C15":"French Defense",
    "C16":"French Defense","C17":"French Defense",
    "C18":"French Defense","C19":"French Defense",
    "C20":"King's Pawn","C21":"Center Game",
    "C22":"Center Game","C23":"Bishop's Opening",
    "C24":"Bishop's Opening","C25":"Vienna Game",
    "C26":"Vienna Game","C27":"Vienna Game",
    "C28":"Vienna Game","C29":"Vienna Gambit",
    "C30":"King's Gambit","C31":"King's Gambit, Falkbeer",
    "C32":"King's Gambit","C33":"King's Gambit",
    "C34":"King's Gambit, King's Knight","C35":"King's Gambit, King's Knight",
    "C36":"King's Gambit","C37":"King's Gambit",
    "C38":"King's Gambit","C39":"King's Gambit",
    "C40":"King's Pawn","C41":"Philidor Defense",
    "C42":"Petrov Defense","C43":"Petrov Defense",
    "C44":"King's Pawn","C45":"Scotch Game",
    "C46":"Three Knights","C47":"Four Knights",
    "C48":"Four Knights, Spanish","C49":"Four Knights, Double Spanish",
    "C50":"Italian Game","C51":"Evans Gambit",
    "C52":"Evans Gambit","C53":"Italian Game",
    "C54":"Italian Game","C55":"Italian Game",
    "C56":"Italian Game","C57":"Italian Game",
    "C58":"Two Knights Defense","C59":"Two Knights Defense",
    "C60":"Ruy Lopez","C61":"Ruy Lopez, Bird's Defense",
    "C62":"Ruy Lopez","C63":"Ruy Lopez, Schliemann",
    "C64":"Ruy Lopez, Classical","C65":"Ruy Lopez, Berlin",
    "C66":"Ruy Lopez","C67":"Ruy Lopez, Berlin",
    "C68":"Ruy Lopez, Exchange","C69":"Ruy Lopez, Exchange",
    "C70":"Ruy Lopez","C71":"Ruy Lopez",
    "C72":"Ruy Lopez","C73":"Ruy Lopez",
    "C74":"Ruy Lopez, Modern Steinitz","C75":"Ruy Lopez, Modern Steinitz",
    "C76":"Ruy Lopez, Modern Steinitz","C77":"Ruy Lopez",
    "C78":"Ruy Lopez","C79":"Ruy Lopez",
    "C80":"Ruy Lopez, Open","C81":"Ruy Lopez, Open",
    "C82":"Ruy Lopez, Open","C83":"Ruy Lopez, Open",
    "C84":"Ruy Lopez, Closed","C85":"Ruy Lopez, Closed",
    "C86":"Ruy Lopez, Worrall","C87":"Ruy Lopez",
    "C88":"Ruy Lopez","C89":"Ruy Lopez, Marshall",
    "C90":"Ruy Lopez","C91":"Ruy Lopez",
    "C92":"Ruy Lopez","C93":"Ruy Lopez",
    "C94":"Ruy Lopez","C95":"Ruy Lopez, Breyer",
    "C96":"Ruy Lopez","C97":"Ruy Lopez, Chigorin",
    "C98":"Ruy Lopez, Chigorin","C99":"Ruy Lopez, Chigorin",
    "D00":"Queen's Pawn","D01":"Richter-Veresov Attack",
    "D02":"Queen's Pawn","D03":"Torre Attack",
    "D04":"Queen's Pawn","D05":"Colle System",
    "D06":"Queen's Gambit","D07":"Queen's Gambit, Chigorin",
    "D08":"Queen's Gambit, Albin Counter","D09":"Queen's Gambit, Albin Counter",
    "D10":"Slav Defense","D11":"Slav Defense",
    "D12":"Slav Defense","D13":"Slav Defense",
    "D14":"Slav Defense, Exchange","D15":"Slav Defense",
    "D16":"Slav Defense","D17":"Slav Defense",
    "D18":"Slav Defense, Dutch","D19":"Slav Defense, Dutch",
    "D20":"Queen's Gambit Accepted","D21":"Queen's Gambit Accepted",
    "D22":"Queen's Gambit Accepted","D23":"Queen's Gambit Accepted",
    "D24":"Queen's Gambit Accepted","D25":"Queen's Gambit Accepted",
    "D26":"Queen's Gambit Accepted","D27":"Queen's Gambit Accepted",
    "D28":"Queen's Gambit Accepted","D29":"Queen's Gambit Accepted",
    "D30":"Queen's Gambit Declined","D31":"Queen's Gambit Declined",
    "D32":"Queen's Gambit, Tarrasch","D33":"Queen's Gambit, Tarrasch",
    "D34":"Queen's Gambit, Tarrasch","D35":"Queen's Gambit Declined",
    "D36":"Queen's Gambit, Exchange","D37":"Queen's Gambit Declined",
    "D38":"Queen's Gambit Declined","D39":"Queen's Gambit Declined",
    "D40":"Queen's Gambit Declined","D41":"Queen's Gambit Declined",
    "D42":"Queen's Gambit Declined","D43":"Semi-Slav Defense",
    "D44":"Semi-Slav, Anti-Meran Gambit","D45":"Semi-Slav Defense",
    "D46":"Semi-Slav Defense","D47":"Semi-Slav, Meran",
    "D48":"Semi-Slav, Meran","D49":"Semi-Slav, Meran",
    "D50":"Queen's Gambit Declined","D51":"Queen's Gambit Declined",
    "D52":"Queen's Gambit Declined","D53":"Queen's Gambit Declined",
    "D54":"Queen's Gambit Declined","D55":"Queen's Gambit Declined",
    "D56":"Queen's Gambit Declined","D57":"Queen's Gambit Declined",
    "D58":"QGD, Tartakower","D59":"QGD, Tartakower",
    "D60":"QGD, Orthodox","D61":"QGD, Orthodox",
    "D62":"QGD, Orthodox","D63":"QGD, Orthodox",
    "D64":"QGD, Orthodox","D65":"QGD, Orthodox",
    "D66":"QGD, Orthodox","D67":"QGD, Orthodox",
    "D68":"QGD, Orthodox","D69":"QGD, Orthodox",
    "D70":"Neo-Grünfeld Defense","D71":"Neo-Grünfeld Defense",
    "D72":"Neo-Grünfeld Defense","D73":"Neo-Grünfeld Defense",
    "D74":"Neo-Grünfeld Defense","D75":"Neo-Grünfeld Defense",
    "D76":"Neo-Grünfeld Defense","D77":"Neo-Grünfeld Defense",
    "D78":"Neo-Grünfeld Defense","D79":"Neo-Grünfeld Defense",
    "D80":"Grünfeld Defense","D81":"Grünfeld, Russian",
    "D82":"Grünfeld Defense","D83":"Grünfeld Defense",
    "D84":"Grünfeld Defense","D85":"Grünfeld Defense",
    "D86":"Grünfeld, Exchange","D87":"Grünfeld, Exchange",
    "D88":"Grünfeld, Exchange","D89":"Grünfeld, Exchange",
    "D90":"Grünfeld Defense","D91":"Grünfeld Defense",
    "D92":"Grünfeld Defense","D93":"Grünfeld Defense",
    "D94":"Grünfeld Defense","D95":"Grünfeld Defense",
    "D96":"Grünfeld Defense","D97":"Grünfeld, Russian",
    "D98":"Grünfeld, Russian","D99":"Grünfeld, Russian",
    "E00":"Queen's Pawn, Catalan","E01":"Catalan, Closed",
    "E02":"Catalan, Open","E03":"Catalan, Open",
    "E04":"Catalan, Open","E05":"Catalan, Open",
    "E06":"Catalan, Closed","E07":"Catalan, Closed",
    "E08":"Catalan, Closed","E09":"Catalan, Closed",
    "E10":"Queen's Indian","E11":"Bogo-Indian Defense",
    "E12":"Queen's Indian Defense","E13":"Queen's Indian Defense",
    "E14":"Queen's Indian Defense","E15":"Queen's Indian Defense",
    "E16":"Queen's Indian Defense","E17":"Queen's Indian Defense",
    "E18":"Queen's Indian, Old Main Line","E19":"Queen's Indian, Old Main Line",
    "E20":"Nimzo-Indian Defense","E21":"Nimzo-Indian, Three Knights",
    "E22":"Nimzo-Indian, Spielmann","E23":"Nimzo-Indian, Spielmann",
    "E24":"Nimzo-Indian, Sämisch","E25":"Nimzo-Indian, Sämisch",
    "E26":"Nimzo-Indian, Sämisch","E27":"Nimzo-Indian, Sämisch",
    "E28":"Nimzo-Indian, Sämisch","E29":"Nimzo-Indian, Sämisch",
    "E30":"Nimzo-Indian, Leningrad","E31":"Nimzo-Indian, Leningrad",
    "E32":"Nimzo-Indian, Classical","E33":"Nimzo-Indian, Classical",
    "E34":"Nimzo-Indian, Classical","E35":"Nimzo-Indian, Classical",
    "E36":"Nimzo-Indian, Classical","E37":"Nimzo-Indian, Classical",
    "E38":"Nimzo-Indian, Classical","E39":"Nimzo-Indian, Classical",
    "E40":"Nimzo-Indian Defense","E41":"Nimzo-Indian Defense",
    "E42":"Nimzo-Indian, Fischer","E43":"Nimzo-Indian, Fischer",
    "E44":"Nimzo-Indian, Fischer","E45":"Nimzo-Indian, Fischer",
    "E46":"Nimzo-Indian Defense","E47":"Nimzo-Indian Defense",
    "E48":"Nimzo-Indian Defense","E49":"Nimzo-Indian Defense",
    "E50":"Nimzo-Indian Defense","E51":"Nimzo-Indian Defense",
    "E52":"Nimzo-Indian Defense","E53":"Nimzo-Indian Defense",
    "E54":"Nimzo-Indian Defense","E55":"Nimzo-Indian Defense",
    "E56":"Nimzo-Indian Defense","E57":"Nimzo-Indian Defense",
    "E58":"Nimzo-Indian Defense","E59":"Nimzo-Indian Defense",
    "E60":"King's Indian Defense","E61":"King's Indian Defense",
    "E62":"King's Indian Defense","E63":"King's Indian Defense",
    "E64":"King's Indian Defense","E65":"King's Indian Defense",
    "E66":"King's Indian Defense","E67":"King's Indian Defense",
    "E68":"King's Indian, Orthodox","E69":"King's Indian, Orthodox",
    "E70":"King's Indian Defense","E71":"King's Indian, Makogonov",
    "E72":"King's Indian Defense","E73":"King's Indian, Averbakh",
    "E74":"King's Indian, Averbakh","E75":"King's Indian, Averbakh",
    "E76":"King's Indian, Four Pawns","E77":"King's Indian, Four Pawns",
    "E78":"King's Indian, Four Pawns","E79":"King's Indian, Four Pawns",
    "E80":"King's Indian, Sämisch","E81":"King's Indian, Sämisch",
    "E82":"King's Indian, Sämisch","E83":"King's Indian, Sämisch",
    "E84":"King's Indian, Sämisch","E85":"King's Indian, Sämisch",
    "E86":"King's Indian, Sämisch","E87":"King's Indian, Sämisch",
    "E88":"King's Indian, Sämisch","E89":"King's Indian, Sämisch",
    "E90":"King's Indian Defense","E91":"King's Indian Defense",
    "E92":"King's Indian, Classical","E93":"King's Indian, Petrosian",
    "E94":"King's Indian, Orthodox","E95":"King's Indian, Orthodox",
    "E96":"King's Indian, Orthodox","E97":"King's Indian, Orthodox",
    "E98":"King's Indian, Orthodox","E99":"King's Indian, Orthodox",
}

def fen_to_board(fen):
    parts = fen.split()
    rows  = parts[0].split('/')
    board = {}
    for r, row in enumerate(rows):
        c = 0
        for ch in row:
            if ch.isdigit(): c += int(ch)
            else: board[(c, r)] = ch; c += 1
    side     = parts[1]
    castling = parts[2] if len(parts) > 2 else '-'
    ep       = parts[3] if len(parts) > 3 else '-'
    return board, side, castling, ep

def _rc(sq):
    return ord(sq[0]) - ord('a'), 8 - int(sq[1])

def _sq(col, row):
    return chr(ord('a') + col) + str(8 - row)

def _path_clear(board, sc, sr, dc, dr):
    step_c = 0 if dc == sc else (1 if dc > sc else -1)
    step_r = 0 if dr == sr else (1 if dr > sr else -1)
    c, r = sc + step_c, sr + step_r
    while (c, r) != (dc, dr):
        if board.get((c, r)): return False
        c += step_c; r += step_r
    return True

def _can_reach(board, piece, sc, sr, dc, dr, ep, castling):
    p    = piece.upper()
    side = 'w' if piece.isupper() else 'b'
    dest = board.get((dc, dr))
    if dest and (dest.isupper() == piece.isupper()): return False
    if p == 'P':
        dir_      = -1 if side == 'w' else 1
        start_row = 6  if side == 'w' else 1
        if sc == dc:
            if dr == sr + dir_ and not board.get((dc, dr)): return True
            if sr == start_row and dr == sr+2*dir_ and not board.get((dc, sr+dir_)) and not board.get((dc, dr)): return True
        elif abs(dc-sc)==1 and dr==sr+dir_:
            if board.get((dc, dr)): return True
            if ep != '-' and _rc(ep)==(dc, dr): return True
        return False
    if p == 'N': return (abs(dc-sc), abs(dr-sr)) in [(1,2),(2,1)]
    if p == 'K': return max(abs(dc-sc), abs(dr-sr)) == 1
    if p == 'R':
        if sc != dc and sr != dr: return False
        return _path_clear(board, sc, sr, dc, dr)
    if p == 'B':
        if abs(dc-sc) != abs(dr-sr): return False
        return _path_clear(board, sc, sr, dc, dr)
    if p == 'Q':
        if sc==dc or sr==dr: return _path_clear(board, sc, sr, dc, dr)
        if abs(dc-sc)==abs(dr-sr): return _path_clear(board, sc, sr, dc, dr)
        return False
    return False

def apply_san(board, san, side, castling, ep):
    board    = dict(board)
    new_ep   = '-'
    new_cast = castling
    san_clean = san.rstrip('+#!?')

    if san_clean in ('O-O', 'O-O-O'):
        row = 7 if side == 'w' else 0
        if san_clean == 'O-O':
            board[(6,row)] = board.pop((4,row), None)
            board[(5,row)] = board.pop((7,row), None)
        else:
            board[(2,row)] = board.pop((4,row), None)
            board[(3,row)] = board.pop((0,row), None)
        if side == 'w': new_cast = new_cast.replace('K','').replace('Q','')
        else:           new_cast = new_cast.replace('k','').replace('q','')
        if not new_cast: new_cast = '-'
        return board, new_cast, new_ep

    promo = None
    if '=' in san_clean:
        idx2 = san_clean.index('=')
        promo = san_clean[idx2+1]
        san_clean = san_clean[:idx2]

    is_cap    = 'x' in san_clean
    san_clean = san_clean.replace('x', '')
    dest_sq   = san_clean[-2:]
    dc, dr    = _rc(dest_sq)

    if san_clean[0].isupper() and san_clean[0] in 'KQRBN':
        piece_ch = san_clean[0]
        hint     = san_clean[1:-2]
        piece    = piece_ch if side == 'w' else piece_ch.lower()
    else:
        piece_ch = 'P'
        hint     = san_clean[:-2]
        piece    = 'P' if side == 'w' else 'p'

    candidates = [(sc, sr) for (sc, sr), p in board.items()
                  if p == piece and _can_reach(board, p, sc, sr, dc, dr, ep, castling)]

    if len(candidates) > 1 and hint:
        filtered = [s for s in candidates if
                    (hint.isdigit() and str(8-s[1]) == hint) or
                    (hint.isalpha() and chr(ord('a')+s[0]) == hint)]
        if filtered: candidates = filtered

    if not candidates: return board, new_cast, new_ep

    sc, sr = candidates[0]

    if piece_ch == 'P' and is_cap and not board.get((dc, dr)):
        board.pop((dc, sr), None)

    moving = board.pop((sc, sr), None)
    if moving is None:
        return board, new_cast, new_ep
    board[(dc, dr)] = moving if not promo else (promo if side=='w' else promo.lower())

    if piece_ch == 'P' and abs(dr-sr) == 2:
        new_ep = _sq(dc, (sr+dr)//2)

    if moving == 'K':  new_cast = new_cast.replace('K','').replace('Q','')
    if moving == 'k':  new_cast = new_cast.replace('k','').replace('q','')
    if moving == 'R':
        if sc==7 and sr==7: new_cast = new_cast.replace('K','')
        if sc==0 and sr==7: new_cast = new_cast.replace('Q','')
    if moving == 'r':
        if sc==7 and sr==0: new_cast = new_cast.replace('k','')
        if sc==0 and sr==0: new_cast = new_cast.replace('q','')
    if not new_cast: new_cast = '-'
    return board, new_cast, new_ep

def build_positions(moves, start_fen=None):
    board, side, castling, ep = fen_to_board(start_fen or INIT_FEN)
    positions = [dict(board)]
    for san in moves:
        board, castling, ep = apply_san(board, san, side, castling, ep)
        positions.append(dict(board))
        side = 'b' if side == 'w' else 'w'
    return positions


# ── Interface Gráfica ─────────────────────────────────────────────────────────

import os
def split_pgn_file(content):
    """Separa um arquivo PGN com múltiplas partidas em lista de strings."""
    games = re.split(r'(?=\[Event\s+")', content)
    result = []
    for g in games:
        g = g.strip()
        if g and '[Event' in g:
            result.append(g)
    return result
def extract_headers(pgn_text):
    """Extrai dicionário de cabeçalhos de uma partida PGN."""
    return dict(re.findall(r'\[(\w+)\s+"([^"]*)"\]', pgn_text))


_FIG = {'K': '♔', 'Q': '♕', 'R': '♖', 'B': '♗', 'N': '♘'}

def _san_to_fig(san):
    """Converte SAN para notação com figurinos. Ex: Nf3 → ♘f3, O-O → O-O."""
    if not san:
        return san
    if san[0] in _FIG:
        return _FIG[san[0]] + san[1:]
    return san

def _gerar_pdf_partidas(games_pgn, path, source_path=None):
    """PDF estilo livro: 2 colunas, cabeçalho + notação com diagramas inline.
    Suporta múltiplas partidas em fluxo contínuo."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.lib import colors
    from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame,
                                    FrameBreak, Paragraph, Spacer,
                                    KeepTogether, HRFlowable, PageBreak,
                                    NextPageTemplate, Table, TableStyle)
    from reportlab.platypus.flowables import Flowable
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER, TA_LEFT
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    import os, sys, html as _html, io as _io

    # ── Fontes ───────────────────────────────────────────────────────────
    font_dir = '/usr/share/fonts/truetype/dejavu'
    try:
        pdfmetrics.registerFont(TTFont('DvSr',  os.path.join(font_dir,'DejaVuSerif.ttf')))
        pdfmetrics.registerFont(TTFont('DvSrB', os.path.join(font_dir,'DejaVuSerif-Bold.ttf')))
        pdfmetrics.registerFont(TTFont('DvSrI', os.path.join(font_dir,'DejaVuSerif-Italic.ttf')))
        F_BODY = 'DvSr'; F_BOLD = 'DvSrB'; F_ITAL = 'DvSrI'
    except Exception:
        F_BODY = 'Times-Roman'; F_BOLD = 'Times-Bold'; F_ITAL = 'Times-Italic'

    # Tenta fontes Chess Alpha para diagrama
    script_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
    alpha_candidates = [
        os.path.join(script_dir, 'Alpha.ttf'),
        os.path.join(script_dir, 'alpha.ttf'),
        os.path.join(os.path.dirname(path), 'Alpha.ttf'),
    ]
    alpha_path = next((p for p in alpha_candidates if os.path.isfile(p)), None)
    try:
        pdfmetrics.registerFont(TTFont('ChessAlpha', alpha_path))
        has_alpha = True
    except Exception:
        has_alpha = False

    # Tenta fonte com glifos Unicode de xadrez (Segoe UI Symbol no Windows)
    sym_candidates = [
        r'C:\Windows\Fonts\seguisym.ttf',
        r'C:\Windows\Fonts\seguisb.ttf',
        os.path.join(script_dir, 'seguisym.ttf'),
    ]
    sym_path = next((p for p in sym_candidates if os.path.isfile(p)), None)
    try:
        pdfmetrics.registerFont(TTFont('ChessSym', sym_path))
        PIECE_FONT = 'ChessSym'
    except Exception:
        PIECE_FONT = None

    ALPHA = {
        None: (None, 0xF02B),
        'K':  (0xF06B, 0xF04B), 'Q':  (0xF071, 0xF051),
        'R':  (0xF072, 0xF052), 'B':  (0xF062, 0xF042),
        'N':  (0xF068, 0xF048), 'P':  (0xF070, 0xF050),
        'k':  (0xF06C, 0xF04C), 'q':  (0xF077, 0xF057),
        'r':  (0xF074, 0xF054), 'b':  (0xF06E, 0xF04E),
        'n':  (0xF06A, 0xF04A), 'p':  (0xF06F, 0xF04F),
    }

    # ── Dimensões ────────────────────────────────────────────────────────
    PAGE_W, PAGE_H = A4
    M_SIDE = 1.8 * cm
    M_TOP  = 1.8 * cm
    M_BOT  = 1.8 * cm
    GAP    = 0.6 * cm
    COL_W  = (PAGE_W - 2*M_SIDE - GAP) / 2
    COL_H  = PAGE_H - M_TOP - M_BOT
    SQ     = 26

    # ── Estilos ───────────────────────────────────────────────────────────
    def S(name, **kw):
        base = dict(fontName=F_BODY, fontSize=11.5, leading=15.5,
                    alignment=TA_JUSTIFY, spaceAfter=0, spaceBefore=0)
        base.update(kw)
        return ParagraphStyle(name, **base)

    sEvent   = S('Ev', fontName=F_BODY,  fontSize=10,  leading=13,
                 alignment=TA_CENTER, textColor=colors.HexColor('#555555'))
    sOpening = S('Op', fontName=F_ITAL,  fontSize=10,  leading=13,
                 alignment=TA_CENTER, textColor=colors.HexColor('#555555'))
    sWhite   = S('Wh', fontName=F_BOLD,  fontSize=14,  leading=17,
                 alignment=TA_CENTER, spaceAfter=1)
    sBlack   = S('Bl', fontName=F_BOLD,  fontSize=14,  leading=17,
                 alignment=TA_CENTER, spaceAfter=3)
    sDate    = S('Dt', fontName=F_ITAL,  fontSize=9.5, leading=12,
                 alignment=TA_CENTER, textColor=colors.HexColor('#666666'), spaceAfter=5)
    sIntro   = S('In', fontName=F_ITAL,  fontSize=11,  leading=15,
                 textColor=colors.HexColor('#222244'), spaceAfter=5)
    sMoves   = S('Mo', fontName=F_BOLD,  fontSize=12,  leading=16,
                 alignment=TA_LEFT, spaceAfter=1, spaceBefore=2)
    sComment = S('Co', fontName=F_ITAL,  fontSize=11,  leading=15,
                 textColor=colors.HexColor('#0D47A1'),
                 leftIndent=3, rightIndent=3, spaceAfter=2, spaceBefore=1)
    sVariant = S('Va', fontName=F_ITAL,  fontSize=12,  leading=16,
                 textColor=colors.HexColor('#1B5E20'), leftIndent=10, spaceAfter=1)
    sCaption = S('Ca', fontName=F_ITAL,  fontSize=9.5, leading=12,
                 alignment=TA_CENTER, textColor=colors.HexColor('#444444'), spaceAfter=3)
    sResult  = S('Re', fontName=F_BOLD,  fontSize=13,  leading=17,
                 alignment=TA_CENTER, spaceBefore=6)
    sSep     = S('Se', fontName=F_BODY,  fontSize=1,   leading=1,
                 spaceBefore=8, spaceAfter=8)

    # ── Diagramas ─────────────────────────────────────────────────────────
    class AlphaDiagram(Flowable):
        def __init__(self, board, sq=SQ, alpha_map=None, font_name='ChessAlpha'):
            super().__init__()
            self.board=board; self.sq=sq
            self.alpha_map=alpha_map; self.font_name=font_name
            self.width=sq*8+16; self.height=sq*8+16
        def draw(self):
            c=self.canv; sq=self.sq; ox=12; oy=7
            c.setStrokeColor(colors.black)
            c.setLineWidth(1.5); c.rect(ox-1,oy-1,sq*8+2,sq*8+2)
            c.setLineWidth(0.4); c.rect(ox-2,oy-2,sq*8+4,sq*8+4)
            for r in range(8):
                for col in range(8):
                    dark=(r+col)%2==1
                    piece=self.board.get((col,r))
                    x=ox+col*sq; y=oy+(7-r)*sq
                    cp_pair=self.alpha_map.get(piece,self.alpha_map[None])
                    cp=cp_pair[1] if dark else cp_pair[0]
                    if cp is None:
                        c.setFillColor(colors.white)
                        c.setStrokeColor(colors.black); c.setLineWidth(0.25)
                        c.rect(x,y,sq,sq,fill=1,stroke=1)
                    else:
                        c.setFont(self.font_name,sq)
                        c.setFillColor(colors.black)
                        c.drawString(x,y+sq*0.05,chr(cp))
                        c.setStrokeColor(colors.black); c.setLineWidth(0.25)
                        c.setFillColor(colors.transparent)
                        c.rect(x,y,sq,sq,fill=0,stroke=1)
            # Coordenadas
            c.setFont('Helvetica',5.5); c.setFillColor(colors.black)
            for i in range(8):
                c.drawCentredString(ox+i*sq+sq/2,oy-6,chr(ord('a')+i))
                c.drawRightString(ox-3,oy+(7-i)*sq+sq/2-2,str(i+1))

    class HatchDiagram(Flowable):
        PIECE_UNI={'K':'♔','Q':'♕','R':'♖','B':'♗','N':'♘','P':'♙',
                   'k':'♚','q':'♛','r':'♜','b':'♝','n':'♞','p':'♟'}
        def __init__(self, board, sq=SQ, piece_font=None):
            super().__init__()
            self.board=board; self.sq=sq; self.piece_font=piece_font
            self.width=sq*8+16; self.height=sq*8+16
        def draw(self):
            c=self.canv; sq=self.sq; ox=12; oy=7
            c.setStrokeColor(colors.black)
            c.setLineWidth(1.5); c.rect(ox-1,oy-1,sq*8+2,sq*8+2)
            c.setLineWidth(0.4); c.rect(ox-2,oy-2,sq*8+4,sq*8+4)
            for r in range(8):
                for col in range(8):
                    dark=(r+col)%2==1
                    piece=self.board.get((col,r))
                    x=ox+col*sq; y=oy+(7-r)*sq
                    c.setFillColor(colors.HexColor('#B58863') if dark else colors.HexColor('#F0D9B5'))
                    c.setStrokeColor(colors.HexColor('#888888'))
                    c.setLineWidth(0.2)
                    c.rect(x,y,sq,sq,fill=1,stroke=1)
                    if not piece: continue
                    # Glifo sólido (lowercase) para ambas as cores — igual ao tabuleiro
                    sym = self.PIECE_UNI.get(piece.lower(), piece)
                    is_wp = piece.isupper()
                    cx = x + sq/2; cy = y + sq * 0.1
                    if self.piece_font:
                        fs = sq * 0.72
                        c.setFont(self.piece_font, fs)
                        outline_c = colors.HexColor('#111111') if is_wp else colors.HexColor('#CCCCCC')
                        fill_c    = colors.white if is_wp else colors.HexColor('#111111')
                        c.setFillColor(outline_c)
                        for dx, dy in ((1.2,1.2),(1.2,-1.2),(-1.2,1.2),(-1.2,-1.2),
                                       (1.2,0),(-1.2,0),(0,1.2),(0,-1.2)):
                            c.drawCentredString(cx+dx, cy+dy, sym)
                        c.setFillColor(fill_c)
                        c.drawCentredString(cx, cy, sym)
                    else:
                        c.setFont('Helvetica-Bold', sq*0.5)
                        letter = piece.upper()
                        c.setFillColor(colors.black)
                        c.drawCentredString(cx+0.5, cy-0.5, letter)
                        c.setFillColor(colors.white if is_wp else colors.HexColor('#222222'))
                        c.drawCentredString(cx, cy, letter)
            c.setFont('Helvetica',7); c.setFillColor(colors.black)
            for i,lt in enumerate('abcdefgh'):
                c.drawCentredString(ox+i*sq+sq/2,oy-9,lt)
            for i in range(8):
                c.drawRightString(ox-3,oy+i*sq+sq/2-3,str(i+1))

    def make_diagram(board_dict):
        bd = {}
        for k, v in board_dict.items():
            if isinstance(k, tuple):
                bd[k] = v
            else:
                col = ord(k[0]) - ord('a')
                row = int(k[1]) - 1
                bd[(col, row)] = v
        if has_alpha:
            return AlphaDiagram(bd, sq=SQ, alpha_map=ALPHA, font_name='ChessAlpha')
        return HatchDiagram(bd, sq=SQ, piece_font=PIECE_FONT)

    # ── Extrai Autor / Título do nome do arquivo ─────────────────────────────
    src_name = source_path or path
    basename = os.path.splitext(os.path.basename(src_name))[0]
    if ' - ' in basename:
        book_author, book_title = basename.split(' - ', 1)
    else:
        book_author = ''; book_title = basename

    # ── Helpers para tags ocultas do PGN ─────────────────────────────────────
    def _extract_evp(text):
        m = re.search(r'\[%evp\s+([^\]]+)\]', text)
        if not m: return None, text
        try:
            vals = [int(x.strip()) for x in m.group(1).split(',') if x.strip()]
        except Exception: return None, text
        return vals, (text[:m.start()] + text[m.end():]).strip()

    def _fmt_clk(match):
        parts = match.group(1).split(':')
        try:
            if len(parts) == 3:
                h, mn, s = int(parts[0]), int(parts[1]), int(parts[2])
                return ' [{}h {}m]'.format(h, mn) if h else ' [{}m {}s]'.format(mn, s)
        except Exception: pass
        return ''

    def _clean_hidden(txt):
        txt = re.sub(r'\[%clk\s+([^\]]+)\]', _fmt_clk, txt)
        txt = re.sub(r'\[%evp\s+[^\]]+\]', '', txt)
        txt = re.sub(r'\[%[a-zA-Z]+\s[^\]]*\]', '', txt)
        return txt.strip()

    def _make_evp_image(vals, w_cm=7, h_cm=4):
        try:
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
            fig, ax = plt.subplots(figsize=(w_cm/2.54, h_cm/2.54))
            n = len(vals)
            x = list(range(n))
            y = [max(-10, min(10, v/100)) for v in vals]
            ax.plot(x, y, color='#1A73E8', linewidth=1.2, zorder=3)
            ax.axhline(0, color='#333333', linewidth=0.6, linestyle='--', zorder=2)
            ax.fill_between(x, y, 0, where=[v >= 0 for v in y],
                            alpha=0.18, color='#AAAAAA', zorder=1)
            ax.fill_between(x, y, 0, where=[v < 0 for v in y],
                            alpha=0.18, color='#333333', zorder=1)
            # Eixo X em lances completos (1 lance = 2 meios-lances)
            tick_pos = list(range(0, n, 2))
            tick_lbl = [str(i//2 + 1) for i in tick_pos]
            # Mostra no máximo 10 marcações para não sobrecarregar
            step = max(1, len(tick_pos)//10)
            ax.set_xticks(tick_pos[::step])
            ax.set_xticklabels(tick_lbl[::step])
            ax.set_xlabel('Lance', fontsize=7, color='#444444')
            ax.set_ylabel('Vantagem (peões)', fontsize=7, color='#444444')
            ax.tick_params(labelsize=6, colors='#444444')
            ax.set_ylim(-5.5, 5.5)
            ax.spines['top'].set_visible(False)
            ax.spines['right'].set_visible(False)
            ax.grid(axis='y', color='#DDDDDD', linewidth=0.4, zorder=0)
            ax.set_facecolor('#FAFAFA')
            plt.tight_layout(pad=0.4)
            buf = _io.BytesIO()
            fig.savefig(buf, format='png', dpi=150, bbox_inches='tight')
            plt.close(fig)
            buf.seek(0)
            return buf
        except Exception:
            return None

    # ── Capa ─────────────────────────────────────────────────────────────────
    class CoverPage(Flowable):
        def __init__(self, title, author, n_games, pw, ph):
            super().__init__()
            self.title=title; self.author=author
            self.n_games=n_games; self.width=pw; self.height=ph

        def draw(self):
            c=self.canv; w=self.width; h=self.height; mg=1.0*cm

            c.setFillColor(colors.HexColor('#FAFAFA'))
            c.rect(0,0,w,h,fill=1,stroke=0)

            c.setStrokeColor(colors.HexColor('#2C3E50'))
            c.setLineWidth(2.0)
            c.rect(mg,mg,w-2*mg,h-2*mg,fill=0,stroke=1)
            c.setLineWidth(0.5); c.setDash(4,3)
            c.rect(mg+7,mg+7,w-2*mg-14,h-2*mg-14,fill=0,stroke=1)
            c.setDash()

            csz=6
            for cx_,cy_ in [(mg,mg),(w-mg,mg),(mg,h-mg),(w-mg,h-mg)]:
                c.setFillColor(colors.HexColor('#2C3E50'))
                c.rect(cx_-csz/2,cy_-csz/2,csz,csz,fill=1,stroke=0)

            # Mini tabuleiro 3×3 como logo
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
                    c.rect(ox_b+col*(bsz+gap), oy_b+row*(bsz+gap), bsz, bsz, fill=1, stroke=1)

            c.setFont('Helvetica-Bold',22); c.setFillColor(colors.HexColor('#2C3E50'))
            c.drawCentredString(lx, ly-total/2-26, 'FZA')
            c.setFont('Helvetica',8); c.setFillColor(colors.HexColor('#7F8C8D'))
            c.drawCentredString(lx, ly-total/2-37, 'Chess Database')

            sep_y=ly-total/2-48
            c.setStrokeColor(colors.HexColor('#AABBCC'))
            c.setLineWidth(0.8)
            c.line(w*0.25,sep_y,w*0.75,sep_y)

            # Título
            if self.title:
                words=self.title.split(); lines_t=['']; max_w=w-4*mg
                for wd in words:
                    test=lines_t[-1]+(' ' if lines_t[-1] else '')+wd
                    if c.stringWidth(test,'Helvetica-Bold',26)<max_w:
                        lines_t[-1]=test
                    else:
                        lines_t.append(wd)
                ln_h=32; ty=h*0.38+(len(lines_t)-1)*ln_h/2
                c.setFont('Helvetica-Bold',26)
                c.setFillColor(colors.HexColor('#1A2530'))
                for li,lt in enumerate(lines_t):
                    c.drawCentredString(lx, ty-li*ln_h, lt)

            # Nº de partidas
            if self.n_games > 1:
                c.setFont('Helvetica',10); c.setFillColor(colors.HexColor('#888888'))
                c.drawCentredString(lx, h*0.38-(len(getattr(self,'_lines_t',[1]))-1)*32-22,
                                    '{} partidas'.format(self.n_games))

            # Autor
            if self.author:
                c.setFont('Helvetica',12); c.setFillColor(colors.HexColor('#555555'))
                c.drawRightString(w-mg-0.6*cm, mg+0.9*cm, self.author)

    _NAG_SYM_PDF = {
        '$1':'!','$2':'?','$3':'!!','$4':'??','$5':'!?','$6':'?!',
        '$10':'=','$11':'∞','$14':'+=','$15':'+/-','$16':'+-',
        '$17':'-+','$19':'=+',
    }
    def process_comment(txt):
        if not txt: return ''
        txt = _clean_hidden(txt)
        txt = txt.replace('[D]', '').strip()
        for k, v in _NAG_SYM_PDF.items():
            txt = txt.replace(k, '<b>{}</b>'.format(v))
        return ''.join(
            p if (p.startswith('<b>') and p.endswith('</b>'))
            else _html.escape(p)
            for p in re.split(r'(<b>.*?</b>)', txt))

    _FIG = {'K':'♔','Q':'♕','R':'♖','B':'♗','N':'♘'}
    def san_to_fig(san):
        if not san or not PIECE_FONT or san[0] not in _FIG: return san
        return '<font name="{}">{}</font>{}'.format(PIECE_FONT, _FIG[san[0]], san[1:])

    def format_vcmt(text):
        """Formata comentário de variante para PDF: remove {}/(), colore sub-variantes em vermelho."""
        if not text: return ''
        result = []
        i = 0
        n = len(text)
        while i < n:
            ch = text[i]
            if ch == '(':
                depth = 1; j = i + 1
                while j < n and depth > 0:
                    if text[j] == '(': depth += 1
                    elif text[j] == ')': depth -= 1
                    j += 1
                sv = text[i+1:j-1].strip().replace('{', '').replace('}', '')
                if sv:
                    result.append('<font color="#B71C1C">{}</font>'.format(_html.escape(sv)))
                i = j if j > i else i + 1
            elif ch in '{}':
                i += 1
            elif ch == ')':
                i += 1  # ) avulso — descarta sem travar
            else:
                j = i
                while j < n and text[j] not in '(){}':
                    j += 1
                plain = text[i:j].strip()
                if plain:
                    result.append(_html.escape(plain))
                i = j if j > i else i + 1
        return ' '.join(r for r in result if r)

    # ── ECO → Nome em português ───────────────────────────────────────────────
    _ECO_PT = {
        'A00':'Irregulares','A01':'Larsen','A02':'Ataque Bird','A03':'Ataque Bird',
        'A04':'Reti','A05':'Reti','A06':'Reti','A07':'Reti (Sistema Italiano)',
        'A08':'Reti','A09':'Reti','A10':'Inglesa','A11':'Inglesa (Eslava)',
        'A12':'Inglesa (Londres)','A13':'Inglesa','A14':'Inglesa','A15':'Inglesa',
        'A16':'Inglesa','A17':'Inglesa','A18':'Inglesa (Mikenas)','A19':'Inglesa (Mikenas)',
        'A20':'Inglesa (1...e5)','A21':'Inglesa','A22':'Inglesa','A23':'Inglesa',
        'A24':'Inglesa','A25':'Inglesa (Siciliana Invertida)','A26':'Inglesa',
        'A27':'Inglesa','A28':'Inglesa (Quatro Cavalos)','A29':'Inglesa (Quatro Cavalos)',
        'A30':'Inglesa (Simétrica)','A31':'Inglesa (Simétrica)','A32':'Inglesa (Simétrica)',
        'A33':'Inglesa (Simétrica)','A34':'Inglesa (Simétrica)','A35':'Inglesa (Simétrica)',
        'A36':'Inglesa (Simétrica)','A37':'Inglesa (Simétrica)','A38':'Inglesa (Simétrica)',
        'A39':'Inglesa (Simétrica)','A40':'Defesa Moderna','A41':'Defesa Moderna',
        'A42':'Defesa Pirca/Moderna','A43':'Benoni Antigo','A44':'Benoni Antigo',
        'A45':'Ataque Trompowsky','A46':'Sistema Londres','A47':'Índia da Dama',
        'A48':'Sistema Londres','A49':'Sistema Londres','A50':'Índia do Rei',
        'A51':'Defesa Budapest','A52':'Defesa Budapest (Rubinstein)',
        'A53':'Velha Índia','A54':'Velha Índia','A55':'Velha Índia',
        'A56':'Benoni Tcheco','A57':'Contra-Gambito Benko','A58':'Gambito Benko Aceito',
        'A59':'Gambito Benko Aceito','A60':'Benoni Moderno','A61':'Benoni Moderno',
        'A62':'Benoni (Fiancheto)','A63':'Benoni (Fiancheto)','A64':'Benoni (Fiancheto)',
        'A65':'Benoni','A66':'Benoni','A67':'Benoni','A68':'Benoni Clássico',
        'A69':'Benoni Clássico','A70':'Benoni Clássico','A71':'Benoni Clássico',
        'A72':'Benoni Clássico','A73':'Benoni Clássico','A74':'Benoni Clássico',
        'A75':'Benoni Clássico','A76':'Benoni Clássico','A77':'Benoni Clássico',
        'A78':'Benoni Clássico','A79':'Benoni Clássico','A80':'Holandesa',
        'A81':'Holandesa','A82':'Holandesa (Gambito Staunton)','A83':'Holandesa (Gambito Staunton)',
        'A84':'Holandesa','A85':'Holandesa','A86':'Holandesa (Fiancheto)',
        'A87':'Holandesa (Fiancheto)','A88':'Holandesa (Leningrado)','A89':'Holandesa (Leningrado)',
        'A90':'Holandesa (Stonewall)','A91':'Holandesa (Stonewall)','A92':'Holandesa (Stonewall)',
        'A93':'Holandesa (Stonewall)','A94':'Holandesa (Stonewall)','A95':'Holandesa (Stonewall)',
        'A96':'Holandesa (Clássica)','A97':'Holandesa (Ilyin-Zhenevsky)',
        'A98':'Holandesa (Ilyin-Zhenevsky)','A99':'Holandesa (Fiancheto)',
        'B00':'Defesas Irregulares','B01':'Defesa Escandinava','B02':'Defesa Alekhine',
        'B03':'Defesa Alekhine','B04':'Defesa Alekhine (Moderna)','B05':'Defesa Alekhine (Moderna)',
        'B06':'Defesa Moderna','B07':'Defesa Pirca','B08':'Defesa Pirca (Clássica)',
        'B09':'Defesa Pirca (Ataque Austríaco)','B10':'Defesa Caro-Kann',
        'B11':'Caro-Kann (Dois Cavalos)','B12':'Caro-Kann (Avanço)','B13':'Caro-Kann (Troca)',
        'B14':'Caro-Kann (Panov)','B15':'Caro-Kann','B16':'Caro-Kann (Bronstein-Larsen)',
        'B17':'Caro-Kann (Smyslov)','B18':'Caro-Kann (Clássica)','B19':'Caro-Kann (Clássica)',
        'B20':'Defesa Siciliana','B21':'Siciliana (Grand Prix/Smith-Morra)',
        'B22':'Siciliana (Alapin)','B23':'Siciliana Fechada','B24':'Siciliana Fechada',
        'B25':'Siciliana Fechada','B26':'Siciliana Fechada','B27':'Siciliana',
        'B28':'Siciliana (O\'Kelly)','B29':'Siciliana (Nimzovitch)','B30':'Siciliana',
        'B31':'Siciliana (Rossolimo)','B32':'Siciliana','B33':'Siciliana (Pelikan/Sveshnikov)',
        'B34':'Siciliana','B35':'Siciliana','B36':'Siciliana (Maróczy)',
        'B37':'Siciliana (Maróczy)','B38':'Siciliana (Maróczy)','B39':'Siciliana (Maróczy)',
        'B40':'Siciliana','B41':'Siciliana (Kan)','B42':'Siciliana (Kan)',
        'B43':'Siciliana (Kan)','B44':'Siciliana (Taimanov)','B45':'Siciliana (Taimanov)',
        'B46':'Siciliana (Taimanov)','B47':'Siciliana (Taimanov)','B48':'Siciliana (Taimanov)',
        'B49':'Siciliana (Taimanov)','B50':'Siciliana','B51':'Siciliana (Moscou)',
        'B52':'Siciliana (Moscou)','B53':'Siciliana','B54':'Siciliana',
        'B55':'Siciliana','B56':'Siciliana','B57':'Siciliana (Clássica)',
        'B58':'Siciliana (Boleslavsky)','B59':'Siciliana (Boleslavsky)',
        'B60':'Siciliana (Richter-Rauzer)','B61':'Siciliana (Richter-Rauzer)',
        'B62':'Siciliana (Richter-Rauzer)','B63':'Siciliana (Richter-Rauzer)',
        'B64':'Siciliana (Richter-Rauzer)','B65':'Siciliana (Richter-Rauzer)',
        'B66':'Siciliana (Richter-Rauzer)','B67':'Siciliana (Richter-Rauzer)',
        'B68':'Siciliana (Richter-Rauzer)','B69':'Siciliana (Richter-Rauzer)',
        'B70':'Siciliana Dragão','B71':'Siciliana Dragão','B72':'Siciliana Dragão',
        'B73':'Siciliana Dragão (Clássica)','B74':'Siciliana Dragão (Clássica)',
        'B75':'Siciliana Dragão (Iugoslava)','B76':'Siciliana Dragão (Iugoslava)',
        'B77':'Siciliana Dragão (Iugoslava)','B78':'Siciliana Dragão (Iugoslava)',
        'B79':'Siciliana Dragão (Iugoslava)','B80':'Siciliana Scheveningen',
        'B81':'Siciliana Scheveningen (Keres)','B82':'Siciliana Scheveningen',
        'B83':'Siciliana Scheveningen','B84':'Siciliana Scheveningen',
        'B85':'Siciliana Scheveningen','B86':'Siciliana (Sozin)','B87':'Siciliana (Sozin)',
        'B88':'Siciliana (Sozin)','B89':'Siciliana (Sozin/Velimirovic)',
        'B90':'Siciliana Najdorf','B91':'Siciliana Najdorf','B92':'Siciliana Najdorf',
        'B93':'Siciliana Najdorf','B94':'Siciliana Najdorf','B95':'Siciliana Najdorf',
        'B96':'Siciliana Najdorf (Veneno)','B97':'Siciliana Najdorf','B98':'Siciliana Najdorf',
        'B99':'Siciliana Najdorf',
        'C00':'Defesa Francesa','C01':'Francesa (Troca)','C02':'Francesa (Avanço)',
        'C03':'Francesa (Tarrasch)','C04':'Francesa (Tarrasch)','C05':'Francesa (Tarrasch)',
        'C06':'Francesa (Tarrasch)','C07':'Francesa (Tarrasch)','C08':'Francesa (Tarrasch)',
        'C09':'Francesa (Tarrasch)','C10':'Francesa (Rubinstein)','C11':'Francesa (Clássica)',
        'C12':'Francesa (MacCutcheon)','C13':'Francesa (Clássica)','C14':'Francesa (Clássica)',
        'C15':'Francesa (Winawer)','C16':'Francesa (Winawer)','C17':'Francesa (Winawer)',
        'C18':'Francesa (Winawer)','C19':'Francesa (Winawer)','C20':'Abertura do Rei',
        'C21':'Gambito do Centro','C22':'Jogo do Centro','C23':'Gambito do Bispo',
        'C24':'Gambito do Bispo','C25':'Gambito de Viena','C26':'Partida de Viena',
        'C27':'Partida de Viena','C28':'Partida de Viena','C29':'Partida de Viena',
        'C30':'Gambito do Rei','C31':'Gambito do Rei (Falkbeer)','C32':'Gambito do Rei (Falkbeer)',
        'C33':'Gambito do Rei Aceito','C34':'Gambito do Rei (Schallop)',
        'C35':'Gambito do Rei (Cunningham)','C36':'Gambito do Rei','C37':'Gambito do Rei (Muzio)',
        'C38':'Gambito do Rei','C39':'Gambito do Rei (Kieseritzky)',
        'C40':'Defesa Latvian/Elephante','C41':'Defesa Philidor','C42':'Partida Russa (Petrov)',
        'C43':'Partida Russa (Moderna)','C44':'Abertura Escocesa','C45':'Partida Escocesa',
        'C46':'Três Cavalos','C47':'Quatro Cavalos','C48':'Quatro Cavalos',
        'C49':'Quatro Cavalos (Duplo Ruy Lopez)','C50':'Giuoco Piano',
        'C51':'Gambito Evans','C52':'Gambito Evans','C53':'Giuoco Piano',
        'C54':'Giuoco Piano','C55':'Italiana (Dois Cavalos)','C56':'Italiana (Dois Cavalos)',
        'C57':'Italiana (Dois Cavalos)','C58':'Italiana (Dois Cavalos)',
        'C59':'Italiana (Dois Cavalos)','C60':'Ruy Lopez','C61':'Ruy Lopez (Defesa do Bispo)',
        'C62':'Ruy Lopez (Steinitz)','C63':'Ruy Lopez (Schliemann)','C64':'Ruy Lopez (Clássica)',
        'C65':'Ruy Lopez (Berlim)','C66':'Ruy Lopez (Berlim)','C67':'Ruy Lopez (Berlim — Final)',
        'C68':'Ruy Lopez (Troca)','C69':'Ruy Lopez (Troca)','C70':'Ruy Lopez (Moderna)',
        'C71':'Ruy Lopez (Moderna)','C72':'Ruy Lopez (Moderna)','C73':'Ruy Lopez (Moderna)',
        'C74':'Ruy Lopez (Moderna)','C75':'Ruy Lopez (Moderna)','C76':'Ruy Lopez (Moderna)',
        'C77':'Ruy Lopez (Steinitz Atrasada)','C78':'Ruy Lopez (Arkhangelsk)',
        'C79':'Ruy Lopez (Ruy Aberto)','C80':'Ruy Lopez (Ruy Aberto)',
        'C81':'Ruy Lopez (Ruy Aberto — Howell)','C82':'Ruy Lopez (Ruy Aberto)',
        'C83':'Ruy Lopez (Ruy Aberto — Clássica)','C84':'Ruy Lopez (Fechado)',
        'C85':'Ruy Lopez (Fechado)','C86':'Ruy Lopez (Worrall)','C87':'Ruy Lopez (Fechado)',
        'C88':'Ruy Lopez (Anti-Marshall)','C89':'Ruy Lopez (Marshall)',
        'C90':'Ruy Lopez (Fechado)','C91':'Ruy Lopez (Fechado)','C92':'Ruy Lopez (Fechado)',
        'C93':'Ruy Lopez (Smyslov)','C94':'Ruy Lopez (Breyer)','C95':'Ruy Lopez (Breyer)',
        'C96':'Ruy Lopez (Chigorin)','C97':'Ruy Lopez (Chigorin)','C98':'Ruy Lopez (Chigorin)',
        'C99':'Ruy Lopez (Chigorin)',
        'D00':'Gambito da Dama','D01':'Sistema Veresov','D02':'Abertura da Dama',
        'D03':'Sistema Torre','D04':'Abertura da Dama','D05':'Sistema Colle',
        'D06':'Gambito da Dama','D07':'Gambito da Dama (Chigorin)','D08':'Gambito Albin',
        'D09':'Gambito Albin','D10':'Gambito da Dama (Caro-Kann)','D11':'Sistema Slav',
        'D12':'Sistema Slav','D13':'Sistema Slav','D14':'Sistema Slav (Troca)',
        'D15':'Sistema Slav','D16':'Sistema Slav','D17':'Sistema Slav',
        'D18':'Sistema Slav (Holandesa)','D19':'Sistema Slav (Holandesa)',
        'D20':'Gambito da Dama Aceito','D21':'Gambito da Dama Aceito',
        'D22':'GDA (Alekhine)','D23':'Gambito da Dama Aceito','D24':'Gambito da Dama Aceito',
        'D25':'Gambito da Dama Aceito','D26':'Gambito da Dama Aceito',
        'D27':'GDA (Clássica)','D28':'GDA (Clássica)','D29':'Gambito da Dama Aceito',
        'D30':'Gambito da Dama Recusado','D31':'GDR (Semi-Eslava)','D32':'GDR (Tarrasch)',
        'D33':'GDR (Tarrasch)','D34':'GDR (Tarrasch)','D35':'Gambito da Dama Recusado',
        'D36':'GDR (Troca)','D37':'Gambito da Dama Recusado','D38':'GDR (Ragozin)',
        'D39':'GDR (Ragozin)','D40':'GDR (Semi-Tarrasch)','D41':'GDR (Semi-Tarrasch)',
        'D42':'GDR (Semi-Tarrasch)','D43':'Semi-Eslava','D44':'Semi-Eslava (Anti-Meran)',
        'D45':'Semi-Eslava','D46':'Semi-Eslava','D47':'Semi-Eslava (Meran)',
        'D48':'Semi-Eslava (Meran)','D49':'Semi-Eslava (Meran)',
        'D50':'GDR (Defesa Tartakower)','D51':'GDR (Cambridge Springs)',
        'D52':'GDR (Cambridge Springs)','D53':'Gambito da Dama','D54':'Gambito da Dama',
        'D55':'GDR (Lasker)','D56':'GDR (Lasker)','D57':'Gambito da Dama',
        'D58':'GDR (Tartakower)','D59':'GDR (Tartakower)',
        'D60':'GDR (Ortodoxa)','D61':'GDR (Ortodoxa)','D62':'GDR (Ortodoxa)',
        'D63':'GDR (Ortodoxa)','D64':'GDR (Ortodoxa)','D65':'GDR (Ortodoxa)',
        'D66':'Gambito da Dama','D67':'GDR (Capablanca)','D68':'Gambito da Dama',
        'D69':'Gambito da Dama','D70':'Defesa Grünfeld','D71':'Defesa Grünfeld',
        'D72':'Defesa Grünfeld','D73':'Defesa Grünfeld','D74':'Defesa Grünfeld',
        'D75':'Defesa Grünfeld','D76':'Defesa Grünfeld','D77':'Defesa Grünfeld',
        'D78':'Defesa Grünfeld','D79':'Defesa Grünfeld','D80':'Defesa Grünfeld',
        'D81':'Defesa Grünfeld','D82':'Grünfeld (Brinckmann)','D83':'Defesa Grünfeld',
        'D84':'Defesa Grünfeld','D85':'Grünfeld (Troca)','D86':'Grünfeld (Troca)',
        'D87':'Grünfeld (Spassky)','D88':'Grünfeld (Spassky)','D89':'Grünfeld (Spassky)',
        'D90':'Grünfeld (Taimanov)','D91':'Defesa Grünfeld','D92':'Defesa Grünfeld',
        'D93':'Defesa Grünfeld','D94':'Defesa Grünfeld','D95':'Defesa Grünfeld',
        'D96':'Grünfeld (Sistema Russo)','D97':'Grünfeld (Sistema Russo)',
        'D98':'Grünfeld (Sistema Russo)','D99':'Grünfeld (Sistema Russo)',
        'E00':'Índia da Dama','E01':'Catalan','E02':'Catalan Aberta','E03':'Catalan Aberta',
        'E04':'Catalan Aberta','E05':'Catalan Aberta','E06':'Catalan Fechada',
        'E07':'Catalan Fechada','E08':'Catalan Fechada','E09':'Catalan Fechada',
        'E10':'Índia da Dama','E11':'Defesa Bogo-Índia','E12':'Índia da Dama (Londres)',
        'E13':'Índia da Dama (Fiancheto)','E14':'Índia da Dama','E15':'Índia da Dama (Fiancheto)',
        'E16':'Índia da Dama (Fiancheto)','E17':'Índia da Dama (Fiancheto)',
        'E18':'Índia da Dama (Fiancheto)','E19':'Índia da Dama (Fiancheto)',
        'E20':'Defesa Nimzo-Índia','E21':'Defesa Nimzo-Índia','E22':'Nimzo-Índia (Zurich)',
        'E23':'Nimzo-Índia (Zurich)','E24':'Nimzo-Índia (Sämisch)','E25':'Nimzo-Índia (Sämisch)',
        'E26':'Nimzo-Índia (Sämisch)','E27':'Nimzo-Índia (Sämisch)','E28':'Nimzo-Índia (Sämisch)',
        'E29':'Nimzo-Índia (Sämisch)','E30':'Nimzo-Índia (Leningrad)',
        'E31':'Nimzo-Índia (Leningrad)','E32':'Nimzo-Índia (Clássica)',
        'E33':'Nimzo-Índia (Clássica)','E34':'Nimzo-Índia (Clássica)',
        'E35':'Nimzo-Índia (Clássica)','E36':'Nimzo-Índia (Clássica)',
        'E37':'Nimzo-Índia (Clássica)','E38':'Nimzo-Índia (Clássica)',
        'E39':'Nimzo-Índia (Clássica)','E40':'Defesa Nimzo-Índia',
        'E41':'Defesa Nimzo-Índia','E42':'Nimzo-Índia (Rubinstein)','E43':'Nimzo-Índia (Fischer)',
        'E44':'Nimzo-Índia (Fischer)','E45':'Nimzo-Índia (Fischer)',
        'E46':'Nimzo-Índia (Reshevsky)','E47':'Defesa Nimzo-Índia','E48':'Defesa Nimzo-Índia',
        'E49':'Defesa Nimzo-Índia','E50':'Defesa Nimzo-Índia','E51':'Defesa Nimzo-Índia',
        'E52':'Defesa Nimzo-Índia','E53':'Defesa Nimzo-Índia','E54':'Defesa Nimzo-Índia',
        'E55':'Defesa Nimzo-Índia','E56':'Defesa Nimzo-Índia','E57':'Defesa Nimzo-Índia',
        'E58':'Defesa Nimzo-Índia','E59':'Defesa Nimzo-Índia',
        'E60':'Defesa Índia do Rei','E61':'Defesa Índia do Rei','E62':'Índia do Rei (Fiancheto)',
        'E63':'Índia do Rei (Fiancheto)','E64':'Índia do Rei (Fiancheto)',
        'E65':'Índia do Rei (Fiancheto)','E66':'Índia do Rei (Fiancheto)',
        'E67':'Índia do Rei (Fiancheto)','E68':'Índia do Rei (Fiancheto)',
        'E69':'Índia do Rei (Fiancheto)','E70':'Defesa Índia do Rei',
        'E71':'Índia do Rei (Averbakh)','E72':'Índia do Rei (Averbakh)',
        'E73':'Índia do Rei (Averbakh)','E74':'Índia do Rei (Averbakh)',
        'E75':'Índia do Rei (Averbakh)','E76':'Índia do Rei (Quatro Peões)',
        'E77':'Índia do Rei (Quatro Peões)','E78':'Índia do Rei (Quatro Peões)',
        'E79':'Índia do Rei (Quatro Peões)','E80':'Índia do Rei (Sämisch)',
        'E81':'Índia do Rei (Sämisch)','E82':'Índia do Rei (Sämisch)',
        'E83':'Índia do Rei (Sämisch)','E84':'Índia do Rei (Sämisch)',
        'E85':'Índia do Rei (Sämisch)','E86':'Índia do Rei (Sämisch)',
        'E87':'Índia do Rei (Sämisch)','E88':'Índia do Rei (Sämisch)',
        'E89':'Índia do Rei (Sämisch)','E90':'Defesa Índia do Rei',
        'E91':'Índia do Rei (Clássica)','E92':'Índia do Rei (Geller)',
        'E93':'Índia do Rei (Geller)','E94':'Índia do Rei (Clássica)',
        'E95':'Índia do Rei (Clássica)','E96':'Índia do Rei (Clássica)',
        'E97':'Índia do Rei (Mar del Plata)','E98':'Índia do Rei (Mar del Plata)',
        'E99':'Índia do Rei (Mar del Plata)',
    }
    def _eco_nome(code):
        if not code: return ''
        return _ECO_PT.get(code[:3], code)

    # ── Âncora interna para hiperlinks ────────────────────────────────────────
    class _Anchor(Flowable):
        def __init__(self, name):
            Flowable.__init__(self); self.name=name; self.width=0; self.height=0
        def draw(self):
            self.canv.bookmarkPage(self.name,fit='XYZ',left=0,top=PAGE_H,zoom=0)

    # ── Story: capa + índice ──────────────────────────────────────────────────
    story = []

    # Capa
    story.append(NextPageTemplate('twocol'))
    story.append(CoverPage(book_title, book_author, len(games_pgn), PAGE_W, PAGE_H))
    story.append(PageBreak())

    # Coleta cabeçalhos de todas as partidas (índice)
    _all_headers = []
    for pgn_txt in games_pgn:
        try:
            hi, *_ = parse_pgn_completo(pgn_txt)
        except Exception:
            hi = extract_headers(pgn_txt)
        _all_headers.append(hi)

    # Índice de Partidas (só com múltiplas partidas)
    if len(games_pgn) > 1:
        sIdx  = ParagraphStyle('idx_title', fontName=F_BOLD, fontSize=13,
                               leading=17, alignment=TA_CENTER, spaceBefore=0, spaceAfter=8)
        sIdxL = ParagraphStyle('idx_link', fontName=F_BODY, fontSize=8,
                               leading=10, textColor=colors.HexColor('#1A73E8'))
        story.append(Paragraph('Índice de Partidas', sIdx))
        story.append(Spacer(1, 6))
        # Usa Paragraph com link na coluna # para navegação
        tdata = [[Paragraph('<b>#</b>', ParagraphStyle('h',fontName=F_BOLD,fontSize=9,leading=11)),
                  Paragraph('<b>Brancas</b>', ParagraphStyle('h',fontName=F_BOLD,fontSize=9,leading=11)),
                  Paragraph('<b>Pretas</b>',  ParagraphStyle('h',fontName=F_BOLD,fontSize=9,leading=11)),
                  Paragraph('<b>Res</b>',     ParagraphStyle('h',fontName=F_BOLD,fontSize=9,leading=11)),
                  Paragraph('<b>ECO</b>',     ParagraphStyle('h',fontName=F_BOLD,fontSize=9,leading=11))]]
        for gn, hi in enumerate(_all_headers):
            anchor = 'game_{}'.format(gn+1)
            num_p  = Paragraph('<a href="#{}" color="#1A73E8"><b>{}</b></a>'.format(anchor, gn+1), sIdxL)
            wh_p   = Paragraph(_html.escape(hi.get('White','?')[:30]), sIdxL)
            bl_p   = Paragraph(_html.escape(hi.get('Black','?')[:30]), sIdxL)
            re_p   = Paragraph(_html.escape(hi.get('Result','*')), sIdxL)
            eco_p  = Paragraph(_html.escape(hi.get('ECO','')), sIdxL)
            tdata.append([num_p, wh_p, bl_p, re_p, eco_p])
        col_w = [18, 145, 145, 28, 32]
        t = Table(tdata, colWidths=[w * (COL_W / sum(col_w)) for w in col_w])
        t.setStyle(TableStyle([
            ('ROWBACKGROUNDS', (0,0), (-1,-1), [colors.HexColor('#F5F5F5'), colors.white]),
            ('LINEBELOW',  (0,0), (-1,0),  0.5, colors.HexColor('#AAAAAA')),
            ('VALIGN',    (0,0), (-1,-1), 'MIDDLE'),
            ('TOPPADDING', (0,0), (-1,-1), 2),
            ('BOTTOMPADDING', (0,0), (-1,-1), 2),
        ]))
        story.append(t)
        story.append(Spacer(1, 16))

        # Índice ECO
        eco_map = {}  # code → [game_numbers]
        for gn, hi in enumerate(_all_headers):
            eco = hi.get('ECO','').strip()
            if eco:
                eco_map.setdefault(eco, []).append(gn+1)
        if eco_map:
            story.append(HRFlowable(width='100%', thickness=0.5,
                                    color=colors.HexColor('#AAAAAA'), spaceAfter=8))
            story.append(Paragraph('Índice de Aberturas (ECO)', sIdx))
            story.append(Spacer(1, 6))
            sEco = ParagraphStyle('eco_row', fontName=F_BODY, fontSize=8,
                                  leading=11, textColor=colors.HexColor('#222222'))
            sEcoLnk = ParagraphStyle('eco_lnk', fontName=F_BODY, fontSize=8,
                                     leading=11, textColor=colors.HexColor('#1A73E8'))
            eco_tdata = [[
                Paragraph('<b>ECO</b>', ParagraphStyle('h',fontName=F_BOLD,fontSize=9,leading=11)),
                Paragraph('<b>Abertura</b>', ParagraphStyle('h',fontName=F_BOLD,fontSize=9,leading=11)),
                Paragraph('<b>Partidas</b>', ParagraphStyle('h',fontName=F_BOLD,fontSize=9,leading=11)),
            ]]
            for code in sorted(eco_map.keys()):
                nome = _eco_nome(code)
                links = '  '.join(
                    '<a href="#game_{}" color="#1A73E8">{}</a>'.format(g, g)
                    for g in eco_map[code])
                eco_tdata.append([
                    Paragraph(_html.escape(code), sEco),
                    Paragraph(_html.escape(nome), sEco),
                    Paragraph(links, sEcoLnk),
                ])
            col_eco = [28, 180, COL_W*2 - 28 - 180 - GAP*2]
            te = Table(eco_tdata, colWidths=col_eco)
            te.setStyle(TableStyle([
                ('ROWBACKGROUNDS', (0,0), (-1,-1), [colors.HexColor('#F5F5F5'), colors.white]),
                ('LINEBELOW',  (0,0), (-1,0),  0.5, colors.HexColor('#AAAAAA')),
                ('VALIGN',    (0,0), (-1,-1), 'MIDDLE'),
                ('TOPPADDING', (0,0), (-1,-1), 2),
                ('BOTTOMPADDING', (0,0), (-1,-1), 2),
            ]))
            story.append(te)
        story.append(PageBreak())

    # ── Story de partidas ──────────────────────────────────────────────────
    for game_num, pgn_text in enumerate(games_pgn):
        h, moves, result, intro, comments, variants, var_comments =             parse_pgn_completo(pgn_text)

        white   = h.get('White', '?')
        black   = h.get('Black', '?')
        event   = h.get('Event', '')
        date    = h.get('Date', '')
        result  = h.get('Result', result)
        opening = h.get('Opening','') or h.get('ECO','')
        annotator = h.get('Annotator','')

        # Calcula posições para diagramas
        try:
            positions = build_positions(moves)
        except Exception:
            positions = []

        # Posição inicial não-padrão
        fen_hdr = h.get('FEN', '').strip()
        is_custom_start = bool(fen_hdr and fen_hdr != INIT_FEN)

        # Auto-diagrama: só se não há [D] manual e partida tem ≥20 lances
        has_manual_diag = any('[D]' in c for c in comments.values())
        auto_diag_at = set()
        if not has_manual_diag and len(moves) >= 20:
            n_auto = len(moves) // 20
            for seg in range(n_auto):
                s0 = seg * 20
                s1 = min(s0 + 20, len(moves))
                best_i, best_l = s0 + 15, -1   # default: 3/4 do segmento
                for mi in range(s0, s1):
                    cl = len(comments.get(mi, ''))
                    if cl > best_l:
                        best_l = cl; best_i = mi
                best_i = max(best_i, s0 + 10)  # nunca antes do 11º lance do segmento
                auto_diag_at.add(best_i)

        # Âncora para hiperlinks do índice
        story.append(_Anchor('game_{}'.format(game_num+1)))

        # Separador entre partidas (exceto a primeira)
        if game_num > 0:
            story.append(HRFlowable(width='100%', thickness=0.5,
                                    color=colors.HexColor('#AAAAAA'),
                                    spaceBefore=10, spaceAfter=10))

        # Cabeçalho
        if event:    story.append(Paragraph(_html.escape(event), sEvent))
        if opening:  story.append(Paragraph(_html.escape(opening), sOpening))
        if annotator:story.append(Paragraph(_html.escape(f'[{annotator}]'), sOpening))
        story.append(Spacer(1, 4))
        story.append(Paragraph(_html.escape(white), sWhite))
        story.append(Paragraph(_html.escape(black), sBlack))
        story.append(HRFlowable(width='95%', thickness=1,
                                color=colors.black, spaceAfter=3))
        if date and date != '????.??.??':
            story.append(Paragraph(_html.escape(date), sDate))
        else:
            story.append(Spacer(1, 3))
        evp_vals, intro_clean = _extract_evp(intro)
        if evp_vals:
            evp_buf = _make_evp_image(evp_vals)
            if evp_buf:
                from reportlab.platypus import Image as _RLImg
                sChartCap = ParagraphStyle('chcap', fontName=F_ITAL, fontSize=8.5,
                    leading=11, alignment=TA_CENTER,
                    textColor=colors.HexColor('#555555'), spaceAfter=6)
                img = _RLImg(evp_buf, width=13*cm, height=4.5*cm)
                story.append(KeepTogether([Spacer(1,4), img, Spacer(1,2),
                    Paragraph('Gráfico de avaliação', sChartCap)]))
        if intro_clean:
            story.append(Paragraph(process_comment(intro_clean), sIntro))
        story.append(Spacer(1, 5))

        # Diagrama da posição inicial (quando a partida não começa da posição padrão)
        if is_custom_start:
            try:
                sb, _, _, _ = fen_to_board(fen_hdr)
                diag = make_diagram(sb)
                pad  = max(0, (COL_W - diag.width) / 2)
                story.append(KeepTogether([
                    Spacer(pad, 1), diag,
                    Spacer(1, 3),
                    Paragraph('Posição inicial', sCaption),
                    Spacer(1, 6),
                ]))
            except Exception:
                pass

        # ── Lances ─────────────────────────────────────────────────────────
        move_num  = 1
        move_toks = []

        def flush_moves():
            if move_toks:
                story.append(Paragraph(' '.join(move_toks), sMoves))
                move_toks.clear()

        for idx, san in enumerate(moves):
            is_white  = (idx % 2 == 0)
            cmt       = comments.get(idx, '')
            has_diag  = '[D]' in cmt or idx in auto_diag_at
            cmt_clean = process_comment(cmt)

            san_f = san_to_fig(san)
            move_toks.append('{}.{}'.format(move_num, san_f) if is_white else san_f)

            # Variantes (inclui var_comments) — sem () delimitadores, cores por nível
            _var_paragraphs = []
            if idx in variants:
                for vi, vsans in enumerate(variants[idx]):
                    if not vsans: continue
                    vp = []; vm = move_num; vw = is_white; vf = True
                    vc_intro = var_comments.get((idx, vi, -1), '')
                    if vc_intro:
                        vp.append(format_vcmt(vc_intro))
                    for mi, vs in enumerate(vsans):
                        vs_f = san_to_fig(vs)
                        if vw or vf:
                            vp.append('{}{} {}'.format(
                                vm, '.' if vw else '...', vs_f))
                            vf = False
                        else:
                            vp.append(vs_f)
                        vc = var_comments.get((idx, vi, mi), '')
                        if vc:
                            vp.append(format_vcmt(vc))
                        if not vw: vm += 1
                        vw = not vw
                    if vp:
                        _var_paragraphs.append(' '.join(vp))

            # Diagrama [D]
            if has_diag and idx + 1 < len(positions):
                flush_moves()
                board_now = positions[idx + 1]
                mn_str = '{}.{}'.format(move_num, san) if is_white                          else '{}...{}'.format(move_num, san)
                diag = make_diagram(board_now)
                pad  = max(0, (COL_W - diag.width) / 2)
                story.append(Spacer(1, 5))
                story.append(KeepTogether([
                    Spacer(pad, 1), diag,
                    Spacer(1, 3),
                    Paragraph('Diagrama após {}'.format(mn_str), sCaption),
                    Spacer(1, 6),
                ]))

            if cmt_clean:
                flush_moves()
                story.append(Paragraph(cmt_clean, sComment))
                if is_white: move_toks.append('{}...'.format(move_num))

            if _var_paragraphs:
                flush_moves()
                for vpar in _var_paragraphs:
                    story.append(Paragraph(vpar, sVariant))
                if is_white: move_toks.append('{}...'.format(move_num))

            if not is_white: move_num += 1

        flush_moves()
        story.append(Spacer(1, 6))
        story.append(Paragraph(_html.escape(result), sResult))

    # ── BaseDocTemplate — 2 colunas ────────────────────────────────────────
    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 7)
        canvas.setFillColor(colors.HexColor('#888888'))
        canvas.drawCentredString(PAGE_W/2, M_BOT*0.4, str(doc.page))
        canvas.restoreState()

    doc = BaseDocTemplate(
        path, pagesize=A4,
        leftMargin=M_SIDE, rightMargin=M_SIDE,
        topMargin=M_TOP,   bottomMargin=M_BOT,
        title=book_title or 'FZA Chess Database',
        author=book_author or 'FZA Chess Database')

    def make_cover_template(doc):
        f = Frame(0, 0, PAGE_W, PAGE_H, id='cover',
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        return PageTemplate(id='cover', frames=[f], onPage=lambda c,d: None)

    def make_page_template(doc):
        col_h = PAGE_H - M_TOP - M_BOT
        f_left  = Frame(M_SIDE,           M_BOT, COL_W, col_h,
                        id='left',  leftPadding=0, rightPadding=0,
                        topPadding=0, bottomPadding=0)
        f_right = Frame(M_SIDE+COL_W+GAP, M_BOT, COL_W, col_h,
                        id='right', leftPadding=0, rightPadding=0,
                        topPadding=0, bottomPadding=0)
        return PageTemplate(id='twocol', frames=[f_left, f_right], onPage=on_page)

    doc.addPageTemplates([make_cover_template(doc), make_page_template(doc)])
    doc.build(story)

def _remover_variantes(text):
    """Remove variantes (parênteses aninhados) do texto PGN."""
    result = []
    depth = 0
    for ch in text:
        if ch == '(':
            depth += 1
        elif ch == ')':
            if depth > 0:
                depth -= 1
        elif depth == 0:
            result.append(ch)
    return ''.join(result)


def _rebuild_subvar_txt(buf_tokens, mn_start, is_white_start):
    """Reconstrói texto legível de uma sub-variante para exibição.
    Usa os tokens de numeração (38., 38...) para manter números corretos."""
    parts     = []
    mn, is_w  = mn_start, is_white_start
    first     = True     # ainda não inseriu nenhum lance
    needs_num = True     # precisa mostrar número antes do próximo SAN
    depth     = 0
    sv_buf    = []

    for tipo, val in buf_tokens:
        if tipo == 'open':
            depth += 1
            sv_buf.append((tipo, val))
        elif tipo == 'close':
            depth -= 1
            if depth == 0 and sv_buf:
                sv_txt = _rebuild_subvar_txt(sv_buf, mn, is_w)
                if sv_txt: parts.append(f'({sv_txt})')
                sv_buf = []
            elif depth > 0:
                sv_buf.append((tipo, val))
        elif depth > 0:
            sv_buf.append((tipo, val))
        elif tipo == 'comment':
            parts.append('{' + val.strip() + '}')
        elif tipo == 'word':
            if RESULT_PAT.match(val) or val.startswith('$'):
                continue
            # Token de numeração: atualiza mn, is_w e sinaliza para mostrar número
            m = re.match(r'^(\d+)(\.+)$', val)
            if m:
                mn        = int(m.group(1))
                is_w      = len(m.group(2)) == 1
                needs_num = True   # próximo SAN deve exibir o número
                continue
            if SAN_RE.match(val):
                # Mostra número se: é o primeiro lance OU num token acabou de chegar
                if first or needs_num:
                    dots = '.' if is_w else '...'
                    parts.append(f'{mn}{dots}')
                    first     = False
                    needs_num = False
                parts.append(val)
                if not is_w: mn += 1
                is_w      = not is_w
                needs_num = False  # não mostra número automaticamente após cada lance
            else:
                parts.append(val)

    return ' '.join(parts)

def parse_pgn_completo(pgn_text):
    """
    Parse robusto de PGN anotado — comentários e variantes (com aninhamento).
    Retorna: (headers, moves, result, intro, move_comments, variants, var_comments)
      moves         : lista de SAN da linha principal
      intro         : comentário antes do 1º lance
      move_comments : {lance_idx: texto}
      variants      : {lance_idx: [[san,...], ...]}
      var_comments  : {(lance_idx, vi, mi): texto}  — comentários DENTRO de variantes
    """
    headers = {}
    body_lines = []
    in_body = False
    for line in pgn_text.strip().splitlines():
        s = line.strip()
        if not in_body and s.startswith('['):
            hmatches = list(re.finditer(r'\[(\w+)\s+"([^"]*)"\]', s))
            if hmatches:
                for hm in hmatches:
                    headers[hm.group(1)] = hm.group(2)
                remainder = s[hmatches[-1].end():].strip()
                if remainder:
                    in_body = True
                    body_lines.append(remainder)
            else:
                in_body = True
                body_lines.append(s)
        else:
            in_body = True
            body_lines.append(s)
    # Preserva quebras de linha para que o exportador consiga reconstruir
    # parágrafos dentro dos comentários.
    body = '\n'.join(body_lines)
    body = re.sub(r'\b0-0-0\b', 'O-O-O', body)
    body = re.sub(r'\b0-0\b',   'O-O',   body)
    # Normaliza "1.e4" → "1. e4" e "Qa59.e5" → "Qa5 9. e5"
    body = re.sub(r'(\d+\.+)([A-Za-zO])', r'\1 \2', body)
    body = re.sub(r'([a-h][1-8])(?=\d+\.)', r'\1 ', body)
    body = re.sub(r'([^\s(\d])(\d+\.)', r'\1 \2', body)
    # Separa lances concatenados: "e4Qa5" → "e4 Qa5", "Bxf7+Kxf7" → "Bxf7+ Kxf7"
    body = re.sub(r'([1-8])([KQRBN])',     r'\1 \2', body)
    body = re.sub(r'([+#!?]+)([A-Za-zO])', r'\1 \2', body)

    def _tok(text):
        i = 0
        while i < len(text):
            c = text[i]
            if c in ' \t\n\r': i += 1
            elif c == '{':
                j = text.find('}', i)
                if j < 0: j = len(text)-1
                yield ('comment', text[i+1:j]); i = j+1
            elif c == '(':  yield ('open',  None); i += 1
            elif c == ')':  yield ('close', None); i += 1
            else:
                j = i
                while j < len(text) and text[j] not in ' \t\n\r(){}': j += 1
                yield ('word', text[i:j]); i = j


    def _proc_variante(tok_iter, parent_idx, vi, vcomms_out):
        """Processa tokens de UMA variante, retorna SANs e coleta comentários."""
        moves    = []
        buf_comm = []
        # Move number inicial da variante
        mn_var   = parent_idx // 2 + 1
        is_w_var = (parent_idx % 2 == 0)

        def _flush(mi):
            txt = ' '.join(buf_comm).strip()
            if txt:
                key = (parent_idx, vi, mi)
                existing = vcomms_out.get(key, '')
                vcomms_out[key] = (existing + ' ' + txt).strip() if existing else txt
            buf_comm.clear()

        def _advance(is_w, mn):
            """Avança o contador de lance após um SAN."""
            if not is_w:
                mn += 1
            return not is_w, mn

        # Rastreia posição dentro da variante para sub-variantes
        cur_w, cur_mn = is_w_var, mn_var

        for tipo, val in tok_iter:
            if tipo == 'word':
                if NUM_PAT.match(val) or RESULT_PAT.match(val):
                    continue
                if val.startswith('$'):
                    buf_comm.append(val)
                    continue
                if SAN_RE.match(val):
                    _flush(len(moves)-1)
                    moves.append(val)
                    cur_w, cur_mn = _advance(cur_w, cur_mn)
                else:
                    buf_comm.append(val)
            elif tipo == 'comment':
                buf_comm.append(val.strip())
            elif tipo == 'open':
                # Sub-variante — coleta tokens e reconstrói como texto
                _flush(len(moves)-1)
                sv_buf = []
                d = 1
                for t2, v2 in tok_iter:
                    if t2 == 'open':  d += 1; sv_buf.append((t2, v2))
                    elif t2 == 'close':
                        d -= 1
                        if d == 0: break
                        sv_buf.append((t2, v2))
                    else: sv_buf.append((t2, v2))
                sv_txt = _rebuild_subvar_txt(sv_buf, cur_mn, cur_w)
                if sv_txt:
                    mi_now = len(moves)-1
                    key = (parent_idx, vi, mi_now)
                    existing = vcomms_out.get(key, '')
                    subvar_str = f'({sv_txt})'
                    vcomms_out[key] = (existing + ' ' + subvar_str).strip() \
                                      if existing else subvar_str
            elif tipo == 'close':
                _flush(len(moves)-1)
                break

        # Flush final
        _flush(len(moves)-1)
        return moves

    def _proc_principal(tok_iter, vcomms_out):
        moves    = []
        comms    = {}
        intro    = []
        vars_d   = {}
        buf_comm = []

        def _flush():
            txt = ' '.join(buf_comm).strip()
            if txt:
                k = len(moves)-1
                if k < 0: intro.append(txt)
                else: comms[k] = (comms.get(k,'') + ' ' + txt).strip()
            buf_comm.clear()

        for tipo, val in tok_iter:
            if tipo == 'word':
                if NUM_PAT.match(val) or RESULT_PAT.match(val):
                    continue
                if val.startswith('$'):
                    buf_comm.append(val)
                    continue
                if SAN_RE.match(val):
                    _flush()
                    moves.append(val)
                else:
                    buf_comm.append(val)
            elif tipo == 'comment':
                buf_comm.append(val.strip())
            elif tipo == 'open':
                _flush()
                buf, d2 = [], 1
                for t2, v2 in tok_iter:
                    if t2 == 'open':  d2 += 1; buf.append((t2, v2))
                    elif t2 == 'close':
                        d2 -= 1
                        if d2 == 0: break
                        buf.append((t2, v2))
                    else: buf.append((t2, v2))
                pidx = max(len(moves)-1, 0)
                vi   = len(vars_d.get(pidx, []))
                vm   = _proc_variante(iter(buf), pidx, vi, vcomms_out)
                if vm:
                    vars_d.setdefault(pidx, []).append(vm)
            elif tipo == 'close':
                break

        _flush()
        return moves, intro, comms, vars_d

    var_comments = {}
    tokens = list(_tok(body))
    moves, intro_parts, move_comments, variants = \
        _proc_principal(iter(tokens), var_comments)

    return (headers, moves, headers.get('Result', '*'),
            ' '.join(intro_parts).strip(), move_comments, variants, var_comments)




INIT_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

def _parse_subvar_str(txt):
    """
    Parseia string de sub-variante '({comentário} 38... Kg8 39. Kf4)'
    em lista de tokens: [('comment', txt), ('num', '38...'), ('san', 'Kg8'), ...]
    """
    s = txt.strip()
    # 07/11/2026: só tira os parênteses de fora se forem um par; em '(A) (B)' isso deixava um ')' solto
    d = 0
    for k, ch in enumerate(s):
        d += (ch == '(') - (ch == ')')
        if d == 0: break
    if s.startswith('(') and s.endswith(')') and k == len(s)-1:
        s = s[1:-1].strip()
    tokens = []
    i = 0
    while i < len(s):
        c = s[i]
        if c in ' \t\n': i += 1
        elif c == '{':
            j = s.find('}', i)
            if j < 0: j = len(s)-1
            tokens.append(('comment', s[i+1:j]))
            i = j+1
        elif c == '(':
            d, j = 1, i+1
            while j < len(s) and d > 0:
                if s[j] == '(': d += 1
                elif s[j] == ')': d -= 1
                j += 1
            tokens.append(('subvar', s[i:j]))
            i = j
        else:
            j = i
            while j < len(s) and s[j] not in ' \t\n(){}': j += 1
            if j == i: i += 1; continue      # ')' ou '}' solto: antes travava aqui (laço infinito)
            word = s[i:j]
            if NUM_PAT.match(word):
                tokens.append(('num', word))
            elif SAN_RE.match(word):
                tokens.append(('san', word))
            elif word:
                tokens.append(('text', word))
            i = j
    return tokens



try:
    import tkinter as tk
    from tkinter import messagebox, filedialog
except ImportError:
    # tkinter nao disponivel — app Qt nao usa esta parte
    class _Stub:
        Canvas = Frame = Toplevel = Tk = Text = Label = Button = object
        Entry = Scrollbar = Menu = Spinbox = Scale = object
        StringVar = IntVar = BooleanVar = object
        END = WORD = FLAT = HORIZONTAL = VERTICAL = ''
        BOTH = LEFT = RIGHT = TOP = BOTTOM = X = Y = ''
        N = S = E = W = NW = NE = SE = SW = ''
        LAST = FIRST = NONE = NORMAL = DISABLED = ''
        SUNKEN = RAISED = BROWSE = EXTENDED = ''
        INSERT = SEL = ''
    tk = _Stub()
    messagebox = None; filedialog = None
import os

# ── Tema do BoardViewer ───────────────────────────────────────────────────────
BG          = "#FFFFFF"
BG_DARK     = "#F1F3F4"
TITLE_BAR   = "#FFFFFF"
TEXT        = "#202124"
TEXT_DIM    = "#5F6368"
ACCENT_BLUE = "#1A73E8"
BORDER      = "#DADCE0"
TEXT_BOX_BG = "#FFFFFF"
BTN_ACTIVE  = "#E8F0FE"
BTN_FACE    = "#F8F9FA"
FONT_H      = ('Tahoma', 9, 'bold')

# ── Cores do tabuleiro ────────────────────────────────────────────────────────
SQ_LIGHT  = "#F0D9B5"
SQ_DARK   = "#B58863"
SQ_HI     = "#CDD26A"
SQ_SELECT = "#F6F669"
SQ_LEGAL  = "#B4C8A0"

# ── Símbolos Unicode das peças ────────────────────────────────────────────────
PIECE_SYMS = {
    'K': '♔', 'Q': '♕', 'R': '♖',
    'B': '♗', 'N': '♘', 'P': '♙',
    'k': '♚', 'q': '♛', 'r': '♜',
    'b': '♝', 'n': '♞', 'p': '♟',
}

class BoardWidget(tk.Canvas):
    SQ = 52

    def __init__(self, parent, on_move=None, sq=None, **kw):
        self.SQ = sq if sq is not None else self.__class__.SQ
        size = self.SQ * 8
        super().__init__(parent, width=size, height=size,
                         bg="#888", highlightthickness=0, **kw)
        self._board      = {}
        self._last_from  = None
        self._last_to    = None
        self._selected   = None
        self._legal_dsts = set()
        self._on_move    = on_move
        self._side       = 'w'
        self._interactive = False
        self._flipped    = False

        self.bind('<Button-1>', self._on_click)
        self._render()

    def set_position(self, board, last_from=None, last_to=None, side='w', interactive=False):
        self._board       = board
        self._last_from   = last_from
        self._last_to     = last_to
        self._selected    = None
        self._legal_dsts  = set()
        self._side        = side
        self._interactive = interactive
        self._render()

    def _vis(self, col, row):
        if self._flipped:
            return ((7 - col) * self.SQ, (7 - row) * self.SQ)
        return (col * self.SQ, row * self.SQ)

    def toggle_flip(self):
        self._flipped = not self._flipped
        self._render()

    def _sq_from_event(self, event):
        col = event.x // self.SQ
        row = event.y // self.SQ
        if 0 <= col < 8 and 0 <= row < 8:
            if self._flipped:
                return (7 - col, 7 - row)
            return (col, row)
        return None

    def _on_click(self, event):
        if not self._interactive:
            return
        sq = self._sq_from_event(event)
        if sq is None:
            return
        col, row = sq

        if self._selected is None:
            piece = self._board.get(sq)
            if piece and (piece.isupper() == (self._side == 'w')):
                self._selected   = sq
                self._legal_dsts = self._compute_legal(sq, piece)
                self._render()
        else:
            if sq == self._selected:
                self._selected   = None
                self._legal_dsts = set()
                self._render()
            elif sq in self._legal_dsts or self._board.get(sq) is None or \
                    (self._board.get(sq) and
                     self._board.get(sq).isupper() != (self._side == 'w')):
                piece = self._board.get(sq)
                if piece and (piece.isupper() == (self._side == 'w')):
                    self._selected   = sq
                    self._legal_dsts = self._compute_legal(sq, piece)
                    self._render()
                else:
                    frm = self._selected
                    self._selected   = None
                    self._legal_dsts = set()
                    if self._on_move:
                        self._on_move(frm, sq)
            else:
                self._selected   = None
                self._legal_dsts = set()
                self._render()

    def _compute_legal(self, sq, piece):
        dsts = set()
        for c in range(8):
            for r in range(8):
                if _can_reach(self._board, piece, sq[0], sq[1], c, r, '-', 'KQkq'):
                    dsts.add((c, r))
        return dsts

    def _render(self):
        self.delete('all')
        SQ = self.SQ
        for r in range(8):
            for c in range(8):
                x, y = self._vis(c, r)
                sq = (c, r)
                if sq == self._selected:
                    color = SQ_SELECT
                elif sq in self._legal_dsts:
                    color = SQ_LEGAL
                elif sq in (self._last_from, self._last_to):
                    color = SQ_HI
                elif (r+c) % 2 == 0:
                    color = SQ_LIGHT
                else:
                    color = SQ_DARK
                self.create_rectangle(x, y, x+SQ, y+SQ, fill=color, outline='')
                cc = SQ_DARK if (r+c)%2==0 else SQ_LIGHT
                if (not self._flipped and c == 0) or (self._flipped and c == 7):
                    rank_lbl = str(r+1) if self._flipped else str(8-r)
                    self.create_text(x+3, y+3, text=rank_lbl,
                                     anchor='nw', font=('Tahoma',7,'bold'), fill=cc)
                if (not self._flipped and r == 7) or (self._flipped and r == 0):
                    file_lbl = chr(ord('h')-c) if self._flipped else chr(ord('a')+c)
                    self.create_text(x+SQ-3, y+SQ-3,
                                     text=file_lbl,
                                     anchor='se', font=('Tahoma',7,'bold'), fill=cc)
                if sq in self._legal_dsts and sq not in self._board:
                    cx2, cy2 = x + SQ//2, y + SQ//2
                    r2 = SQ // 6
                    self.create_oval(cx2-r2, cy2-r2, cx2+r2, cy2+r2,
                                     fill='#3a8a3a', outline='')
        # Draw last-move arrow
        if self._last_from and self._last_to:
            fx, fy = self._vis(*self._last_from)
            tx, ty = self._vis(*self._last_to)
            fx += SQ // 2; fy += SQ // 2
            tx += SQ // 2; ty += SQ // 2
            aw = max(3, SQ // 14)
            self.create_line(fx, fy, tx, ty,
                             fill='#F5A623', width=aw,
                             arrow=tk.LAST,
                             arrowshape=(SQ//4, SQ//3, SQ//8))
        fsize = int(SQ * 0.62)
        dirs  = ((-1,-1),(-1,0),(-1,1),(0,-1),(0,1),(1,-1),(1,0),(1,1))
        for (col, row), piece in self._board.items():
            x, y = self._vis(col, row)
            cx = x + SQ // 2
            cy = y + SQ // 2
            is_white   = piece.isupper()
            symbol     = PIECE_SYMS.get(piece.lower(), piece)
            out_color  = "#111111" if is_white else "#DDDDDD"
            fill_color = "#FFFFFF" if is_white else "#111111"
            pf   = int(fsize * 0.88) if piece.lower() == 'b' else fsize
            font = ('Segoe UI Symbol', pf)
            for dx, dy in dirs:
                self.create_text(cx+dx*2, cy+dy*2, text=symbol,
                                 font=font, fill=out_color, anchor='center')
            for dx, dy in dirs:
                self.create_text(cx+dx, cy+dy, text=symbol,
                                 font=font, fill=out_color, anchor='center')
            self.create_text(cx, cy, text=symbol,
                             font=font, fill=fill_color, anchor='center')


class _AnalysisList(list):
    """Lista de lances SAN gerada pela análise do SF — permite limpeza seletiva."""
    _from_analysis = True


class BoardViewer(tk.Toplevel):

    TAG_NUM     = 'num'
    TAG_WHITE   = 'white'
    TAG_BLACK   = 'black'
    TAG_COMMENT = 'comment'
    TAG_SEL     = 'selected'

    def __init__(self, parent, moves, headers):
        super().__init__(parent)
        self.title("Visualizador de Tabuleiro")
        self.configure(bg=BG)
        self.resizable(True, True)

        self._app       = parent
        self._headers   = headers
        self._moves     = moves
        self._positions = build_positions(moves)
        self._idx       = 0
        self._intro     = ''
        self._comments  = {}
        self._variants  = {}

        self._var_active    = False
        self._var_moves     = []
        self._var_positions = []
        self._var_idx       = 0
        self._var_origin    = 0

        self._tag_to_idx      = {}
        self._tag_to_var      = {}
        self._edit_mode       = True
        self._editing_var_cmt = None  # (idx, vi, mi) quando editando comentário de variante
        self._last_var_key    = None  # (idx, vi) da última variante clicada
        self._var_vi          = 0     # índice da variante ativa (para corte/exclusão)

        # Stockfish state
        self._sf_running  = False
        self._sf_proc     = None
        # Análise de jogo completo
        self._analysis_running = False
        self._analysis_proc    = None
        self._analysis_scores  = {}   # idx -> (mover_cp, white_cp)
        self._analysis_errors  = {}   # idx -> {'error_cp', 'sym', 'tag'}
        self._sf_multipv  = {}
        self._sf_visible  = True    # painel SF sempre aberto
        self._sf_panel_visible = True

        self._build_ui(headers)
        self._update()

        self.bind('<Left>',  lambda e: self._go(self._idx - 1))
        self.bind('<Right>', lambda e: self._go(self._idx + 1))
        self.bind('<Home>',  lambda e: self._go(0))
        self.bind('<End>',   lambda e: self._go(len(self._moves)))
        self.focus_set()

    # ── construção da UI ──────────────────────────────────────────────────────

    def _build_ui(self, headers):
        white  = headers.get('White',  '?')
        black  = headers.get('Black',  '?')
        event  = headers.get('Event',  '')
        date   = headers.get('Date',   '')
        result = headers.get('Result', '*')

        # ── Barra de título ──
        tb = tk.Frame(self, bg=TITLE_BAR, height=26)
        tb.pack(fill='x'); tb.pack_propagate(False)
        tk.Label(tb, text="  {} x {}  ({})".format(white, black, result),
                 font=('Tahoma',9,'bold'), bg=TITLE_BAR, fg=TEXT
                 ).pack(side='left', pady=3)

        tk.Frame(self, bg=BORDER, height=1).pack(fill='x')

        info_f = tk.Frame(self, bg=BG_DARK, pady=2)
        info_f.pack(fill='x', padx=6, pady=(3,0))
        info_txt = "{}   {}".format(event, date).strip()
        tk.Label(info_f, text=info_txt, font=('Tahoma',8),
                 bg=BG_DARK, fg=TEXT_DIM).pack(side='left', padx=6)

        # ── Corpo principal ──
        body = tk.Frame(self, bg=BG)
        body.pack(fill='both', expand=True, padx=6, pady=(2,4))

        # ════════════════════════════════════════════════════════════
        # BARRA DE FERRAMENTAS — largura total, acima de tudo
        # ════════════════════════════════════════════════════════════
        toolbar = tk.Frame(body, bg=BG_DARK, bd=1, relief='groove')
        toolbar.pack(fill='x', pady=(0,4))

        _tb = dict(font=('Tahoma',8,'bold'), relief='raised', bd=1,
                   cursor='hand2', padx=4, pady=2)

        # Comentário
        tk.Label(toolbar, text=" Coment.:", font=('Tahoma',8),
                 bg=BG_DARK, fg=TEXT_DIM).pack(side='left', padx=(4,1), pady=3)
        tk.Button(toolbar, text="^ Antes", command=self._insert_before,
                  bg=BTN_FACE, fg=ACCENT_BLUE, activebackground=BTN_ACTIVE,
                  **_tb).pack(side='left', padx=2, pady=3)
        tk.Button(toolbar, text="v Após", command=self._insert_after,
                  bg=BTN_FACE, fg=ACCENT_BLUE, activebackground=BTN_ACTIVE,
                  **_tb).pack(side='left', padx=2, pady=3)
        tk.Button(toolbar, text="NAG ♟", command=self._open_nag_picker,
                  bg=BTN_FACE, fg='#92400E', activebackground='#FDE68A',
                  **_tb).pack(side='left', padx=2, pady=3)
        tk.Button(toolbar, text="✕ Apagar", command=self._delete_comment,
                  bg=BTN_FACE, fg='#B91C1C', activebackground='#FECACA',
                  **_tb).pack(side='left', padx=2, pady=3)

        tk.Frame(toolbar, bg=BORDER, width=1).pack(side='left', fill='y', padx=6, pady=4)

        # PGN
        tk.Label(toolbar, text="PGN:", font=('Tahoma',8),
                 bg=BG_DARK, fg=TEXT_DIM).pack(side='left', padx=(0,1), pady=3)
        tk.Button(toolbar, text="💾 Salvar", command=self._save_comment_to_pgn,
                  bg=BTN_FACE, fg=ACCENT_BLUE, activebackground=BTN_ACTIVE,
                  **_tb).pack(side='left', padx=2, pady=3)
        tk.Button(toolbar, text="📋 Copiar", command=self._copy_edited_pgn,
                  bg=BTN_FACE, fg=ACCENT_BLUE, activebackground=BTN_ACTIVE,
                  **_tb).pack(side='left', padx=2, pady=3)

        tk.Frame(toolbar, bg=BORDER, width=1).pack(side='left', fill='y', padx=6, pady=4)

        # Diagrama / PDF
        tk.Button(toolbar, text="📷 Diagrama", command=self._insert_diagram,
                  bg=BTN_FACE, fg='#7C3AED', activebackground='#EDE9FE',
                  **_tb).pack(side='left', padx=2, pady=3)
        tk.Button(toolbar, text="📄 PDF", command=self._export_pdf,
                  bg=BTN_FACE, fg='#92400E', activebackground='#FDE68A',
                  **_tb).pack(side='left', padx=2, pady=3)

        tk.Frame(toolbar, bg=BORDER, width=1).pack(side='left', fill='y', padx=6, pady=4)
        tk.Button(toolbar, text="✂ Apagar remanescentes", command=self._apagar_remanescentes,
                  bg='#FEF3C7', fg='#92400E', activebackground='#FDE68A',
                  **_tb).pack(side='left', padx=2, pady=3)

        tk.Frame(toolbar, bg=BORDER, width=1).pack(side='left', fill='y', padx=6, pady=4)
        tk.Button(toolbar, text="📋 FEN", command=self._copy_fen,
                  bg=BTN_FACE, fg='#0F5132', activebackground='#D1E7DD',
                  **_tb).pack(side='left', padx=2, pady=3)

        # Status (lado direito)
        self._edit_status_msg = tk.Label(toolbar, text='', font=('Tahoma',8),
                                         bg=BG_DARK, fg=TEXT_DIM, anchor='e')
        self._edit_status_msg.pack(side='right', padx=8, pady=3)

        # ════════════════════════════════════════════════════════════
        # ÁREA PRINCIPAL — tabuleiro (esq) | lances+comentário (dir)
        # ════════════════════════════════════════════════════════════
        main = tk.Frame(body, bg=BG)
        main.pack(fill='both', expand=True)

        # ── COLUNA ESQUERDA: tabuleiro + navegação ──
        left = tk.Frame(main, bg=BG)
        left.pack(side='left', fill='y', padx=(0,6))

        # Tabuleiro
        bf = tk.Frame(left, bg=BORDER, bd=2, relief='sunken')
        bf.pack()
        self._board_w = BoardWidget(bf, on_move=self._on_board_move)
        self._board_w.pack()

        # Label do lance atual
        self._move_lbl = tk.Label(left, text='', font=('Tahoma',9,'bold'),
                                  bg=BG, fg=ACCENT_BLUE, anchor='w')
        self._move_lbl.pack(fill='x', pady=(3,0))

        # Controles de navegação
        ctrl = tk.Frame(left, bg=BG_DARK, bd=1, relief='sunken')
        ctrl.pack(fill='x', pady=(3,0))

        dvd_font = ('Courier New', 12, 'bold')
        self._tip_lbl = tk.Label(ctrl, text='← → Home End',
                                 font=('Tahoma',7), bg=BG_DARK, fg=TEXT_DIM)
        for lbl, cmd, tip in [
            ("|<", self._first, "Início"),
            ("<<", self._prev,  "Lance anterior  [←]"),
            (">>", self._next,  "Próximo lance  [→]"),
            (">|", self._last,  "Final"),
        ]:
            b = tk.Button(ctrl, text=lbl, font=dvd_font,
                          bg=BG_DARK, fg=ACCENT_BLUE,
                          activebackground=BTN_ACTIVE, activeforeground=ACCENT_BLUE,
                          relief='raised', bd=3, width=3, pady=2,
                          cursor='hand2', command=cmd)
            b.pack(side='left', padx=3, pady=3)
            b.bind('<Enter>', lambda e, t=tip: self._tip_lbl.config(text=t))
            b.bind('<Leave>', lambda e: self._tip_lbl.config(text='← → Home End'))

        tk.Frame(ctrl, bg=BORDER, width=1).pack(side='left', fill='y', padx=4, pady=3)
        flip_btn = tk.Button(ctrl, text="⇅", font=('Tahoma', 10, 'bold'),
                             bg=BG_DARK, fg=TEXT_DIM, activebackground=BTN_ACTIVE,
                             relief='flat', bd=1, padx=6, cursor='hand2',
                             command=self._flip_board)
        flip_btn.pack(side='left', padx=3, pady=3)
        flip_btn.bind('<Enter>', lambda e: self._tip_lbl.config(text='Inverter tabuleiro'))
        flip_btn.bind('<Leave>', lambda e: self._tip_lbl.config(text='← → Home End'))

        self._pos_lbl = tk.Label(ctrl, text='', font=('Tahoma',8,'bold'),
                                 bg=BG_DARK, fg=ACCENT_BLUE)
        self._pos_lbl.pack(side='right', padx=6)
        self._tip_lbl.pack(side='right', padx=3)

        # Botão voltar variante (oculto)
        self._exit_var_btn = tk.Button(
            left, text="<< Voltar à linha principal",
            font=('Tahoma', 8, 'bold'), bg='#DDA0DD', fg='#4B004B',
            activebackground='#CC80CC', relief='raised', bd=2, cursor='hand2',
            command=self._exit_variant)
        self._exit_var_btn_visible = False

        # Separador vertical
        tk.Frame(main, bg=BORDER, width=2).pack(side='left', fill='y')

        # ── COLUNA DIREITA: lances + comentário + SF ──
        right = tk.Frame(main, bg=BG)
        right.pack(side='left', fill='both', expand=True, padx=(6,0))

        # PanedWindow vertical
        self._right_pane = tk.PanedWindow(right, orient='vertical',
                                          bg=BG, sashwidth=5, sashrelief='groove')
        self._right_pane.pack(fill='both', expand=True)

        # ── Seção 1: Lances ──
        lances_frame = tk.Frame(self._right_pane, bg=BG)

        lh = tk.Frame(lances_frame, bg=BG_DARK, bd=1, relief='raised')
        lh.pack(fill='x')
        tk.Label(lh, text="Lances", font=FONT_H,
                 bg=BG_DARK, fg=ACCENT_BLUE).pack(side='left', padx=8, pady=2)
        tk.Label(lh, text="(clique para navegar)", font=('Tahoma',8),
                 bg=BG_DARK, fg=TEXT_DIM).pack(side='left')
        eco_txt = headers.get('Opening', '') or headers.get('ECO', '')
        self._eco_lbl = tk.Label(lh, text=eco_txt, font=('Tahoma',8,'italic'),
                                 bg=BG_DARK, fg=TEXT_DIM)
        self._eco_lbl.pack(side='right', padx=8, pady=2)

        lf = tk.Frame(lances_frame, bg=BORDER, bd=1, relief='sunken')
        lf.pack(fill='both', expand=True, pady=(2,0))

        self._moves_txt = tk.Text(
            lf, font=('Tahoma', 10), bg=TEXT_BOX_BG, fg=TEXT,
            relief='flat', bd=0, wrap='word', cursor='arrow', state='disabled',
            selectbackground=BTN_ACTIVE)
        sb = tk.Scrollbar(lf, command=self._moves_txt.yview)
        self._moves_txt.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self._moves_txt.pack(side='left', fill='both', expand=True, padx=2, pady=2)
        self._moves_txt.bind('<Button-1>', self._on_moves_txt_click)

        self._moves_txt.tag_configure(self.TAG_NUM,
            font=('Tahoma',8), foreground='#5F6368')
        self._moves_txt.tag_configure(self.TAG_WHITE,
            font=('Tahoma',10,'bold'), foreground='#000000', spacing1=1)
        self._moves_txt.tag_configure(self.TAG_BLACK,
            font=('Tahoma',10,'bold'), foreground='#000000', spacing1=1)
        self._moves_txt.tag_configure(self.TAG_COMMENT,
            font=('Tahoma',9,'italic'), foreground='#5F6368',
            lmargin1=10, lmargin2=10, spacing1=1, spacing3=3)
        self._moves_txt.tag_configure(self.TAG_SEL,
            background='#CDD26A', foreground='#000000')

        self._right_pane.add(lances_frame, minsize=100)

        # ── Seção 2: Comentário ──
        comment_frame = tk.Frame(self._right_pane, bg=BG)

        ch = tk.Frame(comment_frame, bg=BG_DARK, bd=1, relief='groove')
        ch.pack(fill='x')
        tk.Label(ch, text="Editar comentário", font=FONT_H,
                 bg=BG_DARK, fg=TEXT).pack(side='left', padx=8, pady=2)
        self._cmt_lbl = tk.Label(ch, text='', font=('Tahoma',8),
                                 bg=BG_DARK, fg=ACCENT_BLUE)
        self._cmt_lbl.pack(side='left', padx=4, pady=2)
        _cbtn = dict(font=('Tahoma',8,'bold'), relief='flat', cursor='hand2',
                     bd=0, padx=6, pady=2)
        tk.Button(ch, text="✕ Var", bg='#FEE2E2', fg='#B91C1C',
                  activebackground='#FECACA',
                  command=self._apagar_variante_selecionada,
                  **_cbtn).pack(side='right', padx=2, pady=2)
        tk.Button(ch, text="✕ Tudo", bg='#B91C1C', fg='#FFFFFF',
                  activebackground='#991B1B',
                  command=self._apagar_todos_comentarios,
                  **_cbtn).pack(side='right', padx=2, pady=2)

        cf = tk.Frame(comment_frame, bg=BORDER, bd=1, relief='sunken')
        cf.pack(fill='both', expand=True, pady=(2,0))
        self._comment_box = tk.Text(
            cf, font=('Tahoma',9), bg=TEXT_BOX_BG, fg=TEXT,
            insertbackground=ACCENT_BLUE, relief='flat', bd=0, wrap='word')
        self._comment_box.pack(fill='both', expand=True, padx=2, pady=2)
        self._comment_box.bind('<FocusOut>', lambda e: self._presave_comment())

        self._right_pane.add(comment_frame, minsize=60)

        # ── Seção 3: Stockfish (sempre visível, mas inativo até iniciar) ──
        self._sf_frame = tk.Frame(self._right_pane, bg=BG_DARK)
        self._sf_visible = True
        self._build_sf_panel(self._sf_frame)
        self._right_pane.add(self._sf_frame, minsize=80)

        # Proporções alinhadas às fileiras do tabuleiro (SQ=52px):
        # lances → fileira 4 (4×SQ=208px), comentários → fileira 4 a 1 (3×SQ=156px), SF → restante
        def _set_proportions(lf=lances_frame, cf=comment_frame, sf=self._sf_frame):
            self.update_idletasks()
            sq = BoardWidget.SQ
            self._right_pane.paneconfigure(lf, height=4 * sq)
            self._right_pane.paneconfigure(cf, height=3 * sq)
        self.after(150, _set_proportions)

    def _build_sf_panel(self, parent):
        """Constrói o painel do Stockfish dentro do frame passado."""
        # Cabeçalho
        hdr = tk.Frame(parent, bg=BG_DARK, bd=1, relief='groove')
        hdr.pack(fill='x')

        tk.Label(hdr, text="♟ Stockfish", font=('Tahoma',9,'bold'),
                 bg=BG_DARK, fg=TEXT).pack(side='left', padx=8, pady=3)

        self._sf_status_lbl = tk.Label(hdr, text='Pronto',
                                       font=('Tahoma',8), bg=BG_DARK, fg=TEXT_DIM)
        self._sf_status_lbl.pack(side='right', padx=8)

        self._sf_depth_lbl = tk.Label(hdr, text='', font=('Tahoma',8,'bold'),
                                      bg=BG_DARK, fg=ACCENT_BLUE)
        self._sf_depth_lbl.pack(side='right', padx=4)

        self._sf_turn_lbl = tk.Label(hdr, text='', font=('Tahoma',8),
                                     bg=BG_DARK, fg=TEXT_DIM)
        self._sf_turn_lbl.pack(side='right', padx=8)

        # Controles: profundidade (análise ao vivo) + tempo/lance (análise de jogo) + parar
        ctrl = tk.Frame(parent, bg=BG_DARK, bd=0)
        ctrl.pack(fill='x', padx=4, pady=2)

        tk.Label(ctrl, text="Prof:", font=('Tahoma',8),
                 bg=BG_DARK, fg=TEXT_DIM).pack(side='left', padx=(4,2))
        self._sf_depth_var = tk.IntVar(value=20)
        tk.Scale(ctrl, from_=5, to=50, orient='horizontal',
                 variable=self._sf_depth_var,
                 length=90, bg=BG_DARK, fg=TEXT,
                 troughcolor=BORDER, highlightthickness=0,
                 font=('Tahoma',7)
                 ).pack(side='left')

        tk.Frame(ctrl, bg=BORDER, width=1).pack(side='left', fill='y', padx=4, pady=3)
        tk.Label(ctrl, text="seg/lance:", font=('Tahoma',8),
                 bg=BG_DARK, fg=TEXT_DIM).pack(side='left', padx=(0,2))
        self._sf_game_ms_var = tk.IntVar(value=3)
        tk.Scale(ctrl, from_=1, to=30, orient='horizontal',
                 variable=self._sf_game_ms_var,
                 length=80, bg=BG_DARK, fg=TEXT,
                 troughcolor=BORDER, highlightthickness=0,
                 font=('Tahoma',7)
                 ).pack(side='left')

        # Campo executável (compacto, com botão ...)
        tk.Label(ctrl, text="SF:", font=('Tahoma',8),
                 bg=BG_DARK, fg=TEXT_DIM).pack(side='left', padx=(8,2))
        self._sf_path_var = tk.StringVar()
        sf_path = self._sf_load_saved_path() or self._find_stockfish_path()
        self._sf_path_var.set(sf_path or '')
        path_entry = tk.Entry(ctrl, textvariable=self._sf_path_var,
                              font=('Tahoma',7), bg=TEXT_BOX_BG, fg=TEXT,
                              relief='sunken', bd=1, width=22)
        path_entry.pack(side='left', padx=2)

        def _browse():
            p = filedialog.askopenfilename(
                title="Selecionar Stockfish",
                filetypes=[("Executavel","*.exe stockfish*"),("Todos","*.*")])
            if p:
                self._sf_path_var.set(p)
                self._sf_save_path(p)

        tk.Button(ctrl, text="...", font=('Tahoma',7),
                  bg=BTN_FACE, relief='raised', bd=1, cursor='hand2',
                  command=_browse, padx=2).pack(side='left', padx=2)

        tk.Button(ctrl, text="■ Parar", font=('Tahoma',8,'bold'),
                  bg='#FEE2E2', fg='#B91C1C',
                  activebackground='#FECACA',
                  relief='raised', bd=1, cursor='hand2', padx=6,
                  command=self._sf_stop
                  ).pack(side='right', padx=6, pady=2)
        tk.Button(ctrl, text="🔬 Analisar jogo", font=('Tahoma',8,'bold'),
                  bg='#E8F0FE', fg='#1A73E8',
                  activebackground='#D2E3FC',
                  relief='raised', bd=1, cursor='hand2', padx=6,
                  command=self._sf_analyze_game
                  ).pack(side='right', padx=4, pady=2)
        tk.Button(ctrl, text="▶ Ativar SF", font=('Tahoma',8,'bold'),
                  bg='#E6F4EA', fg='#137333',
                  activebackground='#CEEAD6',
                  relief='raised', bd=1, cursor='hand2', padx=6,
                  command=self._sf_analyze
                  ).pack(side='right', padx=2, pady=2)

        # Área principal: lista de linhas SF
        sf_box_f = tk.Frame(parent, bg=BORDER, bd=1, relief='sunken')
        sf_box_f.pack(fill='both', expand=True, padx=4, pady=(0,4))

        self._sf_lines_box = tk.Text(
            sf_box_f,
            font=('Segoe UI Symbol', 10),
            bg=TEXT_BOX_BG, fg=TEXT,
            relief='flat', bd=0, wrap='word',
            state='disabled', cursor='arrow')
        sf_sb = tk.Scrollbar(sf_box_f, command=self._sf_lines_box.yview)
        self._sf_lines_box.configure(yscrollcommand=sf_sb.set)
        sf_sb.pack(side='right', fill='y')
        self._sf_lines_box.pack(fill='both', expand=True, padx=2, pady=2)

        # Tags de cor para avaliação
        self._sf_lines_box.tag_configure('eval_pos',
            font=('Tahoma',10,'bold'), foreground='#137333')
        self._sf_lines_box.tag_configure('eval_neg',
            font=('Tahoma',10,'bold'), foreground='#C5221F')
        self._sf_lines_box.tag_configure('eval_neu',
            font=('Tahoma',10,'bold'), foreground='#5F6368')
        self._sf_lines_box.tag_configure('moves',
            font=('Segoe UI Symbol',10), foreground='#202124')
        self._sf_lines_box.tag_configure('line_sep',
            font=('Tahoma',4), foreground='#DADCE0')

    # ── Toggle do painel SF ───────────────────────────────────────────────────

    def _toggle_sf_panel(self):
        """Abre/fecha o painel do Stockfish."""
        if self._sf_visible:
            self._right_pane.remove(self._sf_frame)
            self._sf_visible = False
            self._sf_toggle_btn.config(text="⚙ Stockfish",
                                       bg=BTN_FACE, fg=TEXT_DIM)
            self._sf_stop()
        else:
            self._right_pane.add(self._sf_frame, minsize=80)
            self._sf_visible = True
            self._sf_toggle_btn.config(text="✕ Fechar SF",
                                       bg='#FEE2E2', fg='#B91C1C')
            # 55% lances / 20% comentário / 25% SF
            self.update_idletasks()
            h = self._right_pane.winfo_height() or 700
            panes = self._right_pane.panes()
            if len(panes) >= 3:
                self._right_pane.paneconfigure(panes[0], height=int(h * 0.55))
                self._right_pane.paneconfigure(panes[1], height=int(h * 0.20))
                self._right_pane.paneconfigure(panes[2], height=int(h * 0.25))
            if not self._analysis_running: self.after(150, self._sf_analyze)

    # ── Stockfish: localização ────────────────────────────────────────────────

    def _sf_config_path(self):
        import sys
        script_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        cfg = os.path.join(script_dir, '.pgn_merger_sf.txt')
        if os.access(script_dir, os.W_OK):
            return cfg
        return os.path.join(os.path.expanduser('~'), '.pgn_merger_sf.txt')

    def _sf_load_saved_path(self):
        cfg = self._sf_config_path()
        try:
            if os.path.isfile(cfg):
                p = open(cfg, 'r', encoding='utf-8').read().strip()
                if p and os.path.isfile(p):
                    return p
        except Exception:
            pass
        return None

    def _sf_save_path(self, path):
        try:
            with open(self._sf_config_path(), 'w', encoding='utf-8') as f:
                f.write(path)
        except Exception:
            pass

    def _find_stockfish_path(self):
        import shutil, sys
        sf = shutil.which('stockfish')
        if sf:
            return sf
        script_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        candidates = [
            r'C:\stockfish\stockfish.exe',
            r'C:\stockfish\stockfish-windows-x86-64-avx2.exe',
            r'C:\Program Files\stockfish\stockfish.exe',
            r'C:\Program Files (x86)\stockfish\stockfish.exe',
            os.path.join(script_dir, 'stockfish.exe'),
            os.path.join(script_dir, 'stockfish'),
            os.path.join(script_dir, 'stockfish', 'stockfish.exe'),
            os.path.join(script_dir, 'stockfish', 'stockfish'),
            '/usr/bin/stockfish',
            '/usr/local/bin/stockfish',
            '/opt/homebrew/bin/stockfish',
        ]
        for c in candidates:
            if os.path.isfile(c):
                return c
        return None

    # ── Stockfish: análise ────────────────────────────────────────────────────

    def _sf_stop(self):
        self._sf_running = False
        if self._sf_proc:
            try:
                self._sf_proc.stdin.write('stop\n')
                self._sf_proc.stdin.flush()
            except Exception:
                pass
        self._analysis_running = False
        if self._analysis_proc:
            try:
                self._analysis_proc.kill()
            except Exception:
                pass
            self._analysis_proc = None

    def _sf_analyze(self):
        """Inicia análise do Stockfish na posição atual."""
        if self._analysis_running:
            return   # análise de jogo em andamento — não interromper
        import subprocess, threading

        sf_path = self._sf_path_var.get().strip()
        if not sf_path:
            sf_path = self._find_stockfish_path()
        if not sf_path or not os.path.isfile(sf_path):
            self._sf_status_lbl.config(
                text="Stockfish não encontrado — informe o caminho", fg='#FF9999')
            return

        self._sf_save_path(sf_path)
        self._sf_path_var.set(sf_path)
        self._sf_stop()

        # Posição atual
        if self._var_active:
            board = self._var_positions[self._var_idx]
            side  = 'w' if (self._var_origin + self._var_idx) % 2 == 0 else 'b'
        else:
            board = self._positions[self._idx]
            side  = 'w' if self._idx % 2 == 0 else 'b'

        fen   = self._board_to_fen(board, side)
        depth = self._sf_depth_var.get()

        # Limpa painel
        self._sf_lines_box.config(state='normal')
        self._sf_lines_box.delete('1.0', 'end')
        self._sf_lines_box.config(state='disabled')
        self._sf_multipv = {}

        side_txt = 'Brancas' if side == 'w' else 'Pretas'
        self._sf_turn_lbl.config(text=side_txt)
        self._sf_status_lbl.config(text='Analisando...', fg='#E37400')
        self._sf_depth_lbl.config(text='')

        try:
            self._sf_proc = subprocess.Popen(
                [sf_path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True, bufsize=1
            )
        except Exception as e:
            self._sf_status_lbl.config(
                text="Erro ao iniciar: {}".format(e), fg='#FF9999')
            return

        self._sf_running = True

        cmds = 'uci\nsetoption name MultiPV value 3\nisready\nposition fen {}\ngo depth {}\n'.format(fen, depth)
        try:
            self._sf_proc.stdin.write(cmds)
            self._sf_proc.stdin.flush()
        except Exception as e:
            self._sf_status_lbl.config(text="Erro: {}".format(e), fg='#FF9999')
            return

        def reader():
            proc = self._sf_proc
            for line in proc.stdout:
                if not self._sf_running:
                    break
                line = line.strip()
                self.after(0, self._sf_process_line, line)
            self.after(0, lambda: self._sf_status_lbl.config(
                text="Concluído", fg='#137333'))

        threading.Thread(target=reader, daemon=True).start()

    # ── Análise de jogo completo ──────────────────────────────────────────────

    def _sf_analyze_game(self):
        """Inicia análise completa da partida de trás para frente."""
        import threading
        sf_path = self._sf_path_var.get().strip() or self._find_stockfish_path()
        if not sf_path or not os.path.isfile(sf_path):
            self._sf_status_lbl.config(
                text="Stockfish não encontrado", fg='#B91C1C')
            return
        if self._analysis_running:
            return
        self._sf_stop()
        # Limpa análise anterior mas preserva comentários/variantes humanos
        self._analysis_errors = {}
        self._analysis_scores = {}
        # Remove variantes geradas por análise anterior (marcadas com _from_analysis)
        for k in list(self._variants.keys()):
            self._variants[k] = [v for v in self._variants[k]
                                  if not getattr(v, '_from_analysis', False)]
            if not self._variants[k]:
                del self._variants[k]
        self._analysis_running = True
        self._analysis_saved_idx = self._idx
        movetime_ms = self._sf_game_ms_var.get() * 1000
        threading.Thread(
            target=self._sf_run_game_analysis,
            args=(sf_path, movetime_ms),
            daemon=True).start()

    @staticmethod
    def _score_to_mover_cp(kind, val):
        """Converte score SF para centipawns do ponto de vista de quem joga."""
        if kind == 'mate':
            return (10000 - val) if val > 0 else (-10000 + abs(val))
        return val

    def _pv_to_san_list(self, pv_str, board_start, side_start, max_moves=8):
        """Converte PV UCI em lista de SAN (sem números), usada para inserir variantes."""
        uci_moves = pv_str.strip().split()[:max_moves]
        board     = dict(board_start)
        side      = side_start
        castling  = 'KQkq'
        ep        = '-'
        sans      = []
        for uci in uci_moves:
            san = self._uci_to_san(uci, board, side, castling, ep)
            if not san:
                break
            sans.append(san)
            try:
                board, castling, ep = apply_san(board, san, side, castling, ep)
            except Exception:
                break
            side = 'b' if side == 'w' else 'w'
        return sans

    def _sf_run_game_analysis(self, sf_path, movetime_ms):
        """Thread: analisa do último lance ao primeiro, inserindo variantes nos erros."""
        import subprocess
        BLUNDER    = 300
        MISTAKE    = 100
        INACCURACY = 50
        MAX_VAR    = 8      # lances na variante sugerida

        positions = self._positions
        moves     = self._moves
        n         = len(moves)

        # Ir para o último lance
        self.after(0, lambda: self._go(n))

        scores = {}   # idx -> (mover_cp, white_cp, pv_san, kind) ou None

        try:
            proc = subprocess.Popen(
                [sf_path],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, bufsize=1)
            self._analysis_proc = proc
            proc.stdin.write('uci\nsetoption name MultiPV value 1\nisready\n')
            proc.stdin.flush()
            for line in proc.stdout:
                if 'readyok' in line:
                    break
                if not self._analysis_running:
                    try: proc.stdin.close()
                    except OSError: pass
                    proc.kill(); return
        except Exception as exc:
            self.after(0, lambda: self._sf_status_lbl.config(
                text="Erro SF: {}".format(exc), fg='#B91C1C'))
            self._analysis_running = False; return

        for idx in range(n, -1, -1):       # ← DE TRÁS PARA FRENTE
            if not self._analysis_running:
                break

            # Anima cursor
            self.after(0, lambda i=idx: self._go(i))
            self.after(0, lambda i=idx, t=n: self._sf_status_lbl.config(
                text="Analisando lance {}/{}…".format(i, t), fg='#E37400'))

            if idx >= len(positions):
                scores[idx] = None
            else:
                side = 'w' if idx % 2 == 0 else 'b'
                fen  = self._board_to_fen(positions[idx], side)
                try:
                    proc.stdin.write(
                        'position fen {}\ngo movetime {}\n'.format(fen, movetime_ms))
                    proc.stdin.flush()
                except Exception:
                    break

                last_score = None
                last_pv    = ''
                for line in proc.stdout:
                    if not self._analysis_running:
                        try: proc.stdin.close()
                        except OSError: pass
                        proc.kill(); return
                    line = line.strip()
                    if line.startswith('info') and 'score' in line and ' pv ' in line:
                        sc   = re.search(r'score (cp|mate) (-?\d+)', line)
                        pv_m = re.search(r' pv (.+)', line)
                        if sc:
                            last_score = (sc.group(1), int(sc.group(2)))
                        if pv_m:
                            last_pv = pv_m.group(1).strip()
                    elif line.startswith('bestmove'):
                        break

                if last_score is None:
                    scores[idx] = None
                else:
                    kind, val = last_score
                    mover_cp  = self._score_to_mover_cp(kind, val)
                    white_cp  = mover_cp if side == 'w' else -mover_cp

                    pv_san = []
                    if last_pv:
                        try:
                            pv_san = self._pv_to_san_list(
                                last_pv, positions[idx], side, MAX_VAR)
                        except Exception:
                            pass

                    scores[idx] = (mover_cp, white_cp, pv_san, kind)

            # ── Calcular erro para o lance moves[idx] (de idx para idx+1) ──────
            # Temos: scores[idx] = ANTES do lance; scores[idx+1] = DEPOIS do lance
            if idx < n:
                prev = scores.get(idx)        # antes do lance (acabou de analisar)
                curr = scores.get(idx + 1)    # depois do lance (iteração anterior)

                if prev is not None and curr is not None:
                    prev_mover, _, prev_pv, prev_kind = prev
                    curr_mover, _, _,       _         = curr

                    # Queda para quem jogou = havia - conseguiu
                    # O oponente avalia curr, então "conseguiu" para o jogador = -curr_mover
                    drop = prev_mover - (-curr_mover)    # = prev_mover + curr_mover
                    drop = max(0, drop)

                    # Mate→mate mais lento: drop é pequeno (diferença de lances) → OK ✓
                    # Mate→cp ruim ou cp→mate do oponente: drop ~10000-20000 → blunder ✓
                    if drop > BLUNDER:
                        sym, tag = '??', 'err_blunder'
                    elif drop > MISTAKE:
                        sym, tag = '?', 'err_mistake'
                    elif drop > INACCURACY:
                        sym, tag = '?!', 'err_inaccuracy'
                    else:
                        sym = tag = None

                    if sym:
                        self._analysis_errors[idx + 1] = {
                            'error_cp': drop, 'sym': sym, 'tag': tag}

                        if prev_pv:
                            # Inserir alternativa do motor como variante em moves[idx]
                            def _add_var_and_refresh(i=idx, pv=list(prev_pv)):
                                lst = _AnalysisList(pv)   # lista marcada como gerada por análise
                                if i not in self._variants:
                                    self._variants[i] = []
                                if not any(list(v) == pv for v in self._variants[i]):
                                    self._variants[i].append(lst)
                                self._populate_moves_panel()
                                self._highlight_move(self._idx)
                            self.after(0, _add_var_and_refresh)
                        else:
                            self.after(0, lambda: (
                                self._populate_moves_panel(),
                                self._highlight_move(self._idx)))

        try:
            proc.stdin.write('quit\n')
            proc.stdin.flush()
        except OSError:
            pass
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except Exception:
            try: proc.kill()
            except Exception: pass
        self._analysis_proc    = None
        self._analysis_running = False
        self.after(0, self._analysis_done)

    def _analysis_done(self):
        errors = self._analysis_errors
        n_blunders   = sum(1 for e in errors.values() if e['tag'] == 'err_blunder')
        n_mistakes   = sum(1 for e in errors.values() if e['tag'] == 'err_mistake')
        n_inaccuracy = sum(1 for e in errors.values() if e['tag'] == 'err_inaccuracy')
        parts = []
        if n_blunders:   parts.append('{}??'.format(n_blunders))
        if n_mistakes:   parts.append('{}?'.format(n_mistakes))
        if n_inaccuracy: parts.append('{}?!'.format(n_inaccuracy))
        summary = '  '.join(parts) if parts else 'Sem erros detectados'
        self._sf_status_lbl.config(text='✓ ' + summary, fg='#137333')
        # Voltar para onde o usuário estava antes de iniciar a análise
        saved = getattr(self, '_analysis_saved_idx', 0)
        self._go(saved)
        self._populate_moves_panel()
        self._highlight_move(self._idx)

    def _sf_process_line(self, line):
        """Processa saída do Stockfish e atualiza o painel integrado."""
        if not (line.startswith('info') or line.startswith('bestmove')):
            return

        if self._var_active:
            board_now = self._var_positions[self._var_idx]
            side_now  = 'w' if (self._var_origin + self._var_idx) % 2 == 0 else 'b'
        else:
            board_now = self._positions[self._idx]
            side_now  = 'w' if self._idx % 2 == 0 else 'b'

        if line.startswith('info') and 'score' in line and ' pv ' in line:
            mpv_m = re.search(r'\bmultipv (\d+)', line)
            mpv   = int(mpv_m.group(1)) if mpv_m else 1

            dm = re.search(r'\bdepth (\d+)', line)
            depth = dm.group(1) if dm else ''

            score_txt = ''; color_tag = 'eval_neu'; eval_color = '#5F6368'
            sc = re.search(r'score (cp|mate) (-?\d+)', line)
            if sc:
                kind, val = sc.group(1), int(sc.group(2))
                if kind == 'cp':
                    pawns = val / 100.0
                    score_txt  = '{:+.2f}'.format(pawns)
                    eval_color = '#137333' if pawns > 0.05 else ('#C5221F' if pawns < -0.05 else '#5F6368')
                    color_tag  = 'eval_pos' if pawns > 0.05 else ('eval_neg' if pawns < -0.05 else 'eval_neu')
                else:
                    score_txt  = ('M+{}' if val > 0 else 'M{}').format(abs(val))
                    eval_color = '#137333' if val > 0 else '#C5221F'
                    color_tag  = 'eval_pos' if val > 0 else 'eval_neg'

            pv_m = re.search(r' pv (.+)', line)
            pv_alg = ''
            if pv_m:
                pv_uci = pv_m.group(1).strip()
                try:
                    pv_alg = self._pv_to_algebraic(pv_uci, board_now, side_now)
                except Exception:
                    pv_alg = pv_uci

            self._sf_multipv[mpv] = {
                'score': score_txt, 'color': eval_color,
                'tag': color_tag,   'pv': pv_alg,
                'depth': depth
            }

            if depth:
                self._sf_depth_lbl.config(text='prof.{}'.format(depth))

            # Redesenha todas as linhas no painel
            self._sf_redraw_lines()

        elif line.startswith('bestmove'):
            bm = line.split()
            if len(bm) >= 2:
                try:
                    san_best = self._uci_to_san(bm[1], board_now, side_now)
                    fig_best = self._figurine(san_best)
                except Exception:
                    fig_best = bm[1]
                self._sf_status_lbl.config(
                    text="✓ Melhor: {}".format(fig_best), fg='#137333')
            self._sf_running = False

    def _sf_redraw_lines(self):
        """Redesenha o painel de linhas SF com formato compacto."""
        box = self._sf_lines_box
        box.config(state='normal')
        box.delete('1.0', 'end')

        for i in range(1, 4):
            d = self._sf_multipv.get(i)
            if not d or not d['pv']:
                continue
            # Formato: (avaliação)  lances da linha
            eval_str = '({})  '.format(d['score']) if d['score'] else ''
            box.insert('end', eval_str, d['tag'])
            box.insert('end', d['pv'] + '\n', 'moves')
            # Separador leve entre linhas
            if i < 3:
                box.insert('end', '\n', 'line_sep')

        box.config(state='disabled')

    # ── Utilitários SF ────────────────────────────────────────────────────────

    def _board_to_fen(self, board, side):
        rows = []
        for r in range(8):
            empty = 0; row_str = ''
            for c in range(8):
                p = board.get((c, r))
                if p:
                    if empty: row_str += str(empty); empty = 0
                    row_str += p
                else:
                    empty += 1
            if empty: row_str += str(empty)
            rows.append(row_str)
        return '/'.join(rows) + ' {} - - 0 1'.format(side)

    def _copy_fen(self):
        if self._var_active:
            board = dict(self._var_positions[self._var_idx])
            side  = 'w' if self._var_idx % 2 == 0 else 'b'
            move_n = max(1, self._var_idx // 2 + 1)
        else:
            board = dict(self._positions[self._idx])
            side  = 'w' if self._idx % 2 == 0 else 'b'
            move_n = max(1, self._idx // 2 + 1)
        rows = []
        for r in range(8):
            empty = 0; row_str = ''
            for c in range(8):
                p = board.get((c, r))
                if p:
                    if empty: row_str += str(empty); empty = 0
                    row_str += p
                else:
                    empty += 1
            if empty: row_str += str(empty)
            rows.append(row_str)
        fen = '{} {} - - 0 {}'.format('/'.join(rows), side, move_n)
        self.clipboard_clear()
        self.clipboard_append(fen)
        self._edit_status_msg.config(text='FEN copiado!')

    _FIGURINE = {'K': '♔', 'Q': '♕', 'R': '♖', 'B': '♗', 'N': '♘',
                 'k': '♚', 'q': '♛', 'r': '♜', 'b': '♝', 'n': '♞'}

    def _uci_to_san(self, uci, board, side, castling='KQkq', ep='-'):
        if not uci or len(uci) < 4:
            return uci
        try:
            fc, fr = ord(uci[0]) - ord('a'), 8 - int(uci[1])
            tc, tr = ord(uci[2]) - ord('a'), 8 - int(uci[3])
            promo  = uci[4].upper() if len(uci) >= 5 else None
        except Exception:
            return uci

        piece = board.get((fc, fr))
        if not piece:
            return uci

        p      = piece.upper()
        dest   = uci[2:4]
        is_cap = bool(board.get((tc, tr))) or \
                 (p == 'P' and fc != tc and not board.get((tc, tr)))

        if p == 'K' and abs(tc - fc) == 2:
            return 'O-O' if tc > fc else 'O-O-O'

        if p == 'P':
            if fc != tc:
                san = chr(ord('a') + fc) + 'x' + dest
            else:
                san = dest
            if promo:
                san += '=' + promo
            return san

        cap_str = 'x' if is_cap else ''
        same = [(c, r) for (c, r), pc in board.items()
                if pc == piece and (c, r) != (fc, fr)
                and _can_reach(board, piece, c, r, tc, tr, ep, castling)]

        if not same:
            return p + cap_str + dest
        elif all(c != fc for c, r in same):
            return p + chr(ord('a') + fc) + cap_str + dest
        elif all(r != fr for c, r in same):
            return p + str(8 - fr) + cap_str + dest
        else:
            return p + chr(ord('a') + fc) + str(8 - fr) + cap_str + dest

    def _figurine(self, san):
        if san and san[0] in self._FIGURINE:
            return self._FIGURINE[san[0]] + san[1:]
        return san

    def _pv_to_algebraic(self, pv_str, board_start, side_start):
        uci_moves = pv_str.strip().split()
        board     = dict(board_start)
        side      = side_start
        castling  = 'KQkq'
        ep        = '-'
        parts     = []

        if self._var_active:
            half = self._var_origin + self._var_idx
        else:
            half = self._idx
        move_num = half // 2 + 1
        is_white = (half % 2 == 0)

        for i, uci in enumerate(uci_moves):
            san = self._uci_to_san(uci, board, side, castling, ep)
            if san is None:
                break
            fig = self._figurine(san)

            if is_white:
                parts.append('{}. {}'.format(move_num, fig))
            else:
                if i == 0:
                    parts.append('{}... {}'.format(move_num, fig))
                else:
                    parts.append(fig)
                move_num += 1

            try:
                board, castling, ep = apply_san(board, san, side, castling, ep)
            except Exception:
                parts.append('(?)')
                break
            side     = 'b' if side == 'w' else 'w'
            is_white = not is_white

        return '  '.join(parts)

    # ── carregar comentários ──────────────────────────────────────────────────

    def load_comments(self, intro, move_comments, variants=None, var_comments=None):
        self._intro        = intro
        self._comments     = move_comments
        self._variants     = variants or {}
        self._var_comments = getattr(self, '_var_comments', {})
        if var_comments is not None:
            self._var_comments = var_comments
        self._populate_moves_panel()
        self._update()

    def _populate_moves_panel(self):
        txt = self._moves_txt
        txt.config(state='normal')
        txt.delete('1.0', 'end')
        self._tag_to_idx = {}
        self._tag_to_var = {}
        self._sub_var_data = {}
        self._comment_tags = {}

        moves    = self._moves
        comments = self._comments
        variants = self._variants
        intro    = self._intro
        vcomms   = getattr(self, '_var_comments', {})

        # ── Tags de estilo ────────────────────────────────────────────────
        txt.tag_configure('var_prefix',
            font=('Tahoma',10,'bold'), foreground='#1A73E8')
        txt.tag_configure('subvar_prefix',
            font=('Tahoma',10,'bold'), foreground='#C5221F')
        txt.tag_configure('var_move',
            font=('Tahoma',9,'italic'), foreground='#1A73E8',
            lmargin1=28, lmargin2=28)
        txt.tag_configure('var_num',
            font=('Tahoma',8,'italic'), foreground='#5F6368',
            lmargin1=28, lmargin2=28)
        txt.tag_configure('var_comment',
            font=('Tahoma',8,'italic'), foreground='#5F6368',
            lmargin1=32, lmargin2=32)
        txt.tag_configure('subvar_move',
            font=('Tahoma',9), foreground='#C5221F',
            lmargin1=52, lmargin2=52)
        txt.tag_configure('subvar_num',
            font=('Tahoma',8), foreground='#5F6368',
            lmargin1=52, lmargin2=52)
        txt.tag_configure('subvar_comment',
            font=('Tahoma',8,'italic'), foreground='#5F6368',
            lmargin1=52, lmargin2=52)
        txt.tag_configure('result_tag',
            font=('Tahoma',10,'bold'), foreground='#202124')
        # NAG inline: todos em preto (colorido não ajuda)
        _nag_font = ('Tahoma', 9, 'bold')
        txt.tag_configure('nag_good', font=_nag_font, foreground='#202124')
        txt.tag_configure('nag_bad',  font=_nag_font, foreground='#202124')
        txt.tag_configure('nag_dub',  font=_nag_font, foreground='#202124')
        txt.tag_configure('nag_pos',  font=_nag_font, foreground='#202124')
        # Anotações de erro (análise de jogo): cores fortes e distinguíveis
        txt.tag_configure('err_blunder',    font=('Tahoma',10,'bold'), foreground='#B91C1C')
        txt.tag_configure('err_mistake',    font=('Tahoma',10,'bold'), foreground='#B45309')
        txt.tag_configure('err_inaccuracy', font=('Tahoma',10,'bold'), foreground='#B45309')

        _NAG_INLINE = {
            '$1':  ('!',   'nag_good'), '$2':  ('?',   'nag_bad'),
            '$3':  ('!!',  'nag_good'), '$4':  ('??',  'nag_bad'),
            '$5':  ('!?',  'nag_dub'),  '$6':  ('?!',  'nag_dub'),
            '$10': ('=',   'nag_pos'),  '$11': ('∞',   'nag_pos'),
            '$13': ('⊕',   'nag_pos'),  '$14': ('+=',  'nag_pos'),
            '$15': ('+/-', 'nag_pos'),  '$16': ('+-',  'nag_pos'),
            '$17': ('-+',  'nag_pos'),  '$18': ('-/+', 'nag_pos'),
            '$19': ('=+',  'nag_pos'),  '$22': ('⊙',   'nag_pos'),
            '$32': ('⟳',   'nag_pos'),  '$36': ('→',   'nag_pos'),
            '$40': ('↑',   'nag_pos'),  '$44': ('⇆',   'nag_pos'),
            '$132':('⇄',   'nag_pos'),  '$138':('○',   'nag_pos'),
            '$140':('△',   'nag_pos'),  '$142':('□',   'nag_pos'),
            '$146':('N',   'nag_pos'),
        }
        _NAG_PAT = re.compile(r'^\$\d+')

        def _strip_nags(cmt):
            """Insere NAGs inline coloridos; retorna texto restante do comentário."""
            remainder = cmt.strip()
            while remainder:
                m = _NAG_PAT.match(remainder)
                if not m:
                    break
                code = m.group(0)
                sym, ntag = _NAG_INLINE.get(code, (code, 'nag_pos'))
                txt.insert('end', sym, ntag)
                remainder = remainder[m.end():].lstrip()
            return remainder

        if intro:
            cmt_tag = 'cmt_intro'
            self._comment_tags[cmt_tag] = -1
            txt.insert('end', intro + '\n\n', (self.TAG_COMMENT, cmt_tag))

        move_num = 1
        is_white = True

        for idx, san in enumerate(moves):
            if is_white:
                num_tag = 'num_{}'.format(idx)
                txt.insert('end', '{}. '.format(move_num), (self.TAG_NUM, num_tag))

            move_tag = 'move_{}'.format(idx)
            self._tag_to_idx[move_tag] = idx
            base_style = self.TAG_WHITE if is_white else self.TAG_BLACK
            txt.insert('end', _san_to_fig(san), (base_style, move_tag))

            # Anotação de erro da análise de jogo (posição após idx = idx+1)
            err = self._analysis_errors.get(idx + 1)
            if err:
                txt.insert('end', err['sym'], err['tag'])

            # NAGs inline coloridos logo após o lance
            cmt = comments.get(idx, '')
            remainder = _strip_nags(cmt) if cmt else ''
            txt.insert('end', '  ')

            if remainder:
                cmt_tag = 'cmt_{}'.format(idx)
                self._comment_tags[cmt_tag] = idx
                txt.insert('end', '\n' + remainder + '\n', (self.TAG_COMMENT, cmt_tag))
                if is_white:
                    txt.insert('end', '{}... '.format(move_num), self.TAG_NUM)

            # ── Variantes ─────────────────────────────────────────────────
            if idx in variants:
                for vi, var_sans in enumerate(variants[idx]):
                    if not var_sans: continue
                    # Nova linha + prefixo ▸ para separar visualmente a variante
                    txt.insert('end', '\n')
                    txt.insert('end', '  ▸ ', 'var_prefix')
                    var_mn    = move_num
                    var_white = is_white
                    # Comentário de introdução da variante
                    intro_key = (idx, vi, -1)
                    if intro_key in vcomms:
                        v_txt = vcomms[intro_key]
                        if v_txt.startswith('('):
                            txt.insert('end', v_txt + ' ', 'var_comment')
                        else:
                            txt.insert('end', '{' + v_txt + '} ', 'var_comment')
                    for mi, vsan in enumerate(var_sans):
                        if var_white:
                            txt.insert('end', '{}. '.format(var_mn), 'var_num')
                        vtag = 'var_{}_{}_{}'.format(idx, vi, mi)
                        self._tag_to_var[vtag] = (idx, vi, mi)
                        txt.insert('end', _san_to_fig(vsan) + ' ', ('var_move', vtag))
                        # Comentário após lance da variante
                        vcomm_key = (idx, vi, mi)
                        if vcomm_key in vcomms:
                            v_txt = vcomms[vcomm_key]
                            if v_txt.startswith('('):
                                # Sub-variante: nova linha + prefixo ↳
                                sv_tokens = _parse_subvar_str(v_txt)
                                sv_sans_list = [val for tp,val in sv_tokens if tp=='san']
                                txt.insert('end', '\n')
                                txt.insert('end', '      ↳ ', 'subvar_prefix')
                                sv_mi = 0
                                for tok_tipo, tok_val in sv_tokens:
                                    if tok_tipo == 'comment':
                                        txt.insert('end', '{' + tok_val + '} ', 'subvar_comment')
                                    elif tok_tipo == 'num':
                                        txt.insert('end', tok_val + ' ', 'subvar_num')
                                    elif tok_tipo == 'san':
                                        sv_tag_full = 'sv_{}_{}_{}'.format(idx, vi, mi) + '_{}'.format(sv_mi)
                                        self._sub_var_data[sv_tag_full] = {
                                            'parent_idx': idx, 'parent_vi': vi,
                                            'parent_mi': mi, 'sv_sans': sv_sans_list,
                                            'sv_mi': sv_mi,
                                            'sv_start_is_white': var_white,
                                        }
                                        self._tag_to_var[sv_tag_full] = (idx, vi, mi)
                                        txt.insert('end', _san_to_fig(tok_val) + ' ',
                                                   ('subvar_move', sv_tag_full))
                                        sv_mi += 1
                                    elif tok_tipo in ('text','subvar'):
                                        txt.insert('end', tok_val + ' ', 'subvar_comment')
                            else:
                                txt.insert('end', '\n        {' + v_txt + '}', 'var_comment')
                        if not var_white:
                            var_mn += 1
                        var_white = not var_white
                    txt.insert('end', '\n')
                if is_white:
                    txt.insert('end', '{}... '.format(move_num), self.TAG_NUM)

            if not is_white:
                move_num += 1
            is_white = not is_white

        # ── Resultado ao final ────────────────────────────────────────────
        result = self._headers.get('Result', '*')
        if result and result != '*':
            txt.insert('end', '  ' + result, 'result_tag')

        txt.config(state='disabled')

        for tag in self._tag_to_idx:
            txt.tag_bind(tag, '<Button-1>',
                         lambda e, t=tag: self._click_move(t))
            txt.tag_bind(tag, '<Enter>',
                         lambda e, t=tag: (self._hover_main(t, True),
                                           txt.configure(cursor='hand2')))
            txt.tag_bind(tag, '<Leave>',
                         lambda e, t=tag: (self._hover_main(t, False),
                                           txt.configure(cursor='arrow')))

        for tag in self._tag_to_var:
            if tag.startswith('sv_'):
                continue  # sv_ tratados abaixo
            txt.tag_bind(tag, '<Button-1>',
                         lambda e, t=tag: self._click_var(t))
            txt.tag_bind(tag, '<Enter>',
                         lambda e, t=tag: (self._hover_var(t, True),
                                           txt.configure(cursor='hand2')))
            txt.tag_bind(tag, '<Leave>',
                         lambda e, t=tag: (self._hover_var(t, False),
                                           txt.configure(cursor='arrow')))

        # Sub-variantes clicáveis
        for sv_tag in self._sub_var_data:
            txt.tag_bind(sv_tag, '<Button-1>',
                         lambda e, t=sv_tag: self._click_subvar(t))
            txt.tag_bind(sv_tag, '<Enter>',
                         lambda e, t=sv_tag: (self._moves_txt.tag_config(t, underline=True),
                                              self._moves_txt.configure(cursor='hand2')))
            txt.tag_bind(sv_tag, '<Leave>',
                         lambda e, t=sv_tag: (self._moves_txt.tag_config(t, underline=False),
                                              self._moves_txt.configure(cursor='arrow')))

        for cmt_tag, ci in self._comment_tags.items():
            txt.tag_bind(cmt_tag, '<Button-1>',
                         lambda e, c=ci: self.after(0, lambda _c=c: self._click_comment(_c)))
            txt.tag_bind(cmt_tag, '<Enter>',
                         lambda e, t=cmt_tag: (
                             txt.tag_configure(t, background='#E8F4FD'),
                             txt.configure(cursor='hand2')))
            txt.tag_bind(cmt_tag, '<Leave>',
                         lambda e, t=cmt_tag: (
                             txt.tag_configure(t, background=''),
                             txt.configure(cursor='arrow')))


    def _on_moves_txt_click(self, event):
        pos = self._moves_txt.index('@{},{}'.format(event.x, event.y))
        tags = self._moves_txt.tag_names(pos)
        for tag in tags:
            if tag in self._comment_tags:
                ci = self._comment_tags[tag]
                self.after(0, lambda c=ci: self._click_comment(c))
                return
        for tag in tags:
            if tag in self._tag_to_idx:
                self.after(0, self._after_move_click)
                return

    def _after_move_click(self):
        self._editing_var_cmt = None
        idx = self._idx
        if idx == 0:
            label = 'Intro'
        else:
            mn   = (idx + 1) // 2
            dots = '.' if idx % 2 == 1 else '...'
            label = 'após {}{}'.format(mn, dots)
        if hasattr(self, '_cmt_lbl'):
            self._cmt_lbl.config(text=label)
        self._comment_box.focus_set()
        self._set_status("Clique em 💾 Salvar para gravar no banco.")

    def _load_var_comment(self, idx, vi, mi, subvar=False):
        """Carrega o comentário de variante/sub-variante na caixa de edição."""
        self._presave_comment()
        key = (idx, vi, mi)
        self._editing_var_cmt = key
        vcomms = getattr(self, '_var_comments', {})
        text = vcomms.get(key, '')
        # Para sub-variantes, filtra apenas o trecho de texto sem os lances clicáveis
        if subvar and text.startswith('('):
            # Extrai só os comentários internos (entre chaves) da sub-variante
            inner = re.findall(r'\{([^}]*)\}', text)
            text = ' / '.join(inner) if inner else text
        self._comment_box.delete('1.0', 'end')
        if text:
            self._comment_box.insert('1.0', text)
        prefix = 'Sub-var' if subvar else 'VAR {}'.format(vi + 1)
        if hasattr(self, '_cmt_lbl'):
            self._cmt_lbl.config(text='{} — após lance {}'.format(prefix, mi + 1))
        self._comment_box.focus_set()
        self._set_status("Clique em 💾 Salvar para gravar no banco.")

    def _click_var(self, tag):
        idx, vi, mi = self._tag_to_var[tag]
        self._last_var_key = (idx, vi)
        self._var_vi = vi       # índice da variante ativa (para corte/exclusão)
        var_sans = self._variants[idx][vi]

        board     = dict(self._positions[idx])
        side      = 'w' if idx % 2 == 0 else 'b'
        castling  = 'KQkq'
        ep        = '-'

        var_positions = [dict(board)]
        for vsan in var_sans:
            try:
                board, castling, ep = apply_san(board, vsan, side, castling, ep)
                var_positions.append(dict(board))
                side = 'b' if side == 'w' else 'w'
            except Exception:
                break

        self._var_active    = True
        self._var_moves     = var_sans
        self._var_positions = var_positions
        self._var_idx       = mi + 1
        self._var_origin    = idx
        self._var_side_base = idx

        self._highlight_var(tag)
        self.after(0, self._update_var)
        self.after(0, lambda: self._load_var_comment(idx, vi, mi))

        if self._sf_visible:
            if not self._analysis_running: self.after(100, self._sf_analyze)

    def _click_subvar(self, sv_tag):
        sv_data = getattr(self, '_sub_var_data', {})
        if sv_tag not in sv_data: return
        info       = sv_data[sv_tag]
        parent_idx = info['parent_idx']; parent_vi = info['parent_vi']
        self._last_var_key = (parent_idx, parent_vi)   # rastrear para exclusão
        parent_mi  = info['parent_mi'];  sv_sans   = info['sv_sans']
        sv_mi      = info['sv_mi']

        var_sans = self._variants[parent_idx][parent_vi]

        # Determina a vez de jogar na sub-variante usando o valor gravado no painel
        # (mais confiável do que recalcular pelo paridade de índice)
        sv_start_is_white = info.get('sv_start_is_white', None)

        # Obtém o tabuleiro no ponto de bifurcação da sub-variante.
        # A sub-variante é ALTERNATIVA ao lance parent_mi, portanto parte
        # da posição ANTES desse lance (var_positions[parent_mi], não [parent_mi+1]).
        if (self._var_active
                and self._var_moves is var_sans
                and parent_mi < len(self._var_positions)):
            board = dict(self._var_positions[parent_mi])
        else:
            # Recalcula aplicando apenas os lances ANTERIORES a parent_mi
            board    = dict(self._positions[parent_idx])
            side_tmp = 'w' if parent_idx % 2 == 0 else 'b'
            castling = 'KQkq'; ep = '-'
            for vsan in var_sans[:parent_mi]:
                try:
                    board, castling, ep = apply_san(board, vsan, side_tmp,
                                                    castling, ep)
                    side_tmp = 'b' if side_tmp == 'w' else 'w'
                except Exception:
                    break

        # Lado que joga o 1º lance da sub-variante (mesmo lado que joga parent_mi)
        if sv_start_is_white is None:
            sv_start_is_white = (parent_idx + parent_mi) % 2 == 0
        side     = 'w' if sv_start_is_white else 'b'
        castling = 'KQkq'; ep = '-'

        sv_positions = [dict(board)]
        for vsan in sv_sans:
            try:
                board, castling, ep = apply_san(board, vsan, side, castling, ep)
                sv_positions.append(dict(board))
                side = 'b' if side == 'w' else 'w'
            except Exception:
                break

        sv_base_side = parent_idx + parent_mi

        self._var_active     = True
        self._var_moves      = sv_sans
        self._var_positions  = sv_positions
        self._var_idx        = sv_mi + 1
        self._var_origin     = parent_idx
        self._var_side_base  = sv_base_side
        self._highlight_var(sv_tag)
        self.after(0, self._update_var)
        # Comentário da sub-variante é o texto no slot (parent_idx, parent_vi, parent_mi)
        self.after(0, lambda: self._load_var_comment(
            parent_idx, parent_vi, parent_mi, subvar=True))
        if self._sf_visible and not self._analysis_running: self.after(100, self._sf_analyze)


    def _hover_var(self, tag, entering):
        self._moves_txt.tag_configure(
            tag, background='#EDD8ED' if entering else '')

    def _hover_main(self, tag, entering):
        txt = self._moves_txt
        hm  = self._tag_to_idx[tag] + 1
        if not self._var_active and hm == self._idx:
            return
        txt.tag_configure(tag, background='#E8EAC8' if entering else '')

    def _exit_variant(self):
        self._var_active = False
        if self._exit_var_btn_visible:
            self._exit_var_btn.pack_forget()
            self._exit_var_btn_visible = False
        self._update()
        if self._sf_visible:
            if not self._analysis_running: self.after(100, self._sf_analyze)

    def _flip_board(self):
        self._board_w.toggle_flip()

    def _update_var(self):
        if not self._exit_var_btn_visible:
            self._exit_var_btn.pack(fill='x', pady=(4,0), padx=0)
            self._exit_var_btn_visible = True

        idx  = self._var_idx
        sans = self._var_moves
        pos  = self._var_positions

        last_from = last_to = None
        if idx > 0 and idx < len(pos):
            prev   = pos[idx-1]
            cur    = pos[idx]
            all_sq = set(prev.keys()) | set(cur.keys())
            froms  = [s for s in all_sq if prev.get(s) and not cur.get(s)]
            tos    = [s for s in all_sq if cur.get(s)  and not prev.get(s)]
            if froms: last_from = froms[0]
            if tos:   last_to   = tos[0]

        board = pos[min(idx, len(pos)-1)]
        # _var_side_base guarda o offset correto de semi-lances (inclui lances
        # da variante-pai em sub-variantes), evitando turno errado no tabuleiro
        side_base = getattr(self, '_var_side_base', self._var_origin)
        var_side  = 'w' if (side_base + idx) % 2 == 0 else 'b'
        self._board_w.set_position(board, last_from, last_to,
                                   side=var_side,
                                   interactive=self._edit_mode)

        origin_mn = (self._var_origin // 2) + 1
        if idx == 0:
            move_txt = "[VARIANTE] pos. origem (após {}.)".format(origin_mn)
        else:
            san  = sans[idx-1] if idx-1 < len(sans) else '?'
            side = 'Brancas' if (side_base + idx) % 2 == 1 else 'Pretas'
            move_txt = "[VAR]  {}  [{}]  {}/{}".format(san, side, idx, len(sans))
        self._move_lbl.config(text=move_txt, fg='#8B008B')
        self._pos_lbl.config(
            text="VAR {}/{}".format(idx, len(sans)), fg='#8B008B')

    def _highlight_var(self, active_tag):
        for tag in list(self._tag_to_var) + list(getattr(self,'_sub_var_data',{})):
            try: self._moves_txt.tag_configure(tag, background='', foreground='')
            except: pass
        try:
            self._moves_txt.tag_configure(active_tag, background='#1A73E8', foreground='#FFFFFF')
            ranges = self._moves_txt.tag_ranges(active_tag)
            if ranges: self._moves_txt.see(ranges[0])
        except: pass


    def _update(self):
        idx   = self._idx
        moves = self._moves

        last_from = last_to = None
        if idx > 0:
            prev   = self._positions[idx-1]
            cur    = self._positions[idx]
            all_sq = set(prev.keys()) | set(cur.keys())
            froms  = [s for s in all_sq if prev.get(s) and not cur.get(s)]
            tos    = [s for s in all_sq if cur.get(s)  and not prev.get(s)]
            if froms: last_from = froms[0]
            if tos:   last_to   = tos[0]
        side_str = 'w' if idx % 2 == 0 else 'b'
        self._board_w.set_position(self._positions[idx], last_from, last_to,
                                   side=side_str,
                                   interactive=self._edit_mode)

        if idx == 0:
            move_txt = "Posicao inicial"
        else:
            mn   = (idx+1)//2
            dots = '.' if idx%2==1 else '...'
            turn = 'Brancas' if idx%2==1 else 'Pretas'
            move_txt = "Lance {}{}  {}   [{}]".format(mn, dots, moves[idx-1], turn)
        self._move_lbl.config(text=move_txt, fg=ACCENT_BLUE)

        comment = self._intro if idx == 0 else self._comments.get(idx-1, '')
        self._comment_box.delete('1.0', 'end')
        if comment:
            self._comment_box.insert('1.0', comment)
        self._edit_status_msg.config(text='')

        for tag in self._tag_to_var:
            self._moves_txt.tag_configure(tag, background='')
        self._highlight_move(idx)

        total = len(moves)
        self._pos_lbl.config(text="{}/{}".format(idx, total), fg=ACCENT_BLUE)

        # Se SF estiver aberto e análise de jogo NÃO estiver rodando, re-analisa
        if self._sf_visible and not self._analysis_running:
            if not self._analysis_running: self.after(100, self._sf_analyze)

    def _highlight_move(self, idx):
        txt = self._moves_txt
        for tag in self._tag_to_idx:
            txt.tag_configure(tag, background='', foreground='')
        if idx > 0:
            cur_tag = 'move_{}'.format(idx - 1)
            txt.tag_configure(cur_tag, background='#1A73E8', foreground='#FFFFFF')
            try:
                ranges = txt.tag_ranges(cur_tag)
                if ranges:
                    txt.see(ranges[0])
            except Exception:
                pass

    # ── edição de comentários ─────────────────────────────────────────────────

    def _get_typed_comment(self):
        return self._comment_box.get('1.0', 'end').strip()

    def _apagar_remanescentes(self):
        """Apaga todos os lances após a posição atual (linha principal ou variante)."""
        if self._var_active:
            cut = self._var_idx
            orig_idx = self._var_origin
            vi = self._var_vi
            vlist = self._variants.get(orig_idx)
            if vlist is None or vi >= len(vlist):
                return
            if cut >= len(vlist[vi]):
                return   # já está no final — nada a apagar
            vs = vlist[vi]
            vlist[vi] = type(vs)(list(vs)[:cut])
            self._var_moves     = list(vlist[vi])
            self._var_positions = self._var_positions[:cut + 1]
            self._populate_moves_panel()
            self.after(0, lambda c=cut: self._go(c))
        else:
            cut = self._idx
            if cut >= len(self._moves):
                return   # já está no final — nada a apagar
            # Remover lances
            self._moves     = self._moves[:cut]
            self._positions = self._positions[:cut + 1]
            # Limpar comentários e variantes que referenciam posições removidas
            self._comments  = {k: v for k, v in self._comments.items()  if k < cut}
            self._variants  = {k: v for k, v in self._variants.items()  if k < cut}
            vcomms = getattr(self, '_var_comments', {})
            self._var_comments = {k: v for k, v in vcomms.items() if k[0] < cut}
            self._analysis_errors = {k: v for k, v in self._analysis_errors.items()
                                     if k <= cut}
            self._populate_moves_panel()
            self._highlight_move(self._idx)
            self._update()

    def _apagar_variante_selecionada(self):
        """Remove a última variante clicada pelo usuário."""
        key = getattr(self, '_last_var_key', None)
        if key is None:
            tk.messagebox.showinfo("Apagar variante",
                                   "Clique em uma variante antes de apagar.")
            return
        idx, vi = key
        vlist = self._variants.get(idx, [])
        if vi < len(vlist):
            del vlist[vi]
            if not vlist:
                del self._variants[idx]
            self._last_var_key = None
            # Limpar comentários de variante associados
            vcomms = getattr(self, '_var_comments', {})
            to_del = [k for k in vcomms if k[0] == idx and k[1] == vi]
            for k in to_del:
                del vcomms[k]
            self._editing_var_cmt = None
            self._populate_moves_panel()
            self._highlight_move(self._idx)

    def _apagar_todos_comentarios(self):
        """Apaga todos os comentários, variantes e anotações de análise."""
        if not tk.messagebox.askyesno(
                "Apagar tudo",
                "Apagar TODOS os comentários, variantes e anotações?\n"
                "Esta ação não pode ser desfeita."):
            return
        self._intro        = ''
        self._comments     = {}
        self._variants     = {}
        self._var_comments = {}
        self._analysis_errors  = {}
        self._analysis_scores  = {}
        self._editing_var_cmt  = None
        self._last_var_key     = None
        self._comment_box.delete('1.0', 'end')
        self._cmt_lbl.config(text='')
        self._populate_moves_panel()
        self._highlight_move(self._idx)

    def _presave_comment(self):
        """Salva o comentário atual na memória sem gravar no banco."""
        txt = self._comment_box.get('1.0', 'end').strip()
        if self._editing_var_cmt is not None:
            key = self._editing_var_cmt
            vcomms = getattr(self, '_var_comments', {})
            if txt:
                vcomms[key] = txt
            else:
                vcomms.pop(key, None)
            self._var_comments = vcomms
            return
        idx = self._idx
        if idx == 0:
            self._intro = txt
        else:
            if txt:
                self._comments[idx - 1] = txt
            else:
                self._comments.pop(idx - 1, None)

    def _click_comment(self, comment_idx):
        """Clique em comentário no painel: abre para edição.
        comment_idx: -1 = intro, >=0 = chave em self._comments"""
        self._editing_var_cmt = None
        self._presave_comment()
        if comment_idx == -1:
            self._idx = 0
            text = self._intro
            label = 'Intro'
        else:
            self._idx = comment_idx + 1
            text = self._comments.get(comment_idx, '')
            mn = (comment_idx + 2) // 2
            dots = '.' if (comment_idx + 1) % 2 == 1 else '...'
            label = 'após {}{}'.format(mn, dots)
        self._populate_moves_panel()
        self._idx = comment_idx + 1 if comment_idx >= 0 else 0
        self._update()
        self._comment_box.delete('1.0', 'end')
        if text:
            self._comment_box.insert('1.0', text)
        if hasattr(self, '_cmt_lbl'):
            self._cmt_lbl.config(text=label)
        self._comment_box.focus_set()
        self._set_status("Clique em 💾 Salvar para gravar no banco.")

    def _insert_before(self):
        idx = self._idx
        if idx == 0:
            self._set_status("Selecione um lance primeiro.", error=True); return
        txt = self._get_typed_comment()
        if not txt:
            self._set_status("Digite um comentario.", error=True); return
        if idx == 1:
            self._intro = txt
        else:
            self._comments[idx - 2] = txt
        self._populate_moves_panel()
        self._idx = idx
        self._update()
        self._set_status("Comentario inserido antes do lance {}.".format((idx+1)//2))

    def _insert_after(self):
        idx = self._idx
        if idx == 0:
            self._set_status("Selecione um lance primeiro.", error=True); return
        txt = self._get_typed_comment()
        if not txt:
            self._set_status("Digite um comentario.", error=True); return
        self._comments[idx - 1] = txt
        self._populate_moves_panel()
        self._idx = idx
        self._update()
        mn = (idx + 1) // 2
        dots = '.' if idx % 2 == 1 else '...'
        self._set_status("Comentario inserido apos lance {}{}.".format(mn, dots))

    def _delete_comment(self):
        idx = self._idx
        if idx == 0:
            self._intro = ''
        else:
            self._comments.pop(idx - 1, None)
        self._comment_box.delete('1.0', 'end')
        self._populate_moves_panel()
        self._idx = idx
        self._update()
        self._do_save_pgn()
        self._set_status("Comentário removido.")

    def _do_save_pgn(self):
        pgn = self._build_edited_pgn()
        if hasattr(self, '_on_save_callback') and self._on_save_callback:
            self._on_save_callback(pgn)
            self._set_status('Partida salva no banco de dados.')
            return
        app = self._app
        if hasattr(app, 'result_box'):
            app.result_box.config(state='normal')
            app.result_box.delete('1.0', 'end')
            app.result_box.insert('1.0', pgn)
            app.result_box.config(state='disabled')
            app._last_intro         = self._intro
            app._last_move_comments = dict(self._comments)
            app._last_variants      = {k: [list(v) for v in vs]
                                       for k, vs in self._variants.items()}

    def _build_edited_pgn(self):
        headers  = self._headers
        moves    = self._moves
        comments = self._comments
        variants = self._variants
        intro    = self._intro
        vcomms   = getattr(self, '_var_comments', {})

        pgn_lines = []
        for k, v in headers.items():
            pgn_lines.append('[{} "{}"]'.format(k, v))
        pgn_lines.append('')

        if intro:
            pgn_lines.append(_wrap('{' + intro + '}'))

        total_hm = len(moves)
        parts    = []
        move_num = 1
        white    = True

        for idx, san in enumerate(moves):
            if white:
                parts.append('{}.'.format(move_num))
            parts.append(san)

            if idx in comments:
                parts.append('{' + comments[idx] + '}')
                if white and idx + 1 < total_hm:
                    parts.append('{}...'.format(move_num))

            if idx in variants:
                for vi, var_sans in enumerate(variants[idx]):
                    if not var_sans:
                        continue
                    var_parts = []
                    var_mn    = move_num
                    var_white = white
                    first     = True
                    vc_intro  = vcomms.get((idx, vi, -1), '')
                    if vc_intro:
                        if vc_intro.startswith('('):
                            var_parts.append(vc_intro)
                        else:
                            var_parts.append('{' + vc_intro + '}')
                    for mi, vsan in enumerate(var_sans):
                        if var_white or first:
                            dots = '.' if var_white else '...'
                            var_parts.append('{}{}'.format(var_mn, dots))
                            first = False
                        var_parts.append(vsan)
                        vc = vcomms.get((idx, vi, mi), '')
                        if vc:
                            if vc.startswith('('):
                                var_parts.append(vc)
                            else:
                                var_parts.append('{' + vc + '}')
                            if var_white and mi + 1 < len(var_sans):
                                var_parts.append('{}...'.format(var_mn))
                        if not var_white:
                            var_mn += 1
                        var_white = not var_white
                    parts.append('(' + ' '.join(var_parts) + ')')
                if white and idx + 1 < total_hm and idx not in comments:
                    parts.append('{}...'.format(move_num))

            if not white:
                move_num += 1
            white = not white

        result = headers.get('Result', '*')
        parts.append(result)
        pgn_lines.append(_reflow(' '.join(parts)))
        return '\n'.join(pgn_lines)

    def _save_comment_to_pgn(self):
        """Pré-salva o comentário atual e grava a partida no banco de dados."""
        self._presave_comment()
        self._populate_moves_panel()
        self._idx = self._idx
        self._do_save_pgn()
        self._set_status("Partida salva no banco de dados.")

    def _copy_edited_pgn(self):
        pgn = self._build_edited_pgn()
        self.clipboard_clear()
        self.clipboard_append(pgn)
        self._set_status("PGN copiado!")

    def _set_status(self, msg, error=False):
        color = '#B91C1C' if error else ACCENT_BLUE
        self._edit_status_msg.config(text=msg, fg=color)
        self.after(4000, lambda: self._edit_status_msg.config(text='', fg=TEXT_DIM))

    # ── NAG Picker ───────────────────────────────────────────────────────────

    # Tabela NAG: (código, símbolo, descrição)
    NAG_TABLE = [
        # Avaliação de lances
        (1,  '!',   'Bom lance'),
        (2,  '?',   'Erro'),
        (3,  '!!',  'Lance brilhante'),
        (4,  '??',  'Erro grave'),
        (5,  '!?',  'Lance interessante'),
        (6,  '?!',  'Lance duvidoso'),
        # Avaliação de posição
        (10, '=',   'Posição igualada'),
        (11, '∞',   'Posição pouco clara'),
        (13, '⊕',   'Brancas com pequena vantagem'),
        (14, '+=',  'Brancas com vantagem'),
        (15, '+/-', 'Brancas com vantagem decisiva'),
        (16, '+-',  'Brancas vencem'),
        (17, '-+',  'Pretas vencem'),
        (18, '-/+', 'Pretas com vantagem decisiva'),
        (19, '=+',  'Pretas com vantagem'),
        # Situações de jogo
        (22, '⊙',   'Zugzwang'),
        (32, '⟳',   'Com desenvolvimento'),
        (36, '→',   'Com ataque'),
        (40, '↑',   'Com iniciativa'),
        (44, '⇆',   'Com compensação'),
        (132,'⇄',   'Contrajogo'),
        (138,'○',   'Com ideia'),
        (140,'△',   'Brancas melhor'),
        (142,'□',   'Movimento único'),
        (146,'N',   'Novidade'),
    ]

    def _open_nag_picker(self):
        """Abre janela de seleção de NAG."""
        idx = self._idx
        if idx == 0:
            self._set_status("Selecione um lance primeiro.", error=True)
            return

        win = tk.Toplevel(self)
        win.title("Selecionar NAG")
        win.configure(bg=BG)
        win.resizable(False, False)
        win.transient(self)
        win.grab_set()

        # Cabeçalho
        hdr = tk.Frame(win, bg='#4a3a00', bd=1, relief='raised')
        hdr.pack(fill='x')
        mn   = (idx + 1) // 2
        dots = '.' if idx % 2 == 1 else '...'
        tk.Label(hdr,
                 text="NAG para lance {}{}  —  clique para inserir no campo".format(mn, dots),
                 font=FONT_H, bg='#4a3a00', fg='#E37400'
                 ).pack(side='left', padx=8, pady=5)

        # Grid de botões NAG
        grid = tk.Frame(win, bg=BG, padx=10, pady=8)
        grid.pack(fill='both', expand=True)

        per_row = 4
        for i, (code, sym, desc) in enumerate(self.NAG_TABLE):
            row_f = i // per_row
            col_f = i %  per_row

            cell = tk.Frame(grid, bg=BG, padx=3, pady=3)
            cell.grid(row=row_f, column=col_f, sticky='nsew', padx=2, pady=2)

            nag_str = '$' + str(code)

            def _click(s=sym, n=nag_str, w=win):
                self._insert_nag(s, n)
                w.destroy()

            tk.Button(cell,
                      text="{}\n{}".format(sym, desc),
                      font=('Segoe UI Symbol', 9),
                      bg='#FFFDE7', fg='#3a2a00',
                      activebackground='#FFD700',
                      relief='raised', bd=2, cursor='hand2',
                      width=14, height=2,
                      command=_click
                      ).pack(fill='both', expand=True)

        # Botão cancelar
        tk.Button(win, text="Cancelar", font=FONT_UI,
                  bg=BTN_FACE, relief='raised', bd=2, cursor='hand2',
                  command=win.destroy
                  ).pack(pady=(0, 8))

    def _insert_nag(self, symbol, nag_pgn):
        """Insere NAG após o lance atual (símbolo no comentário, $N no PGN)."""
        idx = self._idx
        if idx == 0:
            return
        current = self._comment_box.get('1.0', 'end').strip()
        self._comment_box.delete('1.0', 'end')
        self._comment_box.insert('1.0', (symbol + ' ' + current).strip())
        existing = self._comments.get(idx - 1, '')
        existing_clean = re.sub(r'\$\d+\s*', '', existing).strip()
        self._comments[idx - 1] = (nag_pgn + ' ' + existing_clean).strip()
        self._populate_moves_panel()
        self._idx = idx
        self._highlight_move(idx)
        self._set_status("NAG {} ({}) inserido.".format(symbol, nag_pgn))

    # ── Diagrama ──────────────────────────────────────────────────────────────

    def _insert_diagram(self):
        """Insere marcador [D] no comentário do lance atual para gerar diagrama no PDF."""
        idx = self._idx
        if idx == 0:
            self._set_status("Selecione um lance primeiro.", error=True)
            return
        existing = self._comments.get(idx - 1, '')
        if '[D]' in existing:
            self._set_status("Diagrama já marcado neste lance.", error=True)
            return
        self._comments[idx - 1] = (existing + ' [D]').strip()
        self._populate_moves_panel()
        self._idx = idx
        self._highlight_move(idx)
        self._set_status("Diagrama marcado no lance {}.".format(idx))

    # ── Exportar PDF estilo livro ─────────────────────────────────────────────

    def _export_pdf(self):
        """Exporta a partida como PDF estilo livro com diagramas."""
        import os, sys

        # Verifica/instala reportlab automaticamente
        try:
            import reportlab
        except ImportError:
            resp = messagebox.askyesno(
                "Dependência necessária",
                "A biblioteca 'reportlab' não está instalada.\n\n"
                "Deseja instalar agora? (requer conexão com a internet)\n"
                "Isso levará alguns segundos.")
            if not resp:
                return
            import subprocess
            self._set_status("Instalando reportlab...")
            self.update()
            try:
                subprocess.check_call(
                    [sys.executable, '-m', 'pip', 'install', 'reportlab'],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self._set_status("reportlab instalado!")
            except Exception as e:
                messagebox.showerror("Erro na instalação",
                    "Não foi possível instalar o reportlab automaticamente.\n\n"
                    "Instale manualmente com:\n  pip install reportlab\n\n"
                    "Erro: {}".format(e))
                return

        # Verifica fonte Chess Alpha
        script_dir  = os.path.dirname(os.path.abspath(sys.argv[0]))
        alpha_local = os.path.join(script_dir, 'Alpha.ttf')
        if not os.path.isfile(alpha_local):
            messagebox.showinfo(
                "Fonte Chess Alpha",
                "Para diagramas com qualidade profissional, coloque o arquivo\n"
                "Alpha.ttf na mesma pasta do programa:\n\n"
                "{}\n\n"
                "O PDF será gerado assim mesmo com diagrama alternativo.".format(
                    script_dir))

        path = filedialog.asksaveasfilename(
            title="Salvar PDF",
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf"), ("Todos", "*.*")])
        if not path:
            return
        self._set_status("Gerando PDF...")
        self.update()
        try:
            self._generate_pdf(path)
            self._set_status("PDF exportado com sucesso!")
            messagebox.showinfo("PDF Exportado",
                "Arquivo salvo em:\n{}".format(path))
        except Exception as e:
            messagebox.showerror("Erro ao exportar PDF", str(e))

    def _generate_pdf(self, path):
        """PDF estilo livro: 2 colunas desde o topo, cabeçalho na col esquerda, PGN flui naturalmente."""
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import cm
        from reportlab.lib import colors
        from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame,
                                        FrameBreak, Paragraph, Spacer,
                                        KeepTogether, HRFlowable)
        from reportlab.platypus.flowables import Flowable
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER, TA_LEFT
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        import os, sys

        # ── Fontes ───────────────────────────────────────────────────────
        font_dir = '/usr/share/fonts/truetype/dejavu'
        try:
            pdfmetrics.registerFont(TTFont('DvSr',  os.path.join(font_dir,'DejaVuSerif.ttf')))
            pdfmetrics.registerFont(TTFont('DvSrB', os.path.join(font_dir,'DejaVuSerif-Bold.ttf')))
            pdfmetrics.registerFont(TTFont('DvSrI', os.path.join(font_dir,'DejaVuSerif-Italic.ttf')))
            F_BODY = 'DvSr'; F_BOLD = 'DvSrB'; F_ITAL = 'DvSrI'
        except Exception:
            F_BODY = 'Times-Roman'; F_BOLD = 'Times-Bold'; F_ITAL = 'Times-Italic'

        script_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        alpha_candidates = [
            os.path.join(script_dir, 'Alpha.ttf'),
            os.path.join(script_dir, 'alpha.ttf'),
            '/mnt/user-data/uploads/1777765682329_Alpha.ttf',
        ]
        alpha_path = next((p for p in alpha_candidates if os.path.isfile(p)), None)
        try:
            pdfmetrics.registerFont(TTFont('ChessAlpha', alpha_path))
            has_alpha = True
        except Exception:
            has_alpha = False

        # Tenta fonte com glifos Unicode de xadrez (Segoe UI Symbol no Windows)
        sym_candidates = [
            r'C:\Windows\Fonts\seguisym.ttf',
            r'C:\Windows\Fonts\seguisb.ttf',
            os.path.join(script_dir, 'seguisym.ttf'),
        ]
        sym_path = next((p for p in sym_candidates if os.path.isfile(p)), None)
        try:
            pdfmetrics.registerFont(TTFont('ChessSym', sym_path))
            PIECE_FONT = 'ChessSym'
        except Exception:
            PIECE_FONT = None

        # ── Mapeamento Chess Alpha ────────────────────────────────────────
        ALPHA = {
            None: (None,   0xF02B),
            'K':  (0xF06B, 0xF04B),  'Q':  (0xF071, 0xF051),
            'R':  (0xF072, 0xF052),  'B':  (0xF062, 0xF042),
            'N':  (0xF068, 0xF048),  'P':  (0xF070, 0xF050),
            'k':  (0xF06C, 0xF04C),  'q':  (0xF077, 0xF057),
            'r':  (0xF074, 0xF054),  'b':  (0xF06E, 0xF04E),
            'n':  (0xF06A, 0xF04A),  'p':  (0xF06F, 0xF04F),
        }

        # ── Dimensões ────────────────────────────────────────────────────
        PAGE_W, PAGE_H = A4
        M_SIDE = 1.8 * cm
        M_TOP  = 1.8 * cm
        M_BOT  = 1.8 * cm
        GAP    = 0.6 * cm
        COL_W  = (PAGE_W - 2*M_SIDE - GAP) / 2
        COL_H  = PAGE_H - M_TOP - M_BOT
        SQ     = 26   # tamanho da casa (25% menor que 34)

        # ── Estilos ───────────────────────────────────────────────────────
        def S(name, **kw):
            base = dict(fontName=F_BODY, fontSize=11.5, leading=15.5,
                        alignment=TA_JUSTIFY, spaceAfter=0, spaceBefore=0)
            base.update(kw)
            return ParagraphStyle(name, **base)

        sEvent   = S('Ev', fontName=F_BODY,  fontSize=10,  leading=13,
                     alignment=TA_CENTER, textColor=colors.HexColor('#555555'))
        sOpening = S('Op', fontName=F_ITAL,  fontSize=10,  leading=13,
                     alignment=TA_CENTER, textColor=colors.HexColor('#555555'))
        sWhite   = S('Wh', fontName=F_BOLD,  fontSize=14,  leading=17,
                     alignment=TA_CENTER, spaceAfter=1)
        sBlack   = S('Bl', fontName=F_BOLD,  fontSize=14,  leading=17,
                     alignment=TA_CENTER, spaceAfter=3)
        sDate    = S('Dt', fontName=F_ITAL,  fontSize=9.5, leading=12,
                     alignment=TA_CENTER, textColor=colors.HexColor('#666666'), spaceAfter=5)
        sIntro   = S('In', fontName=F_ITAL,  fontSize=11,  leading=15,
                     textColor=colors.HexColor('#222244'), spaceAfter=5)
        sMoves   = S('Mo', fontName=F_BOLD,  fontSize=12,  leading=16,
                     alignment=TA_LEFT, spaceAfter=1, spaceBefore=2)
        sComment = S('Co', fontName=F_ITAL,  fontSize=11,  leading=15,
                     textColor=colors.HexColor('#0D47A1'),
                     leftIndent=3, rightIndent=3, spaceAfter=2, spaceBefore=1)
        sVariant = S('Va', fontName=F_ITAL,  fontSize=12,  leading=16,
                     textColor=colors.HexColor('#1B5E20'), leftIndent=10, spaceAfter=1)
        sCaption = S('Ca', fontName=F_ITAL,  fontSize=9.5, leading=12,
                     alignment=TA_CENTER, textColor=colors.HexColor('#444444'), spaceAfter=3)
        sResult  = S('Re', fontName=F_BOLD,  fontSize=13,  leading=17,
                     alignment=TA_CENTER, spaceBefore=6)

        # ── Diagrama Chess Alpha ──────────────────────────────────────────
        class AlphaDiagram(Flowable):
            def __init__(self, board, sq=SQ, alpha_map=None, font_name='ChessAlpha'):
                super().__init__()
                self.board=board; self.sq=sq
                self.alpha_map=alpha_map; self.font_name=font_name
                self.width=sq*8+16; self.height=sq*8+16
            def draw(self):
                c=self.canv; sq=self.sq; ox=12; oy=7
                c.setStrokeColor(colors.black)
                c.setLineWidth(1.5); c.rect(ox-1,oy-1,sq*8+2,sq*8+2)
                c.setLineWidth(0.4); c.rect(ox-2,oy-2,sq*8+4,sq*8+4)
                for r in range(8):
                    for col in range(8):
                        dark=(r+col)%2==1
                        piece=self.board.get((col,r))
                        x=ox+col*sq; y=oy+(7-r)*sq
                        cp_pair=self.alpha_map.get(piece,self.alpha_map[None])
                        cp=cp_pair[1] if dark else cp_pair[0]
                        if cp is None:
                            c.setFillColor(colors.white)
                            c.setStrokeColor(colors.black); c.setLineWidth(0.25)
                            c.rect(x,y,sq,sq,fill=1,stroke=1)
                        else:
                            c.setFont(self.font_name,sq)
                            c.setFillColor(colors.black)
                            c.drawString(x,y+sq*0.05,chr(cp))
                            c.setStrokeColor(colors.black); c.setLineWidth(0.25)
                            c.setFillColor(colors.transparent)
                            c.rect(x,y,sq,sq,fill=0,stroke=1)
                c.setFont('Helvetica',5.5); c.setFillColor(colors.black)
                for i in range(8):
                    c.drawCentredString(ox+i*sq+sq/2,oy-6,chr(ord('a')+i))
                    c.drawRightString(ox-3,oy+(7-i)*sq+sq/2-2,str(i+1))

        # ── Diagrama fallback ─────────────────────────────────────────────
        class HatchDiagram(Flowable):
            PIECE_UNI={'K':'♔','Q':'♕','R':'♖','B':'♗','N':'♘','P':'♙',
                       'k':'♚','q':'♛','r':'♜','b':'♝','n':'♞','p':'♟'}
            def __init__(self, board, sq=20, piece_font=None):
                super().__init__(); self.board=board; self.sq=sq
                self.piece_font=piece_font
                self.width=sq*8+14; self.height=sq*8+14
            def draw(self):
                c=self.canv; sq=self.sq; ox=8; oy=6
                c.setStrokeColor(colors.black); c.setLineWidth(1.5)
                c.rect(ox-1,oy-1,sq*8+2,sq*8+2)
                for r in range(8):
                    for col in range(8):
                        x=ox+col*sq; y=oy+(7-r)*sq; dark=(r+col)%2==1
                        c.setFillColor(colors.HexColor('#B58863') if dark else colors.HexColor('#F0D9B5'))
                        c.setStrokeColor(colors.HexColor('#888888'))
                        c.setLineWidth(0.2); c.rect(x,y,sq,sq,fill=1,stroke=1)
                        piece=self.board.get((col,r))
                        if not piece: continue
                        sym=self.PIECE_UNI.get(piece.lower(),piece)
                        is_wp=piece.isupper()
                        cx=x+sq/2; cy=y+sq*0.1
                        if self.piece_font:
                            fs=sq*0.72
                            c.setFont(self.piece_font,fs)
                            outline_c=colors.HexColor('#111111') if is_wp else colors.HexColor('#CCCCCC')
                            fill_c=colors.white if is_wp else colors.HexColor('#111111')
                            c.setFillColor(outline_c)
                            for dx,dy in ((1.2,1.2),(1.2,-1.2),(-1.2,1.2),(-1.2,-1.2),
                                          (1.2,0),(-1.2,0),(0,1.2),(0,-1.2)):
                                c.drawCentredString(cx+dx,cy+dy,sym)
                            c.setFillColor(fill_c)
                            c.drawCentredString(cx,cy,sym)
                        else:
                            letter=piece.upper(); fs2=sq*0.5
                            c.setFont('Helvetica-Bold',fs2)
                            c.setFillColor(colors.black)
                            c.drawCentredString(cx+0.5,cy-0.5,letter)
                            c.setFillColor(colors.white if is_wp else colors.HexColor('#222222'))
                            c.drawCentredString(cx,cy,letter)
                c.setFont('Helvetica',5.5); c.setFillColor(colors.black)
                for i in range(8):
                    c.drawCentredString(ox+i*sq+sq/2,oy-6,chr(ord('a')+i))
                    c.drawRightString(ox-3,oy+(7-i)*sq+sq/2-2,str(i+1))

        def make_diagram(board):
            if has_alpha:
                return AlphaDiagram(board,sq=SQ,alpha_map=ALPHA,font_name='ChessAlpha')
            return HatchDiagram(board,sq=20,piece_font=PIECE_FONT)

        # ── NAG ───────────────────────────────────────────────────────────
        NAG_SYM = {
            '$1':'!','$2':'?','$3':'!!','$4':'??','$5':'!?','$6':'?!',
            '$10':'=','$11':'∞','$14':'+=','$15':'+/-','$16':'+-',
            '$17':'-+','$19':'=+',
        }

        def process_comment(txt):
            import html
            txt = txt.replace('[D]','').strip()
            for k,v in NAG_SYM.items():
                txt = txt.replace(k,'<b>{}</b>'.format(v))
            return ''.join(
                p if (p.startswith('<b>') and p.endswith('</b>'))
                else html.escape(p)
                for p in re.split(r'(<b>.*?</b>)',txt))

        _FIG = {'K':'♔','Q':'♕','R':'♖','B':'♗','N':'♘'}
        def san_to_fig(san):
            if not san or not PIECE_FONT or san[0] not in _FIG: return san
            return '<font name="{}">{}</font>{}'.format(PIECE_FONT, _FIG[san[0]], san[1:])

        def format_vcmt(text):
            import html as _html2
            if not text: return ''
            result = []
            i = 0
            n = len(text)
            while i < n:
                ch = text[i]
                if ch == '(':
                    depth = 1; j = i + 1
                    while j < n and depth > 0:
                        if text[j] == '(': depth += 1
                        elif text[j] == ')': depth -= 1
                        j += 1
                    sv = text[i+1:j-1].strip().replace('{','').replace('}','')
                    if sv:
                        result.append('<font color="#B71C1C">{}</font>'.format(_html2.escape(sv)))
                    i = j if j > i else i + 1
                elif ch in '{}':
                    i += 1
                elif ch == ')':
                    i += 1  # ) avulso — descarta sem travar
                else:
                    j = i
                    while j < n and text[j] not in '(){}':
                        j += 1
                    plain = text[i:j].strip()
                    if plain:
                        result.append(_html2.escape(plain))
                    i = j if j > i else i + 1
            return ' '.join(r for r in result if r)

        # ── Dados da partida ──────────────────────────────────────────────
        headers      = self._headers
        moves        = self._moves
        comments     = self._comments
        variants     = self._variants
        var_comments = getattr(self, '_var_comments', {})
        intro    = self._intro
        white    = headers.get('White','?')
        black    = headers.get('Black','?')
        event    = headers.get('Event','')
        date     = headers.get('Date','')
        result   = headers.get('Result','*')
        opening  = headers.get('Opening','') or headers.get('ECO','')

        # Posição inicial não-padrão
        fen_hdr = headers.get('FEN','').strip()
        is_custom_start = bool(fen_hdr and fen_hdr != INIT_FEN)

        # Auto-diagrama: só se não há [D] manual e partida tem ≥20 lances
        has_manual_diag = any('[D]' in c for c in comments.values())
        auto_diag_at = set()
        if not has_manual_diag and len(moves) >= 20:
            n_auto = len(moves) // 20
            for seg in range(n_auto):
                s0 = seg * 20
                s1 = min(s0 + 20, len(moves))
                best_i, best_l = s0 + 15, -1   # default: 3/4 do segmento
                for mi in range(s0, s1):
                    cl = len(comments.get(mi, ''))
                    if cl > best_l:
                        best_l = cl; best_i = mi
                best_i = max(best_i, s0 + 10)  # nunca antes do 11º lance do segmento
                auto_diag_at.add(best_i)

        # ── Story completo — tudo flui nas 2 colunas ──────────────────────
        story = []

        # Cabeçalho (vai para coluna esquerda, PGN continua na direita)
        if event:    story.append(Paragraph(event,   sEvent))
        if opening:  story.append(Paragraph(opening, sOpening))
        story.append(Spacer(1, 4))
        story.append(Paragraph(white, sWhite))
        story.append(Paragraph(black, sBlack))
        story.append(HRFlowable(width='95%', thickness=1,
                                color=colors.black, spaceAfter=3))
        if date and date != '????.??.??':
            story.append(Paragraph(date, sDate))
        else:
            story.append(Spacer(1, 3))
        if intro:
            story.append(Paragraph(process_comment(intro), sIntro))
        story.append(Spacer(1, 5))

        # Diagrama da posição inicial (quando a partida não começa da posição padrão)
        if is_custom_start:
            try:
                sb, _, _, _ = fen_to_board(fen_hdr)
                diag = make_diagram(sb)
                pad  = max(0, (COL_W - diag.width) / 2)
                story.append(KeepTogether([
                    Spacer(pad, 1), diag,
                    Spacer(1, 3),
                    Paragraph('Posição inicial', sCaption),
                    Spacer(1, 6),
                ]))
            except Exception:
                pass

        # ── Lances ────────────────────────────────────────────────────────
        move_num  = 1
        move_toks = []

        def flush_moves():
            if move_toks:
                story.append(Paragraph(' '.join(move_toks), sMoves))
                move_toks.clear()

        for idx, san in enumerate(moves):
            is_white  = (idx % 2 == 0)
            cmt       = comments.get(idx,'')
            has_diag  = '[D]' in cmt or idx in auto_diag_at
            cmt_clean = process_comment(cmt)

            san_f = san_to_fig(san)
            move_toks.append('{}.{}'.format(move_num,san_f) if is_white else san_f)

            # Variantes — sem () delimitadores, cores por nível
            _var_paragraphs = []
            if idx in variants:
                for vi, vsans in enumerate(variants[idx]):
                    if not vsans: continue
                    vp=[]; vm=move_num; vw=is_white; vf=True
                    vc_intro = var_comments.get((idx, vi, -1), '')
                    if vc_intro:
                        vp.append(format_vcmt(vc_intro))
                    for mi, vs in enumerate(vsans):
                        vs_f = san_to_fig(vs)
                        if vw or vf:
                            vp.append('{}{} {}'.format(vm,'.' if vw else '...',vs_f)); vf=False
                        else:
                            vp.append(vs_f)
                        vc = var_comments.get((idx, vi, mi), '')
                        if vc:
                            vp.append(format_vcmt(vc))
                        if not vw: vm+=1
                        vw=not vw
                    if vp:
                        _var_paragraphs.append(' '.join(vp))

            # Diagrama
            if has_diag and idx+1 < len(self._positions):
                flush_moves()
                board_now = self._positions[idx+1]
                mn_str = '{}.{}'.format(move_num,san) if is_white \
                         else '{}...{}'.format(move_num,san)
                diag = make_diagram(board_now)
                pad  = max(0,(COL_W - diag.width)/2)
                story.append(Spacer(1,5))
                story.append(KeepTogether([
                    Spacer(pad,1), diag,
                    Spacer(1,3),
                    Paragraph('Diagrama após {}'.format(mn_str), sCaption),
                    Spacer(1,6),
                ]))

            if cmt_clean:
                flush_moves()
                story.append(Paragraph(cmt_clean, sComment))
                if is_white: move_toks.append('{}...'.format(move_num))

            if _var_paragraphs:
                flush_moves()
                for vpar in _var_paragraphs:
                    story.append(Paragraph(vpar, sVariant))
                if is_white: move_toks.append('{}...'.format(move_num))

            if not is_white: move_num += 1

        flush_moves()
        story.append(Spacer(1,6))
        story.append(Paragraph(result, sResult))

        # ── BaseDocTemplate — 2 colunas em todas as páginas ───────────────
        def on_page(canvas, doc):
            canvas.saveState()
            canvas.setFont('Helvetica', 7)
            canvas.setFillColor(colors.HexColor('#888888'))
            canvas.drawCentredString(PAGE_W/2, M_BOT*0.4, str(doc.page))
            canvas.restoreState()

        doc = BaseDocTemplate(
            path, pagesize=A4,
            leftMargin=M_SIDE, rightMargin=M_SIDE,
            topMargin=M_TOP,   bottomMargin=M_BOT,
            title='{} vs {}'.format(white, black),
            author='PGN Comment Merger')

        # Dois frames por página — sem frame "full", tudo em 2 colunas
        def make_page_template(doc):
            col_h = PAGE_H - M_TOP - M_BOT
            f_left  = Frame(M_SIDE,           M_BOT, COL_W, col_h,
                            id='left',  leftPadding=0, rightPadding=0,
                            topPadding=0, bottomPadding=0)
            f_right = Frame(M_SIDE+COL_W+GAP, M_BOT, COL_W, col_h,
                            id='right', leftPadding=0, rightPadding=0,
                            topPadding=0, bottomPadding=0)
            return PageTemplate(id='twocol', frames=[f_left, f_right], onPage=on_page)

        doc.addPageTemplates([make_page_template(doc)])
        doc.build(story)


    # ── modo criação de variantes ─────────────────────────────────────────────

    def _refresh_board_interactive(self):
        if self._var_active:
            board = self._var_positions[self._var_idx]
            side  = 'w' if (self._var_origin + self._var_idx) % 2 == 0 else 'b'
        else:
            board = self._positions[self._idx]
            side  = 'w' if self._idx % 2 == 0 else 'b'
        self._board_w.set_position(board, interactive=True, side=side)

    def _on_board_move(self, frm, to):
        if self._var_active:
            board    = dict(self._var_positions[self._var_idx])
            side     = 'w' if (self._var_origin + self._var_idx) % 2 == 0 else 'b'
            origin   = self._var_origin
            base_var = self._var_moves[:self._var_idx]
        else:
            board    = dict(self._positions[self._idx])
            side     = 'w' if self._idx % 2 == 0 else 'b'
            origin   = self._idx
            base_var = []

        san = self._coords_to_san(board, frm, to, side)
        if san is None:
            self._set_status("Lance invalido.", error=True)
            self._refresh_board_interactive()
            return

        try:
            new_board, _, _ = apply_san(board, san, side, 'KQkq', '-')
        except Exception:
            self._set_status("Lance invalido.", error=True)
            self._refresh_board_interactive()
            return

        new_var_moves = base_var + [san]

        key = origin
        existing = self._variants.get(key, [])

        matched = -1
        for vi, vsans in enumerate(existing):
            if vsans[:len(new_var_moves)-1] == new_var_moves[:-1]:
                matched = vi
                break

        if matched >= 0:
            if len(existing[matched]) < len(new_var_moves):
                existing[matched] = new_var_moves
            self._variants[key] = existing
            vi_used = matched
        else:
            existing.append(new_var_moves)
            self._variants[key] = existing
            vi_used = len(existing) - 1

        var_positions = [dict(self._positions[origin])]
        b2, s2, cast2, ep2 = dict(self._positions[origin]), \
            'w' if origin % 2 == 0 else 'b', 'KQkq', '-'
        for vsan in new_var_moves:
            try:
                b2, cast2, ep2 = apply_san(b2, vsan, s2, cast2, ep2)
                var_positions.append(dict(b2))
                s2 = 'b' if s2 == 'w' else 'w'
            except Exception:
                break

        self._var_active    = True
        self._var_moves     = new_var_moves
        self._var_positions = var_positions
        self._var_idx       = len(new_var_moves)
        self._var_origin    = origin

        self._populate_moves_panel()
        self._update_var()
        self._refresh_board_interactive()
        self._set_status("Variante: {}".format(' '.join(new_var_moves)))

        if self._sf_visible:
            if not self._analysis_running: self.after(100, self._sf_analyze)

    def _coords_to_san(self, board, frm, to, side):
        fc, fr = frm
        tc, tr = to
        piece = board.get(frm)
        if not piece:
            return None

        p = piece.upper()
        dest = _sq(tc, tr)
        is_cap = board.get(to) is not None

        if p == 'K' and abs(tc - fc) == 2:
            return 'O-O' if tc > fc else 'O-O-O'

        promo = ''
        if p == 'P' and (tr == 0 or tr == 7):
            promo = '=Q'

        if p == 'P':
            if is_cap or (board.get(to) is None and fc != tc):
                prefix = chr(ord('a') + fc)
                san = prefix + ('x' if is_cap else '') + dest + promo
            else:
                san = dest + promo
        else:
            same = [(c, r) for (c, r), pc in board.items()
                    if pc == piece and (c, r) != frm
                    and _can_reach(board, piece, c, r, tc, tr, '-', 'KQkq')]
            cap = 'x' if is_cap else ''
            if not same:
                san = p + cap + dest
            elif all(c != fc for c, r in same):
                san = p + chr(ord('a') + fc) + cap + dest
            elif all(r != fr for c, r in same):
                san = p + str(8 - fr) + cap + dest
            else:
                san = p + chr(ord('a') + fc) + str(8 - fr) + cap + dest

        if SAN_RE.match(san.rstrip('=Q').rstrip('+#')):
            return san
        return san

    def _click_move(self, tag):
        self._var_active = False
        if self._exit_var_btn_visible:
            self._exit_var_btn.pack_forget()
            self._exit_var_btn_visible = False
        self._idx = self._tag_to_idx[tag] + 1
        self._update()

    def _go(self, idx):
        if self._var_active:
            self._var_idx = max(0, min(idx, len(self._var_moves)))
            self._update_var()
            if self._var_idx > 0:
                mi     = self._var_idx - 1
                origin = self._var_origin
                cur_vi = self._var_vi
                for tag, (oi, vi, mii) in self._tag_to_var.items():
                    if oi == origin and vi == cur_vi and mii == mi:
                        self._highlight_var(tag)
                        break
            if self._sf_visible and not self._analysis_running:
                if not self._analysis_running: self.after(100, self._sf_analyze)
        else:
            self._idx = max(0, min(idx, len(self._moves)))
            self._update()

    def _first(self): self._go(0)
    def _last(self):
        if self._var_active: self._go(len(self._var_moves))
        else:                self._go(len(self._moves))
    def _prev(self):
        if self._var_active: self._go(self._var_idx - 1)
        else:                self._go(self._idx - 1)
    def _next(self):
        if self._var_active: self._go(self._var_idx + 1)
        else:                self._go(self._idx + 1)


# ── Aplicação principal ───────────────────────────────────────────────────────


import tkinter as tk
import os
from tkinter import messagebox, filedialog

class PGNDatabaseApp(tk.Tk):
    """Editor de banco de dados PGN."""

    # Cores — tema Chrome
    BG       = "#FFFFFF"
    BG2      = "#F1F3F4"
    BG3      = "#E8EAED"
    ACCENT   = "#1A73E8"
    ACCENT2  = "#1557B0"
    TEXT     = "#202124"
    TEXT_DIM = "#5F6368"
    BORDER   = "#DADCE0"
    SEL_BG   = "#D2E3FC"
    GOLD     = "#1A73E8"

    def __init__(self):
        super().__init__()
        self.title("PGN Database Editor")
        self.geometry("1400x820")
        self.minsize(900, 600)
        self.configure(bg=self.BG)

        # Estado
        self._games        = []    # lista de strings PGN
        self._filtered     = []    # índices filtrados
        self._selected_idx = None  # índice em _games da partida selecionada
        self._pgn_path     = None  # arquivo atual
        self._modified     = False
        self._viewer_win   = None  # janela do BoardViewer

        # Explorador de aberturas
        _ib, _is, _ic, _ie = fen_to_board(INIT_FEN)
        self._explorer_board    = dict(_ib)
        self._explorer_side     = _is
        self._explorer_castling = _ic
        self._explorer_ep       = _ie
        self._explorer_moves    = []
        self._explorer_pos      = None   # frozenset quando há filtro, None = sem filtro
        self._pos_cache         = {}     # game_idx → list[frozenset]
        self._moves_cache       = {}     # game_idx → list[san] (primeiros 30 lances)

        self._build_ui()
        self._update_title()
        self._explorer_reset()

    # ── Construção da UI ──────────────────────────────────────────────────

    def _build_ui(self):
        BG=self.BG; BG2=self.BG2; BG3=self.BG3
        ACCENT=self.ACCENT; TEXT=self.TEXT; TEXT_DIM=self.TEXT_DIM
        BORDER=self.BORDER

        # Menu
        menubar = tk.Menu(self, bg=BG2, fg=TEXT,
                          activebackground=ACCENT, activeforeground="#FFFFFF")
        self.config(menu=menubar)

        def submenu():
            return tk.Menu(menubar, tearoff=0, bg=BG, fg=TEXT,
                           activebackground=ACCENT, activeforeground="#FFFFFF")

        m_arq = submenu()
        menubar.add_cascade(label="Arquivo", menu=m_arq)
        m_arq.add_command(label="Abrir PGN...        Ctrl+O", command=self._abrir)
        m_arq.add_command(label="Importar (adicionar)...", command=self._importar)
        m_arq.add_separator()
        m_arq.add_command(label="Salvar              Ctrl+S", command=self._salvar)
        m_arq.add_command(label="Salvar como...      Ctrl+Shift+S", command=self._salvar_como)
        m_arq.add_separator()
        m_arq.add_command(label="Exportar selecionadas → PGN...", command=self._exportar_sel)
        m_arq.add_command(label="Exportar selecionadas → PDF...", command=self._exportar_pdf_sel)
        m_arq.add_separator()
        m_arq.add_command(label="Sair", command=self._sair)

        m_edit = submenu()
        menubar.add_cascade(label="Editar", menu=m_edit)
        m_edit.add_command(label="Nova partida",       command=self._nova_partida)
        m_edit.add_command(label="Duplicar partida",   command=self._duplicar)
        m_edit.add_separator()
        m_edit.add_command(label="Mover para cima     Alt+↑", command=self._mover_cima)
        m_edit.add_command(label="Mover para baixo    Alt+↓", command=self._mover_baixo)
        m_edit.add_separator()
        m_edit.add_command(label="Excluir selecionada Del",   command=self._excluir)
        m_edit.add_separator()
        m_edit.add_command(label="Selecionar todas    Ctrl+A", command=self._sel_todas)
        m_edit.add_separator()
        m_edit.add_command(label="Deduplicar banco...",        command=self._deduplicar)
        m_edit.add_command(label="Estatísticas do banco...",   command=self._mostrar_estatisticas)

        m_view = submenu()
        menubar.add_cascade(label="Visualizar", menu=m_view)
        m_view.add_command(label="Abrir no Editor     Enter",   command=self._abrir_editor)
        m_view.add_command(label="Informações da partida",      command=self._info_partida)

        # Atalhos de teclado
        self.bind("<Control-o>", lambda e: self._abrir())
        self.bind("<Control-s>", lambda e: self._salvar())
        self.bind("<Control-S>", lambda e: self._salvar_como())
        self.bind("<Control-a>", lambda e: self._sel_todas())
        self.bind("<Delete>",    lambda e: self._excluir())
        self.bind("<Return>",    lambda e: self._abrir_editor())
        self.bind("<Alt-Up>",    lambda e: self._mover_cima())
        self.bind("<Alt-Down>",  lambda e: self._mover_baixo())

        # ── Layout principal ──────────────────────────────────────────────
        # Toolbar
        tb = tk.Frame(self, bg=BG2, pady=4)
        tb.pack(fill="x")

        def tbtn(parent, text, cmd, accent=False, danger=False):
            bg = ACCENT if accent else ("#C5221F" if danger else BG3)
            fg = "#FFFFFF" if (accent or danger) else TEXT
            b = tk.Button(parent, text=text, command=cmd,
                          font=("Tahoma", 8), relief="flat",
                          bg=bg, fg=fg, activebackground=ACCENT,
                          activeforeground="#FFFFFF", bd=0, cursor="hand2",
                          padx=10, pady=4)
            b.pack(side="left", padx=2, pady=3)
            return b

        tbtn(tb, "📂 Abrir",          self._abrir,         accent=True)
        tbtn(tb, "⊕ Importar",        self._importar)
        tk.Frame(tb, bg=BORDER, width=1).pack(side="left", fill="y", padx=4, pady=4)
        tbtn(tb, "💾 Salvar",          self._salvar,        accent=True)
        tbtn(tb, "Salvar como...",     self._salvar_como)
        tk.Frame(tb, bg=BORDER, width=1).pack(side="left", fill="y", padx=4, pady=4)
        tbtn(tb, "▶ Editar",           self._abrir_editor,  accent=True)
        tk.Frame(tb, bg=BORDER, width=1).pack(side="left", fill="y", padx=4, pady=4)
        tbtn(tb, "↑ Mover",            self._mover_cima)
        tbtn(tb, "↓ Mover",            self._mover_baixo)
        tk.Frame(tb, bg=BORDER, width=1).pack(side="left", fill="y", padx=4, pady=4)
        tbtn(tb, "+ Nova",             self._nova_partida)
        tbtn(tb, "⧉ Duplicar",         self._duplicar)
        tbtn(tb, "✕ Excluir",          self._excluir,       danger=True)
        tk.Frame(tb, bg=BORDER, width=1).pack(side="left", fill="y", padx=4, pady=4)
        tbtn(tb, "⤓ Exportar seleção", self._exportar_sel)
        tbtn(tb, "⤓ PDF",              self._exportar_pdf_sel)
        tk.Frame(tb, bg=BORDER, width=1).pack(side="left", fill="y", padx=4, pady=4)
        tbtn(tb, "📊 Estatísticas",    self._mostrar_estatisticas)
        tbtn(tb, "⊘ Deduplicar",       self._deduplicar)

        # Contador de partidas
        self._lbl_count = tk.Label(tb, text="", font=("Tahoma",8,"bold"),
                                   bg=BG2, fg=TEXT)
        self._lbl_count.pack(side="right", padx=12)

        # ── Área central: filtro + lista + painel lateral ─────────────────
        main = tk.Frame(self, bg=BG)
        main.pack(fill="both", expand=True, padx=6, pady=4)

        # Painel esquerdo: filtro + lista
        left = tk.Frame(main, bg=BG)
        left.pack(side="left", fill="both", expand=True)

        # Barra de busca
        frm_busca = tk.Frame(left, bg=BG2, pady=6)
        frm_busca.pack(fill="x")

        tk.Label(frm_busca, text="🔍", font=("Tahoma",10),
                 bg=BG2, fg=TEXT_DIM).pack(side="left", padx=(8,2))
        self._busca_var = tk.StringVar()
        self._busca_var.trace_add("write", lambda *a: self._filtrar())
        entry_busca = tk.Entry(frm_busca, textvariable=self._busca_var,
                               font=("Tahoma",9), bg=BG, fg=TEXT,
                               insertbackground=TEXT, relief="solid", bd=1,
                               highlightthickness=1, highlightcolor=ACCENT)
        entry_busca.pack(side="left", fill="x", expand=True, padx=4)

        # Filtros rápidos
        self._filtro_campo = tk.StringVar(value="Todos")
        campos = ["Todos", "Brancas", "Pretas", "Evento", "Local",
                  "Anotador", "ECO", "Resultado", "Ano"]
        opt = tk.OptionMenu(frm_busca, self._filtro_campo, *campos,
                            command=lambda *a: self._filtrar())
        opt.config(bg=BG3, fg=TEXT, activebackground=ACCENT,
                   activeforeground="#FFFFFF", relief="flat", font=("Tahoma",8))
        opt["menu"].config(bg=BG, fg=TEXT, activebackground=ACCENT,
                           activeforeground="#FFFFFF")
        opt.pack(side="left", padx=4)

        tk.Button(frm_busca, text="✕", command=self._limpar_busca,
                  font=("Tahoma",8), bg=BG3, fg=TEXT_DIM,
                  relief="flat", cursor="hand2", padx=6).pack(side="left", padx=2)

        tk.Frame(frm_busca, bg=BORDER, width=1).pack(side="left", fill="y", padx=4, pady=4)
        tk.Label(frm_busca, text="ECO:", font=("Tahoma",8),
                 bg=BG2, fg=TEXT_DIM).pack(side="left", padx=(0,2))
        self._eco_var = tk.StringVar()
        self._eco_var.trace_add("write", lambda *a: self._filtrar())
        eco_entry = tk.Entry(frm_busca, textvariable=self._eco_var,
                             font=("Tahoma",9), bg=BG, fg=TEXT,
                             insertbackground=TEXT, relief="solid", bd=1,
                             width=5, highlightthickness=1, highlightcolor=ACCENT)
        eco_entry.pack(side="left", padx=2)
        tk.Button(frm_busca, text="✕",
                  command=lambda: self._eco_var.set(''),
                  font=("Tahoma",8), bg=BG3, fg=TEXT_DIM,
                  relief="flat", cursor="hand2", padx=4).pack(side="left")

        # Filtro de resultado
        tk.Frame(frm_busca, bg=BORDER, width=1).pack(side="left", fill="y", padx=4, pady=4)
        tk.Label(frm_busca, text="Res:", font=("Tahoma",8),
                 bg=BG2, fg=TEXT_DIM).pack(side="left", padx=(0,2))
        self._filtro_resultado = tk.StringVar(value="Todos")
        resultados = ["Todos", "1-0", "0-1", "1/2-1/2", "*"]
        opt_res = tk.OptionMenu(frm_busca, self._filtro_resultado, *resultados,
                                command=lambda *a: self._filtrar())
        opt_res.config(bg=BG3, fg=TEXT, activebackground=ACCENT,
                       activeforeground="#FFFFFF", relief="flat", font=("Tahoma",8))
        opt_res["menu"].config(bg=BG, fg=TEXT, activebackground=ACCENT,
                               activeforeground="#FFFFFF")
        opt_res.pack(side="left", padx=2)

        # Filtro de lances mín/máx
        tk.Frame(frm_busca, bg=BORDER, width=1).pack(side="left", fill="y", padx=4, pady=4)
        tk.Label(frm_busca, text="Lances:", font=("Tahoma",8),
                 bg=BG2, fg=TEXT_DIM).pack(side="left", padx=(0,2))
        self._filtro_lances_min = tk.StringVar()
        self._filtro_lances_max = tk.StringVar()
        self._filtro_lances_min.trace_add("write", lambda *a: self._filtrar())
        self._filtro_lances_max.trace_add("write", lambda *a: self._filtrar())
        tk.Entry(frm_busca, textvariable=self._filtro_lances_min,
                 font=("Tahoma",9), bg=BG, fg=TEXT, relief="solid", bd=1,
                 width=4).pack(side="left", padx=1)
        tk.Label(frm_busca, text="–", font=("Tahoma",9),
                 bg=BG2, fg=TEXT_DIM).pack(side="left")
        tk.Entry(frm_busca, textvariable=self._filtro_lances_max,
                 font=("Tahoma",9), bg=BG, fg=TEXT, relief="solid", bd=1,
                 width=4).pack(side="left", padx=1)

        # Cabeçalho da lista
        hdr = tk.Frame(left, bg=BG3)
        hdr.pack(fill="x")
        for col, w, anchor in [
            ("#",         5, "center"),
            ("Brancas",  16, "w"),
            ("Pretas",   16, "w"),
            ("Res",       4, "center"),
            ("ECO",       5, "w"),
            ("Lances",   80, "w"),
        ]:
            tk.Label(hdr, text=col, width=w, anchor=anchor,
                     font=("Tahoma",8,"bold"),
                     bg=BG3, fg=TEXT, pady=4).pack(side="left", padx=1)

        # Lista de partidas
        frm_lista = tk.Frame(left, bg=BG)
        frm_lista.pack(fill="both", expand=True)

        sb_y = tk.Scrollbar(frm_lista, orient="vertical")
        sb_y.pack(side="right", fill="y")
        sb_x = tk.Scrollbar(frm_lista, orient="horizontal")
        sb_x.pack(side="bottom", fill="x")

        self._listbox = tk.Listbox(
            frm_lista,
            font=("Courier New", 9),
            bg=BG, fg=TEXT,
            selectbackground=self.SEL_BG,
            selectforeground=ACCENT,
            activestyle="none",
            yscrollcommand=sb_y.set,
            xscrollcommand=sb_x.set,
            relief="flat", bd=0,
            selectmode="extended",
        )
        self._listbox.pack(fill="both", expand=True)
        sb_y.config(command=self._listbox.yview)
        sb_x.config(command=self._listbox.xview)

        self._listbox.bind("<<ListboxSelect>>", self._on_select)
        self._listbox.bind("<Double-Button-1>", lambda e: self._abrir_editor())
        self._listbox.bind("<Button-3>",        self._menu_contexto)

        # ── Painel direito: explorador de aberturas ───────────────────────
        right = tk.Frame(main, bg=BG2)
        right.pack(side="right", fill="y", padx=(8,0))

        tk.Label(right, text="Explorador de Aberturas", font=("Tahoma",9,"bold"),
                 bg=ACCENT, fg="#FFFFFF", pady=6, padx=10,
                 anchor="w").pack(fill="x")

        # Tabuleiro interativo
        board_f = tk.Frame(right, bg=BORDER, bd=1, relief="solid")
        board_f.pack(padx=2, pady=(6,2))
        self._explorer_widget = BoardWidget(
            board_f, on_move=self._on_explorer_move, sq=36)
        self._explorer_widget.pack()

        # Botões de controle
        ctrl = tk.Frame(right, bg=BG2)
        ctrl.pack(fill="x", padx=6, pady=(2,0))
        _btn = dict(font=("Tahoma",8), relief="flat", cursor="hand2",
                    padx=10, pady=3)
        tk.Button(ctrl, text="⌂ Início", command=self._explorer_reset,
                  bg=BG3, fg=TEXT, **_btn).pack(side="left", padx=(0,4))
        tk.Button(ctrl, text="← Desfazer", command=self._explorer_undo,
                  bg=BG3, fg=TEXT, **_btn).pack(side="left")
        self._explorer_filter_lbl = tk.Label(ctrl, text="",
                  font=("Tahoma",7,"bold"), bg=BG2, fg=ACCENT)
        self._explorer_filter_lbl.pack(side="right", padx=4)

        # Sequência jogada
        tk.Label(right, text="Sequência", font=("Tahoma",8,"bold"),
                 bg=BG3, fg=TEXT, pady=3, padx=8,
                 anchor="w").pack(fill="x", pady=(8,0))
        self._explorer_notation = tk.Text(
            right, font=("Tahoma",9), bg=BG, fg=TEXT,
            relief="flat", bd=0, wrap="word", height=3,
            state="disabled")
        self._explorer_notation.pack(fill="x", padx=6, pady=(0,4))

        # Estatísticas de posição
        tk.Label(right, text="Estatísticas", font=("Tahoma",8,"bold"),
                 bg=BG3, fg=TEXT, pady=3, padx=8,
                 anchor="w").pack(fill="x", pady=(6,0))
        stats_f = tk.Frame(right, bg=BG2, padx=8, pady=5)
        stats_f.pack(fill="x", padx=6, pady=(0,4))

        self._stats_count_lbl = tk.Label(stats_f, text="—",
            font=("Tahoma",9,"bold"), bg=BG2, fg=TEXT, anchor="w")
        self._stats_count_lbl.pack(fill="x")

        self._stats_bar = tk.Canvas(stats_f, height=18, width=260,
            bg=BG3, highlightthickness=1, highlightbackground=BORDER)
        self._stats_bar.pack(fill="x", pady=(4,2))

        self._stats_pct_lbl = tk.Label(stats_f, text="",
            font=("Tahoma",8), bg=BG2, fg=TEXT_DIM, anchor="w", justify="left")
        self._stats_pct_lbl.pack(fill="x")

        self._stats_elo_lbl = tk.Label(stats_f, text="",
            font=("Tahoma",8), bg=BG2, fg=TEXT_DIM, anchor="w")
        self._stats_elo_lbl.pack(fill="x")

        # Continuações (árvore de aberturas)
        tk.Label(right, text="Continuações", font=("Tahoma",8,"bold"),
                 bg=BG3, fg=TEXT, pady=3, padx=8,
                 anchor="w").pack(fill="x", pady=(8,0))
        self._tree_txt = tk.Text(
            right, font=("Courier New",8), bg=BG, fg=TEXT,
            relief="flat", bd=0, wrap="none", height=8,
            state="disabled")
        self._tree_txt.pack(fill="x", padx=6, pady=(0,4))
        self._tree_txt.tag_configure("move",  foreground=ACCENT,
                                     font=("Courier New",8,"bold"))
        self._tree_txt.tag_configure("stats", foreground=TEXT_DIM)
        self._tree_txt.tag_configure("bar",   foreground="#137333")

        # Status bar
        self._status = tk.Label(self, text="Pronto. Abra um arquivo PGN.",
                                font=("Tahoma",8),
                                bg=BG3, fg=TEXT_DIM,
                                anchor="w", relief="flat", padx=8)
        self._status.pack(fill="x", side="bottom")

    # ── Título e status ───────────────────────────────────────────────────

    def _update_title(self):
        nome = os.path.basename(self._pgn_path) if self._pgn_path else "Sem título"
        mod  = " *" if self._modified else ""
        self.title(f"PGN Database Editor — {nome}{mod}")

    def _set_status(self, msg):
        self._status.config(text=msg)

    # ── Abertura e importação ─────────────────────────────────────────────

    def _abrir(self):
        if self._modified:
            if not messagebox.askyesno("Descartar alterações?",
                "Há alterações não salvas. Deseja abrir um novo arquivo?"):
                return
        path = filedialog.askopenfilename(
            title="Abrir banco de dados PGN",
            filetypes=[("PGN","*.pgn"),("Todos","*.*")])
        if not path: return
        try:
            with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
                conteudo = f.read()
            self._games = split_pgn_file(conteudo)
            self._pgn_path = path
            self._modified = False
            n = len(self._games)
            self._set_status(f"Indexando {n} partida(s)…")
            self.update_idletasks()
            self._build_pos_cache()
            self._filtrar()
            self._update_title()
            self._set_status(f"Aberto: {os.path.basename(path)} — {n} partida(s)")
        except Exception as e:
            messagebox.showerror("Erro ao abrir", str(e))

    def _importar(self):
        path = filedialog.askopenfilename(
            title="Importar PGN (adicionar ao banco atual)",
            filetypes=[("PGN","*.pgn"),("Todos","*.*")])
        if not path: return
        try:
            with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
                conteudo = f.read()
            novos = split_pgn_file(conteudo)
            self._games.extend(novos)
            self._modified = True
            self._set_status(f"Indexando {len(novos)} partida(s)…")
            self.update_idletasks()
            self._build_pos_cache()
            self._filtrar()
            self._update_title()
            self._set_status(f"Importado: {len(novos)} partida(s) de {os.path.basename(path)}")
        except Exception as e:
            messagebox.showerror("Erro ao importar", str(e))

    # ── Salvar ────────────────────────────────────────────────────────────

    def _salvar(self):
        if not self._pgn_path:
            self._salvar_como(); return
        self._escrever_arquivo(self._pgn_path)

    def _salvar_como(self):
        path = filedialog.asksaveasfilename(
            title="Salvar banco de dados PGN",
            defaultextension=".pgn",
            filetypes=[("PGN","*.pgn"),("Todos","*.*")])
        if not path: return
        self._pgn_path = path
        self._escrever_arquivo(path)

    def _escrever_arquivo(self, path):
        try:
            conteudo = "\n\n".join(g.strip() for g in self._games) + "\n"
            with open(path, "w", encoding="utf-8") as f:
                f.write(conteudo)
            self._modified = False
            self._update_title()
            self._set_status(f"Salvo: {os.path.basename(path)} — {len(self._games)} partida(s)")
        except Exception as e:
            messagebox.showerror("Erro ao salvar", str(e))

    def _exportar_sel(self):
        idxs = self._get_selecao()
        if not idxs:
            messagebox.showinfo("Exportar", "Nenhuma partida selecionada.")
            return
        path = filedialog.asksaveasfilename(
            title=f"Exportar {len(idxs)} partida(s)",
            defaultextension=".pgn",
            filetypes=[("PGN","*.pgn"),("Todos","*.*")])
        if not path: return
        try:
            conteudo = "\n\n".join(self._games[i].strip() for i in idxs) + "\n"
            with open(path, "w", encoding="utf-8") as f:
                f.write(conteudo)
            self._set_status(f"Exportado: {len(idxs)} partida(s) → {os.path.basename(path)}")
        except Exception as e:
            messagebox.showerror("Erro ao exportar", str(e))

    def _sair(self):
        if self._modified:
            r = messagebox.askyesnocancel("Sair",
                "Há alterações não salvas. Deseja salvar antes de sair?")
            if r is None: return
            if r: self._salvar()
        self.destroy()

    # ── Filtro e lista ────────────────────────────────────────────────────

    def _filtrar(self):
        termo        = self._busca_var.get().strip().lower()
        campo        = self._filtro_campo.get()
        eco_filtro   = self._eco_var.get().strip().upper()
        res_filtro   = getattr(self, '_filtro_resultado', None)
        res_val      = res_filtro.get() if res_filtro else "Todos"
        lmin_str     = getattr(self, '_filtro_lances_min', None)
        lmax_str     = getattr(self, '_filtro_lances_max', None)
        try:
            lmin = int(lmin_str.get()) if lmin_str and lmin_str.get().strip() else None
        except ValueError:
            lmin = None
        try:
            lmax = int(lmax_str.get()) if lmax_str and lmax_str.get().strip() else None
        except ValueError:
            lmax = None
        explorer_pos = self._explorer_pos
        pos_cache    = self._pos_cache
        result       = []

        for i, pgn in enumerate(self._games):
            h = extract_headers(pgn)
            if termo:
                campos_busca = {
                    "Todos":    " ".join(h.values()).lower(),
                    "Brancas":  h.get("White","").lower(),
                    "Pretas":   h.get("Black","").lower(),
                    "Evento":   h.get("Event","").lower(),
                    "Local":    h.get("Site","").lower(),
                    "Anotador": h.get("Annotator","").lower(),
                    "ECO":      h.get("ECO","").lower(),
                    "Resultado":h.get("Result","").lower(),
                    "Ano":      h.get("Date","").lower(),
                }
                if termo not in campos_busca.get(campo, campos_busca["Todos"]):
                    continue
            if eco_filtro:
                if not h.get("ECO","").upper().startswith(eco_filtro):
                    continue
            if res_val and res_val != "Todos":
                if h.get("Result","") != res_val:
                    continue
            if lmin is not None or lmax is not None:
                moves = parse_clean_pgn(pgn)
                n = len(moves)
                if lmin is not None and n < lmin:
                    continue
                if lmax is not None and n > lmax:
                    continue
            if explorer_pos is not None:
                cache = pos_cache.get(i)
                if not cache or explorer_pos not in cache:
                    continue
            result.append(i)

        self._filtered = result
        self._popular_lista()
        n_total = len(self._games)
        n_filt  = len(result)
        txt = f"{n_total} partida(s)"
        if n_filt != n_total:
            txt += f"  —  {n_filt} encontrada(s)"
        self._lbl_count.config(text=txt)
        self._update_stats()
        self._update_opening_tree()

    @staticmethod
    def _shorten_name(name):
        """'Kasparov, Garry' → 'Kasparov,G'  |  'Magnus Carlsen' → 'Carlsen,M'"""
        name = name.strip()
        if ',' in name:
            last, _, rest = name.partition(',')
            first = rest.strip()
            ini = first[0] if first else ''
            return f"{last.strip()},{ini}" if ini else last.strip()
        parts = name.split()
        if len(parts) >= 2:
            return f"{parts[-1]},{parts[0][0]}"
        return name

    _RESULT_SHORT = {"1-0": "1-0", "0-1": "0-1", "1/2-1/2": "½-½", "*": "?"}

    def _popular_lista(self):
        lb = self._listbox
        lb.delete(0, "end")
        preview = getattr(self, '_preview_cache', {})
        for i in self._filtered:
            pgn = self._games[i]
            h   = extract_headers(pgn)
            num     = f"{i+1:>4}"
            brancas = self._shorten_name(h.get("White","?"))[:14]
            pretas  = self._shorten_name(h.get("Black","?"))[:14]
            result  = self._RESULT_SHORT.get(h.get("Result","*"), "?")
            eco     = h.get("ECO","")[:4]
            lances  = preview.get(i, "")
            linha = f"{num}  {brancas:<14}  {pretas:<14}  {result:<4}  {eco:<4}  {lances}"
            lb.insert("end", linha)

    def _update_stats(self):
        idxs = self._filtered
        n    = len(idxs)
        bar  = self._stats_bar
        bar.delete("all")

        if n == 0:
            self._stats_count_lbl.config(text="Nenhuma partida")
            self._stats_pct_lbl.config(text="")
            if hasattr(self, '_stats_elo_lbl'):
                self._stats_elo_lbl.config(text="")
            return

        w = d = b = 0
        elo_vals = []
        for i in idxs:
            h = extract_headers(self._games[i])
            r = h.get("Result", "*")
            if   r == "1-0":       w += 1
            elif r == "0-1":       b += 1
            elif r == "1/2-1/2":   d += 1
            for key in ("WhiteElo", "BlackElo"):
                try:
                    v = int(h.get(key, ""))
                    if v > 0:
                        elo_vals.append(v)
                except ValueError:
                    pass

        label = f"{n} partida{'s' if n != 1 else ''}"
        if self._explorer_pos is not None:
            label += " nesta posição"
        self._stats_count_lbl.config(text=label)

        if hasattr(self, '_stats_elo_lbl'):
            if elo_vals:
                avg = sum(elo_vals) / len(elo_vals)
                self._stats_elo_lbl.config(text=f"Elo médio: {avg:.0f}")
            else:
                self._stats_elo_lbl.config(text="Elo médio: —")

        W = 260; H = 18
        wp = w / n;  dp = d / n;  bp = b / n
        xw = round(W * wp)
        xd = round(W * (wp + dp))

        # Segmento brancas
        if xw > 0:
            bar.create_rectangle(0, 0, xw, H, fill="#EEF0D8", outline="")
            if xw > 24:
                bar.create_text(xw // 2, H // 2,
                    text=f"{wp:.0%}", font=("Tahoma",7,"bold"),
                    fill="#202124", anchor="center")
        # Segmento empate
        if xd - xw > 0:
            bar.create_rectangle(xw, 0, xd, H, fill="#9E9E9E", outline="")
            mid = (xw + xd) // 2
            if xd - xw > 24:
                bar.create_text(mid, H // 2,
                    text=f"{dp:.0%}", font=("Tahoma",7,"bold"),
                    fill="#FFFFFF", anchor="center")
        # Segmento pretas
        if W - xd > 0:
            bar.create_rectangle(xd, 0, W, H, fill="#424242", outline="")
            mid = (xd + W) // 2
            if W - xd > 24:
                bar.create_text(mid, H // 2,
                    text=f"{bp:.0%}", font=("Tahoma",7,"bold"),
                    fill="#FFFFFF", anchor="center")

        outros = n - w - d - b
        linha1 = f"⬜ {w} ({wp:.0%})   = {d} ({dp:.0%})   ⬛ {b} ({bp:.0%})"
        linha2 = f"Sem resultado: {outros}" if outros else ""
        self._stats_pct_lbl.config(
            text=linha1 + ("\n" + linha2 if linha2 else ""))

    def _mostrar_estatisticas(self):
        idxs = self._filtered
        n = len(idxs)
        if n == 0:
            tk.messagebox.showinfo("Estatísticas", "Nenhuma partida no filtro atual.")
            return

        w = d = b = outros = 0
        elo_vals = []
        move_counts = []
        years = []
        players = {}
        ecos = {}
        for i in idxs:
            pgn = self._games[i]
            h = extract_headers(pgn)
            r = h.get("Result", "*")
            if   r == "1-0":     w += 1
            elif r == "0-1":     b += 1
            elif r == "1/2-1/2": d += 1
            else:                outros += 1
            for key in ("WhiteElo", "BlackElo"):
                try:
                    v = int(h.get(key, ""))
                    if v > 0:
                        elo_vals.append(v)
                except ValueError:
                    pass
            for key in ("White", "Black"):
                p = h.get(key, "").strip()
                if p and p != "?":
                    players[p] = players.get(p, 0) + 1
            eco = h.get("ECO", "").strip()
            if eco:
                ecos[eco] = ecos.get(eco, 0) + 1
            date = h.get("Date", "")
            if date and len(date) >= 4 and date[:4].isdigit():
                years.append(int(date[:4]))
            moves = parse_clean_pgn(pgn)
            if moves:
                move_counts.append(len(moves))

        lines = []
        lines.append(f"Total de partidas: {n}")
        if years:
            lines.append(f"Período: {min(years)} – {max(years)}")
        lines.append("")
        lines.append("Resultados:")
        lines.append(f"  Brancas vencem: {w} ({w/n:.1%})")
        lines.append(f"  Empates:        {d} ({d/n:.1%})")
        lines.append(f"  Pretas vencem:  {b} ({b/n:.1%})")
        if outros:
            lines.append(f"  Sem resultado:  {outros}")
        lines.append("")
        if move_counts:
            lines.append(f"Lances: média {sum(move_counts)/len(move_counts):.1f}  "
                         f"(mín {min(move_counts)}, máx {max(move_counts)})")
        if elo_vals:
            lines.append(f"Elo médio: {sum(elo_vals)/len(elo_vals):.0f}")
        if players:
            top_p = sorted(players.items(), key=lambda x: -x[1])[:5]
            lines.append("")
            lines.append("Jogadores mais frequentes:")
            for name, cnt in top_p:
                lines.append(f"  {name}: {cnt}")
        if ecos:
            top_e = sorted(ecos.items(), key=lambda x: -x[1])[:5]
            lines.append("")
            lines.append("Aberturas mais comuns (ECO):")
            for eco, cnt in top_e:
                lines.append(f"  {eco}: {cnt}")

        win = tk.Toplevel(self)
        win.title("Estatísticas do banco")
        win.configure(bg=BG)
        win.resizable(False, False)
        tk.Label(win, text="Estatísticas", font=('Tahoma',11,'bold'),
                 bg=BG, fg=ACCENT).pack(padx=20, pady=(14,4))
        txt = tk.Text(win, font=('Courier New',9), bg=TEXT_BOX_BG, fg=TEXT,
                      relief='flat', bd=0, width=50, height=len(lines)+2,
                      state='normal')
        txt.pack(padx=16, pady=8)
        txt.insert('1.0', "\n".join(lines))
        txt.config(state='disabled')
        tk.Button(win, text="Fechar", command=win.destroy,
                  font=('Tahoma',9), bg=BG3, fg=TEXT,
                  relief='flat', cursor='hand2', padx=12).pack(pady=(0,14))

    def _deduplicar(self):
        from collections import defaultdict
        fingerprints = defaultdict(list)
        for i, pgn in enumerate(self._games):
            h = extract_headers(pgn)
            moves = parse_clean_pgn(pgn)
            key = (
                h.get("White","").strip().lower(),
                h.get("Black","").strip().lower(),
                h.get("Date","").strip(),
                tuple(moves[:10]),
            )
            fingerprints[key].append(i)

        duplicates = {k: v for k, v in fingerprints.items() if len(v) > 1}
        if not duplicates:
            tk.messagebox.showinfo("Deduplicar", "Nenhuma partida duplicada encontrada.")
            return

        dup_count = sum(len(v) - 1 for v in duplicates.values())
        total_groups = len(duplicates)
        msg = (f"Encontrados {total_groups} grupo(s) de duplicatas "
               f"({dup_count} partida(s) extra).\n\n"
               "Manter apenas a primeira ocorrência de cada grupo?")
        if not tk.messagebox.askyesno("Deduplicar", msg):
            return

        to_remove = set()
        for idxs in duplicates.values():
            for idx in idxs[1:]:
                to_remove.add(idx)

        self._games = [g for i, g in enumerate(self._games) if i not in to_remove]
        self._filtered = list(range(len(self._games)))
        self._popular_lista()
        self._update_stats()
        self._update_opening_tree()
        n = len(self._games)
        self._lbl_count.config(text=f"{n} partida(s)")
        tk.messagebox.showinfo("Deduplicar",
                               f"{len(to_remove)} partida(s) duplicada(s) removida(s).\n"
                               "Use Salvar para gravar o resultado.")

    def _limpar_busca(self):
        self._busca_var.set("")
        self._eco_var.set("")
        if hasattr(self, '_filtro_resultado'):
            self._filtro_resultado.set("Todos")
        if hasattr(self, '_filtro_lances_min'):
            self._filtro_lances_min.set("")
        if hasattr(self, '_filtro_lances_max'):
            self._filtro_lances_max.set("")

    def _get_selecao(self):
        """Retorna lista de índices em _games correspondentes à seleção."""
        sel = self._listbox.curselection()
        return [self._filtered[s] for s in sel if s < len(self._filtered)]

    def _on_select(self, event=None):
        sel = self._listbox.curselection()
        if not sel: return
        idx = self._filtered[sel[-1]] if sel[-1] < len(self._filtered) else None
        if idx is None: return
        self._selected_idx = idx

    def _mostrar_detalhes(self, idx):
        pgn = self._games[idx]
        h   = extract_headers(pgn)
        txt = self._detalhe_txt
        txt.config(state="normal")
        txt.delete("1.0","end")
        for k,v in h.items():
            txt.insert("end", f"{k}: ", "key")
            txt.insert("end", f"{v}\n", "val")
        txt.tag_configure("key", foreground=self.TEXT,
                          font=("Courier New",8,"bold"))
        txt.tag_configure("val", foreground=self.TEXT)
        txt.config(state="disabled")
        # Preenche campos de edição
        for campo, var in self._edit_fields.items():
            var.set(h.get(campo, ""))

    def _aplicar_cabecalhos(self):
        if self._selected_idx is None: return
        pgn = self._games[self._selected_idx]
        h   = extract_headers(pgn)
        for campo, var in self._edit_fields.items():
            novo = var.get()
            antigo = h.get(campo)
            if antigo is not None:
                pgn = pgn.replace(f'[{campo} "{antigo}"]',
                                  f'[{campo} "{novo}"]')
            elif novo:
                # Adiciona cabeçalho se não existia
                pgn = f'[{campo} "{novo}"]\n' + pgn
        self._games[self._selected_idx] = pgn
        self._modified = True
        self._update_title()
        self._popular_lista()
        self._mostrar_detalhes(self._selected_idx)
        self._set_status(f"Cabeçalhos da partida {self._selected_idx+1} atualizados.")

    # ── Operações de edição ───────────────────────────────────────────────

    def _nova_partida(self):
        template = (
            '[Event "?"]\n[Site "?"]\n[Date "????.??.??"]\n'
            '[Round "?"]\n[White "?"]\n[Black "?"]\n'
            '[Result "*"]\n[ECO "?"]\n\n*\n'
        )
        self._games.append(template)
        self._modified = True
        self._filtrar()
        # Seleciona a nova partida
        if self._games:
            novo_idx = len(self._games) - 1
            # Acha na lista filtrada
            for s, fi in enumerate(self._filtered):
                if fi == novo_idx:
                    self._listbox.selection_clear(0,"end")
                    self._listbox.selection_set(s)
                    self._listbox.see(s)
                    self._selected_idx = novo_idx
                    self._mostrar_detalhes(novo_idx)
                    break
        self._update_title()
        self._set_status("Nova partida criada.")

    def _duplicar(self):
        if self._selected_idx is None:
            messagebox.showinfo("Duplicar","Selecione uma partida primeiro.")
            return
        copia = self._games[self._selected_idx]
        self._games.insert(self._selected_idx+1, copia)
        self._modified = True
        self._filtrar()
        self._update_title()
        self._set_status(f"Partida {self._selected_idx+1} duplicada.")

    def _excluir(self):
        idxs = sorted(self._get_selecao(), reverse=True)
        if not idxs:
            messagebox.showinfo("Excluir","Nenhuma partida selecionada.")
            return
        n = len(idxs)
        if not messagebox.askyesno("Excluir",
            f"Excluir {n} partida(s)? Esta ação não pode ser desfeita."):
            return
        for i in idxs:
            del self._games[i]
        self._selected_idx = None
        self._modified = True
        self._filtrar()
        self._update_title()
        self._set_status(f"{n} partida(s) excluída(s).")

    def _mover_cima(self):
        idxs = self._get_selecao()
        if not idxs or min(idxs) == 0: return
        for i in sorted(idxs):
            self._games[i-1], self._games[i] = self._games[i], self._games[i-1]
        self._modified = True
        self._filtrar()
        self._update_title()

    def _mover_baixo(self):
        idxs = self._get_selecao()
        if not idxs or max(idxs) >= len(self._games)-1: return
        for i in sorted(idxs, reverse=True):
            self._games[i], self._games[i+1] = self._games[i+1], self._games[i]
        self._modified = True
        self._filtrar()
        self._update_title()

    def _sel_todas(self):
        self._listbox.selection_set(0,"end")

    # ── Editor de partida (BoardViewer) ───────────────────────────────────

    def _abrir_editor(self):
        idxs = self._get_selecao()
        if not idxs:
            messagebox.showinfo("Editar","Selecione uma partida primeiro.")
            return
        idx = idxs[-1]

        try:
            pgn_text = self._games[idx]
            h, moves_list, result, intro, move_comments, variants, var_comments = \
                parse_pgn_completo(pgn_text)

            titulo = (f"Editor — {h.get('White','?')} vs "
                      f"{h.get('Black','?')} ({h.get('Event','?')})")

            if self._viewer_win and self._viewer_win.winfo_exists():
                viewer = self._viewer_win
                viewer.title(titulo)
                viewer._moves        = moves_list
                viewer._positions    = build_positions(moves_list)
                viewer._game_idx     = idx
                viewer._raw_pgn      = pgn_text
                viewer._var_comments = var_comments
                viewer._on_save_callback = (
                    lambda pgn_novo, i=idx: self._on_save_from_editor(pgn_novo, i))
                viewer.load_comments(intro, move_comments, variants)
                viewer._refresh_board_interactive()
                viewer._go(0)
                viewer.lift()
                return

            viewer = BoardViewer(self, moves_list, h)
            viewer.title(titulo)
            viewer.geometry("1100x750")
            viewer._game_idx     = idx
            viewer._raw_pgn      = pgn_text
            viewer._var_comments = var_comments
            viewer._on_save_callback = (
                lambda pgn_novo, i=idx: self._on_save_from_editor(pgn_novo, i))
            viewer.load_comments(intro, move_comments, variants)
            viewer._refresh_board_interactive()
            self._viewer_win = viewer

            def _on_close():
                self._viewer_win = None
                viewer.destroy()
            viewer.protocol("WM_DELETE_WINDOW", _on_close)

        except Exception as e:
            import traceback
            messagebox.showerror("Erro ao abrir editor",
                                 f"{type(e).__name__}: {e}\n\n{traceback.format_exc()[-400:]}")



    def _exportar_pdf_sel(self):
        idxs = self._get_selecao()
        if not idxs:
            messagebox.showinfo("Exportar PDF", "Nenhuma partida selecionada.")
            return
        path = filedialog.asksaveasfilename(
            title=f"Exportar {len(idxs)} partida(s) como PDF",
            defaultextension=".pdf",
            filetypes=[("PDF","*.pdf"),("Todos","*.*")])
        if not path: return
        try:
            games = [self._games[i] for i in idxs]
            _gerar_pdf_partidas(games, path)
            self._set_status(f"PDF gerado: {len(idxs)} partida(s) → {os.path.basename(path)}")
            # Abre o PDF automaticamente
            import subprocess, sys
            if sys.platform == 'win32':
                os.startfile(path)
            elif sys.platform == 'darwin':
                subprocess.call(['open', path])
            else:
                subprocess.call(['xdg-open', path])
        except ImportError:
            messagebox.showerror("ReportLab não encontrado",
                "Instale com: pip install reportlab")
        except Exception as e:
            messagebox.showerror("Erro ao gerar PDF", str(e))

    def _on_save_from_editor(self, pgn_novo, idx):
        """Callback chamado pelo BoardViewer ao salvar."""
        self._games[idx] = pgn_novo
        self._modified = True
        self._filtrar()
        self._update_title()
        self._set_status(f"Partida {idx+1} atualizada pelo editor.")

    # ── Info e menu contexto ──────────────────────────────────────────────

    def _info_partida(self):
        if self._selected_idx is None:
            messagebox.showinfo("Informações","Nenhuma partida selecionada.")
            return
        pgn = self._games[self._selected_idx]
        h   = extract_headers(pgn)
        # Conta lances e comentários
        body = re.sub(r'\[.*?\]\s*', '', pgn, flags=re.DOTALL)
        n_lances   = len(re.findall(r'\b\d+\.', body))
        n_coments  = len(re.findall(r'\{[^}]*\}', pgn))
        n_variantes= len(re.findall(r'\(', pgn))
        info = "\n".join(
            f"{k}: {v}" for k,v in h.items()
        )
        info += f"\n\nNúmero de lances: ~{n_lances}"
        info += f"\nComentários: {n_coments}"
        info += f"\nVariantes: {n_variantes}"
        messagebox.showinfo(f"Partida {self._selected_idx+1}", info)

    def _menu_contexto(self, event):
        menu = tk.Menu(self, tearoff=0,
                       bg=self.BG, fg=self.TEXT,
                       activebackground=self.ACCENT,
                       activeforeground="#FFFFFF")
        menu.add_command(label="▶ Abrir no editor",      command=self._abrir_editor)
        menu.add_command(label="📋 Detalhes...",          command=self._mostrar_detalhes_popup)
        menu.add_command(label="✏ Editar cabeçalhos...", command=self._editar_cabecalhos_popup)
        menu.add_separator()
        menu.add_command(label="⧉ Duplicar",              command=self._duplicar)
        menu.add_command(label="↑ Mover para cima",       command=self._mover_cima)
        menu.add_command(label="↓ Mover para baixo",      command=self._mover_baixo)
        menu.add_separator()
        menu.add_command(label="⤓ Exportar seleção",      command=self._exportar_sel)
        menu.add_separator()
        menu.add_command(label="✕ Excluir",                command=self._excluir)
        menu.tk_popup(event.x_root, event.y_root)


    # ── Explorador de aberturas ──────────────────────────────────────────

    def _explorer_reset(self):
        board, side, castling, ep = fen_to_board(INIT_FEN)
        self._explorer_board    = dict(board)
        self._explorer_side     = side
        self._explorer_castling = castling
        self._explorer_ep       = ep
        self._explorer_moves    = []
        self._explorer_pos      = None
        self._update_explorer_display()
        self._filtrar()

    def _explorer_undo(self):
        if not self._explorer_moves:
            return
        self._explorer_moves.pop()
        board, side, castling, ep = fen_to_board(INIT_FEN)
        for san in self._explorer_moves:
            try:
                board, castling, ep = apply_san(board, san, side, castling, ep)
                side = 'b' if side == 'w' else 'w'
            except Exception:
                break
        self._explorer_board    = dict(board)
        self._explorer_side     = side
        self._explorer_castling = castling
        self._explorer_ep       = ep
        self._explorer_pos      = frozenset(board.items()) if self._explorer_moves else None
        self._update_explorer_display()
        self._filtrar()

    def _on_explorer_move(self, frm, to):
        san = self._explorer_coords_to_san(frm, to)
        if not san:
            return
        try:
            new_board, new_castling, new_ep = apply_san(
                self._explorer_board, san, self._explorer_side,
                self._explorer_castling, self._explorer_ep)
        except Exception:
            return
        self._explorer_board    = new_board
        self._explorer_castling = new_castling
        self._explorer_ep       = new_ep
        self._explorer_moves.append(san)
        self._explorer_side  = 'b' if self._explorer_side == 'w' else 'w'
        self._explorer_pos   = frozenset(new_board.items())
        self._update_explorer_display()
        self._filtrar()

    def _explorer_coords_to_san(self, frm, to):
        board    = self._explorer_board
        castling = self._explorer_castling
        ep       = self._explorer_ep
        fc, fr   = frm
        tc, tr   = to
        piece    = board.get(frm)
        if not piece:
            return None
        p      = piece.upper()
        dest   = _sq(tc, tr)
        is_cap = board.get(to) is not None
        if p == 'K' and abs(tc - fc) == 2:
            return 'O-O' if tc > fc else 'O-O-O'
        promo = ''
        if p == 'P' and (tr == 0 or tr == 7):
            promo = '=Q'
        if p == 'P':
            if is_cap or (board.get(to) is None and fc != tc):
                san = chr(ord('a') + fc) + ('x' if is_cap else '') + dest + promo
            else:
                san = dest + promo
        else:
            same = [(c, r) for (c, r), pc in board.items()
                    if pc == piece and (c, r) != frm
                    and _can_reach(board, piece, c, r, tc, tr, ep, castling)]
            cap = 'x' if is_cap else ''
            if not same:
                san = p + cap + dest
            elif all(c != fc for c, r in same):
                san = p + chr(ord('a') + fc) + cap + dest
            elif all(r != fr for c, r in same):
                san = p + str(8 - fr) + cap + dest
            else:
                san = p + chr(ord('a') + fc) + str(8 - fr) + cap + dest
        return san

    def _update_explorer_display(self):
        self._explorer_widget.set_position(
            self._explorer_board, side=self._explorer_side, interactive=True)
        txt = self._explorer_notation
        txt.config(state="normal")
        txt.delete("1.0", "end")
        moves = self._explorer_moves
        if moves:
            parts = []
            for i, san in enumerate(moves):
                if i % 2 == 0:
                    parts.append("{}. {}".format(i // 2 + 1, san))
                else:
                    parts[-1] += "  " + san
            txt.insert("1.0", "  ".join(parts))
        else:
            txt.insert("1.0", "Jogue um lance para filtrar…")
        txt.config(state="disabled")
        if hasattr(self, '_explorer_filter_lbl'):
            if moves:
                self._explorer_filter_lbl.config(
                    text="🔍 {} lance(s)".format(len(moves)))
            else:
                self._explorer_filter_lbl.config(text="")

    def _update_opening_tree(self):
        """Exibe as continuações mais frequentes a partir da posição atual do explorador."""
        if not hasattr(self, '_tree_txt'):
            return
        txt = self._tree_txt
        txt.config(state="normal")
        txt.delete("1.0", "end")

        cur_pos  = self._explorer_pos
        depth    = len(self._explorer_moves)
        filtered = self._filtered
        pos_cache   = self._pos_cache
        moves_cache = getattr(self, '_moves_cache', {})

        # Conta continuações: próximo lance após a posição atual
        counts = {}  # san → [total, white_wins, draws, black_wins]
        for i in filtered:
            fsets = pos_cache.get(i, [])
            moves = moves_cache.get(i, [])
            if cur_pos is None:
                # Posição inicial — próximo lance é o primeiro
                if moves:
                    san = moves[0]
                    if san not in counts:
                        counts[san] = [0, 0, 0, 0]
                    h = extract_headers(self._games[i])
                    r = h.get("Result","*")
                    counts[san][0] += 1
                    if   r == "1-0":     counts[san][1] += 1
                    elif r == "1/2-1/2": counts[san][2] += 1
                    elif r == "0-1":     counts[san][3] += 1
            else:
                # Encontra o índice da posição atual no cache
                try:
                    pos_idx = fsets.index(cur_pos)
                except ValueError:
                    continue
                next_idx = pos_idx + 1
                if next_idx < len(moves):
                    san = moves[next_idx]
                    if san not in counts:
                        counts[san] = [0, 0, 0, 0]
                    h = extract_headers(self._games[i])
                    r = h.get("Result","*")
                    counts[san][0] += 1
                    if   r == "1-0":     counts[san][1] += 1
                    elif r == "1/2-1/2": counts[san][2] += 1
                    elif r == "0-1":     counts[san][3] += 1

        if not counts:
            txt.insert("end", "Sem continuações nos dados filtrados.")
            txt.config(state="disabled")
            return

        total_games = sum(v[0] for v in counts.values())
        sorted_moves = sorted(counts.items(), key=lambda x: -x[0][1] if False else -x[1][0])
        BAR_W = 12

        for san, (total, ww, dd, bb) in sorted_moves[:10]:
            pct   = total / total_games if total_games else 0
            wp    = ww / total if total else 0
            dp    = dd / total if total else 0
            bp    = bb / total if total else 0
            bar_w = int(pct * BAR_W)
            bar   = "█" * bar_w + "░" * (BAR_W - bar_w)
            mn    = depth // 2 + 1
            side_pfx = f"{mn}." if depth % 2 == 0 else f"{mn}…"
            txt.insert("end", f"{side_pfx}{san:<6} ", "move")
            txt.insert("end", f"{bar} ", "bar")
            txt.insert("end", f"{total:>4} ({pct:>4.0%})  ⬜{wp:.0%} ={dp:.0%} ⬛{bp:.0%}\n", "stats")

        txt.config(state="disabled")

    def _build_pos_cache(self):
        """Pré-computa posições de abertura (até 30 lances) e preview de lances de cada partida."""
        init_board, _, _, _ = fen_to_board(INIT_FEN)
        init_fs = frozenset(init_board.items())
        cache   = {}
        preview = {}
        moves_c = {}
        for i, pgn in enumerate(self._games):
            try:
                _, moves, *_ = parse_pgn_completo(pgn)
                board, side, castling, ep = fen_to_board(INIT_FEN)
                fsets = [init_fs]
                for san in moves[:30]:
                    board, castling, ep = apply_san(board, san, side, castling, ep)
                    fsets.append(frozenset(board.items()))
                    side = 'b' if side == 'w' else 'w'
                cache[i]   = fsets
                moves_c[i] = moves[:30]
                # Preview: primeiros 20 lances formatados "1.e4 e5  2.Nf3 Nc6 ..."
                parts = []
                for j, m in enumerate(moves[:20]):
                    if j % 2 == 0:
                        parts.append(f"{j//2+1}.{m}")
                    else:
                        parts[-1] += f" {m}"
                preview[i] = "  ".join(parts)
            except Exception:
                cache[i]   = [init_fs]
                moves_c[i] = []
                preview[i] = ""
        self._pos_cache     = cache
        self._moves_cache   = moves_c
        self._preview_cache = preview

    # ── Detalhes e edição de cabeçalhos (popup) ──────────────────────────

    def _mostrar_detalhes_popup(self, idx=None):
        if idx is None:
            idx = self._selected_idx
        if idx is None:
            return
        pgn = self._games[idx]
        h   = extract_headers(pgn)
        win = tk.Toplevel(self)
        win.title("Detalhes — Partida {}".format(idx + 1))
        win.configure(bg=self.BG2)
        win.geometry("420x380")
        win.grab_set()
        tk.Label(win, text="Partida {}".format(idx + 1),
                 font=("Tahoma",10,"bold"), bg=self.ACCENT, fg="#FFFFFF",
                 pady=6, padx=12, anchor="w").pack(fill="x")
        txt = tk.Text(win, font=("Tahoma",9), bg=self.BG, fg=self.TEXT,
                      relief="flat", bd=0, wrap="word",
                      padx=10, pady=6, state="normal")
        txt.pack(fill="both", expand=True, padx=8, pady=8)
        for k, v in h.items():
            txt.insert("end", "{}: ".format(k), "key")
            txt.insert("end", "{}\n".format(v))
        txt.tag_configure("key", font=("Tahoma",9,"bold"), foreground=self.TEXT)
        txt.config(state="disabled")
        tk.Button(win, text="Fechar", command=win.destroy,
                  font=("Tahoma",9), bg=self.ACCENT, fg="#FFFFFF",
                  relief="flat", cursor="hand2", pady=5
                  ).pack(fill="x", padx=8, pady=(0,8))

    def _editar_cabecalhos_popup(self, idx=None):
        if idx is None:
            idx = self._selected_idx
        if idx is None:
            return
        pgn = self._games[idx]
        h   = extract_headers(pgn)
        win = tk.Toplevel(self)
        win.title("Editar cabeçalhos — Partida {}".format(idx + 1))
        win.configure(bg=self.BG2)
        win.geometry("400x400")
        win.grab_set()
        tk.Label(win, text="Editar cabeçalhos",
                 font=("Tahoma",10,"bold"), bg=self.ACCENT, fg="#FFFFFF",
                 pady=6, padx=12, anchor="w").pack(fill="x")
        campos_frame = tk.Frame(win, bg=self.BG2)
        campos_frame.pack(fill="x", padx=10, pady=8)
        fields = {}
        for campo in ["White","Black","Event","Site","Date","Round",
                      "Result","ECO","Annotator"]:
            row = tk.Frame(campos_frame, bg=self.BG2)
            row.pack(fill="x", pady=2)
            tk.Label(row, text="{}:".format(campo), width=12,
                     font=("Tahoma",8), bg=self.BG2,
                     fg=self.TEXT_DIM, anchor="w").pack(side="left")
            var = tk.StringVar(value=h.get(campo, ""))
            e = tk.Entry(row, textvariable=var, font=("Tahoma",9),
                         bg=self.BG, fg=self.TEXT, insertbackground=self.TEXT,
                         relief="solid", bd=1)
            e.pack(side="left", fill="x", expand=True)
            fields[campo] = var

        def aplicar():
            pgn_novo  = self._games[idx]
            h_atual   = extract_headers(pgn_novo)
            for campo, var in fields.items():
                novo   = var.get()
                antigo = h_atual.get(campo)
                if antigo is not None:
                    pgn_novo = pgn_novo.replace(
                        '[{} "{}"]'.format(campo, antigo),
                        '[{} "{}"]'.format(campo, novo))
                elif novo:
                    pgn_novo = '[{} "{}"]\n'.format(campo, novo) + pgn_novo
            self._games[idx] = pgn_novo
            self._modified   = True
            self._pos_cache.pop(idx, None)
            self._filtrar()
            self._update_title()
            win.destroy()

        btns = tk.Frame(win, bg=self.BG2)
        btns.pack(fill="x", padx=10, pady=(4,10))
        tk.Button(btns, text="Aplicar", command=aplicar,
                  font=("Tahoma",9), bg=self.ACCENT, fg="#FFFFFF",
                  relief="flat", cursor="hand2", pady=4
                  ).pack(side="left", fill="x", expand=True, padx=(0,4))
        tk.Button(btns, text="Cancelar", command=win.destroy,
                  font=("Tahoma",9), bg=self.BG3, fg=self.TEXT,
                  relief="flat", cursor="hand2", pady=4
                  ).pack(side="left", fill="x", expand=True)


if __name__ == "__main__":
    app = PGNDatabaseApp()
    app.mainloop()
