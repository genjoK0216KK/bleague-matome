import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import page_assets


class DefaultShareCard(unittest.TestCase):
    def test_page_without_image_gets_the_site_card_once(self):
        page = '<html><head><meta content="https://basuke-matome.jp/" property="og:url"/></head><body></body></html>'
        once = page_assets.ensure_default_og(page)
        self.assertIn('property="og:image" content="https://basuke-matome.jp/og-default.png" data-default-og', once)
        self.assertIn('name="twitter:card" content="summary_large_image" data-default-og', once)
        self.assertEqual(page_assets.ensure_default_og(once), once)

    def test_auto_thumbnail_wins_over_the_site_card(self):
        page = ('<html><head><meta property="og:image" content="https://basuke-matome.jp/og-default.png" data-default-og>\n'
                '<meta property="og:image" content="https://basuke-matome.jp/thumbs/auto/a-og.jpg" data-auto-thumb="x">\n'
                '</head></html>')
        out = page_assets.ensure_default_og(page)
        self.assertNotIn('data-default-og', out)
        self.assertIn('thumbs/auto/a-og.jpg', out)

    def test_existing_twitter_card_is_not_repeated(self):
        page = '<html><head><meta name="twitter:card" content="summary"></head></html>'
        out = page_assets.ensure_default_og(page)
        self.assertEqual(out.count('twitter:card'), 1)
        self.assertIn('og:image', out)

    # ---- 11/12 MINI8-OG-TAGS-QA：meta は HTMLParser で読む（空白・属性名の取り違え・値の中の「>」）

    def test_spaced_og_image_counts_as_an_image(self):
        page = '<html><head><meta property = "og:image" content = "https://basuke-matome.jp/x.jpg"></head><body></body></html>'
        self.assertEqual(page_assets.ensure_default_og(page), page)

    def test_uppercase_and_unquoted_og_image_counts(self):
        page = '<html><head><META PROPERTY=og:image CONTENT=https://basuke-matome.jp/x.jpg></head><body></body></html>'
        self.assertEqual(page_assets.ensure_default_og(page), page)

    def test_lookalike_attribute_is_not_an_image(self):
        page = '<html><head><meta name="description" data-property="og:image" content="d"></head><body></body></html>'
        out = page_assets.ensure_default_og(page)
        self.assertIn('property="og:image" content="https://basuke-matome.jp/og-default.png" data-default-og', out)

    def test_og_image_in_body_or_script_is_not_counted(self):
        page = ('<html><head><script>var s = \'<meta property="og:image" content="x">\';</script></head>'
                '<body><meta property="og:image" content="y"></body></html>')
        self.assertIn('data-default-og', page_assets.ensure_default_og(page))

    def test_default_card_with_greater_than_in_attribute_is_replaced_whole(self):
        page = ('<html><head><meta data-note="a > b" property="og:image" content="https://basuke-matome.jp/og-default.png" data-default-og>\n'
                '</head><body></body></html>')
        out = page_assets.ensure_default_og(page)
        self.assertNotIn('data-note', out)
        self.assertEqual(out.count('property="og:image"'), 1)
        self.assertEqual(page_assets.ensure_default_og(out), out)

    def test_remove_head_metas_changes_nothing_else(self):
        page = '<html><head>\n  <meta name="a" content="1">\n<meta name="b" content="2">\n</head><body><p>x</p></body></html>'
        out = page_assets.remove_head_metas(page, lambda a: a.get('name') == 'a')
        self.assertEqual(out, '<html><head>\n<meta name="b" content="2">\n</head><body><p>x</p></body></html>')

    def test_fake_head_end_in_script_is_not_used(self):
        page = '<html><head><script>var s = "</head>";</script>\n</head><body></body></html>'
        out = page_assets.ensure_default_og(page)
        self.assertIn('var s = "</head>";</script>\n<meta property="og:image"', out)
        self.assertEqual(page_assets.head_end(out), out.index('</head><body>'))



class ArticleMetaTest(unittest.TestCase):
    PAGE = ('<html><head><title>見出し A｜バスケまとめ</title>'
            '<meta name="description" content="説明&amp;です">'
            '<meta property="og:image" content="https://basuke-matome.jp/t.jpg"></head>'
            '<body><article class="article"><div class="pmeta"><span>2026.12.15</span></div>本文</article></body></html>')

    def test_adds_once_and_is_idempotent(self):
        a = page_assets.ensure_article_meta(self.PAGE, "article-x.html")
        self.assertEqual(a, page_assets.ensure_article_meta(a, "article-x.html"))
        self.assertIn('<link rel="canonical" href="https://basuke-matome.jp/article-x.html">', a)
        self.assertIn('<meta property="og:title" content="見出し A">', a)
        self.assertNotIn('datePublished', a)
        self.assertIn('"description":"説明&です"', a)
        self.assertEqual(a.split("<article")[1], self.PAGE.split("<article")[1])

    def test_keeps_existing_canonical_and_skips_alias(self):
        page = self.PAGE.replace("</head>", '<link href="https://basuke-matome.jp/y.html" rel="canonical"/></head>')
        a = page_assets.ensure_article_meta(page, "article-x.html")
        self.assertEqual(a.count('rel="canonical"'), 1)
        self.assertIn('"url":"https://basuke-matome.jp/y.html"', a)
        alias = page.replace("</head>", '<meta content="y.html" name="article-alias"/></head>')
        self.assertEqual(page_assets.ensure_article_meta(alias, "article-x.html"), alias)

    def test_single_quoted_alias_and_canonical(self):
        page = self.PAGE.replace("</head>", "<link rel='canonical' href='https://basuke-matome.jp/y.html'></head>")
        a = page_assets.ensure_article_meta(page, "article-x.html")
        self.assertEqual(a.count("canonical"), 1)
        alias = page.replace("</head>", "<meta name='article-alias' content='y.html'></head>")
        self.assertEqual(page_assets.ensure_article_meta(alias, "article-x.html"), alias)

    def test_head_text_in_script_and_body_is_untouched(self):
        page = self.PAGE.replace("<title>", "<script>var s='</head>';</script><title>")
        page = page.replace("本文", "本文<!-- AUTO:META:START -->残す<!-- AUTO:META:END -->")
        a = page_assets.ensure_article_meta(page, "article-x.html")
        self.assertIn("var s='</head>';", a)
        self.assertIn("本文<!-- AUTO:META:START -->残す<!-- AUTO:META:END -->", a)
        self.assertEqual(a, page_assets.ensure_article_meta(a, "article-x.html"))

    def test_only_site_suffix_is_removed(self):
        page = self.PAGE.replace("見出し A｜バスケまとめ", "A｜B の対戦")
        a = page_assets.ensure_article_meta(page, "article-x.html")
        self.assertIn('<meta property="og:title" content="A｜B の対戦">', a)

    def test_script_close_is_escaped(self):
        page = self.PAGE.replace("見出し A", "a</script><b")
        a = page_assets.ensure_article_meta(page, "article-x.html")
        self.assertNotIn('"headline":"a</script>', a)


if __name__ == '__main__':
    unittest.main()
