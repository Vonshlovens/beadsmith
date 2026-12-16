# Dolt sql-server: the same container production ran on Ubuntu
# (/srv/beads-dolt/compose.yaml), now an oci-container.
#
# Layout under /srv/beads-dolt is fixed, so a data tarball
# (docs/operations/backup-and-restore.md) and restic snapshots restore in place:
#   data/                 the Dolt data dir (restored, never generated here)
#   entrypoint.sh         installed from the flake on every start
#   servercfg.d/config.yaml  installed from the flake on every start
#   securefile/           empty; secure_file_priv points here
#
# Host networking: Dolt listens on 0.0.0.0:3306 in the host's namespace, so
# the NixOS firewall decides who reaches it (loopback and tailscale0 only,
# networking.nix). Docker port publishing would DNAT past those INPUT rules
# and need the Tailscale address written here.
#
# Upgrade Dolt separately from the move: change the digest,
# rebuild, and keep the previous generation for rollback.
{ config, lib, pkgs, ... }:
let
  root = "/srv/beads-dolt";
  installConfig = pkgs.writeShellScript "beads-dolt-install-config" ''
    set -eu
    install -d -m 0750 -o root -g root ${root} ${root}/servercfg.d ${root}/securefile
    install -m 0700 -o root -g root ${./files/dolt/entrypoint.sh} ${root}/entrypoint.sh
    install -m 0640 -o root -g root ${./files/dolt/config.yaml} ${root}/servercfg.d/config.yaml
  '';
  applyGrants = pkgs.writeShellApplication {
    name = "beads-dolt-grants";
    runtimeInputs = [
      pkgs.coreutils
      config.virtualisation.docker.package
    ];
    text = builtins.readFile ./files/dolt/apply-grants.sh;
  };
in
{
  virtualisation.docker = {
    enable = true;
    autoPrune = {
      enable = true;
      dates = "weekly";
    };
  };
  virtualisation.oci-containers.backend = "docker";

  virtualisation.oci-containers.containers.beads-dolt = {
    # dolthub/dolt-sql-server:2.6.0, required by bd 1.4 in server mode.
    image = "dolthub/dolt-sql-server@sha256:4e4c365382e09987ec551fbd9d83192ed1ad8e428591ea4b17e1329d5cf884e7";
    entrypoint = "/usr/local/bin/beads-dolt-entrypoint";
    volumes = [
      "${root}/data:/var/lib/dolt"
      "${root}/servercfg.d:/etc/dolt/servercfg.d:ro"
      "${root}/securefile:/etc/dolt/securefile:ro"
      "${root}/entrypoint.sh:/usr/local/bin/beads-dolt-entrypoint:ro"
      "${config.sops.secrets.beads-dolt-root-password.path}:/run/secrets/dolt-root-password:ro"
    ];
    extraOptions = [
      "--network=host"
      # Compose had stop_grace_period: 60s.
      "--stop-timeout=60"
    ];
  };

  systemd.services.docker-beads-dolt = {
    unitConfig = {
      # Never let Dolt initialise an empty server: start only once the
      # restored data dir (with its SQL users) is in place.
      ConditionPathExists = "${root}/data/.doltcfg/privileges.db";
    };
    serviceConfig = {
      ExecStartPre = lib.mkBefore [ "${installConfig}" ];
      RestartSec = "10s";
    };
  };

  # The account grants of ADR 0013, applied after every Dolt start
  # (files/dolt/apply-grants.sh). PartOf and WantedBy tie it to the container:
  # it stops with Dolt and runs again when Dolt starts, including the restart
  # in the nightly backup. Accounts and passwords stay with the restored data.
  systemd.services.beads-dolt-grants = {
    description = "Apply the Dolt account grants of ADR 0013";
    after = [ "docker-beads-dolt.service" ];
    requires = [ "docker-beads-dolt.service" ];
    partOf = [ "docker-beads-dolt.service" ];
    wantedBy = [
      "multi-user.target"
      "docker-beads-dolt.service"
    ];
    unitConfig.ConditionPathExists = "${root}/data/.doltcfg/privileges.db";
    environment = {
      DOLT_CONTAINER = "beads-dolt";
      DOLT_ROOT_PASSWORD_FILE = config.sops.secrets.beads-dolt-root-password.path;
    };
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = "${applyGrants}/bin/beads-dolt-grants";
    };
  };
}
