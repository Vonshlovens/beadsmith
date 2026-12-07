# Host forge

forge is a laptop in the fleet (`fleet/hosts/forge/`), kept as a plain NixOS
host for agent work. Since v2
([ADR-0026](../../specs/decisions/0026-v2-control-plane-without-in-app-ai.md))
it runs no Beadsmith service: the First Mate runner, its `mate` microVM
guest, the model filter and Underclass are gone. What remains is hardware,
SSH by key for `forge-admin`, Tailscale (SSH reachable on `tailscale0` only),
power settings that keep it running with the lid closed, the Nix settings
and the binary cache, and git.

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

## Becoming an agent runner

forge is expected to run agents again, as a runner for a hosted agent
product rather than for Beadsmith. Such a runner needs only what the host
already has plus the runner's own service, typically `programs.nix-ld` for
prebuilt binaries. Anything secret it needs goes in a sops file encrypted to
`host_forge`, as `fleet/hosts/beads/secrets.nix` does.
