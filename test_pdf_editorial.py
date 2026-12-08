"""Regression checks and reproducible export of the Xadrez Basico sample."""
from pathlib import Path
import argparse
import re
import pymupdf
import pgn_database_qt as q


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--full', action='store_true')
    args = parser.parse_args()
    app = q.QApplication.instance() or q.QApplication([])
    root = Path(__file__).resolve().parent
    source = next((root.parent / 'Contexto Xadrez-PGN').glob('*partidas enriquecidas.pgn'))
    games = q.split_pgn_file(source.read_text(encoding='utf-8-sig'))
    scratch = root / 'tmp' / 'pdfs'
    scratch.mkdir(parents=True, exist_ok=True)

    # Test actual book records: text-only placeholders, original diagram and game.
    samples = [games[15], games[16], games[52]]
    smoke = scratch / 'editorial_smoke.pdf'
    q._gerar_pdf_lista(samples, str(smoke), source_path=str(source), colored_diag=True)
    with pymupdf.open(smoke) as doc:
        text = '\n'.join(page.get_text() for page in doc)
        assert not re.search(r'\bZ0\b', text), 'Null placeholder leaked into prose'
        assert 'Diagrama 13 (original)' in text
        assert 'Posição após' in text
        assert 'Sumário por capítulos e assuntos' in text
        assert '[%cal' not in text and '[%csl' not in text
        toc = doc.get_toc()
        assert len(toc) >= 4, toc
        assert all(1 <= row[2] <= len(doc) for row in toc)
        assert sum(len(p.get_links()) for p in doc) >= len(toc)
        # A regular body title must share its page with actual prose.
        entry = next(t for t in toc if 'Movimentos das Peças' in t[1])
        assert 'O Peão' in doc[entry[2]-1].get_text()
    print('Editorial sample passed.', flush=True)

    # The ordinary game export must continue working without book metadata.
    simple = '[Event "Teste"]\n[White "Brancas"]\n[Black "Pretas"]\n[Result "*"]\n\n1. e4 e5 2. Nf3 Nc6 *'
    regular = scratch / 'regular_smoke.pdf'
    q._gerar_pdf_lista([simple, simple], str(regular), auto_diag=False)
    with pymupdf.open(regular) as doc:
        assert 'Índice de Partidas' in '\n'.join(p.get_text() for p in doc)
    print('Regular export passed.', flush=True)

    if args.full:
        output = root / 'output' / 'pdf' / 'Agostini - Xadrez Basico - edicao refinada.pdf'
        q._gerar_pdf_lista(games, str(output), source_path=str(source), colored_diag=True)
        with pymupdf.open(output) as doc:
            pages = [p.get_text() for p in doc]
            text = '\n'.join(pages)
            assert not re.search(r'\bZ0\b', text)
            assert '[%cal' not in text and '[%csl' not in text
            assert 'Texto 1/1' not in text
            toc = doc.get_toc()
            original_entry=next(t for t in toc if t[1].startswith('Diagrama 13 -'))
            assert 'Diagrama 13 (original)' in pages[original_entry[2]-1]
            print('Chapters:', [t for t in toc if t[0] == 1], flush=True)
            print('Pages:', len(doc), 'Records:', len(games), 'Index entries:', len(toc), flush=True)
            # Render representative changed pages only; user reviews the full book.
            choices = {'index': 1}
            for key, title in [('text', 'Movimentos das Peças'), ('diagram', 'Diagrama 13'),
                               ('game', 'Capablanca - H. Steiner')]:
                entry = next(t for t in toc if title in t[1])
                choices[key] = entry[2]-1
            for key, page in choices.items():
                doc[page].get_pixmap(matrix=pymupdf.Matrix(1.35,1.35)).save(scratch / (key+'.png'))
        print('Output:', output, flush=True)


if __name__ == '__main__':
    main()
