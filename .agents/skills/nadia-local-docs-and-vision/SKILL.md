---
name: nadia-local-docs-and-vision
description: Index and query local PDFs, Markdown, CSV, DOCX, and images with zero permanent RAM overhead using N.A.D.I.A.'s SQLite FTS5 RAG store and native --mmproj vision chat (with graceful transient OCR fallback).
---

# N.A.D.I.A. Local Document RAG & Vision Chat

Use this skill when the user wants to ask questions over local files (PDF, MD, TXT, CSV, TSV, DOCX, code, images) or paste/attach images into chat without running a heavy vector database or permanent embedding model.

## Local Document RAG (`sqlite3` FTS5 + BM25, `0 MB` Idle RAM)

### CLI Workflow
```powershell
nadia docs add .\manual.pdf
nadia docs add .\notes --recursive --collection work
nadia docs list
nadia docs search "warranty period" --limit 5
nadia docs stats
nadia docs remove <doc-id>
```

### COLD Tools (Loaded On Demand Only)
- `search_local_docs(query, limit=4, collection="")` — BM25 search returning `[LOCAL DOCS]` passages with exact `filename (page N)` or `filename (L1-L40)` citations.
- `list_local_docs()` — lists indexed documents and index disk size (`0.0 MB` resident RAM).
- `index_local_doc(path, collection="default")` — indexes a sandboxed file inside `Desktop`/`Documents`/`Downloads` (or configured `allowed_roots`).

### UI Workflow
- Toggle the **`Docs`** pill in the composer (off by default for zero overhead on regular chat).
- Click the paperclip (`📎`) or drag-and-drop PDF/MD/TXT/CSV/DOCX files directly onto the composer to index and attach them.
- Manage indexed files under **Memory → Local Documents (FTS5 RAG)**.

## Vision Chat (`--mmproj` Native VLM + Graceful OCR Fallback)

- **Native VLM:** pass `--mmproj <path-to-mmproj.gguf>` to `nadia serve` or `nadia run` (or place a `*mmproj*.gguf` file beside the model weights for automatic discovery) on vision-capable catalog models (`gemma-4-e2b`, `gemma-4-e4b`, `gemma-4-26b-a4b`, `gemma-3-4b-q4`, `kimi-vl-a3b-q4`).
- **Automatic Fallback:** when no `--mmproj` projector is loaded, N.A.D.I.A. strips `image_url` data URLs, extracts visible text via transient `nadia-vision` OCR (`0 MB` retained RAM), and injects `[ATTACHED IMAGE OCR]` so text-heavy screenshots, receipts, and error dialogs still work without HTTP 400 errors.
