import Combine
import Foundation

/// The single lifetime for data and work belonging to a paired computer.
/// Views also use scopeID as their identity so selections, media, and capture
/// are discarded even when switching directly between two connected hosts.
@MainActor public final class HostState: ObservableObject {
    @Published public private(set) var host: String?
    @Published public private(set) var scopeID = UUID()
    @Published public var profiles: [Profile] = []
    @Published public var inventory: EngineInventory?
    @Published public var history: [HistoryItem] = []
    @Published public var dubHistory: [DubHistoryItem] = []
    @Published public private(set) var generation: Generation?
    public let dub: DubWorkflow
    private var tasks: [UUID: Task<Void, any Error>] = [:]
    private var dubObservation: AnyCancellable?
    public init(dub: DubWorkflow) {
        self.dub = dub
        dubObservation = dub.objectWillChange.sink { [weak self] _ in
            MainActor.assumeIsolated { self?.objectWillChange.send() }
        }
    }
    public func transition(to host: String?) {
        guard self.host != host || host == nil else { return }
        for task in tasks.values { task.cancel() }
        tasks.removeAll()
        self.host = host; scopeID = UUID()
        profiles = []; inventory = nil; history = []; dubHistory = []; generation = nil
        dub.scope(to: host)
    }
    public func run(_ work: @escaping @MainActor () async throws -> Void) async throws {
        let id = UUID()
        let scope = scopeID
        let task = Task { @MainActor in
            try Task.checkCancellation()
            guard scope == self.scopeID else { throw CancellationError() }
            try await work()
        }
        tasks[id] = task
        defer { tasks[id] = nil }
        try await withTaskCancellationHandler { try await task.value } onCancel: { task.cancel() }
    }
    public func generate(api: APIClient, text: String, profile: String, engine: String, language: String) async throws -> Generation {
        let scope = scopeID
        guard host == api.address.baseURL.absoluteString else { throw CancellationError() }
        let result = try await api.generate(text: text, profile: profile, engine: engine, language: language)
        try Task.checkCancellation()
        guard scope == scopeID else { throw CancellationError() }
        generation = result
        return result
    }
}
