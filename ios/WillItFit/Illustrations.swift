import SwiftUI

/// Small drawings in the app's own colours: teal for the doorway, orange for the item.
struct StepArt: View {
    enum Kind { case item, film, answer }
    let kind: Kind
    var line: Color = Brand.teal
    var accent: Color = Brand.orange

    var body: some View {
        Canvas { ctx, size in
            let w = size.width, h = size.height
            func pt(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: w * x, y: h * y) }
            let pen = StrokeStyle(lineWidth: max(2.5, w * 0.035), lineCap: .round, lineJoin: .round)
            let thin = StrokeStyle(lineWidth: max(1.5, w * 0.02), lineCap: .round, lineJoin: .round)
            switch kind {
            case .item:
                // the item, with its width and height marked the way a drawing marks a size
                let box = CGRect(x: w * 0.14, y: h * 0.14, width: w * 0.56, height: h * 0.50)
                ctx.fill(Path(roundedRect: box, cornerRadius: w * 0.05), with: .color(accent))
                var dim = Path()
                dim.move(to: pt(0.14, 0.82)); dim.addLine(to: pt(0.70, 0.82))
                dim.move(to: pt(0.14, 0.75)); dim.addLine(to: pt(0.14, 0.89)); dim.move(to: pt(0.70, 0.75)); dim.addLine(to: pt(0.70, 0.89))
                dim.move(to: pt(0.86, 0.14)); dim.addLine(to: pt(0.86, 0.64))
                dim.move(to: pt(0.80, 0.14)); dim.addLine(to: pt(0.92, 0.14)); dim.move(to: pt(0.80, 0.64)); dim.addLine(to: pt(0.92, 0.64))
                ctx.stroke(dim, with: .color(line), style: thin)
            case .film:
                // a phone, and the dotted way through a doorway
                var door = Path(); door.move(to: pt(0.46, 0.92)); door.addLine(to: pt(0.46, 0.10)); door.addLine(to: pt(0.88, 0.10)); door.addLine(to: pt(0.88, 0.92))
                ctx.stroke(door, with: .color(line), style: pen)
                var way = Path(); way.move(to: pt(0.24, 0.86)); way.addQuadCurve(to: pt(0.67, 0.62), control: pt(0.50, 0.92)); way.addLine(to: pt(0.67, 0.30))
                ctx.stroke(way, with: .color(accent), style: StrokeStyle(lineWidth: max(2.5, w * 0.035), lineCap: .round, dash: [1, w * 0.075]))
                let phone = CGRect(x: w * 0.06, y: h * 0.36, width: w * 0.22, height: h * 0.42)
                ctx.stroke(Path(roundedRect: phone, cornerRadius: w * 0.04), with: .color(line), style: thin)
                ctx.fill(Path(ellipseIn: CGRect(x: w * 0.135, y: h * 0.42, width: w * 0.07, height: w * 0.07)), with: .color(accent))
            case .answer:
                // the gauge: two jambs, the item between them, and a tick
                var jambs = Path(); jambs.move(to: pt(0.10, 0.30)); jambs.addLine(to: pt(0.10, 0.86)); jambs.move(to: pt(0.90, 0.30)); jambs.addLine(to: pt(0.90, 0.86))
                ctx.stroke(jambs, with: .color(line), style: pen)
                ctx.fill(Path(roundedRect: CGRect(x: w * 0.22, y: h * 0.52, width: w * 0.56, height: h * 0.24), cornerRadius: w * 0.03), with: .color(accent))
                var tape = Path(); tape.move(to: pt(0.04, 0.90)); tape.addLine(to: pt(0.96, 0.90))
                for i in 0...8 { let x = 0.10 + 0.10 * CGFloat(i); tape.move(to: pt(x, 0.90)); tape.addLine(to: pt(x, 0.97)) }
                ctx.stroke(tape, with: .color(line.opacity(0.6)), style: StrokeStyle(lineWidth: 1.2, lineCap: .round))
                var tick = Path(); tick.move(to: pt(0.40, 0.20)); tick.addLine(to: pt(0.48, 0.30)); tick.addLine(to: pt(0.62, 0.08))
                ctx.stroke(tick, with: .color(Brand.colour("fits")), style: pen)
            }
        }
        .accessibilityHidden(true)
    }
}

/// How to use the app, in three pictures.
struct HowItWorks: View {
    private let steps: [(StepArt.Kind, String, String)] = [
        (.item, "Add what you are moving", "Type its size, read it from a shop screenshot, or start from a common item."),
        (.film, "Film the way in", "Open every door, then walk from the entrance to where it will stand. Hold the phone as you normally would."),
        (.answer, "Read the answer", "See whether it fits, how much room there is each side, and the tightest place on the way."),
    ]
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("How it works").font(Face.heading).foregroundStyle(Brand.ink)
            Panel(padding: 0) {
                ForEach(Array(steps.enumerated()), id: \.offset) { i, s in
                    HStack(alignment: .center, spacing: 14) {
                        StepArt(kind: s.0).frame(width: 72, height: 60)
                        VStack(alignment: .leading, spacing: 3) {
                            Text("\(i + 1). \(s.1)").font(.body.weight(.semibold)).foregroundStyle(Brand.ink)
                            Text(s.2).font(.subheadline).foregroundStyle(Brand.soft)
                        }
                        Spacer(minLength: 0)
                    }
                    .padding(14).accessibilityElement(children: .combine)
                    if i < steps.count - 1 { Rectangle().fill(Brand.line).frame(height: 1) }
                }
            }
        }
    }
}

/// The invitation to film: the thing the app most wants a person to do.
struct FilmCard: View {
    var hasRoutes: Bool
    var action: () -> Void
    var body: some View {
        Button(action: action) {
            HStack(alignment: .center, spacing: 14) {
                VStack(alignment: .leading, spacing: 6) {
                    Text(hasRoutes ? "Film a new route" : "Film the way in").font(Face.title).foregroundStyle(.white)
                    Text("Open every door and walk it once. The camera does the measuring.").font(.subheadline).foregroundStyle(.white.opacity(0.88)).multilineTextAlignment(.leading)
                    HStack(spacing: 8) {
                        Image(systemName: "video.fill")
                        Text("Start filming").font(Face.button)
                    }
                    .foregroundStyle(Brand.filmInk).padding(.horizontal, 16).frame(minHeight: 44).background(Color.white).clipShape(Capsule()).padding(.top, 6)
                }
                Spacer(minLength: 0)
                StepArt(kind: .film, line: .white, accent: Brand.orangeFixed).frame(width: 96, height: 104)
            }
            .padding(18).frame(maxWidth: .infinity, alignment: .leading)
            .background(Brand.film).clipShape(RoundedRectangle(cornerRadius: 18, style: .continuous))
        }
        .buttonStyle(PressScale()).accessibilityLabel("Film a new route. Open every door and walk it once.")
    }
}

struct PressScale: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.scaleEffect(configuration.isPressed ? 0.98 : 1).animation(.easeOut(duration: 0.12), value: configuration.isPressed)
    }
}

/// One row of a panel that leads somewhere: a symbol, a title, a line of detail.
struct InfoRow: View {
    let icon: String
    let title: String
    let detail: String
    var chevron = true
    var body: some View {
        HStack(spacing: 14) {
            Image(systemName: icon).font(.title3).foregroundStyle(Brand.teal).frame(width: 30).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.body.weight(.semibold)).foregroundStyle(Brand.ink).multilineTextAlignment(.leading)
                Text(detail).font(.subheadline).foregroundStyle(Brand.soft).multilineTextAlignment(.leading)
            }
            Spacer(minLength: 0)
            if chevron { Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Brand.soft) }
        }
        .padding(.horizontal, 16).padding(.vertical, 12).frame(minHeight: 60).contentShape(Rectangle())
    }
}
