import Foundation

/// The units a length can be typed and shown in. Everything is stored in centimetres.
enum LengthUnit: String, CaseIterable, Identifiable, Codable {
    case cm, m, inch, ft
    var id: String { rawValue }

    var short: String {
        switch self { case .cm: return "cm"; case .m: return "m"; case .inch: return "in"; case .ft: return "ft" }
    }
    var name: String {
        switch self { case .cm: return "Centimetres"; case .m: return "Metres"; case .inch: return "Inches"; case .ft: return "Feet and inches" }
    }
    var cmPerUnit: Double {
        switch self { case .cm: return 1; case .m: return 100; case .inch: return 2.54; case .ft: return 30.48 }
    }

    /// "160 cm", "1.60 m", "63 in", "5 ft 3 in"
    func text(_ cm: Double) -> String {
        switch self {
        case .cm: return "\(Self.trim(cm, 1)) cm"
        case .m: return String(format: "%.2f m", cm / 100)
        case .inch: return "\(Self.trim(cm / 2.54, 1)) in"
        case .ft:
            var total = (cm / 2.54 * 2).rounded() / 2          // to the nearest half inch
            if total < 0 { total = 0 }
            let feet = Int(total / 12); let inches = total - Double(feet) * 12
            if feet == 0 { return "\(Self.trim(inches, 1)) in" }
            return inches == 0 ? "\(feet) ft" : "\(feet) ft \(Self.trim(inches, 1)) in"
        }
    }

    /// What goes in a text box for this length.
    func field(_ cm: Double) -> String {
        if cm <= 0 { return "" }
        switch self {
        case .cm: return Self.trim(cm, 1)
        case .m: return Self.trim(cm / 100, 2)
        case .inch: return Self.trim(cm / 2.54, 1)
        case .ft:
            let total = (cm / 2.54 * 2).rounded() / 2
            let feet = Int(total / 12); let inches = total - Double(feet) * 12
            return inches == 0 ? "\(feet)'" : "\(feet)' \(Self.trim(inches, 1))\""
        }
    }

    /// Reads what a person typed in this unit and gives centimetres. Feet accept 5'3", 5 ft 3 in, 5 3 and 5.25.
    func parse(_ raw: String) -> Double? {
        let s = raw.replacingOccurrences(of: ",", with: ".").trimmingCharacters(in: .whitespaces).lowercased()
        if s.isEmpty { return nil }
        if self == .ft {
            let cleaned = s.replacingOccurrences(of: "feet", with: "'").replacingOccurrences(of: "ft", with: "'").replacingOccurrences(of: "′", with: "'")
                .replacingOccurrences(of: "inches", with: "").replacingOccurrences(of: "in", with: "").replacingOccurrences(of: "\"", with: "").replacingOccurrences(of: "″", with: "")
            let parts = cleaned.split(whereSeparator: { $0 == "'" || $0 == " " }).compactMap { Double($0) }
            if parts.count == 1 { return parts[0] * 30.48 }
            if parts.count == 2 { return parts[0] * 30.48 + parts[1] * 2.54 }
            return nil
        }
        let digits = s.filter { "0123456789.".contains($0) }
        guard let v = Double(digits), v > 0 else { return nil }
        return v * cmPerUnit
    }

    static func trim(_ v: Double, _ places: Int) -> String {
        var s = String(format: "%.\(places)f", v)
        if s.contains(".") { while s.hasSuffix("0") { s.removeLast() }; if s.hasSuffix(".") { s.removeLast() } }
        return s
    }

    /// Rewrites every "NN cm" in a sentence from the computer into this unit.
    func rewrite(_ sentence: String) -> String {
        if self == .cm { return sentence }
        guard let re = try? NSRegularExpression(pattern: "(\\d+(?:\\.\\d+)?) cm") else { return sentence }
        var out = sentence; let ns = sentence as NSString
        for m in re.matches(in: sentence, range: NSRange(location: 0, length: ns.length)).reversed() {
            if let v = Double(ns.substring(with: m.range(at: 1))) { out = (out as NSString).replacingCharacters(in: m.range, with: text(v)) }
        }
        return out
    }
}
