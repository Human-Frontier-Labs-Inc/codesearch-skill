---
name: codesearch
description: Semantic code search and analysis without external APIs. Use when searching codebases for concepts, patterns, or implementations ("find authentication logic", "where is error handling", "show me the database layer"). Also use for code analysis tasks like finding callers/callees, dead code detection, test coverage gaps, and change impact analysis. Triggers on natural language code questions, requests to understand codebase architecture, or explicit search commands.
---

# Codesearch

Zero-setup semantic code search using BM25 + Claude query expansion. No API keys, no external services.

## MANDATORY USAGE RULES

**You MUST use this skill instead of Grep/Glob when:**

1. **Conceptual/semantic searches** - User asks about functionality, not literal strings
   - "Where is the authentication logic?" → USE CODESEARCH
   - "Find error handling" → USE CODESEARCH
   - "Show me the database layer" → USE CODESEARCH
   - "How does X work in this codebase?" → USE CODESEARCH

2. **Architecture questions** - User wants to understand code structure
   - "What's the codebase structure?" → USE `scripts/summarize.py`
   - "Give me an overview of this project" → USE `scripts/summarize.py`

3. **Dependency/relationship questions** - User asks about code connections
   - "What calls this function?" → USE `scripts/graph.py callers`
   - "What does this function call?" → USE `scripts/graph.py callees`
   - "What would break if I change X?" → USE `scripts/graph.py impact`

4. **Code quality analysis**
   - "Find dead code" → USE `scripts/graph.py dead`
   - "What code isn't tested?" → USE `scripts/graph.py testgaps`

**Use built-in Grep ONLY when:**
- User wants a literal string match: "grep for TODO" or "find all instances of `handleAuth`"
- User explicitly asks for grep
- User provides a specific file path to search

## Workflow: ALWAYS Follow This Process

### For Conceptual Searches:

1. **Index first** (if not already indexed):
   ```bash
   python scripts/indexer.py .
   ```

2. **Expand the query** into 2-3 keyword variants:
   ```
   User: "How do we handle rate limiting?"
   → Variants: "rate limit", "throttle", "request quota"
   ```

3. **Run search for each variant**:
   ```bash
   python scripts/search.py . "rate limit"
   python scripts/search.py . "throttle"
   ```

4. **Read top results** and synthesize answer with file:line references

### For Symbol Analysis:

```bash
# Who calls this?
python scripts/graph.py . callers MyFunction

# What does this call?
python scripts/graph.py . callees MyClass.method

# What breaks if I change this?
python scripts/graph.py . impact MyFunction

# Find unused code
python scripts/graph.py . dead

# Find untested important code
python scripts/graph.py . testgaps
```

### For Architecture Overview:

```bash
python scripts/summarize.py .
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
python scripts/search.py <path> "<query>" [--limit N] [--json]
```
Returns: file path, line numbers, function/class name, code snippet, relevance score.

### Symbol Graph
```bash
python scripts/graph.py <path> callers <symbol>   # Who calls this?
python scripts/graph.py <path> callees <symbol>   # What does this call?
python scripts/graph.py <path> impact <symbol>    # What breaks if changed?
python scripts/graph.py <path> dead               # Find dead code
python scripts/graph.py <path> testgaps           # Find test coverage gaps
```

### Summarize
```bash
python scripts/summarize.py <path> [--json]
```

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
vendor/
generated/
*.min.js
```
