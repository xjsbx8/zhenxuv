// Vision OCR helper. Same stdout contract as the Windows screen_ocr.exe:
// one JSON object per line: {i, text, x, y, w, h, confidence}
// Boxes are normalized, origin top-left. i is the 1-based JPEG stem.
// Images are read as pixels from disk, so Retina backing scale is not applied twice.
import Foundation
import Vision
import ImageIO

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}

func jsonEscape(_ text: String) -> String {
    var out = "\""
    for scalar in text.unicodeScalars {
        switch scalar.value {
        case 0x22: out += "\\\""
        case 0x5C: out += "\\\\"
        case 0x08: out += "\\b"
        case 0x0C: out += "\\f"
        case 0x0A: out += "\\n"
        case 0x0D: out += "\\r"
        case 0x09: out += "\\t"
        default:
            if scalar.value < 0x20 {
                out += String(format: "\\u%04x", scalar.value)
            } else {
                out.unicodeScalars.append(scalar)
            }
        }
    }
    out += "\""
    return out
}

func recognize(_ url: URL, index: Int) -> [String] {
    guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
          let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
        fail("无法读取 " + url.lastPathComponent)
    }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    request.recognitionLanguages = ["zh-Hans", "zh-Hant", "en-US"]
    let handler = VNImageRequestHandler(cgImage: image, options: [:])
    do {
        try handler.perform([request])
    } catch {
        fail("Vision OCR 失败: \(error)")
    }
    var lines: [String] = []
    for observation in request.results ?? [] {
        guard let candidate = observation.topCandidates(1).first else { continue }
        let box = observation.boundingBox
        // Vision origin is lower-left. Callers expect top-left normalized xywh.
        let x = box.origin.x
        let y = 1.0 - box.origin.y - box.size.height
        let w = box.size.width
        let h = box.size.height
        let row = String(
            format: "{\"i\":%d,\"text\":%@,\"x\":%.6f,\"y\":%.6f,\"w\":%.6f,\"h\":%.6f,\"confidence\":%.4f}",
            index, jsonEscape(candidate.string), x, y, w, h, candidate.confidence
        )
        lines.append(row)
    }
    return lines
}

let cwd = FileManager.default.currentDirectoryPath
let files = (try? FileManager.default.contentsOfDirectory(atPath: cwd)) ?? []
let jpgs = files.filter { $0.lowercased().hasSuffix(".jpg") }.sorted()
for name in jpgs {
    let stem = (name as NSString).deletingPathExtension
    guard let index = Int(stem) else { continue }
    let url = URL(fileURLWithPath: cwd).appendingPathComponent(name)
    for line in recognize(url, index: index) {
        print(line)
    }
}
