"""句読点単位マッチングの回帰テスト。

実行: python -m unittest tests.test_matcher_sync
"""
import re
import unittest

from audio.textgrid.matcher import match_text_to_textgrid_punctuation


def run(text: str, words: str) -> list[tuple[str, float, float] | str]:
    """wordsを1語1秒のトークンとして照合し、(spanの文字列, 開始, 終了)を返す。

    spanの外に残ったテキストは文字列のまま返す。
    """
    tokens = [(w, float(i), float(i + 1)) for i, w in enumerate(words.split())]
    spans, pars, _, _ = match_text_to_textgrid_punctuation(
        text, tokens, 0, 0, "w", "x.xhtml", "a.mp3"
    )
    clips = [tuple(float(v) for v in re.findall(r'clip(?:Begin|End)="([\d.]+)', p)) for p in pars]
    result: list = []
    for s in spans:
        m = re.fullmatch(r'<span id="[^"]+">(.*)</span>', s, re.S)
        result.append((m.group(1), *clips.pop(0)) if m else s)
    return result


class UnmatchedTokenTest(unittest.TestCase):
    """照合できないトークンがあっても、本文がspanの外に残らないこと。"""

    def test_curly_apostrophe(self):
        self.assertEqual(
            run("I’ll go, he said.", "i'll go he said"),
            [("I’ll go,", 0, 2), (" he said.", 2, 4)],
        )

    def test_unmatched_token_at_group_head(self):
        self.assertEqual(
            run("御釈迦様は極楽のふちを、歩く。", "X は 極楽 の ふち を 歩く"),
            [("御釈迦様は極楽のふちを、", 0, 6), ("歩く。", 6, 7)],
        )

    def test_extra_token_does_not_abort_paragraph(self):
        self.assertEqual(
            run("朝に、昼に、夜に。", "X 朝 に 昼 に 夜 に"),
            [("朝に、", 1, 3), ("昼に、", 3, 5), ("夜に。", 5, 7)],
        )


if __name__ == "__main__":
    unittest.main()
