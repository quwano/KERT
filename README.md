# KERT - EPUB3 & DAISY4 Support Tool

**English** | **[日本語](./README_ja.md)** | **[Deutsch](./README_de.md)**

![version](https://img.shields.io/github/v/release/quwano/KERT?label=version&color=brightgreen)
![license](https://img.shields.io/badge/license-GPL-green)
![platform](https://img.shields.io/badge/platform-MacOS%20Sequoia%2FTahoe%20Windows%2011-blue)

## About This Project

KERT is a tool that generates **DAISY4/EPUB3 ebooks with Media Overlay (audio synchronization)** from text files. It is written in Python.

Output in **DAISY 2.02** format is also available (see [Generated DAISY 2.02 Structure](#generated-daisy-202-structure)).

It supports **extended CommonMark notation** (`.txt` / `.md`), **XML format** (`.xml`), and **PDF format** (`.pdf`) as input formats.

### Processing Flow

```
Input file (.txt / .md / .xml)
    |  Text parsing & reading text generation
    |  TTS (text-to-speech) generates WAV
    |  FFmpeg converts to MP3
    |  Montreal Forced Aligner performs audio alignment (TextGrid generation)
    |  XHTML + SMIL generation & EPUB packaging
EPUB3 file (with audio synchronization)
    |  (When DAISY 2.02 output is selected) EPUB3 → DAISY 2.02 conversion
DAISY 2.02 folder (for DAISY 2.02 players such as ChattyBooks)

PDF input (.pdf)
    |  pdfplumber: text extraction + heading detection (3 modes)
    |  Pillow: figure image extraction → {PDF name}_figures/
    |  TTS → WAV → MP3 → TextGrid (MFA) → EPUB packaging
EPUB3 file (with audio synchronization)
    |  (When DAISY 2.02 output is selected) EPUB3 → DAISY 2.02 conversion
DAISY 2.02 folder (for DAISY 2.02 players such as ChattyBooks)

PDF → Markdown export (no audio):
    |  pdfplumber: text extraction
Markdown file (.md)  ← annotate with yomikae/ruby, then reprocess as CommonMark
```

## Quick Installation

Installer scripts for macOS and Windows are available in the `easy_installer/` folder.

See **[`easy_installer/INSTALL_GUIDE.md`](./easy_installer/INSTALL_GUIDE.md)** to find the right installer for your OS and language.

For manual installation, follow the steps in [Requirements](#requirements) below.

## Usage

### Running

**Windows**: Double-click `start_kert.bat` in the KERT folder to launch.

**macOS**: Double-click `start_kert.command` in the KERT folder to launch.

The following window will appear:

![KERT GUI Screenshot](docs/images/GUI.png)

Configure the settings in order and click the "実行 / Run" button.

1. **Language**: Select Japanese / English (US) / Deutsch
2. **Input format**: Select CommonMark (.txt/.md) / XML / PDF
3. **Processing mode**: Select Single file / Folder / PDF → MD only
4. **(PDF only) Heading detection**: Select Layout-based / Legal language / Numbered & symbol
5. **Path**: Enter the path to the input file or folder ("参照... / Browse..." button or drag & drop onto the window also supported)
6. **Output format**: Select EPUB3/DAISY4 / DAISY 2.02 / EPUB3/DAISY4 + DAISY 2.02
7. **Intermediate files**: Check "中間ファイルを残す / Keep intermediate files" to retain files after processing

Progress is shown in the log area at the bottom of the window. A dialog appears upon completion.

### Closing

Close the window when processing is complete (title bar close button, or Cmd+Q on macOS).

> **Note**: Closing the window during processing immediately stops it. Partially generated EPUB files may remain.

To run from the command line (advanced):

```bash
# Windows
py -3.12 main.py

# macOS
python3 main.py
```

### Output Files

The generated EPUB file is output to the same directory as the input file.

Filename format: `{input_filename}_{mode_number}_{timestamp}.epub`

- Mode number: A concatenation of the selected language, format, and processing mode numbers (e.g., `111`)
- Timestamp: `YYYYMMDDHHmmss` format

Example: `mybook_111_20250219143000.epub`

When DAISY 2.02 output is selected, a `{EPUB filename without extension}_daisy` folder is created next to the EPUB (e.g., `mybook_111_20250219143000_daisy/`). If only "DAISY 2.02" is selected, the source EPUB is deleted after conversion.

## Creating Documents

KERT supports three input formats: **extended CommonMark notation**, **XML format**, and **PDF format**. A [metadata file (metadata.txt)](#metadata-file-metadatatxt) is required for all input formats.

### Extended CommonMark Notation

Write in CommonMark (Markdown)-based notation in text files with `.txt` or `.md` extensions.

#### Heading Hierarchy

Use `#` (1 to 5) to write headings. Each heading is split into a separate page (XHTML file) within the EPUB, and the hierarchical structure is reflected in the table of contents (nav.xhtml).

```markdown
# Book Title

First paragraph.

## Chapter 1

Chapter 1 content.

### Section 1

Section 1 content.
```

- `#` becomes the top-level heading (h1).
- The title of the book is taken from `title` in the [metadata file (metadata.txt)](#metadata-file-metadatatxt), not from a heading.
- `##` and beyond are structured as chapters and sections.
- Headings of the same level can be used repeatedly, such as one `#` per chapter. Chapters appear in the order written.
- Text before the first heading becomes an opening chapter without a heading (YAML front matter at the top is skipped).
- Files without headings can also be processed.
- In the table of contents, a chapter without a heading is listed under the book title (in folder mode, the file name).

#### Formatting Notation

| Notation | Description | Example | EPUB Display |
|----------|-------------|---------|-------------|
| `[kanji](-furigana)` | Ruby (furigana) | `[kanji](-reading)` | Ruby annotation above text |
| `[display text](+reading)` | Alternative reading | `[display](+read)` | Shows "display", reads aloud "read" |
| `**text**` | Bold | `**important**` | **important** |
| `[text]{.underline}` | Underline | `[note]{.underline}` | <u>note</u> |
| `[text]{.frame}` | Framed box | `[A]{.frame}` | Text with border |
| `~text~` | Subscript | `H~2~O` | H<sub>2</sub>O |
| `^text^` | Superscript | `10^3^` | 10<sup>3</sup> |
| `$formula$` | Inline math (TeX) | `$x^2 + y^2$` | Inline MathML |
| `$$formula$$` | Display math (TeX) | `$$\int_0^1 x\,dx$$` | Block MathML (centered) |

- The alternative reading notation `[display](+reading)` is used when you want different display text and spoken text.
- Formatting notations support nesting. Example: `[**bold underline**]{.underline}`

#### Inserting Images

```markdown
![alt text](image_file_path)
```

- Place image files in the same directory as the input file, or specify a relative path.
- Images are copied to the `images/` directory within the EPUB.
- Supported formats: SVG, PNG, JPEG, GIF, WebP

#### Tables

Use GFM (GitHub Flavored Markdown) pipe table notation to create tables.

```markdown
| Column 1 | Column 2 | Column 3 |
| --- | --- | --- |
| Data A | Data B | Data C |
| Data D | Data E | Data F |
```

- The first row becomes the header row (`<th>`); rows from the third onward become data rows (`<td>`).
- The second row (`---`) is the separator row that defines the number of columns.
- **Highlighted cell by cell.** Header cells (`<th>`) are also read aloud.
- Formatting notations (ruby, alternative reading, bold, etc.) can be used within cells.

### XML Format

> **XML Editor**: You can easily create XML format documents using the dedicated editor **[KERT XMLEditor](https://github.com/quwano/KERT_XMLEditor)**. It allows you to edit schema-compliant XML through a GUI without writing code directly.

Write XML files conforming to the XML schema (`resources/document_schema.xsd`).

#### Basic Structure

```xml
<?xml version="1.0" encoding="UTF-8"?>
<root>
  <title1>Book Title</title1>
  <p>A paragraph of body text.</p>
  <p>The next paragraph.</p>
</root>
```

The root element is `<root>`, with heading elements (`title1` to `title5`) and paragraph elements (`p`) placed directly under it.

#### Element List

| Element | Description | Example                                      |
|---------|-------------|----------------------------------------------|
| `<p>` | Paragraph | `<p>Body text</p>`                           |
| `<title1>` to `<title5>` | Heading (level 1-5) | `<title1>Title</title1>`                     |
| `<ruby yomi="reading">base text</ruby>` | Ruby | `<ruby yomi="reading">kanji</ruby>`          |
| `<yomikae yomi="reading">display</yomikae>` | Alternative reading | `<yomikae yomi="read">display</yomikae>`     |
| `<u>` | Underline | `<u>underlined text</u>`                     |
| `<g>` | Emphasis (bold) | `<g>emphasized text</g>`                     |
| `<frame>` | Framed box | `<frame>A</frame>`                           |
| `<sub>` | Subscript | `<sub>2</sub>`                               |
| `<sup>` | Superscript | `<sup>3</sup>`                               |
| `<math>` | MathML formula | `<math xmlns="...">...</math>`               |
| `<table>` | Table | `<table>...</table>`                         |
| `<tr>` | Row | `<tr>...</tr>`                               |
| `<th>` | Header cell | `<th>Column name</th>`                       |
| `<td>` | Data cell | `<td>Value</td>`                             |

- Decoration elements can be nested. Example: `<u><g>bold underline</g></u>`

#### Inserting Images

```xml
<img src="photo.jpg" alt="A little bird"/>
```

- Place image files in the same directory as the input file, or specify a relative path.
- Images are copied to the `images/` directory within the EPUB.
- Supported formats: SVG, PNG, JPEG, GIF, WebP

#### Tables

Use the `<table>` element to create tables.

```xml
<table>
  <tr><th>Column 1</th><th>Column 2</th></tr>
  <tr><td>Data A</td><td>Data B</td></tr>
  <tr><td>Data D</td><td>Data E</td></tr>
</table>
```

- `<tr>` is a row, `<th>` is a header cell, and `<td>` is a data cell.
- **Highlighted cell by cell.** `<th>` cells are also read aloud.
- Decoration elements (`<ruby>`, `<u>`, etc.) can be used within cells.

#### Heading Hierarchy (title1 to title5)

Using `title1` to `title5` splits the content into separate pages within the EPUB at each heading and generates a hierarchical table of contents. These correspond to CommonMark's `#` through `#####`.

```xml
<root>
  <title1>Book Title</title1>
  <title2>Chapter 1</title2>
  <p>Chapter 1 content.</p>
  <title3>Section 1</title3>
  <p>Section 1 content.</p>
  <title2>Chapter 2</title2>
  <p>Chapter 2 content.</p>
</root>
```

### PDF Format (`.pdf`)

KERT extracts text and figures from PDF files and generates an EPUB or Markdown file.

> **Note**: Only PDFs with embedded text are supported. Scanned (image-only) PDFs are not.

#### Heading Detection Modes

When processing a PDF, KERT prompts you to select one of three heading detection modes:

| Mode | Best for | Detection method |
|------|---------|-----------------|
| **1. Layout-based** | Web pages, brochures, designed documents | Font size, color, background rectangles |
| **2. Legal language** | Laws, regulations, contracts | Patterns such as 第n章, 第n条 |
| **3. Numbered / symbol** | Reports, manuals, outlines | ■, 【...】, `1.`, `①`, `⑴` |

#### Heading Pattern Config File

`resources/pdf_heading_patterns.json` contains the regex patterns used for each detection mode. You can add or remove patterns by editing this file directly.

#### Figure Extraction

Images embedded in the PDF are automatically extracted to the folder `{PDF name}_figures/` next to the PDF and included in the generated EPUB. The generated `.md` file refers to these images, so keep the folder if you want to edit the `.md` file and convert it again. Requires Pillow (`pip install Pillow`).

#### PDF → Markdown Export

You can export a PDF as a Markdown file (`.md`) without generating audio or an EPUB. The generated Markdown can be annotated with yomikae/ruby notation and then reprocessed as CommonMark input.

---

### Metadata File (metadata.txt)

A text file containing bibliographic information (title, author, etc.) for the EPUB. **The title is required.**

The title of the book (the name shown in a reader's library, for example) is always taken from `title` in this file, whatever the input format. Headings in the source (`#` or `title1`) are not used as the title of the book.

#### File Naming Rules

- **Single file input**: Place `{input_filename_without_extension}_metadata.txt` in the same directory as the input file.
  - Example: `mybook.txt` -> `mybook_metadata.txt`
  - Example: `document.xml` -> `document_metadata.txt`
- **Folder input**: Place `{folder_name}_metadata.txt` in the parent directory of the folder.
  - Example: folder `chapters/` -> `chapters_metadata.txt` in the parent directory

#### Format

A UTF-8 encoded text file with each line in `key: value` format.

```
title: Book Title
author: Author Name
contributor: Contributor
publisher: Publisher Name
rights: (C) 2026 Author Name
subject: Genre
```

| Key | Description | Required |
|-----|-------------|----------|
| `title` | Book title | Required |
| `author` | Author name | |
| `contributor` | Contributor | |
| `publisher` | Publisher name | |
| `rights` | Rights statement | |
| `subject` | Genre / category | |

#### Accessibility Metadata

You can add EPUB accessibility information.
```
accessMode: textual
accessModeSufficient: textual
accessibilityFeature: index
accessibilityHazard: noFlashingHazard
accessibilityHazard: noMotionSimulationHazard
accessibilityHazard: noSoundHazard
accessibilitySummary: No special notes
```

For details, see the [DAISY website](https://kb.daisy.org/publishing/docs/metadata/schema.org/index.html).

### Single File and Folder (Multiple Files)

KERT supports two processing modes.

**Single file mode**: Generates one EPUB from a single input file. Audio is combined into a single file.

**Folder mode**: Combines multiple files in a folder into one EPUB. Each file becomes one chapter, with individual audio files generated per file.

```
chapters/
+-- 01_prologue.txt    -> chapter1.xhtml + chapter1.mp3
+-- 02_chapter1.txt    -> chapter2.xhtml + chapter2.mp3
+-- 03_chapter2.txt    -> chapter3.xhtml + chapter3.mp3
```

- Files are sorted in natural order by filename (numeric parts are compared as numbers).
- For CommonMark, both `.txt` and `.md` files are collected.
- For XML, `.xml` files are collected.
- Place the `_metadata.txt` for folders in the parent directory.

## Requirements

> **If you used Quick Installation**: If you set up using the installer scripts in `easy_installer/`, all steps in this section have **already been completed except for math formula support**. Only add math formula support (optional) if needed.

### Python

Python 3.12 or later is required (due to the use of `X | None` type hint syntax).

### Conda / Montreal Forced Aligner (MFA)

[Montreal Forced Aligner (MFA)](https://montreal-forced-aligner.readthedocs.io/) is used for audio-text alignment (analyzing which words correspond to which positions in the audio).

#### Installing Conda

Conda is required as the runtime environment for MFA. Install [Miniforge](https://github.com/conda-forge/miniforge) or [Miniconda](https://docs.anaconda.com/free/miniconda/).

> **Note for Windows**: KERT automatically detects the conda executable (searching PATH, the `CONDA_EXE` environment variable, and common installation paths such as `%USERPROFILE%\miniforge3`). If automatic detection fails, add the Conda `Scripts` directory to your system PATH, or set the `CONDA_EXE` environment variable to the full path of conda.exe.

#### Installing MFA

MFA is installed in a Conda environment. The default environment name is `mfa`.

```bash
# Create Conda environment and install MFA
conda create -n mfa -c conda-forge montreal-forced-aligner
conda activate mfa
```

After installing MFA, download the dictionary and acoustic models for the languages you plan to use (see "[Installing MFA Models](#installing-mfa-models)" for details).

> **Note**: During KERT execution, MFA is automatically invoked via `conda run -n mfa`, so you do not need to run `conda activate mfa` beforehand.

#### Additional Setup for Japanese

The Japanese MFA model (`japanese_mfa`) internally uses spacy / sudachipy. After installing MFA, install the additional packages with the following commands:

```bash
conda activate mfa
pip install spacy sudachipy sudachidict_core
```

### VOICEVOX (Japanese Language Only)

[VOICEVOX](https://voicevox.hiroshiba.jp/) is used for Japanese text-to-speech synthesis.

- Start the VOICEVOX engine before running KERT.
- The default connection URL is `http://localhost:50021`.
- The default speaker is ID 109 (Tohoku Itako).

VOICEVOX is not required if you only use English or German.

> **Important: VOICEVOX Terms of Use**
>
> When distributing or publishing EPUBs containing audio generated by VOICEVOX, you must review the VOICEVOX [Terms of Use](https://voicevox.hiroshiba.jp/term/) and the individual character terms of use. Some characters have restrictions on commercial use or require credit attribution. The default speaker in KERT is "Tohoku Itako" (ID 109). For details on the terms of use, see the [Tohoku Itako official site](https://voicevox.hiroshiba.jp/product/tohoku_itako/).

### macOS say / Windows SAPI (English & German)

Built-in OS TTS is used for English and German text-to-speech synthesis.

- **macOS**: `say` command (English: Samantha, German: Anna)
- **Windows**: Uses System.Speech.Synthesis (SAPI) via PowerShell. Automatically falls back from macOS say with the same language settings.

> **Note for Windows**: The language pack for the target language must be installed in advance. Go to **Windows Settings > Time & Language > Language**, add English or German, and make sure **Speech** is enabled.

### FFmpeg

[FFmpeg](https://ffmpeg.org/) is used to convert WAV files generated by TTS to MP3.

```bash
# macOS (Homebrew)
brew install ffmpeg

# Windows (Chocolatey)
choco install ffmpeg
```

Ensure the `ffmpeg` command is available in your PATH.

### pip Packages

```bash
pip install -r requirements.txt
```

Installed packages:

| Package | Purpose |
|---------|---------|
| `textgrid` | Reading TextGrid files generated by MFA |
| `saxonche` | XSLT 3.0 processor |
| `pdfplumber` | PDF text/image extraction |
| `Pillow` | PDF figure image export |

saxonche is used for XML input conversion. It is not required if you only use CommonMark or PDF input.
pdfplumber and Pillow are required for PDF input. Pillow is only needed when extracting figures from PDFs.

### Math Formula Support (Optional)

Math formulas in TeX notation (`$...$`, `$$...$$`) in CommonMark files and MathML (`<math>`) in XML files are supported. The following tools are required to enable this feature.

| Tool | Purpose | Installation |
|------|---------|-------------|
| [pandoc](https://pandoc.org/) | TeX → MathML conversion | `brew install pandoc` / [pandoc.org](https://pandoc.org/installing.html) |
| [Node.js](https://nodejs.org/) | Runtime for speech-rule-engine | `brew install node` / [nodejs.org](https://nodejs.org/) |
| [speech-rule-engine](https://github.com/zorkow/speech-rule-engine) | MathML → speech text | See below |

#### Supported Languages for Math Speech

Math formula **display** (MathML in EPUB) works regardless of language. However, **speech output** (reading formulas aloud during playback) requires both speech-rule-engine and MFA to support the language.

For supported languages, see [speechruleengine.org](https://speechruleengine.org/).

| KERT Language | Math Display | Math Speech |
|---------------|-------------|-------------|
| Japanese (ja_JP) | ✓ | ✗ Not available (as of March 2026, SRE does not support Japanese) |
| English (en_US)  | ✓ | ✓ |
| Deutsch (de_DE)  | ✓ | ✓ |

For Japanese input, math formulas appear as MathML in the EPUB but are not read aloud correctly. Surrounding text is processed normally.

#### Installing speech-rule-engine

speech-rule-engine must be installed locally in the **KERT project root directory**.

> **Important**: Run `npm install` from the **KERT project root directory**. Installing in a different directory will not be recognized by KERT, even though npm will not report an error.

```bash
cd /path/to/KERT   # Navigate to KERT project root
npm install speech-rule-engine
```

If any of these tools are missing when math formulas are detected in the input file, KERT will display a warning and prompt you to abort or continue without math support.

## Multi-Language Support

### Supported Languages

| Language Code | Language | TTS Engine | MFA Dictionary / Acoustic Model |
|---------------|----------|------------|--------------------------------|
| `ja_JP` | Japanese | VOICEVOX | `japanese_mfa` |
| `en_US` | English (US) | macOS say (Samantha) / Windows SAPI | `english_us_arpa` |
| `de_DE` | Deutsch | macOS say (Anna) / Windows SAPI | `german_mfa` |

### Installing MFA Models

Download the dictionary and acoustic models for the languages you plan to use.

```bash
# Japanese
conda run -n mfa mfa model download dictionary japanese_mfa
conda run -n mfa mfa model download acoustic japanese_mfa

# English (US)
conda run -n mfa mfa model download dictionary english_us_arpa
conda run -n mfa mfa model download acoustic english_us_arpa

# German
conda run -n mfa mfa model download dictionary german_mfa
conda run -n mfa mfa model download acoustic german_mfa
```

### Adding New Languages

Languages beyond the three listed above can be supported. To add a language, follow these steps:

1. **Prepare MFA models**: Install the dictionary and acoustic models for the target language. See the [MFA documentation](https://mfa-models.readthedocs.io/) for available models.

2. **Add an entry to `LANGUAGE_CONFIGS` in `core/config.py`**: Use the following format:

```python
"fr_FR": LanguageConfig(
    code="fr_FR",
    display_name="Fran\u00e7ais",
    epub_lang="fr",
    mfa_dictionary="french_mfa",      # MFA dictionary model name
    mfa_acoustic="french_mfa",        # MFA acoustic model name
    tts_engine="say",                  # "voicevox" or "say"
    tts_voice="Thomas",               # macOS say voice name (when using say)
),
```

- `tts_engine`: Use `"voicevox"` for Japanese, `"say"` for other languages. On Windows, specifying `"say"` automatically falls back to SAPI.
- `tts_voice`: The voice name for macOS say. Run `say -v '?'` to list available voices.

## Customization

### Character Reading Map (`resources/reading_map.json`)

Defines how special characters are converted for TTS/MFA audio alignment. Built-in mappings cover circle numbers (①②…), Roman numerals (Ⅰ Ⅱ…), and common brackets. You can add or override entries by editing `resources/reading_map.json`:

```json
{
  "〔": " ",
  "〕": " ",
  "①": "いち"
}
```

Brackets (`（）` `()` `「」` `『』` `〔〕` `〈〉` `《》` `【】`) are replaced with a space so that the words on either side are not run together and misread. With VOICEVOX, the pause this causes is shortened (see `BRACKET_PAUSE_LENGTH` in `core/config.py`). Set a bracket to `""` to remove it instead.

Set a character to `""` to remove it from the reading text (useful for characters MFA cannot handle). Set it to a reading string to override the built-in reading.

### PDF Heading Patterns (`resources/pdf_heading_patterns.json`)

Defines regex patterns for each PDF heading detection mode (layout-based, legal, numbered/symbol). Edit this file to add or remove patterns to suit your document type. The visual mode thresholds (font size ratio, score thresholds) are also configurable here.

### Intermediate Files

If you select "Keep intermediate files", the following are saved in the `intermediate_products/` directory.

**Single file mode**:

| File | Content |
|------|---------|
| `audio.txt` | Reading text passed to TTS |
| `audio.wav` | WAV audio generated by TTS |
| `audio.mp3` | MP3 audio converted by FFmpeg |
| `audio.TextGrid` | Alignment information generated by MFA |
| `META-INF/` | EPUB container information |
| `OEBPS/` | EPUB content (XHTML, SMIL, CSS, etc.) |

**Folder mode**:

| File | Content |
|------|---------|
| `work_multi/audio/` | MP3 audio for each chapter |
| `work_multi/textgrid/` | TextGrid for each chapter |
| `META-INF/` | EPUB container information |
| `OEBPS/` | EPUB content |

You can debug formatting conversion results and span splitting by inspecting the intermediate XHTML files.

## Generated EPUB Structure

The internal structure of the generated EPUB3 is as follows.

**Single file input (with headings)**:

```
book.epub
+-- mimetype
+-- META-INF/
|   +-- container.xml
+-- OEBPS/
    +-- content.opf          <- Package document
    +-- text/
    |   +-- nav.xhtml        <- Hierarchical table of contents
    |   +-- chapter1.xhtml   <- # Heading 1
    |   +-- chapter2.xhtml   <- ## Heading 2
    |   +-- ...
    +-- smil/
    |   +-- chapter1.smil    <- Audio synchronization info
    |   +-- chapter2.smil
    |   +-- ...
    +-- audio/
    |   +-- audio.mp3        <- Single audio file
    +-- styles/
        +-- style.css        <- CSS for highlight display
```

**Folder input**:

```
book.epub
+-- mimetype
+-- META-INF/
|   +-- container.xml
+-- OEBPS/
    +-- content.opf
    +-- text/
    |   +-- nav.xhtml
    |   +-- chapter1.xhtml   <- File 1
    |   +-- chapter2.xhtml   <- File 2
    |   +-- ...
    +-- smil/
    |   +-- chapter1.smil
    |   +-- chapter2.smil
    |   +-- ...
    +-- audio/
    |   +-- chapter1.mp3     <- Audio for file 1
    |   +-- chapter2.mp3     <- Audio for file 2
    |   +-- ...
    +-- styles/
        +-- style.css
```

During playback, highlighted text is displayed with a yellow background using the CSS class `.-epub-media-overlay-active`.

Body text is highlighted in units that end at a punctuation mark (`。` `、` `．` `，` `.` `,` `！` `？` `!` `?`). The units are the same for CommonMark and XML input.

To change the highlight color, edit the `background-color` and `color` values in `CSS_CONTENT` in `epub/packaging.py`.

### Tested Environments

The EPUB3 files generated by this tool have been tested in the following environments:

- **Display & Media Overlay playback**: [Thorium Reader](https://thorium.edrlab.org/)
- **EPUB3 compliance check**: [Ace by DAISY](https://daisy.github.io/ace/)

## Generated DAISY 2.02 Structure

When "DAISY 2.02" or "EPUB3/DAISY4 + DAISY 2.02" is selected as the output format, a folder in DAISY 2.02 format (full text and full audio, audioFullText) is output. This is intended for players that support DAISY 2.02 but not EPUB3, such as [ChattyBooks](https://www.sciaccess.net/jp/ChattyBooks/).

```
mybook_111_20250219143000_daisy/
├── ncc.html          ← Navigation Control Center (table of contents)
├── content.html      ← Text content (all chapters in one file)
├── s0001.smil        ← Audio synchronization per heading (SMIL 1.0)
├── s0001.mp3         ← Audio per heading (44.1 kHz mono)
├── s0002.smil
├── s0002.mp3
├── ...
├── default.css
└── (image files)
```

- The heading hierarchy is taken from the EPUB3 table of contents (nav.xhtml).
- Punctuation-level highlight synchronization, ruby, tables, and images are output as in the EPUB3.
- Math (MathML) cannot be displayed in DAISY 2.02, so it is replaced by its speech text (generated by speech-rule-engine). For Japanese, speech-rule-engine has no Japanese support, so the English speech text is used (see [Supported Languages for Math Speech](#supported-languages-for-math-speech)).
- Output is a folder only (not zipped). Copy the whole folder when importing it into a player.

### Tested Environments for DAISY 2.02

- **Playback, highlight synchronization, ruby, table-of-contents navigation**: ChattyBooks (Windows 11)

## Included Tools

The `tools/` directory contains standalone tools for preparing input files.

### split_commonmark — CommonMark File Splitter

Splits a long CommonMark file into multiple files by heading. Useful as a preprocessing step for folder mode processing.

```bash
python tools/split_commonmark.py
```

- Sections starting with `#` (h1) are output to `{original_filename}_0{extension}`
- Sections starting with `##` (h2) are output to `{original_filename}_1{extension}`, `{original_filename}_2{extension}`, ...

### unwrap_lines — Line Joiner

Replaces line breaks within paragraphs with spaces. Useful for preprocessing files where paragraphs are broken across lines, such as English text.

```bash
python tools/unwrap_lines.py
```

- Recognizes blank lines as paragraph separators and converts line breaks within paragraphs to spaces.
- The output file has `_` appended to the original filename (e.g., `input.txt` -> `input_.txt`).

### epub_to_daisy202 — EPUB3 → DAISY 2.02 Converter

Converts an EPUB3 file already generated by KERT to DAISY 2.02 (no need to regenerate the audio).

```bash
python -m tools.epub_to_daisy202 mybook.epub            # output to mybook_daisy/
python -m tools.epub_to_daisy202 mybook.epub -o outdir  # specify output folder
python -m tools.epub_to_daisy202 mybook.epub --overwrite  # overwrite an existing DAISY output
```

- EPUB3 files not created by KERT are not supported (the Media Overlay structure must match KERT's).
- If the audio timing in the source EPUB is broken, the conversion is aborted with an error.

### KERT XMLEditor — XML Document Editor

A dedicated editor for creating and editing KERT XML files (`.xml`) through a GUI. You can create schema-compliant documents without writing XML code directly.

- **Repository**: [https://github.com/quwano/KERT_XMLEditor](https://github.com/quwano/KERT_XMLEditor)

## Acknowledgments

I sincerely thank the following person for their testing and valuable feedback during the development of this tool:

**Tsubasa Miyazaki** - Manual review and Windows testing

## Author
Kazuyuki Kuwano

## License and Rights Information

See [LICENSE.md](LICENSE.md).
