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
    static let onTeal = dyn((1, 1, 1), (0.02, 0.10, 0.12))          // text on a teal button: white in light mode, near-black on the bright teal of dark mode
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
/// The one filled button on a screen.
struct BigButton: ButtonStyle {
    var colour: Color = Brand.teal
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.headline).frame(maxWidth: .infinity, minHeight: 50)
            .background(enabled ? colour : Color(.systemGray3)).foregroundStyle(Brand.onTeal)
            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous)).opacity(configuration.isPressed ? 0.8 : 1)
    }
}

struct Thumb: View {
    let item: Item
    var side: CGFloat = 56
    var body: some View {
        Group {
            if let img = Store.photo(item.photo) { Image(uiImage: img).resizable().scaledToFill() }
            else { Image(systemName: "shippingbox").font(.system(size: side * 0.42)).foregroundStyle(Brand.teal).frame(maxWidth: .infinity, maxHeight: .infinity).background(Brand.tealSoft) }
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
