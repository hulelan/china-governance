// Usage: swift vision_ocr.swift <image.png> ...   -> prints recognized lines (top-to-bottom, column aware is NOT attempted)
import Foundation
import Vision
import AppKit

for path in CommandLine.arguments.dropFirst() {
    guard let img = NSImage(contentsOfFile: path),
          let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
        FileHandle.standardError.write("cannot load \(path)\n".data(using: .utf8)!)
        continue
    }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.recognitionLanguages = ["zh-Hans", "en-US"]
    req.usesLanguageCorrection = true
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    try? handler.perform([req])
    let obs = (req.results ?? [])
    // Emit as JSON lines: x, y (top-left origin, normalized), w, h, text
    for o in obs {
        guard let t = o.topCandidates(1).first else { continue }
        let b = o.boundingBox
        let s = String(format: "%.4f\t%.4f\t%.4f\t%.4f\t", b.minX, 1.0 - b.maxY, b.width, b.height) + t.string
        print(s)
    }
    print("<<<END \(path)>>>")
}
