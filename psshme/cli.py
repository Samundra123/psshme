"""Command line interface for psshme."""

from __future__ import annotations

import argparse
import getpass
import os
import shlex
import sys
import termios
import tty
from select import select
from typing import Dict, Iterable, Optional

import paramiko

from .session_store import Session, SessionStore, format_sessions_table


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage and connect to saved SSH sessions.")
    parser.add_argument(
        "--config",
        dest="config",
        default=None,
        help="Path to a custom session store file (defaults to ~/.config/psshme/sessions.json)",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    add_parser = subparsers.add_parser("add", help="Create a new saved session")
    add_parser.add_argument("name", help="Unique name for the session")
    add_parser.add_argument("--host", required=True, help="Hostname or IP address")
    add_parser.add_argument("--user", required=True, help="SSH username")
    add_parser.add_argument("--port", type=int, default=22, help="SSH port (default: 22)")
    add_parser.add_argument("--password", help="Password for password-based authentication")
    add_parser.add_argument("--ask-password", action="store_true", help="Prompt for the password interactively")
    add_parser.add_argument("--key", dest="key_path", help="Path to a private key file")
    add_parser.add_argument("--passphrase", help="Passphrase for the private key, if required")
    add_parser.add_argument("--description", help="Optional description for this session")
    add_parser.add_argument("--overwrite", action="store_true", help="Overwrite if the session already exists")

    subparsers.add_parser("list", help="Show all saved sessions")

    show_parser = subparsers.add_parser("show", help="Display a session's stored details")
    show_parser.add_argument("name", help="Name of the session to display")

    remove_parser = subparsers.add_parser("remove", help="Delete a saved session")
    remove_parser.add_argument("name", help="Name of the session to remove")
    remove_parser.add_argument("--force", action="store_true", help="Do not ask for confirmation")

    rename_parser = subparsers.add_parser("rename", help="Rename an existing session")
    rename_parser.add_argument("old_name", help="Current session name")
    rename_parser.add_argument("new_name", help="New session name")
    rename_parser.add_argument("--overwrite", action="store_true", help="Overwrite existing target session")

    connect_parser = subparsers.add_parser("connect", help="Connect to a saved session")
    connect_parser.add_argument("name", help="Name of the session to connect to")
    connect_parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="Optional command to run instead of opening an interactive shell",
    )

    return parser


def _resolve_store(args: argparse.Namespace) -> SessionStore:
    if args.config:
        os.environ["PSSHME_CONFIG"] = args.config
    return SessionStore()


def _prompt_password(prompt: str = "Password: ") -> str:
    return getpass.getpass(prompt)


def cmd_add(store: SessionStore, args: argparse.Namespace) -> None:
    password = args.password
    if args.ask_password:
        password = _prompt_password()

    session = Session(
        name=args.name,
        hostname=args.host,
        username=args.user,
        port=args.port,
        password=password,
        key_path=args.key_path,
        passphrase=args.passphrase,
        description=args.description,
    )

    try:
        store.save(session, overwrite=args.overwrite)
    except ValueError as exc:  # session exists
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    else:
        print(f"Saved session '{session.name}' -> {session.username}@{session.hostname}:{session.port}")


def cmd_list(store: SessionStore, _: argparse.Namespace) -> None:
    print(format_sessions_table(store.list_sessions()))


def _format_session_details(session: Session) -> Dict[str, Optional[str]]:
    return {
        "Name": session.name,
        "Host": session.hostname,
        "User": session.username,
        "Port": str(session.port),
        "Key": session.key_path or "-",
        "Password": "<stored>" if session.password else "-",
        "Passphrase": "<stored>" if session.passphrase else "-",
        "Description": session.description or "",
    }


def cmd_show(store: SessionStore, args: argparse.Namespace) -> None:
    session = store.get(args.name)
    if not session:
        print(f"Session '{args.name}' not found", file=sys.stderr)
        sys.exit(1)

    details = _format_session_details(session)
    width = max(len(key) for key in details)
    for key, value in details.items():
        print(f"{key.ljust(width)} : {value}")


def cmd_remove(store: SessionStore, args: argparse.Namespace) -> None:
    if not args.force:
        confirm = input(f"Delete session '{args.name}'? [y/N] ")
        if confirm.lower() != "y":
            print("Aborted")
            return
    try:
        store.delete(args.name)
    except KeyError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    else:
        print(f"Deleted session '{args.name}'")


def cmd_rename(store: SessionStore, args: argparse.Namespace) -> None:
    try:
        session = store.rename(args.old_name, args.new_name, overwrite=args.overwrite)
    except (KeyError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    else:
        print(f"Renamed session '{args.old_name}' -> '{session.name}'")


def _connect_interactive(client: paramiko.SSHClient) -> int:
    channel = client.invoke_shell()
    old_settings = None
    if sys.stdin.isatty():
        old_settings = termios.tcgetattr(sys.stdin)
        tty.setraw(sys.stdin.fileno())
    channel.settimeout(0.0)
    try:
        while True:
            read_ready, _, _ = select([channel, sys.stdin], [], [])
            if channel in read_ready:
                try:
                    data = channel.recv(1024)
                except Exception:
                    break
                if not data:
                    break
                sys.stdout.write(data.decode(errors="ignore"))
                sys.stdout.flush()
            if sys.stdin in read_ready:
                user_input = os.read(sys.stdin.fileno(), 1024)
                if not user_input:
                    channel.shutdown_write()
                    break
                channel.send(user_input.decode(errors="ignore"))
    finally:
        if old_settings is not None:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old_settings)
    exit_status = 0
    try:
        if channel.exit_status_ready():
            exit_status = channel.recv_exit_status()
    except paramiko.SSHException:
        pass
    finally:
        channel.close()
    return exit_status


def _connect_command(client: paramiko.SSHClient, command: Iterable[str]) -> int:
    command_str = " ".join(shlex.quote(part) for part in command)
    _stdin, stdout, stderr = client.exec_command(command_str)
    for line in stdout:
        sys.stdout.write(line)
    for line in stderr:
        sys.stderr.write(line)
    return stdout.channel.recv_exit_status()


def cmd_connect(store: SessionStore, args: argparse.Namespace) -> None:
    session = store.get(args.name)
    if not session:
        print(f"Session '{args.name}' not found", file=sys.stderr)
        sys.exit(1)

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    try:
        client.connect(
            session.hostname,
            port=session.port,
            username=session.username,
            password=session.password,
            key_filename=session.key_path,
            passphrase=session.passphrase,
            look_for_keys=False,
            allow_agent=False,
        )
    except Exception as exc:  # pragma: no cover - connection errors vary
        print(f"Failed to connect: {exc}", file=sys.stderr)
        sys.exit(1)

    try:
        command = args.command
        if command and command[0] == "--":
            command = command[1:]
        if command:
            exit_status = _connect_command(client, command)
        else:
            exit_status = _connect_interactive(client)
    finally:
        client.close()

    sys.exit(exit_status)


COMMAND_HANDLERS = {
    "add": cmd_add,
    "list": cmd_list,
    "show": cmd_show,
    "remove": cmd_remove,
    "rename": cmd_rename,
    "connect": cmd_connect,
}


def main(argv: Optional[Iterable[str]] = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    store = _resolve_store(args)
    handler = COMMAND_HANDLERS.get(args.command)
    if handler is None:
        parser.error(f"Unknown command: {args.command}")
    handler(store, args)


if __name__ == "__main__":
    main()
