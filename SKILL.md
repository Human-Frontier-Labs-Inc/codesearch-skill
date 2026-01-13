---
name: codesearch
description: Semantic code search and analysis without external APIs. Use when searching codebases for concepts, patterns, or implementations ("find authentication logic", "where is error handling", "show me the database layer"). Also use for code analysis tasks like finding callers/callees, dead code detection, test coverage gaps, and change impact analysis. Triggers on natural language code questions, requests to understand codebase architecture, or explicit search commands.
---

# Codesearch

Zero-setup semantic code search using BM25 + Claude query expansion. No API keys, no external services.

## Quick Start

```bash
# Index current directory (auto-detects languages)
python scripts/indexer.py .

# Search
python scripts/search.py . "authentication flow"

# Symbol graph
python scripts/graph.py . callers MyFunction
python scripts/graph.py . callees MyClass.method
```

## When Claude Should Auto-Search

Before answering code questions, search first when the user asks:
- "Where is...", "Find...", "Show me...", "How does X work"
- Questions about specific functionality without file references
- Architecture or pattern questions

Do NOT search for: general programming questions, syntax help, or when user provides specific file paths.

## Search Workflow

1. **Expand query**: Reformulate user's natural language into 2-3 keyword variants
2. **Run search**: Execute `scripts/search.py` with each variant
3. **Synthesize**: Combine results, read top files if needed, answer user

Example:
```
User: "How do we handle rate limiting?"
→ Search: "rate limit", "throttle request", "api quota"
→ Read top results
→ Explain with code references
```

## Commands Reference

### Index
```bash
python scripts/indexer.py <path> [--force]
```
- First run: full index (~1-5 seconds per 1000 files)
- Subsequent: incremental (only changed files)
- `--force`: rebuild from scratch

### Search
```bash
python scripts/search.py <path> "<query>" [--limit N]
```
Returns: file path, line numbers, function/class name, code snippet, relevance score.

### Symbol Graph
```bash
# Direct + transitive callers
python scripts/graph.py <path> callers <symbol>

# Direct + transitive callees  
python scripts/graph.py <path> callees <symbol>

# Impact analysis (what breaks if I change this?)
python scripts/graph.py <path> impact <symbol>

# Dead code (unused symbols)
python scripts/graph.py <path> dead

# Test gaps (important code without test coverage)
python scripts/graph.py <path> testgaps
```

### Summarize
```bash
python scripts/summarize.py <path>
```
Generates architectural overview: main modules, entry points, key patterns.

## Supported Languages

Full AST parsing: Python, JavaScript, TypeScript, Go, Rust, Java, C, C++, Ruby, PHP

Regex fallback (functions/classes only): All other languages

## Storage

Index stored in `<project>/.codesearch/`:
- `index.db` - SQLite database
- `meta.json` - index metadata

Add `.codesearch/` to `.gitignore`.

## Limits

- Warn: >10,000 files
- Hard limit: 50,000 files (use `.codesearchignore` to exclude)

## Ignore Patterns

Respects `.gitignore` automatically. For additional exclusions, create `.codesearchignore`:
```
# Same syntax as .gitignore
vendor/
generated/
*.min.js
```
