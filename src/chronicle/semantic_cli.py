import argparse
import sys

from chronicle import config


def reindex(service, embed, project: str | None = None, say=print, progress=None, full: bool = False) -> int:
    """Build the derived vector index from the SQLite memories.

    Memories already in the index are skipped, so a repeat run is near-instant.
    That is only safe while semantic search stays on (edits then re-embed
    themselves); `full=True` re-embeds everything, for turning semantic search
    back on or after an update that may change the model. Returns how many
    memories were embedded.

    `progress(done, total)` is called once up front and after every memory.
    """
    rows = [row for row in service.repository.all(project) if row.status != "deleted"]
    if not full:
        indexed = service.vector_index.ids(project)
        rows = [row for row in rows if row.id not in indexed]
    if progress:
        progress(0, len(rows))
    for done, row in enumerate(rows, start=1):
        service.vector_index.upsert(row.id, embed(row.content), {"project": row.project, "type": row.type})
        if progress:
            progress(done, len(rows))
        if done % 25 == 0 or done == len(rows):
            say(f"Indexed {done}/{len(rows)} memories...")
    return len(rows)


def _reindex_main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(
        prog="chronicle reindex",
        description="Rebuild the semantic (vector) index from the SQLite memories.",
    )
    parser.add_argument("--project", default=None, help="only this project (default: all)")
    parser.add_argument("--full", action="store_true", help="re-embed everything, not just memories missing from the index")
    args = parser.parse_args(argv)
    if not config.semantic_enabled():
        raise SystemExit("chronicle reindex: semantic search is off. Run `chronicle semantic enable` first.")

    from chronicle import embeddings, services
    from chronicle.core.runtime import get_runtime

    services.ensure_qdrant()
    print("Embedding memories (the first run downloads the ~500MB model)...", flush=True)
    count = reindex(get_runtime(), embeddings.embed_text, args.project, say=lambda m: print(m, flush=True), full=args.full)
    print(f"Embedded {count} new memories." if not args.full else f"Re-embedded {count} memories.")


def _enable() -> None:
    from chronicle import embeddings, services

    try:
        embeddings.require_semantic_deps()
    except RuntimeError as error:
        raise SystemExit(f"chronicle semantic enable: {error}") from None
    services.ensure_qdrant()
    config.set_semantic(True)
    print("Semantic search: on. Indexing existing memories...", flush=True)
    # Edits made while semantic search was off never reached the index, so
    # vectors already there may be stale: re-embed everything.
    _reindex_main(["--full"])
    print("Restart open Claude Code/Cursor/Codex/Claude Desktop sessions so they pick it up.")


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="chronicle semantic")
    parser.add_argument("action", choices=("enable", "disable", "status"))
    args = parser.parse_args(argv)
    if args.action == "enable":
        _enable()
    elif args.action == "disable":
        config.set_semantic(False)
        print("Semantic search: off (keyword search only). Qdrant data is untouched.")
        print("Restart open agent sessions so they pick it up.")
    else:
        state = "on (Qdrant + embedding model)" if config.semantic_enabled() else "off (keyword search only)"
        print(f"Semantic search: {state}")


def reindex_main(argv: list[str]) -> None:
    _reindex_main(argv)


if __name__ == "__main__":
    main(sys.argv[1:])
