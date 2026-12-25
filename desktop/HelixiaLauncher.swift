import AppKit

/// Lanceur Bureau Helixia : ouvre l'application dans le navigateur par défaut
/// (caméra / biométrie et PWA disponibles avec les autorisations du navigateur).
final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.accessory)
        if let url = URL(string: "https://helixia-app.onrender.com") {
            NSWorkspace.shared.open(url)
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) {
            NSApp.terminate(nil)
        }
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.run()
