#!/usr/bin/env python3
"""Source/config regression guards, not a substitute for Xcode or device tests."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[3]
IOS = ROOT / 'mobile/ios'
APP = IOS / 'VoiceStudio'


class IOS16SourceTests(unittest.TestCase):
    def test_all_xcode_targets_inherit_16_0(self):
        spec = (APP / 'project.yml').read_text()
        self.assertIn("iOS: '16.0'", spec)
        self.assertIn("IPHONEOS_DEPLOYMENT_TARGET: '16.0'", spec)
        self.assertNotIn("'17.0'", spec)
        self.assertIn('.iOS(.v16)', (IOS / 'VoiceStudioKit/Package.swift').read_text())

    def test_no_runtime_observation_dependency(self):
        for directory in [APP, IOS / 'VoiceStudioKit/Sources']:
            for path in directory.rglob('*.swift'):
                with self.subTest(path=path.name):
                    self.assertNotRegex(path.read_text(), r'import Observation|@Observable\b|@Bindable\b|@ObservationIgnored\b')

    def test_environment_and_reference_lifetimes(self):
        for path in APP.rglob('*.swift'):
            with self.subTest(path=path.name):
                text = path.read_text()
                self.assertNotIn('@Environment(AppModel.self)', text)
                self.assertNotIn('.environment(model)', text)
                self.assertNotRegex(text, r'@State\s+private var \w+\s*=\s*(AppModel|AudioPlayer|Recorder)\(')
        self.assertIn('@StateObject private var model', (APP / 'App/VoiceStudioApp.swift').read_text())
        self.assertIn('@ObservedObject var player', (APP / 'Platform/Audio.swift').read_text())
        theme_ui = (APP / 'App/ThemeUI.swift').read_text()
        self.assertIn('import UIKit', theme_ui)
        self.assertIn('UIAccessibility.post(', theme_ui)

    def test_nested_model_publication_is_forwarded(self):
        text = (APP / 'App/AppModel.swift').read_text()
        for name in ['phone', 'diagnostics', 'connection', 'hostState', 'reports', 'BackgroundUpload.shared', 'PhoneJobs.shared']:
            self.assertIn(name + '.objectWillChange', text)
        self.assertNotIn('dub.objectWillChange', text)
        host = (IOS / 'VoiceStudioKit/Sources/VoiceStudioKit/Connection/HostState.swift').read_text()
        self.assertIn('dub.objectWillChange.sink', host)
        self.assertIn('private var dubObservation: AnyCancellable?', host)
        self.assertIn('[weak self]', host)

    def test_ui_fields_are_published(self):
        groups = {
            'Platform/Audio.swift': ['recording', 'seconds', 'playing', 'position', 'waveform'],
            'Platform/PhoneModels.swift': ['progress', 'voices', 'installed', 'dubProgress'],
            'Platform/PhoneJobs.swift': ['states', 'allowCPUFallback'],
            'Platform/AppDiagnostics.swift': ['enabled', 'saving', 'initialCheckCompleted'],
            'Platform/PhoneInbox.swift': ['incoming', 'route'],
        }
        for file, names in groups.items():
            text = (APP / file).read_text()
            for name in names:
                with self.subTest(file=file, name=name):
                    self.assertRegex(text, r'@Published (?:private\(set\) )?var ' + name + r'\b')

    def test_singletons_have_direct_observers(self):
        for file, snippet in {
            'App/ThemeUI.swift': '@ObservedObject private var inbox = PhoneInbox.shared',
            'Features/DubView.swift': '@ObservedObject private var upload = BackgroundUpload.shared',
            'Platform/PhoneJobStatusView.swift': '@ObservedObject private var jobs = PhoneJobs.shared',
        }.items():
            self.assertIn(snippet, (APP / file).read_text())

    def test_old_change_overload_and_initial_updates(self):
        count = 0
        for path in APP.rglob('*.swift'):
            text = path.read_text()
            self.assertNotRegex(text, r'\.onChange\(of:[^\n]*\{\s*_,\s*\w*\s+in')
            self.assertNotRegex(text, r'\.onChange\(of:[^\n]*initial:')
            count += len(re.findall(r'\.studioOnChange\(of:[^\n]*initial:\s*true', text))
        self.assertEqual(count, 3)
        compat = (APP / 'App/IOS16Compatibility.swift').read_text()
        self.assertIn('onChange(of: value, perform: action).onAppear', compat)
        self.assertIn('if initial { action(value) }', compat)

    def test_post_16_effects_are_confined_to_guarded_layer(self):
        for path in APP.rglob('*.swift'):
            if path.name == 'IOS16Compatibility.swift':
                continue
            self.assertNotRegex(path.read_text(), r'\bContentUnavailableView\s*\{|\.symbolEffect\(|\.presentationBackground\(|AVAudioApplication\.|AccessibilityNotification\.')
        compat = (APP / 'App/IOS16Compatibility.swift').read_text()
        self.assertGreaterEqual(compat.count('if #available(iOS 17.0, *)'), 5)
        self.assertIn('if #available(iOS 16.4, *)', compat)
        self.assertIn('AVAudioSession.sharedInstance().requestRecordPermission', compat)
        self.assertIn('continuation.resume(returning: allowed)', compat)
        self.assertIn('.contentTransition(.numericText())', (APP / 'Features/DubComponents.swift').read_text())

    def test_build_script_uses_xcodegen_resource_preparation(self):
        build = (IOS / 'scripts/build-ios16.sh').read_text()
        project = (APP / 'project.yml').read_text()
        self.assertNotRegex(build, r'python3 mobile/ios/scripts/prepare_resources\\.py(?:\\s|\\n|$)')
        self.assertIn('preGenCommand: python3 ../scripts/prepare_resources.py --output', project)
        self.assertIn('xcodegen generate --spec mobile/ios/VoiceStudio/project.yml', build)

    def test_widget_retains_both_background_paths(self):
        text = (IOS / 'VoiceStudioWidget/PhoneWidget.swift').read_text()
        self.assertIn('if #available(iOS 17.0, *)', text)
        self.assertIn('content.containerBackground(.background, for: .widget)', text)
        self.assertIn('content.padding().background(Color(uiColor: .systemBackground))', text)
        self.assertIn('StaticConfiguration', text)


if __name__ == '__main__':
    unittest.main(verbosity=2)
