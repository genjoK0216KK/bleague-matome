"""Shared site header, current section, and progressive navigation assets."""
import re
from html import escape

LINKS = [('index.html', 'ホーム'), ('next-games.html', '次の試合'),
         ('cat-kekka.html', '試合結果'), ('stats.html', 'スタッツ'), ('injury.html', 'IL一覧'),
         ('cat-sokuho.html', '速報'), ('cat-iseki.html', '移籍情報'),
         ('cat-data.html', '順位・日程'), ('matome.html', 'まとめ')]
LOGO = ('<a class="logo" href="/" aria-label="バスケまとめ トップページ">'
        '<img class="brand-logo" src="basuke-matome-logo-dark.svg" width="240" height="45" alt="バスケまとめ">'
        '<span class="brand-sub">非公式ファンサイト</span></a>')
BRAND_HEAD = ('<link rel="icon" href="favicon.ico" sizes="any">\n'
              '<link rel="icon" type="image/svg+xml" href="favicon.svg">\n'
              '<link rel="icon" type="image/png" sizes="32x32" href="favicon-32.png">\n'
              '<link rel="icon" type="image/png" sizes="16x16" href="favicon-16.png">\n'
              '<link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png">\n'
              '<link rel="manifest" href="site.webmanifest">\n'
              '<meta name="theme-color" content="#090B0E">\n')


def brand_head(text):
    # Match complete quoted attributes, including the old inline SVG data URI.
    pattern = r"<(?:link|meta)\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>[ \t]*\n?"
    def keep_or_remove(match):
        tag = match.group(0)
        if re.search(r"(?:rel=[\"'](?:icon|shortcut icon|apple-touch-icon|manifest)[\"']|name=[\"']theme-color[\"'])", tag, re.I):
            return ''
        return tag
    text = re.sub(pattern, keep_or_remove, text, flags=re.I)
    return text.replace('</head>', BRAND_HEAD + '</head>', 1)


def current_section(filename, content=''):
    if filename in {path for path, _ in LINKS} or filename == 'x.html':
        return filename
    if filename.startswith('article-stats-'):
        return 'stats.html'
    if filename.startswith('article-preview-'):
        return 'next-games.html'
    if filename.startswith(('article-games-', 'article-results-', 'article-result-highlight-')):
        return 'cat-kekka.html'
    for category in ('kekka', 'sokuho', 'iseki', 'data'):
        if filename.startswith('cat-' + category + '-'):
            return 'cat-' + category + '.html'
        if filename.startswith('article-') and re.search(r'class=["\'][^"\']*\btag\b[^"\']*\b' + category + r'\b', content):
            return 'cat-' + category + '.html'
    if filename in ('standings.html', 'standings-one-next.html'):
        return 'cat-data.html'
    if filename == 'results.html':
        return 'cat-kekka.html'
    return None


def render(filename='', content='', x_enabled=False):
    current = current_section(filename, content)
    links = LINKS + ([('x.html', 'クラブX')] if x_enabled else [])
    nav = []
    for href, label in links:
        attribute = (' aria-current="' + ('page' if filename == href else 'location') + '"') if href == current else ''
        nav.append(f'<a href="{escape(href)}"{attribute}>{escape(label)}</a>')
    return ('<a class="skip" href="#content">本文へ移動</a>'
            '<header class="mast"><div class="shell">' + LOGO
            + '<button hidden type="button" aria-expanded="false" aria-controls="menu">'
            + '<span aria-hidden="true"></span>メニュー</button>'
            + '<nav id="menu" aria-label="メインメニュー">'
            + ''.join(nav) + '</nav></div></header>')


def enhance(text, filename='', x_enabled=False):
    before, main, rest = text.partition('<main')
    if not main:
        return text
    # Only the page header can change, never the headers inside an article.
    pattern = r'(?:<a class="skip"[^>]*>.*?</a>\s*)?<header\b[^>]*>.*?</header>'
    header = render(filename, text, x_enabled)
    before, replaced = re.subn(pattern, lambda _: header, before, count=1, flags=re.DOTALL)
    if not replaced and '<body' in before:
        before += header
    section = ('index' if filename == 'index.html' else
               'cat-kekka' if filename.startswith('cat-kekka') else
               'stats' if filename == 'stats.html' or filename.startswith('article-stats-') else
               'article-daily' if filename.startswith(('article-daily-', 'article-analysis-')) else '')
    if section:
        def set_section(match):
            attrs = match[1]
            classes = re.search(r"""\bclass=["']([^"']*)["']""", attrs)
            if not classes:
                return f'<body{attrs} class="{section}">'
            names = classes[1].split()
            if section not in names:
                names.append(section)
            return '<body' + attrs[:classes.start(1)] + ' '.join(names) + attrs[classes.end(1):] + '>'
        before = re.sub(r'<body\b([^>]*)>', set_section, before, count=1)
    if not re.search(r'\bid\s*=', rest.partition('>')[0]):
        rest = rest.replace('>', ' id="content" tabindex="-1">', 1)
    return brand_head(before) + main + rest
