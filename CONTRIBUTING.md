# Contributing

Proseform is an early local-first source beta. Small, focused contributions that improve writing reliability, accessibility, clarity, security or portability are welcome.

## Before making a change

- Reproduce the issue with a fictional story in a disposable public workspace. Record the Python version, OS/browser version, exact source revision, steps, expected result and observed result.
- Keep real writing, credentials, opening codes, session tokens, private paths, raw logs, runtime data and backup archives out of reports, screenshots, tests and Git.
- Preserve independent story boundaries, revision checks, local-only controls, explicit AI interactions and existing recovery files. Do not add hidden external requests, model downloads, automatic provider fallback, or weaker loopback authorization.
- Do not reuse private or legacy app profiles as test fixtures.

## Tests and changes

Run the offline fixture suite before proposing a change:

```sh
python3 -m unittest discover -s tests -v
```

Add a focused regression test for behavior that changes. For UI work, describe the browser, window size and actual interaction tested. For save, import, export, backup or security changes, test both the intended path and a failure path without touching other stories.

Keep contributions and assets original or provide exact compatible license and provenance information. Do not assume previously generated media, third-party illustrations, fonts, models or music are cleared for redistribution. No private artwork or binaries should enter this source-only edition.

The maintainer reviews scope, security, tests and license compatibility before merging. Contributions are subject to the repository license; third-party material retains its own terms.
