# Security

## Reporting

Please report suspected authorization failures, cross-story access, unexpected external requests, data loss or recovery problems privately through [private vulnerability reporting](https://github.com/robhessdev/Proseform/security/advisories/new). Do not publicly disclose a working exploit or submit real manuscripts, credentials, opening codes, browser session tokens, private logs or a full workspace.

Use a minimal fictional two-story fixture and include the exact source revision, OS/browser/Python versions, steps, expected and observed results. If that channel is inaccessible, ask the maintainer for a secure channel before sharing sensitive details.

## Boundaries

The public beta is a loopback-only browser application. The single-use opening code creates an exact-origin, per-launch capability in browser tab session storage; it is not stored in a URL, cookie or persistent local storage. The capability is intended to protect ordinary local HTTP requests; they do not protect against every application or attacker that already runs as the same OS user. Do not expose the service to another network, proxy it to the internet or share an unlocked browser profile.

AI is off by default. Optional local inference uses your own configured local model server; no model weights or hosted API keys are bundled. Browser, OS, model-server and third-party extension policies remain outside Proseform's control.

Potential release-blocking defects include unauthorized loopback reads or writes, cross-story mutation, incorrect privacy/export boundaries, corruption that overwrites valid records, and recovery that destroys source data. Preserve source files and backups if something looks wrong.
