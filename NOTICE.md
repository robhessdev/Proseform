# Source beta notices and external software

The license in this repository covers the owner-approved public source code. It does not automatically cover third-party software, hardware, models, fonts, images or services.

## Included public source

This developer beta is distributed as reviewed Python, HTML, CSS and JavaScript source and synthetic test/demo material. The source edition does not redistribute a native application, a Python interpreter, Rust/Tauri binaries, PyInstaller, compiled Swift helpers, a browser, LM Studio, model weights, private image collections, audio, private runtime data or credential material.

No third-party Python runtime packages are required for the basic published browser path. The intended runtime uses the Python standard library and the user's existing desktop browser. The source-only release does not vendor browser libraries.

## User-supplied dependencies

| Component | Role | Distribution status |
| --- | --- | --- |
| Python 3 | Local server and document/storage routines | Installed separately by the user; not included here |
| Desktop web browser | Local application interface | Installed separately; not included here |
| LM Studio and compatible local text model | Optional user-selected local inference | Not required, not included, not downloaded by Proseform |

Use the separate license and terms of each dependency. Local models may have their own usage or redistribution conditions. No model license or entitlement is granted by this repository.

The original native Mac wrapper sources and build instructions are included. See [native runtime notices](macos/ThirdParty/README.md) for the local-review bundle dependency inventory. Redistribution of a compiled bundle is a separate decision; public binary signing, notarization and a verified download install remain outstanding.

## Neutral demo imagery

The included runtime demonstration and award images are newly constructed geometric placeholders, not copies of private artwork. The retained public-beta demo screenshots under `docs/screenshots/demo-*.png` show original illustrative scenery added as fictional demo references; those illustrations are not the default runtime assets. User-added images remain the user’s responsibility.

The single README preview gallery, `docs/screenshots/v2-development/`, reproduces owner-approved screenshots of the fictional private-edition demo. Visible original Sculta illustrations are shown for informational preview only; the underlying image files and private implementation are not distributed, and no additional license to the pictured artwork is granted by the MIT source license.
