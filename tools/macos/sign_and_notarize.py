#!/usr/bin/env python3
"""sign_and_notarize.py - sign a macOS .app with a Developer ID, notarize it, staple, remake the zip.

Origin: extermination-port/tools/macos/sign_and_notarize.sh @ 61ae64aa
Status: generic (macOS only: codesign, ditto, notarytool, stapler, spctl)
Adapt:  nothing game-specific. The port's original is a bash script; this is the same
        sequence in Python (the library keeps helpers in Python, AUTHORING_RULES.md section 6).
        Untested here (needs a paid Apple Developer account).

Needs the user's own Apple credentials from the environment, never from a file in the repo:
  MACOS_SIGN_IDENTITY  the certificate's name in the keychain, e.g. "Developer ID Application: ..."
  APPLE_ID, APPLE_TEAM_ID, APPLE_APP_PASSWORD   (an app-specific password)
  or NOTARY_PROFILE    a profile saved with `xcrun notarytool store-credentials`

Hardened runtime, no entitlements: an app that compiles its Metal shaders at run time (no JIT),
reads controllers through GameController and plays movies with AVFoundation needs none.

Usage: sign_and_notarize.py <Game.app> [<out.zip>]
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def run(cmd: list[str]) -> None:
    print('+', ' '.join(cmd[:3]), '...' if len(cmd) > 3 else '')
    subprocess.run(cmd, check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('app', type=Path)
    ap.add_argument('zip', type=Path, nargs='?')
    a = ap.parse_args()
    ident = os.environ.get('MACOS_SIGN_IDENTITY')
    if not ident:
        sys.exit('set MACOS_SIGN_IDENTITY (the Developer ID Application certificate)')
    if os.environ.get('NOTARY_PROFILE'):
        auth = ['--keychain-profile', os.environ['NOTARY_PROFILE']]
    else:
        need = ['APPLE_ID', 'APPLE_TEAM_ID', 'APPLE_APP_PASSWORD']
        missing = [n for n in need if not os.environ.get(n)]
        if missing:
            sys.exit('set ' + ', '.join(missing) + ' or NOTARY_PROFILE')
        auth = ['--apple-id', os.environ['APPLE_ID'], '--team-id', os.environ['APPLE_TEAM_ID'],
                '--password', os.environ['APPLE_APP_PASSWORD']]
    app = str(a.app)
    run(['codesign', '--force', '--options', 'runtime', '--timestamp', '--sign', ident, app])
    run(['codesign', '--verify', '--strict', '--verbose=2', app])
    with tempfile.TemporaryDirectory() as work:
        zipf = str(Path(work) / 'notarize.zip')
        run(['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', app, zipf])
        run(['xcrun', 'notarytool', 'submit', zipf, *auth, '--wait'])
    run(['xcrun', 'stapler', 'staple', app])
    run(['spctl', '--assess', '--type', 'execute', '--verbose', app])
    if a.zip:
        if a.zip.exists():
            a.zip.unlink()
        run(['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', app, str(a.zip)])
        print(f'sign_and_notarize: {a.zip} (signed, notarized, stapled)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
