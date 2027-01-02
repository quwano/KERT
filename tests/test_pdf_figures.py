"""PDFから抽出した画像が変換後も残り、.mdから変換し直せることのテスト（音声は空ファイルで代用）。

実行: python -m unittest tests.test_pdf_figures
"""
import contextlib
import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import textgrid

import main
from core.config import get_language_config

try:
    import pdfplumber
    from PIL import Image
except ImportError:
    pdfplumber = Image = None

SIZE = 200


def make_pdf(color: bytes) -> bytes:
    """単色の画像を1枚だけ載せたPDFを作る。"""
    pixels = color * (SIZE * SIZE)
    content = f"q {SIZE} 0 0 {SIZE} 100 400 cm /Im0 Do Q".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R"
        b" /Resources << /XObject << /Im0 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB"
        b" /BitsPerComponent 8 /Length %d >>\nstream\n%s\nendstream" % (SIZE, SIZE, len(pixels), pixels),
    ]
    pdf = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    pdf += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return pdf + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)


def fake_audio(adapter, reading_text_path, wav_path, mp3_path, lang_config=None) -> None:
    adapter.generate_reading_text(reading_text_path)
    Path(wav_path).write_bytes(b"")
    Path(mp3_path).write_bytes(b"")
    tier = textgrid.IntervalTier("words", 0, 1)
    tier.add(0, 1, "<unk>")
    grid = textgrid.TextGrid("g", 0, 1)
    grid.append(tier)
    grid.write("audio.TextGrid")


@unittest.skipIf(pdfplumber is None, "pdfplumber と Pillow がない環境では実行できない")
class PdfFiguresTest(unittest.TestCase):
    RED, BLUE = b"\xff\x00\x00", b"\x00\x00\xff"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        self.folder = Path(tmp.name) / "books"
        self.folder.mkdir()

    def _convert(self, process, name: str, keep: bool, **kwargs) -> bytes:
        """変換し、EPUBに入った画像の左上の画素を返す。"""
        for old in self.folder.glob("*.epub"):
            old.unlink()
        with patch.object(main, "generate_audio_with_textgrid", fake_audio), \
                contextlib.redirect_stdout(io.StringIO()):
            process(str(self.folder / name), "punctuation", get_language_config("ja_JP"), keep, **kwargs)
        (book,) = self.folder.glob("*.epub")
        with zipfile.ZipFile(book) as z:
            (image,) = [n for n in z.namelist() if n.startswith("OEBPS/images/")]
            return bytes(Image.open(io.BytesIO(z.read(image))).getpixel((0, 0)))

    def _write_pdf(self, stem: str, color: bytes) -> None:
        (self.folder / f"{stem}.pdf").write_bytes(make_pdf(color))
        (self.folder / f"{stem}_metadata.txt").write_text("title: 本\n", encoding="utf-8")

    def test_markdown_can_be_converted_again(self):
        for stem in ("book", "資料 (1)[改]"):
            for keep in (False, True):
                with self.subTest(stem=stem, keep=keep):
                    self._write_pdf(stem, self.RED)
                    self.assertEqual(
                        self._convert(main.process_pdf_to_epub, f"{stem}.pdf", keep, heading_mode="visual"), self.RED)
                    # 2回続けて変換しても、画像が残っていること
                    for _ in range(2):
                        self.assertEqual(self._convert(main.process_commonmark_file, f"{stem}.md", keep), self.RED)

    def test_images_of_two_pdfs_are_not_mixed(self):
        self._write_pdf("a", self.RED)
        self._write_pdf("b", self.BLUE)
        for stem, color in (("a", self.RED), ("b", self.BLUE)):
            self.assertEqual(self._convert(main.process_pdf_to_epub, f"{stem}.pdf", False, heading_mode="visual"), color)
        self.assertEqual(self._convert(main.process_commonmark_file, "a.md", False), self.RED)

    def test_other_intermediate_files_are_not_deleted(self):
        # 残さない場合に、以前の変換で残した中間ファイルまで消さないこと
        kept = self.folder / "intermediate_products" / "audio.wav"
        kept.parent.mkdir()
        kept.write_bytes(b"x")
        self._write_pdf("a", self.RED)
        self._convert(main.process_pdf_to_epub, "a.pdf", False, heading_mode="visual")
        self.assertTrue(kept.exists())


if __name__ == "__main__":
    unittest.main()
