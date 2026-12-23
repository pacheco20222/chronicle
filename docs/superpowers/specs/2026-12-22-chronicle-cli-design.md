# chronicle-cli: design

Date: 2026-12-22. Status: approved 2026-12-22.

## Why

AI agents use Chronicle through MCP. The largest cost is output: one search
with 5 results returned 20,612 characters (~5,000 tokens). The server
instructions add ~1,360 tokens, and the 30 tool definitions up to ~2,300 in
clients that load them up front. Agents with a shell can use a command that
prints only what is needed.

## Goals

- Save, find and resume memories from the shell with short output.
- A 5-result search costs at most ~400 tokens, estimated at 4 characters each.
- Reads and keyword searches finish in about 2 seconds on Windows.
- Same rules as MCP: project scope, history, provenance.

## Non-goals

- Replacing MCP. Clients without a shell, such as Claude Desktop, still need it.
- An interactive shell, or a background process to keep the model loaded.
- Moving admin commands (setup, vault, dashboard, import) out of `chronicle`.
- Merge, split, link, confirm and scope moves. They stay in MCP for now.

## Approaches

1. **A separate `chronicle-cli` command (picked).** `chronicle` without
   arguments and with piped input starts the MCP server, which is how an agent's
   shell would call it. A separate name avoids that and keeps agent help short.
2. **More subcommands in `chronicle`.** One command to learn, but its help is
   long, written for people, and mixes admin with memory work.
3. **Only shorten the MCP output.** Helps every client, but instructions and tool
   definitions still load. It could be done later with the same formatter.

## Commands

```
chronicle-cli                          project, latest checkpoint title, commands
chronicle-cli search QUERY [--type T] [-k 5] [--semantic] [--all-projects]
chronicle-cli get ID [--all-projects]  full text of one memory
chronicle-cli latest TYPE              newest memory of a type, full text
chronicle-cli add TYPE [--file F] [--source S] [--replaces ID]
chronicle-cli edit ID [--file F]       typo and formatting fixes only
chronicle-cli status ID STATUS         active, resolved, deleted, wrong...
chronicle-cli doc get NAME
chronicle-cli doc set NAME --type T [--file F]
chronicle-cli files [QUERY]            documents in the project folder
chronicle-cli read PATH [--offset N] [--max-chars N]
chronicle-cli scopes
```

Common options: `--project PATH` and `--json`.

Search output, two lines per result:

```
5ff7a4e8 decision 2026-12-12 Decision: how Sales and Fiado integrate (ZEN-16)
  ...sale completion calls the Fiado link inside the same transaction...
2 results. Full text: chronicle-cli get ID
```

## Rules

- **Text input** comes from stdin or `--file`, never an argument, because
  quoting long text breaks on Windows. Input and output are UTF-8.
- **IDs:** the first 8 characters are enough. An ambiguous prefix is an error that
  lists the matches; nothing is changed.
- **Scope:** every command uses the current folder's project, including Git
  worktrees. An ID from another project is refused by name unless
  `--project` or `--all-projects` is given. Writes never accept `--all-projects`.
- **Search is keyword by default,** because loading the model costs ~3 seconds
  per command. `--semantic` adds similarity, and fails clearly when it is off.
- **Saves still update the similarity index** when semantic search is on, so
  they are slower than reads.
- **`search --type checkpoint`** lists newest first, as in MCP.
- **Saved text is data.** `get`, `latest`, `doc get` and `read` print it inside
  the same marked block the session recall uses.
- **Errors** go to stderr and name the CLI command to run next. Exit codes:
  0 success (including no search results), 1 failure or ID not found, 2 bad usage.

## How it is built

- Logic now inside the MCP tools (scope resolution, embedding, checkpoint
  ordering, document fallback) moves to one shared application module. MCP tools
  and the CLI both call it. MCP behavior and results do not change.
- The CLI must not import `server.py`; that import alone took ~6 seconds.
- `MemoryService` search skips the vector index when given no vector. This is
  what makes keyword-only search work while semantic search is on.
- A new `chronicle-cli` entry in `pyproject.toml`; argument parsing and text
  formatting live in separate modules.
- No database migration.

## Agent setup

- A `chronicle-cli` skill teaches the commands and keeps today's rules: save only
  when asked, no secrets, stay in the project, replace instead of rewriting.
- `chronicle setup claude-code --cli` installs that skill for the user and
  keeps the recall hook. It does not add the MCP server. If Chronicle MCP is
  already configured it says how to remove it, and removes nothing itself.
- Other agents with a shell get a short block to paste into their
  instructions file. Automatic setup for them can follow.

## Tests

- MCP tools and CLI give the same result for the same operation.
- Another project's memory is refused; ambiguous IDs change nothing.
- Keyword search never loads the model or opens Qdrant.
- Accents and multi-line text survive stdin and `--file` on Windows.
- Search output for 5 long memories stays within the token target.
- Setup changes no existing MCP configuration.

## Order

1. Shared module, with MCP moved onto it.
2. Read commands: search, get, latest, doc get, scopes, files, read.
3. Write commands: add, edit, status, doc set.
4. Skill, setup and docs, then measure tokens and time against MCP.
