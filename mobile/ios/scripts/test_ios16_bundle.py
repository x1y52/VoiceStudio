#!/usr/bin/env python3
import importlib.util
from pathlib import Path
import plistlib
import runpy
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
spec = importlib.util.spec_from_file_location('bundle_verifier', HERE / 'verify_ios16_bundle.py')
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)
macho = runpy.run_path(str(ROOT / 'mobile/native/ios/test_ios_compat.py'))['macho']


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = Path(self.temp.name) / 'VoiceStudio.app'
        self.make(self.app)

    def make(self, bundle, plist_min='16.0', binary_minor=0):
        bundle.mkdir(parents=True)
        (bundle / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleExecutable': 'test', 'MinimumOSVersion': plist_min}))
        (bundle / 'test').write_bytes(macho(binary_minor))

    def test_accept_app_and_extension(self):
        self.make(self.app / 'PlugIns/Share.appex')
        self.assertEqual(len(verifier.verify(self.app)), 2)

    def test_reject_newer_binary_even_when_plist_says_16(self):
        (self.app / 'test').write_bytes(macho(4))
        with self.assertRaisesRegex(RuntimeError, 'exceeds'):
            verifier.verify(self.app)

    def test_reject_newer_embedded_framework(self):
        self.make(self.app / 'Frameworks/Example.framework', binary_minor=1)
        with self.assertRaisesRegex(RuntimeError, 'exceeds'):
            verifier.verify(self.app)

    def test_reject_extension_requiring_16_4(self):
        self.make(self.app / 'PlugIns/Share.appex', plist_min='16.4')
        with self.assertRaisesRegex(RuntimeError, 'incompatible'):
            verifier.verify(self.app)

    def test_reject_missing_minimum(self):
        (self.app / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleExecutable': 'test'}))
        with self.assertRaisesRegex(RuntimeError, 'Missing'):
            verifier.verify(self.app)


if __name__ == '__main__':
    unittest.main(verbosity=2)
