{ pkgs, ... }:
let
  # Build against the same tsnet sources and vendored dependencies as the host.
  endpoint = pkgs.buildGo127Module {
    pname = "beads-sql-endpoint";
    inherit (pkgs.tailscale) version src;
    vendorHash = null;
    preBuild = ''
      ln -s ${pkgs.tailscale.goModules} vendor
      cp -r ${./files/sql-endpoint} cmd/beads-sql-endpoint
    '';
    subPackages = [ "cmd/beads-sql-endpoint" ];
    env.CGO_ENABLED = 0;
  };
in
{
  systemd.services.beads-sql-endpoint = {
    description = "Dolt only for tagged clients on a second tailnet";
    wantedBy = [ "multi-user.target" ];
    after = [ "tailscaled.service" "network-online.target" ];
    unitConfig.ConditionPathExists = "/var/lib/beads-sql-enrollment/hostname";
    serviceConfig = {
      # The enrollment command removes the one-time key as soon as start returns.
      Type = "exec";
      ExecStart = "${endpoint}/bin/beads-sql-endpoint";
      LoadCredential = "endpoint:/var/lib/beads-sql-enrollment";
      DynamicUser = true;
      StateDirectory = "beads-sql-endpoint";
      StateDirectoryMode = "0700";
      UMask = "0077";
      NoNewPrivileges = true;
      PrivateDevices = true;
      ProtectSystem = "strict";
      ProtectHome = true;
      Restart = "on-failure";
      RestartSec = "15s";
    };
  };
}
