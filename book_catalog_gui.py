"""Academic Book Catalog - graphical interface.

A dark, modern Tkinter application that scans a user-selected folder of PDF /
EPUB documents, extracts metadata, classifies each document as a paper or a
book by page count, derives academic categories, and organises the documents
into a navigable folder tree. Documents can be opened through a user-selected
reader application.
"""

from __future__ import annotations

import os
import json
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import catalog_core as core

# --------------------------------------------------------------- palette
BG = "#1e1e2e"
MANTLE = "#181825"
SURFACE = "#313244"
SURFACE2 = "#45475a"
TEXT = "#cdd6f4"
SUBTEXT = "#a6adc8"
ACCENT = "#cba6f7"
ACCENT2 = "#89b4fa"
ACCENT3 = "#94e2d5"
SELECTED = "#585b70"
GRAD_A = (124, 92, 255)   # violet
GRAD_B = (34, 211, 238)   # cyan

SETTINGS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")


class Settings:
    def __init__(self):
        self.reader_path = ""
        self.load()

    def load(self):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            self.reader_path = data.get("reader_path", "")
        except Exception:  # noqa: BLE001
            self.reader_path = ""

    def save(self):
        try:
            with open(SETTINGS_PATH, "w", encoding="utf-8") as fh:
                json.dump({"reader_path": self.reader_path}, fh, indent=2)
        except Exception:  # noqa: BLE001
            pass


class BookCatalogApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Academic Book Catalog")
        self.root.geometry("1080x680")
        self.root.configure(bg=BG)

        self.books = []
        self.source_folder = ""
        self.tree_model = {}
        self.min_df_var = tk.StringVar(value="2")
        self.settings = Settings()

        self._apply_theme()
        self._build_header()
        self._build_toolbar()
        self._build_main()
        self._show_welcome()

    # ----------------------------------------------------------- theming
    def _apply_theme(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("TCheckbutton", background=BG, foreground=TEXT,
                        selectcolor=SURFACE, indicatordiameter=14)
        style.configure("TEntry", fieldbackground=SURFACE, foreground=TEXT,
                        insertcolor=TEXT, borderwidth=0)
        style.configure("TCombobox", fieldbackground=SURFACE, foreground=TEXT,
                        background=SURFACE, borderwidth=0)
        style.configure("TPanedwindow", background=BG)
        style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE,
                        foreground=TEXT, rowheight=28, borderwidth=0)
        style.map("Treeview", background=[("selected", SELECTED)],
                  foreground=[("selected", "#ffffff")])
        style.configure("Treeview.Heading", background=MANTLE, foreground=TEXT,
                        relief="flat", borderwidth=0)
        style.configure("TButton", background=SURFACE, foreground=TEXT,
                        borderwidth=0, padding=7)
        style.map("TButton", background=[("active", SURFACE2), ("pressed", SURFACE2)])
        style.configure("Accent.TButton", background=ACCENT, foreground="#1e1e2e",
                        font=("Segoe UI", 10, "bold"))
        style.map("Accent.TButton", background=[("active", ACCENT2), ("pressed", ACCENT2)])
        style.configure("TProgressbar", background=ACCENT, troughcolor=SURFACE,
                        borderwidth=0)
        style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=SURFACE)

    # ----------------------------------------------------------- header
    def _build_header(self):
        self.header = tk.Canvas(self.root, height=72, bg=BG, highlightthickness=0)
        self.header.pack(fill=tk.X)
        self.header.bind("<Configure>", self._draw_gradient)
        self.header_text = self.header.create_text(
            20, 36, anchor="w", text="Academic Book Catalog",
            fill="white", font=("Segoe UI", 18, "bold"))
        self.header_sub = self.header.create_text(
            22, 58, anchor="w", text="Organise PDF & EPUB documents into category folders",
            fill="#eef", font=("Segoe UI", 9))

    def _draw_gradient(self, _=None):
        w = self.header.winfo_width() or 1080
        h = self.header.winfo_height() or 72
        self.header.delete("grad")
        for i in range(h):
            t = i / max(h - 1, 1)
            r = int(GRAD_A[0] + (GRAD_B[0] - GRAD_A[0]) * t)
            g = int(GRAD_A[1] + (GRAD_B[1] - GRAD_A[1]) * t)
            b = int(GRAD_A[2] + (GRAD_B[2] - GRAD_A[2]) * t)
            self.header.create_line(0, i, w, i, fill=f"#{r:02x}{g:02x}{b:02x}", tags="grad")
        # Re-stack text on top.
        self.header.tag_raise(self.header_text)
        self.header.tag_raise(self.header_sub)

    # ----------------------------------------------------------- toolbar
    def _build_toolbar(self):
        bar = ttk.Frame(self.root, padding=(10, 8))
        bar.pack(fill=tk.X)

        ttk.Button(bar, text="Select Folder…", style="Accent.TButton",
                   command=self._select_folder).pack(side=tk.LEFT, padx=(0, 6))

        self.recursive_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="Include subfolders", variable=self.recursive_var
                        ).pack(side=tk.LEFT, padx=6)

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._apply_search())
        ttk.Label(bar, text="Search:").pack(side=tk.LEFT, padx=(10, 2))
        ttk.Entry(bar, textvariable=self.search_var, width=24).pack(side=tk.LEFT)

        ttk.Label(bar, text="Min docs/category:").pack(side=tk.LEFT, padx=(10, 2))
        df_box = ttk.Combobox(bar, textvariable=self.min_df_var, width=5,
                              state="readonly",
                              values=("1", "2", "3", "5", "8", "10"))
        df_box.pack(side=tk.LEFT)
        df_box.bind("<<ComboboxSelected>>", lambda _: self._rebuild_categories())

        ttk.Button(bar, text="Open", command=self._open_book).pack(side=tk.RIGHT, padx=4)
        ttk.Button(bar, text="Organize…", command=self._organize).pack(side=tk.RIGHT, padx=4)
        ttk.Button(bar, text="Set Reader…", command=self._set_reader).pack(side=tk.RIGHT, padx=4)

        self.progress = ttk.Progressbar(self.root, orient=tk.HORIZONTAL,
                                        mode="determinate", maximum=100)
        self.progress.pack(fill=tk.X, padx=10, pady=(0, 4))
        self.progress.pack_forget()

    # ------------------------------------------------------------- main
    def _build_main(self):
        paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=6)

        left = ttk.Frame(paned)
        right = ttk.Frame(paned)
        paned.add(left, weight=1)
        paned.add(right, weight=2)

        ttk.Label(left, text="Categories", font=("Segoe UI", 11, "bold")
                  ).pack(anchor=tk.W, padx=4, pady=(2, 4))
        self.tree = ttk.Treeview(left, columns=("count",), selectmode="browse",
                                 show="tree headings")
        self.tree.heading("#0", text="Folder")
        self.tree.heading("count", text="Docs")
        self.tree.column("#0", width=180)
        self.tree.column("count", width=54, anchor=tk.E)
        self.tree.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
        self.tree.bind("<<TreeviewSelect>>", self._on_folder_select)

        ttk.Label(right, text="Documents", font=("Segoe UI", 11, "bold")
                  ).pack(anchor=tk.W, padx=4, pady=(2, 4))
        self.listbox = tk.Listbox(right, bg=SURFACE, fg=TEXT, relief="flat",
                                  selectbackground=SELECTED, selectforeground="#ffffff",
                                  font=("Segoe UI", 10), activestyle="none")
        self.listbox.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
        self.listbox.bind("<<ListboxSelect>>", self._on_book_select)
        self.listbox.bind("<Double-1>", lambda _: self._open_book())

        self.detail = tk.Text(right, height=9, wrap=tk.WORD, relief="flat",
                              bg=MANTLE, fg=TEXT, font=("Consolas", 10),
                              state=tk.DISABLED, padx=8, pady=6)
        self.detail.pack(fill=tk.X, padx=2, pady=(6, 2))

        self.status = ttk.Label(self.root, text="Ready", relief=tk.SUNKEN,
                                anchor=tk.W, padding=(8, 4))
        self.status.pack(side=tk.BOTTOM, fill=tk.X)

    def _show_welcome(self):
        self.detail.config(state=tk.NORMAL)
        self.detail.delete("1.0", tk.END)
        self.detail.insert(
            "1.0",
            "Welcome to the Academic Book Catalog.\n\n"
            "1. Click 'Select Folder…' and choose a directory of PDF / EPUB files.\n"
            "2. Documents are classified as Papers (< 50 pages) or Books, then grouped\n"
            "   into category folders derived from their metadata.\n"
            "3. Select 'Set Reader…' to choose an app for opening documents.\n"
            "4. Use 'Organize…' to copy/move the files into the category folders on disk.\n",
        )
        self.detail.config(state=tk.DISABLED)

    # ----------------------------------------------------------- actions
    def _select_folder(self):
        folder = filedialog.askdirectory(title="Select a folder of PDF / EPUB documents")
        if not folder:
            return
        self.source_folder = folder
        self.books = []
        self.tree.delete(*self.tree.get_children())
        self.listbox.delete(0, tk.END)
        self.progress.pack(fill=tk.X, padx=10, pady=(0, 4))
        self.progress["value"] = 0
        self._set_status(f"Scanning {folder} …")
        threading.Thread(target=self._scan_worker,
                         args=(folder, self.recursive_var.get()),
                         daemon=True).start()

    def _scan_worker(self, folder, recursive):
        files = core.scan_files(folder, recursive)
        total = len(files)
        results = []
        for i, path in enumerate(files):
            try:
                results.append(core.load_document(path))
            except Exception as exc:  # noqa: BLE001
                print(f"[scan] skipped {path}: {exc}")
            if i % 3 == 0 or i == total - 1:
                self.root.after(0, lambda d=i + 1, t=total: self._set_progress(d, t))
        self.root.after(0, lambda: self._finish_scan(results, total, folder))

    def _set_progress(self, done, total):
        self.progress["value"] = (100 * done / total) if total else 0
        self._set_status(f"Scanning {done}/{total} …")

    def _finish_scan(self, results, total, folder):
        self.books = [b for b in results if b]
        self.progress.pack_forget()
        if not self.books:
            self._set_status(f"No PDF/EPUB documents found in {folder}")
            messagebox.showinfo("Nothing found",
                                "No PDF or EPUB files were found in that folder.")
            return
        self._rebuild_categories()
        self._set_status(f"{len(self.books)} document(s) from {os.path.basename(folder)}")

    def _rebuild_categories(self):
        """Recompute categories corpus-wide and refresh the folder tree."""
        if not self.books:
            return
        try:
            min_df = int(self.min_df_var.get())
        except ValueError:
            min_df = 2
        core.build_categories(self.books, min_df=min_df, max_categories=30)
        self.tree_model = core.build_academic_tree(self.books)
        self._build_tree()
        n_cats = sum(len(v) for v in self.tree_model.values())
        self._set_status(f"{len(self.books)} document(s), {n_cats} categor"
                         f"{'y' if n_cats == 1 else 'ies'} (min {min_df}/cat)")

    def _build_tree(self):
        self.tree.delete(*self.tree.get_children())
        for doc_label in ("Papers", "Books"):
            subs = self.tree_model.get(doc_label, {})
            total = sum(len(v) for v in subs.values())
            parent = self.tree.insert("", tk.END, iid=f"type::{doc_label}",
                                      text=doc_label, values=(total,),
                                      open=(doc_label == "Books"))
            for term in sorted(subs, key=lambda t: (-len(subs[t]), t)):
                self.tree.insert(parent, tk.END, iid=f"{doc_label}::{term}",
                                 text=term, values=(len(subs[term]),))

    def _apply_search(self):
        query = self.search_var.get().strip().lower()
        # Rebuild tree, then prune folders that contain no matching document.
        self._build_tree()
        if not query:
            return
        for doc_label in ("Papers", "Books"):
            parent = f"type::{doc_label}"
            if not self.tree.exists(parent):
                continue
            for child in self.tree.get_children(parent):
                term = child.split("::", 1)[1]
                docs = self.tree_model.get(doc_label, {}).get(term, [])
                hit = any(query in (b.title + b.display_authors()).lower() for b in docs)
                if not hit:
                    self.tree.delete(child)

    def _on_folder_select(self, _=None):
        self.listbox.delete(0, tk.END)
        selection = self.tree.selection()
        if not selection:
            self._set_detail("Select a category folder to view its documents.")
            return
        iid = selection[0]
        docs = self._docs_for_iid(iid)
        query = self.search_var.get().strip().lower()
        for book in docs:
            if query and query not in (book.title + book.display_authors()).lower():
                continue
            label = f"{book.title}  —  {book.display_authors()}  ({book.page_label()})"
            self.listbox.insert(tk.END, label)
        self.listbox.data = docs  # type: ignore[attr-defined]
        self._set_detail(f"{len(docs)} document(s) in this folder.")

    def _docs_for_iid(self, iid):
        if iid.startswith("type::"):
            label = iid.split("::", 1)[1]
            merged = []
            for v in self.tree_model.get(label, {}).values():
                merged.extend(v)
            # De-duplicate while preserving order.
            seen, out = set(), []
            for b in merged:
                if b.path not in seen:
                    seen.add(b.path)
                    out.append(b)
            return out
        doc_label, term = iid.split("::", 1)
        return self.tree_model.get(doc_label, {}).get(term, [])

    def _on_book_select(self, _=None):
        selection = self.listbox.curselection()
        books = getattr(self.listbox, "data", [])
        if not selection or not books:
            return
        book = books[selection[0]]
        categories = ", ".join(book.categories) or "(no category assigned)"
        detail = (
            f"Title:      {book.title}\n"
            f"Authors:    {book.display_authors()}\n"
            f"Type:       {book.doc_type.capitalize()}  ({book.page_label()})\n"
            f"Publisher:  {book.publisher or 'n/a'}\n"
            f"Language:   {book.language or 'n/a'}\n"
            f"Categories: {categories}\n"
            f"Path:       {book.path}\n\n"
            f"{book.description or 'No description available.'}"
        )
        self._set_detail(detail)

    def _open_book(self):
        selection = self.listbox.curselection()
        books = getattr(self.listbox, "data", [])
        if not selection or not books:
            messagebox.showinfo("Open", "Select a document in the list first.")
            return
        book = books[selection[0]]
        reader = self.settings.reader_path
        if not reader or not os.path.exists(reader):
            if messagebox.askyesno(
                "No reader set",
                "No PDF reader is configured. Choose one now?\n"
                "(Cancel opens the file with the system default.)",
            ):
                self._set_reader()
                reader = self.settings.reader_path
        if reader and os.path.exists(reader):
            try:
                subprocess.Popen([reader, book.path])
                return
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("Open failed", str(exc))
        # Fallback to the OS default handler.
        try:
            os.startfile(book.path)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Open failed", str(exc))

    def _set_reader(self):
        path = filedialog.askopenfilename(
            title="Select your PDF / EPUB reader",
            filetypes=[("Application", "*.exe"), ("All files", "*.*")])
        if not path:
            return
        self.settings.reader_path = path
        self.settings.save()
        messagebox.showinfo("Reader set", f"Reader: {os.path.basename(path)}")

    def _organize(self):
        if not self.books:
            messagebox.showwarning("Nothing to organise", "Scan a folder of documents first.")
            return
        dest = filedialog.askdirectory(title="Destination for organised folders")
        if not dest:
            return
        mode = self._ask_mode()
        if not mode:
            return
        try:
            n = core.organize_files(self.books, dest, mode=mode)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Organise failed", str(exc))
            return
        messagebox.showinfo("Organised",
                            f"Placed {n} document(s) into category folders under:\n{dest}")

    def _ask_mode(self):
        win = tk.Toplevel(self.root)
        win.title("Organise mode")
        win.geometry("320x180")
        win.transient(self.root)
        win.grab_set()
        win.configure(bg=BG)
        ttk.Label(win, text="How should files be placed into folders?").pack(padx=12, pady=12)
        mode = tk.StringVar(value="copy")
        for val, txt in (("copy", "Copy (keep originals)"),
                         ("move", "Move (relocate originals)"),
                         ("symlink", "Symlink (Linux/macOS)")):
            ttk.Radiobutton(win, text=txt, variable=mode, value=val).pack(anchor=tk.W, padx=24)
        result = []

        def ok():
            result.append(mode.get())
            win.destroy()

        ttk.Button(win, text="OK", style="Accent.TButton", command=ok).pack(pady=10)
        win.wait_variable(mode)
        return result[0] if result else None

    # ------------------------------------------------------------- helpers
    def _set_detail(self, text):
        self.detail.config(state=tk.NORMAL)
        self.detail.delete("1.0", tk.END)
        self.detail.insert("1.0", text)
        self.detail.config(state=tk.DISABLED)

    def _set_status(self, text):
        self.status.config(text=text)


def main():
    root = tk.Tk()
    BookCatalogApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
