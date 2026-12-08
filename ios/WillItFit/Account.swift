import SwiftUI
import UserNotifications

enum Notifier {
    /// Asks iPhone for permission to show notifications. Returns whether the person allowed it.
    static func ask() async -> Bool {
        (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge])) ?? false
    }

    static func allowed() async -> Bool {
        let s = await UNUserNotificationCenter.current().notificationSettings()
        return s.authorizationStatus == .authorized || s.authorizationStatus == .provisional
    }

    /// Shown if the person has left the app while an answer was being worked out.
    static func answerReady(item: String, route: String, headline: String) {
        let c = UNMutableNotificationContent(); c.title = "\(item): \(headline)"; c.body = "Your answer for \(route) is ready."; c.sound = .default
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: UUID().uuidString, content: c, trigger: UNTimeIntervalNotificationTrigger(timeInterval: 1, repeats: false)))
    }
}

struct Plan: Identifiable {
    let id: String, name: String, price: String, points: [String]
    /// Sample plans and prices for the demonstration. Nothing is charged.
    static let all = [
        Plan(id: "free", name: "Free", price: "$0", points: ["Check items against doors you know the size of", "Camera tape measure and truck check", "3 filmed-route checks a month"]),
        Plan(id: "plus", name: "Plus", price: "$4.99 a month", points: ["Unlimited filmed-route checks", "Whole move-in plans across several homes", "Answers kept in your history"]),
    ]
}

/// Name, email, how we may contact them, and the plan. Used for sign-up and for editing later.
struct AccountForm: View {
    @Binding var account: Account
    @State private var notifyOn = false

    var body: some View {
        Section {
            TextField("Your name", text: $account.name).textContentType(.name)
            TextField("Email address", text: $account.email).textContentType(.emailAddress).keyboardType(.emailAddress).textInputAutocapitalization(.never).autocorrectionDisabled()
        } header: { Text("About you") } footer: { Text("Kept on this phone for now. WillItFit has no account server yet, so there is no password and nothing is sent anywhere.") }
        Section {
            Toggle("Tell me when an answer is ready", isOn: $account.notifyResults)
                .onChange(of: account.notifyResults) { _, on in if on { Task { let ok = await Notifier.ask(); if !ok { account.notifyResults = false } } } }
            Toggle("Moving tips and product news by email", isOn: $account.emailTips)
            Toggle("Offers from WillItFit by email", isOn: $account.emailOffers)
        } header: { Text("Notifications and messages") } footer: { Text("If the first switch turns itself off, notifications are blocked for WillItFit in the iPhone's Settings.") }
    }
}

struct PlanPicker: View {
    @Binding var plan: String
    var body: some View {
        VStack(spacing: 12) {
            ForEach(Plan.all) { p in
                Button { plan = p.id } label: {
                    VStack(alignment: .leading, spacing: 8) {
                        HStack {
                            Text(p.name).font(.headline)
                            Spacer()
                            Text(p.price).font(.subheadline.weight(.semibold))
                            Image(systemName: plan == p.id ? "checkmark.circle.fill" : "circle").foregroundStyle(plan == p.id ? Brand.teal : .secondary)
                        }
                        ForEach(p.points, id: \.self) { Label($0, systemImage: "checkmark").font(.footnote).foregroundStyle(.secondary) }
                    }
                    .padding(14).frame(maxWidth: .infinity, alignment: .leading).background(Color(.secondarySystemGroupedBackground))
                    .overlay(RoundedRectangle(cornerRadius: 12).stroke(plan == p.id ? Brand.teal : Color(.separator), lineWidth: plan == p.id ? 2 : 1)).clipShape(RoundedRectangle(cornerRadius: 16))
                }
                .buttonStyle(.plain)
            }
            Text("Demonstration only: choosing Plus takes no payment and nothing is locked yet. The plans and prices are examples.").font(.caption).foregroundStyle(.secondary)
        }
    }
}

/// The first-run screens: welcome, sign up, notifications and messages, plan.
struct OnboardingView: View {
    @EnvironmentObject var store: Store
    @State private var step = 0
    @State private var account = Account()

    private var emailOK: Bool { account.email.contains("@") && account.email.contains(".") && !account.email.contains(" ") }

    var body: some View {
        NavigationStack {
            Group {
                if step == 0 {
                    VStack(spacing: 22) {
                        Spacer()
                        Image("LogoMark").resizable().scaledToFit().frame(width: 96, height: 96).accessibilityHidden(true)
                        Wordmark(size: 34)
                        Text("Find out whether it will get through the door before you carry it.").font(.title3).multilineTextAlignment(.center).foregroundStyle(.secondary)
                        VStack(alignment: .leading, spacing: 12) {
                            Label("Add the item from a shop screenshot", systemImage: "photo.on.rectangle")
                            Label("Walk the way in while the app films", systemImage: "video.fill")
                            Label("Get a clear answer, with the tight spots", systemImage: "checkmark.seal.fill")
                        }.font(.subheadline).foregroundStyle(Brand.teal)
                        Spacer()
                        Button("Get started") { step = 1 }.buttonStyle(BigButton())
                        Button("Skip for now") { store.lib.welcomed = true }.font(.footnote).foregroundStyle(.secondary)
                    }.padding(24)
                } else if step == 1 {
                    Form {
                        AccountForm(account: $account)
                        Section { Button("Continue") { step = 2 }.disabled(account.name.trimmingCharacters(in: .whitespaces).isEmpty || !emailOK) }
                    }.navigationTitle("Sign up")
                } else {
                    ScrollView {
                        VStack(alignment: .leading, spacing: 16) {
                            PlanPicker(plan: $account.plan)
                            Button(account.plan == "plus" ? "Start Plus" : "Continue with Free") { store.lib.account = account; store.lib.welcomed = true }.buttonStyle(BigButton())
                        }.padding(16)
                    }.navigationTitle("Choose a plan")
                }
            }
            .background(Color(.systemGroupedBackground))
            .toolbar { if step > 0 { ToolbarItem(placement: .cancellationAction) { Button("Back") { step -= 1 } } } }
            .task { if account.notifyResults { let ok = await Notifier.allowed(); if !ok { account.notifyResults = false } } }
        }
        .interactiveDismissDisabled()
    }
}

/// Reached from the gear: the account, the plan, units and the computer's address.
struct AccountView: View {
    @EnvironmentObject var store: Store
    @State private var draft = Account()
    @State private var loaded = false

    var body: some View {
        Form {
            AccountForm(account: $draft)
            Section("Plan") { PlanPicker(plan: $draft.plan).listRowInsets(EdgeInsets(top: 12, leading: 12, bottom: 12, trailing: 12)) }
            if store.lib.account != nil {
                Section { Button("Sign out and remove my details", role: .destructive) { store.lib.account = nil; draft = Account() } } footer: { Text("Your items, places and history stay on this phone.") }
            }
        }
        .navigationTitle(store.lib.account == nil ? "Sign up" : "Your account").navigationBarTitleDisplayMode(.inline)
        .onAppear { if !loaded { draft = store.lib.account ?? Account(); loaded = true } }
        .onChange(of: draft) { _, new in if !new.name.isEmpty && new.email.contains("@") { store.lib.account = new } }
    }
}
