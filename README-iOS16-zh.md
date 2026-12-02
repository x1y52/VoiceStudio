# VoiceStudio iOS 16.0 源码适配版

**状态：已完成源码适配和本机可运行检查；GitHub Actions 的 Xcode 构建尚待验证。尚未得到已验证可安装的 IPA。**

- 上游仓库：`https://github.com/debpalash/VoiceStudio`
- 固定基线提交：`a28e421ab3374bb4bc6a0fcbebfcd132f8652d7d`
- 适配日期：2026-12-02
- 目标：最低 **iOS / iPadOS 16.0**，不把 16.4 当作整个 16 系列。保留新版系统已存在的功能与版本保护。
- 尚未创建 PR、签名或在 iOS 真机安装、运行本项目。

## 已做修改

1. **统一系统门槛**：XcodeGen 工程全局部署目标与 Swift Package 平台设为 16.0；App、Share、Widget 和测试继承同一目标。
2. **状态管理**：将 12 个 Observation 类迁移到 Combine `ObservableObject` / `@Published`；视图对应采用 `@StateObject`、`@ObservedObject`、`@EnvironmentObject`。保留原业务逻辑与模型存储。显式转发嵌套对象的更新，避免只更换宏导致下载进度、配音、设置、播放器或错误界面不刷新。
3. **界面兼容**：两参 `.onChange` 改为单参版本，原三处 `initial: true` 通过兼容修饰器保留；iOS 17 的空状态和符号动画有 16.0 回退；16.4 的 sheet 背景有 16.0–16.3 回退；无障碍播报使用 UIKit 兼容入口。
4. **录音与扩展**：iOS 16 使用 `AVAudioSession.requestRecordPermission` 申请麦克风权限，新系统保留原入口；Widget 对 iOS 17 背景 API 加可用性分支。没有删除共享扩展、小组件或 AppIntents。
5. **真实原生依赖**：统一 sherpa / OmniVoice / llama 的源码构建目标为 16.0；llama 固定源码脚本原默认 16.4，现从同一固定提交重编 device + simulator，而不是伪改预编译库的版本信息。两套 ggml 使用旧版 Accelerate ABI。增加真实 Mach-O、静态归档每个对象及 XCFramework 切片检查，发现最低系统高于 16.0 则停止构建。
6. **验证入口**：新增 Python 回归、Swift Combine 更新测试、Mac 一键无签名构建脚本、构建后 App / 扩展 / 框架的真实最低系统校验及 GitHub Actions 工作流。

没有改模型许可、RAM 门槛、联网目标、隐私选择、原有模型固定版本或产品页面结构。大型模型仍受设备内存、芯片与存储限制；**最低系统为 iOS 16.0 不代表每台 iOS 16 设备都能运行全部模型。**

## 本机实际验证

本机是 Alpine / iSH，没有 Swift、Xcode、iOS 模拟器或签名环境，不能完成 iOS 编译。

- 新增系统配置、观察生命周期和界面兼容检查：**9 项通过**。
- 原生构建 / Mach-O 校验器正反测试：**21 项通过**。
- 新增 App / 扩展 / 框架产物校验器正反测试：**5 项通过**。
- 结合上游原生宿主、签名工具和隐私清单定向检查：**45 项通过，1 项因本机环境限制排除（此前执行该项因环境问题失败）**。这 45 项包含上述 21 项；不重复计数后与另外 14 项合计 **59 项 Python 检查通过**。
- 该 1 项是对本地 Git 仓库执行共享 clone 的测试；本机是 shallow / partial clone，Git 服务端无法供应尚未取回的 promisor blob。没有修改此上游测试以伪造通过。
- 上述上游 Python 检查使用 `--noconftest` 隔离运行；没有安装或运行完整服务端测试环境，不能据此声称全仓库测试通过。
- Python 语法、Shell 语法与 `git diff --check` 检查通过。
- 另有 Swift tree-sitter 辅助解析，详见随包报告。它不是 Swift 编译器，不能验证类型、链接、隔离或 Apple API 的运行行为。
- 新增 `CombineObservationTests.swift` **尚未执行**；需在 Mac 运行 Swift 测试。

### 真实 ONNXRuntime 文件核验

实际下载并检查了上游固定 sherpa 脚本引用的 `onnxruntime-ios-static-xcframework-1.28.2.xcframework.zip`：

- 下载来源：`https://github.com/csukuangfj/onnxruntime-libs/releases/download/v1.28.2/onnxruntime-ios-static-xcframework-1.28.2.xcframework.zip`
- 归档大小：33,821,118 字节。
- 本次下载 SHA-256：`2c2299acbb461d26d4bac4bc85985d40e7c7177ed6072703ae0846d88b0b4599`
- 真机 arm64 静态对象最高 minOS：**13.0.0**。
- 模拟器 arm64 / x86_64 静态对象最高 minOS：**14.0.0**。

因此本次实际检查的 ONNXRuntime 归档未发现高于 16.0 的部署门槛。它没有作为二进制打入源码包；正式构建仍按上游下载校验流程执行。不要把该检查外推成整个 App 或所有推理引擎已经在 iOS 16 跑通。

## Mac 构建

使用**完整 Xcode 26 或更新版本**并安装 iOS SDK（不是仅 Command Line Tools），以及 Python 3、CMake、XcodeGen；项目仍使用 Swift 6。系统最低版本与编译 SDK 版本不同，不能用旧 SDK 16 编译此现代项目。

在源码根目录：

```sh
brew install xcodegen cmake
bash mobile/ios/scripts/build-ios16.sh
bash mobile/ios/scripts/check-swift.sh test
```

脚本会准备固定版本的原生依赖与资源、生成 Xcode 工程，使用 `IPHONEOS_DEPLOYMENT_TARGET=16.0` 编译无签名 Debug 和 Release，并校验实际生成的 App / 扩展 / 框架。首次原生编译可能耗时较长。可通过环境变量 `GITHUB_TOKEN` 提供只读 GitHub token，避免源码校验 API 被共享出口限流；不要把 token 写入源码。

成功时 Release App 位于：

```text
mobile/ios/.build-ios16/Build/Products/Release-iphoneos/VoiceStudio.app
```

这只是无签名 App，不等于已签名可直接安装的 IPA。GitHub Actions 会把它按 `Payload/VoiceStudio.app` 目录结构另打包为 `VoiceStudio-iOS16-UNSIGNED.ipa`，并上传 SHA-256。该 IPA 面向支持的 TrollStore 安装流程尝试；普通侧载仍需要符合设备能力的签名与描述文件。

### 没有 Mac

将完整源码放到**自己的 GitHub 仓库**并推送到 `ios16-compatibility-ipa` 分支，会自动触发 `iOS 16 compatibility build`。工作流使用 macOS 26 runner，构建并上传无签名 IPA、App 压缩包与实际 minOS 检查回执。私有仓库的 Actions 用量按账户规则计费。

### 签名安装

真实设备安装需自己的签名环境。按上游 `mobile/ios/README.md` 为 App、Share、Widget 设置自己拥有的 Bundle IDs、Team 和共享 App Group。上游还声明了 iOS 26 后台 GPU entitlement；只有配置了相应能力的签名配置才能携带该 entitlement，本次没有替你配置或承诺普通开发账号可用。

## 仍需通过的发布关卡

- Xcode 的 Swift 6 类型检查、并发隔离检查、Debug / Release 链接和扩展嵌入。
- 源码重编的 sherpa、llama、OmniVoice 的真实生成产物和 Metal / Accelerate 链接。
- iOS 16.0 最低版本真机安装、冷启动、首次同意 / 拒绝麦克风权限和录音回放。
- iOS 16.0、16.2、16.4+ 的模型下载、离线推理、主机配对、配音进度与错误恢复。
- Share、Widget 链接、快捷指令、前后台切换，以及较新 iOS 版本的回归。
- 不同 RAM 设备的模型可用范围与内存压力；保留上游模型兼容与许可提示。

在上述关卡实际完成前，应称为**iOS 16.0 源码适配候选版**，不应称为全 16 系列真机验证通过的正式版。
