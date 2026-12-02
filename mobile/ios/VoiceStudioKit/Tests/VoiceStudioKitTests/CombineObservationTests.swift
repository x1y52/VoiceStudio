import Combine
import Foundation
import Testing
@testable import VoiceStudioKit

@MainActor @Test func hostStateForwardsDubWorkflowObjectWillChange() {
    let defaults = UserDefaults(suiteName: "VoiceStudioCombine-\(UUID().uuidString)")!
    let dub = DubWorkflow(defaults: defaults)
    let host = HostState(dub: dub)
    var hostChanges = 0
    let observation = host.objectWillChange.sink { _ in hostChanges += 1 }

    dub.clear()

    #expect(hostChanges > 0)
    withExtendedLifetime(observation) {}
}

@MainActor @Test func contentReportDraftMutationsPublishObjectWillChange() {
    let client = ContentReportClient(baseURL: URL(string: "https://example.invalid")!)
    let reports = ContentReports(client: client, appVersion: "test")
    let subject = ContentReportSubject.computer(.speak, id: "result-1", engine: "test-engine", typedText: "hello")
    var changes = 0
    let observation = reports.objectWillChange.sink { _ in changes += 1 }

    var draft = reports.open(subject)
    let afterOpen = changes
    draft.reason = .other
    reports.update(draft, for: subject)

    #expect(afterOpen > 0)
    #expect(changes > afterOpen)
    withExtendedLifetime(observation) {}
}
