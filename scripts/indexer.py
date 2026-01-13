#!/usr/bin/env python3
"""
Code Indexer - Parses code into semantic chunks and builds searchable index.
Uses AST for supported languages, regex fallback for others.
Stores in SQLite with BM25 full-text search.
"""

import ast
import hashlib
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Language configurations
LANG_CONFIG = {
    '.py': {'name': 'python', 'parser': 'ast'},
    '.js': {'name': 'javascript', 'parser': 'regex'},
    '.jsx': {'name': 'javascript', 'parser': 'regex'},
    '.ts': {'name': 'typescript', 'parser': 'regex'},
    '.tsx': {'name': 'typescript', 'parser': 'regex'},
    '.go': {'name': 'go', 'parser': 'regex'},
    '.rs': {'name': 'rust', 'parser': 'regex'},
    '.java': {'name': 'java', 'parser': 'regex'},
    '.c': {'name': 'c', 'parser': 'regex'},
    '.cpp': {'name': 'cpp', 'parser': 'regex'},
    '.cc': {'name': 'cpp', 'parser': 'regex'},
    '.h': {'name': 'c', 'parser': 'regex'},
    '.hpp': {'name': 'cpp', 'parser': 'regex'},
    '.rb': {'name': 'ruby', 'parser': 'regex'},
    '.php': {'name': 'php', 'parser': 'regex'},
    '.swift': {'name': 'swift', 'parser': 'regex'},
    '.kt': {'name': 'kotlin', 'parser': 'regex'},
    '.scala': {'name': 'scala', 'parser': 'regex'},
    '.cs': {'name': 'csharp', 'parser': 'regex'},
    '.lua': {'name': 'lua', 'parser': 'regex'},
    '.sh': {'name': 'bash', 'parser': 'regex'},
    '.bash': {'name': 'bash', 'parser': 'regex'},
}

# Regex patterns for different languages
PATTERNS = {
    'function': {
        'python': r'^(?:async\s+)?def\s+(\w+)\s*\([^)]*\)',
        'javascript': r'(?:async\s+)?(?:function\s+(\w+)|(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s+)?(?:function|\([^)]*\)\s*=>))',
        'typescript': r'(?:async\s+)?(?:function\s+(\w+)|(?:const|let|var)\s+(\w+)\s*(?::\s*[^=]+)?\s*=\s*(?:async\s+)?(?:function|\([^)]*\)\s*=>))',
        'go': r'^func\s+(?:\([^)]+\)\s+)?(\w+)\s*\(',
        'rust': r'^(?:pub\s+)?(?:async\s+)?fn\s+(\w+)',
        'java': r'(?:public|private|protected)?\s*(?:static\s+)?(?:\w+\s+)+(\w+)\s*\([^)]*\)\s*(?:throws\s+\w+(?:,\s*\w+)*)?\s*\{',
        'c': r'^(?:\w+\s+)*(\w+)\s*\([^)]*\)\s*\{',
        'cpp': r'^(?:\w+\s+)*(\w+)\s*\([^)]*\)\s*(?:const)?\s*(?:override)?\s*\{',
        'ruby': r'^def\s+(\w+[?!]?)',
        'php': r'(?:public|private|protected)?\s*(?:static\s+)?function\s+(\w+)',
        'swift': r'func\s+(\w+)',
        'kotlin': r'fun\s+(\w+)',
        'scala': r'def\s+(\w+)',
        'csharp': r'(?:public|private|protected|internal)?\s*(?:static\s+)?(?:\w+\s+)+(\w+)\s*\(',
        'lua': r'(?:local\s+)?function\s+(\w+)',
        'bash': r'^(\w+)\s*\(\s*\)',
    },
    'class': {
        'python': r'^class\s+(\w+)',
        'javascript': r'class\s+(\w+)',
        'typescript': r'(?:export\s+)?(?:abstract\s+)?class\s+(\w+)',
        'go': r'^type\s+(\w+)\s+struct',
        'rust': r'^(?:pub\s+)?struct\s+(\w+)',
        'java': r'(?:public\s+)?(?:abstract\s+)?class\s+(\w+)',
        'cpp': r'^class\s+(\w+)',
        'ruby': r'^class\s+(\w+)',
        'php': r'class\s+(\w+)',
        'swift': r'class\s+(\w+)',
        'kotlin': r'class\s+(\w+)',
        'scala': r'class\s+(\w+)',
        'csharp': r'class\s+(\w+)',
    }
}

# Default ignores
DEFAULT_IGNORES = {
    '.git', '__pycache__', 'node_modules', '.venv', 'venv', 'env',
    '.env', 'dist', 'build', '.next', '.nuxt', 'target', 'vendor',
    '.codesearch', '.idea', '.vscode', '*.pyc', '*.pyo', '*.so',
    '*.dylib', '*.dll', '*.exe', '*.o', '*.a', '*.lib',
}


def file_hash(path: Path) -> str:
    """Get hash of file content + mtime for change detection."""
    stat = path.stat()
    return hashlib.md5(f"{stat.st_mtime}:{stat.st_size}".encode()).hexdigest()


def load_gitignore(root: Path) -> List[str]:
    """Load patterns from .gitignore and .codesearchignore."""
    patterns = list(DEFAULT_IGNORES)
    for ignore_file in ['.gitignore', '.codesearchignore']:
        ignore_path = root / ignore_file
        if ignore_path.exists():
            with open(ignore_path) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#'):
                        patterns.append(line)
    return patterns


def should_ignore(path: Path, root: Path, patterns: List[str]) -> bool:
    """Check if path matches any ignore pattern."""
    rel_path = path.relative_to(root)
    path_str = str(rel_path)
    name = path.name
    
    for pattern in patterns:
        # Direct name match
        if name == pattern or name == pattern.rstrip('/'):
            return True
        # Glob-style match
        if pattern.startswith('*'):
            if name.endswith(pattern[1:]):
                return True
        # Directory pattern
        if pattern.endswith('/'):
            if pattern[:-1] in path_str.split(os.sep):
                return True
        # Path contains pattern
        if pattern in path_str:
            return True
    return False


def extract_python_chunks(content: str, file_path: str) -> List[Dict]:
    """Extract chunks from Python using AST."""
    chunks = []
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return extract_regex_chunks(content, file_path, 'python')
    
    lines = content.split('\n')
    
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            chunk = {
                'type': 'function',
                'name': node.name,
                'start_line': node.lineno,
                'end_line': node.end_lineno or node.lineno,
                'file': file_path,
            }
            # Get docstring
            docstring = ast.get_docstring(node)
            if docstring:
                chunk['docstring'] = docstring
            # Get code
            chunk['code'] = '\n'.join(lines[node.lineno-1:node.end_lineno])
            # Get calls (for symbol graph)
            chunk['calls'] = extract_calls_from_node(node)
            chunks.append(chunk)
            
        elif isinstance(node, ast.ClassDef):
            chunk = {
                'type': 'class',
                'name': node.name,
                'start_line': node.lineno,
                'end_line': node.end_lineno or node.lineno,
                'file': file_path,
            }
            docstring = ast.get_docstring(node)
            if docstring:
                chunk['docstring'] = docstring
            chunk['code'] = '\n'.join(lines[node.lineno-1:node.end_lineno])
            chunk['calls'] = extract_calls_from_node(node)
            # Extract methods
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    method_chunk = {
                        'type': 'method',
                        'name': f"{node.name}.{item.name}",
                        'start_line': item.lineno,
                        'end_line': item.end_lineno or item.lineno,
                        'file': file_path,
                        'parent': node.name,
                    }
                    method_docstring = ast.get_docstring(item)
                    if method_docstring:
                        method_chunk['docstring'] = method_docstring
                    method_chunk['code'] = '\n'.join(lines[item.lineno-1:item.end_lineno])
                    method_chunk['calls'] = extract_calls_from_node(item)
                    chunks.append(method_chunk)
            chunks.append(chunk)
    
    return chunks


def extract_calls_from_node(node: ast.AST) -> List[str]:
    """Extract function/method calls from AST node."""
    calls = []
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            if isinstance(child.func, ast.Name):
                calls.append(child.func.id)
            elif isinstance(child.func, ast.Attribute):
                if isinstance(child.func.value, ast.Name):
                    calls.append(f"{child.func.value.id}.{child.func.attr}")
                else:
                    calls.append(child.func.attr)
    return list(set(calls))


def extract_regex_chunks(content: str, file_path: str, lang: str) -> List[Dict]:
    """Extract chunks using regex patterns."""
    chunks = []
    lines = content.split('\n')
    
    # Find functions
    func_pattern = PATTERNS['function'].get(lang)
    if func_pattern:
        for i, line in enumerate(lines):
            match = re.match(func_pattern, line, re.MULTILINE)
            if match:
                name = next((g for g in match.groups() if g), None)
                if name:
                    # Find end of function (simple brace/indent counting)
                    end_line = find_block_end(lines, i, lang)
                    chunks.append({
                        'type': 'function',
                        'name': name,
                        'start_line': i + 1,
                        'end_line': end_line + 1,
                        'file': file_path,
                        'code': '\n'.join(lines[i:end_line+1]),
                        'calls': extract_calls_regex(lines[i:end_line+1], lang),
                    })
    
    # Find classes
    class_pattern = PATTERNS['class'].get(lang)
    if class_pattern:
        for i, line in enumerate(lines):
            match = re.match(class_pattern, line, re.MULTILINE)
            if match:
                name = match.group(1)
                end_line = find_block_end(lines, i, lang)
                chunks.append({
                    'type': 'class',
                    'name': name,
                    'start_line': i + 1,
                    'end_line': end_line + 1,
                    'file': file_path,
                    'code': '\n'.join(lines[i:end_line+1]),
                    'calls': extract_calls_regex(lines[i:end_line+1], lang),
                })
    
    return chunks


def find_block_end(lines: List[str], start: int, lang: str) -> int:
    """Find the end of a code block."""
    if lang in ['python', 'ruby']:
        # Indent-based
        if start >= len(lines):
            return start
        start_indent = len(lines[start]) - len(lines[start].lstrip())
        for i in range(start + 1, len(lines)):
            line = lines[i]
            if line.strip() and not line.strip().startswith('#'):
                indent = len(line) - len(line.lstrip())
                if indent <= start_indent:
                    return i - 1
        return len(lines) - 1
    else:
        # Brace-based
        brace_count = 0
        started = False
        for i in range(start, len(lines)):
            line = lines[i]
            brace_count += line.count('{') - line.count('}')
            if '{' in line:
                started = True
            if started and brace_count <= 0:
                return i
        return len(lines) - 1


def extract_calls_regex(lines: List[str], lang: str) -> List[str]:
    """Extract function calls using regex."""
    code = '\n'.join(lines)
    # Generic call pattern: word followed by (
    calls = re.findall(r'(\w+(?:\.\w+)?)\s*\(', code)
    # Filter out language keywords
    keywords = {'if', 'for', 'while', 'switch', 'catch', 'function', 'def', 'class', 'fn', 'func'}
    return list(set(c for c in calls if c.split('.')[0] not in keywords))


def init_database(db_path: Path) -> sqlite3.Connection:
    """Initialize SQLite database with FTS5 for full-text search."""
    conn = sqlite3.connect(db_path)
    conn.execute('''
        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY,
            file TEXT NOT NULL,
            type TEXT NOT NULL,
            name TEXT NOT NULL,
            start_line INTEGER,
            end_line INTEGER,
            code TEXT,
            docstring TEXT,
            calls TEXT,
            parent TEXT
        )
    ''')
    conn.execute('''
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
            name, code, docstring, file,
            content='chunks',
            content_rowid='id'
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS files (
            path TEXT PRIMARY KEY,
            hash TEXT NOT NULL
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS symbols (
            name TEXT PRIMARY KEY,
            file TEXT,
            type TEXT,
            callers TEXT,
            callees TEXT
        )
    ''')
    # Triggers to keep FTS in sync
    conn.execute('''
        CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
            INSERT INTO chunks_fts(rowid, name, code, docstring, file)
            VALUES (new.id, new.name, new.code, new.docstring, new.file);
        END
    ''')
    conn.execute('''
        CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
            INSERT INTO chunks_fts(chunks_fts, rowid, name, code, docstring, file)
            VALUES('delete', old.id, old.name, old.code, old.docstring, old.file);
        END
    ''')
    conn.commit()
    return conn


def index_file(conn: sqlite3.Connection, file_path: Path, root: Path):
    """Index a single file."""
    rel_path = str(file_path.relative_to(root))
    ext = file_path.suffix.lower()
    
    if ext not in LANG_CONFIG:
        return 0
    
    config = LANG_CONFIG[ext]
    
    try:
        content = file_path.read_text(errors='ignore')
    except Exception:
        return 0
    
    # Extract chunks
    if config['parser'] == 'ast' and ext == '.py':
        chunks = extract_python_chunks(content, rel_path)
    else:
        chunks = extract_regex_chunks(content, rel_path, config['name'])
    
    # Insert chunks
    for chunk in chunks:
        conn.execute('''
            INSERT INTO chunks (file, type, name, start_line, end_line, code, docstring, calls, parent)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            chunk['file'],
            chunk['type'],
            chunk['name'],
            chunk.get('start_line'),
            chunk.get('end_line'),
            chunk.get('code', ''),
            chunk.get('docstring', ''),
            json.dumps(chunk.get('calls', [])),
            chunk.get('parent', ''),
        ))
    
    # Update file hash
    conn.execute('''
        INSERT OR REPLACE INTO files (path, hash) VALUES (?, ?)
    ''', (rel_path, file_hash(file_path)))
    
    return len(chunks)


def build_symbol_graph(conn: sqlite3.Connection):
    """Build symbol graph from indexed chunks."""
    conn.execute('DELETE FROM symbols')
    
    # Get all symbols and their calls
    symbols = {}
    cursor = conn.execute('SELECT name, file, type, calls FROM chunks')
    for name, file, type_, calls_json in cursor:
        calls = json.loads(calls_json) if calls_json else []
        if name not in symbols:
            symbols[name] = {'file': file, 'type': type_, 'callees': set()}
        symbols[name]['callees'].update(calls)
    
    # Build callers (reverse of callees)
    callers = {name: set() for name in symbols}
    for name, data in symbols.items():
        for callee in data['callees']:
            if callee in callers:
                callers[callee].add(name)
    
    # Insert into symbols table
    for name, data in symbols.items():
        conn.execute('''
            INSERT INTO symbols (name, file, type, callers, callees)
            VALUES (?, ?, ?, ?, ?)
        ''', (
            name,
            data['file'],
            data['type'],
            json.dumps(list(callers.get(name, []))),
            json.dumps(list(data['callees'])),
        ))
    
    conn.commit()


def index_directory(root: Path, force: bool = False) -> Tuple[int, int]:
    """Index all code files in directory."""
    root = root.resolve()
    codesearch_dir = root / '.codesearch'
    codesearch_dir.mkdir(exist_ok=True)
    db_path = codesearch_dir / 'index.db'
    meta_path = codesearch_dir / 'meta.json'
    
    # Check file count
    patterns = load_gitignore(root)
    all_files = []
    for file_path in root.rglob('*'):
        if file_path.is_file() and not should_ignore(file_path, root, patterns):
            if file_path.suffix.lower() in LANG_CONFIG:
                all_files.append(file_path)
    
    if len(all_files) > 50000:
        print(f"ERROR: Too many files ({len(all_files)}). Max is 50,000.", file=sys.stderr)
        print("Use .codesearchignore to exclude directories.", file=sys.stderr)
        sys.exit(1)
    elif len(all_files) > 10000:
        print(f"WARNING: Large codebase ({len(all_files)} files). Indexing may take a while.", file=sys.stderr)
    
    conn = init_database(db_path)
    
    # Get existing file hashes
    existing_hashes = {}
    if not force:
        cursor = conn.execute('SELECT path, hash FROM files')
        existing_hashes = dict(cursor.fetchall())
    
    # Index changed files
    indexed_files = 0
    indexed_chunks = 0
    
    for file_path in all_files:
        rel_path = str(file_path.relative_to(root))
        current_hash = file_hash(file_path)
        
        if not force and existing_hashes.get(rel_path) == current_hash:
            continue
        
        # Remove old chunks for this file
        conn.execute('DELETE FROM chunks WHERE file = ?', (rel_path,))
        
        # Index file
        chunks = index_file(conn, file_path, root)
        indexed_files += 1
        indexed_chunks += chunks
    
    # Clean up deleted files
    current_files = {str(f.relative_to(root)) for f in all_files}
    for old_path in set(existing_hashes.keys()) - current_files:
        conn.execute('DELETE FROM chunks WHERE file = ?', (old_path,))
        conn.execute('DELETE FROM files WHERE path = ?', (old_path,))
    
    conn.commit()
    
    # Build symbol graph
    build_symbol_graph(conn)
    
    # Save metadata
    total_chunks = conn.execute('SELECT COUNT(*) FROM chunks').fetchone()[0]
    total_files = conn.execute('SELECT COUNT(*) FROM files').fetchone()[0]
    meta = {
        'total_files': total_files,
        'total_chunks': total_chunks,
        'languages': list(set(LANG_CONFIG[f.suffix.lower()]['name'] for f in all_files if f.suffix.lower() in LANG_CONFIG)),
    }
    meta_path.write_text(json.dumps(meta, indent=2))
    
    conn.close()
    return indexed_files, indexed_chunks


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Index codebase for semantic search')
    parser.add_argument('path', help='Path to codebase')
    parser.add_argument('--force', '-f', action='store_true', help='Force full reindex')
    args = parser.parse_args()
    
    root = Path(args.path).resolve()
    if not root.exists():
        print(f"Error: Path does not exist: {root}", file=sys.stderr)
        sys.exit(1)
    
    print(f"Indexing {root}...")
    files, chunks = index_directory(root, args.force)
    
    meta_path = root / '.codesearch' / 'meta.json'
    if meta_path.exists():
        meta = json.loads(meta_path.read_text())
        print(f"Done. Indexed {files} files ({chunks} chunks).")
        print(f"Total: {meta['total_files']} files, {meta['total_chunks']} chunks")
        print(f"Languages: {', '.join(meta['languages'])}")
    else:
        print(f"Done. Indexed {files} files ({chunks} chunks).")


if __name__ == '__main__':
    main()
