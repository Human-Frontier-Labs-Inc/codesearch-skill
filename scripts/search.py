#!/usr/bin/env python3
"""
Code Search - BM25 full-text search over indexed codebase.
Auto-indexes if needed before searching.
"""

import json
import sqlite3
import sys
from pathlib import Path
from typing import List, Dict, Optional


def ensure_indexed(root: Path) -> sqlite3.Connection:
    """Ensure codebase is indexed, return database connection."""
    db_path = root / '.codesearch' / 'index.db'
    
    if not db_path.exists():
        print("Index not found. Running indexer...", file=sys.stderr)
        import subprocess
        script_dir = Path(__file__).parent
        subprocess.run([sys.executable, str(script_dir / 'indexer.py'), str(root)], check=True)
    
    return sqlite3.connect(db_path)


def search(conn: sqlite3.Connection, query: str, limit: int = 10) -> List[Dict]:
    """
    Search codebase using BM25 full-text search.
    Returns ranked results with code snippets.
    """
    results = []
    
    # FTS5 search with BM25 ranking
    cursor = conn.execute('''
        SELECT 
            c.id, c.file, c.type, c.name, c.start_line, c.end_line, 
            c.code, c.docstring, c.parent,
            bm25(chunks_fts) as score
        FROM chunks_fts
        JOIN chunks c ON chunks_fts.rowid = c.id
        WHERE chunks_fts MATCH ?
        ORDER BY score
        LIMIT ?
    ''', (query, limit))
    
    for row in cursor:
        results.append({
            'id': row[0],
            'file': row[1],
            'type': row[2],
            'name': row[3],
            'start_line': row[4],
            'end_line': row[5],
            'code': row[6],
            'docstring': row[7],
            'parent': row[8],
            'score': row[9],
        })
    
    return results


def search_by_name(conn: sqlite3.Connection, name: str, limit: int = 10) -> List[Dict]:
    """Search for symbols by exact or partial name match."""
    cursor = conn.execute('''
        SELECT id, file, type, name, start_line, end_line, code, docstring, parent
        FROM chunks
        WHERE name LIKE ?
        ORDER BY 
            CASE WHEN name = ? THEN 0 ELSE 1 END,
            LENGTH(name)
        LIMIT ?
    ''', (f'%{name}%', name, limit))
    
    results = []
    for row in cursor:
        results.append({
            'id': row[0],
            'file': row[1],
            'type': row[2],
            'name': row[3],
            'start_line': row[4],
            'end_line': row[5],
            'code': row[6],
            'docstring': row[7],
            'parent': row[8],
            'score': 0,
        })
    return results


def format_result(result: Dict, show_code: bool = True) -> str:
    """Format a search result for display."""
    output = []
    
    # Header
    type_icon = {'function': 'ƒ', 'class': 'C', 'method': 'm'}.get(result['type'], '?')
    parent_info = f" (in {result['parent']})" if result.get('parent') else ''
    output.append(f"[{type_icon}] {result['name']}{parent_info}")
    output.append(f"    {result['file']}:{result['start_line']}-{result['end_line']}")
    
    # Docstring preview
    if result.get('docstring'):
        doc_preview = result['docstring'].split('\n')[0][:80]
        output.append(f"    \"{doc_preview}\"")
    
    # Code
    if show_code and result.get('code'):
        code_lines = result['code'].split('\n')
        # Show first 10 lines max
        preview_lines = code_lines[:10]
        if len(code_lines) > 10:
            preview_lines.append('    ...')
        output.append('')
        for line in preview_lines:
            output.append(f"    {line}")
    
    return '\n'.join(output)


def format_results_json(results: List[Dict]) -> str:
    """Format results as JSON for programmatic use."""
    # Strip large code blocks for JSON output
    clean_results = []
    for r in results:
        clean = {k: v for k, v in r.items()}
        # Truncate code to first 500 chars in JSON
        if clean.get('code') and len(clean['code']) > 500:
            clean['code'] = clean['code'][:500] + '\n...'
        clean_results.append(clean)
    return json.dumps(clean_results, indent=2)


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Search indexed codebase')
    parser.add_argument('path', help='Path to codebase')
    parser.add_argument('query', help='Search query')
    parser.add_argument('--limit', '-n', type=int, default=10, help='Max results')
    parser.add_argument('--json', '-j', action='store_true', help='Output as JSON')
    parser.add_argument('--name', action='store_true', help='Search by symbol name only')
    parser.add_argument('--no-code', action='store_true', help='Hide code snippets')
    args = parser.parse_args()
    
    root = Path(args.path).resolve()
    if not root.exists():
        print(f"Error: Path does not exist: {root}", file=sys.stderr)
        sys.exit(1)
    
    conn = ensure_indexed(root)
    
    if args.name:
        results = search_by_name(conn, args.query, args.limit)
    else:
        results = search(conn, args.query, args.limit)
    
    conn.close()
    
    if not results:
        print("No results found.", file=sys.stderr)
        sys.exit(0)
    
    if args.json:
        print(format_results_json(results))
    else:
        print(f"Found {len(results)} results:\n")
        for i, result in enumerate(results, 1):
            print(f"--- Result {i} ---")
            print(format_result(result, show_code=not args.no_code))
            print()


if __name__ == '__main__':
    main()
