import SwiftUI
@preconcurrency import AVFoundation

/// iOS 16 retains the same empty-state text and symbol without depending on
/// ContentUnavailableView. Newer systems keep their native presentation.
struct StudioUnavailableView<Heading: View, Detail: View>: View {
    let heading: Heading
    let detail: Detail

    init(@ViewBuilder label: () -> Heading, @ViewBuilder description: () -> Detail) {
        heading = label(); detail = description()
    }

    @ViewBuilder var body: some View {
        if #available(iOS 17.0, *) {
            ContentUnavailableView { heading } description: { detail }
        } else {
            VStack(spacing: 12) {
                heading.labelStyle(StudioEmptyLabelStyle())
                detail.font(.subheadline).foregroundStyle(.secondary)
            }
            .multilineTextAlignment(.center)
            .frame(maxWidth: .infinity)
            .padding()
        }
    }
}

private struct StudioEmptyLabelStyle: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        VStack(spacing: 12) {
            configuration.icon.font(.system(size: 48)).foregroundStyle(.secondary)
                .accessibilityHidden(true)
            configuration.title.font(.title3.bold())
        }
    }
}

extension View {
    /// Matches the existing initial:true uses, which ignore the previous value.
    func studioOnChange<Value: Equatable>(of value: Value, initial: Bool = false, perform action: @escaping (Value) -> Void) -> some View {
        onChange(of: value, perform: action).onAppear {
            if initial { action(value) }
        }
    }

    @ViewBuilder func studioPresentationBackground(_ color: Color) -> some View {
        if #available(iOS 16.4, *) { presentationBackground(color) }
        else { background(color.ignoresSafeArea()) }
    }

    @ViewBuilder func studioPulse(isActive: Bool) -> some View {
        if #available(iOS 17.0, *) { symbolEffect(.pulse, isActive: isActive) }
        else { self }
    }

    @ViewBuilder func studioBounce<Value: Equatable>(value: Value) -> some View {
        if #available(iOS 17.0, *) { symbolEffect(.bounce, value: value) }
        else { self }
    }

    @ViewBuilder func studioSymbolReplace() -> some View {
        if #available(iOS 17.0, *) { contentTransition(.symbolEffect(.replace)) }
        else { self }
    }

    @ViewBuilder func studioVariableColor(isActive: Bool) -> some View {
        if #available(iOS 17.0, *) {
            symbolEffect(.variableColor.iterative.reversing, isActive: isActive)
        } else { self }
    }
}

@MainActor enum StudioMicrophonePermission {
    static func request() async -> Bool {
        if #available(iOS 17.0, *) {
            return await AVAudioApplication.requestRecordPermission()
        }
        return await withCheckedContinuation { continuation in
            AVAudioSession.sharedInstance().requestRecordPermission { allowed in
                continuation.resume(returning: allowed)
            }
        }
    }
}
