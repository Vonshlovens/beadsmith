# Host forge

forge is a laptop in the fleet (`fleet/hosts/forge/`) that runs an **Amp
runner** with the id `forge`: threads started from ampcode.com, the Amp apps or
Puck can run there, for work orbs cannot do well (KVM, a warm Nix store, the
home network, the tailnet). It runs no Beadsmith service
([ADR-0026](../../specs/decisions/0026-v2-control-plane-without-in-app-ai.md)).
Besides the runner it has hardware, SSH by key for `forge-admin`, Tailscale
(SSH reachable on `tailscale0` only), power settings that keep it running with
the lid closed, the Nix settings and the binary cache, and git.

The host name below is the fleet configuration name; supply the operator's
SSH alias and tailnet name privately.

## Activation and rollback

forge is built on the machine itself, from a clone of this repository:

```sh
nix build .#nixosConfigurations.forge.config.system.build.toplevel
sudo nixos-rebuild switch --flake .#forge
```

Inspect local changes before updating the clone, and keep the previous
system generation. Roll back with `sudo nixos-rebuild switch --rollback`.
Changed lid settings apply only after a reboot, because a switch does not
restart `systemd-logind` (`power.nix`).

## Cleaning up after the v2 switch

The first switch to a v2 revision stops and removes the units of the old
runtime (`underclass`, `underclass-tailnet-serve`, `mate-model-proxy`,
`mate-runner`, `microvm@mate`, `microvm-guest-firewall`), but leaves their
state and the tailnet routes in place. Once nothing there is wanted:

1. Remove the Tailscale Serve routes the runner and Underclass used, leaving
   any unrelated ones: check `tailscale serve status`, then
   `sudo tailscale serve --https=443 off` and
   `sudo tailscale serve --https=10000 off`. Drop the tailnet grant to port
   10000 from the policy.
2. Delete the old state: `/var/lib/microvms/mate` (the guest's volumes,
   chat transcripts included), `/var/lib/microvm-keys`,
   `/var/lib/mate-runner` and Underclass's state directory. Copy anything
   you want to keep first.
3. The host age key at `/var/lib/sops-nix/key.txt` decrypts nothing now
   (`fleet/secrets/forge.yaml` is deleted). Keep it if forge will get
   secrets again, as `host_forge` in `.sops.yaml` assumes; otherwise remove
   it and the recipient.
4. Revoke the Claude subscriptions that were enrolled in Underclass if they
   are no longer used.

## The Amp runner

[`amp-runner.nix`](../../fleet/hosts/forge/amp-runner.nix) defines it:

- **User `amp`**: not in `wheel`, no password, no SSH login (`AllowUsers`
  admits only `forge-admin`); in `kvm`, for VM tests and microVMs. Threads run
  as this user, so they cannot become root or read `forge-admin`'s files or
  the host's secrets.
- **LAN blocked**: an iptables owner match rejects the user's outbound traffic
  to private, link-local, multicast and broadcast addresses, except DNS (port
  53, since the resolver may be the router). Loopback, the internet and the
  tailnet stay reachable.
- **Upstream amp**, installed by its own installer in `~amp/.local/bin` and
  updated by the runner itself (about hourly, restarting when no thread is
  busy). `programs.nix-ld` lets the prebuilt binary, and the Waymote binaries
  it downloads for the desktop, run on NixOS. The nixpkgs `amp-cli` package is
  not used: it lags upstream and turns self-update off.
- **`amp-runner.service`** runs
  `amp --no-tui --runner-id forge --discover-dirs --remote-control-terminal --remote-control-portals --desktop --share-network --amp-env`
  in `~amp/code`. It serves every Git checkout up to two levels below
  `~amp/code`, gives threads Terminal, Portal and Desktop tabs, lets orbs route
  web traffic through this connection (public addresses only), and takes
  Secrets & Env Vars from ampcode.com. The desktop is a headless labwc (0.9.7
  on wlroots 0.19.3 in the pinned nixpkgs, which meets the runner's minimum).
  It never runs with `--share`, which would let workspace members run code
  here as `amp`.
- The service is skipped, not failed, until `~amp/.local/bin/amp` exists, so
  the first switch is safe before anyone signs in.

### Deploy

On forge, as `forge-admin`, in the clone of this repository:

```sh
git fetch && git switch v2 && git pull
nix build .#nixosConfigurations.forge.config.system.build.toplevel
sudo nixos-rebuild switch --flake .#forge
```

`systemctl status amp-runner` says the condition failed until the first
sign-in below. After a later deploy, `sudo systemctl restart amp-runner` picks
up a changed unit; the runner keeps its own binary up to date.

### First sign-in

Once, after the first deploy:

1. Become the runner's user: `sudo -iu amp`.
2. Install amp: `curl -fsSL https://ampcode.com/install.sh | bash`. It puts
   `amp` in `~/.local/bin`.
3. Sign in with the account the runner should run threads as:
   `~/.local/bin/amp login`. It prints a link and a one-time code; open the
   link on any device, check the code and sign in. (Alternatively, put an
   access token from ampcode.com's Security settings in an `EnvironmentFile`
   as `AMP_API_KEY`; a sign-in is simpler and keeps no token in the unit.)
4. Check the desktop's dependencies: `~/.local/bin/amp runner desktop status`.
5. Clone the repositories threads should work in into `~/code`, with a
   credential scoped to them, such as a fine-grained GitHub token. Never use
   the operator's own keys.
6. `exit`, then `sudo systemctl start amp-runner` and follow
   `journalctl -u amp-runner -f` until it reports it is connected.
7. On ampcode.com, **forge** appears in the new-thread location picker. Start a
   thread there, open its Terminal and Desktop tabs, and check that
   `curl -m 3 http://<the router's address>` fails in its terminal while
   `curl -sI https://example.com` works. `sudo iptables -S amp-lan` on the host
   shows the rules.

Puck and other threads reach it with `executor: runner`, `runner_id: forge`,
and optionally a `worktree` name.
