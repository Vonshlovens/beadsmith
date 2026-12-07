# Amp runner: `amp --no-tui` as the locked-down `amp` user, so threads
# started from ampcode.com, the Amp apps or Puck (runner id `forge`) run on
# this machine. Deploy and first sign-in: docs/operations/host-forge.md.
#
# The binary is upstream's, installed by its own installer in ~amp and
# updated by the runner itself (about hourly, restarting when idle). The
# nixpkgs amp-cli package lags upstream and turns self-update off, so it is
# not used; programs.nix-ld gives the prebuilt binary (and the Waymote
# binaries it downloads for --desktop) the loader it expects.
#
# `amp` is not in wheel and has no password or SSH login: threads run as a
# user that cannot become root, read forge-admin's files or the host's
# secrets. It is in kvm, for VM tests and microVMs. Its outbound traffic to
# the LAN is rejected below (DNS excepted); the internet, loopback and the
# tailnet stay reachable. Never add --share: it would let workspace members
# run code here as this user.
{ config, pkgs, ... }:
let
  home = config.users.users.amp.home;
  ampBin = "${home}/.local/bin/amp";
  # What threads find on PATH, and what the sign-in shell has.
  tools = with pkgs; [
    bash
    coreutils
    findutils
    diffutils
    gnugrep
    gnused
    gawk
    gnutar
    gzip
    xz
    unzip
    file
    which
    procps
    curl
    git
    openssh
    ripgrep
    jq
    nix
    # --remote-control-terminal runs its terminals in tmux.
    tmux
    # --desktop: a headless labwc (0.9.7 on wlroots 0.19.3 in this nixpkgs;
    # the runner needs 0.9.0 / 0.19.3 or later), wlr-randr and ffmpeg.
    # dbus-run-session and PulseAudio are optional; with them the desktop
    # also streams sound.
    labwc
    wlr-randr
    ffmpeg
    dbus
    pulseaudio
  ];
  # Private and link-local ranges, multicast and broadcast: the LAN. The
  # tailnet (100.64.0.0/10, fd7a:115c:a1e0::/48) is not among them.
  lanV4 = [
    "10.0.0.0/8"
    "172.16.0.0/12"
    "192.168.0.0/16"
    "169.254.0.0/16"
    "224.0.0.0/4"
    "255.255.255.255/32"
  ];
  lanV6 = [
    "fc00::/7"
    "fe80::/10"
    "ff00::/8"
  ];
  rules = cmd: nets: tailnet: ''
    ${cmd} -N amp-lan 2>/dev/null || ${cmd} -F amp-lan
    # The resolver may be the router.
    ${cmd} -A amp-lan -p udp --dport 53 -j RETURN
    ${cmd} -A amp-lan -p tcp --dport 53 -j RETURN
    ${if tailnet == null then "" else "${cmd} -A amp-lan -d ${tailnet} -j RETURN"}
    ${builtins.concatStringsSep "\n" (map (net: "${cmd} -A amp-lan -d ${net} -j REJECT") nets)}
    ${cmd} -C OUTPUT -m owner --uid-owner amp -j amp-lan 2>/dev/null \
      || ${cmd} -A OUTPUT -m owner --uid-owner amp -j amp-lan
  '';
  unrules = cmd: ''
    ${cmd} -D OUTPUT -m owner --uid-owner amp -j amp-lan 2>/dev/null || true
    ${cmd} -F amp-lan 2>/dev/null || true
    ${cmd} -X amp-lan 2>/dev/null || true
  '';
in
{
  users.users.amp = {
    isNormalUser = true;
    description = "Amp runner";
    extraGroups = [ "kvm" ];
    # No password: reach it with `sudo -iu amp` from forge-admin. SSH's
    # AllowUsers (users-ssh.nix) keeps it out of sshd too.
    hashedPassword = "!";
    packages = tools;
  };

  # Where --discover-dirs looks: clone repositories into ~amp/code.
  systemd.tmpfiles.rules = [ "d ${home}/code 0750 amp users -" ];

  programs.nix-ld.enable = true;

  networking.firewall.extraCommands =
    rules "iptables" lanV4 null + rules "ip6tables" lanV6 "fd7a:115c:a1e0::/48";
  networking.firewall.extraStopCommands = unrules "iptables" + unrules "ip6tables";

  systemd.services.amp-runner = {
    description = "Amp runner (forge)";
    wantedBy = [ "multi-user.target" ];
    after = [
      "network-online.target"
      "tailscaled.service"
    ];
    wants = [ "network-online.target" ];
    # Skipped, not failed, until amp is installed in ~amp (first sign-in).
    unitConfig.ConditionPathExists = ampBin;
    environment.PATH = pkgs.lib.mkForce "${home}/.local/bin:${pkgs.lib.makeBinPath tools}:/run/current-system/sw/bin";
    serviceConfig = {
      User = "amp";
      Group = "users";
      WorkingDirectory = "${home}/code";
      ExecStart = "${ampBin} --no-tui --runner-id forge --discover-dirs --remote-control-terminal --remote-control-portals --desktop --share-network --amp-env";
      # The runner also restarts itself after a self-update.
      Restart = "always";
      RestartSec = 10;
      NoNewPrivileges = true;
    };
  };
}
