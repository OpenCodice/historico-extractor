import Foundation
import Vision
import AppKit

// Uso: ocr imagen... → una línea JSON por imagen: {"imagen":…, "ancho":…, "alto":…, "lineas":[{"t":…,"x":…,"y":…,"w":…,"h":…,"c":…}]}
for ruta in CommandLine.arguments.dropFirst() {
    guard let img = NSImage(contentsOfFile: ruta), let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
        FileHandle.standardError.write("no se pudo leer \(ruta)\n".data(using: .utf8)!); exit(1)
    }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.recognitionLanguages = ["es-ES"]
    req.usesLanguageCorrection = true
    try VNImageRequestHandler(cgImage: cg, options: [:]).perform([req])
    var lineas: [[String: Any]] = []
    for o in req.results ?? [] {
        guard let c = o.topCandidates(1).first else { continue }
        let b = o.boundingBox
        lineas.append(["t": c.string, "x": b.minX, "y": 1 - b.maxY, "w": b.width, "h": b.height, "c": c.confidence])
    }
    let d = try JSONSerialization.data(withJSONObject: ["imagen": ruta, "ancho": cg.width, "alto": cg.height, "lineas": lineas])
    print(String(data: d, encoding: .utf8)!)
}
