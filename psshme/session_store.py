"""Utilities for managing saved SSH sessions."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional


DEFAULT_FILENAME = "sessions.json"
CONFIG_ENV_VAR = "PSSHME_CONFIG"


def _default_config_dir() -> Path:
    """Return the default directory used for storing session information."""
    config_home = os.environ.get("XDG_CONFIG_HOME")
    if config_home:
        return Path(config_home) / "psshme"
    return Path.home() / ".config" / "psshme"


@dataclass
class Session:
    """Represents a saved SSH session."""

    name: str
    hostname: str
    username: str
    port: int = 22
    password: Optional[str] = None
    key_path: Optional[str] = None
    passphrase: Optional[str] = None
    description: Optional[str] = None

    def to_dict(self) -> Dict[str, Optional[str]]:
        """Convert the session to a JSON-serialisable dictionary."""
        return {
            "hostname": self.hostname,
            "username": self.username,
            "port": self.port,
            "password": self.password,
            "key_path": self.key_path,
            "passphrase": self.passphrase,
            "description": self.description,
        }

    @classmethod
    def from_dict(cls, name: str, data: Dict[str, object]) -> "Session":
        """Create a :class:`Session` from a dictionary."""
        return cls(
            name=name,
            hostname=str(data["hostname"]),
            username=str(data["username"]),
            port=int(data.get("port", 22)),
            password=data.get("password"),
            key_path=data.get("key_path"),
            passphrase=data.get("passphrase"),
            description=data.get("description"),
        )


def _default_store_path() -> Path:
    """Return the path to the session store file."""

    override = os.environ.get(CONFIG_ENV_VAR)
    if override:
        return Path(override)
    return _default_config_dir() / DEFAULT_FILENAME


@dataclass
class SessionStore:
    """Manage loading and saving :class:`Session` objects."""

    path: Path = field(default_factory=_default_store_path)

    def __post_init__(self) -> None:
        if self.path.is_dir():
            raise ValueError(f"Session store path {self.path!s} must be a file, not a directory")
        if not self.path.parent.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def _load_raw(self) -> Dict[str, Dict[str, object]]:
        if not self.path.exists():
            return {}
        with self.path.open("r", encoding="utf-8") as fh:
            return json.load(fh)

    def _save_raw(self, data: Dict[str, Dict[str, object]]) -> None:
        with self.path.open("w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)

    def list_sessions(self) -> List[Session]:
        """Return all stored sessions sorted by name."""
        data = self._load_raw()
        sessions: List[Session] = []
        for name, session_data in data.items():
            sessions.append(Session.from_dict(name, session_data))
        return sorted(sessions, key=lambda session: session.name.lower())

    def get(self, name: str) -> Optional[Session]:
        """Retrieve a session by name."""
        data = self._load_raw()
        if name not in data:
            return None
        return Session.from_dict(name, data[name])

    def save(self, session: Session, overwrite: bool = False) -> None:
        """Persist a session.

        Args:
            session: The session to store.
            overwrite: When ``False`` and a session with the same name exists, a
                :class:`ValueError` will be raised.
        """
        data = self._load_raw()
        if not overwrite and session.name in data:
            raise ValueError(f"Session '{session.name}' already exists")
        data[session.name] = session.to_dict()
        self._save_raw(data)

    def delete(self, name: str) -> None:
        """Remove a session."""
        data = self._load_raw()
        if name not in data:
            raise KeyError(f"Session '{name}' does not exist")
        del data[name]
        self._save_raw(data)

    def rename(self, old_name: str, new_name: str, overwrite: bool = False) -> Session:
        """Rename an existing session."""
        data = self._load_raw()
        if old_name not in data:
            raise KeyError(f"Session '{old_name}' does not exist")
        if not overwrite and new_name in data:
            raise ValueError(f"Session '{new_name}' already exists")
        data[new_name] = data.pop(old_name)
        self._save_raw(data)
        return Session.from_dict(new_name, data[new_name])


def format_sessions_table(sessions: Iterable[Session]) -> str:
    """Return a string representation of stored sessions."""
    sessions = list(sessions)
    if not sessions:
        return "No saved sessions. Use 'psshme add' to create one."

    headers = ["Name", "Host", "User", "Port", "Key", "Description"]
    rows = []
    for session in sessions:
        rows.append(
            [
                session.name,
                session.hostname,
                session.username,
                str(session.port),
                session.key_path or "-",
                session.description or "",
            ]
        )

    col_widths = [len(header) for header in headers]
    for row in rows:
        for idx, value in enumerate(row):
            col_widths[idx] = max(col_widths[idx], len(value))

    def _format_row(row: List[str]) -> str:
        return "  ".join(value.ljust(col_widths[idx]) for idx, value in enumerate(row))

    output_lines = [
        _format_row(headers),
        "  ".join("-" * width for width in col_widths),
    ]
    output_lines.extend(_format_row(row) for row in rows)
    return "\n".join(output_lines)
