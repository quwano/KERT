"""見出しのないXMLから作ったEPUBのタイトルのテスト（音声は空ファイルで代用）。

実行: python -m unittest tests.test_xml_titles
"""
import contextlib
import io
import os
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

from epub.builder import build_complete_epub
from epub.builder_multi import build_multi_epub

try:
    import saxonche  # noqa: F401
    import textgrid
    from parsers.source_adapter import XMLSourceAdapter
except ImportError:
    saxonche = None


@unittest.skipIf(saxonche is None, "saxonche または textgrid がない環境では実行できない")
class UntitledXmlTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)

    def _write_source(self, stem: str, body: str) -> "XMLSourceAdapter":
        Path(f"{stem}.xml").write_text(f"<root>{body}</root>", encoding="utf-8")
        Path(f"{stem}.mp3").write_bytes(b"")
        tier = textgrid.IntervalTier("words", 0, 2)
        tier.add(0, 1, "本文")
        tier.add(1, 2, "です")
        grid = textgrid.TextGrid("g", 0, 2)
        grid.append(tier)
        grid.write(f"{stem}.TextGrid")
        return XMLSourceAdapter(f"{stem}.xml")

    def _titles(self) -> tuple[list[str], list[str]]:
        """(目次の項目, 各章の<title>) を返す。"""
        with zipfile.ZipFile("o.epub") as z:
            nav = z.read("OEBPS/text/nav.xhtml").decode()
            chapters = [z.read(n).decode() for n in sorted(z.namelist()) if re.search(r"chapter\d+\.xhtml$", n)]
        return (
            re.findall(r'<a href="[^"]+">(.*?)</a>', nav),
            [re.search(r"<title>(.*?)</title>", c).group(1) for c in chapters],
        )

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


if __name__ == "__main__":
    unittest.main()
