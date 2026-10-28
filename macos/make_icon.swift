#!/usr/bin/env swift

import AppKit
import CoreGraphics

enum IconError: Error, CustomStringConvertible {
    case invalidArguments
    case bitmapCreationFailed
    case pngEncodingFailed

    var description: String {
        switch self {
        case .invalidArguments: return "Usage: swift macos/make_icon.swift <output-directory>"
        case .bitmapCreationFailed: return "Could not create the icon bitmap."
        case .pngEncodingFailed: return "Could not encode the icon as PNG."
        }
    }
}

private struct IconsetEntry {
    let filename: String
    let pixels: Int
}

private let iconsetEntries = [
    IconsetEntry(filename: "icon_16x16.png", pixels: 16),
    IconsetEntry(filename: "icon_16x16@2x.png", pixels: 32),
    IconsetEntry(filename: "icon_32x32.png", pixels: 32),
    IconsetEntry(filename: "icon_32x32@2x.png", pixels: 64),
    IconsetEntry(filename: "icon_128x128.png", pixels: 128),
    IconsetEntry(filename: "icon_128x128@2x.png", pixels: 256),
    IconsetEntry(filename: "icon_256x256.png", pixels: 256),
    IconsetEntry(filename: "icon_256x256@2x.png", pixels: 512),
    IconsetEntry(filename: "icon_512x512.png", pixels: 512),
    IconsetEntry(filename: "icon_512x512@2x.png", pixels: 1024),
]

private func color(_ red: CGFloat, _ green: CGFloat, _ blue: CGFloat, _ alpha: CGFloat = 1) -> CGColor {
    CGColor(red: red, green: green, blue: blue, alpha: alpha)
}

private func roundedRect(_ rect: CGRect, radius: CGFloat) -> CGPath {
    CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil)
}

private func fillGradient(
    _ context: CGContext,
    colors: [CGColor],
    locations: [CGFloat],
    start: CGPoint,
    end: CGPoint
) {
    guard let gradient = CGGradient(
        colorsSpace: CGColorSpaceCreateDeviceRGB(),
        colors: colors as CFArray,
        locations: locations
    ) else { return }
    context.drawLinearGradient(gradient, start: start, end: end, options: [])
}

private func drawRecord(
    _ context: CGContext,
    center: CGPoint,
    radius: CGFloat,
    labelColor: CGColor
) {
    let disc = CGRect(x: center.x - radius, y: center.y - radius, width: radius * 2, height: radius * 2)

    context.saveGState()
    context.setShadow(offset: CGSize(width: 0, height: -10), blur: 20, color: color(0, 0, 0, 0.42))
    context.setFillColor(color(0.025, 0.03, 0.075))
    context.fillEllipse(in: disc)
    context.restoreGState()

    context.saveGState()
    context.addEllipse(in: disc.insetBy(dx: radius * 0.055, dy: radius * 0.055))
    context.clip()
    fillGradient(
        context,
        colors: [color(0.16, 0.14, 0.27), color(0.025, 0.03, 0.07), color(0.13, 0.10, 0.22)],
        locations: [0, 0.52, 1],
        start: CGPoint(x: center.x - radius, y: center.y + radius),
        end: CGPoint(x: center.x + radius, y: center.y - radius)
    )
    context.restoreGState()

    context.setStrokeColor(color(0.55, 0.66, 0.90, 0.20))
    context.setLineWidth(5)
    for fraction in [CGFloat(0.52), 0.68, 0.82] {
        let grooveRadius = radius * fraction
        context.strokeEllipse(in: CGRect(
            x: center.x - grooveRadius,
            y: center.y - grooveRadius,
            width: grooveRadius * 2,
            height: grooveRadius * 2
        ))
    }

    let labelRadius = radius * 0.22
    context.setFillColor(labelColor)
    context.fillEllipse(in: CGRect(
        x: center.x - labelRadius,
        y: center.y - labelRadius,
        width: labelRadius * 2,
        height: labelRadius * 2
    ))
    context.setFillColor(color(0.04, 0.04, 0.09))
    context.fillEllipse(in: CGRect(x: center.x - 7, y: center.y - 7, width: 14, height: 14))
}

private func drawWaveform(_ context: CGContext) {
    let points = [
        CGPoint(x: 318, y: 360), CGPoint(x: 350, y: 360), CGPoint(x: 374, y: 397),
        CGPoint(x: 401, y: 319), CGPoint(x: 432, y: 421), CGPoint(x: 466, y: 344),
        CGPoint(x: 500, y: 379), CGPoint(x: 535, y: 330), CGPoint(x: 568, y: 405),
        CGPoint(x: 600, y: 348), CGPoint(x: 632, y: 382), CGPoint(x: 670, y: 360),
        CGPoint(x: 706, y: 360),
    ]
    let path = CGMutablePath()
    path.move(to: points[0])
    for point in points.dropFirst() { path.addLine(to: point) }

    context.saveGState()
    context.setLineCap(.round)
    context.setLineJoin(.round)
    context.setLineWidth(30)
    context.setStrokeColor(color(0.04, 0.86, 1.0, 0.20))
    context.setShadow(offset: .zero, blur: 24, color: color(0.02, 0.83, 1.0, 0.90))
    context.addPath(path)
    context.strokePath()
    context.restoreGState()

    context.setLineCap(.round)
    context.setLineJoin(.round)
    context.setLineWidth(12)
    context.setStrokeColor(color(0.28, 0.94, 1.0))
    context.addPath(path)
    context.strokePath()
    context.setFillColor(color(1.0, 0.22, 0.67))
    context.fillEllipse(in: CGRect(x: 693, y: 347, width: 26, height: 26))
}

private func drawIcon(in context: CGContext) {
    context.setAllowsAntialiasing(true)
    context.setShouldAntialias(true)
    context.interpolationQuality = .high

    let tileRect = CGRect(x: 102, y: 102, width: 820, height: 820)
    let tilePath = roundedRect(tileRect, radius: 188)

    context.saveGState()
    context.setShadow(offset: CGSize(width: 0, height: -24), blur: 42, color: color(0.02, 0.01, 0.09, 0.58))
    context.setFillColor(color(0.08, 0.04, 0.22))
    context.addPath(tilePath)
    context.fillPath()
    context.restoreGState()

    context.saveGState()
    context.addPath(tilePath)
    context.clip()
    fillGradient(
        context,
        colors: [color(0.055, 0.035, 0.18), color(0.12, 0.10, 0.42), color(0.025, 0.16, 0.32)],
        locations: [0, 0.58, 1],
        start: CGPoint(x: 180, y: 900),
        end: CGPoint(x: 860, y: 120)
    )

    if let glow = CGGradient(
        colorsSpace: CGColorSpaceCreateDeviceRGB(),
        colors: [color(0.05, 0.85, 1.0, 0.23), color(0.05, 0.85, 1.0, 0.0)] as CFArray,
        locations: [0, 1]
    ) {
        context.drawRadialGradient(
            glow,
            startCenter: CGPoint(x: 760, y: 710), startRadius: 0,
            endCenter: CGPoint(x: 760, y: 710), endRadius: 430,
            options: []
        )
    }

    drawRecord(context, center: CGPoint(x: 355, y: 610), radius: 210, labelColor: color(1.0, 0.22, 0.65))
    drawRecord(context, center: CGPoint(x: 520, y: 645), radius: 242, labelColor: color(0.20, 0.88, 1.0))
    drawRecord(context, center: CGPoint(x: 690, y: 602), radius: 202, labelColor: color(0.71, 0.42, 1.0))

    let cratePath = CGMutablePath()
    cratePath.move(to: CGPoint(x: 206, y: 236))
    cratePath.addLine(to: CGPoint(x: 818, y: 236))
    cratePath.addLine(to: CGPoint(x: 784, y: 526))
    cratePath.addLine(to: CGPoint(x: 240, y: 526))
    cratePath.closeSubpath()

    context.saveGState()
    context.setShadow(offset: CGSize(width: 0, height: -16), blur: 28, color: color(0, 0, 0, 0.48))
    context.addPath(cratePath)
    context.clip()
    fillGradient(
        context,
        colors: [color(0.10, 0.075, 0.22), color(0.045, 0.055, 0.14)],
        locations: [0, 1],
        start: CGPoint(x: 512, y: 526),
        end: CGPoint(x: 512, y: 236)
    )
    context.restoreGState()

    context.setStrokeColor(color(0.40, 0.64, 0.92, 0.36))
    context.setLineWidth(9)
    context.addPath(cratePath)
    context.strokePath()
    context.setFillColor(color(0.04, 0.035, 0.11, 0.72))
    context.addPath(roundedRect(CGRect(x: 264, y: 278, width: 496, height: 164), radius: 32))
    context.fillPath()
    drawWaveform(context)

    context.setFillColor(color(0.22, 0.18, 0.43))
    context.addPath(roundedRect(CGRect(x: 218, y: 492, width: 588, height: 62), radius: 24))
    context.fillPath()
    context.setFillColor(color(0.38, 0.91, 1.0, 0.72))
    context.addPath(roundedRect(CGRect(x: 252, y: 522, width: 520, height: 7), radius: 3.5))
    context.fillPath()
    context.restoreGState()
}

private func makePNG(size: Int) throws -> Data {
    guard let context = CGContext(
        data: nil,
        width: size,
        height: size,
        bitsPerComponent: 8,
        bytesPerRow: size * 4,
        space: CGColorSpaceCreateDeviceRGB(),
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    ) else {
        throw IconError.bitmapCreationFailed
    }

    context.scaleBy(x: CGFloat(size) / 1024, y: CGFloat(size) / 1024)
    drawIcon(in: context)
    guard let image = context.makeImage() else { throw IconError.bitmapCreationFailed }
    let bitmap = NSBitmapImageRep(cgImage: image)
    guard let data = bitmap.representation(using: .png, properties: [:]) else {
        throw IconError.pngEncodingFailed
    }
    return data
}

private func bigEndianData(_ value: Int) -> Data {
    var integer = UInt32(value).bigEndian
    return withUnsafeBytes(of: &integer) { Data($0) }
}

private func writeICNSFallback(iconsetURL: URL, destination: URL) throws {
    let representations = [
        (type: "icp4", filename: "icon_16x16.png"),
        (type: "icp5", filename: "icon_32x32.png"),
        (type: "ic11", filename: "icon_16x16@2x.png"),
        (type: "ic12", filename: "icon_32x32@2x.png"),
        (type: "ic07", filename: "icon_128x128.png"),
        (type: "ic13", filename: "icon_128x128@2x.png"),
        (type: "ic08", filename: "icon_256x256.png"),
        (type: "ic14", filename: "icon_256x256@2x.png"),
        (type: "ic09", filename: "icon_512x512.png"),
        (type: "ic10", filename: "icon_512x512@2x.png"),
    ]

    var body = Data()
    for representation in representations {
        let png = try Data(contentsOf: iconsetURL.appendingPathComponent(representation.filename))
        body.append(Data(representation.type.utf8))
        body.append(bigEndianData(png.count + 8))
        body.append(png)
    }

    var icns = Data("icns".utf8)
    icns.append(bigEndianData(body.count + 8))
    icns.append(body)
    try icns.write(to: destination, options: .atomic)
}

private func run() throws {
    guard CommandLine.arguments.count == 2 else { throw IconError.invalidArguments }

    let fileManager = FileManager.default
    let outputDirectory = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
    try fileManager.createDirectory(at: outputDirectory, withIntermediateDirectories: true)

    let masterURL = outputDirectory.appendingPathComponent("AppIcon-1024.png")
    try makePNG(size: 1024).write(to: masterURL, options: .atomic)

    let temporaryRoot = fileManager.temporaryDirectory
        .appendingPathComponent("CratePrepIcon-\(UUID().uuidString)", isDirectory: true)
    let iconsetURL = temporaryRoot.appendingPathComponent("AppIcon.iconset", isDirectory: true)
    try fileManager.createDirectory(at: iconsetURL, withIntermediateDirectories: true)
    defer { try? fileManager.removeItem(at: temporaryRoot) }

    for entry in iconsetEntries {
        try makePNG(size: entry.pixels).write(
            to: iconsetURL.appendingPathComponent(entry.filename),
            options: .atomic
        )
    }

    let iconURL = outputDirectory.appendingPathComponent("AppIcon.icns")
    let iconutil = Process()
    iconutil.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
    iconutil.arguments = ["-c", "icns", iconsetURL.path, "-o", iconURL.path]
    iconutil.standardError = FileHandle.nullDevice
    try iconutil.run()
    iconutil.waitUntilExit()
    if iconutil.terminationStatus != 0 {
        try writeICNSFallback(iconsetURL: iconsetURL, destination: iconURL)
        FileHandle.standardError.write(Data(
            "warning: iconutil failed with status \(iconutil.terminationStatus); wrote a compatible ICNS container directly.\n".utf8
        ))
    }

    print("Created \(masterURL.path)")
    print("Created \(iconURL.path)")
}

do {
    try run()
} catch {
    FileHandle.standardError.write(Data("error: \(error)\n".utf8))
    exit(1)
}
