# Beadsmith `bd` connector

This client needs Linux, a trusted Python 3.12+ installation with
`cryptography` 40 or newer (Ed25519), `/bin/sh`, `/usr/bin/head`, stock
`bd` **1.4.0** and a Beadsmith agent gateway. The gateway is not the web
dashboard or the private SQL server. Its DNS name must match a certificate
trusted by both Python and Go on the client. Install any private CA through
the system trust store, not through environment overrides.

## Install once per user

Start in this directory in a **trusted** copy. Verify the stock release
independently, keep its binary outside repositories, and use its absolute
path below. Install the connector into a new private directory outside all
checkouts. The example uses a virtual environment and pins the interpreter
in the installed shebang; choose an installation path without spaces.

```sh
umask 077
python3 -m venv "$HOME/.beadsmith-client"
bin="$HOME/.beadsmith-client/bin"
"$bin/python" -m pip install 'cryptography>=40'
"$bin/python" -IB test_client.py
{ printf '#!%s/python -I\n' "$bin"; tail -n +2 beadsmith; } > "$bin/beadsmith"
chmod 700 "$bin/beadsmith"
ln -s beadsmith "$bin/bd"
export PATH="$bin:$PATH"
```

Keep that PATH order in the user's shell or trusted orb image. Run **one**
of the following setups using the gateway operator's hostname and port.
`setup` records the resolved stock path and SHA-256 after checking its
version. A binary change requires verification and setup again. The client
uses the OS account's home directory, not `$HOME`, for `.beadsmith/` (0700)
and its config and device key (0600). The same OS user can use that key:
do not share an account with untrusted workloads.

**Local device:**

```sh
beadsmith setup --host gateway.example.org --port 3306 --bd /opt/beads/bd
beadsmith pair
```

Confirm the displayed code **and fingerprint** with the operator over a
trusted channel. The command polls for approval for five minutes; repeat it
if needed. Each poll and subsequent request signs its operation, project
reference, display label, current Unix time, fresh nonce and gateway hostname.
Keep the clock synchronized. Never copy the private key between devices.

**Amp orb:** use an operator-approved audience and an absolute, trusted Amp
CLI path. No pairing, setup token, stored JWT or SQL password is needed.

```sh
beadsmith setup --host gateway.example.org --port 3306 --bd /opt/beads/bd \
  --amp "$HOME/.amp/bin/amp" --audience beadsmith
```

The CLI runs `amp orb id-token --audience … --subject-scope project` for
each control request. The signed Amp project identifies the project, not
the directory, Git origin, branch or `.beadsmith-ref`.

## Use

Run `bd init` in a new project. The gateway provisions the database; the
connector writes only checked attachment metadata in `.beads/`. Keep this
directory out of version control (it identifies the gateway and database).
On local devices, **commit `.beadsmith-ref`**. This nonsecret random reference
is written before provisioning, so retrying an interrupted request uses the
same reference. Restore a lost reference rather than creating another. A
reference alone never grants access. The checkout directory name is sent as
an untrusted display label.

To request access from a paired terminal to an **existing Amp project**,
start with a clean checkout. Obtain the verified Beads `project_id` from
the authorized Amp checkout's `.beads/metadata.json`. Put `project:` followed
by that UUID without hyphens (32 lowercase hex digits) in `.beadsmith-ref`
before the first `bd init`. Never replace an existing reference. This form
cannot create a project. The operator must approve this device and reference
before you retry `bd init`. Without a reference, a local init requests a new
project even if the Git remote matches an Amp project.

In a fresh checkout run `bd ready` directly. This looks up an existing
binding and requests a short-lived ticket; it never creates a new database.
For devices, the checkout must contain the reference and the operator must
authorize the device. For Amp, use the same authorized Amp project. If
existing metadata conflicts, stop and check the binding with the operator;
the connector does not migrate stock `.beads` state or overwrite it.

The shim supports plain `init` and common noninteractive issue commands:
`ready`, `create`, `show`, `list`, `search`, `update`, `close`, `reopen`,
`comments`, `comment`, `dep`, `label`, `blocked`, `stats`, `prime`, `where`,
`status`, `children`. Put flags after the command. Use absolute paths for
file inputs: stock bd runs in a disposable private workspace, so project
hooks, local settings, Git config and relative checkout paths are unavailable.
`where` describes that disposable workspace. Use `--actor` for explicit
attribution. The shim passes a ticket through a private FIFO to stock bd's
credential command, not through arguments, environment variables or files
on disk. It buffers stdout and stderr to redact the ticket. The control
connection and stock SQL connection both require verified TLS.
