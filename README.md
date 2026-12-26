# Proseform v2 — source beta

Proseform is a local-first fiction writing workspace. Organize independent stories, write and recover drafts, and use local planning tools without creating an account or connecting a cloud service.

> [!IMPORTANT]
> **Experimental beta.** Proseform is under active testing. Keep independent backups of your writing and do not use it as the sole copy of an important manuscript yet.

This is a source-only developer beta, not a finished production release. A separate [native Mac local-review build guide](macos/README.md) is included for developers; no notarized installer or mobile app is available yet.

**Platform and display:** Tested on an Apple Silicon Mac (macOS 27.3) with a desktop Chromium browser. The screenshots below show the desktop layout. Intel Macs, older macOS versions, Windows, Linux, other browsers and mobile displays have not yet been verified.

## V2 development preview

Nine screenshots from the private V2 Mac app, using a fictional demo story. The public beta shares its core writing and planning workflows; its appearance and some features differ.

**Public beta:** writing, recovery, Library, Storyboard, Timeline, image references and optional local AI Assist. **V2-only:** music playback, Voice, image generation, cloud AI and illustrated awards.

### Writing

![V2 writing workspace](docs/screenshots/v2-development/01-Writing.png)

| Library — chapters, scenes and reference notes | Storyboard — scenes and visual references |
|---|---|
| ![V2 manuscript library](docs/screenshots/v2-development/02-Library.png) | ![V2 illustrated story cards](docs/screenshots/v2-development/03-Storyboard.png) |
| **Timeline — dated events** | **Vision — image references** |
| ![V2 timeline](docs/screenshots/v2-development/04-Timeline.png) | ![V2 image references](docs/screenshots/v2-development/06-Vision-Images.png) |

### Local writing Assist

Real local Gemma 4 E4B results via LM Studio. Word helper suggests a precise word for highlighted text (labeled Word finder in this preview). Both tools are available in the public beta; results vary.

| Word helper | Rephrase |
|---|---|
| ![V2 Word helper showing a real local result](docs/screenshots/v2-development/08-Word-Finder.png) | ![V2 Rephrase showing two real local results](docs/screenshots/v2-development/09-Rephrase.png) |

### Additional V2 development features

The public beta has silent Focus visuals and neutral award samples. The illustrated awards below are demo designs, not earned achievements.

| Focus Music — private V2 only | Illustrated awards — private V2 only |
|---|---|
| ![V2 music visualizer](docs/screenshots/v2-development/05-Vision-Focus-Music.png) | ![V2 illustrated award collection](docs/screenshots/v2-development/07-Vision-Awards.png) |

See [NOTICE.md](NOTICE.md) for the screenshot and artwork licensing distinctions.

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

**Tested environment:** Apple Silicon Mac, macOS 27.3, Python 3.15.2 and Chromium. The initial source snapshot passed 83 offline fixture tests and seven independent actual browser groups, including opening-code authorization, unauthenticated rejection, local writing/reload, story separation, populated planning boards, manual image references, Word download and shutdown archive integrity. The initial automated Local attachment and suggestion flow used mock transport. Subsequent isolated, user-facing tests on the same Mac connected an already-loaded Gemma 4 E4B in LM Studio and returned actual Word helper, Rephrase, Add a detail and New direction results on synthetic text. Model output varied, and one detail response had punctuation problems. No hosted service was used in those checks. This browser source path does not require native Mac packaging or Xcode. The latest source safety fixes passed all 93 offline fixtures locally and on [GitHub Actions](https://github.com/robhessdev/Proseform/actions/runs/51921443550) at `a3a08f2` (see [TESTING.md](TESTING.md)). These source tests do not establish native installation or production migration readiness. Older macOS versions, other browsers, Windows, Linux and Intel Macs remain unverified.

## Tests and contributing

Run the included offline fixture tests from the source directory:

```sh
python3 -m unittest discover -s tests -v
```

Tests must use fictional stories and disposable profile directories. Do not run regression tests against your real writing, personal credentials or existing private app.

See [TESTING.md](TESTING.md), [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md).

## License

The cleared source code is licensed under MIT; see LICENSE and NOTICE.md. No model weights, third-party executable software or underlying private artwork assets are included. The screenshot previews do not grant a separate artwork license. The native build guide includes separate dependency notices.
