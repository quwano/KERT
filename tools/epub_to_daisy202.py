"""KERT が生成した EPUB3 を DAISY 2.02 に変換するスタンドアロンツール。

使い方:
    python -m tools.epub_to_daisy202 book.epub [-o 出力フォルダ] [--overwrite]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.exceptions import EpubGenerationError  # noqa: E402
from daisy import convert_epub_to_daisy202  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="EPUB3 (Media Overlay) → DAISY 2.02 変換")
    parser.add_argument("epub", type=Path, help="EPUB3 ファイルまたは展開済みフォルダ")
    parser.add_argument("-o", "--output", type=Path, help="出力フォルダ（省略時: <EPUB名>_daisy）")
    parser.add_argument("--overwrite", action="store_true",
                        help="既存の DAISY 出力フォルダ（ncc.html を含む）を上書きする")
    args = parser.parse_args()
    try:
        result = convert_epub_to_daisy202(args.epub, args.output, overwrite=args.overwrite)
    except EpubGenerationError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 1
    if result.warnings:
        print(f"警告 {len(result.warnings)} 件（上記ログを参照）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
