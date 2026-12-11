#!/usr/bin/env python3
"""Build the generated pages from src/.

planning/index.html
  src/planning.template.html  page markup, styles and app code
  src/schedule.js             pure scheduling logic (tested in tests/), inlined at /*SCHED*/

frohe-festtage/index.html (the Lunch-Check Christmas crossword)
  src/lunch-check/raetsel.txt    solution word, questions and answers, texts
  src/lunch-check/template.html  page markup, styles and app code
  src/crossword.py               lays out and checks the crossword (tested in tests/)

Run: python3 build.py
"""
import html
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / 'src'))
import crossword  # noqa: E402

ROOT = Path(__file__).parent
SUPABASE_URL = 'https://bockhqjqeqwgjtlvgdfz.supabase.co'
SUPABASE_JS = 'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.117.2/dist/umd/supabase.js'


def current_key():
    """Reuse the Supabase publishable key already in the page. It is meant to be public;
    access is limited by the table's row-level security."""
    html = (ROOT / 'planning/index.html').read_text()
    start = html.index("key: '") + len("key: '")
    return html[start:html.index("'", start)]


def build_planning():
    template = (ROOT / 'src/planning.template.html').read_text()
    sched = (ROOT / 'src/schedule.js').read_text()
    core = sched.split('/*SCHED-START*/')[1].split('/*SCHED-END*/')[0].strip()
    key = current_key()
    head = (f'<script src="{SUPABASE_JS}"></script>\n'
            f"<script>const SUPABASE = {{ url: '{SUPABASE_URL}', key: '{key}' }};</script>\n")
    body = template.replace('/*SCHED*/', core).replace('/*SITE-HEAD*/', head)
    split = body.index('</style>') + len('</style>')
    page = (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">\n'
        '<meta name="robots" content="noindex, nofollow">\n'
        "<link rel=\"icon\" href=\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Ccircle cx='16' cy='16' r='13' fill='%23000'/%3E%3C/svg%3E\">\n"
        '<style>:root{padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}body{margin:0}img{max-width:100%}[hidden]{display:none!important}</style>\n'
        + body[:split] + '\n</head>\n<body>\n' + body[split:] + '\n</body>\n</html>\n'
    )
    (ROOT / 'planning/index.html').write_text(page)
    print('built planning/index.html', len(page), 'bytes')


def build_lunch_check():
    try:
        p = crossword.build((ROOT / 'src/lunch-check/raetsel.txt').read_text())
    except crossword.ContentError as e:
        sys.exit(f'\nRätsel: {e}\n(nichts gebaut; src/lunch-check/raetsel.txt anpassen und nochmals python3 build.py)')
    data = {k: v for k, v in p.items() if k not in ('letters', 'crossings')}
    for w in data['words']:   # keep "80 %" together when the clue wraps
        w['clue'] = w['clue'].replace(' %', '\u00a0%')
    # shifted letters, decoded in the page: keeps the answers out of plain sight in the source
    data['key'] = ''.join(chr((ord(ch) - 65 + 7 * i + 11) % 26 + 65) for i, ch in enumerate(p['letters']))
    blob = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    template = (ROOT / 'src/lunch-check/template.html').read_text()
    # the pamosch wordmark, used several times on the page: decorative, so no title or ids
    logo = (ROOT / 'logo.svg').read_text().strip()
    logo = logo.replace(' role="img" aria-labelledby="logo-title"', ' aria-hidden="true"')
    logo = logo.replace('<title id="logo-title">pamosch</title>', '')
    logo = logo.replace('<path ', '<path class="dot" ', 1)  # the first path is the logo's dot
    # link preview in Teams, Slack, WhatsApp etc.; the image is src/lunch-check/preview.html rendered to PNG
    url = 'https://www.pamosch.com/frohe-festtage/'
    title, desc = html.escape(p['title'] or 'Weihnachtsrätsel'), html.escape(p['subtitle'] or '')
    social = '\n'.join([
        f'<meta name="description" content="{desc}">',
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="pamosch">',
        '<meta property="og:locale" content="de_CH">',
        f'<meta property="og:url" content="{url}">',
        f'<meta property="og:title" content="{title}">',
        f'<meta property="og:description" content="{desc}">',
        f'<meta property="og:image" content="{url}preview.png">',
        '<meta property="og:image:type" content="image/png">',
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        '<meta property="og:image:alt" content="Ein schwarzes Geschenk mit roter Schleife über dem pamosch Logo">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<link rel="canonical" href="{url}">',
    ])
    page = (template.replace('/*SOCIAL*/', social).replace('/*TITLE*/', title)
            .replace('/*LOGO*/', logo).replace('/*PUZZLE*/', blob))
    out = ROOT / 'frohe-festtage/index.html'
    out.parent.mkdir(exist_ok=True)
    out.write_text(page)
    print(f"built frohe-festtage/index.html: {p['w']}×{p['h']}, {len(p['words'])} Wörter, "
          f"{p['crossings']} Kreuzungen, Lösungswort {p['solutionText']!r} (klein = Felder mit rotem Kreis)")
    print(crossword.preview(p))


def main():
    build_planning()
    build_lunch_check()


if __name__ == '__main__':
    main()
