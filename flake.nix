{
  description = "MotorPi mobile development and tests";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  outputs = { nixpkgs, ... }: {
    devShells = nixpkgs.lib.genAttrs [ "x86_64-linux" "aarch64-linux" ] (system:
      let pkgs = nixpkgs.legacyPackages.${system}; in {
        android = let
          androidPkgs = import nixpkgs {
            inherit system;
            config.allowUnfree = true;
            config.android_sdk.accept_license = true;
          };
          sdk = (androidPkgs.androidenv.composeAndroidPackages {
            platformVersions = [ "35" "36" ];
            buildToolsVersions = [ "36.0.0" ];
            cmakeVersions = [ "3.22.1" ];
            includeNDK = true;
            ndkVersions = [ "28.2.13676358" ];
            includeEmulator = false;
          }).androidsdk;
        in pkgs.mkShell {
          packages = [ pkgs.flutter pkgs.jdk21 sdk ];
          JAVA_HOME = "${pkgs.jdk21}";
          ANDROID_HOME = "${sdk}/libexec/android-sdk";
          ANDROID_SDK_ROOT = "${sdk}/libexec/android-sdk";
        };
        default = pkgs.mkShell {
          packages = [ pkgs.flutter (pkgs.python3.withPackages (p: [ p.pytest ])) ];
        };
      });
  };
}
