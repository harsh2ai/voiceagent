"""
Reads and updates AGENT_TASKS.md checkbox state in real-time.
Used by MasterAgent to reflect live subagent progress.
"""

from __future__ import annotations

import re
from datetime import datetime
from enum import Enum
from pathlib import Path


class TaskStatus(str, Enum):
    PENDING = "[ ]"
    IN_PROGRESS = "[~]"
    COMPLETE = "[x]"
    FAILED = "[!]"


# Maps agent name used in code → section header in AGENT_TASKS.md
_AGENT_SECTION = {
    "master": "MasterAgent",
    "calendar": "CalendarAgent",
    "voice": "VoiceAgent",
    "scheduler": "SchedulerAgent",
    "pipeline": "Pipeline",
}


class ProgressTracker:
    def __init__(self, md_path: str = "AGENT_TASKS.md"):
        self.path = Path(md_path)
        if not self.path.exists():
            raise FileNotFoundError(f"Task tracker not found: {self.path}")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self, agent: str, task: str) -> None:
        self._set(agent, task, TaskStatus.IN_PROGRESS)

    def complete(self, agent: str, task: str) -> None:
        self._set(agent, task, TaskStatus.COMPLETE)

    def fail(self, agent: str, task: str) -> None:
        self._set(agent, task, TaskStatus.FAILED)

    def reset(self, agent: str, task: str) -> None:
        self._set(agent, task, TaskStatus.PENDING)

    def reset_all(self) -> None:
        """Reset every task to pending (call at session start)."""
        content = self.path.read_text()
        for status in (TaskStatus.IN_PROGRESS, TaskStatus.COMPLETE, TaskStatus.FAILED):
            content = content.replace(f"| {status} |", f"| {TaskStatus.PENDING} |")
        self.path.write_text(content)

    def log_turn(self, turn_index: int, user_text: str, agent_text: str) -> None:
        """Append a one-line session log entry to the bottom of the MD file."""
        ts = datetime.now().strftime("%H:%M:%S")
        entry = (
            f"| {ts} | Turn {turn_index} "
            f"| {user_text[:60].replace('|', '/')} "
            f"| {agent_text[:60].replace('|', '/')} |\n"
        )
        content = self.path.read_text()
        # Ensure table header exists
        if "| Time | Turn" not in content:
            content += "\n| Time | Turn | User | Agent |\n|------|------|------|-------|\n"
        self.path.write_text(content + entry)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _set(self, agent: str, task: str, status: TaskStatus) -> None:
        section = _AGENT_SECTION.get(agent)
        if not section:
            return

        content = self.path.read_text()
        lines = content.splitlines(keepends=True)

        in_section = False
        for i, line in enumerate(lines):
            # Detect entry into the right section
            if f"## {section}" in line:
                in_section = True
                continue
            # Exit section when next ## heading appears
            if in_section and line.startswith("## "):
                in_section = False
                continue

            if in_section and f"`{task}`" in line:
                # Replace whatever status marker is there with the new one
                lines[i] = re.sub(
                    r"\| \[.\] \|",
                    f"| {status} |",
                    line,
                )
                break

        self.path.write_text("".join(lines))
