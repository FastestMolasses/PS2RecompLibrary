# tools/macos - the macOS app bundle's template and release hook

Use this when you ship a native port as a `.app`: the bundle's `Info.plist` template and the
signing and notarizing step. The runtime side (menu bar, quit path, per-user data root, first-launch
setup window) is `runtime/platform/mac/` and `runtime/platform/em_data_root.c`.

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `Info.plist.in` | Bundle `Info.plist` with `@APP_NAME@ @BUNDLE_ID@ @VERSION@ @BUILD@ @COMMIT@ @MIN_MACOS@` placeholders and a disc-image document type (Finder hands a dropped image to the app) | needs-config | your build script substitutes the placeholders | name, id, category; the bundle id is yours |
| `sign_and_notarize.py` | Developer ID sign (hardened runtime, no entitlements), notarize, staple, remake the zip | generic, macOS only, untested here | `MACOS_SIGN_IDENTITY` + `APPLE_ID`/`APPLE_TEAM_ID`/`APPLE_APP_PASSWORD` or `NOTARY_PROFILE` from the environment | nothing; credentials never live in the repo |

Not copied: the port's `tools/test_macos_app.py` (tied to its disc image, pinned ELF and control
test). Its six scenarios are the checklist worth reproducing for any such app, headless with a scratch
`HOME`: (1) no data -> the app makes its data folder, logs there, reports the data missing, exits 1;
(2) setup without a window installs and stamps the data; (3) a second launch finds the data;
(4) "rebuild" quits, relaunches itself (`execv`) and runs the setup over good data; (5) an outdated
stamp and a missing required file are each reported; (6) a second copy on the same data folder is
refused (the lock is released across the `execv`).
