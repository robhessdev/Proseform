# Source beta verification

Use a disposable fictional workspace. Never run these checks against an existing private, legacy or real-writing profile.

## Offline fixture suite

From the repository root:

```sh
python3 -m unittest discover -s tests -v
```

Record the Python version, platform, exact source revision, passed/skipped/failed counts, and any tests not applicable to the environment. No external provider, key, model download or cloud account should be required by the offline suite.

## Fresh-profile browser exercise

1. Start the reviewed source entry point from a fresh test environment. Confirm the displayed address is loopback-only and the library is separate from any pre-existing Proseform files.
2. Confirm that an unopened browser session cannot read or mutate drafts. Enter only the test launch's one-use code, and check that its reuse, invalid credentials and foreign-origin requests are refused; the token is confined to same-origin tab session storage and reloading that tab works.
3. Create two distinctly named fictional stories. Save one revision in each, switch between them, reopen saved drafts and confirm each story stays independent.
4. Exercise the supported filing, planning, history/recovery, import and Word export controls. Include a failure case and verify that saved source bytes remain intact after it.
5. Wait for saving to finish, stop the foreground server normally, verify its local story archives, and restart. Confirm the new launch needs a new opening code, rejects the prior launch token and reopens the same fictional workspace.
6. Verify AI stays off unless deliberately selected. Optional local-model checks require a separately configured user-owned loopback server and fictional text; they are not necessary to use the writing app. No real keys, cloud provider, Drive, native image/audio tool or private asset should be involved.

Only report workflows and platforms that actually passed. A source launch does not validate native packaging, Gatekeeper, notarization or unrelated OS/browser combinations.

## Before publishing a snapshot

Verify the code license and notices, reviewed assets, applicable tests, source-only manifest and reporting channel. Exclude runtime libraries, profile markers, backup archives, exports, keys, opening codes, session tokens, private logs, generated binaries, build artifacts, private asset collections and private repository history. Do not publish a private native app as the source beta.

## Initial source-beta acceptance

Runtime verified at source checkpoint `1eaf5fa2e8a7d1912bb2ebf531bb5e016c00ca85` (the publication snapshot updates documentation only; executable source is unchanged).

- Environment: Apple Silicon (arm64), macOS 27.3, Python 3.15.2, Chromium.
- Offline fixture suite: 83 passed, zero failures/skips.
- Independent actual browser: seven grouped checks passed, including one-time opening code and rejection/reuse, same-tab authenticated reload, separate story save/reopen, populated planning/vision with a user-added synthetic PNG and caption, Word download content/ZIP verification, and two valid shutdown archives. No JavaScript exceptions or external requests were observed.
- Local AI default Off and explicit Connect/Disconnect and suggestion request verified with a mock model transport; no real local-model inference was performed on this public snapshot. No cloud AI, image generation, speech/audio playback, Drive sync, native packaging or actual owner library access occurred.

These results apply to the tested source runtime and disposable fictional profile. Other operating systems, older macOS releases, other browsers and general model quality remain unverified.
