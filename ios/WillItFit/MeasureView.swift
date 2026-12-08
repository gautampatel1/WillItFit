import ARKit
import SceneKit
import SwiftUI

/// A tape measure made from the camera: aim the dot at one end, mark it, aim at the other end, mark it.
final class Measurer: NSObject, ObservableObject {
    let view = ARSCNView(frame: .zero)
    @Published var live: Double?           // centimetres from the marked point to where the dot is aimed now
    @Published var aimed = false           // the dot is on a surface the phone can place
    private var first: simd_float3?
    private var timer: Timer?
    private var liveLine: SCNNode?

    func start() {
        let config = ARWorldTrackingConfiguration()
        config.planeDetection = [.horizontal, .vertical]
        if ARWorldTrackingConfiguration.supportsSceneReconstruction(.mesh) { config.sceneReconstruction = .mesh }
        if ARWorldTrackingConfiguration.supportsFrameSemantics(.sceneDepth) { config.frameSemantics.insert(.sceneDepth) }
        view.session.run(config, options: [.resetTracking, .removeExistingAnchors])
        timer = Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { [weak self] _ in self?.tick() }
    }

    func stop() { timer?.invalidate(); timer = nil; view.session.pause() }

    private func aim() -> simd_float3? {
        let centre = CGPoint(x: view.bounds.midX, y: view.bounds.midY)
        guard view.bounds.width > 0, let q = view.raycastQuery(from: centre, allowing: .estimatedPlane, alignment: .any), let r = view.session.raycast(q).first else { return nil }
        let t = r.worldTransform.columns.3; return simd_float3(t.x, t.y, t.z)
    }

    private func tick() {
        let p = aim(); aimed = p != nil
        liveLine?.removeFromParentNode(); liveLine = nil
        if let a = first, let b = p {
            live = Double(simd_distance(a, b)) * 100
            let n = Self.line(a, b, UIColor.white); view.scene.rootNode.addChildNode(n); liveLine = n
        } else { live = nil }
    }

    /// Marks where the dot is aimed. The second mark of a pair returns the distance in centimetres.
    func mark() -> Double? {
        guard let p = aim() else { return nil }
        view.scene.rootNode.addChildNode(Self.dot(p))
        if let a = first {
            first = nil; liveLine?.removeFromParentNode(); liveLine = nil
            view.scene.rootNode.addChildNode(Self.line(a, p, UIColor.systemOrange))
            return Double(simd_distance(a, p)) * 100
        }
        first = p; return nil
    }

    var waitingForSecond: Bool { first != nil }

    func clear() {
        first = nil; live = nil
        for n in view.scene.rootNode.childNodes { n.removeFromParentNode() }
    }

    private static func dot(_ p: simd_float3) -> SCNNode {
        let s = SCNSphere(radius: 0.008); s.firstMaterial?.diffuse.contents = UIColor.systemOrange; s.firstMaterial?.lightingModel = .constant
        let n = SCNNode(geometry: s); n.simdPosition = p; return n
    }

    private static func line(_ a: simd_float3, _ b: simd_float3, _ colour: UIColor) -> SCNNode {
        let src = SCNGeometrySource(vertices: [SCNVector3(a.x, a.y, a.z), SCNVector3(b.x, b.y, b.z)])
        let el = SCNGeometryElement(indices: [Int32(0), Int32(1)], primitiveType: .line)
        let g = SCNGeometry(sources: [src], elements: [el]); g.firstMaterial?.diffuse.contents = colour; g.firstMaterial?.lightingModel = .constant
        g.firstMaterial?.readsFromDepthBuffer = false
        return SCNNode(geometry: g)
    }
}

struct MeasurerView: UIViewRepresentable {
    let measurer: Measurer
    func makeUIView(context: Context) -> ARSCNView { measurer.view }
    func updateUIView(_ uiView: ARSCNView, context: Context) {}
}

/// Measures one length per label, in order, and hands back the values in centimetres.
struct MeasureView: View {
    let labels: [String]
    var onDone: ([Double]) -> Void
    @StateObject private var m = Measurer()
    @AppStorage("unit") private var unit = LengthUnit.cm
    @Environment(\.dismiss) private var dismiss
    @State private var values: [Double] = []

    private var current: String { values.count < labels.count ? labels[values.count] : "Done" }

    var body: some View {
        ZStack {
            MeasurerView(measurer: m).ignoresSafeArea()
            Circle().stroke(m.aimed ? Color.white : Color.red, lineWidth: 2).frame(width: 26, height: 26)
            Circle().fill(Brand.orange).frame(width: 6, height: 6)
            VStack(spacing: 10) {
                HStack {
                    Button("Cancel") { dismiss() }.padding(.horizontal, 14).padding(.vertical, 8).background(.black.opacity(0.55)).foregroundStyle(.white).clipShape(Capsule())
                    Spacer()
                    if !values.isEmpty {
                        Text(zip(labels, values).map { "\($0) \(unit.text($1))" }.joined(separator: " · "))
                            .font(.footnote.weight(.semibold)).padding(8).background(.black.opacity(0.55)).foregroundStyle(.white).clipShape(Capsule())
                    }
                }
                Spacer()
                if let d = m.live {
                    Text(unit.text(d)).font(.system(size: 40, weight: .bold, design: .rounded).monospacedDigit())
                        .padding(.horizontal, 18).padding(.vertical, 8).background(.black.opacity(0.6)).foregroundStyle(.white).clipShape(Capsule())
                }
                Text(values.count >= labels.count ? "All measured." : (m.waitingForSecond ? "\(current): aim the dot at the other end and mark it." : (m.aimed ? "\(current): aim the dot at one end and mark it." : "Move the phone slowly so it can find the surfaces.")))
                    .font(.headline).multilineTextAlignment(.center).padding(12).frame(maxWidth: .infinity)
                    .background(.black.opacity(0.6)).foregroundStyle(.white).clipShape(RoundedRectangle(cornerRadius: 12))
                HStack(spacing: 14) {
                    Button("Start over") { values = []; m.clear() }
                        .padding(.horizontal, 16).padding(.vertical, 13).background(.gray.opacity(0.8)).foregroundStyle(.white).clipShape(Capsule())
                    if values.count >= labels.count {
                        Button("Use these") { onDone(values); dismiss() }
                            .font(.headline).padding(.horizontal, 26).padding(.vertical, 14).background(Color.green).foregroundStyle(.white).clipShape(Capsule())
                    } else {
                        Button("Mark") { if let d = m.mark() { values.append(d) } }
                            .font(.headline).padding(.horizontal, 34).padding(.vertical, 14).background(m.aimed ? Brand.orange : Color.gray).foregroundStyle(.white).clipShape(Capsule())
                            .disabled(!m.aimed)
                    }
                }
            }
            .padding()
        }
        .onAppear { m.start() }
        .onDisappear { m.stop() }
        .statusBarHidden(true)
    }
}
