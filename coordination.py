"""
Coordination Module
===================

Shared state management for multi-agent collaboration.
Handles progress tracking, file locking, and inter-agent communication.
"""

import json
import fcntl
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, List, Any


@dataclass
class WorkstreamPlan:
    """Represents the workstream plan created by the architect."""

    project_name: str
    total_features: int
    workstreams: List[Dict[str, Any]]
    shared_files: List[str]
    interfaces: List[Dict[str, Any]]
    build_order: List[str]
    raw_data: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> "WorkstreamPlan":
        """Load workstream plan from JSON file."""
        with open(path, "r") as f:
            data = json.load(f)

        return cls(
            project_name=data.get("project_name", "Unknown"),
            total_features=data.get("total_features", 0),
            workstreams=data.get("workstreams", []),
            shared_files=data.get("shared_files", []),
            interfaces=data.get("interfaces", []),
            build_order=data.get("build_order", []),
            raw_data=data,
        )

    def save(self, path: Path) -> None:
        """Save workstream plan to JSON file."""
        data = {
            "project_name": self.project_name,
            "total_features": self.total_features,
            "workstreams": self.workstreams,
            "shared_files": self.shared_files,
            "interfaces": self.interfaces,
            "build_order": self.build_order,
        }
        with open(path, "w") as f:
            json.dump(data, f, indent=2)

    def get_workstream(self, workstream_id: str) -> Optional[Dict[str, Any]]:
        """Get a specific workstream by ID."""
        for ws in self.workstreams:
            if ws.get("id") == workstream_id:
                return ws
        return None


class FileLock:
    """Simple file-based locking for coordination."""

    def __init__(self, lock_path: Path):
        self.lock_path = lock_path
        self.lock_file = None

    def __enter__(self):
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self.lock_file = open(self.lock_path, "w")
        fcntl.flock(self.lock_file.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.lock_file:
            fcntl.flock(self.lock_file.fileno(), fcntl.LOCK_UN)
            self.lock_file.close()
        return False


class SharedProgress:
    """
    Manages shared progress state across multiple agents.

    Uses file-based locking to ensure safe concurrent access.
    """

    def __init__(self, project_dir: Path):
        self.project_dir = project_dir
        self.progress_file = project_dir / "shared_progress.json"
        self.lock_file = project_dir / ".progress.lock"

        # Initialize progress file if it doesn't exist
        if not self.progress_file.exists():
            self._write_progress({
                "created_at": datetime.now().isoformat(),
                "agents": {},
                "completed_features": 0,
                "total_features": 0,
            })

    def _read_progress(self) -> Dict[str, Any]:
        """Read current progress (with locking)."""
        with FileLock(self.lock_file):
            if self.progress_file.exists():
                with open(self.progress_file, "r") as f:
                    return json.load(f)
            return {"agents": {}, "completed_features": 0, "total_features": 0}

    def _write_progress(self, data: Dict[str, Any]) -> None:
        """Write progress data (with locking)."""
        with FileLock(self.lock_file):
            data["updated_at"] = datetime.now().isoformat()
            with open(self.progress_file, "w") as f:
                json.dump(data, f, indent=2)

    def update_agent_status(
        self,
        agent_id: str,
        status: str,
        message: str = "",
        iteration: int = 0,
        features_completed: int = 0,
    ) -> None:
        """Update status for a specific agent."""
        progress = self._read_progress()

        progress["agents"][agent_id] = {
            "status": status,
            "message": message,
            "iteration": iteration,
            "features_completed": features_completed,
            "updated_at": datetime.now().isoformat(),
        }

        self._write_progress(progress)

    def get_agent_status(self, agent_id: str) -> Optional[Dict[str, Any]]:
        """Get status for a specific agent."""
        progress = self._read_progress()
        return progress.get("agents", {}).get(agent_id)

    def get_all_progress(self) -> Dict[str, Any]:
        """Get all progress data."""
        return self._read_progress()

    def increment_completed_features(self, count: int = 1) -> int:
        """Increment completed feature count and return new total."""
        progress = self._read_progress()
        progress["completed_features"] = progress.get("completed_features", 0) + count
        self._write_progress(progress)
        return progress["completed_features"]

    def set_total_features(self, total: int) -> None:
        """Set total feature count."""
        progress = self._read_progress()
        progress["total_features"] = total
        self._write_progress(progress)

    def get_completion_percentage(self) -> float:
        """Get overall completion percentage."""
        progress = self._read_progress()
        total = progress.get("total_features", 0)
        if total == 0:
            return 0.0
        completed = progress.get("completed_features", 0)
        return (completed / total) * 100


class HandoffNotes:
    """
    Manages handoff notes between agent sessions.

    Each agent writes notes for the next session to pick up.
    """

    def __init__(self, project_dir: Path):
        self.notes_dir = project_dir / "handoff_notes"
        self.notes_dir.mkdir(parents=True, exist_ok=True)

    def write_note(self, agent_id: str, content: str) -> Path:
        """Write a handoff note for an agent."""
        note_path = self.notes_dir / f"{agent_id}.md"
        with open(note_path, "w") as f:
            f.write(f"# Handoff Notes: {agent_id}\n")
            f.write(f"Updated: {datetime.now().isoformat()}\n\n")
            f.write(content)
        return note_path

    def append_note(self, agent_id: str, content: str) -> None:
        """Append to an existing handoff note."""
        note_path = self.notes_dir / f"{agent_id}.md"
        with open(note_path, "a") as f:
            f.write(f"\n\n---\n{datetime.now().isoformat()}\n\n")
            f.write(content)

    def read_note(self, agent_id: str) -> Optional[str]:
        """Read a handoff note."""
        note_path = self.notes_dir / f"{agent_id}.md"
        if note_path.exists():
            with open(note_path, "r") as f:
                return f.read()
        return None

    def read_all_notes(self) -> Dict[str, str]:
        """Read all handoff notes."""
        notes = {}
        for note_file in self.notes_dir.glob("*.md"):
            agent_id = note_file.stem
            with open(note_file, "r") as f:
                notes[agent_id] = f.read()
        return notes

    def list_notes(self) -> List[str]:
        """List all agent IDs with notes."""
        return [f.stem for f in self.notes_dir.glob("*.md")]


class InterfaceRegistry:
    """
    Manages interface contracts between workstreams.

    Tracks what each workstream provides and requires.
    """

    def __init__(self, project_dir: Path):
        self.project_dir = project_dir
        self.interfaces_file = project_dir / "interfaces_registry.json"

        if not self.interfaces_file.exists():
            self._write_interfaces({
                "interfaces": [],
                "providers": {},
                "consumers": {},
            })

    def _read_interfaces(self) -> Dict[str, Any]:
        """Read interfaces registry."""
        if self.interfaces_file.exists():
            with open(self.interfaces_file, "r") as f:
                return json.load(f)
        return {"interfaces": [], "providers": {}, "consumers": {}}

    def _write_interfaces(self, data: Dict[str, Any]) -> None:
        """Write interfaces registry."""
        with open(self.interfaces_file, "w") as f:
            json.dump(data, f, indent=2)

    def register_interface(
        self,
        name: str,
        provider: str,
        interface_type: str,
        definition: Dict[str, Any],
    ) -> None:
        """Register a new interface provided by a workstream."""
        data = self._read_interfaces()

        interface = {
            "name": name,
            "provider": provider,
            "type": interface_type,
            "definition": definition,
            "status": "defined",
            "registered_at": datetime.now().isoformat(),
        }

        # Add to interfaces list
        data["interfaces"].append(interface)

        # Track by provider
        if provider not in data["providers"]:
            data["providers"][provider] = []
        data["providers"][provider].append(name)

        self._write_interfaces(data)

    def mark_interface_ready(self, name: str) -> None:
        """Mark an interface as implemented and ready."""
        data = self._read_interfaces()

        for interface in data["interfaces"]:
            if interface["name"] == name:
                interface["status"] = "ready"
                interface["ready_at"] = datetime.now().isoformat()
                break

        self._write_interfaces(data)

    def is_interface_ready(self, name: str) -> bool:
        """Check if an interface is ready to use."""
        data = self._read_interfaces()

        for interface in data["interfaces"]:
            if interface["name"] == name:
                return interface.get("status") == "ready"
        return False

    def get_interfaces_for_workstream(self, workstream_id: str) -> Dict[str, List]:
        """Get interfaces a workstream provides and consumes."""
        data = self._read_interfaces()

        provides = data.get("providers", {}).get(workstream_id, [])
        consumes = data.get("consumers", {}).get(workstream_id, [])

        return {"provides": provides, "consumes": consumes}


class ConflictDetector:
    """
    Detects potential file conflicts between agents.

    Tracks which files each agent is working on to prevent overwrites.
    """

    def __init__(self, project_dir: Path):
        self.project_dir = project_dir
        self.locks_file = project_dir / ".file_locks.json"

    def _read_locks(self) -> Dict[str, Any]:
        """Read file locks."""
        if self.locks_file.exists():
            with open(self.locks_file, "r") as f:
                return json.load(f)
        return {"locks": {}}

    def _write_locks(self, data: Dict[str, Any]) -> None:
        """Write file locks."""
        with open(self.locks_file, "w") as f:
            json.dump(data, f, indent=2)

    def claim_file(self, file_path: str, agent_id: str) -> bool:
        """
        Try to claim a file for an agent.

        Returns True if claimed, False if already claimed by another agent.
        """
        data = self._read_locks()

        if file_path in data["locks"]:
            existing = data["locks"][file_path]
            if existing["agent_id"] != agent_id:
                return False

        data["locks"][file_path] = {
            "agent_id": agent_id,
            "claimed_at": datetime.now().isoformat(),
        }

        self._write_locks(data)
        return True

    def release_file(self, file_path: str, agent_id: str) -> bool:
        """Release a file claim."""
        data = self._read_locks()

        if file_path in data["locks"]:
            if data["locks"][file_path]["agent_id"] == agent_id:
                del data["locks"][file_path]
                self._write_locks(data)
                return True
        return False

    def get_file_owner(self, file_path: str) -> Optional[str]:
        """Get the agent that owns a file."""
        data = self._read_locks()
        if file_path in data["locks"]:
            return data["locks"][file_path]["agent_id"]
        return None

    def check_conflict(self, file_path: str, agent_id: str) -> Optional[str]:
        """
        Check if modifying a file would cause a conflict.

        Returns the conflicting agent ID, or None if no conflict.
        """
        owner = self.get_file_owner(file_path)
        if owner and owner != agent_id:
            return owner
        return None
