import ARKit
import SceneKit
import SwiftUI

struct ARCameraView: UIViewRepresentable {
    let session: ARSession
    func makeUIView(context: Context) -> ARSCNView {
        let v = ARSCNView(frame: .zero)
        v.session = session
        v.automaticallyUpdatesLighting = true
        return v
    }
    func updateUIView(_ uiView: ARSCNView, context: Context) {}
}

struct CaptureView: View {
    let product: [String: Any]
    var onDone: () -> Void
    @StateObject private var recorder = CaptureRecorder()
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        ZStack {
            ARCameraView(session: recorder.session).ignoresSafeArea()
            VStack(spacing: 10) {
                HStack {
                    Label(recorder.trackingText, systemImage: "location.viewfinder")
                    Spacer()
                    Text((recorder.hasDepthSensor ? "Depth on" : "No depth") + (recorder.hasMesh ? " · 3D model on" : ""))
                }
                .font(.footnote.weight(.semibold)).padding(10).background(.black.opacity(0.55)).foregroundStyle(.white).clipShape(RoundedRectangle(cornerRadius: 10))
                Spacer()
                Text(recorder.hint)
                    .font(.headline).multilineTextAlignment(.center).padding(12).frame(maxWidth: .infinity)
                    .background(.black.opacity(0.6)).foregroundStyle(.white).clipShape(RoundedRectangle(cornerRadius: 12))
                if recorder.isRecording {
                    Text("\(recorder.frameCount) frames  ·  \(String(format: "%.1f", recorder.metresWalked)) m walked")
                        .font(.subheadline.monospacedDigit()).padding(8).background(.black.opacity(0.55)).foregroundStyle(.white).clipShape(Capsule())
                }
                HStack(spacing: 16) {
                    Button("Cancel") { recorder.pauseSession(); dismiss() }
                        .padding(.horizontal, 18).padding(.vertical, 12).background(.gray.opacity(0.8)).foregroundStyle(.white).clipShape(Capsule())
                    Button(recorder.isRecording ? "Stop and save" : "Start") {
                        if recorder.isRecording {
                            recorder.finishRecording(); recorder.pauseSession(); onDone(); dismiss()
                        } else {
                            recorder.beginRecording(product: product)
                        }
                    }
                    .font(.headline).padding(.horizontal, 26).padding(.vertical, 14)
                    .background(recorder.isRecording ? Color.red : Color.green).foregroundStyle(.white).clipShape(Capsule())
                }
            }
            .padding()
        }
        .onAppear { recorder.startSession() }
        .onDisappear { recorder.pauseSession() }
        .statusBarHidden(true)
    }
}
