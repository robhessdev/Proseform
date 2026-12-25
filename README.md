# Proseform v2 — source beta

Proseform is a local-first fiction writing workspace. Organize independent stories, write and recover drafts, and use local planning tools without creating an account or connecting a cloud service.

This is an early **source-only developer beta**, not a finished production release. Keep an independent copy of important writing while trying it. A separate [native Mac local-review build guide](macos/README.md) is included for developers; no notarized installer or mobile app is available yet.

**Platform and display:** Tested on an Apple Silicon Mac (macOS 27.3) with a desktop Chromium browser. The screenshots below show the desktop layout. Intel Macs, older macOS versions, Windows, Linux, other browsers and mobile displays have not yet been verified.

## Preview

Actual 1440 × 900 desktop screenshots of the public source beta, using the fictional story *Signals at Low Tide*. The scenic artwork is original illustrative imagery added to the demo through the app's image-reference tools, not built-in image generation. Awards shows the public demo's sample milestone designs, not earned rewards.

### Writing

![Writing in Proseform](docs/screenshots/demo-writing.png)

### Assist — actual local AI examples

These screenshots use original fictional demo prose and genuine Gemma 4 E4B responses from an already-loaded LM Studio instance. Writers choose whether to apply or copy a suggestion. These selected examples illustrate the feature; model quality varies and not every response is useful.

| Word finder — finding the word “petrichor” | Rephrase — alternate sentence phrasings |
|---|---|
| ![Word finder with highlighted prose and a real local result](docs/screenshots/demo-word-finder.png) | ![Rephrase with highlighted prose and two actual local results](docs/screenshots/demo-rephrase.png) |

### Library — chapters, scenes and reference notes

![Manuscript Library in Proseform](docs/screenshots/demo-library.png)

| Storyboard — scenes and visual references | Timeline — dated events and linked images |
|---|---|
| ![Storyboard](docs/screenshots/demo-storyboard.png) | ![Timeline with selected event](docs/screenshots/demo-timeline.png) |
| **Vision Board — image references** | **Awards — fictional milestone preview** |
| ![Vision Board](docs/screenshots/demo-images.png) | ![Awards sample collection](docs/screenshots/demo-awards.png) |

## V2 development preview

These additional screenshots show the separate private Mac development edition, with its populated fictional demo. They communicate the direction of Proseform, **not the feature set of the public beta**. Music playback and visualizer, cloud AI integrations, and the illustrated award collection shown here are not included in the public source release. The Assist screenshot shows selection-based tools with AI off; it does not claim a live model response.

![Writing with the optional Assist panel](docs/screenshots/v2-development/08-Writing-Assist.png)

| Writing | Library |
|---|---|
| ![V2 writing workspace](docs/screenshots/v2-development/01-Writing.png) | ![V2 manuscript library](docs/screenshots/v2-development/02-Library.png) |
| **Storyboard** | **Timeline** |
| ![V2 illustrated story cards](docs/screenshots/v2-development/03-Storyboard.png) | ![V2 timeline](docs/screenshots/v2-development/04-Timeline.png) |
| **Vision — Focus Music** | **Vision — Images** |
| ![V2 music visualizer](docs/screenshots/v2-development/05-Vision-Focus-Music.png) | ![V2 image references](docs/screenshots/v2-development/06-Vision-Images.png) |

**Vision — Awards** (sample designs, not earned achievements)

![V2 illustrated award collection](docs/screenshots/v2-development/07-Vision-Awards.png)

## Get started

Use Python 3.15.2 (the verified version) and a current desktop Chromium browser. Other Python versions and operating systems are unverified. No paid account, model weights or additional Python packages are needed for the basic writing experience.

1. Download or clone this source repository and open Terminal in its top-level folder.
2. Check that Python is available:

   ```sh
   python3 --version
   ```

3. From an interactive Terminal, start the local app:

   ```sh
   python3 proseform_public.py
   ```

4. Keep Terminal running. The app does not open a browser automatically. Open the loopback address printed there (normally `http://127.0.0.1:8793`) and enter the one-use opening code shown in Terminal. The code expires after 10 minutes and is not part of the URL. It unlocks that browser tab using a per-launch token stored in its session storage, not in a cookie, the URL or persistent local storage. Reload the same tab to continue; if you close it and lose the session, save any open work and restart the server for a fresh code. Do not share the opening code, session token or screenshots that include either.
5. Start a new fictional story and try saving, reopening and recovering a draft before putting important work in the app.

The server listens only on this computer. Do not forward its port, expose it to a network, or run it through a public proxy. If the port is occupied, close the existing Proseform server normally before retrying; do not stop an unrelated process.

## Save, stop and reopen

Wait for the app to confirm that your writing is saved locally before closing the browser. Return to Terminal and press **Control-C** to stop the server normally. Start it again with the same command; a new opening code is issued on each new server launch.

The public edition has its own private workspace at `~/.proseform-v2-public`. It does not attach an existing private, legacy or native Proseform library. It preserves an existing recognized public workspace instead of silently creating a replacement. Local archives remain inside this workspace. They are recovery resources, not a substitute for a separate backup of important writing.

If the app refuses to open an existing workspace, preserve the directory and its backups before attempting any repair. Never delete a library or overwrite its saved files merely to get past an error.

## Optional local AI

Writing works with AI off. If you already use LM Studio, manually start a compatible loopback server and load a supported model first. In Proseform, choose Settings → AI integration → Local, then Connect to loaded model. Disconnect ends Proseform’s attachment without unloading the independently running model. Requests go to the supported loopback endpoint on your own computer; there is no automatic cloud fallback. Proseform does not bundle model weights or require a subscription. LM Studio and the models are separate software and have their own terms, hardware requirements and privacy settings.

Use a trusted local model server and review the selected text before sending it to that server. If another process or the model server itself forwards data, Proseform cannot control that behavior. Leave AI off if you do not want any model requests.

## Scope and privacy

The public beta focuses on independent story workspaces, local writing and recovery, folder organization, planning boards, user-added local images, and manuscript import/export. It does not provide the private native build, Gemini or other hosted AI adapters, Keychain credentials, Google Drive mirroring, Apple image generation, speech/audio/music playback, or private collection artwork. No credentials, owner data, runtime profiles or private app bundles are included.

The opening-code/session mechanism binds requests to the exact loopback origin and current server launch. It protects the local app against ordinary unauthorized browser clients. It is not an operating-system sandbox or a defense against malware that can access your files, browser or memory. Your browser, its extensions, the OS and external software have their own privacy behavior.

**Tested environment:** Apple Silicon Mac, macOS 27.3, Python 3.15.2 and Chromium. The initial source snapshot passed 83 offline fixture tests and seven independent actual browser groups, including opening-code authorization, unauthenticated rejection, local writing/reload, story separation, populated planning boards, manual image references, Word download and shutdown archive integrity. The initial automated Local attachment and suggestion flow used mock transport. Subsequent isolated, user-facing tests on the same Mac connected an already-loaded Gemma 4 E4B in LM Studio and returned actual Word finder, Rephrase, Add a detail and New direction results on synthetic text. Model output varied, and one detail response had punctuation problems. No hosted service was used in those checks. This browser source path does not require native Mac packaging or Xcode. Older macOS versions, other browsers, Windows, Linux and Intel Macs remain unverified.

## Tests and contributing

Run the included offline fixture tests from the source directory:

```sh
python3 -m unittest discover -s tests -v
```

Tests must use fictional stories and disposable profile directories. Do not run regression tests against your real writing, personal credentials or existing private app.

See [TESTING.md](TESTING.md), [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md).

## License

The cleared source code is licensed under MIT; see LICENSE and NOTICE.md. No model weights, third-party executable software or proprietary private assets are included. The native build guide includes separate dependency notices.
