import SwiftUI
import UIKit

// WillItFit design system.
// Idea: the app measures, so it borrows from tape measures and door frames. Teal is the doorway and anything you can tap,
// orange is the item (as in the logo) and the one main action, and the verdict colours appear nowhere else.

enum Brand {
    private static func dyn(_ light: UInt32, _ dark: UInt32, _ alphaLight: CGFloat = 1, _ alphaDark: CGFloat = 1) -> Color {
        func ui(_ hex: UInt32, _ a: CGFloat) -> UIColor { UIColor(red: CGFloat((hex >> 16) & 255) / 255, green: CGFloat((hex >> 8) & 255) / 255, blue: CGFloat(hex & 255) / 255, alpha: a) }
        return Color(UIColor { $0.userInterfaceStyle == .dark ? ui(dark, alphaDark) : ui(light, alphaLight) })
    }
    // surfaces
    static let page = dyn(0xF1F5F5, 0x0D1517)          // Plaster / Night
    static let surface = dyn(0xFFFFFF, 0x1A2325)       // panels
    static let line = dyn(0xD3DDDE, 0x2F3E41)          // hairlines and panel edges
    // text
    static let ink = dyn(0x0F3B43, 0xEAF2F2)           // headlines and body
    static let soft = dyn(0x55696D, 0x9DB5B8)          // secondary text
    // brand
    static let teal = dyn(0x17606B, 0x5CD6CC)          // Doorway Teal: links, selection, the opening on the gauge
    static let tealSoft = dyn(0x17606B, 0x5CD6CC, 0.10, 0.16)
    static let orange = dyn(0xF58220, 0xFF9A3D)        // Carton Orange: the item, and the one main button
    static let orangePressed = dyn(0xDB6E10, 0xF58220)
    static let onOrange = dyn(0x0F3B43, 0x0D1517)      // text on orange
    static let onTeal = dyn(0xFFFFFF, 0x0D1517)
    static let film = dyn(0x17606B, 0x1D5660)          // the filming card: a filled teal panel in both modes
    static let filmInk = Color(red: 0.06, green: 0.23, blue: 0.26)
    static let orangeFixed = Color(red: 0.96, green: 0.51, blue: 0.13)
    // kept for older screens
    static let card = surface
    static let cardEdge = line

    /// Verdict colours, dark enough to be read as text on the page.
    static func colour(_ verdict: String) -> Color {
        switch verdict {
        case "fits", "manoeuvre": return dyn(0x157A4E, 0x4FD08A)
        case "no": return dyn(0xB5341F, 0xFF7A66)
        default: return dyn(0x8A5A00, 0xF2B84B)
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

/// Two typefaces. DIN, the face of engineering drawings and measuring tools, for headlines and every number;
/// the system face for anything read as a sentence. Both follow the person's text-size setting.
enum Face {
    static func display(_ size: CGFloat, relativeTo style: Font.TextStyle = .title) -> Font { .custom("DINAlternate-Bold", size: size, relativeTo: style) }
    static func figure(_ size: CGFloat, relativeTo style: Font.TextStyle = .title) -> Font { .custom("DINCondensed-Bold", size: size, relativeTo: style) }
    static let hero = display(34, relativeTo: .largeTitle)
    static let title = display(24, relativeTo: .title2)
    static let heading = display(19, relativeTo: .headline)
    static let button = display(18, relativeTo: .headline)
    static let body = Font.body
    static let note = Font.subheadline
    static let small = Font.footnote
}

struct Wordmark: View {
    var size: CGFloat = 26
    var onDark = false
    var body: some View {
        HStack(spacing: size * 0.3) {
            Image(onDark ? "LogoMarkWhite" : "LogoMark").resizable().scaledToFit().frame(width: size * 1.5, height: size * 1.5)
            (Text("Will").foregroundColor(onDark ? .white : Brand.ink) + Text("It").foregroundColor(Brand.orangeFixed) + Text("Fit").foregroundColor(onDark ? .white : Brand.ink))
                .font(.custom("DINAlternate-Bold", fixedSize: size * 1.08))
        }
        .accessibilityElement(children: .ignore).accessibilityLabel("WillItFit")
    }
}

// MARK: buttons

/// The one main action on a screen: orange, like the item in the logo.
struct BigButton: ButtonStyle {
    var colour: Color = Brand.orange
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(Face.button).frame(maxWidth: .infinity, minHeight: 54)
            .background(enabled ? (configuration.isPressed ? Brand.orangePressed : colour) : Brand.line)
            .foregroundStyle(enabled ? Brand.onOrange : Brand.soft)
            .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
            .scaleEffect(configuration.isPressed ? 0.98 : 1).animation(.easeOut(duration: 0.12), value: configuration.isPressed)
    }
}

/// A second-rank action: teal on a teal tint.
struct QuietButton: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(Face.button).frame(maxWidth: .infinity, minHeight: 50)
            .background(Brand.tealSoft.opacity(configuration.isPressed ? 0.6 : 1)).foregroundStyle(Brand.teal)
            .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
    }
}

/// A white panel with a hairline edge. No shadow: the page is flat, like a drawing.
struct Panel<Content: View>: View {
    var padding: CGFloat = 16
    @ViewBuilder var content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 0) { content }
            .padding(padding).frame(maxWidth: .infinity, alignment: .leading)
            .background(Brand.surface).clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).stroke(Brand.line, lineWidth: 1))
    }
}

struct Thumb: View {
    let item: Item
    var side: CGFloat = 56
    var body: some View {
        Group {
            if let img = Store.photo(item.photo) { Image(uiImage: img).resizable().scaledToFill() }
            else { Image(systemName: "shippingbox.fill").font(.system(size: side * 0.42)).foregroundStyle(Brand.orange).frame(maxWidth: .infinity, maxHeight: .infinity).background(Brand.orange.opacity(0.14)) }
        }
        .frame(width: side, height: side).clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous)).accessibilityHidden(true)
    }
}

struct VerdictChip: View {
    let result: FitResult
    var body: some View {
        Label(result.headline, systemImage: Brand.symbol(result.verdict)).font(.footnote.weight(.semibold)).foregroundStyle(Brand.colour(result.verdict))
    }
}

// MARK: the fit gauge

/// The signature element: a tape measure laid across the narrowest opening on the route, with the item on it.
/// Teal marks the opening, orange is the item, and the gap each side is written out. It is drawn to scale.
struct FitGauge: View {
    let opening: Double          // cm, the narrowest place on the route
    let spare: Double            // cm each side; negative when the item is too big
    let verdict: String
    let unit: LengthUnit
    @State private var shown = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var need: Double { max(1, opening - 2 * spare) }          // the width the item needs to pass

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            GeometryReader { geo in
                let span = max(opening, need) * 1.12, scale = geo.size.width / span, mid = geo.size.width / 2
                let ow = opening * scale, iw = need * scale, base: CGFloat = 46
                ZStack(alignment: .topLeading) {
                    // the tape: a tick every 10 cm, a longer one every 50
                    Path { p in
                        p.move(to: CGPoint(x: 0, y: base)); p.addLine(to: CGPoint(x: geo.size.width, y: base))
                        var cm = 0.0
                        while cm <= span { let x = mid - span / 2 * scale + cm * scale, long = Int(cm) % 50 == 0
                            p.move(to: CGPoint(x: x, y: base)); p.addLine(to: CGPoint(x: x, y: base + (long ? 12 : 6))); cm += 10 }
                    }.stroke(Brand.line, lineWidth: 1)
                    // the item
                    RoundedRectangle(cornerRadius: 4).fill(spare < 0 ? Brand.colour("no").opacity(0.85) : Brand.orange)
                        .frame(width: iw, height: 26).position(x: mid, y: base - 15)
                        .scaleEffect(x: shown ? 1 : 0.2, anchor: .center).opacity(shown ? 1 : 0)
                    // the opening: two jambs
                    Rectangle().fill(Brand.teal).frame(width: 3, height: 44).position(x: mid - ow / 2, y: base - 22)
                    Rectangle().fill(Brand.teal).frame(width: 3, height: 44).position(x: mid + ow / 2, y: base - 22)
                }
            }
            .frame(height: 62)
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 0) {
                    Text(unit.text(opening)).font(Face.figure(26)).foregroundStyle(Brand.teal)
                    Text("narrowest opening").font(.caption).foregroundStyle(Brand.soft)
                }
                Spacer()
                VStack(alignment: .trailing, spacing: 0) {
                    Text(unit.text(abs(spare))).font(Face.figure(26)).foregroundStyle(Brand.colour(verdict))
                    Text(spare >= 0 ? "to spare each side" : "too big each side").font(.caption).foregroundStyle(Brand.soft)
                }
            }
        }
        .onAppear { if reduceMotion { shown = true } else { withAnimation(.spring(response: 0.55, dampingFraction: 0.72).delay(0.15)) { shown = true } } }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Narrowest opening \(unit.text(opening)). \(unit.text(abs(spare))) \(spare >= 0 ? "to spare" : "too big") on each side.")
    }

    /// The gauge for an answer, if the route's narrowest width is known.
    static func from(_ r: FitResult, unit: LengthUnit) -> FitGauge? {
        guard let m = r.room_to_spare_cm, let re = try? NSRegularExpression(pattern: "about (\\d+(?:\\.\\d+)?) cm") else { return nil }
        func width(_ s: FitResult.Step) -> Double? {
            let ns = s.text as NSString
            return re.firstMatch(in: s.text, range: NSRange(location: 0, length: ns.length)).flatMap { Double(ns.substring(with: $0.range(at: 1))) }
        }
        // an item that does not fit is stopped by the narrowest opening on the route, wherever it first got stuck
        let all = r.steps.compactMap(width).min()
        let tight = m < 0 ? all : (r.steps.filter { $0.tight }.compactMap(width).min() ?? all)
        guard let w = tight, w > 20 else { return nil }
        return FitGauge(opening: w, spare: m, verdict: r.verdict, unit: unit)
    }
}

extension View {
    /// The system's grouped lists on the app's own page colour.
    func brandList() -> some View { scrollContentBackground(.hidden).background(Brand.page) }
}

enum Appearance {
    /// Screen titles in DIN, in the ink colour.
    static func apply() {
        let ink = UIColor(Brand.ink)
        if let big = UIFont(name: "DINAlternate-Bold", size: 34), let small = UIFont(name: "DINAlternate-Bold", size: 18) {
            UINavigationBar.appearance().largeTitleTextAttributes = [.font: UIFontMetrics(forTextStyle: .largeTitle).scaledFont(for: big), .foregroundColor: ink]
            UINavigationBar.appearance().titleTextAttributes = [.font: UIFontMetrics(forTextStyle: .headline).scaledFont(for: small), .foregroundColor: ink]
        }
    }
}
