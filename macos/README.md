# Proseform Open — Mac local review build

> [!IMPORTANT]
> **Experimental beta.** Proseform is under active testing. Keep independent backups of your writing and do not use this review build as the sole copy of an important manuscript yet.

The browser source beta can run without a native build. This folder adds a minimal Apple Silicon Mac wrapper for local review; it does not contain a previously installed private app or an official downloadable release.

## Build a local review app

Requirements: Apple Silicon Mac, compatible Xcode command-line tools, and a Python build environment with PyInstaller 6.22.3. The minimum deployment target is macOS 15.4; the verified runtime is macOS 27.3, and older versions have not been tested. The verified build toolchain uses Python 3.15.2. Run these commands from the repository root. The app itself bundles its public Python service; a person opening the staged Mac app does not need Terminal or Python installed separately.

Prepare a separate build environment if needed:

```sh
python3 -m venv .venv-build
source .venv-build/bin/activate
python -m pip install -r macos/requirements-build.txt
```

Then stage a new local bundle:

```sh
PROSEFORM_BUILD_PYTHON="$PWD/.venv-build/bin/python" python3 macos/build_open.py
```

The build command uses existing tools, does not install dependencies automatically, does not replace an app, and does not distribute anything. It reports the unique staged app under the ignored build directory. Review the dependency notices and verification before opening the local result. Do not copy a private app into this build or distribute an ad-hoc-signed review bundle.

## Native behavior

The Mac wrapper owns one public local service on 127.0.0.1:8794, separate from the browser source edition and any private or legacy app. Its independent workspace is ~/.proseform-v2-public-mac; first valid startup creates a new public fictional workspace and its own persistent browser store. It never adopts a private library. Existing public writing is retained on reopen.

The wrapper generates an in-memory per-launch authorization capability and sends it through a private anonymous lifetime pipe to the bundled backend. No terminal code is needed in the native app. The capability is installed only into the matching local WebKit origin; no external navigation, cloud provider, Keychain, Drive or native image/audio helpers are included. Ordinary quit requests a completed save before the native host closes its backend lifetime channel. On host death, the same channel closes and the backend stops accepting requests and completes its local archive path.

Optional Local AI connects only to the user's manually configured supported loopback model server, exactly as in the browser edition. No model weights, automatic model service setup or hosted API keys are bundled.

## Distribution status

This is a local **ad-hoc-signed review artifact**, not a notarized public binary or installer. A downloaded binary may be rejected by normal macOS Gatekeeper policies. Do not bypass platform security. A normal public binary release requires separate verified dependency and asset notices, appropriate Developer ID signing, notarization, stapling and fresh-account installation testing. Intel Mac, Windows, Linux native binaries and untested macOS/browser versions are not supported by this review build.
