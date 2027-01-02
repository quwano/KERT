"""段落末尾の<unk>の帰属と、そのために渡す「次の段落」のテスト（音声は空ファイルで代用）。

実行: python -m unittest tests.test_next_paragraph
"""
import contextlib
import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import textgrid

import epub.builder
import epub.builder_commonmark
import epub.builder_multi
from audio.textgrid.matcher import process_paragraph
from parsers.source_adapter import CommonMarkSourceAdapter, XMLSourceAdapter

try:
    import saxonche
except ImportError:
    saxonche = None


class TrailingUnknownTokenTest(unittest.TestCase):
    """段落末尾の、間の空いた<unk>がどちらの段落の発話かを判断できること。"""

    def _clips(self, paragraphs: list[str], tokens, is_xml: bool = False) -> list[list[tuple[float, float]]]:
        if is_xml:
            paragraphs = [f'<span data-index="1">{p}</span>' for p in paragraphs]
        result, span_id, tg_index = [], 0, 0
        for paragraph, following in zip(paragraphs, [*paragraphs[1:], None]):
            _, pars, span_id, tg_index = process_paragraph(
                paragraph, tokens, tg_index, span_id, "w", "x.xhtml", "a.mp3",
                highlight_mode="punctuation", is_xml=is_xml, next_paragraph=following,
            )
            result.append([tuple(float(v) for v in re.findall(r'clip(?:Begin|End)="([\d.]+)', p)) for p in pars])
        return result

    # 「1-01」が「いち」「ぜろいち」と間を空けて読まれ、2つの<unk>になった場合
    IMAGE_TOKENS = [("選べ", 0.0, 0.5), ("<unk>", 1.0, 1.4), ("<unk>", 1.9, 2.5), ("問", 2.8, 3.0), ("<unk>", 3.0, 3.2)]

    def test_image_description_in_two_parts(self):
        self.assertEqual(
            self._clips(["選べ。", "![1-01](a.svg)", "問4"], self.IMAGE_TOKENS),
            [[(0.0, 0.5)], [(1.0, 2.8)], [(2.8, 3.2)]],
        )

    def test_description_in_two_parts_xml(self):
        self.assertEqual(
            self._clips(["選べ。", "1-01", "問4"], self.IMAGE_TOKENS, is_xml=True),
            [[(0.0, 0.5)], [(1.0, 2.5)], [(2.8, 3.2)]],
        )

    def test_next_paragraph_starting_with_symbol(self):
        # 次の段落の先頭の記号は読まれないので、除いて比べる
        for is_xml, end in ((False, 2.8), (True, 2.5)):
            with self.subTest(is_xml=is_xml):
                paragraphs = ["選べ。", "1-01" if is_xml else "![1-01](a.svg)", "■問4"]
                self.assertEqual(
                    self._clips(paragraphs, self.IMAGE_TOKENS, is_xml), [[(0.0, 0.5)], [(1.0, end)], [(2.8, 3.2)]]
                )

    def test_next_paragraph_starting_with_unk_is_not_taken(self):
        # 次の段落が項番号の「2」で始まる場合は、2つ目の<unk>を取り込まない
        tokens = [("権能", 0.0, 0.5), ("を", 0.5, 0.6), ("<unk>", 0.6, 1.3),
                  ("<unk>", 1.6, 1.8), ("天皇", 2.3, 2.8), ("は", 2.8, 3.0)]
        paragraphs = ["権能を有しない。", "2　天皇は、"]
        self.assertEqual(self._clips(paragraphs, tokens), [[(0.0, 1.6)], [(1.6, 3.0)]])
        self.assertEqual(self._clips(paragraphs, tokens, is_xml=True), [[(0.0, 1.3)], [(1.6, 3.0)]])

    def test_closing_bracket_does_not_take_next_paragraph(self):
        # 「。」でspanを閉じた後に残る「」」や、記号だけの段落に、次の段落の<unk>を割り当てない
        tokens = [("定義", 0.0, 0.5), ("だ", 0.5, 0.7), ("<unk>", 1.0, 1.4),
                  ("の", 1.4, 1.5), ("条文", 1.5, 2.0), ("は", 2.0, 2.2)]
        for paragraphs, expected in (
            (["「定義だ。」", "本則の条文は、"], [[(0.0, 0.7)], [(1.0, 2.2)]]),
            (["定義だ。", "……", "本則の条文は、"], [[(0.0, 0.7)], [], [(1.0, 2.2)]]),
        ):
            for is_xml in (False, True):
                with self.subTest(paragraphs=paragraphs, is_xml=is_xml):
                    self.assertEqual(self._clips(paragraphs, tokens, is_xml), expected)


class BuilderTest(unittest.TestCase):
    """どの入力形式でも、次に処理する段落がprocess_paragraph()に渡されること。"""

    MARKDOWN = "前文\n\n# 第一章\n\n本文\n\n| 左 | 右 |\n|---|---|\n| 上 | 下 |\n\n![図](a.svg)\n\n## 第一節\n\n# 第二章\n\n末尾\n"
    XML = "<root><p>前文</p><title1>第一章</title1><p>本文</p><p>次</p><title2>第一節</title2><title1>第二章</title1><p>末尾</p></root>"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        Path("a.svg").write_text("<svg/>")
        for stem in ("audio", "b"):
            Path(f"{stem}.mp3").write_bytes(b"")
            tier = textgrid.IntervalTier("words", 0, 1)
            tier.add(0, 1, "本文")
            grid = textgrid.TextGrid("g", 0, 1)
            grid.append(tier)
            grid.write(f"{stem}.TextGrid")

    def _check(self, module, build, files: int, minimum: int) -> None:
        with patch.object(module, "process_paragraph", wraps=module.process_paragraph) as process, \
                contextlib.redirect_stdout(io.StringIO()):
            build()
        calls = [(c.args[0], c.kwargs["next_paragraph"]) for c in process.call_args_list]
        self.assertEqual(len(calls) % files, 0)
        size = len(calls) // files
        self.assertGreaterEqual(size, minimum)
        for start in range(0, len(calls), size):
            one_file = calls[start:start + size]
            self.assertEqual([n for _, n in one_file], [p for p, _ in one_file[1:]] + [None])

    def _commonmark(self, text: str, stem: str = "audio") -> CommonMarkSourceAdapter:
        Path(f"{stem}.md").write_text(text, encoding="utf-8")
        return CommonMarkSourceAdapter(f"{stem}.md")

    def _xml(self, stem: str = "audio") -> XMLSourceAdapter:
        Path(f"{stem}.xml").write_text(self.XML, encoding="utf-8")
        return XMLSourceAdapter(f"{stem}.xml")

    def test_commonmark(self):
        module = epub.builder_commonmark
        for text, minimum in ((self.MARKDOWN, 11), ("一つ目\n\n二つ目\n\n三つ目\n", 3)):
            with self.subTest(text=text):
                adapter = self._commonmark(text)
                self._check(module, lambda: module.build_commonmark_epub(
                    "本", adapter, "o.epub", Path("audio.TextGrid"), Path("audio.mp3")), 1, minimum)

    def test_commonmark_folder(self):
        module = epub.builder_commonmark
        adapters = [self._commonmark(self.MARKDOWN), self._commonmark(self.MARKDOWN, "b")]
        self._check(module, lambda: module.build_commonmark_multi_epub(
            "本", adapters, "o.epub", Path("."), Path(".")), 2, 11)

    @unittest.skipIf(saxonche is None, "saxonche がない環境では実行できない")
    def test_xml(self):
        module = epub.builder
        self._check(module, lambda: module.build_complete_epub(
            "本", self._xml(), "punctuation", None, "o.epub", "ja"), 1, 7)

    @unittest.skipIf(saxonche is None, "saxonche がない環境では実行できない")
    def test_xml_folder(self):
        module = epub.builder_multi
        adapters = [self._xml(), self._xml("b")]
        self._check(module, lambda: module.build_multi_epub(
            "本", adapters, "o.epub", Path("."), Path("."), "punctuation", None, "ja"), 2, 7)


if __name__ == "__main__":
    unittest.main()
