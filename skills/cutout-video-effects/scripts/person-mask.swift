import Vision
import CoreImage
import Foundation
// Person masks for a folder of frames. build: swiftc -O person-mask.swift -o person-mask   usage: person-mask <frames folder> <masks folder>
let a = CommandLine.arguments, ctx = CIContext(), fm = FileManager.default
guard a.count == 3 else { print("usage: person-mask <frames folder> <masks folder>"); exit(2) }
try! fm.createDirectory(atPath: a[2], withIntermediateDirectories: true)
let files = try! fm.contentsOfDirectory(atPath: a[1]).filter { $0.hasSuffix(".jpg") || $0.hasSuffix(".png") }.sorted()
var n = 0
for f in files { autoreleasepool {
  let out = a[2] + "/" + (f as NSString).deletingPathExtension + ".png"; if fm.fileExists(atPath: out) { return }
  let im = CIImage(contentsOf: URL(fileURLWithPath: a[1] + "/" + f))!, r = VNGeneratePersonSegmentationRequest(); r.qualityLevel = .accurate; r.outputPixelFormat = kCVPixelFormatType_OneComponent8
  try! VNImageRequestHandler(ciImage: im).perform([r]); var m = CIImage(cvPixelBuffer: r.results!.first!.pixelBuffer)
  m = m.transformed(by: CGAffineTransform(scaleX: im.extent.width / m.extent.width, y: im.extent.height / m.extent.height))
  try! ctx.writePNGRepresentation(of: m.cropped(to: im.extent), to: URL(fileURLWithPath: out), format: .L8, colorSpace: CGColorSpace(name: CGColorSpace.linearGray)!); n += 1 } }
print("masks written:", n, "of", files.count)
