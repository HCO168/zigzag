import Foundation

/// Off unless explicitly configured. Only the first regular space of a single
/// non-private browser window participates. The relay runs on this Mac.
@MainActor
final class LocalGroupSync {
    static let shared = LocalGroupSync()

    struct Group: Codable, Equatable {
        var id: String
        var name: String
        var collapsed: Bool
        var urls: [String]
    }

    struct Configuration: Codable {
        let token: String
        let names: [String]
    }

    private struct Request: Codable {
        var groups: [Group]
        var blocked: [String]
        var applied: [Group] = []
    }

    private struct Reply: Codable {
        var changes: [Group]
        var catalog: [Group]
    }

    private var catalog: [Group] = []

    func menu(for manager: TabManager) -> [MenuPanel.Entry] {
        guard !manager.isPrivate, Scripting.windows.count == 1,
              let space = Library.shared.spaces.first?.id, manager.currentSpaceID == space else { return [] }
        let open = Set(manager.groups(in: space).map { $0.name })
        return catalog.filter { !open.contains($0.name) }.map { group in
            .item(MenuPanel.Item(title: "\(group.name) (\(group.urls.count))", symbol: "rectangle.stack") { [weak manager] in
                guard let manager, !manager.isPrivate, Scripting.windows.count == 1,
                      Scripting.frontWindow?.tabManager === manager, manager.currentSpaceID == space,
                      Library.shared.spaces.first?.id == space, self.catalog.contains(group),
                      group.id.isEmpty, !manager.groups(in: space).contains(where: { $0.name == group.name }),
                      let id = manager.applyLocalGroup(group, in: space) else { return }
                self.enrolled.insert(id.uuidString)
                var ack = group
                ack.id = id.uuidString
                self.applied.append(ack)
                manager.setGroupOpen(id, true)
                if let tab = manager.tabs(inGroup: id).first { manager.select(tab) }
            })
        }
    }

    private var task: Task<Void, Never>?
    private var enrolled = Set<String>()
    private var applied: [Group] = []
    private let membershipFile = Paths.file("LocalGroupMembership.json")


    func start() {
        let file = Paths.file("LocalGroupSync.json")
        guard task == nil, FileManager.default.fileExists(atPath: file.path) else { return }
        if let data = try? Data(contentsOf: membershipFile),
           let ids = try? JSONDecoder().decode(Set<String>.self, from: data) { enrolled = ids }
        task = Task {
            while !Task.isCancelled {
                if let data = try? Data(contentsOf: file),
                   let config = try? JSONDecoder().decode(Configuration.self, from: data),
                   config.token.count == 64 {
                    await exchange(config)
                }
                try? await Task.sleep(for: .seconds(8))
            }
        }
    }

    nonisolated static func allowed(_ value: String) -> Bool {
        guard let url = URLComponents(string: value), url.scheme == "https",
              let host = url.host, !host.isEmpty, url.user == nil, url.password == nil,
              url.port == nil || url.port == 443, value.utf8.count <= 4096,
              !value.contains("\\"), !host.contains(":"),
              host.contains("."), !host.hasSuffix(".local"), !host.hasSuffix(".localhost"),
              host.last?.isNumber == false, !host.hasSuffix(".") else { return false }
        let decoded = (value.removingPercentEncoding ?? value).lowercased()
        return decoded.range(of: #"(?:[/?&#;=]|^)(?:[^/?&#=]*?(?:token|secret|password|signature|credential|api[_-]?key|ticket|sessionid|jwt)|code|key|sid|session|auth|oauth2?|login|signin|logout|signout|callback|reset|verify|sso|saml)(?:[/?&#;=]|$)"#, options: .regularExpression) == nil
    }

    private func snapshot(_ manager: TabManager, _ space: UUID, _ names: [String]) -> Request {
        var result = Request(groups: [], blocked: [])
        for group in manager.groups(in: space) {
            let id = group.id.uuidString
            guard names.contains("*") || names.contains(group.name) || enrolled.contains(id) else { continue }
            enrolled.insert(id)
            let tabs = manager.tabs(inGroup: group.id)
            let urls = tabs.compactMap { $0.url?.absoluteString }
            guard !urls.isEmpty, urls.count == tabs.count, urls.allSatisfy(Self.allowed),
                  tabs.allSatisfy({ !$0.isPrivate && $0.bookmarkID == nil && $0.parentID == nil &&
                      manager.split(for: $0) == nil && !$0.keepsToAIApps }) else {
                result.blocked.append(group.name)
                continue
            }
            result.groups.append(Group(id: id, name: group.name, collapsed: !group.isOpen, urls: urls))
        }
        return result
    }

    private func exchange(_ config: Configuration) async {
        let windows = Scripting.windows
        guard windows.count == 1, let manager = windows.first?.tabManager,
              !manager.isPrivate, let space = Library.shared.spaces.first?.id else { return }
        let prior = enrolled
        var before = snapshot(manager, space, config.names)
        before.applied = applied
        defer {
            if prior != enrolled, let data = try? JSONEncoder().encode(enrolled) {
                try? data.write(to: membershipFile, options: .atomic)
            }
        }
        var request = URLRequest(url: URL(string: "http://127.0.0.1:18649/zigzag")!, timeoutInterval: 4)
        request.httpMethod = "POST"
        request.setValue("Bearer " + config.token, forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpShouldHandleCookies = false
        do {
            request.httpBody = try JSONEncoder().encode(before)
            let (data, response) = try await session.data(for: request)
            guard (response as? HTTPURLResponse)?.statusCode == 200,
                  Scripting.windows.count == 1, Scripting.frontWindow?.tabManager === manager,
                  Library.shared.spaces.first?.id == space else { return }
            let reply = try JSONDecoder().decode(Reply.self, from: data)
            applied.removeFirst(before.applied.count)
            let now = snapshot(manager, space, config.names)
            guard before.groups == now.groups, before.blocked == now.blocked else { return }
            catalog = reply.catalog.filter { $0.id.isEmpty && !$0.urls.isEmpty && $0.urls.allSatisfy(Self.allowed) }
            for change in reply.changes {
                guard !change.urls.isEmpty, change.urls.count <= 100,
                      change.urls.allSatisfy(Self.allowed), !change.name.isEmpty,
                      !now.blocked.contains(change.name) else { continue }
                guard !change.id.isEmpty, now.groups.contains(where: { $0.id == change.id }) else { continue }
                if let id = manager.applyLocalGroup(change, in: space) {
                    enrolled.insert(id.uuidString)
                    var done = change
                    done.id = id.uuidString
                    applied.append(done)
                }
            }
        } catch { /* Relay offline: leave the browser unchanged and retry next time. */ }
    }

    private let noRedirect = NoRedirect()
    private lazy var session = URLSession(configuration: .ephemeral, delegate: noRedirect, delegateQueue: nil)
    private nonisolated final class NoRedirect: NSObject, URLSessionTaskDelegate {
        func urlSession(_ session: URLSession, task: URLSessionTask,
                        willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                        completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
            completionHandler(nil)
        }
    }
}
