"""XML入力のマッチングの回帰テスト。

実行: python -m unittest tests.test_matcher_xml
"""
import re
import unittest

from audio.textgrid.matcher import process_xml_paragraph


def run(segments: list[str], tokens: list[tuple[str, float, float]], tg_index: int = 0):
    """segmentsをXSLTの出力と同じ形のspanにして照合する。

    (spanの文字列, 発話区間。なければNone) のリストと、次のtg_indexを返す。
    """
    paragraph = "".join(f'<span data-index="{i}">{s}</span>' for i, s in enumerate(segments))
    xhtml, pars, _, next_index = process_xml_paragraph(
        paragraph, tokens, tg_index, 0, "w", "x.xhtml", "a.mp3"
    )
    clips = {
        re.search(r'#(w\d+)', p).group(1): tuple(float(v) for v in re.findall(r'clip(?:Begin|End)="([\d.]+)', p))
        for p in pars
    }
    spans = re.findall(r'<span id="(w\d+)">(.*?)</span>', xhtml)
    return [(text, clips.get(el_id)) for el_id, text in spans], next_index


def seconds(words: str) -> list[tuple[str, float, float]]:
    return [(w, float(i), float(i + 1)) for i, w in enumerate(words.split())]


class SymbolOnlySpanTest(unittest.TestCase):
    """句読点・括弧だけのspanが、直前のspanにまとめられること。"""

    def test_merged_into_previous_span(self):
        result, _ = run(["「本当？", "」、", "と聞いた。"], seconds("本当 と 聞いた"))
        self.assertEqual(result, [("「本当？」、", (0, 1)), ("と聞いた。", (1, 3))])

    def test_consecutive_symbol_spans(self):
        result, _ = run(["「行け！", "！", "」"], seconds("行け"))
        self.assertEqual(result, [("「行け！！」", (0, 1))])

    def test_symbol_with_markup(self):
        result, _ = run(["<u>赤。</u>", "<u>」、</u>", "青。"], seconds("赤 青"))
        self.assertEqual(result, [("<u>赤。</u><u>」、</u>", (0, 1)), ("青。", (1, 2))])

    def test_not_merged_across_other_elements(self):
        paragraph = '<td><span data-index="1">赤</span></td><td><span data-index="2">。</span></td>'
        xhtml, _, _, _ = process_xml_paragraph(paragraph, seconds("赤"), 0, 0, "w", "x", "a")
        self.assertIn('<td><span id="w0000">赤</span></td><td><span id="w0001">。</span></td>', xhtml)

    def test_curly_quotes_do_not_prevent_matching(self):
        result, _ = run(["“Yes,", "” I cried."], seconds("yes i cried"))
        self.assertEqual(result, [("“Yes,", (0, 1)), ("” I cried.", (1, 3))])


class LeadingSymbolTest(unittest.TestCase):
    """先頭に読まれない記号があっても、音声と対応付くこと。"""

    def test_heading_with_symbol(self):
        result, index = run(["■問①"], seconds("問 いち 次"))
        self.assertEqual((result, index), ([("■問①", (0, 2))], 2))


class UnknownTokenTest(unittest.TestCase):
    """MFAが認識できない<unk>が、次のspanや段落の発話を取り込まないこと。"""

    def test_paragraph_end_does_not_take_next_paragraph(self):
        # 段落末尾の「有しない」と次の段落の「2」がどちらも<unk>
        tokens = [("権能", 0.0, 0.5), ("を", 0.5, 0.6), ("<unk>", 0.6, 1.3),
                  ("<unk>", 1.6, 1.8), ("天皇", 2.3, 2.8), ("は", 2.8, 3.0)]
        first, index = run(["権能を有しない。"], tokens)
        second, _ = run(["2　天皇は、"], tokens, index)
        self.assertEqual(first + second, [("権能を有しない。", (0.0, 1.3)), ("2　天皇は、", (1.6, 3.0))])

    def test_repeated_unknown_words_are_separated(self):
        tokens = [("<unk>", 0.0, 0.5), ("<unk>", 0.9, 1.4), ("と", 1.8, 2.0), ("喚いた", 2.0, 2.5)]
        result, _ = run(["下りろ。", "下りろ。", "」と喚いた。"], tokens)
        self.assertEqual(
            result, [("下りろ。", (0.0, 0.5)), ("下りろ。", (0.9, 1.4)), ("」と喚いた。", (1.8, 2.5))]
        )

    def test_contiguous_unknown_tokens_stay_together(self):
        tokens = [("<unk>", 0.0, 0.5), ("<unk>", 0.5, 0.9), ("次", 1.3, 1.5)]
        result, _ = run(["有しない。", "次。"], tokens)
        self.assertEqual(result, [("有しない。", (0.0, 0.9)), ("次。", (1.3, 1.5))])


if __name__ == "__main__":
    unittest.main()
