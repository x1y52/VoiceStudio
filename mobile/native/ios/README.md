# iOS native runtimes

`build.sh` reads `../pins.json`; it never chooses a newer runtime or changes git state. Native binaries, downloads, extracted sources, CMake trees and receipts stay in ignored `build/`. Generated C headers stay in ignored `mobile/ios/VoiceStudioKit/Sources/VSNative/include/generated/`.

Requirements: Python 3.9+, curl, CMake and macOS. `ios` additionally requires full Xcode, its iOS/device and simulator SDKs, and the tools used by the pinned upstream build scripts. Command Line Tools are sufficient for all macOS checks below.

```sh
# From the repository root:
mobile/native/ios/build.sh macos-sherpa
mobile/native/ios/build.sh macos-runtimes
mobile/native/ios/build.sh ios
```

- `macos-sherpa` downloads the arm64 or x86_64 shared archive matching the host process architecture, verifies the SHA-256 in `pins.json`, verifies the pinned sherpa source tree and prepares its C header. It prints `SHERPA_ONNX_LIBRARY`.
- `macos-runtimes` also builds the pinned OmniVoice and llama shared libraries for CPU tests, fetches OmniVoice's exact ggml gitlink, and prepares all C headers. It prints each library path. No model is downloaded.
- `ios` checks for both device and simulator SDKs before fetching anything. The deployment target is **iOS 16.0**, including framework metadata, source compiler/linker settings and the subprocess environment. It builds sherpa, llama and OmniVoice from their pinned sources for device arm64 and simulator arm64/x86_64. It exposes all four frameworks under `build/xcframeworks/` for XcodeGen: sherpa, ONNXRuntime, llama, and OmniVoice.

The pinned llama build script defaults to iOS 16.4, so its release prebuilt is no longer consumed on iOS. Both device and simulator are rebuilt from the same pinned source in a private build copy with a 16.0 compiler/linker target. Both llama and OmniVoice's ggml CPU/BLAS source adaptations select legacy Accelerate entry points instead of opting into the newer LAPACK ABI; Metal and Accelerate optimizations remain enabled. The llama adaptation also removes iOS `vtool` version rewriting. Sherpa's three source build targets and generated framework declaration are set to 16.0 in a private copy. Unknown upstream script/configuration changes fail closed for review; verified source caches and the shared pins are not rewritten.

`ios_compat.py` inspects the actual Mach-O load commands, every static archive object, and every universal-binary slice. ONNXRuntime is checked immediately after extraction and before sherpa can use it. All four completed XCFrameworks are checked again before publication, including on cache reuse. Checks require device arm64 plus simulator arm64/x86_64, matching iOS platforms/architectures, and both declared and binary minimum OS versions no higher than 16.0. Missing deployment metadata, unsupported objects (including bitcode), newer minOS or incomplete slices stop the build. **If ONNXRuntime's pinned prebuilt fails this gate, an audited source build at its exact version is required; there is no unchecked fallback or binary/plist retargeting.** A release checksum alone does not establish compatibility.

Offline regression checks (Python standard library only; no Xcode, network or model downloads):

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s mobile/native/ios -p 'test_ios_compat.py' -v
```

These tests cover source deployment arguments, private source adaptation, API-ABI configuration, archive/fat Mach-O minOS checks, simulator/device separation and rejection of plist-only retargeting. Passing them is not an iOS build, link, Metal inference or iOS 16 device-runtime validation.

The llama framework and OmniVoice framework are dynamic and must be embedded/signed. Sherpa and ONNXRuntime are static. OmniVoice includes its own static ggml with only `ov_*` symbols exported, keeping its ggml ABI separate from llama's. Metal is enabled for iOS and its shader source is embedded. The macOS test builds use CPU and do not require a Metal compiler. Archive-built OmniVoice is stamped with its actual pinned commit, rather than the enclosing VoiceStudio checkout's commit.

`patches/omnivoice-metal-transfers.patch` fixes private-buffer transfers
in the pinned ggml: arbitrary tensor slices use owned Metal staging buffers instead
of no-copy wrappers requiring page-aligned memory. This avoids the simulator XPC
trap during codec loading and preserves Metal inference on phones. Staging buffers
are released after transfer completion; asynchronous reads copy back in the command
completion handler before synchronization returns. The build applies the patch to its build
copy, leaving the verified upstream source intact; the patch participates in the
iOS cache identity.

Source archives are addressed by the full commit in `pins.json`. Every extracted source blob is verified against the GitHub Git tree for that commit (including the exact ggml submodule); the cache records each archive's SHA-256. Unused absolute symlinks in upstream Go examples become inert text with the same Git blob bytes. No git clone/checkout is used. Downloaded prebuilt artifacts must match the SHA-256 in `pins.json`. Build outputs are hashed into a receipt and checked before cache reuse; the iOS cache key includes the pins, build script hash and Xcode/SDK versions. Incomplete builds are discarded before retry.

ONNXRuntime's dependency version is taken from sherpa's pinned `build-ios.sh`; environment overrides to a different version are rejected. Its archive is downloaded and SHA-256 checked against the release asset's recorded digest before upstream runs, avoiding upstream's unchecked wget download. Sherpa's other CMake dependencies use its pinned source's URL hashes. **The shared `pins.json` does not contain source-archive or transitive ONNXRuntime SHA-256 entries.** Source integrity therefore uses the pinned Git tree, and ONNXRuntime uses its upstream release digest; these are distinct from a complete, self-contained SHA-256 lockfile. The platform script does not invent or modify shared pins.

The iOS frameworks and their combined device/simulator linkage require Xcode validation. They cannot be built or linked on a CLT-only installation. Use `mobile/ios/scripts/native-load-test.sh` and the real model tests described in `mobile/ios/README.md` for macOS verification; those do not imply an iOS SDK build passed.

The `VSNative` shim owns fixed C callback signatures, copied result memory and cancellation flags. Its Whisper segment adapter enables token timestamps on the pinned C API and returns owned speech envelopes for 20-second windows. Streaming fixes its sample rate from the first chunk and pads its tail at that rate. Voice and dub features use the `VoiceStudioKit.LocalEngine` protocol with this same shim on macOS and iOS. `mobile/ios/scripts/auxiliary-inference.sh` runs the real reference/clone and audio-dub workflows sequentially; the application uses the xcframeworks without changing feature code.

Dependency legal texts live in `mobile/ios/VoiceStudio/Resources/NativeLicences/`, including the full eSpeak NG GPL text and `Corresponding-source.txt` with pinned upstream source archives/commits and the VoiceStudio build-script location. The same native component set is required on Android. The manifest contains 17 components: sherpa-onnx, ONNX Runtime, eSpeak NG, piper-phonemize, kaldi-native-fbank, KissFFT, kaldi-decoder, kaldifst, OpenFST, Eigen, simple-sentencepiece, JSON, hclust-cpp, OmniVoice, its ggml, llama.cpp and its ggml. Nested dependency pins honor sherpa's CMake-module overrides (including OpenFST and Eigen), matching its actual build.

Regenerate the legal assets explicitly after preparing the native sources:

```sh
python3 mobile/native/ios/prepare-notices.py
```

The generator checks runtime sources against their pinned Git trees and dependency archives against the SHA-256 in that pinned sherpa source. It retains original copyright/licence/notice texts and generates source references and notice hashes. Package resource preparation checks the manifest before bundling it; native builds copy the same texts into their notices directory. Native cache identities include the legal manifest. This command needs network access only for uncached pinned sources; the app never fetches notices at runtime.

The native inference CI job uses the standard `macos-15-intel` runner (14 GB RAM)
to meet OmniVoice's 8 GB model gate. Architecture-specific verified archives,
build directories and CI cache keys keep Intel and Apple Silicon libraries
separate. The app and simulator UI retain their real hardware eligibility checks.
