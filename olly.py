#!/usr/bin/env python3
"""
olly — a CLI companion for Ollama
"""

import click
import requests
import json
import sys
import os
import time
import readline
import math
import hashlib
import textwrap
import threading
from pathlib import Path
from datetime import datetime
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, MofNCompleteColumn
from rich.syntax import Syntax
from rich.theme import Theme
from rich import box

try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

# ── theme ─────────────────────────────────────────────────────────────────────

custom_theme = Theme({
    "user":      "bold cyan",
    "assistant": "bold green",
    "system":    "dim yellow",
    "error":     "bold red",
    "muted":     "dim white",
    "accent":    "bold white",
})

console = Console(theme=custom_theme, highlight=False)

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
HISTORY_FILE = Path.home() / ".olly_history"
SESSION_DIR  = Path.home() / ".olly_sessions"
SESSION_DIR.mkdir(exist_ok=True)

DEFAULT_MODEL = "llama3.2"

# ── helpers ───────────────────────────────────────────────────────────────────

def api(path: str, payload: dict, stream: bool = False):
    """POST to Ollama and return response (or streaming iterator)."""
    url = f"{OLLAMA_HOST}{path}"
    try:
        r = requests.post(url, json=payload, stream=stream, timeout=120)
        r.raise_for_status()
        return r
    except requests.exceptions.ConnectionError:
        console.print(
            "\n[error]✗  Cannot connect to Ollama.[/error]\n"
            f"[muted]Is it running? Try: [accent]ollama serve[/accent]\n"
            f"Host: {OLLAMA_HOST}[/muted]"
        )
        sys.exit(1)


def get_models() -> list[str]:
    try:
        r = requests.get(f"{OLLAMA_HOST}/api/tags", timeout=5)
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]
    except Exception as e:
        return []


def stream_chat(
    messages: list,
    model: str,
    system: str | None = None,
    *,
    print_tokens: bool = True,
) -> str:
    """Stream a chat response and return the full text.

    If `print_tokens` is False, tokens are collected silently so the caller can
    render the final response once (e.g. as Markdown) without duplicate output.
    """
    if system:
        messages = [{"role": "system", "content": system}] + messages

    resp = api("/api/chat", {"model": model, "messages": messages, "stream": True}, stream=True)

    full = []
    console.print(f"\n[assistant]◆ {model}[/assistant]  ", end="")

    for raw in resp.iter_lines():
        if not raw:
            continue
        chunk = json.loads(raw)
        if chunk.get("done"):
            break
        token = chunk["message"]["content"]
        full.append(token)
        if print_tokens:
            print(token, end="", flush=True)

    if print_tokens:
        print()  # newline after stream
    return "".join(full)


def save_session(name: str, messages: list, model: str):
    path = SESSION_DIR / f"{name}.json"
    path.write_text(json.dumps({"model": model, "messages": messages, "saved": datetime.now().isoformat()}, indent=2))
    return path


def load_session(name: str) -> tuple[list, str]:
    path = SESSION_DIR / f"{name}.json"
    if not path.exists():
        console.print(f"[error]Session '{name}' not found.[/error]")
        sys.exit(1)
    data = json.loads(path.read_text())
    return data["messages"], data.get("model", DEFAULT_MODEL)


# ── CLI root ──────────────────────────────────────────────────────────────────

@click.group()
@click.version_option("2.0.0", prog_name="olly")
def cli():
    """olly — a slick CLI companion for Ollama.

    Run `olly --help` to see commands and options.
    """
    pass


# ── chat ──────────────────────────────────────────────────────────────────────

@cli.command()
@click.option("-m", "--model",   default=DEFAULT_MODEL, show_default=True, help="Model to use.")
@click.option("-s", "--system",  default=None,          help="System prompt to set the assistant's persona.")
@click.option("--load",          default=None,          help="Resume a saved session by name.")
@click.option("--save",          default=None,          help="Auto-save session with this name on exit.")
@click.option("--no-markdown",   is_flag=True,          help="Print raw text instead of rendered Markdown.")
def chat(model, system, load, save, no_markdown):
    """Start an interactive multi-turn conversation."""

    messages = []
    if load:
        messages, model = load_session(load)
        console.print(f"[muted]Resumed session [accent]'{load}'[/accent] ({len(messages)} messages)[/muted]")

    console.print(Panel(
        f"[accent]Model:[/accent] {model}\n"
        f"[accent]Host:[/accent]  {OLLAMA_HOST}\n"
        f"[muted]Type [accent]/help[/accent] for commands, [accent]/quit[/accent] to exit.[/muted]",
        title="[bold]olly chat[/bold]",
        border_style="bright_black",
        padding=(0, 1),
    ))

    if system:
        console.print(f"[system]⚙  System: {system[:80]}{'…' if len(system) > 80 else ''}[/system]")

    # Tab completion for slash commands
    slash_commands = ["/quit", "/exit", "/help", "/clear", "/save", "/model",
                      "/system", "/history", "/copy", "/retry"]
    readline.set_completer(lambda text, state: (
        [c for c in slash_commands if c.startswith(text)] + [None]
    )[state])
    readline.parse_and_bind("tab: complete")
    if HISTORY_FILE.exists():
        readline.read_history_file(HISTORY_FILE)

    last_reply = ""
    while True:
        try:
            user_input = input("\n\033[96m▶ You  \033[0m").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not user_input:
            continue

        readline.write_history_file(HISTORY_FILE)

        # ── slash commands ─────────────────────────────────
        if user_input.startswith("/"):
            cmd = user_input.split()[0]
            args = user_input[len(cmd):].strip()

            if cmd in ("/quit", "/exit"):
                break
            elif cmd == "/help":
                table = Table(box=box.SIMPLE, show_header=False, padding=(0, 2))
                table.add_column(style="accent")
                table.add_column(style="muted")
                cmds = [
                    ("/quit",    "Exit the session"),
                    ("/clear",   "Clear conversation history"),
                    ("/save <name>",   "Save session to file"),
                    ("/model <name>",  "Switch model mid-session"),
                    ("/system <text>", "Change the system prompt"),
                    ("/history",       "Show conversation so far"),
                    ("/retry",         "Re-run the last user message"),
                ]
                for c, d in cmds:
                    table.add_row(c, d)
                console.print(table)
                continue
            elif cmd == "/clear":
                messages.clear()
                last_reply = ""
                console.print("[muted]History cleared.[/muted]")
                continue
            elif cmd == "/save":
                name = args or f"session_{int(time.time())}"
                p = save_session(name, messages, model)
                console.print(f"[muted]Saved → {p}[/muted]")
                continue
            elif cmd == "/model":
                if args:
                    model = args
                    console.print(f"[muted]Switched to [accent]{model}[/accent][/muted]")
                else:
                    console.print(f"[muted]Current model: [accent]{model}[/accent][/muted]")
                continue
            elif cmd == "/system":
                system = args
                console.print(f"[system]⚙  System updated.[/system]")
                continue
            elif cmd == "/history":
                for msg in messages:
                    role_color = "user" if msg["role"] == "user" else "assistant"
                    console.print(f"[{role_color}]{msg['role'].upper()}[/{role_color}]  {msg['content'][:200]}")
                continue
            elif cmd == "/retry":
                if messages and messages[-1]["role"] == "assistant":
                    messages.pop()
                if not messages:
                    console.print("[muted]Nothing to retry.[/muted]")
                    continue
                user_input = messages.pop()["content"]
            else:
                console.print(f"[error]Unknown command: {cmd}[/error]")
                continue

        messages.append({"role": "user", "content": user_input})
        last_reply = stream_chat(
            messages,
            model,
            system=system,
            print_tokens=no_markdown,
        )

        if not no_markdown:
            try:
                console.print(Markdown(last_reply))
            except Exception:
                console.print(last_reply)
        
        messages.append({"role": "assistant", "content": last_reply})

    if save and messages:
        p = save_session(save, messages, model)
        console.print(f"\n[muted]Session saved → {p}[/muted]")

    console.print("\n[muted]Goodbye.[/muted]")


# ── prompt ───────────────────────────────────────────────────────────────────────

TEMPLATES_FILE = Path.home() / ".olly_templates.yaml"

def _load_template(name: str) -> dict:
    """Load a named template from ~/.olly_templates.yaml."""
    if not HAS_YAML:
        console.print("[error]pyyaml is required for --template. Run: pip install pyyaml[/error]")
        sys.exit(1)
    if not TEMPLATES_FILE.exists():
        # Create a starter file on first use
        starter = textwrap.dedent("""\
            # olly prompt templates — edit or add your own
            # Usage: olly prompt "my question" --template <name>

            code-reviewer:
              model: codellama
              system: |
                You are a senior software engineer conducting a thorough code review.
                Focus on correctness, security vulnerabilities, performance, and readability.
                Be direct. Provide specific suggestions with corrected code snippets.

            rubber-duck:
              system: |
                You are a patient rubber duck debugger. Ask clarifying questions
                to help the user reason through their problem step by step.
                Do not give the answer directly — guide them to find it themselves.

            doc-writer:
              system: |
                You are a technical writer. Transform the provided code or notes into
                clear, concise documentation suitable for a README or API reference.
                Use Markdown. Include usage examples.

            sql-expert:
              model: llama3.2
              system: |
                You are a SQL expert. Write clean, optimised queries.
                Prefer CTEs over nested subqueries. Explain any non-obvious choices briefly.

            commit-msg:
              system: |
                Generate a conventional commit message for the following diff.
                Format: <type>(<scope>): <subject>
                Types: feat, fix, docs, style, refactor, test, chore.
                Be concise. No period at end. Max 72 characters.
        """)
        TEMPLATES_FILE.write_text(starter)
        console.print(f"[muted]Created starter templates at [accent]{TEMPLATES_FILE}[/accent][/muted]")

    with open(TEMPLATES_FILE) as f:
        data = yaml.safe_load(f)

    if name not in data:
        console.print(f"[error]Template '{name}' not found.[/error]")
        console.print(f"[muted]Available: {', '.join(data.keys())}[/muted]")
        sys.exit(1)

    return data[name]


@cli.command("templates")
def list_templates():
    """List all available prompt templates."""
    if not HAS_YAML:
        console.print("[error]pyyaml required. Run: pip install pyyaml[/error]")
        return
    if not TEMPLATES_FILE.exists():
        console.print(f"[muted]No templates file yet. Run [accent]olly prompt --template anything[/accent] to create one.[/muted]")
        return
    with open(TEMPLATES_FILE) as f:
        data = yaml.safe_load(f) or {}

    table = Table(box=box.SIMPLE_HEAD, border_style="bright_black",
                  header_style="bold white", padding=(0, 2))
    table.add_column("Name",   style="accent")
    table.add_column("Model",  style="muted")
    table.add_column("System prompt preview", style="muted")
    for name, cfg in data.items():
        m = cfg.get("model", DEFAULT_MODEL)
        preview = (cfg.get("system", "") or "").replace("\n", " ").strip()[:70]
        table.add_row(name, m, preview + ("…" if len(preview) == 70 else ""))
    console.print(table)
    console.print(f"[muted]Templates file: {TEMPLATES_FILE}[/muted]")


@cli.command()
@click.argument("prompt")
@click.option("-m", "--model",    default=DEFAULT_MODEL, show_default=True)
@click.option("-s", "--system",   default=None, help="Inline system prompt.")
@click.option("-t", "--template", default=None, help="Load system prompt from ~/.olly_templates.yaml.")
@click.option("--json-out",       is_flag=True, help="Force JSON output.")
@click.option("--no-markdown",    is_flag=True)
def prompt(prompt, model, system, template, json_out, no_markdown):
    """One-shot question — no history, just an answer.

    \b
    Examples:
      olly prompt "What is a mutex?"
      olly prompt "Convert this to TypeScript" < input.py
      echo "Summarise this" | olly prompt -
      git diff | olly prompt - --template commit-msg
      cat main.py | olly prompt "review this" - --template code-reviewer
    """
    # Support piped input
    if prompt == "-":
        prompt = sys.stdin.read().strip()

    # Load template — overrides -s/--system, optionally overrides model
    if template:
        tmpl = _load_template(template)
        system = tmpl.get("system", system)
        if "model" in tmpl and model == DEFAULT_MODEL:
            model = tmpl["model"]
        console.print(f"[system]⚙  template: {template}  ·  model: {model}[/system]")

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
    }
    if system:
        payload["messages"].insert(0, {"role": "system", "content": system})
    if json_out:
        payload["format"] = "json"

    # If we're going to render the final output (Markdown/JSON), don't also
    # stream raw tokens to stdout or we’ll duplicate the response.
    print_tokens = bool(no_markdown and not json_out)
    resp = api("/api/chat", payload, stream=True)
    console.print(f"[assistant]◆ {model}[/assistant]  ", end="")

    full = []
    for raw in resp.iter_lines():
        if not raw:
            continue
        chunk = json.loads(raw)
        if chunk.get("done"):
            break
        token = chunk["message"]["content"]
        full.append(token)
        if print_tokens:
            print(token, end="", flush=True)

    if print_tokens:
        print()
    result = "".join(full)

    if json_out:
        try:
            parsed = json.loads(result)
            syn = Syntax(json.dumps(parsed, indent=2), "json", theme="monokai")
            console.print(syn)
        except Exception:
            console.print(result)
    elif not no_markdown:
        try:
            console.print(Markdown(result))
        except Exception:
            pass
    elif not print_tokens:
        # Raw text output without token streaming.
        console.print(result)


# ── models ────────────────────────────────────────────────────────────────────

@cli.command()
def models():
    """List all locally available models."""
    try:
        r = requests.get(f"{OLLAMA_HOST}/api/tags", timeout=5)
        r.raise_for_status()
        data = r.json().get("models", [])
    except Exception as e:
        console.print(f"[error]Failed to fetch models: {e}[/error]")
        return

    if not data:
        console.print("[muted]No models found. Run [accent]olly pull <model>[/accent] to download one.[/muted]")
        return

    table = Table(
        title="Local Models",
        box=box.SIMPLE_HEAD,
        border_style="bright_black",
        header_style="bold white",
        padding=(0, 2),
    )
    table.add_column("Name",     style="accent",   no_wrap=True)
    table.add_column("Size",     style="muted",    justify="right")
    table.add_column("Modified", style="muted")
    table.add_column("Format",   style="muted")
    table.add_column("Params",   style="muted")

    for m in sorted(data, key=lambda x: x["name"]):
        size_gb = m.get("size", 0) / 1e9
        size_str = f"{size_gb:.1f} GB"
        mod = m.get("modified_at", "")[:10]
        details = m.get("details", {})
        fmt    = details.get("format", "—")
        params = details.get("parameter_size", "—")
        table.add_row(m["name"], size_str, mod, fmt, params)

    console.print(table)
    console.print(f"[muted]{len(data)} model(s) installed[/muted]")


# ── pull ──────────────────────────────────────────────────────────────────────

@cli.command()
@click.argument("model_name")
def pull(model_name):
    """Download a model from the Ollama registry.

    \b
    Examples:
      olly pull llama3.2
      olly pull codellama:13b
      olly pull nomic-embed-text
    """
    console.print(f"[muted]Pulling [accent]{model_name}[/accent]…[/muted]\n")
    try:
        r = requests.post(
            f"{OLLAMA_HOST}/api/pull",
            json={"name": model_name},
            stream=True,
            timeout=600,
        )
        r.raise_for_status()
    except requests.exceptions.ConnectionError:
        console.print("[error]Cannot connect to Ollama.[/error]")
        return

    last_status = ""
    for raw in r.iter_lines():
        if not raw:
            continue
        chunk = json.loads(raw)
        status = chunk.get("status", "")
        if status != last_status:
            if "pulling" in status or "verifying" in status or "writing" in status:
                console.print(f"  [muted]{status}[/muted]")
            elif status == "success":
                console.print(f"\n[assistant]✓  {model_name} ready.[/assistant]")
            last_status = status

        # Show download progress
        total   = chunk.get("total", 0)
        completed = chunk.get("completed", 0)
        if total and completed:
            pct = completed / total * 100
            bar = "█" * int(pct / 5) + "░" * (20 - int(pct / 5))
            print(f"\r  [{bar}] {pct:5.1f}%", end="", flush=True)


# ── session ───────────────────────────────────────────────────────────────────

@cli.group()
def session():
    """Manage saved chat sessions."""
    pass


@session.command("list")
def session_list():
    """List all saved sessions."""
    files = sorted(SESSION_DIR.glob("*.json"))
    if not files:
        console.print("[muted]No sessions saved yet.[/muted]")
        return

    table = Table(box=box.SIMPLE_HEAD, border_style="bright_black",
                  header_style="bold white", padding=(0, 2))
    table.add_column("Name",     style="accent")
    table.add_column("Model",    style="muted")
    table.add_column("Messages", style="muted", justify="right")
    table.add_column("Saved",    style="muted")

    for f in files:
        try:
            data = json.loads(f.read_text())
            table.add_row(
                f.stem,
                data.get("model", "—"),
                str(len(data.get("messages", []))),
                data.get("saved", "")[:16],
            )
        except Exception:
            table.add_row(f.stem, "—", "—", "—")

    console.print(table)


@session.command("show")
@click.argument("name")
def session_show(name):
    """Print a saved session's conversation."""
    messages, model = load_session(name)
    console.print(Panel(f"[accent]{name}[/accent]  ·  {model}",
                        border_style="bright_black"))
    for msg in messages:
        if msg["role"] == "user":
            console.print(f"\n[user]▶ You[/user]\n{msg['content']}")
        else:
            console.print(f"\n[assistant]◆ {model}[/assistant]")
            console.print(Markdown(msg["content"]))


@session.command("delete")
@click.argument("name")
@click.confirmation_option(prompt="Delete this session?")
def session_delete(name):
    """Delete a saved session."""
    path = SESSION_DIR / f"{name}.json"
    if path.exists():
        path.unlink()
        console.print(f"[muted]Deleted '{name}'.[/muted]")
    else:
        console.print(f"[error]Session '{name}' not found.[/error]")


# ── bench ─────────────────────────────────────────────────────────────────────

@cli.command()
@click.option("-m", "--model",   default=DEFAULT_MODEL, show_default=True)
@click.option("-n", "--runs",    default=3, show_default=True, help="Number of runs to average.")
@click.option("-p", "--prompt",  default="List the planets in our solar system.", show_default=True)
def bench(model, runs, prompt):
    """Benchmark model inference speed (tokens/sec)."""
    console.print(Panel(
        f"[accent]Model:[/accent] {model}  ·  [accent]Runs:[/accent] {runs}\n"
        f"[accent]Prompt:[/accent] {prompt[:60]}{'…' if len(prompt) > 60 else ''}",
        title="Benchmark",
        border_style="bright_black",
    ))

    results = []
    for i in range(runs):
        console.print(f"[muted]Run {i+1}/{runs}…[/muted]", end=" ")
        t0 = time.perf_counter()
        token_count = 0
        resp = api("/api/chat",
                   {"model": model, "messages": [{"role": "user", "content": prompt}],
                    "stream": True},
                   stream=True)
        for raw in resp.iter_lines():
            if not raw:
                continue
            chunk = json.loads(raw)
            if chunk.get("done"):
                break
            token_count += 1
        elapsed = time.perf_counter() - t0
        tps = token_count / elapsed if elapsed else 0
        results.append((token_count, elapsed, tps))
        console.print(f"[accent]{tps:.1f}[/accent] tok/s  ({token_count} tokens, {elapsed:.2f}s)")

    avg_tps = sum(r[2] for r in results) / len(results)
    avg_tok = sum(r[0] for r in results) / len(results)
    console.print(f"\n[assistant]Average: {avg_tps:.1f} tok/s  ({avg_tok:.0f} tokens/run)[/assistant]")


# ── embed ─────────────────────────────────────────────────────────────────────

@cli.command()
@click.argument("text")
@click.option("-m", "--model",  default="nomic-embed-text", show_default=True)
@click.option("--dims",         is_flag=True, help="Show only dimension count.")
def embed(text, model, dims):
    """Generate a text embedding vector.

    \b
    Examples:
      olly embed "hello world"
      olly embed "my query" --dims
    """
    with Progress(SpinnerColumn(), TextColumn("[muted]Embedding…[/muted]"),
                  transient=True) as p:
        p.add_task("")
        r = api("/api/embed", {"model": model, "input": text})
        vec = r.json()["embeddings"][0]

    if dims:
        console.print(f"[accent]{len(vec)}[/accent] dimensions")
    else:
        console.print(f"[muted]Model:[/muted] {model}  [muted]Dims:[/muted] {len(vec)}")
        preview = [f"{v:.4f}" for v in vec[:8]]
        console.print(f"[accent][{', '.join(preview)}, …][/accent]")


# ── rag ───────────────────────────────────────────────────────────────────────

RAG_STORE_DIR = Path.home() / ".olly_rag"
RAG_STORE_DIR.mkdir(exist_ok=True)

# Text extensions to index
TEXT_EXTS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs", ".java", ".c", ".cpp",
    ".h", ".cs", ".rb", ".php", ".swift", ".kt", ".md", ".txt", ".rst",
    ".yaml", ".yml", ".toml", ".json", ".html", ".css", ".sh", ".env.example",
}


def _chunk_text(text: str, size: int = 400, overlap: int = 80) -> list[str]:
    """Split text into overlapping word-level chunks."""
    words = text.split()
    chunks = []
    i = 0
    while i < len(words):
        chunk = " ".join(words[i : i + size])
        if chunk.strip():
            chunks.append(chunk)
        i += size - overlap
    return chunks


def _get_embedding(text: str, model: str = "nomic-embed-text") -> list[float]:
    r = api("/api/embed", {"model": model, "input": text[:2000]})
    return r.json()["embeddings"][0]


def _cosine(a: list, b: list) -> float:
    if not HAS_NUMPY:
        dot = sum(x * y for x, y in zip(a, b))
        na  = math.sqrt(sum(x * x for x in a))
        nb  = math.sqrt(sum(x * x for x in b))
        return dot / (na * nb + 1e-9)
    a, b = np.array(a), np.array(b)
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def _index_path(name: str) -> Path:
    return RAG_STORE_DIR / f"{name}.json"


@cli.group()
def rag():
    """Index a local directory and answer questions against it.

    \b
    Workflow:
      olly rag index ./my-project --name myproj
      olly rag ask myproj "How does authentication work?"
      olly rag ls
    """
    pass


@rag.command("index")
@click.argument("directory", type=click.Path(exists=True, file_okay=False))
@click.option("--name",    required=True, help="Name for this index.")
@click.option("--chunk",   default=400,   show_default=True, help="Words per chunk.")
@click.option("--overlap", default=80,    show_default=True, help="Overlap between chunks.")
@click.option("--embed-model", default="nomic-embed-text", show_default=True)
@click.option("--force",   is_flag=True,  help="Re-index even if unchanged files.")
def rag_index(directory, name, chunk, overlap, embed_model, force):
    """Recursively index a directory of text/code files.

    \b
    Examples:
      olly rag index ./src --name myapp
      olly rag index ~/docs --name notes --chunk 300
    """
    root = Path(directory).resolve()
    index_path = _index_path(name)

    # Load existing index to detect unchanged files
    existing: dict = {}
    if index_path.exists():
        existing = json.loads(index_path.read_text())

    # Collect files
    files = [
        f for f in root.rglob("*")
        if f.is_file()
        and f.suffix.lower() in TEXT_EXTS
        and ".git" not in f.parts
        and "node_modules" not in f.parts
        and "__pycache__" not in f.parts
    ]

    if not files:
        console.print(f"[error]No indexable files found in {root}[/error]")
        return

    # Build/update chunks list
    all_chunks = existing.get("chunks", [])
    # Remove chunks from files that will be re-indexed
    file_hashes = {c["file"]: c.get("hash") for c in all_chunks}
    new_chunks = []
    skipped = 0

    console.print(Panel(
        f"[accent]Directory:[/accent] {root}\n"
        f"[accent]Index:[/accent]     {name}\n"
        f"[accent]Files:[/accent]     {len(files)} eligible",
        title="[bold]olly rag index[/bold]",
        border_style="bright_black",
        padding=(0, 1),
    ))

    with Progress(
        SpinnerColumn(),
        TextColumn("[muted]{task.description}[/muted]"),
        BarColumn(),
        MofNCompleteColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Indexing files", total=len(files))

        for f in files:
            rel = str(f.relative_to(root))
            progress.update(task, description=f"  {rel[:50]}")

            try:
                content = f.read_text(errors="ignore")
            except Exception:
                progress.advance(task)
                continue

            file_hash = hashlib.md5(content.encode()).hexdigest()

            if not force and file_hashes.get(rel) == file_hash:
                # Keep existing chunks for this file
                new_chunks.extend(c for c in all_chunks if c["file"] == rel)
                skipped += 1
                progress.advance(task)
                continue

            # Chunk and embed
            text_chunks = _chunk_text(content, chunk, overlap)
            for i, text in enumerate(text_chunks):
                vec = _get_embedding(text, embed_model)
                new_chunks.append({
                    "file":  rel,
                    "hash":  file_hash,
                    "index": i,
                    "text":  text,
                    "vec":   vec,
                })

            progress.advance(task)

    index_data = {
        "name":        name,
        "root":        str(root),
        "embed_model": embed_model,
        "created":     datetime.now().isoformat(),
        "chunks":      new_chunks,
    }
    index_path.write_text(json.dumps(index_data))

    console.print(
        f"\n[assistant]✓  Index '{name}' saved.[/assistant]\n"
        f"[muted]{len(new_chunks)} chunks  ·  "
        f"{len(files) - skipped} files embedded  ·  "
        f"{skipped} unchanged skipped[/muted]"
    )


@rag.command("ask")
@click.argument("name")
@click.argument("question")
@click.option("-m", "--model",   default=DEFAULT_MODEL, show_default=True)
@click.option("-k", "--top-k",   default=5,  show_default=True, help="Number of chunks to retrieve.")
@click.option("--show-sources",  is_flag=True, help="Print the retrieved source chunks.")
def rag_ask(name, question, model, top_k, show_sources):
    """Ask a question against an indexed directory.

    \b
    Examples:
      olly rag ask myapp "How is the database connection configured?"
      olly rag ask myapp "What does the auth middleware do?" --show-sources
    """
    index_path = _index_path(name)
    if not index_path.exists():
        console.print(f"[error]Index '{name}' not found. Run: olly rag index <dir> --name {name}[/error]")
        sys.exit(1)

    data = json.loads(index_path.read_text())
    chunks = data["chunks"]
    embed_model = data.get("embed_model", "nomic-embed-text")
    root = data.get("root", "")

    with Progress(SpinnerColumn(), TextColumn("[muted]Embedding query…[/muted]"), transient=True) as p:
        p.add_task("")
        q_vec = _get_embedding(question, embed_model)

    # Score all chunks
    scored = sorted(
        chunks,
        key=lambda c: _cosine(q_vec, c["vec"]),
        reverse=True,
    )[:top_k]

    if show_sources:
        console.print(f"\n[muted]Top {top_k} retrieved chunks:[/muted]")
        for i, c in enumerate(scored, 1):
            score = _cosine(q_vec, c["vec"])
            console.print(f"[accent]{i}.[/accent] [muted]{c['file']}  ·  score {score:.3f}[/muted]")
            console.print(Panel(c["text"][:300] + ("…" if len(c["text"]) > 300 else ""),
                                border_style="bright_black", padding=(0, 1)))

    # Build context
    context_parts = []
    for c in scored:
        context_parts.append(f"### {c['file']}\n{c['text']}")
    context = "\n\n".join(context_parts)

    system = (
        f"You are a helpful assistant with access to a codebase rooted at: {root}\n"
        "Answer questions using ONLY the provided context. "
        "If the context is insufficient, say so. "
        "Reference file paths when relevant."
    )
    prompt = f"Context:\n\n{context}\n\n---\n\nQuestion: {question}"

    console.print(f"\n[assistant]◆ {model}[/assistant]  ", end="")
    full = []
    resp = api("/api/chat", {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user",   "content": prompt},
        ],
        "stream": True,
    }, stream=True)
    for raw in resp.iter_lines():
        if not raw: continue
        chunk = json.loads(raw)
        if chunk.get("done"): break
        token = chunk["message"]["content"]
        full.append(token)
        print(token, end="", flush=True)
    print()
    console.print(Markdown("".join(full)))


@rag.command("ls")
def rag_ls():
    """List all saved RAG indexes."""
    files = sorted(RAG_STORE_DIR.glob("*.json"))
    if not files:
        console.print("[muted]No indexes yet. Run [accent]olly rag index <dir> --name <name>[/accent][/muted]")
        return
    table = Table(box=box.SIMPLE_HEAD, border_style="bright_black",
                  header_style="bold white", padding=(0, 2))
    table.add_column("Name",   style="accent")
    table.add_column("Root",   style="muted")
    table.add_column("Chunks", style="muted", justify="right")
    table.add_column("Created", style="muted")
    for f in files:
        try:
            d = json.loads(f.read_text())
            table.add_row(d["name"], d.get("root","—"),
                          str(len(d.get("chunks",[]))), d.get("created","")[:16])
        except Exception:
            table.add_row(f.stem, "—", "—", "—")
    console.print(table)


@rag.command("drop")
@click.argument("name")
@click.confirmation_option(prompt="Delete this index?")
def rag_drop(name):
    """Delete a RAG index."""
    p = _index_path(name)
    if p.exists():
        p.unlink()
        console.print(f"[muted]Deleted index '{name}'.[/muted]")
    else:
        console.print(f"[error]Index '{name}' not found.[/error]")


# ── watch ─────────────────────────────────────────────────────────────────────

WATCH_EXTS = TEXT_EXTS  # reuse the same set


def _summarise_file(path: Path, model: str, system: str | None) -> str:
    """Generate a one-paragraph summary of a changed file."""
    try:
        content = path.read_text(errors="ignore")[:4000]
    except Exception as e:
        return f"[Could not read file: {e}]"

    messages = [{"role": "user", "content":
        f"File: {path.name}\n\n```\n{content}\n```\n\n"
        "Summarise what this file does and highlight any recent changes or "
        "notable patterns. Be concise — one short paragraph."}]
    if system:
        messages.insert(0, {"role": "system", "content": system})

    resp = api("/api/chat", {"model": model, "messages": messages, "stream": False})
    return resp.json()["message"]["content"]


@cli.command()
@click.argument("directory", type=click.Path(exists=True, file_okay=False), default=".")
@click.option("-m", "--model",    default=DEFAULT_MODEL, show_default=True)
@click.option("-s", "--system",   default=None,  help="System prompt for the summariser.")
@click.option("-t", "--template", default=None,  help="Template name to use as system prompt.")
@click.option("--debounce",       default=2.0,   show_default=True,
              help="Seconds to wait after last change before summarising.")
@click.option("--ext",            multiple=True,
              help="Extra file extensions to watch (e.g. --ext .vue --ext .svelte).")
def watch(directory, model, system, template, debounce, ext):
    """Watch a directory and auto-summarise files when they change.

    \b
    Examples:
      olly watch ./src
      olly watch . -m codellama --debounce 3
      olly watch ./docs --template doc-writer
    """
    try:
        from watchfiles import watch as wf_watch
    except ImportError:
        console.print("[error]watchfiles required. Run: pip install watchfiles[/error]")
        sys.exit(1)

    if template:
        tmpl = _load_template(template)
        system = tmpl.get("system", system)
        if "model" in tmpl and model == DEFAULT_MODEL:
            model = tmpl["model"]

    root = Path(directory).resolve()
    watch_exts = WATCH_EXTS | {("." + e.lstrip(".")) for e in ext}

    console.print(Panel(
        f"[accent]Directory:[/accent] {root}\n"
        f"[accent]Model:[/accent]     {model}\n"
        f"[accent]Debounce:[/accent]  {debounce}s\n"
        f"[muted]Watching {len(watch_exts)} file types. Press Ctrl+C to stop.[/muted]",
        title="[bold]olly watch[/bold]",
        border_style="bright_black",
        padding=(0, 1),
    ))

    # Debounce: accumulate changes, then process after a quiet period
    pending: dict[Path, threading.Timer] = {}
    lock = threading.Lock()

    def process(path: Path):
        with lock:
            pending.pop(path, None)
        rel = path.relative_to(root)
        console.print(f"\n[accent]◎ Changed:[/accent] {rel}  [muted]({datetime.now().strftime('%H:%M:%S')})[/muted]")
        with Progress(SpinnerColumn(), TextColumn("[muted]Summarising…[/muted]"), transient=True) as p:
            p.add_task("")
            summary = _summarise_file(path, model, system)
        console.print(Panel(
            Markdown(summary),
            title=f"[muted]{rel}[/muted]",
            border_style="bright_black",
            padding=(0, 1),
        ))

    def schedule(path: Path):
        with lock:
            if path in pending:
                pending[path].cancel()
            t = threading.Timer(debounce, process, args=[path])
            pending[path] = t
            t.start()

    try:
        for changes in wf_watch(root):
            for change_type, changed_path in changes:
                p = Path(changed_path)
                if p.suffix.lower() in watch_exts:
                    schedule(p)
    except KeyboardInterrupt:
        with lock:
            for t in pending.values():
                t.cancel()
        console.print("\n[muted]Watch stopped.[/muted]")


# ── serve ─────────────────────────────────────────────────────────────────────

@cli.command()
@click.option("--host",  default="0.0.0.0", show_default=True)
@click.option("--port",  default=8000,       show_default=True)
@click.option("-m", "--model", default=DEFAULT_MODEL, show_default=True,
              help="Default model for all endpoints.")
@click.option("--reload", is_flag=True, help="Enable hot-reload for development.")
def serve(host, port, model, reload):
    """Expose olly as a FastAPI server for team access.

    Starts a local API server with endpoints for chat, ask, embeddings,
    and model listing. Useful for sharing Ollama access across a team
    without everyone needing Ollama installed locally.

    \b
    Endpoints:
      GET  /              Health check + model info
      GET  /models        List available models
      POST /ask           One-shot Q&A (streaming SSE)
      POST /chat          Multi-turn chat (streaming SSE)
      POST /embed         Generate embeddings
      POST /rag/ask       Query a RAG index

    \b
    Examples:
      olly serve
      olly serve --port 9000 -m mistral
      olly serve --host 127.0.0.1 --reload
    """
    try:
        from fastapi import FastAPI, HTTPException
        from fastapi.responses import StreamingResponse
        from pydantic import BaseModel
        import uvicorn
    except ImportError:
        console.print("[error]fastapi and uvicorn required.\nRun: pip install fastapi uvicorn[/error]")
        sys.exit(1)

    # ── App definition (defined inline so it closes over `model`) ─────────────

    app = FastAPI(
        title="olly API",
        description="Local Ollama proxy with RAG and template support.",
        version="2.0.0",
    )

    DEFAULT = model  # capture CLI default

    # ── Schema ────────────────────────────────────────────────────────────────

    class AskRequest(BaseModel):
        prompt: str
        model: str = DEFAULT
        system: str | None = None
        template: str | None = None
        json_output: bool = False

    class ChatMessage(BaseModel):
        role: str
        content: str

    class ChatRequest(BaseModel):
        messages: list[ChatMessage]
        model: str = DEFAULT
        system: str | None = None

    class EmbedRequest(BaseModel):
        text: str
        model: str = "nomic-embed-text"

    class RagRequest(BaseModel):
        index: str
        question: str
        model: str = DEFAULT
        top_k: int = 5

    # ── Routes ────────────────────────────────────────────────────────────────

    @app.get("/")
    def health():
        models_list = get_models()
        return {
            "status": "ok",
            "ollama_host": OLLAMA_HOST,
            "default_model": DEFAULT,
            "models": models_list,
        }

    @app.get("/models")
    def list_models():
        return {"models": get_models()}

    @app.post("/ask")
    def ask_api(req: AskRequest):
        """One-shot Q&A with optional streaming via SSE."""
        system = req.system

        if req.template:
            try:
                tmpl = _load_template(req.template)
                system = tmpl.get("system", system)
            except SystemExit:
                raise HTTPException(status_code=404, detail=f"Template '{req.template}' not found.")

        payload = {
            "model": req.model,
            "messages": [{"role": "user", "content": req.prompt}],
            "stream": True,
        }
        if system:
            payload["messages"].insert(0, {"role": "system", "content": system})
        if req.json_output:
            payload["format"] = "json"

        def generate():
            try:
                resp = requests.post(
                    f"{OLLAMA_HOST}/api/chat", json=payload, stream=True, timeout=120
                )
                resp.raise_for_status()
                for raw in resp.iter_lines():
                    if not raw: continue
                    chunk = json.loads(raw)
                    if chunk.get("done"): break
                    token = chunk["message"]["content"]
                    yield f"data: {json.dumps({'token': token})}\n\n"
                yield "data: [DONE]\n\n"
            except Exception as e:
                yield f"data: {json.dumps({'error': str(e)})}\n\n"

        return StreamingResponse(generate(), media_type="text/event-stream")

    @app.post("/chat")
    def chat_endpoint(req: ChatRequest):
        """Multi-turn chat with streaming SSE."""
        msgs = [{"role": m.role, "content": m.content} for m in req.messages]
        if req.system:
            msgs.insert(0, {"role": "system", "content": req.system})

        def generate():
            try:
                resp = requests.post(
                    f"{OLLAMA_HOST}/api/chat",
                    json={"model": req.model, "messages": msgs, "stream": True},
                    stream=True, timeout=120,
                )
                resp.raise_for_status()
                for raw in resp.iter_lines():
                    if not raw: continue
                    chunk = json.loads(raw)
                    if chunk.get("done"): break
                    token = chunk["message"]["content"]
                    yield f"data: {json.dumps({'token': token})}\n\n"
                yield "data: [DONE]\n\n"
            except Exception as e:
                yield f"data: {json.dumps({'error': str(e)})}\n\n"

        return StreamingResponse(generate(), media_type="text/event-stream")

    @app.post("/embed")
    def embed_endpoint(req: EmbedRequest):
        r = requests.post(
            f"{OLLAMA_HOST}/api/embed",
            json={"model": req.model, "input": req.text},
            timeout=30,
        )
        r.raise_for_status()
        vec = r.json()["embeddings"][0]
        return {"model": req.model, "dimensions": len(vec), "embedding": vec}

    @app.post("/rag/ask")
    def rag_ask_endpoint(req: RagRequest):
        index_path = _index_path(req.index)
        if not index_path.exists():
            raise HTTPException(status_code=404, detail=f"Index '{req.index}' not found.")

        data = json.loads(index_path.read_text())
        chunks = data["chunks"]
        embed_model = data.get("embed_model", "nomic-embed-text")
        root = data.get("root", "")

        r = requests.post(
            f"{OLLAMA_HOST}/api/embed",
            json={"model": embed_model, "input": req.question},
            timeout=30,
        )
        r.raise_for_status()
        q_vec = r.json()["embeddings"][0]

        scored = sorted(chunks, key=lambda c: _cosine(q_vec, c["vec"]), reverse=True)[:req.top_k]
        context = "\n\n".join(f"### {c['file']}\n{c['text']}" for c in scored)
        sources = list({c["file"] for c in scored})

        system = (
            f"You are a helpful assistant with access to a codebase at: {root}\n"
            "Answer using ONLY the provided context. Reference file paths when relevant."
        )
        prompt = f"Context:\n\n{context}\n\n---\n\nQuestion: {req.question}"

        resp = requests.post(
            f"{OLLAMA_HOST}/api/chat",
            json={
                "model": req.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user",   "content": prompt},
                ],
                "stream": False,
            },
            timeout=120,
        )
        resp.raise_for_status()
        answer = resp.json()["message"]["content"]

        return {"answer": answer, "sources": sources, "model": req.model}

    # ── Launch ────────────────────────────────────────────────────────────────

    console.print(Panel(
        f"[accent]Host:[/accent]    {host}:{port}\n"
        f"[accent]Model:[/accent]   {DEFAULT}\n"
        f"[accent]Docs:[/accent]    http://{host if host != '0.0.0.0' else 'localhost'}:{port}/docs\n"
        f"[muted]Press Ctrl+C to stop.[/muted]",
        title="[bold]olly serve[/bold]",
        border_style="bright_black",
        padding=(0, 1),
    ))

    uvicorn.run(app, host=host, port=port, reload=reload, log_level="warning")


# ── entry ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    cli()