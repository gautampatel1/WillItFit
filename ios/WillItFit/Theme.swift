import SwiftUI

enum Brand {
    static let teal = Color(red: 0.07, green: 0.29, blue: 0.33)
    static let tealSoft = Color(red: 0.07, green: 0.29, blue: 0.33).opacity(0.08)
    static let orange = Color(red: 1.0, green: 0.54, blue: 0.14)

    static func colour(_ verdict: String) -> Color {
        switch verdict {
        case "fits", "manoeuvre": return Color(red: 0.13, green: 0.6, blue: 0.33)
        case "no": return Color(red: 0.82, green: 0.2, blue: 0.18)
        default: return Color(red: 0.85, green: 0.55, blue: 0.1)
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
        .background(Color(.secondarySystemGroupedBackground)).clipShape(RoundedRectangle(cornerRadius: 18, style: .continuous))
        .shadow(color: .black.opacity(0.05), radius: 8, y: 2)
    }
}

struct BigButton: ButtonStyle {
    var colour: Color = Brand.orange
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.headline).frame(maxWidth: .infinity).padding(.vertical, 15)
            .background(enabled ? colour : Color.gray.opacity(0.35)).foregroundStyle(.white)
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
