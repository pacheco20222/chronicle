"""Which pages a project has: one per memory, and one per imported file."""
import re

from chronicle.core.graph import explicit_relations
from chronicle.core.repository import HIDDEN_STATUSES

MEMORIES, DOCUMENTS = 'memories', 'documents'


def is_file_chunk(memory: dict) -> bool:
    """Only the importer saves memories with an episode."""
    return bool(memory.get('episode_id') and memory.get('source_id'))


def is_file(page: dict) -> bool:
    return page.get('_folder') == DOCUMENTS


def file_title(locator: str) -> str:
    """The last folder and file name. The full path may be outside every registered folder."""
    return '/'.join([part for part in re.split(r'[\\/]', locator) if part][-2:])


def build_pages(memories: list[dict]) -> list[dict]:
    """Join each file's current chunks into one page, and leave out retracted memories.

    `_ids` holds the memories a page stands for, including a file's older chunks."""
    pages = []
    files: dict[str, list[dict]] = {}
    for memory in memories:
        if is_file_chunk(memory):
            files.setdefault(memory['source_id'], []).append(memory)
        elif memory['status'] != 'deleted':
            pages.append({**memory, '_ids': {memory['id']}, '_folder': MEMORIES})
    for source_id, chunks in files.items():
        current = [chunk for chunk in chunks if chunk['status'] not in HIDDEN_STATUSES]
        if current:
            pages.append(_file_page(source_id, chunks, current))
    return pages


def _file_page(source_id: str, chunks: list[dict], current: list[dict]) -> dict:
    ids = {chunk['id'] for chunk in chunks}
    current = sorted(current, key=lambda chunk: chunk['chunk_index'] or 0)
    return {
        'id': source_id,
        'project': current[0]['project'],
        'type': 'document',
        'status': 'active',
        'content': '\n\n'.join(chunk['content'] for chunk in current),
        'created_at': min(chunk['created_at'] for chunk in current),
        'updated_at': max(chunk['updated_at'] for chunk in current),
        'source': current[0]['source'],
        'relations': [relation for chunk in current for relation in explicit_relations(chunk)
                      if relation['target'] not in ids],
        '_ids': ids,
        '_folder': DOCUMENTS,
    }
