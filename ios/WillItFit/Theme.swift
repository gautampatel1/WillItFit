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
    static let orangeFixed = Color(red: 1.0, green: 0.60, blue: 0.20)          // the same in light and dark: used on the coloured header
    static let heroTop = dyn((0.09, 0.36, 0.41), (0.06, 0.26, 0.30))
    static let heroBottom = dyn((0.04, 0.20, 0.24), (0.02, 0.10, 0.12))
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
    var onDark = false          // white lettering and a white doorway, for the coloured header
    var body: some View {
        HStack(spacing: size * 0.28) {
            Image(onDark ? "LogoMarkWhite" : "LogoMark").resizable().scaledToFit().frame(width: size * 1.55, height: size * 1.55)
            (Text("Will").foregroundColor(onDark ? .white : Brand.teal) + Text("It").foregroundColor(Brand.orangeFixed) + Text("Fit").foregroundColor(onDark ? .white : Brand.teal))
                .font(.system(size: size, weight: .heavy, design: .rounded))
        }
        .accessibilityElement(children: .ignore).accessibilityLabel("WillItFit")
    }
}

/// A numbered heading for one step of a screen.
struct StepTitle: View {
    let number: Int
    let title: String
    var body: some View {
        HStack(spacing: 10) {
            Text("\(number)").font(.system(size: 14, weight: .heavy, design: .rounded)).foregroundStyle(Brand.onOrange)
                .frame(width: 26, height: 26).background(Brand.orange).clipShape(Circle())
            Text(title).font(.system(.title3, design: .rounded).weight(.bold)).foregroundStyle(Brand.teal)
        }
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
        .background(Brand.card).clipShape(RoundedRectangle(cornerRadius: 22, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 22, style: .continuous).stroke(Brand.cardEdge, lineWidth: 1))
        .shadow(color: .black.opacity(0.07), radius: 14, y: 6)
    }
}

struct BigButton: ButtonStyle {
    var colour: Color = Brand.orange
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.system(.headline, design: .rounded).weight(.bold)).frame(maxWidth: .infinity).padding(.vertical, 16)
            .background(enabled ? AnyShapeStyle(LinearGradient(colors: [colour, colour.opacity(0.82)], startPoint: .top, endPoint: .bottom)) : AnyShapeStyle(Color.gray.opacity(0.35)))
            .foregroundStyle(enabled ? Brand.onOrange : Color.white)
            .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
            .shadow(color: enabled ? colour.opacity(0.35) : .clear, radius: 10, y: 5)
            .scaleEffect(configuration.isPressed ? 0.97 : 1).animation(.spring(response: 0.25, dampingFraction: 0.7), value: configuration.isPressed)
    }
}

struct Thumb: View {
    let item: Item
    var side: CGFloat = 56
    var body: some View {
        Group {
            if let img = Store.photo(item.photo) { Image(uiImage: img).resizable().scaledToFill() }
            else { Image(systemName: "shippingbox.fill").font(.system(size: side * 0.42)).foregroundStyle(Brand.teal.opacity(0.75)).frame(maxWidth: .infinity, maxHeight: .infinity).background(LinearGradient(colors: [Brand.tealSoft, Brand.orange.opacity(0.14)], startPoint: .topLeading, endPoint: .bottomTrailing)) }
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
