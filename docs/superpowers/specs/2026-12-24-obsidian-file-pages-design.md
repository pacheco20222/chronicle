# Obsidian: one page per imported file

Date: 2026-12-24. Status: option 1 approved by the user. Changes the
[vault mirror design](2026-11-23-obsidian-vault-mirror-design.md).

## Why

The importer cuts files into chunks of about 6,000 characters, and the vault made a
page of each. In one real project, 25 files became 48 notes with names like
`` note-```bash `` and hid the 7 real memories. The front page opened with a long
overview, `files.md` listed every code file, and retracted memories kept their text.

## Approaches

1. **One page per file (chosen).** Readable, and few pages. Canvas cards that point
   to the old chunk pages break.
2. **Hide imported files.** Cleanest, but the documents can't be read in Obsidian.
3. **Only better names.** Smallest change, but files stay cut in pieces.

## Design

- **Grouping:** memories with an episode come from the importer. They are grouped by
  source, which stays the same when a file is imported again, so the page keeps its
  name. Memories in SQLite, search and the importer do not change.
- **Page:** `Chronicle/<project>/documents/<folder>-<file>-<8 characters of source id>.md`.
  The text is the file's current chunks joined in order, from SQLite, because the file
  may be gone. The title is the last folder and file name (`docs/SPEC.md`). It never
  depends on the registered folder, which may not contain the file.
- **Links** to any chunk of a file, old or current, go to its page. Links inside one
  file are dropped.
- **Real memories** keep their pages and names.
- **Project page:** links, recent memories (checkpoints and decisions first), files,
  counts, and the overview last. The log has one entry per file.
- **Retracted memories** get no page and no title anywhere, and links to them say
  `(no longer in the vault)`. Saving the change removes the page at once. This replaces
  clarification 5 of the first design, which kept the text. Replaced and wrong memories
  keep their pages as history. A file with no current chunk gets no page.
- **`files.md`** lists documents only (PDF, Office, text, Markdown, CSV). The filter runs
  before the 2,000 file limit. `memory_list_files` and `chronicle-cli files` still list
  everything.

## Moving to the new pages

A save adds missing file pages, but old chunk pages stay until `chronicle vault sync`,
which removes generated pages that no longer belong. Chronicle never edits the user's
own files, canvases included.

## Tests

One page per file with chunks in order; same name after a new import; same file name in
two folders; links to old and current chunks; retracting a chunk, a memory and an overview
leaves none of its text in the vault; sync removes old chunk pages, keeps user files, and a
second run changes nothing; `files.md` filter runs before the limit.
