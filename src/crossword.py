"""Crossword builder for the Lunch-Check page.

Reads the puzzle text (src/lunch-check/raetsel.txt), lays the answers out as a
connected crossword, picks the cells that spell the solution word, and checks the
result. Same text in, same puzzle out: the random layout search is seeded from the
content (plus VARIANTE, to ask for a different layout).

Errors that the person editing the text can fix raise ContentError with a German
message that says what to change.
"""
import hashlib
import math
import random
import unicodedata
from collections import Counter

ACROSS, DOWN = 'a', 'd'
STEP = {ACROSS: (0, 1), DOWN: (1, 0)}
KEYS = {
    'LÖSUNGSWORT': 'solution', 'LOESUNGSWORT': 'solution', 'LOSUNGSWORT': 'solution',
    'TITEL': 'title', 'UNTERTITEL': 'subtitle', 'GRUSS': 'greeting', 'GRUẞ': 'greeting',
    'VARIANTE': 'variant',
}
TARGET_RATIO = 1.15   # width / height the layout aims for: works on phones and desktops
ATTEMPTS = 150        # layout searches per build; the best one wins
MIN_WORDS = 4
W_CROSS, W_GROW, W_RATIO, L_AREA = 70, 0.4, 2, 0.04  # crossings first; tuned on the Lunch-Check words
L_CROSS = 8           # how much a crossing counts when the finished layouts are compared


class ContentError(Exception):
    pass


def normalize(text):
    """Letters as they go into the grid: Ä → AE, ß → SS, accents dropped, A-Z only."""
    s = text.upper().replace('Ä', 'AE').replace('Ö', 'OE').replace('Ü', 'UE').replace('ẞ', 'SS')
    s = unicodedata.normalize('NFKD', s)
    return ''.join(ch for ch in s if 'A' <= ch <= 'Z')


# ---------------------------------------------------------------- reading the text

def parse(text):
    data = {'title': '', 'subtitle': '', 'greeting': [], 'solution': '',
            'variant': 1, 'words': []}
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        head, sep, rest = line.partition(':')
        key = head.strip().upper()
        if sep and key in KEYS:
            field, value = KEYS[key], rest.strip()
            if field == 'greeting':
                data['greeting'].append(value)
            elif field == 'variant':
                if not value.isdigit():
                    raise ContentError(f'Zeile {no}: VARIANTE muss eine Zahl sein, z.B. „VARIANTE: 2“.')
                data['variant'] = int(value)
            else:
                data[field] = value
            continue
        if '=' in line:
            answer, clue = (part.strip() for part in line.split('=', 1))
            if not answer or not clue:
                raise ContentError(f'Zeile {no}: Antwort und Frage dürfen nicht leer sein: „{line}“.')
            data['words'].append({'answer': answer, 'clue': clue, 'line': no})
            continue
        raise ContentError(f'Zeile {no} verstehe ich nicht: „{line}“. '
                           'Erwartet wird „Antwort = Frage“ oder z.B. „TITEL: …“.')
    return data


def check(data):
    if not normalize(data['solution']):
        raise ContentError('Es fehlt das Lösungswort: eine Zeile „LÖSUNGSWORT: …“.')
    words = data['words']
    if len(words) < MIN_WORDS:
        raise ContentError(f'Es braucht mindestens {MIN_WORDS} Fragen, gefunden: {len(words)}.')
    seen = {}
    for w in words:
        w['key'] = normalize(w['answer'])
        if len(w['key']) < 2:
            raise ContentError(f'Zeile {w["line"]}: Die Antwort „{w["answer"]}“ ist zu kurz '
                               '(mindestens 2 Buchstaben).')
        if w['key'] in seen:
            raise ContentError(f'Zeile {w["line"]}: Die Antwort „{w["answer"]}“ steht schon '
                               f'in Zeile {seen[w["key"]]}.')
        seen[w['key']] = w['line']
    need = Counter(normalize(data['solution']))
    have = Counter(''.join(w['key'] for w in words))
    short = [f'{ch} ({n}× gebraucht, {have[ch]}× in den Antworten)'
             for ch, n in sorted(need.items()) if have[ch] < n]
    if short:
        raise ContentError('Das Lösungswort lässt sich nicht aus den Antworten bilden. Zu wenig: '
                           + ', '.join(short) + '. Eine Antwort mit diesen Buchstaben ergänzen.')


# ---------------------------------------------------------------- layout search

class Layout:
    def __init__(self):
        self.cells = {}      # (r, c) -> letter
        self.dirs = {}       # (r, c) -> directions of the words through it
        self.by_letter = {}  # letter -> [(r, c)]
        self.placed = {}     # word index -> (r, c, d)
        self.bounds = None   # (r0, c0, r1, c1)
        self.crossings = 0

    def fits(self, key, r, c, d):
        """Number of crossings if the word fits here, else -1. Classic rules: no
        letter touches another word side by side, and nothing sits right before or
        after the word, so every run of letters in the grid is exactly one answer."""
        dr, dc = STEP[d]
        n = len(key)
        if (r - dr, c - dc) in self.cells or (r + dr * n, c + dc * n) in self.cells:
            return -1
        cross = 0
        for i, ch in enumerate(key):
            p = (r + dr * i, c + dc * i)
            got = self.cells.get(p)
            if got is not None:
                if got != ch or d in self.dirs[p]:
                    return -1
                cross += 1
            elif (p[0] + dc, p[1] + dr) in self.cells or (p[0] - dc, p[1] - dr) in self.cells:
                return -1
        return cross if cross < n else -1

    def spots(self, key):
        out = set()  # sorted below: set order varies between runs, the layout must not
        for i, ch in enumerate(key):
            for (pr, pc) in self.by_letter.get(ch, ()):
                used = self.dirs[(pr, pc)]
                if len(used) == 2:
                    continue
                d = DOWN if ACROSS in used else ACROSS
                dr, dc = STEP[d]
                r, c = pr - dr * i, pc - dc * i
                x = self.fits(key, r, c, d)
                if x > 0:
                    out.add((r, c, d, x))
        return sorted(out)

    def grown(self, key, r, c, d):
        dr, dc = STEP[d]
        r1, c1 = r + dr * (len(key) - 1), c + dc * (len(key) - 1)
        if self.bounds is None:
            return (r, c, r1, c1)
        b = self.bounds
        return (min(b[0], r), min(b[1], c), max(b[2], r1), max(b[3], c1))

    def place(self, wi, key, r, c, d, cross=0):
        dr, dc = STEP[d]
        self.bounds = self.grown(key, r, c, d)
        for i, ch in enumerate(key):
            p = (r + dr * i, c + dc * i)
            if p not in self.cells:
                self.cells[p] = ch
                self.dirs[p] = set()
                self.by_letter.setdefault(ch, []).append(p)
            self.dirs[p].add(d)
        self.placed[wi] = (r, c, d)
        self.crossings += cross


def shape(b):
    h, w = b[2] - b[0] + 1, b[3] - b[1] + 1
    return h, w, abs(math.log((w / h) / TARGET_RATIO))


def attempt(keys, rng):
    order = sorted(range(len(keys)), key=lambda i: -len(keys[i]) + rng.uniform(0, 4))
    lay = Layout()
    lay.place(order[0], keys[order[0]], 0, 0, rng.choice((ACROSS, DOWN)))
    pending = order[1:]
    while pending:
        h, w, _ = shape(lay.bounds)
        area = h * w
        best = None
        for wi in pending:
            for (r, c, d, x) in lay.spots(keys[wi]):
                nh, nw, ratio = shape(lay.grown(keys[wi], r, c, d))
                s = x * W_CROSS - (nh * nw - area) * W_GROW - ratio * W_RATIO + rng.random()
                if best is None or s > best[0]:
                    best = (s, wi, r, c, d, x)
        if best is None:
            return None, pending
        _, wi, r, c, d, x = best
        lay.place(wi, keys[wi], r, c, d, x)
        pending.remove(wi)
    return lay, []



def word_cells(key, r, c, d):
    dr, dc = STEP[d]
    return [(r + dr * i, c + dc * i) for i in range(len(key))]


def rebuild(keys, lay, skip):
    """The layout without one word, or None if the others no longer hang together."""
    out = Layout()
    for wi, (r, c, d) in lay.placed.items():
        if wi == skip:
            continue
        x = out.fits(keys[wi], r, c, d)
        if x < 0:
            return None
        out.place(wi, keys[wi], r, c, d, x)
    owners = {}
    for wi, (r, c, d) in out.placed.items():
        for q in word_cells(keys[wi], r, c, d):
            owners.setdefault(q, []).append(wi)
    seen, todo = set(), [next(iter(out.placed))]
    while todo:
        wi = todo.pop()
        if wi in seen:
            continue
        seen.add(wi)
        r, c, d = out.placed[wi]
        todo += [o for q in word_cells(keys[wi], r, c, d) for o in owners[q] if o not in seen]
    return out if len(seen) == len(out.placed) else None


def improve(keys, lay, rng, rounds=4):
    """Take single words out again and put them back where they cross more words."""
    for _ in range(rounds):
        moved = False
        for wi in rng.sample(sorted(lay.placed), len(lay.placed)):
            r, c, d = lay.placed[wi]
            mine = sum(len(lay.dirs[q]) == 2 for q in word_cells(keys[wi], r, c, d))
            rest = rebuild(keys, lay, wi)
            if rest is None:
                continue
            h, w, _ = shape(rest.bounds)
            best = None
            for (r2, c2, d2, x) in rest.spots(keys[wi]):
                if x <= mine:
                    continue
                nh, nw, ratio = shape(rest.grown(keys[wi], r2, c2, d2))
                sc = x * W_CROSS - (nh * nw - h * w) * W_GROW - ratio * W_RATIO
                if best is None or sc > best[0]:
                    best = (sc, r2, c2, d2, x)
            if best:
                _, r2, c2, d2, x = best
                rest.place(wi, keys[wi], r2, c2, d2, x)
                lay, moved = rest, True
        if not moved:
            break
    return lay


# ---------------------------------------------------------------- solution cells

def match_solution(letters, cells):
    """Any assignment of solution letters to distinct cells (augmenting paths), or None."""
    cands = [[p for p, ch in cells.items() if ch == want] for want in letters]
    owner = {}

    def take(i, seen):
        for p in cands[i]:
            if p in seen:
                continue
            seen.add(p)
            if p not in owner or take(owner[p], seen):
                owner[p] = i
                return True
        return False

    for i in range(len(letters)):
        if not take(i, set()):
            return None
    out = [None] * len(letters)
    for p, i in owner.items():
        out[i] = p
    return out


def spread(picks):
    if len(picks) < 2:
        return 0.0
    near = [min(abs(a[0] - b[0]) + abs(a[1] - b[1]) for b in picks if b is not a) for a in picks]
    return min(near) + sum(near) / len(near)


def pick_solution(letters, cells, rng, tries=24):
    """Solution cells spread over the grid, or None if the letters are not there."""
    base = match_solution(letters, cells)
    if base is None:
        return None
    best, best_score = base, spread(base)
    by_letter = {}
    for p, ch in cells.items():
        by_letter.setdefault(ch, []).append(p)
    for _ in range(tries):
        picks = [None] * len(letters)
        used = set()
        order = sorted(range(len(letters)), key=lambda i: (len(by_letter[letters[i]]), rng.random()))
        ok = True
        for i in order:
            free = [p for p in by_letter[letters[i]] if p not in used]
            if not free:
                ok = False
                break
            if used:
                p = max(free, key=lambda q: min(abs(q[0] - u[0]) + abs(q[1] - u[1]) for u in used)
                        + rng.random() * 0.8)
            else:
                p = rng.choice(free)
            picks[i] = p
            used.add(p)
        if ok and spread(picks) > best_score:
            best, best_score = picks, spread(picks)
    return best


# ---------------------------------------------------------------- building

def build(text):
    data = parse(text)
    check(data)
    words = data['words']
    keys = [w['key'] for w in words]
    sol_letters = normalize(data['solution'])
    seed_src = '|'.join(keys) + '#' + sol_letters + '#' + str(data['variant'])
    rng = random.Random(int(hashlib.sha256(seed_src.encode()).hexdigest()[:16], 16))

    best = None
    stuck = Counter()
    sol_failed = 0
    for _ in range(ATTEMPTS):
        lay, left = attempt(keys, rng)
        if lay is None:
            stuck.update(left)
            continue
        lay = improve(keys, lay, rng)
        picks = pick_solution(sol_letters, lay.cells, rng)
        if picks is None:
            sol_failed += 1
            continue
        h, w, ratio = shape(lay.bounds)
        density = len(lay.cells) / (h * w)
        score = lay.crossings * L_CROSS + density * 30 - ratio * 8 - h * w * L_AREA + spread(picks) * 1.5
        if best is None or score > best[0]:
            best = (score, lay, picks)

    if best is None:
        if sol_failed:
            raise ContentError('Das Lösungswort passt in keine Anordnung: Buchstaben, die nur an '
                               'Kreuzungen vorkommen, zählen dort nur einmal. Eine Antwort mit den '
                               'Buchstaben des Lösungsworts ergänzen.')
        hard = ', '.join(f'„{words[i]["answer"]}“' for i, _ in stuck.most_common(3))
        raise ContentError(f'Nicht alle Antworten liessen sich verbinden. Am schwierigsten: {hard}. '
                           'Diese brauchen gemeinsame Buchstaben mit den anderen Antworten; '
                           'umformulieren oder eine weitere Antwort ergänzen.')

    _, lay, picks = best
    return finish(data, lay, picks)


def finish(data, lay, picks):
    r0, c0, r1, c1 = lay.bounds
    pos = sorted((r - r0, c - c0) for (r, c) in lay.cells)
    index = {p: i for i, p in enumerate(pos)}
    letters = ''.join(lay.cells[(r + r0, c + c0)] for r, c in pos)

    # numbered left to right (by column, then row), so clue 1 sits at the left edge
    starts = sorted({(r - r0, c - c0) for (r, c, d) in lay.placed.values()}, key=lambda p: (p[1], p[0]))
    number = {p: n for n, p in enumerate(starts, 1)}
    words = []
    for wi, (r, c, d) in lay.placed.items():
        w = data['words'][wi]
        p = (r - r0, c - c0)
        words.append({'n': number[p], 'd': d, 'r': p[0], 'c': p[1], 'len': len(w['key']),
                      'clue': w['clue']})
    words.sort(key=lambda w: (w['d'], w['n']))

    groups = [len(normalize(part)) for part in data['solution'].split()]
    groups = [g for g in groups if g]
    puzzle = {
        'w': c1 - c0 + 1, 'h': r1 - r0 + 1,
        'cells': [list(p) for p in pos],
        'letters': letters,
        'words': words,
        'solution': [index[(r - r0, c - c0)] for (r, c) in picks],
        'groups': groups,
        'solutionText': data['solution'].strip(),
        'title': data['title'], 'subtitle': data['subtitle'],
        'greeting': data['greeting'],
        'umlaut': any(len(normalize(w['answer'])) != sum(ch.isalpha() for ch in w['answer'])
                      for w in data['words']),
        'crossings': lay.crossings,
    }
    puzzle['id'] = hashlib.sha256(
        (letters + str(puzzle['cells']) + str(puzzle['solution'])).encode()).hexdigest()[:12]
    validate(puzzle, data)
    return puzzle


# ---------------------------------------------------------------- checking the result

def validate(p, data=None):
    """Raise AssertionError if the puzzle breaks any crossword rule."""
    cells = {tuple(rc): p['letters'][i] for i, rc in enumerate(p['cells'])}
    assert len(cells) == len(p['cells']), 'doppelte Felder'
    assert all(0 <= r < p['h'] and 0 <= c < p['w'] for r, c in cells), 'Feld ausserhalb'

    # every maximal run of 2+ letters is exactly one word, and vice versa
    runs = set()
    for (r, c) in cells:
        for d, (dr, dc) in STEP.items():
            if (r - dr, c - dc) in cells:
                continue
            n = 1
            while (r + dr * n, c + dc * n) in cells:
                n += 1
            if n >= 2:
                runs.add((r, c, d, n))
    placed = {(w['r'], w['c'], w['d'], w['len']) for w in p['words']}
    assert runs == placed, f'Raster und Wörter passen nicht: {sorted(runs ^ placed)}'

    # every cell belongs to a word, and the grid is connected
    covered = set()
    for w in p['words']:
        dr, dc = STEP[w['d']]
        covered |= {(w['r'] + dr * i, w['c'] + dc * i) for i in range(w['len'])}
    assert covered == set(cells), 'Feld ohne Wort'
    todo, seen = [next(iter(cells))], set()
    while todo:
        r, c = todo.pop()
        if (r, c) in seen:
            continue
        seen.add((r, c))
        todo += [q for q in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)) if q in cells]
    assert seen == set(cells), 'Raster ist nicht zusammenhängend'

    # numbering: one number per start cell, column by column (left to right)
    starts = sorted({(w['r'], w['c']) for w in p['words']}, key=lambda q: (q[1], q[0]))
    for w in p['words']:
        assert w['n'] == starts.index((w['r'], w['c'])) + 1, 'Nummerierung'

    # solution cells
    sol = p['solution']
    assert len(set(sol)) == len(sol), 'Lösungsfeld doppelt'
    assert sum(p['groups']) == len(sol), 'Lösungswort-Länge'
    if data is not None:
        assert ''.join(p['letters'][i] for i in sol) == normalize(data['solution']), 'Lösungswort'
        answers = sorted(w['key'] for w in data['words'])
        got = []
        for w in p['words']:
            dr, dc = STEP[w['d']]
            got.append(''.join(cells[(w['r'] + dr * i, w['c'] + dc * i)] for i in range(w['len'])))
        assert sorted(got) == answers, 'Antworten im Raster'


def preview(p):
    """The grid as text, solution cells in lower case."""
    grid = [['·'] * p['w'] for _ in range(p['h'])]
    sol = set(p['solution'])
    for i, (r, c) in enumerate(p['cells']):
        ch = p['letters'][i]
        grid[r][c] = ch.lower() if i in sol else ch
    return '\n'.join(' '.join(row) for row in grid)
