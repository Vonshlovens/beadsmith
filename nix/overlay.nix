# The one toolchain definition (ghuntley's pattern): flake.nix, devenv.nix,
# the image and the VM test all take these, so laptop, CI, agent shell and
# production cannot drift. New attribute names only, so nothing else in
# nixpkgs rebuilds against them (no blast radius).
#
#   beadsmith-nodejs      Node, must equal .node-version
#   beadsmith-nodejs-slim the same Node without npm, for the image and host
#   beadsmith-pnpm        pnpm, must equal package.json `packageManager`
#   beadsmith-dolt        Dolt sql-server, the version CI and quickstart run
#   beadsmith-bd          bd, the newest release in CI's bd-compat matrix
#   beadsmith-gitleaks    gitleaks, for scripts/public-scan.sh
#   beadsmith-trufflehog  trufflehog, for scripts/public-scan.sh
#
# pnpm, Dolt and bd are taken from their upstream releases because nixpkgs
# 26.05 lags (pnpm 12.9.0, dolt 1.86.6, beads 1.0.3). Exit: when nixpkgs
# reaches these versions, point the attribute back at the nixpkgs package.
# trufflehog is too (nixpkgs 26.05 has 3.95.3), and for a second reason:
# nixpkgs wraps it with `--no-update`, which public-scan.sh also passes, and
# trufflehog rejects a repeated flag. Point it back only with that resolved.
final: prev:
let
  inherit (final) lib stdenv;
  system = stdenv.hostPlatform.system;
  pick =
    name: table:
    table.${system} or (throw "${name}: no upstream release for ${system} in nix/overlay.nix");

  # Upstream Linux binaries link glibc dynamically.
  releaseBinary =
    {
      pname,
      version,
      src,
      binaries,
    }:
    stdenv.mkDerivation {
      inherit pname version src;
      sourceRoot = ".";
      nativeBuildInputs = lib.optionals stdenv.isLinux [ final.autoPatchelfHook ];
      dontConfigure = true;
      dontBuild = true;
      installPhase = ''
        runHook preInstall
        ${lib.concatMapStrings (b: "install -Dm755 ${b} $out/bin/${baseNameOf b}\n") binaries}
        runHook postInstall
      '';
    };

  doltTarget = pick "dolt" {
    x86_64-linux = "linux-amd64";
    aarch64-linux = "linux-arm64";
    aarch64-darwin = "darwin-arm64";
  };
  bdTarget = pick "bd" {
    x86_64-linux = "linux_amd64";
    aarch64-linux = "linux_arm64";
    aarch64-darwin = "darwin_arm64";
  };
  trufflehogTarget = pick "trufflehog" {
    x86_64-linux = "linux_amd64";
    aarch64-linux = "linux_arm64";
    aarch64-darwin = "darwin_arm64";
  };
in
{
  beadsmith-nodejs = final.nodejs_24;
  beadsmith-nodejs-slim = final.nodejs-slim_24;

  # pnpm 12 is a native binary (Rust). The npm `pnpm` package only carries a
  # launcher that downloads it on first use, which a sandbox refuses, so take
  # the binary from `@pnpm/exe.<target>` and lay it out the way pnpm's
  # install.js does: in place of the `pnpm` placeholder, next to the `dist/`
  # payload (node-gyp) it looks for.
  beadsmith-pnpm =
    let
      version = "12.15.0";
      target = pick "pnpm" {
        x86_64-linux = "linux-x64";
        aarch64-linux = "linux-arm64";
        aarch64-darwin = "darwin-arm64";
      };
      exe = final.fetchurl {
        url = "https://registry.npmjs.org/@pnpm/exe.${target}/-/exe.${target}-${version}.tgz";
        hash = pick "pnpm" {
          x86_64-linux = "sha256-QC9wRbHgWHrLFULxjTivvMtrq/PHRROU5vs9nwFgxso=";
          aarch64-linux = "sha256-gRfWXyjmJ+lJ1fxl1jNCJmMmgmpW+jdDF78T/hFmpQ4=";
          aarch64-darwin = "sha256-+rOOR5ASd2+jgQMTvYx+H9OfiD+RXBEcqYARLwaVUV4=";
        };
      };
    in
    stdenv.mkDerivation {
      pname = "pnpm";
      inherit version;
      src = final.fetchurl {
        url = "https://registry.npmjs.org/pnpm/-/pnpm-${version}.tgz";
        hash = "sha256-9Rc/YSfMUFzbNuwXcZ/lSoURxv2FYMfOtL98c+O0RYs=";
      };
      nativeBuildInputs = [ final.makeWrapper ] ++ lib.optionals stdenv.isLinux [ final.autoPatchelfHook ];
      buildInputs = lib.optionals stdenv.isLinux [ stdenv.cc.cc.lib ];
      dontConfigure = true;
      dontBuild = true;
      installPhase = ''
        runHook preInstall
        mkdir -p $out/lib/pnpm $out/bin
        cp -r . $out/lib/pnpm
        tar -xzf ${exe} -C $TMPDIR package/pnpm
        install -m755 $TMPDIR/package/pnpm $out/lib/pnpm/pnpm
        ln -s $out/lib/pnpm/pnpm $out/bin/pnpm
        makeWrapper $out/lib/pnpm/pnpm $out/bin/pnpx --add-flags dlx
        runHook postInstall
      '';
      # What fetchPnpmDeps and pnpmConfigHook read from nixpkgs' pnpm.
      passthru = {
        majorVersion = lib.versions.major version;
        nodejs-slim = final.beadsmith-nodejs-slim;
      };
      meta.mainProgram = "pnpm";
    };

  beadsmith-dolt = releaseBinary {
    pname = "dolt";
    version = "2.6.0";
    src = final.fetchurl {
      url = "https://github.com/dolthub/dolt/releases/download/v2.6.0/dolt-${doltTarget}.tar.gz";
      hash = pick "dolt" {
        x86_64-linux = "sha256:a8d4c2e2e94b85fd3592cb80748044f846ccfd03d25a536ed1f754baf7da6401";
        aarch64-linux = "sha256:6ca5cba6af38e6b52acd66fa23471e392f054f6bd15c0004498c491b9ba6ecde";
        aarch64-darwin = "sha256:018d14904b5a644b3fa88ca2c6b5b940756cace592c69b05a8587a94587e17dd";
      };
    };
    binaries = [ "dolt-${doltTarget}/bin/dolt" ];
  };

  beadsmith-bd = releaseBinary {
    pname = "bd";
    version = "1.4.0";
    src = final.fetchurl {
      url = "https://github.com/gastownhall/beads/releases/download/v1.4.0/beads_1.4.0_${bdTarget}.tar.gz";
      hash = pick "bd" {
        x86_64-linux = "sha256:aa15ed0645ad56ccccfb152d636c88877a3b8715c5c0c4a517da72dab0b81c5d";
        aarch64-linux = "sha256:aeeb3adf3bec5d6d85a682d6e45db42f674d0f874e4dd17b8cc75047dd233ad0";
        aarch64-darwin = "sha256:2bb68c65ba44767c92c8958ad75faab36b0586da00825430c7fb0af252720039";
      };
    };
    binaries = [ "bd" ];
  };

  # The secret scanners scripts/public-scan.sh runs, locally and in CI's
  # public-scan job. nixpkgs' gitleaks is the upstream release.
  beadsmith-gitleaks = final.gitleaks;

  # Hashes from upstream's trufflehog_<version>_checksums.txt. Its Linux
  # builds are static and UPX-packed, so they are installed byte for byte:
  # stripping or patching a packed binary can break it.
  beadsmith-trufflehog =
    (releaseBinary {
      pname = "trufflehog";
      version = "3.99.3";
      src = final.fetchurl {
        url = "https://github.com/trufflesecurity/trufflehog/releases/download/v3.99.3/trufflehog_3.99.3_${trufflehogTarget}.tar.gz";
        hash = pick "trufflehog" {
          x86_64-linux = "sha256:029b182e0ed35fd5b02cd1eadc2a94bd457ab14ad22a9380b6e5d9652261d28d";
          aarch64-linux = "sha256:fdfc2d0da45c9fc3642c4cad08f881131570c0e8f648a5943a02e5387a94243d";
          aarch64-darwin = "sha256:07d8744261d4460c2e8ee8d908d71e4aee70e049496100290b50aac7757ad078";
        };
      };
      binaries = [ "trufflehog" ];
    }).overrideAttrs
      {
        dontStrip = true;
        dontPatchELF = true;
        dontAutoPatchelf = true;
      };
}
