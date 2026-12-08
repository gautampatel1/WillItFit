import SwiftUI
import UIKit

enum Brand {
    private static func dyn(_ light: (CGFloat, CGFloat, CGFloat), _ dark: (CGFloat, CGFloat, CGFloat), _ alphaLight: CGFloat = 1, _ alphaDark: CGFloat = 1) -> Color {
        Color(UIColor { t in
            t.userInterfaceStyle == .dark ? UIColor(red: dark.0, green: dark.1, blue: dark.2, alpha: alphaDark) : UIColor(red: light.0, green: light.1, blue: light.2, alpha: alphaLight)
        })
    }
    /// Deep teal on light backgrounds, a bright teal that stands out on dark ones.
    static let teal = dyn((0.07, 0.29, 0.33), (0.30, 0.86, 0.80))
    static let tealSoft = dyn((0.07, 0.29, 0.33), (0.30, 0.86, 0.80), 0.08, 0.18)
    static let orange = dyn((1.0, 0.54, 0.14), (1.0, 0.63, 0.22))
    static let onOrange = dyn((1, 1, 1), (0.10, 0.06, 0.0))
    static let page = dyn((0.95, 0.95, 0.97), (0.02, 0.07, 0.08))
    static let card = dyn((1, 1, 1), (0.06, 0.13, 0.15))
    static let cardEdge = dyn((0, 0, 0), (0.30, 0.86, 0.80), 0, 0.28)

    static func colour(_ verdict: String) -> Color {
        switch verdict {
        case "fits", "manoeuvre": return dyn((0.13, 0.6, 0.33), (0.30, 0.90, 0.52))
        case "no": return dyn((0.82, 0.2, 0.18), (1.0, 0.42, 0.40))
        default: return dyn((0.85, 0.55, 0.1), (1.0, 0.78, 0.25))
        }
    }
    static func symbol(_ verdict: String) -> String {
        switch verdict {
        case "fits", "manoeuvre": return "checkmark.circle.fill"
        case "no": return "xmark.circle.fill"
        default: return "questionmark.circle.fill"
        }
    }
}

struct Wordmark: View {
    var size: CGFloat = 26
    var body: some View {
        HStack(spacing: size * 0.3) {
            Image("LogoMark").resizable().scaledToFit().frame(width: size * 1.35, height: size * 1.35)
            (Text("Will").foregroundColor(Brand.teal) + Text("It").foregroundColor(Brand.orange) + Text("Fit").foregroundColor(Brand.teal))
                .font(.system(size: size, weight: .heavy, design: .rounded))
        }
        .accessibilityElement(children: .ignore).accessibilityLabel("WillItFit")
    }
}

struct Card<Content: View>: View {
    var title: String?
    @ViewBuilder var content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let t = title { Text(t).font(.headline).foregroundStyle(Brand.teal) }
            content
        }
        .padding(16).frame(maxWidth: .infinity, alignment: .leading)
        .background(Brand.card).clipShape(RoundedRectangle(cornerRadius: 18, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 18, style: .continuous).stroke(Brand.cardEdge, lineWidth: 1))
        .shadow(color: .black.opacity(0.05), radius: 8, y: 2)
    }
}

struct BigButton: ButtonStyle {
    var colour: Color = Brand.orange
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.headline).frame(maxWidth: .infinity).padding(.vertical, 15)
            .background(enabled ? colour : Color.gray.opacity(0.35)).foregroundStyle(enabled ? Brand.onOrange : Color.white)
            .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous)).opacity(configuration.isPressed ? 0.8 : 1)
    }
}

struct Thumb: View {
    let item: Item
    var side: CGFloat = 56
    var body: some View {
        Group {
            if let img = Store.photo(item.photo) { Image(uiImage: img).resizable().scaledToFill() }
            else { Image(systemName: "shippingbox.fill").font(.system(size: side * 0.42)).foregroundStyle(Brand.teal.opacity(0.7)).frame(maxWidth: .infinity, maxHeight: .infinity).background(Brand.tealSoft) }
        }
        .frame(width: side, height: side).clipShape(RoundedRectangle(cornerRadius: side * 0.22, style: .continuous))
    }
}

struct VerdictChip: View {
    let result: FitResult
    var body: some View {
        Label(result.headline, systemImage: Brand.symbol(result.verdict)).font(.footnote.weight(.semibold))
            .padding(.horizontal, 10).padding(.vertical, 5).background(Brand.colour(result.verdict).opacity(0.15)).foregroundStyle(Brand.colour(result.verdict)).clipShape(Capsule())
    }
}
