"""Shared navigation and head assets for full and partial builds."""
import html
import re
from collections import namedtuple
from html.parser import HTMLParser

if __package__:
    from . import site_header
else:
    import site_header


def ga_snippet(ga_id):
    ga_id = html.escape(ga_id, quote=True)
    return (
        '<!-- AUTO:GA:START -->\n'
        f'<script async src="https://www.googletagmanager.com/gtag/js?id={ga_id}"></script>\n'
        '<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}'
        f"gtag('js',new Date());gtag('config','{ga_id}');</script>\n"
        '<!-- AUTO:GA:END -->\n'
    )


def ensure_ga(text, ga_id):
    text = re.sub(r"<!-- AUTO:GA:START -->.*?<!-- AUTO:GA:END -->\n?", "", text, flags=re.DOTALL)
    if ga_id and "</head>" in text:
        text = text.replace("</head>", ga_snippet(ga_id) + "</head>", 1)
    return text


# ヒートマップ（Microsoft Clarity・プロジェクト「バスケまとめ」）。2026-11-07 本人「今後すべてのサイトにヒートマップを入れる」
CLARITY_ID = "z9kto3yxr3"


def clarity_snippet(cid=CLARITY_ID):
    return (
        '<!-- AUTO:CLARITY:START -->\n'
        '<script type="text/javascript">(function(c,l,a,r,i,t,y){c[a]=c[a]||function(){(c[a].q=c[a].q||[]).push(arguments)};'
        't=l.createElement(r);t.async=1;t.src="https://www.clarity.ms/tag/"+i;y=l.getElementsByTagName(r)[0];y.parentNode.insertBefore(t,y);})'
        f'(window, document, "clarity", "script", "{cid}");</script>\n'
        '<!-- AUTO:CLARITY:END -->\n'
    )


def ensure_clarity(text, cid=CLARITY_ID):
    text = re.sub(r"<!-- AUTO:CLARITY:START -->.*?<!-- AUTO:CLARITY:END -->\n?", "", text, flags=re.DOTALL)
    if cid and "</head>" in text:
        text = text.replace("</head>", clarity_snippet(cid) + "</head>", 1)
    return text


DEFAULT_OG_IMAGE = "https://basuke-matome.jp/og-default.png"
# ---- head の meta の読み取り（11/12 MINI8-OG-TAGS-QA）。
# 正規表現では、属性の値の中の「>」・属性名の取り違え（data-property を property と見る等）・「=」前後の空白で
# 読み違えるため、標準の HTMLParser で読む。属性名は小文字・値は文字参照を戻して前後の空白を除く。
# script・style の中身と、head の外（body 以降）は見ない。thumb_auto も同じ関数を使う。
HeadMeta = namedtuple("HeadMeta", "start end raw attrs")


class _HeadMetaParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.state = "before"          # before → head → after
        self.found = []
        self.head_end = None           # 本物の </head> の位置（行, 列）

    def handle_starttag(self, tag, attrs):
        if self.state == "before" and tag == "head":
            self.state = "head"
        elif self.state == "head" and tag == "body":
            self.state = "after"
        elif self.state == "head" and tag == "meta":
            self.found.append((self.getpos(), self.get_starttag_text(), attrs))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if self.state == "head" and tag == "head":
            self.state = "after"
            self.head_end = self.getpos()


def _parse_head(text):
    parser = _HeadMetaParser()
    parser.feed(text)
    parser.close()
    return parser, [0] + [m.end() for m in re.finditer("\n", text)]


def head_end(text):
    """本物の </head> の始まりの位置（script の中の文字列などは数えない）。無ければ -1。"""
    parser, lines = _parse_head(text)
    if parser.head_end is None:
        return -1
    line, col = parser.head_end
    pos = lines[line - 1] + col
    return pos if text[pos:pos + 6].lower() == "</head" else -1


def head_metas(text):
    """head の中の meta を、元の文字列での位置・元のタグ文字列・属性 {小文字の名前: 値} の順で返す。"""
    parser, lines = _parse_head(text)
    out = []
    for (line, col), raw, attrs in parser.found:
        start = lines[line - 1] + col
        if text[start:start + len(raw)] != raw:          # 念のため：位置がずれたら同じ行から探し直す
            start = text.find(raw, lines[line - 1])
            if start < 0:
                raise ValueError("meta の位置を特定できません: " + raw[:80])
        values = {}
        for name, value in attrs:
            values.setdefault(name, (value or "").strip())
        out.append(HeadMeta(start, start + len(raw), raw, values))
    return out


def meta_keys(attrs):
    """property 属性と name 属性の値（小文字）。data-property などの別の属性は含めない。"""
    return {attrs.get("property", "").lower(), attrs.get("name", "").lower()} - {""}


def remove_head_metas(text, drop):
    """head の中の meta のうち drop(属性) が真のものを、行の前の空白・後ろの改行ごと外す。ほかは1文字も変えない。"""
    for m in reversed(head_metas(text)):
        if drop(m.attrs):
            start, end = m.start, m.end
            while start > 0 and text[start - 1] in " \t":
                start -= 1
            if text[end:end + 1] == "\n":
                end += 1
            text = text[:start] + text[end:]
    return text


def has_meta(text, attr, value):
    """head の中に attr 属性（完全一致）の値が value（大文字小文字は問わない）の meta があるか。"""
    value = value.lower()
    return any(m.attrs.get(attr, "").lower() == value for m in head_metas(text))


_has_meta = has_meta


def ensure_default_og(text):
    """自分の画像を持たないページに、サイト共通のカード画像を付ける（X などで共有した時に出る画像）。
    自動サムネの og:image があるページには付けない。何度呼んでも同じ結果になる。"""
    text = remove_head_metas(text, lambda attrs: "data-default-og" in attrs)
    end = head_end(text)
    if end < 0 or has_meta(text, "property", "og:image"):
        return text
    tags = [("property", "og:image", DEFAULT_OG_IMAGE), ("property", "og:image:width", "1200"),
            ("property", "og:image:height", "630"), ("name", "twitter:card", "summary_large_image"),
            ("name", "twitter:image", DEFAULT_OG_IMAGE)]
    metas = "".join(f'<meta {k}="{v}" content="{c}" data-default-og>\n' for k, v, c in tags if not has_meta(text, k, v))
    return text[:end] + metas + text[end:]


ASSET_VERSION = "20270102-4"
THEME_CSS = f'<link rel="stylesheet" href="site.css?v={ASSET_VERSION}">'
SITE_JS = f'<script defer src="site.js?v={ASSET_VERSION}"></script>'
CALENDAR = ('<link rel="stylesheet" href="schedule-calendar.css?v=2">\n'
            '<script defer src="schedule-calendar.js?v=1"></script>')


class _Assets(HTMLParser):
    """Record exact source spans. Never reserialize an article or inline script."""
    def __init__(self):
        super().__init__()
        self.remove = []
        self.calendar = False
        self.article = 0
        self.script = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "article":
            self.article += 1
        if self.article:
            return
        if "schedule-calendar" in (a.get("class") or "").split():
            self.calendar = True
        if tag == "link" and "stylesheet" in (a.get("rel") or "").lower().split():
            self.remove.append((*self.getpos(), len(self.get_starttag_text())))
        if tag == "script" and re.search(r"(?:^|/)(?:site-nav|game-browser|site|schedule-calendar)\.js(?:[?#]|$)",
                                         a.get("src") or ""):
            self.script = self.getpos()

    def handle_endtag(self, tag):
        if tag == "article":
            self.article = max(0, self.article - 1)
        if tag == "script" and self.script:
            self.remove.append((*self.script, None))
            self.script = None


def ensure_theme_css(text):
    """Collect legacy links, including the old calendar link after its section."""
    parser = _Assets()
    parser.feed(text)
    lines = [0] + [m.end() for m in re.finditer("\n", text)]
    for line, col, length in reversed(parser.remove):
        start = lines[line - 1] + col
        if length is None:
            length = re.search(r"</script\s*>", text[start:], re.I).end()
        end = start + length
        if text[end:end+1] == "\n":
            end += 1
        text = text[:start] + text[end:]
    end = head_end(text)
    if end < 0:
        return text
    assets = [THEME_CSS, SITE_JS]
    if parser.calendar:
        assets.append(CALENDAR)
    return text[:end] + "\n".join(assets) + "\n" + text[end:]


def prepare(text, filename, cfg):
    """The same page shell on all publishing paths, including standalone saves."""
    text = site_header.enhance(text, filename, bool((cfg.get("x_list_url") or "").strip()))
    text = ensure(text, (cfg.get("ga4_id") or "").strip())
    if filename.startswith("article-"):
        text = ensure_next_dest(text)
    return text


def ensure(text, ga_id):
    return ensure_theme_css(ensure_clarity(ensure_default_og(ensure_ga(text, ga_id))))


# 12/15 Astra 意見 b1（木村さん「やる」）：記事の終わりに、次に見るページへのボタンを置く
NEXT_DEST = (
    '<!-- AUTO:NEXT:START -->\n'
    '<nav class="next-dest" aria-label="次に見る"><p class="next-dest-h">次に見る</p>'
    '<a href="next-games.html">Bリーグ 次の試合の登録選手ベスト5</a>'
    '<a href="cat-kekka.html">Bリーグ 試合結果</a>'
    '<a href="injury.html">Bリーグ IL一覧（けが・復帰）</a></nav>\n'
    '<!-- AUTO:NEXT:END -->\n'
)
_NEXT_RE = re.compile(r"\n?<!-- AUTO:NEXT:START -->.*?<!-- AUTO:NEXT:END -->\n?", re.DOTALL)


def ensure_next_dest(text):
    """記事ページだけに使う。記事（article.article）の閉じタグの直後に1つだけ置く。
    article の外に置くのは、サムネの「本文の指紋」（thumb_auto.article_text は article の中だけを読む）を
    変えないため。中に置くと全記事のサムネが作り直しの対象になる。"""
    text = _NEXT_RE.sub("", text)
    start = re.search(r'<article\b[^>]*class="[^"]*\barticle\b', text)
    if not start:
        return text
    end = text.find("</article>", start.end())
    if end == -1:
        return text
    pos = end + len("</article>")
    return text[:pos] + "\n" + NEXT_DEST + text[pos:]


# 記事の検索・共有向けの情報（12/15 木村さん「やる」。GPT-6.3 Astra の改善点）。
# head の中だけに入れる（article の中は変えないので、サムネの本文指紋は変わらない）。
# 前からある canonical・og:title などがあれば、そちらを残して足さない。何度呼んでも同じ結果。
SITE_URL = "https://basuke-matome.jp/"
SITE_NAME = "バスケまとめ"
TITLE_SUFFIXES = ("｜バスケまとめ", "｜Bリーグ まとめ")
_META_RE = re.compile(r"<!-- AUTO:META:START -->.*?<!-- AUTO:META:END -->\n?", re.DOTALL)


class _HeadInfoParser(HTMLParser):
    """head の中の link・meta・script の属性と title の文字を集める（属性の順・引用符の種類を問わない）。"""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.state = "before"
        self.links, self.metas, self.scripts, self.title = [], [], [], ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "").strip() for k, v in attrs}
        if self.state == "before" and tag == "head":
            self.state = "head"
        elif self.state == "head" and tag == "body":
            self.state = "after"
        elif self.state == "head":
            if tag == "link":
                self.links.append(a)
            elif tag == "meta":
                self.metas.append(a)
            elif tag == "script":
                self.scripts.append(a)
            elif tag == "title":
                self._in_title = True

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif self.state == "head" and tag == "head":
            self.state = "after"

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def ensure_article_meta(text, filename):
    """記事の head に canonical（無い時だけ）・og:title・og:description・og:site_name・og:locale・
    Article の構造化データを足す。別名の記事は何もしない。公開日は確かな元が無いので入れない。"""
    import json
    end = head_end(text)
    if end < 0:
        return text
    text = _META_RE.sub("", text[:end]) + text[end:]
    end = head_end(text)
    p = _HeadInfoParser()
    p.feed(text[:end] + "</head>")
    p.close()
    rels = lambda a: a.get("rel", "").lower().split()
    if any(m.get("name", "").lower() == "article-alias" for m in p.metas):
        return text  # 別名の記事は本体へ canonical を向けているので、何も足さない
    canon = next((a.get("href", "") for a in p.links if "canonical" in rels(a) and a.get("href")), "")
    url = canon or SITE_URL + filename
    title = p.title.strip()
    for suf in TITLE_SUFFIXES:
        if title.endswith(suf):
            title = title[:-len(suf)].strip()
            break
    meta = lambda key, attr: next((m.get("content", "") for m in p.metas if m.get(attr, "").lower() == key), "")
    desc, image = meta("description", "name"), meta("og:image", "property")
    esc = lambda s: html.escape(s, quote=True)
    tags = []
    if not canon:
        tags.append(f'<link rel="canonical" href="{esc(url)}">')
    for key, val in (("og:title", title), ("og:description", desc),
                     ("og:site_name", SITE_NAME), ("og:locale", "ja_JP")):
        if val and not meta(key, "property"):
            tags.append(f'<meta property="{key}" content="{esc(val)}">')
    if title and not any(s.get("type", "").lower() == "application/ld+json" for s in p.scripts):
        org = {"@type": "Organization", "name": SITE_NAME, "url": SITE_URL}
        ld = {"@context": "https://schema.org", "@type": "Article", "headline": title[:110],
              "url": url, "mainEntityOfPage": url, "inLanguage": "ja", "author": org, "publisher": org}
        if desc:
            ld["description"] = desc
        if image:
            ld["image"] = [image]
        body = json.dumps(ld, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        tags.append(f'<script type="application/ld+json">{body}</script>')
    if not tags:
        return text
    block = "<!-- AUTO:META:START -->\n" + "\n".join(tags) + "\n<!-- AUTO:META:END -->\n"
    return text[:end] + block + text[end:]
