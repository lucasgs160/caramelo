<p align="center"><img src="editor/marca/caramelo.svg" width="96" alt="Caramel-colored dog, the app's symbol"></p>

# Caramelo

*[Português](README.md) · English · Website in [English](https://pdfcaramelo.com.br/en/), [español](https://pdfcaramelo.com.br/es/) and [français](https://pdfcaramelo.com.br/fr/)*

A free, open-source PDF reader and editor for Windows. It is a desktop app, made for reading and highlighting books, studying papers and handling everyday PDFs, without sending your documents over the internet.

**[Download for Windows](https://github.com/lucasgs160/caramelo/releases/latest)** · [Website](https://pdfcaramelo.com.br/en/) · free, no account, no ads

![A text with highlighted passages, in light mode](imagens/tela_clara_en.png)

## What it does

- **Read and study:** tabs that reopen where you left off, search that ignores accents, table of contents, full screen and dark mode.
- **Mark up:** highlight, underline, strike through, draw and comment.
- **Edit:** add text, images and shapes to the page; insert, rotate, reorder, merge, split, crop and resize pages.
- **Forms:** fill them in, and create the fields too.
- **Scanned pages:** recognizes the text with Windows OCR, so you can search, copy and highlight.
- **Redact:** removes the content from the saved file instead of just covering it.
- **Images:** crop, remove the background and isolate an object.
- **Languages:** English, Spanish, French and Portuguese. It follows your Windows language, and you can change it in the Caramelo menu.
- **Convert:** images to PDF, PDF to images, extract the images from a PDF, and save as PDF/A or PDF/X.
- **And more:** passwords, compression, page numbers, watermarks, file properties, flattened copies, repair of damaged PDFs, comparison of two PDFs, scanning from a scanner, phone photos or a camera, right-click items in File Explorer, and printing with a preview, as a booklet or a poster.

Caramelo does not change text that already exists in a PDF, and it does not create digital signatures: it adds a space for signing. The ready-made formats for form fields, such as dates and currency, follow Brazilian conventions for now.

![The same text in dark mode](imagens/tela_escura_en.png)

## Install

You need 64-bit Windows 10 (version 1809 or later) or Windows 11. No administrator rights are required.

1. On the [releases page](https://github.com/lucasgs160/caramelo/releases/latest), under *Assets*, download one of the installers:
   - **Caramelo-(version).exe**: smaller, recommended for most people. The extra features, which remove the background from photos (179 MB), isolate an object in an image (37 MB) and save as PDF/A and PDF/X (65 MB), are downloaded only if you select them during installation or accept in the app.
   - **Caramelo-(version)-completo.exe**: already includes the two extra image features, for use without internet. The PDF/A and PDF/X one is downloaded on first use.
2. Open the file and follow the steps.

**With winget:** if you prefer, open PowerShell and run:

```powershell
winget install LucasGalvaoSantos.Caramelo
```

winget may deliver an earlier version. If so, Caramelo tells you and updates with one click.

**Did Windows show a warning?** The installer is not code signed yet, so you may see "Windows protected your PC". Continue only if you downloaded the file from the project's official page: click **More info** and then **Run anyway**.

**New versions:** the app tells you when there is one. Nothing is installed without your click, and each update is checked against a signature before it is opened. See [what's new](novidades/en.md).

## Privacy

- Your documents stay on your computer. There is no account, no advertising and no usage data collection.
- The app uses the internet for only two things: checking once a day for a new version, and downloading the extra features after you accept. The installer downloads them only if you select them. The check sends nothing of yours and can be turned off in **About Caramelo**. Clicking a link in a PDF opens your browser.
- Open tabs are kept in `%LOCALAPPDATA%\Caramelo`, with your edits, until you close them. When you uninstall, the app asks whether to delete this data.
- When Caramelo is the default reader, Windows shows the first page of your PDFs in folders and keeps that image on your computer. Password-protected PDFs get no thumbnail.

## Code signing policy

The installer does not have a signature that Windows recognizes yet. The [code signing policy](https://pdfcaramelo.com.br/en/code-signing/) says who approves releases and what can be signed.

## Run from source

With Python 3.14 on Windows:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requisitos-dev.txt
.venv\Scripts\python.exe -m editor
```

To run the tests:

```powershell
.venv\Scripts\python.exe -m pytest testes
```

To build the program and the installer, with [Inno Setup 6](https://jrsoftware.org/isdl.php) installed:

```powershell
.venv\Scripts\python.exe empacotar\gerar.py
.venv\Scripts\python.exe empacotar\provar.py build\Caramelo\Caramelo.exe
```

The code, its comments and the [specification](ESPECIFICACAO.md) are in Portuguese. Interface texts are written in Portuguese inside `tr()` and translated in `editor/idiomas`; `testes/test_idiomas.py` reports anything missing.

## Contributing

Suggestions, bug reports and translation fixes are welcome in *Issues*, in English or Portuguese. Please include the version, shown at the end of the Caramelo menu, and what you did before the error. Do not send PDFs with personal data.

For security issues, see the [security policy](SECURITY.md) (in Portuguese).

## License

© 2026 Lucas Galvão Santos. The code is under the [GNU AGPL 3](LICENSE): you may use, copy, modify and redistribute it, and anyone who distributes a modified version must offer its source code under the same license. Caramelo comes with no warranty.

The Caramelo name and the dog drawing are [reserved](MARCA.md) (in Portuguese).

The app uses, among others, [PyMuPDF](https://github.com/pymupdf/PyMuPDF) (AGPL 3), [Qt and PySide6](https://www.qt.io/) (LGPL 3), [ONNX Runtime](https://onnxruntime.ai/) (MIT) and the ISNet and MobileSAM models (Apache 2.0), obtained from the [rembg](https://github.com/danielgatis/rembg) project. For PDF/A and PDF/X, it downloads [Ghostscript](https://www.ghostscript.com/) (AGPL 3).
