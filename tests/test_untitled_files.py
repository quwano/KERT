"""見出しのない入力から作ったEPUBのタイトルと本文のテスト（音声は空ファイルで代用）。

実行: python -m unittest tests.test_untitled_files
"""
import contextlib
import io
import os
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

import textgrid

from core.metadata_reader import BookMetadata
from epub.builder import build_complete_epub
from epub.builder_commonmark import build_commonmark_epub, build_commonmark_multi_epub
from epub.builder_multi import build_multi_epub
from parsers.source_adapter import CommonMarkSourceAdapter, XMLSourceAdapter

try:
    import saxonche
except ImportError:
    saxonche = None


class _EpubTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)

    def _write_audio(self, stem: str) -> None:
        """「本文です」を読み上げたことにするTextGridと、空の音声を作る。"""
        Path(f"{stem}.mp3").write_bytes(b"")
        tier = textgrid.IntervalTier("words", 0, 2)
        tier.add(0, 1, "本文")
        tier.add(1, 2, "です")
        grid = textgrid.TextGrid("g", 0, 2)
        grid.append(tier)
        grid.write(f"{stem}.TextGrid")

    def _titles(self) -> tuple[list[str], list[str]]:
        """(目次の項目, 各章の<title>) を返す。"""
        with zipfile.ZipFile("o.epub") as z:
            nav = z.read("OEBPS/text/nav.xhtml").decode()
            chapters = [z.read(n).decode() for n in sorted(z.namelist()) if re.search(r"chapter\d+\.xhtml$", n)]
        return (
            re.findall(r'<a href="[^"]+">(.*?)</a>', nav),
            [re.search(r"<title>(.*?)</title>", c).group(1) for c in chapters],
        )


@unittest.skipIf(saxonche is None, "saxonche がない環境では実行できない")
class UntitledXmlTest(_EpubTestCase):
    def _write_source(self, stem: str, body: str) -> XMLSourceAdapter:
        self._write_audio(stem)
        Path(f"{stem}.xml").write_text(f"<root>{body}</root>", encoding="utf-8")
        return XMLSourceAdapter(f"{stem}.xml")

    def test_single_file_uses_book_title(self):
        adapter = self._write_source("audio", "<p>本文です。</p>")
        with contextlib.redirect_stdout(io.StringIO()):
            build_complete_epub("本の名前", adapter, "punctuation", None, "o.epub", "ja")
        self.assertEqual(self._titles(), (["本の名前"], ["本の名前"]))

    def test_multiple_files_use_file_name(self):
        adapters = [
            self._write_source("01_前書き", "<p>本文です。</p>"),
            self._write_source("02_本編", "<title1>第一章</title1><p>本文です。</p>"),
        ]
        with contextlib.redirect_stdout(io.StringIO()):
            build_multi_epub("本の名前", adapters, "o.epub", Path("."), Path("."), "punctuation", None, "ja")
        self.assertEqual(self._titles(), (["01_前書き", "第一章"], ["01_前書き", "第一章"]))


class UntitledCommonMarkTest(_EpubTestCase):
    def _write_source(self, stem: str, body: str) -> CommonMarkSourceAdapter:
        self._write_audio(stem)
        Path(f"{stem}.md").write_text(body, encoding="utf-8")
        return CommonMarkSourceAdapter(f"{stem}.md")

    def test_folder_keeps_text_of_file_without_headings(self):
        adapters = [
            self._write_source("01_前書き", "本文です。\n"),
            self._write_source("02_本編", "# 本文\n\nです。\n"),
        ]
        with contextlib.redirect_stdout(io.StringIO()):
            build_commonmark_multi_epub("本の名前", adapters, "o.epub", Path("."), Path("."), "punctuation", None, "ja")
        nav, titles = self._titles()
        self.assertEqual(titles, ["01_前書き", "本文"])
        self.assertEqual([re.sub("<[^>]+>", "", t) for t in nav], ["01_前書き", "本文"])
        with zipfile.ZipFile("o.epub") as z:
            first = z.read("OEBPS/text/file1_chapter1.xhtml").decode()
            smil = z.read("OEBPS/smil/file1_chapter1.smil").decode()
        self.assertRegex(first, r'<p><span id="file1_chapter1_w0000">本文です。</span></p>')
        self.assertNotIn("<h1", first)
        self.assertIn('clipBegin="0.000s" clipEnd="2.000s"', smil)

    def test_text_before_first_heading_becomes_a_chapter(self):
        adapter = self._write_source("audio", "本文\n\n# です\n")
        with contextlib.redirect_stdout(io.StringIO()):
            # main.pyは、見出しがあれば最初の見出しを書籍タイトルとして渡す
            build_commonmark_epub("です", adapter, "o.epub", Path("audio.TextGrid"), Path("audio.mp3"),
                                  "punctuation", BookMetadata(title="本の名前"), "ja")
        self.assertEqual(self._titles()[1], ["本の名前", "です"])
        with zipfile.ZipFile("o.epub") as z:
            first, second = (z.read(f"OEBPS/text/chapter{n}.xhtml").decode() for n in (1, 2))
        self.assertRegex(first, r'<p><span id="chapter1_w0000">本文</span></p>')
        self.assertNotIn("<h1", first)
        self.assertRegex(second, r'<h1><span id="chapter2_w0001">です</span></h1>')

        with contextlib.redirect_stdout(io.StringIO()):
            build_commonmark_multi_epub("本の名前", [adapter], "o.epub", Path("."), Path("."), "punctuation", None, "ja")
        self.assertEqual(self._titles()[1], ["audio", "です"])


if __name__ == "__main__":
    unittest.main()
