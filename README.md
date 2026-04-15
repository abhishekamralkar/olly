# olly

A fast, feature-rich terminal companion for Ollama. Stream conversations, run one-shot queries, index codebases for RAG, watch files for changes, benchmark models, and expose a team API — all from one CLI.

```
$ olly chat -m mistral --system "You are a terse Rust expert."
$ git diff | olly prompt - --template commit-msg
$ olly rag index ./src --name myapp && olly rag ask myapp "How does auth work?"
$ olly serve --port 9000
```

---

## Table of contents

- [Install](#install)
- [Configuration](#configuration)
- [Troubleshooting](#troubleshooting)
- [Commands](#commands)
  - [chat](#chat)
  - [prompt](#prompt)
  - [templates](#templates)
  - [models](#models)
  - [pull](#pull)
  - [embed](#embed)
  - [bench](#bench)
  - [session](#session)
  - [rag](#rag)
  - [watch](#watch)
  - [serve](#serve)
- [Power user recipes](#power-user-recipes)
- [Dependencies](#dependencies)

---

## Install

```bash
# 1. Make sure Ollama is running
ollama serve

# 2. Install olly and its dependencies (editable install for development)
pip install -e .

# 3. Pull a model
olly pull llama3.2

# 4. Chat
olly chat
```

**Requirements:** Python 3.10+, Ollama running locally (or set `OLLAMA_HOST`).

### Alternative install (pipx)

If you prefer isolated CLI installs:

```bash
pipx install -e .
```

---

## Configuration

All configuration is via environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama server URL |

**Files olly manages automatically:**

| Path | Purpose |
|------|---------|
| `~/.olly_history` | Shell readline history for `olly chat` |
| `~/.olly_sessions/` | Saved chat sessions (JSON) |
| `~/.olly_templates.yaml` | Reusable system prompt templates |
| `~/.olly_rag/` | RAG index files (JSON) |

---

## Troubleshooting

**Cannot connect to Ollama**

- **Symptom**: `Cannot connect to Ollama. Is it running? Try: ollama serve`
- **Fix**: start Ollama (`ollama serve`) or point `OLLAMA_HOST` at the right server (example: `export OLLAMA_HOST=http://localhost:11434`).

**Why did my output “stop streaming”?**

- By default, `olly chat` and `olly prompt` render the final answer (Markdown / JSON pretty print) rather than printing raw tokens as they arrive.
- Use `--no-markdown` for **raw streaming text** output.

---

## Commands

---

### `chat`

Start an interactive, multi-turn conversation with a model. Supports system prompts, session save/load, slash commands, and tab-completion.

```
olly chat [OPTIONS]
```

**Options:**

| Flag | Default | Description |
|------|---------|-------------|
| `-m, --model` | `llama3.2` | Model to use |
| `-s, --system` | — | System prompt (sets the assistant's persona) |
| `--load` | — | Resume a saved session by name |
| `--save` | — | Auto-save session with this name on exit |
| `--no-markdown` | off | Print raw text instead of rendered Markdown |

**Examples:**

```bash
# Basic chat
olly chat

# Choose a model
olly chat -m gemma3

# Set a persona via system prompt
olly chat --system "You are a senior Go engineer. Be brief."

# Save the session when you quit
olly chat --save my-project

# Resume a saved session
olly chat --load my-project

# Resume and save back to the same name
olly chat --load my-project --save my-project
```

**Slash commands (available inside chat):**

| Command | Description |
|---------|-------------|
| `/help` | Show all available slash commands |
| `/quit` or `/exit` | Exit the session |
| `/clear` | Clear conversation history (start fresh) |
| `/save <n>` | Save the current session to disk |
| `/model <n>` | Switch to a different model mid-conversation |
| `/system <text>` | Update the system prompt |
| `/history` | Print a summary of the conversation so far |
| `/retry` | Re-run the last user message (regenerates the last reply) |

---

### `prompt`

One-shot question and answer — no history. Ideal for scripting, piping content in, and quick lookups. Supports template-based system prompts.

```
olly prompt [OPTIONS] PROMPT
```

Pass `-` as the prompt to read from stdin.

**Options:**

| Flag | Default | Description |
|------|---------|-------------|
| `-m, --model` | `llama3.2` | Model to use |
| `-s, --system` | — | Inline system prompt |
| `-t, --template` | — | Load system prompt from `~/.olly_templates.yaml` |
| `--json-out` | off | Force the model to respond in valid JSON |
| `--no-markdown` | off | Print raw text instead of rendered Markdown |

**Examples:**

```bash
# Simple question
olly prompt "What is tail call optimisation?"

# Use a different model
olly prompt "Write a haiku about Kubernetes" -m gemma3

# With an inline system prompt
olly prompt "Review this function" --system "You are a security-focused code reviewer."

# Read from stdin (pipe support)
cat main.py | olly prompt "Find any bugs in this code" -

# Use a saved template
cat main.py | olly prompt "Review this" - --template code-reviewer
git diff | olly prompt - --template commit-msg

# Force JSON output
olly prompt "Extract name, age, company from: Alice, 32, Stripe" --json-out

# Pipe a diff and review with codellama
git diff HEAD~1 | olly prompt "Review this diff for security issues" - -m codellama

# Summarise a changelog
cat CHANGELOG.md | olly prompt "Summarise the breaking changes as bullet points" -
```

---

### `templates`

List all prompt templates stored in `~/.olly_templates.yaml`. On first run of `olly prompt --template`, a starter file is created automatically with built-in templates.

```
olly templates
```

**Built-in starter templates:**

| Name | Description |
|------|-------------|
| `code-reviewer` | Senior engineer. Focuses on correctness, security, and performance. Uses `codellama`. |
| `rubber-duck` | Patient debugger. Asks clarifying questions rather than giving direct answers. |
| `doc-writer` | Technical writer. Converts code or notes into Markdown documentation with examples. |
| `sql-expert` | SQL specialist. Prefers CTEs, explains non-obvious choices. |
| `commit-msg` | Generates conventional commit messages from diffs. |

**Adding your own template** — edit `~/.olly_templates.yaml`:

```yaml
my-template:
  model: llama3.2          # optional — overrides -m if not explicitly set
  system: |
    You are a friendly assistant who always responds in pirate dialect.
    Arr, ye must be thorough but concise.
```

Then use it:

```bash
olly prompt "Explain async/await" --template my-template
```

---

### `models`

List all models currently downloaded on your Ollama instance.

```
olly models
```

Output:

```
  Name                    Size    Modified    Format    Params
  codellama               3.8 GB  2025-04-10  gguf      7B
  gemma3                  5.0 GB  2025-04-01  gguf      9B
  llama3.2                2.0 GB  2025-03-22  gguf      3.2B
  nomic-embed-text        0.3 GB  2025-03-01  gguf      137M

  4 model(s) installed
```

---

### `pull`

Download a model from the Ollama registry. Shows real-time download progress.

```
olly pull MODEL_NAME
```

**Examples:**

```bash
olly pull llama3.2
olly pull codellama:13b
olly pull gemma3:27b
olly pull nomic-embed-text    # required for rag and embed commands
olly pull mistral
olly pull deepseek-r1
```

---

### `embed`

Generate a vector embedding for a piece of text. Useful for testing embedding models before building a RAG pipeline.

```
olly embed [OPTIONS] TEXT
```

**Options:**

| Flag | Default | Description |
|------|---------|-------------|
| `-m, --model` | `nomic-embed-text` | Embedding model to use |
| `--dims` | off | Show only the dimension count, not the vector preview |

**Examples:**

```bash
# Preview the embedding (first 8 dimensions)
olly embed "semantic search is powerful"

# Just get the dimension count
olly embed "hello world" --dims

# Use a different model
olly embed "my text" -m mxbai-embed-large
```

---

### `bench`

Benchmark a model's inference speed by measuring tokens per second over multiple runs.

```
olly bench [OPTIONS]
```

**Options:**

| Flag | Default | Description |
|------|---------|-------------|
| `-m, --model` | `llama3.2` | Model to benchmark |
| `-n, --runs` | `3` | Number of runs to average |
| `-p, --prompt` | `List the planets in our solar system.` | Prompt to use for each run |

**Examples:**

```bash
# Benchmark default model with 3 runs
olly bench

# Compare two models
olly bench -m llama3.2 -n 5
olly bench -m mistral  -n 5

# Custom prompt
olly bench -m codellama -p "Write a recursive Fibonacci function in Python."

# Quick single-run check
olly bench -m gemma3 -n 1
```

Output:

```
Run 1/3… 47.3 tok/s  (187 tokens, 3.95s)
Run 2/3… 46.8 tok/s  (187 tokens, 4.00s)
Run 3/3… 48.1 tok/s  (187 tokens, 3.88s)

Average: 47.4 tok/s  (187 tokens/run)
```

---

### `session`

Manage saved chat sessions. Sessions are stored as JSON files in `~/.olly_sessions/`.

#### `session list`

List all saved sessions.

```bash
olly session list
```

Output:

```
  Name           Model       Messages  Saved
  my-project     llama3.2    14        2026-04-10 09:32
  rust-help      codellama   8         2026-04-09 14:17
```

#### `session show`

Print a saved session's full conversation with Markdown rendering.

```bash
olly session show NAME

# Example
olly session show my-project
```

#### `session delete`

Delete a saved session (prompts for confirmation).

```bash
olly session delete NAME

# Example
olly session delete my-project
```

---

### `rag`

Index a local directory of text or code files and answer questions against it using retrieval-augmented generation. Embeddings and chunks are stored locally in `~/.olly_rag/` — no external vector database required.

**Supported file types:** `.py`, `.js`, `.ts`, `.go`, `.rs`, `.java`, `.md`, `.txt`, `.yaml`, `.json`, `.html`, `.css`, `.sh`, and more.

---

#### `rag index`

Recursively scan a directory, chunk files into overlapping word segments, embed each chunk, and save the index to disk. Unchanged files (detected by MD5 hash) are skipped on re-runs.

```
olly rag index [OPTIONS] DIRECTORY
```

**Options:**

| Flag | Default | Description |
|------|---------|-------------|
| `--name` | required | Name for this index |
| `--chunk` | `400` | Words per chunk |
| `--overlap` | `80` | Overlap between adjacent chunks (words) |
| `--embed-model` | `nomic-embed-text` | Embedding model |
| `--force` | off | Re-index all files, ignoring the hash cache |

**Examples:**

```bash
# Index a project
olly rag index ./src --name myapp

# Index docs with smaller chunks (better for prose)
olly rag index ~/docs --name notes --chunk 250 --overlap 50

# Force full re-index after major changes
olly rag index ./src --name myapp --force

# Use a different embedding model
olly rag index ./src --name myapp --embed-model mxbai-embed-large
```

---

#### `rag ask`

Ask a natural language question against an indexed directory. Retrieves the top-k most relevant chunks and passes them to the chat model as grounded context.

```
olly rag ask [OPTIONS] NAME QUESTION
```

**Options:**

| Flag | Default | Description |
|------|---------|-------------|
| `-m, --model` | `llama3.2` | Chat model for answering |
| `-k, --top-k` | `5` | Number of chunks to retrieve |
| `--show-sources` | off | Print the retrieved chunks and their similarity scores |

**Examples:**

```bash
# Basic question
olly rag ask myapp "How is the database connection configured?"

# Show which files were used as context
olly rag ask myapp "What does the auth middleware do?" --show-sources

# Use a code-focused model
olly rag ask myapp "Explain the retry logic in the HTTP client" -m codellama

# Retrieve more context for complex questions
olly rag ask myapp "Walk me through the full request lifecycle" -k 10
```

---

#### `rag ls`

List all saved RAG indexes.

```bash
olly rag ls
```

Output:

```
  Name    Root             Chunks  Created
  myapp   /home/user/src   1,842   2026-04-10 09:15
  notes   /home/user/docs  394     2026-04-09 11:02
```

---

#### `rag drop`

Delete a RAG index (prompts for confirmation).

```bash
olly rag drop NAME

# Example
olly rag drop myapp
```

---

### `watch`

Watch a directory for file saves and automatically generate a summary whenever a file changes. Uses a configurable debounce to avoid firing mid-save or during auto-format chains.

```
olly watch [OPTIONS] [DIRECTORY]
```

**Options:**

| Flag | Default | Description |
|------|---------|-------------|
| `-m, --model` | `llama3.2` | Model to use for summarisation |
| `-s, --system` | — | Inline system prompt for the summariser |
| `-t, --template` | — | Template name from `~/.olly_templates.yaml` |
| `--debounce` | `2.0` | Seconds of quiet time to wait before summarising |
| `--ext` | — | Extra extensions to watch (repeatable flag) |

**Examples:**

```bash
# Watch the current directory
olly watch

# Watch a specific directory
olly watch ./src

# Use a code-focused model with a longer debounce
olly watch ./src -m codellama --debounce 5

# Watch docs and summarise with the doc-writer persona
olly watch ./docs --template doc-writer

# Watch for Vue and Svelte files too
olly watch ./src --ext .vue --ext .svelte

# Custom system prompt
olly watch . --system "Summarise what changed and flag any potential bugs."
```

**How it works:** When a matching file changes, olly waits for the debounce period (resetting on each new save event), then reads the file and asks the model for a one-paragraph summary. The summary is rendered inline in your terminal.

---

### `serve`

Start a local FastAPI server that wraps olly as an HTTP API. Useful for giving a team access to a shared Ollama instance without everyone needing Ollama installed locally. Swagger UI is auto-generated at `/docs`.

```
olly serve [OPTIONS]
```

**Options:**

| Flag | Default | Description |
|------|---------|-------------|
| `--host` | `0.0.0.0` | Host to bind to |
| `--port` | `8000` | Port to listen on |
| `-m, --model` | `llama3.2` | Default model for all endpoints |
| `--reload` | off | Enable hot-reload (useful for development) |

**Examples:**

```bash
# Start with defaults
olly serve

# Different port and model
olly serve --port 9000 -m mistral

# Localhost-only (don't expose to the network)
olly serve --host 127.0.0.1

# Development mode with hot-reload
olly serve --reload
```

**API endpoints:**

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/` | Health check — returns status, host, default model, and available models |
| `GET` | `/models` | List all locally available models |
| `POST` | `/ask` | One-shot Q&A, streams tokens via Server-Sent Events |
| `POST` | `/chat` | Multi-turn chat, streams tokens via Server-Sent Events |
| `POST` | `/embed` | Generate an embedding vector |
| `POST` | `/rag/ask` | Query a named RAG index |

Swagger UI with interactive docs: `http://localhost:8000/docs`

**Example API calls:**

```bash
# Health check
curl http://localhost:8000/

# One-shot question (SSE streaming)
curl -N -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"prompt": "What is a mutex?", "model": "llama3.2"}'

# Ask with a template
curl -N -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Review this code", "template": "code-reviewer"}'

# Multi-turn chat (SSE streaming)
curl -N -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "model": "llama3.2",
    "messages": [
      {"role": "user",      "content": "What is Go?"},
      {"role": "assistant", "content": "Go is a compiled language..."},
      {"role": "user",      "content": "What makes it fast?"}
    ]
  }'

# Generate embeddings
curl -X POST http://localhost:8000/embed \
  -H "Content-Type: application/json" \
  -d '{"text": "semantic search", "model": "nomic-embed-text"}'

# Query a RAG index
curl -X POST http://localhost:8000/rag/ask \
  -H "Content-Type: application/json" \
  -d '{"index": "myapp", "question": "How does auth work?", "top_k": 5}'
```

**SSE response format** (for `/ask` and `/chat`):

```
data: {"token": "Hello"}
data: {"token": " there"}
data: {"token": "!"}
data: [DONE]
```

---

## Power user recipes

```bash
# Generate a commit message from staged changes
git diff --cached | olly prompt - --template commit-msg

# Code review on the last commit
git diff HEAD~1 | olly prompt "Review for bugs and security issues" - -m codellama

# Explain an unfamiliar codebase
olly rag index ./mystery-repo --name mystery
olly rag ask mystery "Give me a high-level architectural overview"

# Watch docs and auto-summarise as you write
olly watch ./docs --template doc-writer

# Extract structured data from text
olly prompt "Parse: Jane Doe, CTO at Acme, jane@acme.com" --json-out

# Compare model speeds
for model in llama3.2 mistral gemma3; do
  echo "=== $model ===" && olly bench -m $model -n 2
done

# Build a personal Q&A bot from your notes
olly rag index ~/notes --name brain
olly rag ask brain "What did I write about async Python?"

# Share Ollama with your team
OLLAMA_HOST=http://0.0.0.0:11434 olly serve --host 0.0.0.0 --port 8080

# Switch models mid-conversation
olly chat
▶ You  /model deepseek-r1
Switched to deepseek-r1
```

---

## Dependencies

| Package | Used for |
|---------|---------|
| `click` | CLI structure and argument parsing |
| `rich` | Terminal rendering (Markdown, tables, progress bars) |
| `requests` | HTTP calls to the Ollama API |
| `pyyaml` | Parsing `~/.olly_templates.yaml` |
| `watchfiles` | File system watching in `olly watch` |
| `fastapi` | HTTP server in `olly serve` |
| `uvicorn` | ASGI server for FastAPI |
| `numpy` | Faster cosine similarity in `olly rag` (falls back to pure Python if unavailable) |

Install everything:

```bash
pip install click rich requests pyyaml watchfiles fastapi uvicorn numpy
```

Or via `setup.py`:

```bash
pip install -e .
```
