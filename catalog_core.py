"""Core logic for the Academic Book Catalog.

Scans a folder of PDF / EPUB documents, extracts metadata, classifies each
document as a *paper* or a *book* by page count, derives academic category
terms, and organises the documents into a folder tree.

Only the standard library is required. ``pypdf`` is used when present for
robust PDF parsing; a lightweight stdlib fallback is provided otherwise.
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import zipfile
from collections import Counter, defaultdict
from xml.etree import ElementTree as ET

try:  # pypdf is optional but preferred for PDF parsing.
    from pypdf import PdfReader

    HAVE_PYPDF = True
except Exception:  # noqa: BLE001
    HAVE_PYPDF = False

# A document with fewer than this many pages is always treated as a paper.
PAPER_PAGE_THRESHOLD = 50

# Rough words-per-page estimate used when a format has no native page count.
WORDS_PER_PAGE = 300

STOPWORDS = {
    "a", "an", "the", "of", "to", "in", "on", "for", "and", "or", "with", "from",
    "by", "at", "as", "is", "are", "was", "were", "be", "been", "being", "this",
    "that", "these", "those", "it", "its", "their", "his", "her", "our", "your",
    "my", "we", "you", "they", "he", "she", "them", "i", "me", "us", "not", "no",
    "but", "if", "then", "than", "so", "such", "into", "over", "under", "about",
    "between", "out", "up", "down", "new", "old", "one", "two", "first", "last",
    "more", "most", "some", "any", "all", "can", "will", "would", "could", "should",
    "may", "might", "must", "do", "does", "did", "has", "have", "had", "who", "what",
    "when", "where", "which", "why", "how", "there", "here", "also", "other", "after",
    "before", "during", "while", "through", "against", "per", "each", "both", "own",
    "same", "different", "very", "just", "like", "unlike", "via", "among", "within",
    "without", "upon", "toward", "across", "using", "used", "use", "based", "using",
    "study", "approach", "method", "results", "analysis", "data", "model", "paper",
    "report", "journal", "conference", "proceedings", "volume", "issue", "pp",
    "et", "al", "fig", "table", "section", "chapter", "abstract", "introduction",
    "conclusion", "references", "index", "page", "pages", "http", "https", "www",
    "book", "books", "document", "documents", "pdf", "epub", "chapter",
}

# Boilerplate academic vocabulary that should never become a category.
GENERIC_TERMS = {
    "university", "research", "study", "studies", "data", "analysis", "analyze",
    "method", "methods", "methodology", "approach", "result", "results",
    "model", "models", "case", "report", "reports", "review", "survey",
    "chapter", "introduction", "conclusion", "references", "bibliography",
    "index", "figure", "fig", "figures", "table", "tables", "section",
    "volume", "issue", "journal", "conference", "proceedings", "abstract",
    "thesis", "dissertation", "essay", "note", "notes", "draft", "working",
    "paper", "papers", "book", "books", "document", "documents", "pdf", "epub",
    "page", "pages", "http", "https", "www", "et", "al", "pp", "via", "using",
    "case study", "literature review", "systematic review", "research paper",
}


# --------------------------------------------------------------------- Book
class Book:
    """A document record derived from a PDF / EPUB file on disk."""

    def __init__(
        self,
        path,
        title="",
        authors=None,
        subjects=None,
        description="",
        language="",
        page_count=None,
        page_estimate=False,
        publisher="",
        year=None,
    ):
        self.path = os.path.abspath(path)
        self.filename = os.path.basename(self.path)
        self.extension = os.path.splitext(self.filename)[1].lower().lstrip(".")
        # When no title is supplied we fall back to the filename stem, but we
        # must not treat that stem as real content when mining key terms.
        if title:
            self.title = title.strip()
            self.title_is_filename = False
        else:
            self.title = os.path.splitext(self.filename)[0].strip()
            self.title_is_filename = True
        self.authors = [a.strip() for a in (authors or []) if str(a).strip()]
        self.subjects = [s.strip() for s in (subjects or []) if str(s).strip()]
        self.description = (description or "").strip()
        self.language = (language or "").strip()
        self.publisher = (publisher or "").strip()
        self.year = self._coerce_year(year)
        self.page_count = page_count
        self.page_estimate = bool(page_estimate)
        self.doc_type = self._classify()
        self.categories = []  # assigned by build_categories (corpus level)

    def _coerce_year(self, value):
        if value is None:
            return None
        match = re.search(r"\d{4}", str(value))
        return int(match.group(0)) if match else None

    def _classify(self):
        if self.page_count is not None and self.page_count < PAPER_PAGE_THRESHOLD:
            return "paper"
        return "book"

    def to_dict(self):
        return {
            "path": self.path,
            "title": self.title,
            "authors": self.authors,
            "subjects": self.subjects,
            "description": self.description,
            "language": self.language,
            "publisher": self.publisher,
            "year": self.year,
            "page_count": self.page_count,
            "page_estimate": self.page_estimate,
            "doc_type": self.doc_type,
            "categories": self.categories,
        }

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ValueError("Book metadata must be a mapping")
        return cls(
            path=data.get("path", data.get("filename", "")),
            title=data.get("title", ""),
            authors=data.get("authors") or data.get("author") or [],
            subjects=data.get("subjects") or data.get("subject") or [],
            description=data.get("description") or data.get("summary") or "",
            language=data.get("language"),
            publisher=data.get("publisher"),
            year=data.get("year") or data.get("published") or data.get("date"),
            page_count=data.get("page_count"),
            page_estimate=data.get("page_estimate", False),
        )

    def display_authors(self):
        return ", ".join(self.authors) if self.authors else "Unknown author"

    def page_label(self):
        if self.page_count is None:
            return "n/a"
        suffix = "~" if self.page_estimate else ""
        return f"{suffix}{self.page_count} pp"


# ------------------------------------------------------------- file discovery
def is_document(path):
    return os.path.splitext(path)[1].lower() in (".pdf", ".epub")


def scan_files(folder, recursive=True):
    """Return a sorted list of PDF/EPUB file paths inside *folder*."""
    results = []
    if recursive:
        for root, _dirs, files in os.walk(folder):
            for name in files:
                if is_document(name):
                    results.append(os.path.join(root, name))
    else:
        for name in os.listdir(folder):
            if is_document(name):
                results.append(os.path.join(folder, name))
    return sorted(results)


# --------------------------------------------------------------- PDF parsing
def _split_list(value):
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [part.strip() for part in re.split(r"[;,]|\band\b", str(value)) if part.strip()]


def extract_pdf_metadata(path):
    """Extract metadata + page count from a PDF using pypdf or a fallback."""
    if HAVE_PYPDF:
        try:
            return _pdf_metadata_pypdf(path)
        except Exception:  # noqa: BLE001
            pass
    return _pdf_metadata_stdlib(path)


def _pdf_metadata_pypdf(path):
    reader = PdfReader(path)
    meta = reader.metadata or {}
    title = str(getattr(meta, "title", None) or "").strip()
    author = _split_list(getattr(meta, "author", None))
    subjects = _split_list(getattr(meta, "subject", None))
    keywords = _split_list(getattr(meta, "keywords", None))
    description = str(getattr(meta, "description", None) or "").strip()

    page_count = len(reader.pages)
    # If there is no curated subject, mine the first page for context.
    if not subjects and reader.pages:
        try:
            first = reader.pages[0].extract_text() or ""
            description = (description + " " + first).strip()
        except Exception:  # noqa: BLE001
            pass
    return {
        "title": title,
        "authors": author,
        "subjects": subjects + keywords,
        "description": description[:2000],
        "page_count": page_count,
        "page_estimate": False,
    }


def _pdf_metadata_stdlib(path):
    """Best-effort PDF metadata without external dependencies."""
    with open(path, "rb") as fh:
        data = fh.read()
    page_count = len(re.findall(rb"/Type\s*/Page(?![s])", data))

    def grab(field):
        m = re.search(rb"/%s\s*\(([^)]*)\)" % field.encode(), data)
        if m:
            try:
                return m.group(1).decode("latin-1").strip()
            except Exception:  # noqa: BLE001
                return ""
        return ""

    title = grab(b"Title")
    author = _split_list(grab(b"Author"))
    subjects = _split_list(grab(b"Subject"))
    return {
        "title": title,
        "authors": author,
        "subjects": subjects,
        "description": "",
        "page_count": page_count or None,
        "page_estimate": False,
    }


# -------------------------------------------------------------- EPUB parsing
def extract_epub_metadata(path):
    """Extract Dublin Core metadata and an estimated page count from an EPUB."""
    title, authors, subjects, description, language, publisher, year = ("", [], [], "", "", "", None)
    try:
        with zipfile.ZipFile(path) as zf:
            # Locate the OPF package via META-INF/container.xml.
            opf_path = None
            try:
                container = zf.read("META-INF/container.xml")
                root = ET.fromstring(container)
                for rf in root.iter():
                    if rf.tag.endswith("rootfile"):
                        opf_path = rf.get("full-path")
                        break
            except Exception:  # noqa: BLE001
                opf_path = None
            if not opf_path:
                # Fall back to the first .opf file.
                opf_path = next((n for n in zf.namelist() if n.lower().endswith(".opf")), None)
            if opf_path:
                opf = zf.read(opf_path)
                meta_root = ET.fromstring(opf)
                for el in meta_root.iter():
                    tag = el.tag.split("}")[-1].lower()
                    text = (el.text or "").strip()
                    if not text:
                        continue
                    if tag == "title":
                        title = text
                    elif tag == "creator":
                        authors.append(text)
                    elif tag == "subject":
                        subjects.extend(s.strip() for s in re.split(r"[;,]", text) if s.strip())
                    elif tag == "description":
                        description = text
                    elif tag == "language":
                        language = text
                    elif tag == "publisher":
                        publisher = text
                    elif tag == "date":
                        year = text

            # Estimate pages from the manifest text length.
            words = 0
            try:
                opf_root = ET.fromstring(opf)
                manifest = None
                for el in opf_root.iter():
                    if el.tag.split("}")[-1].lower() == "manifest":
                        manifest = el
                        break
                hrefs = []
                if manifest is not None:
                    for item in manifest:
                        mt = item.get("media-type", "")
                        if "xhtml" in mt or "html" in mt:
                            hrefs.append(item.get("href"))
                base = os.path.dirname(opf_path)
                for href in hrefs:
                    try:
                        content = zf.read(os.path.join(base, href).replace("\\", "/"))
                        text = re.sub(rb"<[^>]+>", b" ", content)
                        words += len(re.findall(rb"\b\w+\b", text))
                    except Exception:  # noqa: BLE001
                        continue
            except Exception:  # noqa: BLE001
                words = 0
            page_count = max(1, round(words / WORDS_PER_PAGE)) if words else None
    except Exception as exc:  # noqa: BLE001
        return {
            "title": "",
            "authors": [],
            "subjects": [],
            "description": f"[EPUB read error: {exc}]",
            "page_count": None,
            "page_estimate": True,
            "language": "",
            "publisher": "",
            "year": None,
        }

    return {
        "title": title,
        "authors": authors,
        "subjects": subjects,
        "description": description[:2000],
        "page_count": page_count,
        "page_estimate": page_count is not None,
        "language": language,
        "publisher": publisher,
        "year": year,
    }


# ------------------------------------------------------------- document load
def load_document(path):
    """Build a Book from a PDF or EPUB file."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        meta = extract_pdf_metadata(path)
    elif ext == ".epub":
        meta = extract_epub_metadata(path)
    else:
        raise ValueError(f"Unsupported file type: {path}")
    return Book(
        path=path,
        title=meta.get("title", ""),
        authors=meta.get("authors", []),
        subjects=meta.get("subjects", []),
        description=meta.get("description", ""),
        language=meta.get("language", ""),
        publisher=meta.get("publisher", ""),
        year=meta.get("year"),
        page_count=meta.get("page_count"),
        page_estimate=meta.get("page_estimate", False),
    )


# --------------------------------------------------------------- key terms
def normalize_term(term):
    term = term.lower()
    term = re.sub(r"[^a-z0-9\s\-/&]", " ", term)
    return re.sub(r"\s+", " ", term).strip()


def tokenize(text):
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s\-]", " ", text)
    return [t for t in text.split() if t]


def _bigrams(tokens):
    return [" ".join(pair) for pair in zip(tokens, tokens[1:])]


def extract_free_text_terms(book, max_terms=5, use_title=True):
    """Derive candidate key terms from the document's real text.

    Scores single tokens and bigrams by frequency, weighting anything that also
    appears in the title. Bigrams are preferred because they capture multi-word
    concepts (e.g. ``black holes``) that single tokens miss. ``use_title`` is
    disabled when the title is just the filename stem (so filenames are never
    mined as if they were content).
    """
    text = f"{book.title + ' ' if use_title and not book.title_is_filename else ''}{book.description}"
    text_tokens = [t for t in tokenize(text)
                   if t not in STOPWORDS and t not in GENERIC_TERMS
                   and len(t) > 2 and not any(c.isdigit() for c in t)]
    title_tokens = tokenize(book.title)
    title_bigrams = set(_bigrams(title_tokens))
    title_set = set(title_tokens)

    candidates = []
    for term, n in Counter(text_tokens).items():
        candidates.append((term, n, term in title_set))
    for bg, n in Counter(_bigrams(text_tokens)).items():
        if any(w in STOPWORDS or w in GENERIC_TERMS or any(c.isdigit() for c in w)
               for w in bg.split()):
            continue
        candidates.append((bg, n * 2, bg in title_bigrams))

    scored = sorted(candidates, key=lambda c: (c[2], c[1]), reverse=True)
    seen, result = set(), []
    for term, _, _ in scored:
        if term in seen:
            continue
        seen.add(term)
        result.append(term)
        if len(result) >= max_terms:
            break
    return result


def key_terms_for_book(book):
    """Ordered key terms for a book: curated subjects first, else mined text."""
    curated = []
    for value in book.subjects:
        norm = normalize_term(value)
        if norm and norm not in curated:
            curated.append(norm)
    if curated:
        return curated
    return extract_free_text_terms(book)


# -------------------------------------------------- corpus-level categories
def _valid_subject(term):
    """Reject metadata subjects that are noise: too short/long, numeric, or
    identifier-like (DOIs, catalogue numbers, years)."""
    if not term or len(term) < 3 or len(term) > 60:
        return False
    if any(c.isdigit() for c in term):
        return False
    if re.fullmatch(r"[\W_]+", term):
        return False
    if re.search(r"10\.\d{4,}", term):  # DOI pattern
        return False
    if term in GENERIC_TERMS:
        return False
    return True


def candidate_terms_for_book(book):
    """All candidate category terms for one book (curated + mined, de-duplicated).

    Curated subjects are filtered to drop numeric/identifier noise; mined terms
    are drawn from a wider pool so that cross-document aggregation can surface
    themes that are not in any single document's top few terms.
    """
    cands = []
    for value in book.subjects:
        norm = normalize_term(value)
        if _valid_subject(norm):
            cands.append(norm)
    for term in extract_free_text_terms(book, max_terms=12):
        if term not in GENERIC_TERMS and _valid_subject(term):
            cands.append(term)
    seen, out = set(), []
    for term in cands:
        if term not in seen:
            seen.add(term)
            out.append(term)
    return out


def build_categories(books, min_df=2, max_categories=30):
    """Assign category folders from *commonalities across the whole corpus*.

    A term becomes a category only if it occurs in at least ``min_df`` documents
    (so one-off values, unique numbers, and rare words never become folders).
    The result is capped at ``max_categories`` (highest frequency first) to keep
    the taxonomy small, with balanced generality and specificity.
    """
    doc_freq = defaultdict(set)
    for idx, book in enumerate(books):
        for term in candidate_terms_for_book(book):
            doc_freq[term].add(idx)

    kept = {term: docs for term, docs in doc_freq.items() if len(docs) >= min_df}
    if not kept:
        # No term recurs enough: fall back to the most frequent themes so the
        # corpus is still grouped rather than left entirely uncategorized.
        kept = dict(sorted(doc_freq.items(), key=lambda kv: -len(kv[1]))[:max_categories])
    if len(kept) > max_categories:
        kept = dict(sorted(kept.items(), key=lambda kv: -len(kv[1]))[:max_categories])

    # Drop a generic component word when every document containing it is already
    # covered by a more specific retained phrase (e.g. keep "language policy",
    # drop the redundant "language" / "policy"). This keeps the taxonomy small
    # with balanced generality and specificity.
    to_remove = set()
    for term in list(kept):
        if " " in term:
            for token in term.split():
                if token in kept and doc_freq[token].issubset(doc_freq[term]):
                    to_remove.add(token)
    for token in to_remove:
        del kept[token]

    for idx, book in enumerate(books):
        book.categories = [t for t in candidate_terms_for_book(book) if t in kept]
    return {term: [books[i] for i in docs] for term, docs in kept.items()}


# ----------------------------------------------------------- folder building
DOC_TYPE_LABELS = {"paper": "Papers", "book": "Books"}


def build_academic_tree(books):
    """Group books into {doc_type_label: {category: [books]}}.

    Top level splits papers from books (by page count); the second level holds
    one folder per academic category (key term). Books with no extracted term
    land in an ``uncategorized`` folder.
    """
    tree = {DOC_TYPE_LABELS["paper"]: defaultdict(list),
            DOC_TYPE_LABELS["book"]: defaultdict(list)}
    for book in books:
        label = DOC_TYPE_LABELS.get(book.doc_type, DOC_TYPE_LABELS["book"])
        terms = getattr(book, "categories", None) or key_terms_for_book(book) or ["uncategorized"]
        for term in terms:
            tree[label][term].append(book)
    return {k: dict(v) for k, v in tree.items()}


def sanitize_folder_name(name):
    name = re.sub(r'[<>:"/\\|?*]', "_", name)
    return name.strip().strip(".")[:80] or "untitled"


def organize_files(books, dest_root, mode="copy"):
    """Physically place documents into <dest>/<Papers|Books>/<category>/.

    ``mode`` is one of ``copy``, ``move``, or ``symlink``. Returns the number of
    file placements performed (a book in N categories is placed N times).
    """
    placements = 0
    for book in books:
        terms = getattr(book, "categories", None) or key_terms_for_book(book) or ["uncategorized"]
        for term in terms:
            folder = os.path.join(dest_root, DOC_TYPE_LABELS[book.doc_type], sanitize_folder_name(term))
            os.makedirs(folder, exist_ok=True)
            dest = os.path.join(folder, book.filename)
            # Avoid clobbering; unique-ify if needed.
            if os.path.exists(dest) and os.path.abspath(dest) != book.path:
                base, ext = os.path.splitext(book.filename)
                dest = os.path.join(folder, f"{base}_{placements}{ext}")
            try:
                if mode == "copy":
                    if os.path.abspath(dest) != book.path:
                        shutil.copy2(book.path, dest)
                elif mode == "move":
                    if os.path.abspath(dest) != book.path:
                        shutil.move(book.path, dest)
                elif mode == "symlink":
                    if not os.path.exists(dest):
                        os.symlink(book.path, dest)
                placements += 1
            except Exception as exc:  # noqa: BLE001
                print(f"[organize] skipped {book.filename}: {exc}")
    return placements


# ----------------------------------------------------------- legacy import
def load_books_from_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict) and "books" in data:
        data = data["books"]
    return [Book.from_dict(item) for item in data]


def load_books_from_csv(path):
    books = []
    with open(path, "r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            row["subjects"] = [s.strip() for s in str(row.get("subjects", "")).split(";") if s.strip()]
            row["authors"] = [a.strip() for a in str(row.get("authors", "")).split(";") if a.strip()]
            books.append(Book.from_dict(row))
    return books
