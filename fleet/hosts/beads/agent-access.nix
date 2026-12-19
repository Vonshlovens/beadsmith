# No enrollment material, registry or DB is created at activation. To roll
# back, remove /var/lib/beads-access-enrollment/enabled and stop
# beads-access.target. Keep data. The parent is root:beads-helper 1771:
# SQLite can create journals, but the helper cannot replace db (Dolt, 0700).
{ lib, pkgs, ... }:
let
  # As in nix/modules/beadsmith.nix, keep the overlay local to this module.
  overlay = import ../../../nix/overlay.nix;
  toolchain = lib.fix (self: overlay (pkgs // self) pkgs);
  enrollment = "/var/lib/beads-access-enrollment";
  data = "/var/lib/beads-access";
  db = "${data}/db";
  privileges = "${db}/.doltcfg/privileges.db";
  sockets = {
    HELPER_SOCKET = "/run/beads-access/gateway.sock";
    OPERATOR_SOCKET = "/run/beads-access/operator.sock";
  };
  users = [ "beads-private-dolt" "beads-helper" "beads-gateway" "beads-operator" ];
  credentials = map (name: "${name}:${enrollment}/${name}");
  python = pkgs.python313.withPackages (ps: [ ps.cryptography ps.pyjwt ps.pymysql ]);
  server = name: "${python}/bin/python3 -B ${../../../agent-access + "/${name}"}/server.py";
  endpoint = pkgs.buildGo127Module {
    pname = "beads-access-endpoint";
    inherit (pkgs.tailscale) version src;
    vendorHash = null;
    preBuild = ''
      ln -s ${pkgs.tailscale.goModules} vendor
      cp -r ${./files/access-endpoint} cmd/beads-access-endpoint
    '';
    subPackages = [ "cmd/beads-access-endpoint" ];
    env.CGO_ENABLED = 0;
  };
  hardening = {
    Type = "exec";
    UMask = "0077";
    LimitCORE = 0;
    NoNewPrivileges = true;
    CapabilityBoundingSet = "";
    PrivateDevices = true;
    PrivateTmp = true;
    ProtectSystem = "strict";
    ProtectHome = true;
    ProtectKernelTunables = true;
    ProtectKernelModules = true;
    ProtectControlGroups = true;
    RestrictSUIDSGID = true;
    RestrictNamespaces = true;
    LockPersonality = true;
    InaccessiblePaths = [ "-${enrollment}" "-/srv/beads-dolt" ];
  };
  localOnly = {
    IPAddressDeny = "any";
    IPAddressAllow = "localhost";
    RestrictAddressFamilies = [ "AF_UNIX" "AF_INET" ];
  };
  # Conditions on a target alone don't prevent its dependencies starting.
  gated = {
    unitConfig.ConditionPathExists = "${enrollment}/enabled";
    partOf = [ "beads-access.target" ];
  };
  downstream = service: gated // {
    bindsTo = [ "${service}.service" ];
    after = [ "${service}.service" ];
  };
  dolt = "${toolchain.beadsmith-dolt}/bin/dolt";
  doltConfig = pkgs.writeText "private-dolt.yaml" ''
    log_level: error
    data_dir: .
    cfg_dir: .doltcfg
    privilege_file: .doltcfg/privileges.db
    listener:
      host: 127.0.0.1
      port: 16307
    system_variables:
      secure_file_priv: "${pkgs.emptyDirectory}"
  '';
  doltService = hardening // localOnly // {
    User = "beads-private-dolt";
    Environment = "HOME=/tmp";
    ExecStartPre = [
      "${pkgs.coreutils}/bin/test -f ${privileges}"
      "${pkgs.coreutils}/bin/test -s ${privileges}"
      "${pkgs.coreutils}/bin/test ! -L ${privileges}"
    ];
  };
  helper = hardening // {
    User = "beads-helper";
    Group = "beads-access";
    SupplementaryGroups = [ "beads-helper" ];
    ReadWritePaths = [ data ]; # SQLite also needs to write sibling journals.
    InaccessiblePaths = hardening.InaccessiblePaths ++ [ db ];
  };
  helperEnv = sockets // {
    ACCESS_STATE = "${data}/state";
    ACCESS_CONFIG = "%d/config.json";
    DOLT_PASSWORD_FILE = "%d/dolt-password";
    RUNTIME_KEY_FILE = "%d/runtime-key";
  };
  frontend = hardening // localOnly // {
    SupplementaryGroups = [ "beads-access" ];
    InaccessiblePaths = hardening.InaccessiblePaths ++ [ data ];
  };
in
{
  users.groups = lib.genAttrs (users ++ [ "beads-access" ]) (_: { });
  users.users = lib.genAttrs users (group: { inherit group; isSystemUser = true; });

  systemd.targets.beads-access = {
    description = "Private Agent access";
    wantedBy = [ "multi-user.target" ];
    unitConfig.ConditionPathExists = "${enrollment}/enabled";
    wants = [ "beads-operator.service" "beads-gateway.service" "beads-access-endpoint.service" ];
  };

  systemd.services = {
    # Manual, offline, initial enrollment only. No dependency starts this.
    beads-access-init = {
      unitConfig.ConditionPathExists = [ "!${enrollment}/enabled" "!${data}/state" ];
      environment = { inherit (helperEnv) ACCESS_STATE; };
      serviceConfig = helper // {
        Type = "oneshot";
        PrivateNetwork = true;
        ExecStart = "${server "provisioner"} init";
      };
    };

    # A nonempty privileges.db alone doesn't rule out a blank root password.
    # Test a disposable copy in a private network before each real start.
    beads-private-dolt-check = gated // {
      unitConfig = gated.unitConfig // { AssertFileNotEmpty = "${data}/state"; };
      serviceConfig = doltService // {
        Type = "oneshot";
        PrivateNetwork = true;
        WorkingDirectory = "/tmp";
        LoadCredential = credentials [ "dolt-password" ];
        TimeoutStartSec = "45s";
      };
      script = ''
        set -eu
        mkdir .doltcfg
        cp ${privileges} .doltcfg/privileges.db
        ${dolt} sql-server --config ${doltConfig} &
        pid=$!
        trap 'kill "$pid" || true; wait "$pid" || true' EXIT
        DOLT_CLI_PASSWORD=$(cat "$CREDENTIALS_DIRECTORY/dolt-password")
        [[ $DOLT_CLI_PASSWORD =~ ^[0-9a-f]{64}$ ]]
        export DOLT_CLI_PASSWORD
        for attempt in {1..20}; do
          kill -0 "$pid"
          if result=$(${dolt} --host 127.0.0.1 --port 16307 --user root --no-tls sql -r csv \
              -q "SELECT COUNT(*) AS unsafe FROM mysql.user WHERE account_locked = 'N' AND (Host <> 'localhost' OR COALESCE(LENGTH(authentication_string), 0) = 0)" 2>/dev/null); then
            [[ $result == $'unsafe\n0' ]]
            exit 0
          fi
          sleep 1
        done
        exit 1
      '';
    };

    beads-private-dolt = gated // {
      requires = [ "beads-private-dolt-check.service" ];
      after = [ "beads-private-dolt-check.service" ];
      serviceConfig = doltService // {
        WorkingDirectory = db;
        ReadWritePaths = [ db ];
        ExecStart = "${dolt} sql-server --config ${doltConfig}";
        TimeoutStopSec = "60s";
      };
    };

    beads-helper = downstream "beads-private-dolt" // {
      path = [ pkgs.git toolchain.beadsmith-bd pkgs.coreutils ];
      environment = helperEnv;
      serviceConfig = helper // {
        LoadCredential = credentials [ "config.json" "dolt-password" "runtime-key" ];
        RuntimeDirectory = "beads-access";
        RuntimeDirectoryMode = "0750";
        ExecStartPre = "${pkgs.coreutils}/bin/test -s ${data}/state";
        ExecStart = server "provisioner";
      };
    };
    beads-gateway = downstream "beads-helper" // {
      environment = {
        inherit (sockets) HELPER_SOCKET;
        TLS_CERT_FILE = "%d/tls-cert";
        TLS_KEY_FILE = "%d/tls-key";
      };
      serviceConfig = frontend // {
        User = "beads-gateway";
        LoadCredential = credentials [ "tls-cert" "tls-key" ];
        ExecStart = server "gateway";
      };
    };
    beads-operator = downstream "beads-helper" // {
      environment = {
        inherit (sockets) OPERATOR_SOCKET;
        OPERATOR_TOKEN_FILE = "%d/operator-token";
      };
      serviceConfig = frontend // {
        User = "beads-operator";
        LoadCredential = credentials [ "operator-token" ];
        ExecStart = server "operator";
      };
    };
    beads-access-endpoint = downstream "beads-gateway" // {
      unitConfig.ConditionPathExists = [ "${enrollment}/enabled" "${enrollment}/endpoint/hostname" ];
      after = [ "beads-gateway.service" "network-online.target" ];
      serviceConfig = hardening // {
        DynamicUser = true;
        StateDirectory = "beads-access-endpoint";
        StateDirectoryMode = "0700";
        InaccessiblePaths = hardening.InaccessiblePaths ++ [ data ];
        LoadCredential = "endpoint:${enrollment}/endpoint";
        ExecStart = "${endpoint}/bin/beads-access-endpoint";
        Restart = "on-failure";
        RestartSec = "15s";
      };
    };
  };
}
