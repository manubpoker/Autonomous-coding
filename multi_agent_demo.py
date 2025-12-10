#!/usr/bin/env python3
"""
Multi-Agent Autonomous Coding Demo
===================================

An orchestrator that manages multiple collaborative coding agents:
1. Architect Agent - Divides work into parallel workstreams
2. Initializer Agents (N) - Create specs for each workstream
3. Coding Agents (N) - Implement features in parallel on shared codebase

Example Usage:
    python multi_agent_demo.py --project-dir ./my_project
    python multi_agent_demo.py --project-dir ./my_project --max-workstreams 3
"""

import argparse
import asyncio
import json
import os
from pathlib import Path
from typing import Optional

from architect import run_architect_agent
from agent import run_coding_agent_session
from coordination import SharedProgress, WorkstreamPlan
from client import create_client
from prompts import get_initializer_prompt, get_coding_prompt, copy_spec_to_project


# Configuration
DEFAULT_MODEL = "claude-sonnet-4-5-20250929"
AUTO_CONTINUE_DELAY_SECONDS = 3


def parse_args() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Multi-Agent Autonomous Coding Demo",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Start fresh project with automatic workstream detection
  python multi_agent_demo.py --project-dir ./my_project

  # Limit to specific number of parallel agents
  python multi_agent_demo.py --project-dir ./my_project --max-workstreams 3

  # Limit iterations per agent for testing
  python multi_agent_demo.py --project-dir ./my_project --max-iterations 5

Environment Variables:
  ANTHROPIC_API_KEY    Your Anthropic API key (required)
        """,
    )

    parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path("./multi_agent_project"),
        help="Directory for the project (default: generations/multi_agent_project)",
    )

    parser.add_argument(
        "--max-workstreams",
        type=int,
        default=4,
        help="Maximum number of parallel workstreams/agents (default: 4)",
    )

    parser.add_argument(
        "--max-iterations",
        type=int,
        default=None,
        help="Maximum iterations per coding agent (default: unlimited)",
    )

    parser.add_argument(
        "--model",
        type=str,
        default=DEFAULT_MODEL,
        help=f"Claude model to use (default: {DEFAULT_MODEL})",
    )

    parser.add_argument(
        "--architect-only",
        action="store_true",
        help="Only run the architect agent (for testing)",
    )

    parser.add_argument(
        "--skip-architect",
        action="store_true",
        help="Skip architect and use existing workstream_plan.json",
    )

    return parser.parse_args()


async def run_initializer_for_workstream(
    project_dir: Path,
    workstream: dict,
    model: str,
    shared_progress: SharedProgress,
) -> bool:
    """
    Run initializer agent for a specific workstream.

    Args:
        project_dir: Project directory
        workstream: Workstream definition from architect
        model: Claude model to use
        shared_progress: Shared progress tracker

    Returns:
        True if successful, False otherwise
    """
    workstream_id = workstream["id"]
    print(f"\n[Initializer {workstream_id}] Starting...")

    # Create workstream-specific feature list path
    feature_list_path = project_dir / f"feature_list_{workstream_id}.json"

    # Update shared progress
    shared_progress.update_agent_status(
        agent_id=f"initializer_{workstream_id}",
        status="running",
        message="Creating feature list for workstream"
    )

    try:
        # Create client for this workstream
        client = create_client(project_dir, model)

        # Build workstream-specific prompt
        prompt = get_initializer_prompt_for_workstream(workstream)

        async with client:
            await client.query(prompt)

            response_text = ""
            async for msg in client.receive_response():
                msg_type = type(msg).__name__
                if msg_type == "AssistantMessage" and hasattr(msg, "content"):
                    for block in msg.content:
                        if hasattr(block, "text"):
                            response_text += block.text
                            print(block.text, end="", flush=True)
                        elif hasattr(block, "name"):
                            print(f"\n[{workstream_id}][Tool: {block.name}]", flush=True)

        # Check if feature list was created
        if feature_list_path.exists():
            shared_progress.update_agent_status(
                agent_id=f"initializer_{workstream_id}",
                status="completed",
                message=f"Created {feature_list_path.name}"
            )
            return True
        else:
            shared_progress.update_agent_status(
                agent_id=f"initializer_{workstream_id}",
                status="failed",
                message="Feature list not created"
            )
            return False

    except Exception as e:
        shared_progress.update_agent_status(
            agent_id=f"initializer_{workstream_id}",
            status="error",
            message=str(e)
        )
        print(f"\n[Initializer {workstream_id}] Error: {e}")
        return False


def get_initializer_prompt_for_workstream(workstream: dict) -> str:
    """Generate initializer prompt customized for a workstream."""
    return f"""## YOUR ROLE - INITIALIZER AGENT FOR WORKSTREAM: {workstream["id"]}

You are initializing ONE PART of a larger project being built by multiple agents in parallel.

### YOUR WORKSTREAM
- **ID**: {workstream["id"]}
- **Description**: {workstream["description"]}
- **Owned Paths**: {json.dumps(workstream["owned_paths"])}
- **Read-Only Paths**: {json.dumps(workstream.get("read_only_paths", []))}
- **Dependencies**: {json.dumps(workstream.get("dependencies", []))}

### CRITICAL: FILE OWNERSHIP

You ONLY create/modify files in your owned paths: {workstream["owned_paths"]}
Other agents own other directories. Do NOT touch files outside your ownership.

### FIRST: Read the Project Specification

Read `app_spec.txt` to understand the full project, but focus on YOUR workstream.

### CREATE YOUR FEATURE LIST

Create `feature_list_{workstream["id"]}.json` with features ONLY for your workstream.
Target approximately {workstream.get("feature_count", 50)} features.

**Format:**
```json
[
  {{
    "category": "functional",
    "description": "Brief description",
    "steps": ["Step 1", "Step 2", "Step 3"],
    "passes": false,
    "workstream": "{workstream["id"]}"
  }}
]
```

### DEFINE INTERFACES

If your workstream needs to communicate with others, document the interfaces in:
`interfaces_{workstream["id"]}.json`

Example:
```json
{{
  "provides": [
    {{"endpoint": "/api/users", "method": "GET", "returns": "User[]"}}
  ],
  "requires": [
    {{"from": "backend-api", "endpoint": "/api/auth", "method": "POST"}}
  ]
}}
```

### SETUP YOUR WORKSTREAM

1. Create the directory structure for your owned paths
2. Create placeholder files where needed
3. Document any setup requirements

### UPDATE SHARED PROGRESS

Write your progress to `handoff_notes/initializer_{workstream["id"]}.md` so other agents know your status.

### GIT WORKFLOW

Work on branch: `workstream/{workstream["id"]}`
Commit your changes with prefix: `[{workstream["id"]}] `
"""


async def run_coding_agent_for_workstream(
    project_dir: Path,
    workstream: dict,
    model: str,
    shared_progress: SharedProgress,
    max_iterations: Optional[int] = None,
) -> None:
    """
    Run coding agent loop for a specific workstream.

    Args:
        project_dir: Project directory
        workstream: Workstream definition
        model: Claude model to use
        shared_progress: Shared progress tracker
        max_iterations: Maximum iterations (None for unlimited)
    """
    workstream_id = workstream["id"]
    iteration = 0

    print(f"\n[Coding Agent {workstream_id}] Starting coding loop...")

    while True:
        iteration += 1

        if max_iterations and iteration > max_iterations:
            print(f"\n[{workstream_id}] Reached max iterations ({max_iterations})")
            break

        # Update shared progress
        shared_progress.update_agent_status(
            agent_id=f"coding_{workstream_id}",
            status="running",
            message=f"Iteration {iteration}",
            iteration=iteration
        )

        try:
            # Create fresh client for each session
            client = create_client(project_dir, model)

            # Build workstream-specific coding prompt
            prompt = get_coding_prompt_for_workstream(workstream, shared_progress)

            async with client:
                await client.query(prompt)

                async for msg in client.receive_response():
                    msg_type = type(msg).__name__
                    if msg_type == "AssistantMessage" and hasattr(msg, "content"):
                        for block in msg.content:
                            if hasattr(block, "text"):
                                print(block.text, end="", flush=True)
                            elif hasattr(block, "name"):
                                print(f"\n[{workstream_id}][Tool: {block.name}]", flush=True)

            # Brief delay between iterations
            print(f"\n[{workstream_id}] Iteration {iteration} complete. Continuing...")
            await asyncio.sleep(AUTO_CONTINUE_DELAY_SECONDS)

        except Exception as e:
            print(f"\n[{workstream_id}] Error in iteration {iteration}: {e}")
            shared_progress.update_agent_status(
                agent_id=f"coding_{workstream_id}",
                status="error",
                message=str(e)
            )
            await asyncio.sleep(AUTO_CONTINUE_DELAY_SECONDS)


def get_coding_prompt_for_workstream(workstream: dict, shared_progress: SharedProgress) -> str:
    """Generate coding prompt customized for a workstream with shared context."""

    # Get progress from all agents
    all_progress = shared_progress.get_all_progress()
    progress_summary = json.dumps(all_progress, indent=2)

    return f"""## YOUR ROLE - CODING AGENT FOR WORKSTREAM: {workstream["id"]}

You are ONE of multiple agents working on this project IN PARALLEL.

### YOUR WORKSTREAM
- **ID**: {workstream["id"]}
- **Description**: {workstream["description"]}
- **Owned Paths**: {json.dumps(workstream["owned_paths"])}
- **Read-Only Paths**: {json.dumps(workstream.get("read_only_paths", []))}

### CRITICAL: FILE OWNERSHIP RULES

1. **WRITE** only to your owned paths: {workstream["owned_paths"]}
2. **READ** from read-only paths: {workstream.get("read_only_paths", [])}
3. **NEVER** modify files outside your ownership - other agents own them!

### CURRENT TEAM PROGRESS

Other agents are working simultaneously. Here's the current status:
```json
{progress_summary}
```

### STEP 1: ORIENT YOURSELF

```bash
pwd
ls -la
cat feature_list_{workstream["id"]}.json | head -50
cat handoff_notes/*.md  # Read what other agents are doing
git log --oneline -10
```

### STEP 2: CHECK INTERFACES

Read `interfaces_{workstream["id"]}.json` to understand:
- What you provide to other agents
- What you need from other agents

If dependencies aren't ready, work on features that don't need them.

### STEP 3: IMPLEMENT ONE FEATURE

Pick ONE feature from `feature_list_{workstream["id"]}.json` that:
1. Has "passes": false
2. Dependencies are available (check other agents' progress)
3. Only requires files in YOUR owned paths

### STEP 4: TEST YOUR WORK

Test thoroughly within your workstream. If you need other workstreams:
- Check if their interfaces are ready
- If not ready, mock them temporarily
- Document what you're waiting for

### STEP 5: UPDATE PROGRESS

1. Update `feature_list_{workstream["id"]}.json` - mark feature as passing
2. Write to `handoff_notes/coding_{workstream["id"]}.md`:
   - What you implemented
   - What interfaces you now provide
   - What you're blocked on (if anything)

### STEP 6: COMMIT

```bash
git add .
git commit -m "[{workstream["id"]}] Implement [feature name]"
```

### COLLABORATION NOTES

- Read `handoff_notes/*.md` to see what others are doing
- If you provide an interface another agent needs, implement it early
- If blocked on another agent, work on independent features first
- Keep your commits small and frequent

Begin by running Step 1 (Orient Yourself).
"""


async def run_parallel_initializers(
    project_dir: Path,
    workstreams: list,
    model: str,
    shared_progress: SharedProgress,
) -> bool:
    """Run all initializer agents in parallel."""
    print(f"\n{'='*70}")
    print(f"  STARTING {len(workstreams)} INITIALIZER AGENTS IN PARALLEL")
    print(f"{'='*70}\n")

    tasks = [
        run_initializer_for_workstream(project_dir, ws, model, shared_progress)
        for ws in workstreams
    ]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    # Check results
    success_count = sum(1 for r in results if r is True)
    print(f"\n{'='*70}")
    print(f"  INITIALIZERS COMPLETE: {success_count}/{len(workstreams)} successful")
    print(f"{'='*70}\n")

    return success_count == len(workstreams)


async def run_parallel_coding_agents(
    project_dir: Path,
    workstreams: list,
    model: str,
    shared_progress: SharedProgress,
    max_iterations: Optional[int] = None,
) -> None:
    """Run all coding agents in parallel."""
    print(f"\n{'='*70}")
    print(f"  STARTING {len(workstreams)} CODING AGENTS IN PARALLEL")
    print(f"{'='*70}\n")

    tasks = [
        run_coding_agent_for_workstream(
            project_dir, ws, model, shared_progress, max_iterations
        )
        for ws in workstreams
    ]

    await asyncio.gather(*tasks, return_exceptions=True)


async def main_orchestrator(args: argparse.Namespace) -> None:
    """Main orchestrator that coordinates all agents."""

    print("\n" + "=" * 70)
    print("  MULTI-AGENT AUTONOMOUS CODING DEMO")
    print("=" * 70)
    print(f"\nProject directory: {args.project_dir}")
    print(f"Model: {args.model}")
    print(f"Max workstreams: {args.max_workstreams}")
    if args.max_iterations:
        print(f"Max iterations per agent: {args.max_iterations}")
    print()

    # Ensure project directory exists
    project_dir = args.project_dir
    if not str(project_dir).startswith("generations/"):
        if not project_dir.is_absolute():
            project_dir = Path("generations") / project_dir

    project_dir.mkdir(parents=True, exist_ok=True)

    # Create handoff_notes directory
    (project_dir / "handoff_notes").mkdir(exist_ok=True)

    # Initialize shared progress tracker
    shared_progress = SharedProgress(project_dir)

    # Copy app spec to project directory
    copy_spec_to_project(project_dir)

    # Check for existing workstream plan
    workstream_plan_path = project_dir / "workstream_plan.json"

    if args.skip_architect and workstream_plan_path.exists():
        print("Using existing workstream_plan.json...")
        workstream_plan = WorkstreamPlan.load(workstream_plan_path)
    else:
        # PHASE 1: Run Architect Agent
        print("\n" + "=" * 70)
        print("  PHASE 1: ARCHITECT AGENT")
        print("=" * 70)
        print("\nThe architect will analyze the spec and divide work into workstreams.\n")

        workstream_plan = await run_architect_agent(
            project_dir=project_dir,
            model=args.model,
            max_workstreams=args.max_workstreams,
        )

        if not workstream_plan:
            print("\nError: Architect failed to create workstream plan")
            return

        if args.architect_only:
            print("\n--architect-only flag set. Stopping after architect phase.")
            return

    workstreams = workstream_plan.workstreams[:args.max_workstreams]
    print(f"\nWorkstreams to process: {[ws['id'] for ws in workstreams]}")

    # PHASE 2: Run Initializer Agents in Parallel
    print("\n" + "=" * 70)
    print("  PHASE 2: INITIALIZER AGENTS (PARALLEL)")
    print("=" * 70)

    init_success = await run_parallel_initializers(
        project_dir, workstreams, args.model, shared_progress
    )

    if not init_success:
        print("\nWarning: Some initializers failed. Continuing with available workstreams.")

    # PHASE 3: Run Coding Agents in Parallel
    print("\n" + "=" * 70)
    print("  PHASE 3: CODING AGENTS (PARALLEL)")
    print("=" * 70)

    await run_parallel_coding_agents(
        project_dir, workstreams, args.model, shared_progress, args.max_iterations
    )

    # Final summary
    print("\n" + "=" * 70)
    print("  MULTI-AGENT SESSION COMPLETE")
    print("=" * 70)
    print(f"\nProject directory: {project_dir.resolve()}")
    print("\nFinal progress:")
    print(json.dumps(shared_progress.get_all_progress(), indent=2))


def main() -> None:
    """Main entry point."""
    args = parse_args()

    # Check for API key
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Error: ANTHROPIC_API_KEY environment variable not set")
        print("\nGet your API key from: https://console.anthropic.com/")
        return

    try:
        asyncio.run(main_orchestrator(args))
    except KeyboardInterrupt:
        print("\n\nInterrupted by user")
        print("To resume, run the same command again with --skip-architect")
    except Exception as e:
        print(f"\nFatal error: {e}")
        raise


if __name__ == "__main__":
    main()
