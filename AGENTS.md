# AGENTS.md — Academic Book Catalog

A desktop tool (Python 3 + Tkinter) that scans a folder of **PDF/EPUB** files,
extracts metadata, classifies each document as a *paper* or a *book* by page
count, derives academic **category terms** from the corpus, and organises the
files into a `<Papers|Books>/<category>/` folder tree.

## Commands

There is no build system, `requirements.txt`, `pyproject.toml`, or test suite.
Run things directly with the interpreter.

| Action | Command |
| --- | --- |
| Run the GUI | `python book_catalog_gui.py` |
| Lint (if you want) | n/a — no formatter/linter configured |

**Dependencies**: Only the Python standard library is strictly required.
`pypdf` is *optional for the app* — the GUI and `catalog_core` degrade gracefully
without it. Install with `pip install pypdf` for robust PDF parsing.

## Architecture & data flow

Two modules, no package layout:

- `catalog_core.py` — all pure logic (no GUI, no I/O side effects except the
  optional `organize_files`). Safe to import and unit-test headlessly.
- `book_catalog_gui.py` — the Tkinter front-end; imports `catalog_core as core`.

Typical flow inside the app (see `BookCatalogApp._scan_worker` /
`_rebuild_categories`):

1. `core.scan_files(folder, recursive)` → sorted list of `.pdf`/`.epub` paths.
2. `core.load_document(path)` → a `Book` (metadata + page count from the file).
3. `core.build_categories(books, min_df, max_categories)` → **mutates each
   `Book.categories` in place**, then returns `{term: [books]}`.
4. `core.build_academic_tree(books)` → `{doc_type: {category: [books]}}` for the UI.
5. (optional) `core.organize_files(books, dest, mode)` → writes to disk.

A `Book` carries everything: `doc_type` (`"paper"`/`"book"`), `categories`
(populated only by `build_categories`), and title/authors/subjects/description/
language/page_count/page_estimate. `to_dict` / `from_dict` support JSON/CSV
ingest (`load_books_from_json`, `load_books_from_csv`).

## Key modules & functions

- `Book` (`catalog_core.py:71`) — document record. `page_count` may be `None`
  (unknown); `page_estimate=True` flags counts that were estimated (EPUB), not
  read natively.
- `extract_pdf_metadata` / `_pdf_metadata_pypdf` / `_pdf_metadata_stdlib`
  — pypdf path with a regex/info-dictionary fallback.
- `extract_epub_metadata` — reads OCF container + OPF Dublin Core via
  `zipfile`/`xml`; page count is *estimated* from manifest text length
  (`WORDS_PER_PAGE = 300`).
- `extract_free_text_terms` (`catalog_core.py:393`) — mines title+description;
  bigrams weighted `n*2`, title hits preferred.
- `candidate_terms_for_book` — curated subjects (noise-filtered) + mined terms.
- `build_categories` (`catalog_core.py:483`) — corpus-wide term frequency →
  categories; see gotchas.
- `organize_files` — copy / move / symlink into the tree; returns placement count
  (a book in N categories is counted N times).

## Conventions & style

- `from __future__ import annotations` at top of both modules; type hints used
  but no runtime checking.
- Broad `except Exception:  # noqa: BLE001` blocks are the norm, used to keep
  parsing tolerant of malformed files. Do not "fix" these to narrow exceptions
  unless you also handle the failure mode — silent degradation is intentional.
- Module-level constants (`PAPER_PAGE_THRESHOLD`, `WORDS_PER_PAGE`, `STOPWORDS`,
  `GENERIC_TERMS`, palette hexes) drive behaviour; tune here, not inline.
- GUI uses a custom dark palette (Mocha/Catppuccin-ish hex constants at the top
  of `book_catalog_gui.py`) and draws the header gradient per-pixel on a Canvas.
- Long-running scan runs in a `threading.Thread` (daemon); results are marshalled
  back to the UI via `root.after(...)`. Keep Tk calls on the main thread.

## Gotchas (non-obvious)

- **`build_categories` is stateful and must run before the tree/organise steps.**
  It is the *only* thing that populates `Book.categories`. `build_academic_tree`
  and `organize_files` fall back to `key_terms_for_book(book)` (per-document
  terms, no shared categories) when `book.categories` is empty. So calling the
  tree builder before `build_categories` yields a corpus with no shared folders.

- **Classification is page-count-based, not content-based.** `< 50 pages`
  (`PAPER_PAGE_THRESHOLD`) = paper, everything else (including `page_count is
  None`) = book. A document whose page count can't be determined silently
  becomes a "book". EPUB page counts are estimates and can push a short EPUB
  into "book" territory.

- **Categorisation is corpus-wide (document frequency), not per-file.** A term
  becomes a category only if it appears in at least `min_df` documents (default
  2). One-off terms, unique numbers, and rare words never create folders. If
  *nothing* reaches `min_df`, `build_categories` falls back to the most frequent
  themes so the corpus is still grouped. Noise values (numeric IDs, DOIs like
  `10.\d{4,}`) never become categories — they fail `_valid_subject`.

- **`_valid_subject` silently drops "noise" subjects.** Numeric values, DOIs
  (`10.\d{4,}`), too-short/too-long strings, and anything in `GENERIC_TERMS` are
  rejected *before* frequency counting. If a category you expect is missing,
  check it isn't being filtered here.

- **Generic-word pruning.** After selection, a single word is removed if every
  document containing it is already covered by a retained multi-word phrase
  (e.g. keeps `language policy`, drops the redundant `language`/`policy`). This
  shrinks the taxonomy but can make "obvious" single-word categories vanish.

- **Title fallback is not content.** When a file has no title, `Book` uses the
  filename stem as the title and sets `title_is_filename=True`. Term mining then
  disables `use_title`, so filenames are never mined as if they were real text.
  Don't rely on filename words for categorization of title-less files.

- **`settings.json` is per-user runtime state.** It stores only `reader_path`
  (default OS handler is used if unset/removed). It currently contains a
  machine-specific Foxit path; treat it as local config, not shared source.

- **`os.startfile` fallback is Windows-only.** Opening a doc with no reader set
  works via `os.startfile`; on Linux/macOS use the "Set Reader…" path or symlink
  mode won't help opening. Be aware of this when running outside Windows.

- **Treeview iid encoding.** Tree node ids use `::` separators:
  `type::Papers` / `type::Books` for type roots, `Papers::<term>` for category
  leaves. Code splits on `"::"` (note the `_docs_for_iid`/`_apply_search`
  parsing) — don't use `::` in a category term if you change sanitization.
  `sanitize_folder_name` already strips `\`, `/`, `:`, `*`, `?`, `"`, `<`, `>`
  and clips to 80 chars.

- **EPUB "page" counts drive paper/book split too.** Because EPUB counts are
  estimates (`words / 300`), a long EPUB may read as a book while a short one
  reads as a paper — consistent with PDFs, but the boundary is fuzzy.
