"""CommonMarkの見出し解析で、本文が抜け落ちないことのテスト。

実行: python -m unittest tests.test_commonmark_parse
"""
import tempfile
import unittest
from pathlib import Path

from parsers.commonmark import TableData
from parsers.source_adapter import CommonMarkSourceAdapter


class CommonMarkParseTest(unittest.TestCase):
    def parse(self, text: str) -> tuple[list[tuple[int, str, list]], str]:
        """([(レベル, 見出し, 段落)], 読み上げテキスト) を返す。"""
        with tempfile.TemporaryDirectory() as tmp:
            source, reading = Path(tmp, "a.md"), Path(tmp, "a.txt")
            source.write_text(text, encoding="utf-8")
            adapter = CommonMarkSourceAdapter(str(source))
            adapter.generate_reading_text(str(reading))
            sections = [(s.heading.level, s.heading.title, s.paragraphs) for s in adapter.get_sections()]
            self.assertEqual([s.id for s in adapter.get_sections()],
                             [f"chapter{n}" for n in range(1, len(sections) + 1)])
            return sections, reading.read_text(encoding="utf-8")

    def test_repeated_top_level_headings(self):
        sections, reading = self.parse("# 甲\n\nあ\n\n## 甲一\n\nい\n\n# 乙\n\nう\n\n## 乙一\n\nえ\n\n# 丙\n\nお\n")
        self.assertEqual(sections, [(1, "甲", ["あ"]), (2, "甲一", ["い"]), (1, "乙", ["う"]),
                                    (2, "乙一", ["え"]), (1, "丙", ["お"])])
        self.assertEqual(reading, "甲\nあ\n甲一\nい\n乙\nう\n乙一\nえ\n丙\nお")

    def test_higher_level_heading_after_lower(self):
        sections, _ = self.parse("## 甲\n\nあ\n\n# 乙\n\nい\n\n## 乙一\n\nう\n")
        self.assertEqual(sections, [(2, "甲", ["あ"]), (1, "乙", ["い"]), (2, "乙一", ["う"])])

    def test_text_before_first_heading(self):
        sections, reading = self.parse("前書き\n\n# 甲\n\nあ\n")
        self.assertEqual(sections, [(1, "", ["前書き"]), (1, "甲", ["あ"])])
        self.assertEqual(reading, "前書き\n甲\nあ")

    def test_table_before_first_heading(self):
        sections, reading = self.parse("| 赤 | 青 |\n| --- | --- |\n| 一 | 二 |\n\n# 甲\n")
        self.assertIsInstance(sections[0][2][0], TableData)
        self.assertEqual(reading, "赤\n青\n一\n二\n甲")

    def test_front_matter_and_rules_are_not_a_chapter(self):
        for text in ("---\ntitle: x\n---\n\n# 甲\n\nあ\n", "***\n\n# 甲\n\nあ\n", "\n\n# 甲\n\nあ\n"):
            with self.subTest(text=text):
                self.assertEqual(self.parse(text)[0], [(1, "甲", ["あ"])])

    def test_no_headings(self):
        sections, reading = self.parse("あ\n\nい\n")
        self.assertEqual(sections, [])
        self.assertIn("あ", reading)
        self.assertIn("い", reading)


if __name__ == "__main__":
    unittest.main()
