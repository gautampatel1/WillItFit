import SwiftUI
import UIKit
import UserNotifications

/// One request for an answer. The same ticket is used by the screen that is waiting and by the background wait,
/// so whichever hears first records the answer and the other is ignored.
struct Ticket: Codable {
    var id: String
    var route: String
    var routeName: String
    var itemId: String
    var itemName: String
    var notify: Bool
}

struct PendingAnswer: Codable {
    var ticket: Ticket
    var result: FitResult
    var date: Date
}

/// Keeps waiting for an answer after the app is closed. iPhone runs this kind of download outside the app,
/// then wakes the app for a moment when it finishes, which is when the notification is shown.
/// It stops only if the person swipes the app away in the app switcher, or the computer cannot be reached.
final class BackgroundWaiter: NSObject, URLSessionDownloadDelegate {
    static let shared = BackgroundWaiter()
    var finishEvents: (() -> Void)?

    private lazy var session: URLSession = {
        let c = URLSessionConfiguration.background(withIdentifier: "com.willitfit.wait")
        c.timeoutIntervalForRequest = 600; c.timeoutIntervalForResource = 900
        c.sessionSendsLaunchEvents = true; c.isDiscretionary = false
        return URLSession(configuration: c, delegate: self, delegateQueue: nil)
    }()

    static var pendingDir: URL {
        let d = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("pending")
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true); return d
    }

    func wake() { _ = session }          // reconnect to waits that were running when the app was last closed

    func start(_ ticket: Ticket, server: String) {
        guard let url = Uploader.url(server, "/api/capture/wait", ["id": ticket.route, "item": ticket.itemId]),
              let data = try? JSONEncoder().encode(ticket), let text = String(data: data, encoding: .utf8) else { return }
        let task = session.downloadTask(with: url); task.taskDescription = text; task.resume()
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didFinishDownloadingTo location: URL) {
        guard let text = downloadTask.taskDescription, let ticket = try? JSONDecoder().decode(Ticket.self, from: Data(text.utf8)),
              let data = try? Data(contentsOf: location), let reply = try? JSONDecoder().decode(StatusReply.self, from: data),
              reply.state == "done", let result = reply.result else { return }
        let pending = PendingAnswer(ticket: ticket, result: result, date: Date())
        if let out = try? JSONEncoder().encode(pending) { try? out.write(to: Self.pendingDir.appendingPathComponent(ticket.id + ".json"), options: .atomic) }
        DispatchQueue.main.async {
            if ticket.notify && UIApplication.shared.applicationState != .active {          // if the app is open, the answer is already on screen
                Notifier.answerReady(item: ticket.itemName, route: ticket.routeName, headline: result.headline)
            }
            NotificationCenter.default.post(name: .answerArrived, object: nil)
        }
    }

    func urlSessionDidFinishEvents(forBackgroundURLSession session: URLSession) {
        DispatchQueue.main.async { self.finishEvents?(); self.finishEvents = nil }
    }
}

extension Notification.Name { static let answerArrived = Notification.Name("willitfit.answerArrived") }

final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    func application(_ application: UIApplication, didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        BackgroundWaiter.shared.wake()
        // screen titles in the same rounded, heavy lettering as the logo
        if let d = UIFont.systemFont(ofSize: 34, weight: .heavy).fontDescriptor.withDesign(.rounded) {
            UINavigationBar.appearance().largeTitleTextAttributes = [.font: UIFont(descriptor: d, size: 34), .foregroundColor: UIColor(Brand.teal)]
        }
        return true
    }

    func application(_ application: UIApplication, handleEventsForBackgroundURLSession identifier: String, completionHandler: @escaping () -> Void) {
        BackgroundWaiter.shared.finishEvents = completionHandler
        BackgroundWaiter.shared.wake()
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification) async -> UNNotificationPresentationOptions { [.banner, .sound] }
}
