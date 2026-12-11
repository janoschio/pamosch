"""Tests for src/crossword.py. Run: python3 tests/crossword_test.py"""
import random
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))
import crossword as x  # noqa: E402

x.ATTEMPTS = 60  # keep the tests quick; quality is not what they check


def raises(text, *needles):
    try:
        x.build(text)
    except x.ContentError as e:
        for n in needles:
            assert n in str(e), f'{n!r} not in {e}'
        return
    raise AssertionError('expected ContentError')


WORDS = """
Grittibänz = a
Samichlaus = b
Zimtstern = c
Fondue = d
Raclette = e
Glühwein = f
Tannenbaum = g
Geschenk = h
Kerze = i
"""

# normalising answers
assert x.normalize('Grittibänz') == 'GRITTIBAENZ'
assert x.normalize('Grüss Gott') == 'GRUESSGOTT'
assert x.normalize('Crème brûlée') == 'CREMEBRULEE'
assert x.normalize('Lunch-Check') == 'LUNCHCHECK'
assert x.normalize('straße') == 'STRASSE'

# the real content builds and passes validation
real = (ROOT / 'src/lunch-check/raetsel.txt').read_text()
p = x.build(real)
assert p['title'] and p['greeting']

# same text, same puzzle; another VARIANTE, (usually) another layout
assert x.build(real) == p
text = 'LÖSUNGSWORT: Frohe Feste\n' + WORDS.replace('Fondue', 'Fondue = d\nFeuer')
assert x.build(text) == x.build(text)
assert x.build(text)['id'] != x.build(text + '\nVARIANTE: 7')['id']

# solution word: spaces make groups, letters come from the grid
p = x.build('LÖSUNGSWORT: Gute Zeit\n' + WORDS)
assert p['groups'] == [4, 4]
assert p['umlaut']   # Grittibänz, Glühwein
assert ''.join(p['letters'][i] for i in p['solution']) == 'GUTEZEIT'

# content errors say what to fix
raises(WORDS, 'Lösungswort')
raises('LÖSUNGSWORT: Xylophon\n' + WORDS, 'X (1× gebraucht, 0×', 'Y ')
raises('LÖSUNGSWORT: Tanne\nKerze = a\nFondue = b\nKerze = c\nZimt = d', 'Zeile 4', 'Zeile 2')
raises('LÖSUNGSWORT: Tanne\nKerze = a\nFondue = b', 'mindestens 4')
raises('LÖSUNGSWORT: Tanne\nKerze = a\nFondue\nZimt = c\nBaum = d', 'Zeile 3')
raises('LÖSUNGSWORT: Ok\nKerze = a\nFondue = b\nZimt = c\nX = d', 'zu kurz')
raises('LÖSUNGSWORT: Ok\nVARIANTE: zwei\n' + WORDS, 'VARIANTE')
# QQQ shares no letter with the rest, so it can never be connected
raises('LÖSUNGSWORT: Tanne\n' + WORDS + '\nQQQ = z', 'QQQ')

# notes, blank lines, any order of keys, "=" inside a clue is fine
p = x.build('# note\n\nKerze = Wie viel ist 2 = 2?\nLösungswort: Ente\n' + WORDS.replace('Kerze = i', ''))
assert any('2 = 2' in w['clue'] for w in p['words'])

# random word lists: every puzzle that builds obeys all crossword rules
rng = random.Random(1)
pool = [w.upper() for w in (
    'apfel birne kirsche zitrone orange banane traube melone mango kiwi feige dattel '
    'pflaume quitte ananas papaya limette beere nuss mandel zimt honig zucker butter '
    'mehl salz pfeffer kaese brot suppe salat pasta reis linse bohne erbse tomate gurke'
).split()]
built = 0
for trial in range(25):
    words = rng.sample(pool, rng.randint(6, 14))
    sol = ''.join(rng.choice(words)[:3] for _ in range(2))
    body = f'LÖSUNGSWORT: {sol}\n' + '\n'.join(f'{w} = Frage {i}' for i, w in enumerate(words))
    try:
        p = x.build(body)
    except x.ContentError:
        continue
    built += 1
    x.validate(p)
    assert len(p['words']) == len(words)
assert built >= 20, built

print('all ok')
