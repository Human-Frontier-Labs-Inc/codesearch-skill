# Codesearch Skill for Claude Code

Zero-setup semantic code search using BM25 + Claude query expansion. No API keys, no external services.

## Installation

### Option 1: Install via Claude Code (Recommended)

Simply paste this URL into Claude Code and say:

> "Install this skill globally" or "Install this skill in this project"

```
https://github.com/Human-Frontier-Labs-Inc/codesearch-skill
```

### Option 2: Clone from GitHub

```bash
git clone https://github.com/Human-Frontier-Labs-Inc/codesearch-skill.git .claude/skills/codesearch
```

### Option 3: Copy manually

Copy the entire folder to your project's `.claude/skills/` directory.

## Requirements

- Python 3.8+
- No external dependencies (uses only Python standard library)

## Features

### Semantic Code Search
Search your codebase using natural language queries:
- "authentication flow"
- "error handling"
- "database connection"

### Symbol Graph Analysis
- **Callers**: Find all functions that call a specific symbol
- **Callees**: Find all functions called by a specific symbol
- **Impact Analysis**: See what would break if you change a symbol
- **Dead Code Detection**: Find unused functions and classes
- **Test Gap Analysis**: Find important code without test coverage

### Codebase Summarization
Generate architectural overviews including:
- Module structure
- Entry points
- Key symbols (most referenced)
- Pattern detection (tests, models, APIs, utilities)

## Supported Languages

**Full AST Parsing**: Python

**Regex Parsing**: JavaScript, TypeScript, Go, Rust, Java, C, C++, Ruby, PHP, Swift, Kotlin, Scala, C#, Lua, Bash

## Usage

Once installed, Claude Code will automatically use this skill when you ask:
- "Where is the authentication logic?"
- "Find the error handling code"
- "Show me the database layer"
- "What calls this function?"
- "What would break if I changed X?"

### Direct CLI Usage

```bash
# Index current directory (auto-detects languages)
python .claude/skills/codesearch/scripts/indexer.py .

# Search
python .claude/skills/codesearch/scripts/search.py . "authentication flow"

# Symbol graph
python .claude/skills/codesearch/scripts/graph.py . callers MyFunction
python .claude/skills/codesearch/scripts/graph.py . callees MyClass.method
python .claude/skills/codesearch/scripts/graph.py . impact MyFunction
python .claude/skills/codesearch/scripts/graph.py . dead
python .claude/skills/codesearch/scripts/graph.py . testgaps

# Codebase summary
python .claude/skills/codesearch/scripts/summarize.py .
```

## Storage

Index is stored in `<project>/.codesearch/`:
- `index.db` - SQLite database with FTS5 full-text search
- `meta.json` - Index metadata

Add `.codesearch/` to your `.gitignore`.

## Ignore Patterns

Respects `.gitignore` automatically. For additional exclusions, create `.codesearchignore`:

```
# Same syntax as .gitignore
vendor/
generated/
*.min.js
```

## Limits

- Warning: >10,000 files
- Hard limit: 50,000 files (use `.codesearchignore` to exclude large directories)

## License

MIT License
