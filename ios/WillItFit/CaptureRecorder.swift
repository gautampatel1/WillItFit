import ARKit
import AVFoundation
import CoreImage
import UIKit

/// Films a walk with the phone's own motion tracking switched on, and saves, about four times a second:
/// the picture, the exact lens for that picture, where the phone was (in metres), and, on phones with a
/// depth sensor, the measured depth. Everything goes into Documents/captures/<id>/.
final class CaptureRecorder: NSObject, ObservableObject, ARSessionDelegate {
    @Published var isRecording = false
    @Published var frameCount = 0
    @Published var metresWalked: Float = 0
    @Published var hint = "Point the phone along the route and tap Start"
    @Published var trackingText = "Starting"
    @Published var hasDepthSensor = false

    let session = ARSession()
    private(set) var captureDir: URL?
    private var metas: [[String: Any]] = []
    private var lastSaved: TimeInterval = 0
    private var lastPosition: simd_float3?
    private var lastTime: TimeInterval = 0
    private var product: [String: Any] = [:]
    private let saveQueue = DispatchQueue(label: "willitfit.save")
    private let ciContext = CIContext()
    private let framesPerSecond = 4.0

    static var capturesRoot: URL {
        let d = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("captures")
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
        return d
    }

    /// Which camera is in use: "ultra-wide" (0.5x, sees far more of the floor and walls) or "wide" (1x).
    @Published var cameraName = "wide"
    private var triedUltraWide = false
    private var framesSeen = 0
    private var depthFramesSeen = 0
    private var formatNotes: [String] = []

    func startSession(preferUltraWide: Bool = true) {
        let config = ARWorldTrackingConfiguration()
        config.planeDetection = [.horizontal, .vertical]
        if ARWorldTrackingConfiguration.supportsFrameSemantics(.sceneDepth) {
            config.frameSemantics.insert(.sceneDepth)
            hasDepthSensor = true
        }
        formatNotes = ARWorldTrackingConfiguration.supportedVideoFormats.map {
            "\($0.captureDeviceType.rawValue) \(Int($0.imageResolution.width))x\(Int($0.imageResolution.height)) \($0.framesPerSecond)fps"
        }
        cameraName = "wide"
        if preferUltraWide, let uw = ARWorldTrackingConfiguration.supportedVideoFormats.first(where: { $0.captureDeviceType == .builtInUltraWideCamera }) {
            config.videoFormat = uw; cameraName = "ultra-wide"; triedUltraWide = true
        }
        framesSeen = 0; depthFramesSeen = 0
        session.delegate = self
        session.run(config, options: [.resetTracking, .removeExistingAnchors])
    }

    func pauseSession() { session.pause() }

    func beginRecording(product: [String: Any]) {
        let f = DateFormatter(); f.dateFormat = "yyyyMMdd_HHmmss"
        let dir = Self.capturesRoot.appendingPathComponent("cap_" + f.string(from: Date()))
        try? FileManager.default.createDirectory(at: dir.appendingPathComponent("frames"), withIntermediateDirectories: true)
        try? FileManager.default.createDirectory(at: dir.appendingPathComponent("depth"), withIntermediateDirectories: true)
        captureDir = dir; self.product = product
        metas = []; frameCount = 0; metresWalked = 0; lastSaved = 0; lastPosition = nil
        isRecording = true
        hint = "Walk slowly. Keep the floor and both walls in view."
    }

    @discardableResult
    func finishRecording() -> URL? {
        isRecording = false
        guard let dir = captureDir else { return nil }
        let metasCopy = metas; let productCopy = product; let depth = hasDepthSensor
        var sys = utsname(); uname(&sys)
        let model = withUnsafePointer(to: &sys.machine) { $0.withMemoryRebound(to: CChar.self, capacity: 1) { String(cString: $0) } }
        saveQueue.async {
            let meta: [String: Any] = [
                "format": "willitfit-capture-1",
                "device": model,
                "system": UIDevice.current.systemVersion,
                "has_depth": depth,
                "camera": self.cameraName,
                "camera_formats_offered": self.formatNotes,
                "frames_per_second": self.framesPerSecond,
                "units": "metres; camera poses are ARKit camera-to-world, row by row; intrinsics row by row for the saved picture size",
                "product": productCopy,
                "frames": metasCopy,
            ]
            if let data = try? JSONSerialization.data(withJSONObject: meta, options: [.prettyPrinted]) {
                try? data.write(to: dir.appendingPathComponent("meta.json"))
            }
        }
        hint = "Saved \(frameCount) frames."
        return dir
    }

    // MARK: ARSessionDelegate

    func session(_ session: ARSession, didUpdate frame: ARFrame) {
        let cam = frame.camera
        switch cam.trackingState {
        case .normal: trackingText = "Tracking"
        case .notAvailable: trackingText = "No tracking"
        case .limited(let why):
            switch why {
            case .excessiveMotion: trackingText = "Moving too fast"
            case .insufficientFeatures: trackingText = "Too plain or too dark"
            case .initializing: trackingText = "Starting"
            case .relocalizing: trackingText = "Finding its place again"
            @unknown default: trackingText = "Limited"
            }
        }
        framesSeen += 1
        if frame.sceneDepth != nil { depthFramesSeen += 1 }
        if cameraName == "ultra-wide", hasDepthSensor, !isRecording, framesSeen == 45, depthFramesSeen == 0 {
            startSession(preferUltraWide: false)          // this phone gives no depth with the ultra-wide camera: go back to the normal one
            hint = "Using the normal camera, because depth is not available on the wide one."
            return
        }
        guard isRecording, let dir = captureDir else { return }
        let t = frame.timestamp
        let pos = simd_float3(cam.transform.columns.3.x, cam.transform.columns.3.y, cam.transform.columns.3.z)
        if let lp = lastPosition, lastTime > 0, t > lastTime {
            let step = simd_distance(pos, lp); let speed = step / Float(t - lastTime)
            metresWalked += step
            let forward = simd_float3(-cam.transform.columns.2.x, -cam.transform.columns.2.y, -cam.transform.columns.2.z)
            let lookingUp = forward.y > -0.12                    // not tilted down by at least about 7 degrees: the floor is leaving the picture
            if case .limited = cam.trackingState { hint = "Hold still for a moment: \(trackingText.lowercased())." }
            else if speed > 1.1 { hint = "Slow down." }
            else if lookingUp { hint = "Tilt the phone down a little so the floor is in view." }
            else { hint = "Good. Keep the floor and both walls in view." }
        }
        lastPosition = pos; lastTime = t
        guard t - lastSaved >= 1.0 / framesPerSecond else { return }
        lastSaved = t

        let index = metas.count
        let name = String(format: "%06d", index)
        let K = cam.intrinsics, T = cam.transform
        var k: [Float] = [], m: [Float] = []
        for r in 0..<3 { for c in 0..<3 { k.append(K[c][r]) } }
        for r in 0..<4 { for c in 0..<4 { m.append(T[c][r]) } }
        var tracking = "normal"
        if case .limited = cam.trackingState { tracking = "limited" } else if case .notAvailable = cam.trackingState { tracking = "none" }
        var entry: [String: Any] = [
            "index": index, "file": "frames/\(name).jpg", "time": t,
            "intrinsics": k, "pose": m,
            "image_size": [Int(cam.imageResolution.width), Int(cam.imageResolution.height)],
            "tracking": tracking,
        ]

        var depthData: Data?; var confData: Data?
        if let sd = frame.sceneDepth {
            let dm = sd.depthMap
            CVPixelBufferLockBaseAddress(dm, .readOnly)
            let w = CVPixelBufferGetWidth(dm), h = CVPixelBufferGetHeight(dm), bpr = CVPixelBufferGetBytesPerRow(dm)
            if let base = CVPixelBufferGetBaseAddress(dm) {
                var d = Data(capacity: w * h * 4)
                for row in 0..<h { d.append(base.advanced(by: row * bpr).assumingMemoryBound(to: UInt8.self), count: w * 4) }
                depthData = d
            }
            CVPixelBufferUnlockBaseAddress(dm, .readOnly)
            entry["depth_file"] = "depth/\(name).f32"; entry["depth_size"] = [w, h]
            if let cm = sd.confidenceMap {
                CVPixelBufferLockBaseAddress(cm, .readOnly)
                let cw = CVPixelBufferGetWidth(cm), ch = CVPixelBufferGetHeight(cm), cbpr = CVPixelBufferGetBytesPerRow(cm)
                if let base = CVPixelBufferGetBaseAddress(cm) {
                    var d = Data(capacity: cw * ch)
                    for row in 0..<ch { d.append(base.advanced(by: row * cbpr).assumingMemoryBound(to: UInt8.self), count: cw) }
                    confData = d
                }
                CVPixelBufferUnlockBaseAddress(cm, .readOnly)
                entry["confidence_file"] = "depth/\(name).conf"
            }
        }
        metas.append(entry); frameCount = metas.count

        let pixelBuffer = frame.capturedImage          // kept alive by this reference until the picture is written
        saveQueue.async {
            let image = CIImage(cvPixelBuffer: pixelBuffer)
            if let cs = CGColorSpace(name: CGColorSpace.sRGB),
               let jpg = self.ciContext.jpegRepresentation(of: image, colorSpace: cs, options: [kCGImageDestinationLossyCompressionQuality as CIImageRepresentationOption: 0.85]) {
                try? jpg.write(to: dir.appendingPathComponent("frames/\(name).jpg"))
            }
            if let d = depthData { try? d.write(to: dir.appendingPathComponent("depth/\(name).f32")) }
            if let c = confData { try? c.write(to: dir.appendingPathComponent("depth/\(name).conf")) }
        }
    }

    func session(_ session: ARSession, didFailWithError error: Error) {
        hint = "Camera problem: \(error.localizedDescription)"
    }
}
