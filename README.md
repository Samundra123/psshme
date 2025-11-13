# psshme

A lightweight command-line helper for managing SSH connections. Save host credentials and reconnect quickly without retyping configuration each time.

## Features

- Store host, user, port, password, and/or private key details securely on your machine.
- List, show, rename, and remove saved sessions.
- Connect interactively or execute a single remote command.
- Configuration stored in `~/.config/psshme/sessions.json` by default (override with the `PSSHME_CONFIG` environment variable).

## Installation

1. Create and activate a virtual environment (recommended):

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   ```

2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

## Usage

Run the CLI directly:

```bash
python -m psshme --help
```

### Save a new session

```bash
python -m psshme add my-server --host example.com --user alice --ask-password
```

Add `--key ~/.ssh/id_rsa` to use a private key instead of a password. Use `--overwrite` to update an existing entry.

### List saved sessions

```bash
python -m psshme list
```

### Display session details

```bash
python -m psshme show my-server
```

### Connect to a saved session

```bash
python -m psshme connect my-server
```

Provide an optional command to run instead of opening an interactive shell:

```bash
python -m psshme connect my-server -- uptime
```

### Remove a session

```bash
python -m psshme remove my-server
```

### Rename a session

```bash
python -m psshme rename my-server my-renamed-server
```

## Security note

Passwords and passphrases are stored in plain text inside the configuration file. For improved security, prefer SSH keys protected by passphrases and restrict access to the configuration directory.
