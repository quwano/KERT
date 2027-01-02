# KERT - EPUB3 & DAISY4 Support Tool

**[English](./README.md)** | **日本語** | **[Deutsch](./README_de.md)**

![version](https://img.shields.io/github/v/release/quwano/KERT?label=version&color=brightgreen)
![license](https://img.shields.io/badge/license-GPL-green)
![platform](https://img.shields.io/badge/platform-MacOS%20Sequoia%2FTahoe%20Windows%2011-blue)

## このプロジェクトについて

KERT は、テキストファイルから **Media Overlay（音声同期）付き DAISY4/EPUB3フォーマットの電子書籍** を生成するツールです。Pythonで記述されています。

**DAISY 2.02** 形式での出力も可能です（[生成される DAISY 2.02 の構造](#生成される-daisy-202-の構造) を参照）。

入力形式として **CommonMark 拡張記法**（`.txt` / `.md`）、**XML 形式**（`.xml`）、**PDF 形式**（`.pdf`）に対応しています。

### 処理の流れ

```
入力ファイル (.txt / .md / .xml)
    ↓  テキスト解析・読み上げテキスト生成
    ↓  TTS（音声合成）で WAV 生成
    ↓  FFmpeg で MP3 変換
    ↓  Montreal Forced Aligner で音声アライメント（TextGrid 生成）
    ↓  XHTML + SMIL 生成・EPUB パッケージング
EPUB3 ファイル（音声同期付き）
    ↓  （出力形式で DAISY 2.02 を選んだ場合）EPUB3 → DAISY 2.02 変換
DAISY 2.02 フォルダ（ChattyBooks 等の DAISY 2.02 対応プレーヤー向け）

PDF 入力 (.pdf)
    ↓  pdfplumber: テキスト抽出・見出し検出（3種のモードから選択）
    ↓  Pillow: 図版抽出 → {PDF名}_figures/
    ↓  TTS → WAV → MP3 → TextGrid（MFA）→ EPUB パッケージング
EPUB3 ファイル（音声同期付き）
    ↓  （出力形式で DAISY 2.02 を選んだ場合）EPUB3 → DAISY 2.02 変換
DAISY 2.02 フォルダ（ChattyBooks 等の DAISY 2.02 対応プレーヤー向け）

PDF → Markdown 出力（音声なし）:
    ↓  pdfplumber: テキスト抽出
Markdown ファイル（.md）← yomikae・ルビ等を追記後、CommonMark として再処理可能
```

## 簡単インストール

macOS・Windows 向けのインストーラスクリプトを `easy_installer/` フォルダに用意しています。

OS・言語に合ったインストーラの選び方は **[`easy_installer/INSTALL_GUIDE.md`](./easy_installer/INSTALL_GUIDE.md)** を参照してください。

手動でインストールする場合は、[必要な環境](#必要な環境) の手順に従ってください。

## 使い方

### 実行方法

**Windows**: KERT フォルダ内の `start_kert.bat` をダブルクリックして起動します。

**macOS**: KERT フォルダ内の `start_kert.command` をダブルクリックして起動します。

起動すると以下のウィンドウが表示されます。

![KERT GUIスクリーンショット](docs/images/GUI.png)

以下の順に設定し、「実行 / Run」ボタンを押してください。

1. **言語**: 日本語 / English (US) / Deutsch から選択
2. **入力形式**: CommonMark (.txt/.md) / XML / PDF から選択
3. **処理モード**: 単一ファイル / フォルダ / PDF → MD 変換のみ から選択
4. **（PDF のみ）見出し検出**: レイアウト重視 / 法令文言 / 番号記号 から選択
5. **パス**: 入力ファイルまたはフォルダのパスを入力（「参照... / Browse...」ボタンまたはウィンドウへのドラッグ＆ドロップも可）
6. **出力形式**: EPUB3/DAISY4 / DAISY 2.02 / EPUB3/DAISY4 + DAISY 2.02 から選択
7. **中間ファイル**: 「中間ファイルを残す」をチェックすると処理後も中間ファイルが保持されます

処理中はウィンドウ下部のログエリアに進捗が表示されます。完了後にダイアログが表示されます。

### 終了方法

処理完了後にウィンドウを閉じてください（タイトルバーの閉じるボタン、または macOS では Cmd+Q）。

> **注意**: 処理中にウィンドウを閉じると、処理は即座に中断されます。生成途中の EPUB ファイルが残る場合があります。

コマンドラインから直接実行することもできます（上級者向け）:

```bash
# Windows
py -3.12 main.py

# macOS
python3 main.py
```

### 出力ファイル

生成される EPUB ファイルは入力ファイルと同じディレクトリに出力されます。

ファイル名の形式: `{入力ファイル名}_{モード番号}_{タイムスタンプ}.epub`

- モード番号: 選択した言語・形式・処理モードの番号を連結した文字列（例: `111`）
- タイムスタンプ: `YYYYMMDDHHmmss` 形式

例: `mybook_111_20250219143000.epub`

出力形式で DAISY 2.02 を選んだ場合は、EPUB と同じ場所に `{EPUB ファイル名（拡張子なし）}_daisy` フォルダが出力されます（例: `mybook_111_20250219143000_daisy/`）。「DAISY 2.02」のみを選んだ場合、変換元の EPUB は変換後に削除されます。

## ドキュメントの作り方

KERT は **CommonMark 拡張記法**、**XML 形式**、**PDF 形式** の 3 種類の入力形式に対応しています。いずれの形式でも、[書誌情報ファイル（metadata.txt）](#書誌情報ファイルmetadatatxt)の添付が必須です。

### CommonMark 拡張記法

拡張子 `.txt` または `.md` のテキストファイルに、CommonMark（Markdown）ベースの記法で記述します。

#### 見出しによる階層構造

`#`（1〜5 個）で見出しを記述します。見出しごとに EPUB 内の別ページ（XHTML ファイル）に分割され、目次（nav.xhtml）に階層構造として反映されます。

```markdown
# 書籍タイトル

最初の段落。

## 第一章

第一章の内容。

### 第一節

第一節の内容。
```

- `#` が最上位の見出し（h1）になります。
- 本のタイトルは、見出しではなく[書誌情報ファイル（metadata.txt）](#書誌情報ファイルmetadatatxt)の `title` から取得します。
- `##` 以降が章・節として階層化されます。
- `#` を章ごとに使うなど、同じレベルの見出しを何度使っても構いません。書いた順に章になります。
- 最初の見出しより前の本文は、見出しのない最初の章になります（先頭の YAML フロントマターは除きます）。
- 見出しがないファイルでも処理可能です。
- 見出しのない章の目次には、書籍のタイトル（フォルダ処理ではファイル名）が使用されます。

#### 書式記法一覧

| 記法 | 説明 | 例                 | EPUB での表示                   |
|------|------|-------------------|-----------------------------|
| `[漢字](-ふりがな)` | ルビ | `[首都](-しゅと)`| <ruby>首都<rt>しゅと</rt></ruby> |
| `[表示テキスト](+読み)` | 読み替え | `[本気](+まじ)`| 「本気」と表示、「まじ」と読み上げ           |
| `**テキスト**` | 太字 | `**重要**`| **重要**                      |
| `[テキスト]{.underline}` | 下線 | `[注意]{.underline}`| <u>注意</u>                   |
| `[テキスト]{.frame}` | 囲み枠 | `[　ア　]{.frame}`| 枠線付きテキスト                    |
| `~テキスト~` | 下付き文字 | `H~2~O`| H<sub>2</sub>O              |
| `^テキスト^` | 上付き文字 | `10^3^`| 10<sup>3</sup>              |
| `$数式$` | インライン数式（TeX） | `$x^2 + y^2$` | インライン MathML |
| `$$数式$$` | ブロック数式（TeX） | `$$\int_0^1 x\,dx$$` | ブロック MathML（中央揃え） |

- 読み替え記法 `[表示](+読み)` は、表示と音声読み上げを別々に指定したい場合に使います。
- 書式記法はネスト（入れ子）に対応しています。例: `[**太字の下線**]{.underline}`

#### 画像の挿入

```markdown
![代替テキスト](画像ファイルパス)
```

- 画像ファイルは入力ファイルと同じディレクトリに配置するか、相対パスで指定します。
- 画像は EPUB 内の `images/` ディレクトリにコピーされます。
- 対応形式: SVG, PNG, JPEG, GIF, WebP

#### 表（テーブル）

GFM（GitHub Flavored Markdown）パイプテーブル記法で表を記述します。

```markdown
| 列1 | 列2 | 列3 |
| --- | --- | --- |
| データA | データB | データC |
| データD | データE | データF |
```

- 1行目がヘッダー行（`<th>`）、3行目以降がデータ行（`<td>`）になります。
- 2行目（`---`）は区切り行で、列数を定義します。
- **セル単位でハイライト**されます。ヘッダーセル（`<th>`）も読み上げ対象です。
- 各セルには書式記法（ルビ、読み替え、太字など）を使用できます。

### XML 形式

> **XML エディタ**: XML 形式のドキュメントは、専用エディタ **[KERT XMLEditor](https://github.com/quwano/KERT_XMLEditor)** を使うと簡単に作成できます。スキーマに準拠した XML を GUI で編集でき、コードを直接記述する必要がありません。

XML スキーマ（`resources/document_schema.xsd`）に準拠した XML ファイルで記述します。

#### 基本構造

```xml
<?xml version="1.0" encoding="UTF-8"?>
<root>
  <title1>書籍タイトル</title1>
  <p>本文の段落です。</p>
  <p>次の段落です。</p>
</root>
```

ルート要素は `<root>` で、その直下に見出し要素（`title1`〜`title5`）と段落要素（`p`）を配置します。

#### 要素一覧

| 要素                                | 説明 | 例                                    |
|-----------------------------------|------|--------------------------------------|
| `<p>`                             | 段落 | `<p>本文テキスト</p>`                      |
| `<title1>`〜`<title5>`             | 見出し（レベル 1〜5） | `<title1>タイトル</title1>`              |
| `<ruby yomi="読み">親字</ruby>`       | ルビ | `<ruby yomi="しゅと">首都</ruby>`         |
| `<yomikae yomi="読み">表示</yomikae>` | 読み替え | `<yomikae yomi="まじ">本気</yomikae>`    |
| `<u>`                             | 下線 | `<u>下線テキスト</u>`                      |
| `<g>`                             | 強調（太字） | `<g>強調テキスト</g>`                      |
| `<frame>`                         | 囲み枠 | `<frame>ア</frame>`                     |
| `<sub>`                           | 下付き文字 | `<sub>2</sub>`                       |
| `<sup>`                           | 上付き文字 | `<sup>3</sup>`                       |
| `<math>`                          | MathML 数式 | `<math xmlns="...">...</math>`       |
| `<table>`                         | 表 | `<table>...</table>`                 |
| `<tr>`                            | 行 | `<tr>...</tr>`                       |
| `<th>`                            | 見出しセル | `<th>列名</th>`                       |
| `<td>`                            | データセル | `<td>値</td>`                         |

- 装飾要素はネストできます。例: `<u><g>太字の下線</g></u>`

#### 画像の挿入

```xml
<img src="photo.jpg" alt="小鳥の写真"/>
```

- 画像ファイルは入力ファイルと同じディレクトリに配置するか、相対パスで指定します。
- 画像は EPUB 内の `images/` ディレクトリにコピーされます。
- 対応形式: SVG, PNG, JPEG, GIF, WebP

#### 表（テーブル）

`<table>` 要素で表を記述します。

```xml
<table>
  <tr><th>列1</th><th>列2</th></tr>
  <tr><td>データA</td><td>データB</td></tr>
  <tr><td>データD</td><td>データE</td></tr>
</table>
```

- `<tr>` は行、`<th>` は見出しセル、`<td>` はデータセルです。
- **セル単位でハイライト**されます。`<th>` も読み上げ対象です。
- 各セルには装飾要素（`<ruby>`、`<u>` など）を使用できます。

#### 階層構造（title1〜title5）

`title1`〜`title5` を使用すると、見出しごとに EPUB 内で別ページに分割され、階層的な目次が生成されます。CommonMark の `#`〜`#####` に対応します。

```xml
<root>
  <title1>書籍タイトル</title1>
  <title2>第一章</title2>
  <p>第一章の内容。</p>
  <title3>第一節</title3>
  <p>第一節の内容。</p>
  <title2>第二章</title2>
  <p>第二章の内容。</p>
</root>
```

### PDF 形式（`.pdf`）

KERT は PDF ファイルからテキストと図版を抽出し、EPUB または Markdown を生成します。

> **注意**: テキストが埋め込まれた PDF のみ対応しています。スキャンした画像のみの PDF は非対応です。

#### 見出し検出モード

PDF 処理時に、以下の3種類の見出し検出モードから選択します：

| モード | 適した文書 | 検出方法 |
|--------|---------|---------|
| **1. レイアウト重視** | ウェブページ・デザイン文書等 | フォントサイズ・色・背景矩形 |
| **2. 法令文言** | 法令・規則・契約書等 | 第n章、第n条 等のパターン |
| **3. 番号付き・記号付き** | 報告書・マニュアル等 | ■、【...】、`1.`、`①`、`⑴` |

#### 見出しパターン設定ファイル

`resources/pdf_heading_patterns.json` に各モードの正規表現パターンが記載されています。このファイルを直接編集してパターンを追加・削除できます。

#### 図版の抽出

PDF に埋め込まれた画像は自動的に、PDF と同じ場所の `{PDF名}_figures/` フォルダに抽出され、生成した EPUB に組み込まれます。生成された `.md` ファイルはこの画像を参照するので、`.md` を編集して変換し直す場合は、フォルダを残しておいてください。Pillow（`pip install Pillow`）が必要です。

#### PDF → Markdown 出力

音声や EPUB を生成せず、PDF を Markdown ファイル（`.md`）として出力するモードもあります。生成した Markdown に yomikae・ルビ等を追記した後、CommonMark 入力として再処理できます。

---

### 書誌情報ファイル（metadata.txt）

EPUB の書誌情報（タイトル、著者など）を記載するテキストファイルです。**タイトルは必須**です。

本のタイトル（リーダーの本棚などに表示される名前）には、入力形式にかかわらず、常にこのファイルの `title` が使われます。原稿の見出し（`#` や `title1`）は、本のタイトルには使われません。

#### ファイル名の規則

- **単一ファイル入力**: 入力ファイルと同じディレクトリに `{入力ファイル名（拡張子なし）}_metadata.txt` を配置します。
  - 例: `mybook.txt` → `mybook_metadata.txt`
  - 例: `document.xml` → `document_metadata.txt`
- **フォルダ入力**: フォルダの親ディレクトリに `{フォルダ名}_metadata.txt` を配置します。
  - 例: フォルダ `chapters/` → 親ディレクトリに `chapters_metadata.txt`

#### フォーマット

UTF-8 エンコーディングのテキストファイルで、各行に `キー: 値` の形式で記述します。

```
title: 書籍タイトル
author: 著者名
contributor: 協力者
publisher: 出版社名
rights: (C) 2026 著者名
subject: ジャンル
```

| キー | 説明 | 必須 |
|------|------|------|
| `title` | 書籍タイトル | 必須 |
| `author` | 著者名 | |
| `contributor` | 協力者 | |
| `publisher` | 出版社名 | |
| `rights` | 権利表記 | |
| `subject` | ジャンル・分類 | |

#### アクセシビリティメタデータ

EPUB のアクセシビリティ情報を追加できます。

```
accessMode: textual
accessModeSufficient: textual
accessibilityFeature: index
accessibilityHazard: noFlashingHazard
accessibilityHazard: noMotionSimulationHazard
accessibilityHazard: noSoundHazard
accessibilitySummary: No special notes
```

各情報については[DAISYのサイト](https://kb.daisy.org/publishing/docs/metadata/schema.org/index.html)を参照してください。

### 単一ファイルとフォルダ（複数ファイル）

KERT は 2 つの処理モードに対応しています。

**単一ファイルモード**: 1 つの入力ファイルから 1 つの EPUB を生成します。音声ファイルは 1 つにまとまります。

**フォルダモード**: フォルダ内の複数ファイルをまとめて 1 つの EPUB を生成します。各ファイルが 1 チャプターになり、ファイルごとに個別の音声ファイルが生成されます。

```
chapters/
├── 01_prologue.txt    → chapter1.xhtml + chapter1.mp3
├── 02_chapter1.txt    → chapter2.xhtml + chapter2.mp3
└── 03_chapter2.txt    → chapter3.xhtml + chapter3.mp3
```

- ファイルはファイル名の自然順（数字部分を数値として比較）でソートされます。
- CommonMark の場合、`.txt` と `.md` の両方が収集対象です。
- XML の場合、`.xml` ファイルが収集対象です。
- フォルダの `_metadata.txt` は親ディレクトリに配置してください。

## 必要な環境

> **簡単インストールを使用した場合**: `easy_installer/` のインストーラスクリプトでセットアップした場合、このセクションの手順は**数式サポートを除いてすべて実施済み**です。数式サポート（オプション）のみ必要に応じて追加してください。

### Python

Python 3.12 以上が必要です（型ヒントに `X | None` 構文を使用しているため）。

### Conda / Montreal Forced Aligner (MFA)

音声とテキストのアライメント（どの単語が音声のどの位置に対応するかの解析）に [Montreal Forced Aligner (MFA)](https://montreal-forced-aligner.readthedocs.io/) を使用します。

#### Conda のインストール

MFA の実行環境として Conda が必要です。[Miniforge](https://github.com/conda-forge/miniforge) または [Miniconda](https://docs.anaconda.com/free/miniconda/) をインストールしてください。

> **Windows での注意**: KERT は conda の実行ファイルを自動的に検出します（PATH、環境変数 `CONDA_EXE`、`%USERPROFILE%\miniforge3` 等の一般的なインストールパスを順に検索）。自動検出で見つからない場合は、システム環境変数の PATH に Conda の `Scripts` ディレクトリを追加するか、環境変数 `CONDA_EXE` に conda.exe のフルパスを設定してください。

#### MFA のインストール

MFA は Conda 環境にインストールします。環境名はデフォルトで `mfa` です。

```bash
# Conda 環境の作成と MFA インストール
conda create -n mfa -c conda-forge montreal-forced-aligner
conda activate mfa
```

MFA のインストール後、使用する言語の辞書モデルと音響モデルをダウンロードしてください（詳細は「[MFA モデルのインストール](#mfa-モデルのインストール)」を参照）。

> **注意**: KERT の実行中に MFA は `conda run -n mfa` 経由で自動的に呼び出されるため、事前に `conda activate mfa` する必要はありません。

#### 日本語使用時の追加セットアップ

日本語の MFA モデル（`japanese_mfa`）は内部で spacy / sudachipy を使用します。MFA インストール後に以下のコマンドで追加パッケージをインストールしてください:

```bash
conda activate mfa
pip install spacy sudachipy sudachidict_core
```

### VOICEVOX（日本語のみ）

日本語の音声合成には [VOICEVOX](https://voicevox.hiroshiba.jp/) を使用します。

- VOICEVOX エンジンを起動した状態で KERT を実行してください。
- デフォルトの接続先は `http://localhost:50021` です。
- デフォルトのスピーカーは ID 109（東北イタコ）です。

英語・ドイツ語のみ使用する場合は VOICEVOX は不要です。

> **重要: VOICEVOX の利用規約について**
>
> VOICEVOX で生成した音声を含む EPUB を配布・公開する場合は、VOICEVOX の[利用規約](https://voicevox.hiroshiba.jp/term/)および使用したキャラクターごとの利用規約を必ず確認してください。キャラクターによっては商用利用の制限やクレジット表記の義務があります。KERT のデフォルト話者は「東北イタコ」（ID 109）です。利用規約の詳細は [東北イタコ公式サイト](https://voicevox.hiroshiba.jp/product/tohoku_itako/) を参照してください。

### macOS say / Windows SAPI（英語・ドイツ語）

英語・ドイツ語の音声合成には OS 組み込みの TTS を使用します。

- **macOS**: `say` コマンド（英語: Samantha、ドイツ語: Anna）
- **Windows**: PowerShell 経由で System.Speech.Synthesis（SAPI）を使用。macOS say と同じ言語設定で自動的にフォールバックされます。

> **Windows での注意**: 事前に対象言語の言語パックをインストールしておく必要があります。**Windows の設定 > 時刻と言語 > 言語と地域** から英語またはドイツ語を追加し、**音声**機能が有効になっていることを確認してください。

### FFmpeg

TTS が生成した WAV ファイルを MP3 に変換するために [FFmpeg](https://ffmpeg.org/) を使用します。

```bash
# macOS (Homebrew)
brew install ffmpeg

# Windows (Chocolatey)
choco install ffmpeg
```

`ffmpeg` コマンドにパスが通っていることを確認してください。

### pip パッケージ

```bash
pip install -r requirements.txt
```

インストールされるパッケージ:

| パッケージ | 用途 |
|-----------|------|
| `textgrid` | MFA が生成した TextGrid ファイルの読み込み |
| `saxonche` | XSLT 3.0 プロセッサ |
| `pdfplumber` | PDF テキスト・画像抽出 |
| `Pillow` | PDF 図版画像の保存 |

saxonche は XML 入力時の変換に使用します。CommonMark または PDF 入力のみの場合は不要です。
pdfplumber と Pillow は PDF 入力に必要です。Pillow は PDF 内の図版を抽出する場合にのみ必要です。

### 数式サポート（オプション）

CommonMarkファイル内の TeX 記法（`$...$`、`$$...$$`）および XML ファイル内の MathML（`<math>`）による数式入力に対応しています。この機能を使用するには、以下のツールが必要です。

| ツール | 用途 | インストール方法 |
|-------|------|--------------|
| [pandoc](https://pandoc.org/) | TeX → MathML 変換 | `brew install pandoc` / [pandoc.org](https://pandoc.org/installing.html) |
| [Node.js](https://nodejs.org/) | speech-rule-engine の実行環境 | `brew install node` / [nodejs.org](https://nodejs.org/) |
| [speech-rule-engine](https://github.com/zorkow/speech-rule-engine) | MathML → 読み上げテキスト変換 | 下記参照 |

#### 数式サポートの対応言語

数式の **EPUB への表示**（MathML）はすべての言語で動作します。ただし、数式の **音声読み上げ**（再生時の読み上げ）には、speech-rule-engine と MFA の両方が対象言語に対応している必要があります。

speech-rule-engine の対応言語については [speechruleengine.org](https://speechruleengine.org/) を参照してください。

| KERT 言語 | 数式表示 | 数式読み上げ |
|-----------|---------|------------|
| 日本語（ja_JP） | ✓ | ✗ 非対応（2026年3月現在、SRE が日本語に非対応） |
| 英語（en_US）   | ✓ | ✓ |
| ドイツ語（de_DE）| ✓ | ✓ |

日本語入力の場合、数式は EPUB に MathML として表示されますが、正常な音声読み上げは行われません。数式以外のテキストは通常どおり処理されます。

#### speech-rule-engine のインストール

speech-rule-engine は **KERT プロジェクトルートに** ローカルインストールする必要があります。

> **重要**: `npm install` は必ず **KERT プロジェクトのルートディレクトリで** 実行してください。別のディレクトリで実行しても npm はエラーを出しませんが、KERT はツールを認識できません。

```bash
cd /path/to/KERT   # KERT プロジェクトルートに移動
npm install speech-rule-engine
```

入力ファイルに数式が検出された際にこれらのツールが見つからない場合、KERTは警告を表示し、処理を中止するか数式なしで続行するかを選択できます。

## 多言語対応

### 対応言語一覧

| 言語コード | 言語 | TTS エンジン | MFA 辞書 / 音響モデル |
|-----------|------|-------------|---------------------|
| `ja_JP` | 日本語 | VOICEVOX | `japanese_mfa` |
| `en_US` | English (US) | macOS say (Samantha) / Windows SAPI | `english_us_arpa` |
| `de_DE` | Deutsch | macOS say (Anna) / Windows SAPI | `german_mfa` |

### MFA モデルのインストール

使用する言語に応じて、MFA の辞書モデルと音響モデルをダウンロードしてください。

```bash
# 日本語
conda run -n mfa mfa model download dictionary japanese_mfa
conda run -n mfa mfa model download acoustic japanese_mfa

# 英語 (US)
conda run -n mfa mfa model download dictionary english_us_arpa
conda run -n mfa mfa model download acoustic english_us_arpa

# ドイツ語
conda run -n mfa mfa model download dictionary german_mfa
conda run -n mfa mfa model download acoustic german_mfa
```

### 新しい言語の追加方法

上記 3 言語以外も対応可能です。言語を追加するには、以下の手順で行います。

1. **MFA モデルの準備**: 対象言語の辞書モデルと音響モデルをインストールします。利用可能なモデルは [MFA のドキュメント](https://mfa-models.readthedocs.io/) を参照してください。

2. **`core/config.py` の `LANGUAGE_CONFIGS` に追記**: 以下の形式でエントリを追加します。

```python
"fr_FR": LanguageConfig(
    code="fr_FR",
    display_name="Français",
    epub_lang="fr",
    mfa_dictionary="french_mfa",      # MFA 辞書モデル名
    mfa_acoustic="french_mfa",        # MFA 音響モデル名
    tts_engine="say",                  # "voicevox" または "say"
    tts_voice="Thomas",               # macOS say の音声名（say の場合）
),
```

- `tts_engine`: 日本語は `"voicevox"`、それ以外は `"say"` を指定します。Windows では `"say"` 指定時に自動的に SAPI にフォールバックされます。
- `tts_voice`: macOS say で使用する音声名です。`say -v '?'` で利用可能な音声を確認できます。

## カスタマイズ

### 読みマップ設定（`resources/reading_map.json`）

TTS・MFA の音声アライメントで、特殊文字をどのように読み上げるかを定義します。組み込みのマップでは丸数字（①②…）、ローマ数字（Ⅰ Ⅱ…）、括弧類を定義しています。`resources/reading_map.json` を直接編集して追加・上書きできます。

```json
{
  "〔": " ",
  "〕": " ",
  "①": "いち"
}
```

括弧（`（）` `()` `「」` `『』` `〔〕` `〈〉` `《》` `【】`）は空白に置き換えます。前後の語がつながって読み誤るのを防ぐためで、VOICEVOX では括弧による間を短くしています（長さは `core/config.py` の `BRACKET_PAUSE_LENGTH`）。`""` にすると、従来のように除去できます。

`""` に設定すると読み上げテキストから除去されます（MFA が認識できない文字の除去に有効）。文字列に設定すると組み込みの読みを上書きします。

### PDF 見出しパターン設定（`resources/pdf_heading_patterns.json`）

PDF の見出し検出モードごとの正規表現パターンを定義します。文書の種類に合わせてパターンを追加・削除して調整できます。レイアウトモードのスコア閾値も設定可能です。

### 中間ファイル

「中間ファイルを残す」を選択すると、`intermediate_products/` ディレクトリに以下が保存されます。

**単一ファイルモードの場合**:

| ファイル | 内容 |
|---------|------|
| `audio.txt` | TTS に渡す読み上げ用テキスト |
| `audio.wav` | TTS が生成した WAV 音声 |
| `audio.mp3` | FFmpeg で変換した MP3 音声 |
| `audio.TextGrid` | MFA が生成したアライメント情報 |
| `META-INF/` | EPUB コンテナ情報 |
| `OEBPS/` | EPUB コンテンツ（XHTML, SMIL, CSS など） |

**フォルダモードの場合**:

| ファイル | 内容 |
|---------|------|
| `work_multi/audio/` | 各チャプターの MP3 音声 |
| `work_multi/textgrid/` | 各チャプターの TextGrid |
| `META-INF/` | EPUB コンテナ情報 |
| `OEBPS/` | EPUB コンテンツ |

中間ファイルの XHTML を確認することで、書式記法の変換結果やスパン分割の状態をデバッグできます。

## 生成される EPUB の構造

生成される EPUB3 の内部構造は以下のとおりです。

**単一ファイル入力（見出しあり）の場合**:

```
book.epub
├── mimetype
├── META-INF/
│   └── container.xml
└── OEBPS/
    ├── content.opf          ← パッケージドキュメント
    ├── text/
    │   ├── nav.xhtml        ← 階層的目次
    │   ├── chapter1.xhtml   ← # 見出し1
    │   ├── chapter2.xhtml   ← ## 見出し2
    │   └── ...
    ├── smil/
    │   ├── chapter1.smil    ← 音声同期情報
    │   ├── chapter2.smil
    │   └── ...
    ├── audio/
    │   └── audio.mp3        ← 単一音声ファイル
    └── styles/
        └── style.css        ← ハイライト表示用 CSS
```

**フォルダ入力の場合**:

```
book.epub
├── mimetype
├── META-INF/
│   └── container.xml
└── OEBPS/
    ├── content.opf
    ├── text/
    │   ├── nav.xhtml
    │   ├── chapter1.xhtml   ← ファイル1
    │   ├── chapter2.xhtml   ← ファイル2
    │   └── ...
    ├── smil/
    │   ├── chapter1.smil
    │   ├── chapter2.smil
    │   └── ...
    ├── audio/
    │   ├── chapter1.mp3     ← ファイル1の音声
    │   ├── chapter2.mp3     ← ファイル2の音声
    │   └── ...
    └── styles/
        └── style.css
```

再生中のハイライト表示は、CSS クラス `.-epub-media-overlay-active` によって黄色背景で表示されます。

本文は、句読点（`。` `、` `．` `，` `.` `,` `！` `？` `!` `?`）ごとに区切ってハイライトします。区切り方は CommonMark と XML で共通です。

ハイライトの色を変更したい場合は、`epub/packaging.py` の `CSS_CONTENT` 内にある `background-color` と `color` の値を編集してください。

### 動作確認環境

本ツールが生成したEPUB3は、以下の環境で動作確認しています。

- **表示・メディアオーバーレイの動作**: [Thorium Reader](https://thorium.edrlab.org/)
- **EPUB3 準拠チェック**: [Ace by DAISY](https://daisy.github.io/ace/)

## 生成される DAISY 2.02 の構造

出力形式で「DAISY 2.02」または「EPUB3/DAISY4 + DAISY 2.02」を選ぶと、DAISY 2.02（テキスト・音声同期型、audioFullText）形式のフォルダが出力されます。[ChattyBooks](https://www.sciaccess.net/jp/ChattyBooks/) のように、EPUB3 は読めないが DAISY 2.02 に対応しているプレーヤーで利用するための機能です。

```
mybook_111_20250219143000_daisy/
├── ncc.html          ← 目次（ナビゲーションコントロールセンター）
├── content.html      ← 本文（全章を1ファイルに連結）
├── s0001.smil        ← 見出しごとの音声同期情報（SMIL 1.0）
├── s0001.mp3         ← 見出しごとの音声（44.1kHz モノラル）
├── s0002.smil
├── s0002.mp3
├── ...
├── default.css
└── （画像ファイル）
```

- 見出しの階層は EPUB3 の目次（nav.xhtml）をそのまま引き継ぎます。
- 句読点単位のハイライト同期、ルビ、表、画像は EPUB3 と同様に出力されます。
- 数式（MathML）は DAISY 2.02 で表示できないため、読み上げテキスト（speech-rule-engine による）に置き換えて表示します。日本語は speech-rule-engine が非対応のため、英語の読み上げテキストになります（[数式サポートの対応言語](#数式サポートの対応言語) を参照）。
- 出力はフォルダのみです（zip にはしません）。プレーヤーに取り込む際はフォルダごとコピーしてください。

### DAISY 2.02 の動作確認環境

- **再生・ハイライト同期・ルビ・目次ジャンプ**: ChattyBooks（Windows 11）

## 付属ツール

`tools/` ディレクトリに、入力ファイルの準備に使えるスタンドアロンツールが含まれています。

### split_commonmark — CommonMark ファイル分割

長い CommonMark ファイルを見出し単位で複数ファイルに分割します。フォルダモードで処理する際の前処理に使用できます。

```bash
python tools/split_commonmark.py
```

- `#`（h1）で始まるセクションは `{元ファイル名}_0{拡張子}` に出力
- `##`（h2）で始まるセクションは `{元ファイル名}_1{拡張子}`、`{元ファイル名}_2{拡張子}`、... に出力

### unwrap_lines — 行結合

段落内の改行を半角スペースに置き換えます。英文テキストなど、段落途中で改行されたファイルの前処理に使用できます。

```bash
python tools/unwrap_lines.py
```

- 空行を段落区切りとして認識し、段落内の改行をスペースに変換します。
- 出力ファイルは元のファイル名の末尾に `_` を付加した名前になります（例: `input.txt` → `input_.txt`）。

### epub_to_daisy202 — EPUB3 → DAISY 2.02 変換

KERT で生成済みの EPUB3 ファイルを DAISY 2.02 に変換します（音声を作り直す必要はありません）。

```bash
python -m tools.epub_to_daisy202 mybook.epub            # mybook_daisy/ に出力
python -m tools.epub_to_daisy202 mybook.epub -o outdir  # 出力先を指定
python -m tools.epub_to_daisy202 mybook.epub --overwrite  # 既存の DAISY 出力を上書き
```

- KERT 以外で作成した EPUB3 には対応していません（Media Overlay の構造が KERT と同じである必要があります）。
- 元の EPUB の音声時刻情報が壊れている場合は、変換を中止してエラーを表示します。

### KERT XMLEditor — XML ドキュメントエディタ

KERT 向け XML ファイル（`.xml`）を GUI で作成・編集できる専用エディタです。XML のコードを直接記述することなく、スキーマに準拠したドキュメントを作成できます。

- **リポジトリ**: [https://github.com/quwano/KERT_XMLEditor](https://github.com/quwano/KERT_XMLEditor)

## 謝辞

本ツールの開発にあたり、テストや貴重なフィードバックをいただいた以下の方に深く感謝いたします。

**宮崎翼**さん - マニュアルに不備がないかの確認およびWindowsでの動作検証

## 作者
KUWANO KAZUYUKI

## ライセンス・権利情報

[LICENSE.md](LICENSE.md) / [LICENSE_ja.md](LICENSE_ja.md) を参照してください。
