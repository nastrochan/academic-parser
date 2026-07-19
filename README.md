<<<<<<< HEAD
# Academic Book Catalog

A desktop application that organises a folder of **PDF / EPUB** documents into a
graphical tree of **category folders**, derived from each document's metadata.

Instead of hand-entered JSON, you point the app at a directory and it reads the
files themselves.

## What it does

1. **Scan a folder** of PDF/EPUB files (optionally including subfolders).
2. **Extract metadata** — title, authors, subjects, description, language, and
   page count — from each file.
   - PDF: parsed with `pypdf` (a stdlib fallback counts pages / reads the info
     dictionary if `pypdf` is unavailable).
   - EPUB: read from the OCF container + OPF Dublin Core metadata via the
     standard-library `zipfile`/`xml` modules; page count is estimated from the
     manifest text.
3. **Classify by length** — documents with **fewer than 50 pages are always
   papers**; the rest are books (`catalog_core.PAPER_PAGE_THRESHOLD`).
4. **Derive category terms** — curated subjects first (numeric values, DOIs and
   identifier-like metadata are rejected), otherwise key terms mined from the
   title + description (stopword- and boilerplate-filtered, title-weighted
   unigrams and bigrams).
5. **Group by corpus-wide commonalities** — a term becomes a category only if it
   recurs in at least N documents (default 2, adjustable via *Min docs/category*).
   One-off values, unique numbers, and rare words never become folders, and a
   generic word is dropped when every document containing it is already covered
   by a more specific retained phrase (e.g. keep `language policy`, drop the
   redundant `language` / `policy`). The taxonomy is capped so it stays small
   with balanced generality and specificity.
6. **Build a folder tree** — `Papers` and `Books` at the top level, with one
   sub-folder per academic category underneath. A document appears in every
   category it matches.
6. **Open documents** through a user-chosen reader application (stored in
   `settings.json`); falls back to the OS default handler if unset.
7. **Organise on disk** — copy / move / symlink the files into
   `<dest>/<Papers|Books>/<category>/`.

## Running

Requires Python 3 (Tkinter for the GUI) plus `pypdf` for robust PDF parsing:

```
pip install pypdf
python book_catalog_gui.py
```

The app opens in **dark mode** by default, with a gradient header and an
academic-focused layout.

## Usage

- **Select Folder…** — choose the directory of documents to catalogue.
- **Include subfolders** — recurse into sub-directories while scanning.
- **Min docs/category** — minimum number of documents that must share a term for
  it to become a category (1, 2, 3, 5, 8, 10). Lower = more, finer categories;
  higher = fewer, broader ones. Default 2.
- **Search** — live filter across category folders and documents.
- **Set Reader…** — pick the application used to open documents (e.g. a PDF
  reader). Saved between sessions in `settings.json`.
- **Open** — open the selected document with the configured reader (double-click
  also works).
- **Organize…** — write the documents into the category folder structure on
  disk; choose Copy (keeps originals), Move, or Symlink.

## Files

- `book_catalog_gui.py` — the Tkinter application (dark theme, gradients, flow).
- `catalog_core.py` — metadata extraction, page-count classification, key-term
  mining, folder-tree building, and on-disk organisation.

## How categories are chosen

Categorisation is **corpus-wide**, not per-file, so a value that appears in only
one document can never create a folder:

- `candidate_terms_for_book` gathers each document's candidate terms: curated
  `subjects` (with numeric / DOI / identifier values rejected) plus terms mined
  from the title + description via `extract_free_text_terms`.
- `build_categories` counts how many documents contain each term (document
  frequency). A term becomes a category only if its frequency reaches the
  *Min docs/category* threshold, it is capped to a maximum count, and any generic
  component word fully subsumed by a retained phrase is pruned away.
- The result is a small set of balanced, on-topic folders. Documents with no
  shared term are left uncategorized rather than spawning noise folders.
=======
# academic-parser
>>>>>>> 56cd1cdbabe14e7ac675519266f6da3a75770e17
