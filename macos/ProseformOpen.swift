import AppKit
import Darwin
import WebKit
import Security
import OSLog

// Public, local-only native shell. The public Python backend owns all writing
// storage and authentication. No private profile, credentials, cloud provider,
// model process, or arbitrary shell command is available to this wrapper.
private let origin = "http://127.0.0.1:8794"
private let appName = "Proseform Open"
private let nativeLog = Logger(subsystem: "app.proseform.open", category: "startup")

private func randomCapability() -> String? {
    var bytes = [UInt8](repeating: 0, count: 32)
    guard SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes) == errSecSuccess else { return nil }
    return Data(bytes).base64EncodedString()
        .replacingOccurrences(of: "+", with: "-")
        .replacingOccurrences(of: "/", with: "_")
        .replacingOccurrences(of: "=", with: "")
}

private func uuidFromHex(_ text: String) -> UUID? {
    guard text.count == 32, text.range(of: "^[0-9a-f]{32}$", options: .regularExpression) != nil,
          text != String(repeating: "0", count: 32) else { return nil }
    let parts = [8, 4, 4, 4, 12]
    var start = text.startIndex
    let pieces = parts.map { count -> String in
        let end = text.index(start, offsetBy: count)
        defer { start = end }
        return String(text[start..<end])
    }
    return UUID(uuidString: pieces.joined(separator: "-"))
}

private func isLoopback(_ url: URL) -> Bool {
    url.scheme == "http" && url.host == "127.0.0.1" && url.port == 8794
        && url.user == nil && url.password == nil
}

private func isLocalBlob(_ url: URL) -> Bool {
    url.scheme == "blob" && url.absoluteString.hasPrefix("blob:" + origin + "/")
}

@MainActor
final class OpenDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    private var window: NSWindow?
    private var webView: WKWebView?
    private var statusLabel: NSTextField?
    private var backend: Process?
    private var leaseWriter: FileHandle?
    private var backendOutput: FileHandle?
    private var backendErrors: FileHandle?
    private var startupBuffer = Data()
    private var capability: String?
    private var ready = false
    private var pageReady = false
    private var quitting = false
    private var stoppingBackend = false
    private var startupFailed = false
    private var activeDownloads = Set<ObjectIdentifier>()

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        configureMenu()
        let view = NSView(frame: NSRect(x: 0, y: 0, width: 1100, height: 760))
        let status = NSTextField(labelWithString: "Opening your local writing workspace…")
        status.font = NSFont.systemFont(ofSize: 17, weight: .semibold)
        status.alignment = .center
        status.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(status)
        NSLayoutConstraint.activate([
            status.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            status.centerYAnchor.constraint(equalTo: view.centerYAnchor),
            status.widthAnchor.constraint(lessThanOrEqualTo: view.widthAnchor, constant: -48),
        ])
        statusLabel = status
        let shell = NSWindow(contentRect: view.frame, styleMask: [.titled, .closable, .miniaturizable, .resizable],
                             backing: .buffered, defer: false)
        shell.title = appName
        shell.minSize = NSSize(width: 760, height: 520)
        shell.contentView = view
        shell.delegate = self
        shell.center()
        shell.makeKeyAndOrderFront(nil)
        window = shell
        NSApp.activate(ignoringOtherApps: true)
        launchBackend()
    }

    private func configureMenu() {
        let bar = NSMenu()
        let applicationItem = NSMenuItem()
        let application = NSMenu(title: appName)
        application.addItem(withTitle: "Quit " + appName, action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        applicationItem.submenu = application
        bar.addItem(applicationItem)

        let fileItem = NSMenuItem()
        let file = NSMenu(title: "File")
        for (title, selector, key) in [
            ("New Draft", #selector(newDraft(_:)), "n"),
            ("Save", #selector(saveDraft(_:)), "s"),
            ("Export Word Document…", #selector(exportDraft(_:)), ""),
            ("Versions…", #selector(showVersions(_:)), ""),
            ("Library", #selector(showLibrary(_:)), ""),
        ] {
            let item = file.addItem(withTitle: title, action: selector, keyEquivalent: key)
            item.target = self
        }
        file.addItem(.separator())
        file.addItem(withTitle: "Close Window", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        fileItem.submenu = file
        bar.addItem(fileItem)

        let editItem = NSMenuItem()
        let edit = NSMenu(title: "Edit")
        let undo = edit.addItem(withTitle: "Undo", action: #selector(undoEdit(_:)), keyEquivalent: "z")
        undo.target = self
        let redo = edit.addItem(withTitle: "Redo", action: #selector(redoEdit(_:)), keyEquivalent: "z")
        redo.keyEquivalentModifierMask = [.command, .shift]
        redo.target = self
        edit.addItem(.separator())
        for (title, selector, key) in [
            ("Cut", #selector(NSText.cut(_:)), "x"),
            ("Copy", #selector(NSText.copy(_:)), "c"),
            ("Paste", #selector(NSText.paste(_:)), "v"),
            ("Select All", #selector(NSText.selectAll(_:)), "a"),
        ] {
            edit.addItem(withTitle: title, action: selector, keyEquivalent: key)
        }
        editItem.submenu = edit
        bar.addItem(editItem)
        NSApp.mainMenu = bar
    }

    private func launchBackend() {
        guard let token = randomCapability(), token.count == 43,
              let executable = Bundle.main.url(forResource: "proseform-open-backend", withExtension: nil),
              FileManager.default.isExecutableFile(atPath: executable.path) else {
            failStartup("The bundled local writing service is missing or could not be prepared.")
            return
        }
        capability = token
        let lease = Pipe()
        // Foundation dup2s the anonymous read endpoint to child stdin. Keep
        // both original endpoints close-on-exec so no helper or bootloader
        // inherits the writer that represents this host's lifetime.
        for descriptor in [lease.fileHandleForReading.fileDescriptor, lease.fileHandleForWriting.fileDescriptor] {
            guard fcntl(descriptor, F_SETFD, FD_CLOEXEC) >= 0 else {
                failStartup("Could not create the private host lifetime channel.")
                return
            }
        }
        let output = Pipe()
        let errors = Pipe()
        let command = Process()
        command.executableURL = executable
        command.arguments = ["--native-parent-fd", "0"]
        command.currentDirectoryURL = executable.deletingLastPathComponent()
        // Do not pass arbitrary owner environment, API keys, proxy settings, or
        // Python overrides to the bundled public backend.
        command.environment = [
            "HOME": FileManager.default.homeDirectoryForCurrentUser.path,
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "TMPDIR": NSTemporaryDirectory(),
            "LANG": "en_US.UTF-8"
        ]
        command.standardInput = lease
        command.standardOutput = output
        command.standardError = errors
        backend = command
        leaseWriter = lease.fileHandleForWriting
        backendOutput = output.fileHandleForReading
        backendErrors = errors.fileHandleForReading
        output.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            if data.isEmpty { handle.readabilityHandler = nil; return }
            DispatchQueue.main.async { self?.consumeStartup(data) }
        }
        // Drain ordinary backend diagnostics without logging or exposing any
        // input strings, paths, request details, or capability.
        errors.fileHandleForReading.readabilityHandler = { handle in
            if handle.availableData.isEmpty { handle.readabilityHandler = nil }
        }
        command.terminationHandler = { [weak self] process in
            let success = process.terminationReason == .exit && process.terminationStatus == 0
            DispatchQueue.main.async { self?.backendExited(success: success) }
        }
        do {
            try command.run()
            try? lease.fileHandleForReading.close()
            try lease.fileHandleForWriting.write(contentsOf: Data("PFPUBLIC1 \(token)\n".utf8))
        } catch {
            closeLease()
            if !command.isRunning { backend = nil }
            failStartup("The local writing service could not be started.")
            return
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 35) { [weak self] in
            guard let self, !self.ready, !self.quitting, !self.startupFailed else { return }
            self.closeLease()
            self.failStartup("The local writing service did not become ready. Another Open session or a port conflict may need attention.")
        }
    }

    private func consumeStartup(_ chunk: Data) {
        guard !ready, !startupFailed, !quitting else { return }
        if startupBuffer.count + chunk.count > 4096 {
            closeLease()
            failStartup("The local writing service returned an unexpected startup response.")
            return
        }
        startupBuffer.append(chunk)
        guard let newline = startupBuffer.firstIndex(of: 10) else { return }
        let line = String(decoding: startupBuffer[..<newline], as: UTF8.self)
        startupBuffer.removeAll()
        let parts = line.split(separator: " ")
        guard parts.count == 3, parts[0] == "PROSEFORM_READY",
              parts[1] == Substring(origin + "/"), let id = uuidFromHex(String(parts[2])),
              let token = capability else {
            closeLease()
            failStartup("The local writing service returned an invalid workspace identity.")
            return
        }
        ready = true
        openEditor(profileID: id, token: token)
        capability = nil
    }

    private func openEditor(profileID: UUID, token: String) {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = WKWebsiteDataStore(forIdentifier: profileID)
        config.writingToolsBehavior = .none
        config.preferences.javaScriptCanOpenWindowsAutomatically = false
        config.mediaTypesRequiringUserActionForPlayback = .all
        let encoded = (try? JSONSerialization.data(withJSONObject: [token]))
            .flatMap { String(data: $0, encoding: .utf8) }
        guard let literal = encoded else { closeLease(); failStartup("Could not prepare the local browser session."); return }
        let script = """
        (() => {
          if (window.top !== window || location.origin !== '\(origin)') return;
          sessionStorage.setItem('proseform-public-session', \(literal)[0]);
          window.__PROSEFORM_NATIVE__ = true;
          window.__PROSEFORM_NATIVE_SECURE__ = true;
        })();
        """
        config.userContentController.addUserScript(WKUserScript(source: script,
                         injectionTime: .atDocumentStart, forMainFrameOnly: true))
        let editor = WKWebView(frame: window?.contentView?.bounds ?? .zero, configuration: config)
        guard editor.configuration.websiteDataStore.identifier == profileID,
              editor.configuration.writingToolsBehavior == .none else {
            closeLease()
            failStartup("The dedicated local browser store could not be verified.")
            return
        }
        editor.navigationDelegate = self
        editor.uiDelegate = self
        editor.allowsBackForwardNavigationGestures = false
        webView = editor
        window?.contentView = editor
        editor.load(URLRequest(url: URL(string: origin + "/")!))
        // Fixed diagnostic marker contains no profile, path, capability or writing.
        nativeLog.notice("OPEN_NATIVE_WINDOW_READY: dedicated store and native local privacy configuration verified")
    }

    private func failStartup(_ message: String) {
        if startupFailed { return }
        startupFailed = true
        statusLabel?.stringValue = "Proseform Open could not start."
        nativeLog.error("OPEN_NATIVE_STARTUP_REFUSED")
        let alert = NSAlert()
        alert.messageText = "Proseform Open could not open"
        alert.informativeText = message + "\nExisting local files were not replaced. Close any other Open session normally, then retry."
        alert.alertStyle = .warning
        alert.addButton(withTitle: "OK")
        if let window { alert.beginSheetModal(for: window) } else { alert.runModal() }
    }

    private func closeLease() {
        if let writer = leaseWriter { try? writer.close(); leaseWriter = nil }
    }

    private func backendExited(success: Bool) {
        closeLease()
        backendOutput?.readabilityHandler = nil
        backendErrors?.readabilityHandler = nil
        backendOutput = nil
        backendErrors = nil
        backend = nil
        if stoppingBackend {
            nativeLog.notice("OPEN_NATIVE_BACKEND_STOPPED")
            finishQuit(archiveConfirmed: success)
            return
        }
        if startupFailed { return }
        if !ready { failStartup("The local writing service refused startup."); return }
        pageReady = false
        nativeLog.error("OPEN_NATIVE_BACKEND_EXITED")
        if !quitting {
            let alert = NSAlert()
            alert.messageText = "The local writing service stopped"
            alert.informativeText = "Keep this window open if you have unsaved writing. Copy it somewhere safe or use the available recovery controls before reopening."
            alert.alertStyle = .warning
            alert.addButton(withTitle: "OK")
            if let window { alert.beginSheetModal(for: window) }
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func windowShouldClose(_ sender: NSWindow) -> Bool {
        NSApp.terminate(nil)
        return false
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if quitting { return .terminateLater }
        quitting = true
        if !activeDownloads.isEmpty {
            quitting = false
            showKeepOpen("Wait for the current Word export to finish before closing.")
            return .terminateCancel
        }
        guard let editor = webView else {
            beginBackendStop()
            return .terminateLater
        }
        if backend == nil {
            let warning = NSAlert()
            warning.messageText = "Save could not be confirmed"
            warning.informativeText = "The local writing service has stopped. Keep the window open to copy unsaved text. Quit only if you have preserved your work."
            warning.alertStyle = .warning
            warning.addButton(withTitle: "Keep Open")
            warning.addButton(withTitle: "Quit Anyway")
            if let window {
                warning.beginSheetModal(for: window) { [weak self] result in
                    guard let self else { return }
                    if result == .alertSecondButtonReturn { self.beginBackendStop() }
                    else { self.quitting = false; NSApp.reply(toApplicationShouldTerminate: false) }
                }
            } else { quitting = false; return .terminateCancel }
            return .terminateLater
        }
        guard pageReady else {
            // A failed local bootstrap must not trap the user in an app that
            // cannot finish opening. Ask explicitly instead of assuming save.
            let warning = NSAlert()
            warning.messageText = "Workspace not ready"
            warning.informativeText = "The writing workspace has not confirmed that it is ready. If any writing was visible, keep it open and preserve your work. Quit only if you have no unsaved work."
            warning.alertStyle = .warning
            warning.addButton(withTitle: "Keep Open")
            warning.addButton(withTitle: "Quit")
            if let window, window.attachedSheet == nil {
                warning.beginSheetModal(for: window) { [weak self] result in
                    guard let self else { return }
                    if result == .alertSecondButtonReturn { self.beginBackendStop() }
                    else { self.quitting = false; NSApp.reply(toApplicationShouldTerminate: false) }
                }
                return .terminateLater
            }
            quitting = false
            return .terminateCancel
        }
        editor.callAsyncJavaScript(
            "return await window.__PROSEFORM_NATIVE_PREPARE_CLOSE__?.() === true;",
            arguments: [:], in: nil, in: .page
        ) { [weak self] result in
            guard let self else { return }
            DispatchQueue.main.async {
                switch result {
                case .success(let value) where (value as? Bool) == true:
                    self.beginBackendStop()
                default:
                    self.quitting = false
                    self.webView?.evaluateJavaScript("window.__PROSEFORM_NATIVE_CANCEL_CLOSE__?.()")
                    self.showKeepOpen("Finish saving or resolve the open recovery or planning edit before closing. Your window remains open.")
                    NSApp.reply(toApplicationShouldTerminate: false)
                }
            }
        }
        return .terminateLater
    }

    private func showKeepOpen(_ message: String) {
        let alert = NSAlert()
        alert.messageText = "Keep Proseform Open"
        alert.informativeText = message
        alert.addButton(withTitle: "OK")
        if let window, window.attachedSheet == nil { alert.beginSheetModal(for: window) }
    }

    private func beginBackendStop() {
        stoppingBackend = true
        closeLease()
        guard backend != nil else {
            DispatchQueue.main.async { self.finishQuit(archiveConfirmed: false) }
            return
        }
        // EOF now requests orderly archive completion. Never signal a bare
        // PID or terminate another user's model/server. A long archive can
        // continue; the app stays open until its own child reports exit.
        DispatchQueue.main.asyncAfter(deadline: .now() + 120) { [weak self] in
            guard let self, self.stoppingBackend, self.backend != nil else { return }
            self.showKeepOpen("The local archive is still finishing. Proseform will close when its writing service stops; do not force-quit if you can wait.")
        }
    }

    private func finishQuit(archiveConfirmed: Bool) {
        guard quitting else { return }
        if !archiveConfirmed && ready {
            let warning = NSAlert()
            warning.messageText = "Local archive not confirmed"
            warning.informativeText = "Saved writing remains in the public workspace. Check its Backups folder before relying on the latest recovery archive."
            warning.alertStyle = .warning
            warning.addButton(withTitle: "OK")
            if let window {
                warning.beginSheetModal(for: window) { _ in NSApp.reply(toApplicationShouldTerminate: true) }
                return
            }
        }
        NSApp.reply(toApplicationShouldTerminate: true)
    }

    // Only the approved local origin and its own Word-download blobs may be
    // navigated/downloaded. External URLs, file navigation and popups are denied.
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else { decisionHandler(.cancel); return }
        if isLocalBlob(url) && navigationAction.shouldPerformDownload { decisionHandler(.download); return }
        if isLoopback(url) {
            decisionHandler(navigationAction.shouldPerformDownload ? .download : .allow)
            return
        }
        decisionHandler(url.absoluteString == "about:blank" ? .allow : .cancel)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        guard let url = navigationResponse.response.url, isLoopback(url) || isLocalBlob(url) else {
            decisionHandler(.cancel); return
        }
        decisionHandler(navigationResponse.canShowMIMEType ? .allow : .download)
    }

    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        pageReady = false
    }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        reportEditorFailure(error)
    }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        reportEditorFailure(error)
    }
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        pageReady = false
        if !quitting && !startupFailed { showKeepOpen("The local editor stopped responding. Preserve any unsaved work before reopening.") }
    }
    private func reportEditorFailure(_ error: Error) {
        if (error as NSError).code == NSURLErrorCancelled { return }
        pageReady = false
        if !quitting && !startupFailed { showKeepOpen("The local editor did not finish opening. Keep the workspace files intact and try reopening.") }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        webView.evaluateJavaScript("typeof window.__PROSEFORM_NATIVE_PREPARE_CLOSE__ === 'function'") { [weak self] value, _ in
            if (value as? Bool) == true {
                self?.pageReady = true
                nativeLog.notice("OPEN_NATIVE_EDITOR_READY")
            } else {
                // The first local bootstrap document loads the authenticated
                // editor asynchronously; poll only this known in-app flag.
                self?.checkEditorReady(attempt: 0)
            }
        }
    }

    private func checkEditorReady(attempt: Int) {
        guard ready, !startupFailed, !pageReady, !quitting, let editor = webView else { return }
        if attempt >= 40 {
            showKeepOpen("The local editor did not report that it is ready. You may keep it open or quit if no writing needs saving.")
            return
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { [weak self] in
            guard let self else { return }
            editor.evaluateJavaScript("typeof window.__PROSEFORM_NATIVE_PREPARE_CLOSE__ === 'function'") { value, _ in
                if (value as? Bool) == true {
                    self.pageReady = true
                    nativeLog.notice("OPEN_NATIVE_EDITOR_READY")
                } else { self.checkEditorReady(attempt: attempt + 1) }
            }
        }
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? { nil }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard let window, frame.isMainFrame, frame.request.url.map(isLoopback) == true else { completionHandler(nil); return }
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.beginSheetModal(for: window) { result in completionHandler(result == .OK ? panel.urls : nil) }
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        activeDownloads.insert(ObjectIdentifier(download)); download.delegate = self
    }
    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        activeDownloads.insert(ObjectIdentifier(download)); download.delegate = self
    }
    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        guard let window else { activeDownloads.remove(ObjectIdentifier(download)); completionHandler(nil); return }
        let panel = NSSavePanel()
        panel.canCreateDirectories = true
        panel.nameFieldStringValue = URL(fileURLWithPath: suggestedFilename).lastPathComponent
        panel.beginSheetModal(for: window) { [weak self] result in
            if result != .OK { self?.activeDownloads.remove(ObjectIdentifier(download)) }
            completionHandler(result == .OK ? panel.url : nil)
        }
    }
    func downloadDidFinish(_ download: WKDownload) { activeDownloads.remove(ObjectIdentifier(download)) }
    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        activeDownloads.remove(ObjectIdentifier(download))
        showKeepOpen("The Word download did not finish. Your saved draft remains in the workspace.")
    }

    private func menuAction(_ action: String) {
        guard pageReady, !quitting else { return }
        // All values are fixed in this file, never user-provided JavaScript.
        webView?.evaluateJavaScript("window.__PROSEFORM_MENU_ACTION__?.('\(action)')")
    }
    @objc private func newDraft(_ sender: Any?) { menuAction("new") }
    @objc private func saveDraft(_ sender: Any?) { menuAction("save") }
    @objc private func exportDraft(_ sender: Any?) { menuAction("export") }
    @objc private func showVersions(_ sender: Any?) { menuAction("versions") }
    @objc private func showLibrary(_ sender: Any?) { menuAction("docs") }
    @objc private func undoEdit(_ sender: Any?) { editHistory("undo") }
    @objc private func redoEdit(_ sender: Any?) { editHistory("redo") }
    private func editHistory(_ action: String) {
        guard pageReady, !quitting else { return }
        webView?.evaluateJavaScript("""
        (() => {
          if (document.activeElement?.matches('input,textarea,select') && document.activeElement?.id !== 'editor') {
            document.execCommand('\(action)');
          } else { document.getElementById('\(action)')?.click(); }
        })();
        """)
    }
}

@main
struct ProseformOpen {
    @MainActor static func main() {
        let application = NSApplication.shared
        let delegate = OpenDelegate()
        application.delegate = delegate
        withExtendedLifetime(delegate) { application.run() }
    }
}
