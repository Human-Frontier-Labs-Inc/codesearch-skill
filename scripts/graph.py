#!/usr/bin/env python3
"""
Symbol Graph - Analyze code relationships: callers, callees, impact, dead code, test gaps.
Uses transitive closure for full dependency chains.
"""

import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set, Tuple


def ensure_indexed(root: Path) -> sqlite3.Connection:
    """Ensure codebase is indexed, return database connection."""
    db_path = root / '.codesearch' / 'index.db'
    
    if not db_path.exists():
        print("Index not found. Running indexer...", file=sys.stderr)
        import subprocess
        script_dir = Path(__file__).parent
        subprocess.run([sys.executable, str(script_dir / 'indexer.py'), str(root)], check=True)
    
    return sqlite3.connect(db_path)


def load_graph(conn: sqlite3.Connection) -> Tuple[Dict, Dict, Dict]:
    """Load symbol graph from database."""
    symbols = {}
    callers = defaultdict(set)
    callees = defaultdict(set)
    
    cursor = conn.execute('SELECT name, file, type, callers, callees FROM symbols')
    for name, file, type_, callers_json, callees_json in cursor:
        symbols[name] = {'file': file, 'type': type_}
        
        if callers_json:
            for caller in json.loads(callers_json):
                callers[name].add(caller)
        
        if callees_json:
            for callee in json.loads(callees_json):
                callees[name].add(callee)
    
    return symbols, dict(callers), dict(callees)


def transitive_closure(graph: Dict[str, Set[str]], start: str, max_depth: int = 20) -> Dict[str, int]:
    """
    Compute transitive closure from start node.
    Returns dict of reachable nodes with their depth.
    """
    visited = {start: 0}
    frontier = [start]
    depth = 0
    
    while frontier and depth < max_depth:
        depth += 1
        next_frontier = []
        for node in frontier:
            for neighbor in graph.get(node, []):
                if neighbor not in visited:
                    visited[neighbor] = depth
                    next_frontier.append(neighbor)
        frontier = next_frontier
    
    return visited


def get_callers(conn: sqlite3.Connection, symbol: str, transitive: bool = True) -> List[Dict]:
    """Get all callers of a symbol (optionally transitive)."""
    symbols, callers, _ = load_graph(conn)
    
    if symbol not in symbols:
        # Try partial match
        matches = [s for s in symbols if symbol in s]
        if not matches:
            return []
        symbol = matches[0]
        print(f"Using: {symbol}", file=sys.stderr)
    
    if transitive:
        # Build reverse graph and compute closure
        reverse_graph = {k: set(v) for k, v in callers.items()}
        closure = transitive_closure(reverse_graph, symbol)
        del closure[symbol]  # Remove self
        
        results = []
        for name, depth in sorted(closure.items(), key=lambda x: x[1]):
            if name in symbols:
                results.append({
                    'name': name,
                    'file': symbols[name]['file'],
                    'type': symbols[name]['type'],
                    'depth': depth,
                })
        return results
    else:
        direct = callers.get(symbol, set())
        return [
            {'name': name, 'file': symbols.get(name, {}).get('file', '?'), 
             'type': symbols.get(name, {}).get('type', '?'), 'depth': 1}
            for name in direct if name in symbols
        ]


def get_callees(conn: sqlite3.Connection, symbol: str, transitive: bool = True) -> List[Dict]:
    """Get all callees of a symbol (optionally transitive)."""
    symbols, _, callees = load_graph(conn)
    
    if symbol not in symbols:
        matches = [s for s in symbols if symbol in s]
        if not matches:
            return []
        symbol = matches[0]
        print(f"Using: {symbol}", file=sys.stderr)
    
    if transitive:
        closure = transitive_closure(callees, symbol)
        del closure[symbol]
        
        results = []
        for name, depth in sorted(closure.items(), key=lambda x: x[1]):
            if name in symbols:
                results.append({
                    'name': name,
                    'file': symbols[name]['file'],
                    'type': symbols[name]['type'],
                    'depth': depth,
                })
        return results
    else:
        direct = callees.get(symbol, set())
        return [
            {'name': name, 'file': symbols.get(name, {}).get('file', '?'),
             'type': symbols.get(name, {}).get('type', '?'), 'depth': 1}
            for name in direct if name in symbols
        ]


def get_impact(conn: sqlite3.Connection, symbol: str) -> Dict[str, List[str]]:
    """Get impact analysis: what files would be affected if symbol changes."""
    callers = get_callers(conn, symbol, transitive=True)
    
    # Group by file
    by_file = defaultdict(list)
    for caller in callers:
        by_file[caller['file']].append(caller['name'])
    
    return dict(by_file)


def find_dead_code(conn: sqlite3.Connection) -> List[Dict]:
    """
    Find potentially dead code: symbols with no callers.
    Excludes: main/init functions, exported symbols, test functions.
    """
    symbols, callers, _ = load_graph(conn)
    
    dead = []
    exclude_patterns = ['main', '__init__', '__main__', 'test_', 'Test', 'setup', 'teardown']
    
    for name, data in symbols.items():
        # Skip if has callers
        if callers.get(name):
            continue
        
        # Skip excluded patterns
        if any(pat in name for pat in exclude_patterns):
            continue
        
        # Skip if likely entry point or export
        if name.startswith('_') and not name.startswith('__'):
            continue
        
        dead.append({
            'name': name,
            'file': data['file'],
            'type': data['type'],
        })
    
    return sorted(dead, key=lambda x: (x['file'], x['name']))


def find_test_gaps(conn: sqlite3.Connection) -> List[Dict]:
    """
    Find important symbols not covered by tests.
    Importance = number of callers (more callers = more important).
    """
    symbols, callers, _ = load_graph(conn)
    
    # Find test files and what they call
    test_files = set()
    tested_symbols = set()
    
    cursor = conn.execute("SELECT file, calls FROM chunks WHERE file LIKE '%test%'")
    for file, calls_json in cursor:
        test_files.add(file)
        if calls_json:
            tested_symbols.update(json.loads(calls_json))
    
    # Find untested symbols with callers (important ones)
    gaps = []
    for name, data in symbols.items():
        # Skip test files themselves
        if any(tf in data['file'] for tf in ['test', 'spec']):
            continue
        
        # Skip if tested
        if name in tested_symbols:
            continue
        
        # Skip private/internal
        if name.startswith('_'):
            continue
        
        caller_count = len(callers.get(name, []))
        if caller_count > 0:  # Only report if something calls it
            gaps.append({
                'name': name,
                'file': data['file'],
                'type': data['type'],
                'callers': caller_count,
            })
    
    return sorted(gaps, key=lambda x: -x['callers'])


def format_results(results: List[Dict], title: str) -> str:
    """Format results for display."""
    if not results:
        return f"{title}: None found."
    
    output = [f"{title} ({len(results)} found):\n"]
    
    # Group by file for readability
    by_file = defaultdict(list)
    for r in results:
        by_file[r['file']].append(r)
    
    for file, items in sorted(by_file.items()):
        output.append(f"  {file}:")
        for item in items:
            depth = f" (depth {item['depth']})" if 'depth' in item else ''
            callers = f" ({item['callers']} callers)" if 'callers' in item else ''
            output.append(f"    [{item['type'][0]}] {item['name']}{depth}{callers}")
    
    return '\n'.join(output)


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Analyze code symbol graph')
    parser.add_argument('path', help='Path to codebase')
    parser.add_argument('command', choices=['callers', 'callees', 'impact', 'dead', 'testgaps'],
                       help='Analysis command')
    parser.add_argument('symbol', nargs='?', help='Symbol name (for callers/callees/impact)')
    parser.add_argument('--direct', '-d', action='store_true', help='Direct only, no transitive')
    parser.add_argument('--json', '-j', action='store_true', help='Output as JSON')
    args = parser.parse_args()
    
    root = Path(args.path).resolve()
    if not root.exists():
        print(f"Error: Path does not exist: {root}", file=sys.stderr)
        sys.exit(1)
    
    conn = ensure_indexed(root)
    
    if args.command == 'callers':
        if not args.symbol:
            print("Error: symbol required for callers command", file=sys.stderr)
            sys.exit(1)
        results = get_callers(conn, args.symbol, transitive=not args.direct)
        title = f"Callers of {args.symbol}"
    
    elif args.command == 'callees':
        if not args.symbol:
            print("Error: symbol required for callees command", file=sys.stderr)
            sys.exit(1)
        results = get_callees(conn, args.symbol, transitive=not args.direct)
        title = f"Callees of {args.symbol}"
    
    elif args.command == 'impact':
        if not args.symbol:
            print("Error: symbol required for impact command", file=sys.stderr)
            sys.exit(1)
        impact = get_impact(conn, args.symbol)
        if args.json:
            print(json.dumps(impact, indent=2))
        else:
            print(f"Impact analysis for {args.symbol}:")
            print(f"{len(impact)} files would be affected:\n")
            for file, symbols in sorted(impact.items()):
                print(f"  {file}:")
                for s in symbols:
                    print(f"    - {s}")
        conn.close()
        return
    
    elif args.command == 'dead':
        results = find_dead_code(conn)
        title = "Potentially dead code"
    
    elif args.command == 'testgaps':
        results = find_test_gaps(conn)
        title = "Test coverage gaps (important untested code)"
    
    conn.close()
    
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print(format_results(results, title))


if __name__ == '__main__':
    main()
