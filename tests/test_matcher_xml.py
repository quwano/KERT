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


if __name__ == "__main__":
    unittest.main()
