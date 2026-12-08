import Foundation

/// Finds an item's width, depth and height in text copied or read from a shop's product page.
/// Handles "Width: 160 cm", "W 63 in", 63"W x 35"D x 33"H, 160 x 50 x 96 cm, 23.6"D x 63"W x 30"H and similar.
struct ReadDimensions: Equatable {
    var width: Double?      // all in centimetres
    var depth: Double?
    var height: Double?
    var complete: Bool { width != nil && depth != nil && height != nil }
}

enum DimensionReader {
    private static let number = "(\\d+(?:[.,]\\d+)?(?:\\s+\\d+/\\d+)?)"
    private static let unit = "(cm|mm|centimet(?:er|re)s?|millimet(?:er|re)s?|met(?:er|re)s?|m|inch(?:es)?|in\\.?|\"|″|''|feet|foot|ft\\.?|'|′)"

    static func toCm(_ value: String, _ unit: String?) -> Double? {
        var v: Double
        let parts = value.replacingOccurrences(of: ",", with: ".").split(separator: " ")
        guard let whole = Double(parts[0]) else { return nil }
        v = whole
        if parts.count == 2 { let f = parts[1].split(separator: "/"); if f.count == 2, let a = Double(f[0]), let b = Double(f[1]), b != 0 { v += a / b } }
        let u = (unit ?? "cm").lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "."))
        switch u {
        case "mm", "millimeter", "millimeters", "millimetre", "millimetres": return v / 10
        case "m", "meter", "meters", "metre", "metres": return v * 100
        case "inch", "inches", "in", "\"", "″", "''": return v * 2.54
        case "feet", "foot", "ft", "'", "′": return v * 30.48
        default: return v
        }
    }

    private static func matches(_ pattern: String, _ text: String) -> [[String?]] {
        guard let re = try? NSRegularExpression(pattern: pattern, options: [.caseInsensitive]) else { return [] }
        let ns = text as NSString
        return re.matches(in: text, range: NSRange(location: 0, length: ns.length)).map { m in
            (0..<m.numberOfRanges).map { m.range(at: $0).location == NSNotFound ? nil : ns.substring(with: m.range(at: $0)) }
        }
    }

    static func read(_ raw: String) -> ReadDimensions {
        let text = raw.replacingOccurrences(of: "×", with: "x").replacingOccurrences(of: "”", with: "\"").replacingOccurrences(of: "“", with: "\"").replacingOccurrences(of: "’", with: "'")
        // every labelled size found, by its first letter: w, d, h, l
        func collect(_ found: [(String, Double?)]) -> [Character: Double] {
            var slots: [Character: Double] = [:]
            for (label, cm) in found {
                guard let cm = cm, cm > 0.5, cm < 1000, let k = label.lowercased().first, slots[k] == nil else { continue }
                slots[k] = cm
            }
            return slots
        }
        // shops call the long side either width or length: with a length and a width, the width is really the depth
        func resolve(_ s: [Character: Double]) -> ReadDimensions {
            var r = ReadDimensions(width: s["w"], depth: s["d"], height: s["h"])
            if let l = s["l"] {
                if r.width == nil { r.width = l } else if r.depth == nil { r.depth = r.width; r.width = l }
            }
            return r
        }
        // 1. a number, an optional unit, then the label: 63"W x 35"D x 33"H   or   160 cm W
        let after = resolve(collect(matches(number + "\\s*" + unit + "?[ \\t]*(width|depth|height|length|w|d|h|l)\\b", text).map { ($0[3] ?? "", toCm($0[1] ?? "", $0[2])) }))
        if after.complete { return after }
        // 2. the label, then the number: Width: 160 cm   Depth 50 cm   Height: 37 3/4 "   W 80 cm
        let before = resolve(collect(matches("\\b(width|depth|height|length|w|d|h|l)\\b\\s*[:=]?\\s*" + number + "\\s*" + unit + "?", text).map { ($0[1] ?? "", toCm($0[2] ?? "", $0[3])) }))
        if before.complete { return before }
        var out = ReadDimensions(width: after.width ?? before.width, depth: after.depth ?? before.depth, height: after.height ?? before.height)
        if out.complete { return out }
        // 3. three bare numbers with one unit: 160 x 50 x 96 cm   (taken as width x depth x height)
        let u = unit + "?"
        if let m = matches(number + "\\s*" + u + "\\s*x\\s*" + number + "\\s*" + u + "\\s*x\\s*" + number + "\\s*" + u, text).first {
            let shared = m[6] ?? m[4] ?? m[2]
            let a = toCm(m[1] ?? "", m[2] ?? shared), b = toCm(m[3] ?? "", m[4] ?? shared), c = toCm(m[5] ?? "", m[6] ?? shared)
            if out.width == nil { out.width = a }; if out.depth == nil { out.depth = b }; if out.height == nil { out.height = c }
        }
        return out
    }
}
