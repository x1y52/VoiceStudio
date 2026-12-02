"""Offline regression checks: python3 -m unittest discover -s mobile/native/ios."""
import importlib.util
from pathlib import Path
import plistlib
import struct
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('ios_builder_under_test', HERE / 'build.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
compat = builder._compat


def macho(minor=0, arch='arm64', simulator=False, legacy=False, version_command=True):
    cpu = {'arm64': 0x100000c, 'x86_64': 0x1000007}[arch]
    minimum = (16 << 16) | (minor << 8)
    if legacy:
        command = struct.pack('<IIII', 0x25, 16, minimum, 0)
    else:
        command = struct.pack('<IIIIII', 0x32, 24, 7 if simulator else 2, minimum, 0, 0)
    if not version_command:
        command = b''
    return struct.pack('<IIIIIIII', 0xfeedfacf, cpu, 0, 1, bool(command), len(command), 0, 0) + command


def archive(*members):
    data = b'!<arch>\n'
    for index, member in enumerate(members):
        name = ('object' + str(index) + '.o/').encode().ljust(16)
        data += name + b'0'.ljust(12) + b'0'.ljust(6) * 2 + b'100644'.ljust(8)
        data += str(len(member)).encode().ljust(10) + b'`\n' + member
        data += b'\n' * (len(member) % 2)
    return data


def universal(*slices):
    start = 8 + 20 * len(slices)
    header = struct.pack('>II', 0xcafebabe, len(slices))
    payload = b''
    for arch, value in slices:
        cpu = {'arm64': 0x100000c, 'x86_64': 0x1000007}[arch]
        header += struct.pack('>IIIII', cpu, 0, start + len(payload), len(value), 0)
        payload += value
    return header + payload


class BinaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def inspect(self, data, **kwargs):
        path = self.root / 'binary'
        path.write_bytes(data)
        return compat.inspect_binary(path, **kwargs)

    def test_accept_device_16(self):
        self.assertEqual(self.inspect(macho())[0]['minimum'], (16, 0, 0))

    def test_reject_16_1_and_16_4_and_17(self):
        for minimum in (1, 4, 255):
            with self.subTest(minimum=minimum), self.assertRaisesRegex(RuntimeError, 'exceeds'):
                self.inspect(macho(minimum))
        data = bytearray(macho())
        struct.pack_into('<I', data, 44, 17 << 16)
        with self.assertRaisesRegex(RuntimeError, 'exceeds'):
            self.inspect(data)

    def test_accept_both_simulator_architectures(self):
        data = universal(('arm64', archive(macho(simulator=True))),
                         ('x86_64', archive(macho(arch='x86_64', simulator=True))))
        self.assertEqual({r['architecture'] for r in self.inspect(data, simulator=True)}, {'arm64', 'x86_64'})

    def test_reject_newer_member_inside_archive(self):
        with self.assertRaisesRegex(RuntimeError, 'exceeds'):
            self.inspect(archive(macho(), macho(4)))

    def test_reject_newer_member_inside_fat_archive(self):
        data = universal(('arm64', archive(macho(simulator=True))),
                         ('x86_64', archive(macho(4, 'x86_64', True))))
        with self.assertRaisesRegex(RuntimeError, 'exceeds'):
            self.inspect(data, simulator=True)

    def test_reject_arm64e_as_generic_arm64(self):
        data = bytearray(macho())
        struct.pack_into('<I', data, 8, 2)
        with self.assertRaisesRegex(RuntimeError, 'arm64e'):
            self.inspect(data)

    def test_reject_wrong_platform(self):
        with self.assertRaisesRegex(RuntimeError, 'platform'):
            self.inspect(macho(simulator=True))

    def test_reject_missing_load_command_and_bitcode(self):
        for data in (macho(version_command=False), b'BC\xc0\xde' * 16, b'', b'!<arch>\n'):
            with self.subTest(data=data[:8]), self.assertRaises(RuntimeError):
                self.inspect(data)

    def test_legacy_device_and_intel_simulator(self):
        self.inspect(macho(legacy=True))
        self.inspect(macho(arch='x86_64', simulator=True, legacy=True), simulator=True)
        with self.assertRaisesRegex(RuntimeError, 'Ambiguous'):
            self.inspect(macho(simulator=True, legacy=True), simulator=True)

    def xcframework(self):
        path = self.root / 'Example.xcframework'
        items = []
        for identifier, variant, data, architectures in [
            ('ios-arm64', '', macho(), ['arm64']),
            ('ios-arm64_x86_64-simulator', 'simulator',
             universal(('arm64', macho(simulator=True)), ('x86_64', macho(arch='x86_64', simulator=True))),
             ['arm64', 'x86_64'])]:
            bundle = path / identifier / 'Example.framework'
            bundle.mkdir(parents=True)
            (bundle / 'Example').write_bytes(data)
            (bundle / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleExecutable': 'Example', 'MinimumOSVersion': '16.0'}))
            items.append({'LibraryIdentifier': identifier, 'LibraryPath': 'Example.framework',
                          'SupportedPlatform': 'ios', 'SupportedPlatformVariant': variant,
                          'SupportedArchitectures': architectures})
        (path / 'Info.plist').write_bytes(plistlib.dumps({'AvailableLibraries': items}))
        return path, items

    def test_xcframework_requires_three_arch_platform_pairs(self):
        path, items = self.xcframework()
        self.assertEqual(len(compat.verify_xcframework(path)), 2)
        (path / 'Info.plist').write_bytes(plistlib.dumps({'AvailableLibraries': items[:1]}))
        with self.assertRaisesRegex(RuntimeError, 'Missing required'):
            compat.verify_xcframework(path)

    def test_reject_plist_only_retarget(self):
        path, _ = self.xcframework()
        (path / 'ios-arm64/Example.framework/Example').write_bytes(macho(4))
        with self.assertRaisesRegex(RuntimeError, 'exceeds'):
            compat.verify_xcframework(path)

    def test_reject_higher_framework_plist(self):
        path, _ = self.xcframework()
        (path / 'ios-arm64/Example.framework/Info.plist').write_bytes(plistlib.dumps({'MinimumOSVersion': '17.0'}))
        with self.assertRaisesRegex(RuntimeError, 'MinimumOSVersion'):
            compat.verify_xcframework(path)

    def test_reject_malformed_or_truncated_commands(self):
        for data in (macho()[:40], archive(macho())[:-2], universal(('arm64', macho()))[:-1]):
            with self.subTest(size=len(data)), self.assertRaises(RuntimeError):
                self.inspect(data)


class BuildParameterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def source(self, name):
        root = self.root / name
        root.mkdir()
        if name == 'sherpa':
            (root / 'build-ios.sh').write_text(('-DDEPLOYMENT_TARGET=13.0\n' * 3) + '<string>13.0</string>\n')
        else:
            (root / 'build-xcframework.sh').write_text(
                'IOS_MIN_OS_VERSION=16.4\n'
                '                    xcrun vtool -set-build-version ios ${IOS_MIN_OS_VERSION} ${IOS_MIN_OS_VERSION} -replace \\\n'
                '                        -output "${base_dir}/${output_lib}" "${base_dir}/${output_lib}"\n')
            blas = root / 'ggml/src/ggml-blas/CMakeLists.txt'
            blas.parent.mkdir(parents=True)
            blas.write_text('        add_compile_definitions(ACCELERATE_NEW_LAPACK)\n'
                            '        add_compile_definitions(ACCELERATE_LAPACK_ILP64)\n'
                            '        add_compile_definitions(GGML_BLAS_USE_ACCELERATE)\n')
            cpu = root / 'ggml/src/ggml-cpu/CMakeLists.txt'
            cpu.parent.mkdir(parents=True)
            cpu.write_text('            target_compile_definitions(${GGML_CPU_NAME} PRIVATE ACCELERATE_NEW_LAPACK)\n'
                           '            target_compile_definitions(${GGML_CPU_NAME} PRIVATE ACCELERATE_LAPACK_ILP64)\n'
                           '            target_compile_definitions(${GGML_CPU_NAME} PRIVATE GGML_USE_ACCELERATE)\n')
        return root

    def test_sherpa_source_targets_16_without_mutating_verified_source(self):
        original = self.source('sherpa')
        adapted = builder.ios_source(original, self.root / 'out', 'sherpa')
        self.assertEqual((adapted / 'build-ios.sh').read_text().count('-DDEPLOYMENT_TARGET=16.0'), 3)
        self.assertIn('13.0', (original / 'build-ios.sh').read_text())

    def test_source_copy_preserves_relative_and_dangling_symlinks(self):
        # /tmp permits symlink fixtures in restricted iSH workspaces.
        with tempfile.TemporaryDirectory(prefix='ios16-source-links-') as temp:
            original = Path(temp) / 'sherpa'
            original.mkdir()
            newline = chr(10)
            (original / 'build-ios.sh').write_text(
                ('-DDEPLOYMENT_TARGET=13.0' + newline) * 3 + '<string>13.0</string>' + newline)
            assets = original / 'assets'
            assets.mkdir()
            (assets / 'present.txt').write_text('verified fixture')
            links = {
                'present-link': 'assets/present.txt',
                'directory-link': 'assets',
                'optional-asset-link': 'assets/not-downloaded.png',
            }
            for filename, destination in links.items():
                (original / filename).symlink_to(destination)
            adapted = builder.ios_source(original, Path(temp) / 'out', 'sherpa')
            for filename, destination in links.items():
                self.assertTrue((adapted / filename).is_symlink())
                self.assertEqual((adapted / filename).readlink(), Path(destination))
                self.assertEqual((original / filename).readlink(), Path(destination))
            self.assertEqual((adapted / 'present-link').read_text(), 'verified fixture')
            self.assertFalse((adapted / 'optional-asset-link').exists())
            self.assertIn('verified fixture', (adapted / 'directory-link/present.txt').read_text())

    def test_llama_source_targets_16_and_never_retargets_binary(self):
        original = self.source('llama')
        adapted = builder.ios_source(original, self.root / 'out', 'llama')
        script = (adapted / 'build-xcframework.sh').read_text()
        self.assertIn('IOS_MIN_OS_VERSION=16.0\n', script)
        self.assertNotIn('vtool -set-build-version ios', script)
        cmake = (adapted / 'ggml/src/ggml-blas/CMakeLists.txt').read_text()
        self.assertNotIn('ACCELERATE_NEW_LAPACK', cmake)
        self.assertNotIn('ACCELERATE_LAPACK_ILP64', cmake)
        self.assertIn('GGML_BLAS_USE_ACCELERATE', cmake)
        cpu = (adapted / 'ggml/src/ggml-cpu/CMakeLists.txt').read_text()
        self.assertNotIn('ACCELERATE_NEW_LAPACK', cpu)
        self.assertNotIn('ACCELERATE_LAPACK_ILP64', cpu)
        self.assertIn('GGML_USE_ACCELERATE', cpu)
        self.assertIn('16.4', (original / 'build-xcframework.sh').read_text())

    def test_upstream_script_drift_fails_closed(self):
        original = self.source('sherpa')
        (original / 'build-ios.sh').write_text('-DDEPLOYMENT_TARGET=18.0\n')
        with self.assertRaisesRegex(RuntimeError, 'Review changed'):
            builder.ios_source(original, self.root / 'out', 'sherpa')

    def test_environment_overrides_newer_deployment(self):
        with patch.dict(builder.os.environ, {'IPHONEOS_DEPLOYMENT_TARGET': '18.0'}):
            self.assertEqual(builder.ios_environment()['IPHONEOS_DEPLOYMENT_TARGET'], '16.0')

    def test_generated_framework_plist_uses_16(self):
        library = self.root / 'lib.dylib'
        library.write_bytes(b'fixture')
        with patch.object(builder, 'run'):
            target = builder.framework('OmniVoice', library, [], self.root / 'out', 'iPhoneOS')
        self.assertEqual(plistlib.loads((target / 'Info.plist').read_bytes())['MinimumOSVersion'], '16.0')

    def test_onnxruntime_incompatible_prebuilt_is_never_linked(self):
        sherpa = self.source('sherpa')
        (sherpa / 'build-ios.sh').write_text('onnxruntime_version=${SHERPA_ONNX_ONNXRUNTIME_VERSION:-1.28.2}')
        downloads = self.root / 'build/downloads'
        downloads.mkdir(parents=True)
        import json
        metadata = {'assets': [{'name': 'onnxruntime-ios-static-xcframework-1.28.2.xcframework.zip',
                               'digest': 'sha256:' + 'a' * 64, 'browser_download_url': 'fixture'}]}
        (downloads / 'onnxruntime-1.28.2.release.json').write_text(json.dumps(metadata))
        framework = sherpa / 'build-ios/ios-onnxruntime/1.28.2/onnxruntime.xcframework'
        framework.mkdir(parents=True)
        with patch.object(builder, 'BUILD', self.root / 'build'), patch.object(builder, 'download'), \
             patch.object(builder, 'verify_ios_framework', side_effect=RuntimeError('minOS exceeds 16')) as verify:
            with self.assertRaisesRegex(RuntimeError, 'minOS exceeds'):
                builder.prepare_onnxruntime(sherpa)
        verify.assert_called_once_with(framework)
        self.assertFalse((framework.parent.parent / 'onnxruntime.xcframework').exists())

    def test_sdk_absence_fails_before_fetching(self):
        with patch.object(builder, 'run', side_effect=FileNotFoundError('xcrun')), patch.object(builder, 'source') as fetch:
            with self.assertRaises(FileNotFoundError):
                builder.ios()
        fetch.assert_not_called()

    def test_ios_build_uses_only_source_llama_and_16_omni(self):
        # AST checks exercise the actual command argument expressions without SDKs.
        import ast
        tree = ast.parse((HERE / 'build.py').read_text())
        ios = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'ios')
        calls = [node for node in ast.walk(ios) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'run']
        commands = []
        for node in calls:
            if node.args and isinstance(node.args[0], ast.Constant) and node.args[0].value in ('cmake', 'bash'):
                environment = {'IOS_DEPLOYMENT_TARGET': builder.IOS_DEPLOYMENT_TARGET, 'sdk': 'iphoneos',
                               'arch': 'arm64', 'omni': 'omni', 'build': 'build', 'export_file': 'exports', 'str': str}
                commands.append([eval(compile(ast.Expression(arg), '<command>', 'eval'), {}, environment) for arg in node.args])
        self.assertIn(['bash', 'build-xcframework.sh', 'ios-device', 'ios-sim'], commands)
        omni = next(command for command in commands if '-DCMAKE_SYSTEM_NAME=iOS' in command)
        self.assertIn('-DCMAKE_OSX_DEPLOYMENT_TARGET=16.0', omni)
        self.assertIn('-DCMAKE_XCODE_ATTRIBUTE_IPHONEOS_DEPLOYMENT_TARGET=16.0', omni)
        self.assertNotIn("PINS['llama.cpp']['ios_xcframework']", ast.get_source_segment((HERE / 'build.py').read_text(), ios))


if __name__ == '__main__':
    unittest.main()
