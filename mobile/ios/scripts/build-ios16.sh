#!/bin/bash
# Requires a full checkout and full Xcode 26+; no signing secrets are needed.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$ROOT"
if [[ $(uname -s) != Darwin ]]; then
  echo 'Full Xcode on macOS is required. This script does not produce an IPA on Linux.' >&2
  exit 1
fi
for tool in xcodebuild xcrun xcodegen cmake python3; do
  command -v "$tool" >/dev/null || { echo "Missing build tool: $tool" >&2; exit 1; }
done
xcodebuild -version
python3 mobile/ios/scripts/test_ios16_compatibility.py
python3 -m unittest discover -s mobile/native/ios -p 'test_ios_compat.py' -v
python3 -m unittest discover -s mobile/ios/scripts -p 'test_ios16_bundle.py' -v
# Preserve upstream pinned sources and licensing preparation. A cold build can
# take a long time. GITHUB_TOKEN may be provided to avoid API rate limits.
bash mobile/native/ios/build.sh ios
# XcodeGen's preGenCommand runs prepare_resources.py with the required paths.
# Running it without --output/--info-output fails; do not duplicate it here.
xcodegen generate --spec mobile/ios/VoiceStudio/project.yml
DERIVED="$ROOT/mobile/ios/.build-ios16"
for configuration in Debug Release; do
  xcodebuild -project mobile/ios/VoiceStudio/VoiceStudio.xcodeproj \
    -scheme VoiceStudio -configuration "$configuration" \
    -sdk iphoneos -destination 'generic/platform=iOS' \
    -derivedDataPath "$DERIVED" \
    CODE_SIGNING_ALLOWED=NO IPHONEOS_DEPLOYMENT_TARGET=16.0 build
  python3 mobile/ios/scripts/verify_ios16_bundle.py \
    "$DERIVED/Build/Products/$configuration-iphoneos/VoiceStudio.app" \
    > "$DERIVED/ios16-$configuration-bundle-verification.json"
done
printf '\nUnsigned build checked: %s\n' "$DERIVED/Build/Products/Release-iphoneos/VoiceStudio.app"
printf 'This does not replace installation, permission, audio, or inference testing on iOS 16.0.\n'
