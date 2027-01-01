"""本のタイトルが、見出しではなくmetadata.txtから取られることのテスト（音声は生成しない）。

実行: python -m unittest tests.test_book_title
"""
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main
from core.config import get_language_config
from parsers.commonmark import HeadingInfo


class BookTitleTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        self.folder = Path(tmp.name)
        (self.folder / "book_metadata.txt").write_text("title: 本の名前\n", encoding="utf-8")

    def _book_title(self, process, source: Path) -> str:
        """処理を実行し、EPUB生成に渡された本のタイトルを返す。"""
        with patch.object(main, "generate_audio_with_textgrid"), \
                patch.object(main, "_handle_intermediate_files"), \
                patch.object(main, "_finalize_outputs"), \
                patch.object(main, "build_commonmark_epub") as build, \
                patch("epub.builder_commonmark.build_commonmark_epub", build), \
                contextlib.redirect_stdout(io.StringIO()):
            process(str(source), "punctuation", get_language_config("ja_JP"), False)
        return build.call_args.kwargs["book_title"]

    def test_commonmark(self):
        source = self.folder / "book.md"
        source.write_text("# 第一章\n\n本文\n\n# 第二章\n\n本文\n", encoding="utf-8")
        self.assertEqual(self._book_title(main.process_commonmark_file, source), "本の名前")

    def test_pdf(self):
        source = self.folder / "book.pdf"
        source.write_bytes(b"")
        with patch("parsers.source_adapter.PDFSourceAdapter") as adapter:
            adapter.return_value.get_heading_hierarchy.return_value = HeadingInfo(1, "第一章", "第一章")
            self.assertEqual(self._book_title(main.process_pdf_to_epub, source), "本の名前")


if __name__ == "__main__":
    unittest.main()
