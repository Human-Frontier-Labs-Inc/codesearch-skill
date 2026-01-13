#!/usr/bin/env python3
"""
Codebase Summarizer - Generate architectural overview from indexed codebase.
Identifies: main modules, entry points, key patterns, file organization.
"""

import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple


def ensure_indexed(root: Path) -> sqlite3.Connection:
    """Ensure codebase is indexed, return database connection."""
    db_path = root / '.codesearch' / 'index.db'
    
    if not db_path.exists():
        print("Index not found. Running indexer...", file=sys.stderr)
        import subprocess
        script_dir = Path(__file__).parent
        subprocess.run([sys.executable, str(script_dir / 'indexer.py'), str(root)], check=True)
    
    return sqlite3.connect(db_path)


def get_file_stats(conn: sqlite3.Connection) -> Dict:
    """Get file-level statistics."""
    cursor = conn.execute('''
        SELECT file, type, COUNT(*) as count
        FROM chunks
        GROUP BY file, type
    ''')
    
    stats = defaultdict(lambda: {'functions': 0, 'classes': 0, 'methods': 0})
    for file, type_, count in cursor:
        if type_ == 'function':
            stats[file]['functions'] = count
        elif type_ == 'class':
            stats[file]['classes'] = count
        elif type_ == 'method':
            stats[file]['methods'] = count
    
    return dict(stats)


def get_top_symbols(conn: sqlite3.Connection, limit: int = 20) -> List[Dict]:
    """Get most connected symbols (likely important)."""
    cursor = conn.execute('SELECT name, file, type, callers FROM symbols')
    
    symbols = []
    for name, file, type_, callers_json in cursor:
        callers = json.loads(callers_json) if callers_json else []
        symbols.append({
            'name': name,
            'file': file,
            'type': type_,
            'caller_count': len(callers),
        })
    
    return sorted(symbols, key=lambda x: -x['caller_count'])[:limit]


def identify_entry_points(conn: sqlite3.Connection) -> List[Dict]:
    """Identify likely entry points: main, cli, handlers, etc."""
    entry_patterns = ['main', 'cli', 'app', 'server', 'handler', 'run', 'start', 'init']
    
    cursor = conn.execute('''
        SELECT name, file, type
        FROM chunks
        WHERE type IN ('function', 'class')
    ''')
    
    entries = []
    for name, file, type_ in cursor:
        name_lower = name.lower()
        if any(pat in name_lower for pat in entry_patterns):
            entries.append({'name': name, 'file': file, 'type': type_})
    
    return entries


def identify_modules(conn: sqlite3.Connection) -> Dict[str, Dict]:
    """Identify logical modules by directory structure."""
    cursor = conn.execute('SELECT DISTINCT file FROM chunks')
    
    modules = defaultdict(lambda: {'files': [], 'functions': 0, 'classes': 0})
    
    for (file,) in cursor:
        parts = file.split('/')
        if len(parts) > 1:
            module = parts[0]
        else:
            module = '(root)'
        modules[module]['files'].append(file)
    
    # Get counts per module
    for module, data in modules.items():
        for file in data['files']:
            cursor = conn.execute('''
                SELECT type, COUNT(*) FROM chunks WHERE file = ? GROUP BY type
            ''', (file,))
            for type_, count in cursor:
                if type_ == 'function':
                    data['functions'] += count
                elif type_ == 'class':
                    data['classes'] += count
    
    return dict(modules)


def detect_patterns(conn: sqlite3.Connection) -> List[str]:
    """Detect common patterns in the codebase."""
    patterns = []
    
    # Check for tests
    cursor = conn.execute("SELECT COUNT(*) FROM chunks WHERE file LIKE '%test%'")
    test_count = cursor.fetchone()[0]
    if test_count > 0:
        patterns.append(f"Tests: {test_count} test functions/classes found")
    
    # Check for models/schemas
    cursor = conn.execute('''
        SELECT COUNT(*) FROM chunks 
        WHERE name LIKE '%Model%' OR name LIKE '%Schema%' OR file LIKE '%model%'
    ''')
    model_count = cursor.fetchone()[0]
    if model_count > 0:
        patterns.append(f"Models/Schemas: {model_count} found")
    
    # Check for API/handlers
    cursor = conn.execute('''
        SELECT COUNT(*) FROM chunks 
        WHERE name LIKE '%Handler%' OR name LIKE '%Controller%' OR name LIKE '%View%'
        OR file LIKE '%api%' OR file LIKE '%route%'
    ''')
    api_count = cursor.fetchone()[0]
    if api_count > 0:
        patterns.append(f"API/Handlers: {api_count} found")
    
    # Check for utils/helpers
    cursor = conn.execute('''
        SELECT COUNT(*) FROM chunks 
        WHERE file LIKE '%util%' OR file LIKE '%helper%' OR file LIKE '%common%'
    ''')
    util_count = cursor.fetchone()[0]
    if util_count > 0:
        patterns.append(f"Utilities: {util_count} found")
    
    return patterns


def generate_summary(root: Path) -> str:
    """Generate full architectural summary."""
    conn = ensure_indexed(root)
    
    # Load metadata
    meta_path = root / '.codesearch' / 'meta.json'
    if meta_path.exists():
        meta = json.loads(meta_path.read_text())
    else:
        meta = {}
    
    output = []
    output.append("# Codebase Summary")
    output.append("")
    
    # Overview
    output.append("## Overview")
    output.append(f"- **Files**: {meta.get('total_files', '?')}")
    output.append(f"- **Symbols**: {meta.get('total_chunks', '?')}")
    output.append(f"- **Languages**: {', '.join(meta.get('languages', []))}")
    output.append("")
    
    # Modules
    modules = identify_modules(conn)
    output.append("## Modules")
    for name, data in sorted(modules.items(), key=lambda x: -len(x[1]['files'])):
        file_count = len(data['files'])
        output.append(f"- **{name}/**: {file_count} files, {data['functions']} functions, {data['classes']} classes")
    output.append("")
    
    # Entry Points
    entries = identify_entry_points(conn)
    if entries:
        output.append("## Entry Points")
        for e in entries[:10]:
            output.append(f"- `{e['name']}` ({e['file']})")
        output.append("")
    
    # Key Symbols (most called)
    top_symbols = get_top_symbols(conn, 10)
    if top_symbols:
        output.append("## Key Symbols (most referenced)")
        for s in top_symbols:
            if s['caller_count'] > 0:
                output.append(f"- `{s['name']}` ({s['type']}) - {s['caller_count']} callers")
        output.append("")
    
    # Patterns
    patterns = detect_patterns(conn)
    if patterns:
        output.append("## Patterns Detected")
        for p in patterns:
            output.append(f"- {p}")
        output.append("")
    
    # File tree (condensed)
    output.append("## File Structure")
    file_stats = get_file_stats(conn)
    dirs = defaultdict(list)
    for file in sorted(file_stats.keys()):
        parts = file.split('/')
        if len(parts) > 1:
            dirs[parts[0]].append('/'.join(parts[1:]))
        else:
            dirs['(root)'].append(file)
    
    for dir_name, files in sorted(dirs.items()):
        output.append(f"- {dir_name}/")
        for f in files[:5]:  # Show max 5 files per dir
            output.append(f"  - {f}")
        if len(files) > 5:
            output.append(f"  - ... and {len(files) - 5} more")
    
    conn.close()
    return '\n'.join(output)


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Generate codebase summary')
    parser.add_argument('path', help='Path to codebase')
    parser.add_argument('--json', '-j', action='store_true', help='Output as JSON')
    args = parser.parse_args()
    
    root = Path(args.path).resolve()
    if not root.exists():
        print(f"Error: Path does not exist: {root}", file=sys.stderr)
        sys.exit(1)
    
    if args.json:
        conn = ensure_indexed(root)
        summary = {
            'modules': identify_modules(conn),
            'entry_points': identify_entry_points(conn),
            'top_symbols': get_top_symbols(conn),
            'patterns': detect_patterns(conn),
        }
        print(json.dumps(summary, indent=2))
        conn.close()
    else:
        print(generate_summary(root))


if __name__ == '__main__':
    main()
