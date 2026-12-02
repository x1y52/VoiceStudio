#!/usr/bin/env python3
"""Check actual unsigned device app, extensions and embedded frameworks."""
import argparse
import importlib.util
import json
from pathlib import Path
import plistlib

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('ios_compat', ROOT / 'mobile/native/ios/ios_compat.py')
compat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compat)


def verify(app):
    app = Path(app).resolve()
    if app.suffix != '.app' or not app.is_dir():
        raise RuntimeError('Expected an existing iPhoneOS .app bundle')
    bundles = [app, *sorted(app.rglob('*.appex')), *sorted(app.rglob('*.framework'))]
    results = []
    for bundle in bundles:
        info = plistlib.loads((bundle / 'Info.plist').read_bytes())
        minimum = info.get('MinimumOSVersion')
        if not minimum or compat.version(minimum) > compat.version('16.0'):
            raise RuntimeError('Missing or incompatible MinimumOSVersion: ' + str(bundle))
        if bundle == app and compat.version(minimum) != compat.version('16.0'):
            raise RuntimeError('App must explicitly target iOS 16.0')
        executable = bundle / info['CFBundleExecutable']
        records = compat.inspect_binary(executable, maximum='16.0', simulator=False)
        results.append({'bundle': str(bundle.relative_to(app.parent)), 'plist_minimum': minimum,
                        'binary_minimum': '.'.join(map(str, max(item['minimum'] for item in records)))})
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app')
    args = parser.parse_args()
    print(json.dumps(verify(args.app), indent=2))
