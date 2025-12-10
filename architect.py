"""
Architect Agent
===============

The architect agent analyzes the project specification and divides work
into parallel workstreams that can be handled by multiple coding agents
with minimal file overlap.
"""

import json
from pathlib import Path
from typing import Optional

from claude_code_sdk import ClaudeCodeOptions, ClaudeSDKClient

from coordination import WorkstreamPlan
from prompts import load_prompt


async def run_architect_agent(
    project_dir: Path,
    model: str,
    max_workstreams: int = 4,
) -> Optional[WorkstreamPlan]:
    """
    Run the architect agent to create a workstream plan.

    Args:
        project_dir: Project directory containing app_spec.txt
        model: Claude model to use
        max_workstreams: Maximum number of workstreams to create

    Returns:
        WorkstreamPlan if successful, None otherwise
    """
    import os

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY not set")

    print("Starting Architect Agent...")
    print(f"  Project: {project_dir}")
    print(f"  Max workstreams: {max_workstreams}")
    print()

    # Create security settings for architect (read-only + write workstream_plan.json)
    security_settings = {
        "sandbox": {"enabled": True, "autoAllowBashIfSandboxed": True},
        "permissions": {
            "defaultMode": "acceptEdits",
            "allow": [
                "Read(./**)",
                "Write(./workstream_plan.json)",
                "Write(./handoff_notes/**)",
                "Glob(./**)",
                "Grep(./**)",
                "Bash(*)",
            ],
        },
    }

    settings_file = project_dir / ".claude_settings_architect.json"
    with open(settings_file, "w") as f:
        json.dump(security_settings, f, indent=2)

    # Build the architect prompt
    prompt = get_architect_prompt(max_workstreams)

    # Create client
    client = ClaudeSDKClient(
        options=ClaudeCodeOptions(
            model=model,
            system_prompt="You are a senior software architect designing a system for parallel implementation by multiple coding agents.",
            allowed_tools=["Read", "Write", "Edit", "Glob", "Grep", "Bash"],
            max_turns=100,
            cwd=str(project_dir.resolve()),
            settings=str(settings_file.resolve()),
        )
    )

    try:
        async with client:
            await client.query(prompt)

            response_text = ""
            async for msg in client.receive_response():
                msg_type = type(msg).__name__

                if msg_type == "AssistantMessage" and hasattr(msg, "content"):
                    for block in msg.content:
                        block_type = type(block).__name__

                        if block_type == "TextBlock" and hasattr(block, "text"):
                            response_text += block.text
                            print(block.text, end="", flush=True)
                        elif block_type == "ToolUseBlock" and hasattr(block, "name"):
                            print(f"\n[Architect][Tool: {block.name}]", flush=True)
                            if hasattr(block, "input"):
                                input_str = str(block.input)
                                if len(input_str) > 200:
                                    print(f"   Input: {input_str[:200]}...", flush=True)

                elif msg_type == "UserMessage" and hasattr(msg, "content"):
                    for block in msg.content:
                        if hasattr(block, "is_error") and block.is_error:
                            print(f"   [Error] {getattr(block, 'content', '')[:200]}", flush=True)

        print("\n" + "-" * 70)

        # Check if workstream plan was created
        plan_path = project_dir / "workstream_plan.json"
        if plan_path.exists():
            print("\nArchitect created workstream_plan.json successfully!")
            return WorkstreamPlan.load(plan_path)
        else:
            print("\nWarning: workstream_plan.json not found")
            return None

    except Exception as e:
        print(f"\nArchitect error: {e}")
        return None


def get_architect_prompt(max_workstreams: int) -> str:
    """Generate the architect agent prompt."""
    return f"""## YOUR ROLE - ARCHITECT AGENT

You are the ARCHITECT for a multi-agent development project. Your job is to:
1. Analyze the project specification
2. Design a technical architecture
3. Divide the work into {max_workstreams} or fewer parallel workstreams
4. Ensure minimal file overlap between workstreams

### STEP 1: READ THE SPECIFICATION

Start by reading and understanding the project specification:
```bash
cat app_spec.txt
```

### STEP 2: ANALYZE THE ARCHITECTURE

Consider:
- What are the main components? (frontend, backend, database, etc.)
- What are the natural boundaries between components?
- Which parts can be developed independently?
- Where are the integration points?

### STEP 3: DESIGN WORKSTREAMS

Divide the project into **{max_workstreams} or fewer** workstreams where:

1. **Each workstream owns specific directories/files**
   - No two workstreams should write to the same files
   - Use directory-based ownership (e.g., "frontend owns src/components/**")

2. **Dependencies are clearly defined**
   - If workstream A needs data from B, define the interface
   - Workstreams should be able to mock dependencies initially

3. **Workstreams are roughly balanced**
   - Similar amounts of work in each
   - Consider both complexity and file count

### STEP 4: CREATE workstream_plan.json

Create this file with the following structure:

```json
{{
  "project_name": "Name from spec",
  "total_features": 200,
  "workstreams": [
    {{
      "id": "frontend-ui",
      "description": "React components, pages, and styling",
      "owned_paths": ["src/components/**", "src/pages/**", "src/styles/**"],
      "read_only_paths": ["src/types/**", "src/api/**"],
      "dependencies": ["backend-api"],
      "feature_count": 60,
      "priority": 1,
      "setup_commands": ["npm install", "npm run dev"]
    }},
    {{
      "id": "backend-api",
      "description": "Express server, routes, and database",
      "owned_paths": ["server/**"],
      "read_only_paths": ["src/types/**"],
      "dependencies": [],
      "feature_count": 50,
      "priority": 1,
      "setup_commands": ["npm install", "node server.js"]
    }},
    {{
      "id": "shared-types",
      "description": "TypeScript types and interfaces shared between frontend and backend",
      "owned_paths": ["src/types/**", "src/utils/**"],
      "read_only_paths": [],
      "dependencies": [],
      "feature_count": 20,
      "priority": 0,
      "setup_commands": []
    }}
  ],
  "shared_files": ["package.json", "README.md", ".env"],
  "interfaces": [
    {{
      "name": "API Contract",
      "provider": "backend-api",
      "consumer": "frontend-ui",
      "type": "REST",
      "definition_file": "interfaces/api-contract.json"
    }}
  ],
  "build_order": ["shared-types", "backend-api", "frontend-ui"]
}}
```

### WORKSTREAM DESIGN PRINCIPLES

1. **Minimize Overlap**: Each file should have ONE owner
2. **Define Interfaces Early**: Clear contracts between workstreams
3. **Independent Testing**: Each workstream should be testable alone
4. **Parallel-Friendly**: Workstreams can run simultaneously

### COMMON PATTERNS

**For Web Apps:**
- `frontend-ui`: React components, pages, styles
- `backend-api`: Express routes, controllers, middleware
- `backend-data`: Database models, migrations, queries
- `shared`: Types, utilities, constants

**For Full-Stack:**
- `ui-components`: Reusable UI components
- `features`: Feature-specific pages/logic
- `api-layer`: API routes and handlers
- `data-layer`: Database and caching

### STEP 5: CREATE HANDOFF NOTES

Write `handoff_notes/architect.md` with:
- Architecture decisions made
- Key interfaces between workstreams
- Potential risks or challenges
- Recommended implementation order

### OUTPUT REQUIREMENTS

You MUST create:
1. `workstream_plan.json` - The complete workstream plan
2. `handoff_notes/architect.md` - Architecture notes for other agents

### BEGIN

Start by reading app_spec.txt, then design and create the workstream plan.
"""


def try_load_prompt() -> str:
    """Try to load architect prompt from file, fall back to inline."""
    try:
        return load_prompt("architect_prompt")
    except FileNotFoundError:
        return get_architect_prompt(4)
