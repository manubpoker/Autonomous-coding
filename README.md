# Autonomous Coding Agent Demo

A harness demonstrating long-running autonomous coding with the Claude Agent SDK. This project supports two modes:

1. **Single-Agent Mode** - Original two-agent pattern (initializer + coding agent)
2. **Multi-Agent Mode** - Parallel agents with architect-driven work division

## Prerequisites

**Required:** Install the latest versions of both Claude Code and the Claude Agent SDK:

```bash
# Install Claude Code CLI (latest version required)
npm install -g @anthropic-ai/claude-code

# Install Python dependencies
pip install -r requirements.txt
```

Verify your installations:
```bash
claude --version  # Should be latest version
pip show claude-code-sdk  # Check SDK is installed
```

**API Key:** Set your Anthropic API key:
```bash
export ANTHROPIC_API_KEY='your-api-key-here'
```

---

## Mode 1: Single-Agent (Original)

The original implementation with a single initializer followed by sequential coding sessions.

### Quick Start

```bash
python autonomous_agent_demo.py --project-dir ./my_project
```

For testing with limited iterations:
```bash
python autonomous_agent_demo.py --project-dir ./my_project --max-iterations 3
```

### How It Works

1. **Initializer Agent (Session 1):** Reads `app_spec.txt`, creates `feature_list.json` with 200 test cases, sets up project structure, and initializes git.

2. **Coding Agent (Sessions 2+):** Picks up where the previous session left off, implements features one by one, and marks them as passing in `feature_list.json`.

### Timing Expectations

> **Warning: This demo takes a long time to run!**

- **First session (initialization):** Several minutes to generate 200 test cases
- **Subsequent sessions:** 5-15 minutes each depending on complexity
- **Full app:** Many hours across multiple sessions

---

## Mode 2: Multi-Agent (New!)

Parallel agents working on different parts of the codebase simultaneously, coordinated by an architect.

### Quick Start

```bash
python multi_agent_demo.py --project-dir ./my_project
```

### Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        ORCHESTRATOR                              │
│                  (multi_agent_demo.py)                           │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                     ARCHITECT AGENT                              │
│  • Analyzes app_spec.txt                                        │
│  • Divides work into N parallel workstreams                     │
│  • Creates workstream_plan.json with file ownership             │
│  • Defines interfaces between workstreams                       │
└─────────────────────────────────────────────────────────────────┘
                              │
              ┌───────────────┼───────────────┐
              ▼               ▼               ▼
┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐
│ INITIALIZER #1   │ │ INITIALIZER #2   │ │ INITIALIZER #N   │
│ Creates specs    │ │ Creates specs    │ │ Creates specs    │
│ for workstream   │ │ for workstream   │ │ for workstream   │
└──────────────────┘ └──────────────────┘ └──────────────────┘
         │ (parallel)        │                    │
         ▼                   ▼                    ▼
┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐
│ CODING AGENT #1  │ │ CODING AGENT #2  │ │ CODING AGENT #N  │
│ Owns: frontend/  │ │ Owns: backend/   │ │ Owns: shared/    │
│ Reads others'    │ │ Reads others'    │ │ Reads others'    │
│ progress notes   │ │ progress notes   │ │ progress notes   │
└──────────────────┘ └──────────────────┘ └──────────────────┘
         │ (parallel)        │                    │
         └───────────────────┼────────────────────┘
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                    SHARED COORDINATION                           │
│  • shared_progress.json - Real-time agent status                │
│  • handoff_notes/ - Per-agent progress documentation            │
│  • interfaces/ - API contracts between workstreams              │
│  • Git commits from all agents                                  │
└─────────────────────────────────────────────────────────────────┘
```

### Key Features

- **Parallel Execution**: Multiple agents work simultaneously on different parts
- **File Ownership**: Each workstream owns specific directories (prevents conflicts)
- **Shared Communication**: Agents read each other's progress via handoff notes
- **Interface Contracts**: Clear API definitions between workstreams
- **Coordinated Progress**: Central tracking of all agents' status

### Multi-Agent Command Line Options

| Option | Description | Default |
|--------|-------------|---------|
| `--project-dir` | Project directory | `./multi_agent_project` |
| `--max-workstreams` | Max parallel agents | 4 |
| `--max-iterations` | Iterations per agent | Unlimited |
| `--model` | Claude model | `claude-sonnet-4-5-20250929` |
| `--architect-only` | Stop after architect phase | false |
| `--skip-architect` | Use existing workstream_plan.json | false |

### Example Workstream Plan

The architect creates `workstream_plan.json`:

```json
{
  "project_name": "Claude.ai Clone",
  "total_features": 200,
  "workstreams": [
    {
      "id": "frontend-core",
      "description": "React components, layout, and routing",
      "owned_paths": ["src/components/**", "src/pages/**"],
      "read_only_paths": ["src/types/**"],
      "dependencies": ["backend-api"],
      "feature_count": 60
    },
    {
      "id": "backend-api",
      "description": "Express server, routes, and database",
      "owned_paths": ["server/**"],
      "dependencies": [],
      "feature_count": 50
    },
    {
      "id": "shared-types",
      "description": "TypeScript types and utilities",
      "owned_paths": ["src/types/**", "src/utils/**"],
      "dependencies": [],
      "feature_count": 20
    }
  ],
  "shared_files": ["package.json", "README.md"],
  "interfaces": [
    {
      "name": "API Contract",
      "provider": "backend-api",
      "consumer": "frontend-core",
      "type": "REST"
    }
  ]
}
```

---

## Security Model

Defense-in-depth approach (see `security.py` and `client.py`):

1. **OS-level Sandbox:** Bash commands run in an isolated environment
2. **Filesystem Restrictions:** File operations restricted to the project directory only
3. **Bash Allowlist:** Only specific commands are permitted:
   - File inspection: `ls`, `cat`, `head`, `tail`, `wc`, `grep`
   - Node.js: `npm`, `node`
   - Version control: `git`
   - Process management: `ps`, `lsof`, `sleep`, `pkill` (dev processes only)

Commands not in the allowlist are blocked by the security hook.

## Project Structure

```
autonomous-coding/
├── autonomous_agent_demo.py  # Single-agent entry point
├── multi_agent_demo.py       # Multi-agent entry point (NEW)
├── architect.py              # Architect agent logic (NEW)
├── agent.py                  # Agent session logic
├── client.py                 # Claude SDK client configuration
├── security.py               # Bash command allowlist and validation
├── coordination.py           # Multi-agent coordination (NEW)
├── progress.py               # Progress tracking utilities
├── prompts.py                # Prompt loading utilities
├── prompts/
│   ├── app_spec.txt          # Application specification
│   ├── architect_prompt.md   # Architect instructions (NEW)
│   ├── initializer_prompt.md # First session prompt
│   └── coding_prompt.md      # Continuation session prompt
└── requirements.txt          # Python dependencies
```

## Generated Project Structure

### Single-Agent Mode
```
my_project/
├── feature_list.json         # All test cases
├── app_spec.txt              # Copied specification
├── init.sh                   # Environment setup script
├── claude-progress.txt       # Session progress notes
└── [application files]       # Generated code
```

### Multi-Agent Mode
```
my_project/
├── workstream_plan.json      # Architect's division of work
├── shared_progress.json      # All agents' real-time status
├── feature_list_*.json       # Per-workstream feature lists
├── handoff_notes/            # Per-agent progress notes
│   ├── architect.md
│   ├── initializer_frontend-core.md
│   ├── coding_frontend-core.md
│   └── ...
├── interfaces/               # API contracts
└── [application files]       # Generated code (organized by workstream)
```

## Customization

### Changing the Application

Edit `prompts/app_spec.txt` to specify a different application to build.

### Adjusting Workstream Count

```bash
# Fewer parallel agents (simpler coordination)
python multi_agent_demo.py --max-workstreams 2

# More parallel agents (faster, more complex)
python multi_agent_demo.py --max-workstreams 6
```

### Adjusting Feature Count

Edit `prompts/initializer_prompt.md` and change the "200 features" requirement for faster demos.

### Modifying Allowed Commands

Edit `security.py` to add or remove commands from `ALLOWED_COMMANDS`.

## Troubleshooting

**"Appears to hang on first run"**
Normal behavior. The initializer is generating detailed test cases. Watch for `[Tool: ...]` output.

**"Command blocked by security hook"**
The agent tried to run a disallowed command. Add it to `ALLOWED_COMMANDS` in `security.py` if needed.

**"Workstream conflict"**
Two agents tried to modify the same file. Review `workstream_plan.json` to ensure proper file ownership boundaries.

**"API key not set"**
Ensure `ANTHROPIC_API_KEY` is exported in your shell environment.

## License

MIT License
