import SwiftUI
import UniformTypeIdentifiers
import Vision
import ImageIO
import CryptoKit
import PhotosUI
import UIKit

/// 可在 Swift Playgrounds App 專案使用的前景 OCR 實驗介面。
@available(iOS 17.0, *)
struct ContentView: View {
    @State private var importing = false
    @State private var exporting = false
    @State private var busy = false
    @State private var message = "選擇 PNG 或 JPEG，在本機辨識文字。"
    @State private var report = JSONReport()
    @State private var selectedPhoto: PhotosPickerItem?
    @State private var exportName = "vision-ocr-report"
    @State private var imageBytes: Data?
    @State private var preview: UIImage?
    @State private var inputName = "selected-photo"
    @State private var inputSource = "photos_picker"
    @State private var region = CGRect(x: 0, y: 0, width: 1, height: 1)
    @State private var boxes: [CGRect] = []
    @State private var recognizedText = ""

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    Text("OpenBuildNet · iPad OCR v3").font(.title)
                    Text("圖片不會上傳。執行成功不代表文字辨識正確；請人工核對。")
                    Button("從檔案選取") { importing = true }.disabled(busy)
                    PhotosPicker("從照片選取", selection: $selectedPhoto,
                                 matching: .images, preferredItemEncoding: .current)
                        .disabled(busy)
                    if busy { ProgressView("正在辨識，請保持 App 在前景") }
                    Text(message).textSelection(.enabled)
                    if let preview {
                        regionControls
                        Image(uiImage: preview)
                            .resizable()
                            .aspectRatio(contentMode: .fit)
                            .overlay {
                                GeometryReader { geometry in
                                    Path { path in
                                        path.addRect(displayRect(region, size: geometry.size))
                                    }.stroke(.orange, lineWidth: 3)
                                    Path { path in
                                        for box in boxes {
                                            path.addRect(displayRect(box, size: geometry.size))
                                        }
                                    }.stroke(.green, lineWidth: 2)
                                }
                            }
                        Text("橘框：下次辨識範圍；綠框：上次結果。調整範圍後請重新辨識。")
                        Button("辨識目前範圍") { rerun() }.disabled(busy)
                        Text(recognizedText).textSelection(.enabled)
                    }
                    Button("匯出 JSON 報告") { exporting = true }
                        .disabled(busy || report.data.isEmpty)
                    if !report.data.isEmpty {
                        Text(String(decoding: report.data, as: UTF8.self))
                            .font(.system(.caption, design: .monospaced))
                            .textSelection(.enabled)
                    }
                }
                .padding()
            }
            .onChange(of: selectedPhoto) { _, item in
                if let item { analyzePhoto(item) }
            }
            .fileImporter(isPresented: $importing, allowedContentTypes: [.png, .jpeg]) { result in
                switch result {
                case .success(let url): analyze(url)
                case .failure(let error): message = error.localizedDescription
                }
            }
            .fileExporter(isPresented: $exporting, document: report, contentType: .json,
                          defaultFilename: exportName) { result in
                switch result {
                case .success: message = "報告已匯出；請保留來源圖片供雜湊核對。"
                case .failure(let error): message = "匯出失敗：\(error.localizedDescription)"
                }
            }
        }
    }

    /// 以左下原點的正規化座標選區，寬高比例保證範圍不超出圖片。
    private var regionControls: some View {
        VStack(alignment: .leading) {
            Button("整張圖片") { region = CGRect(x: 0, y: 0, width: 1, height: 1) }
            Button("中央日期範圍") { region = CGRect(x: 0.25, y: 0.40, width: 0.5, height: 0.2) }
            Text("水平位置")
            Slider(value: Binding(get: { region.minX }, set: {
                region.origin.x = $0
                region.size.width = min(region.width, 1 - $0)
            }), in: 0...0.95)
            Text("垂直位置（由底部起）")
            Slider(value: Binding(get: { region.minY }, set: {
                region.origin.y = $0
                region.size.height = min(region.height, 1 - $0)
            }), in: 0...0.95)
            Text("寬度")
            Slider(value: $region.size.width, in: 0.01...max(0.01, 1 - region.minX))
            Text("高度")
            Slider(value: $region.size.height, in: 0.01...max(0.01, 1 - region.minY))
        }.disabled(busy)
    }

    /// Vision 左下座標轉為 SwiftUI 左上座標。
    private func displayRect(_ rect: CGRect, size: CGSize) -> CGRect {
        CGRect(x: rect.minX * size.width, y: (1 - rect.maxY) * size.height,
               width: rect.width * size.width, height: rect.height * size.height)
    }

    /// 保留同一份匯入資料重跑，避免相簿再次轉碼影響比較。
    private func rerun() {
        guard !busy, let bytes = imageBytes else { return }
        let selection = region
        let name = inputName
        let source = inputSource
        busy = true
        report = JSONReport()
        boxes = []
        recognizedText = ""
        Task { @MainActor in
            defer { busy = false }
            do {
                let result = try await Task.detached(priority: .userInitiated) {
                    try OCRExperiment.run(data: bytes, filename: name, source: source, region: selection)
                }.value
                finish(result)
            } catch { message = "分析失敗：\(error.localizedDescription)" }
        }
    }

    /// 建立套用 EXIF 方向的縮圖；預覽不改變 OCR 輸入位元組。
    private func retainImage(_ data: Data, name: String, source: String) {
        imageBytes = data
        inputName = name
        inputSource = source
        region = CGRect(x: 0, y: 0, width: 1, height: 1)
        let options: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceThumbnailMaxPixelSize: 1200
        ]
        if let imageSource = CGImageSourceCreateWithData(data as CFData, nil),
           let thumbnail = CGImageSourceCreateThumbnailAtIndex(imageSource, 0, options as CFDictionary) {
            preview = UIImage(cgImage: thumbnail)
        }
    }

    private func clearImage() {
        imageBytes = nil
        preview = nil
        boxes = []
        recognizedText = ""
    }

    /// 只讀取使用者選取的照片表示；雜湊不宣稱是相簿原始資產雜湊。
    private func analyzePhoto(_ item: PhotosPickerItem) {
        guard !busy else { return }
        busy = true
        clearImage()
        report = JSONReport()
        message = "載入照片中；iCloud 照片可能需要下載…"
        Task { @MainActor in
            defer {
                selectedPhoto = nil
                busy = false
            }
            do {
                guard let imageData = try await item.loadTransferable(type: Data.self) else {
                    throw NSError(domain: "OpenBuildNet.PhotoImport", code: 1,
                                  userInfo: [NSLocalizedDescriptionKey: "無法取得所選照片的圖片資料。"])
                }
                message = "照片已載入，正在辨識…"
                let data = try await Task.detached(priority: .userInitiated) {
                    try OCRExperiment.run(data: imageData, filename: "selected-photo",
                                          source: "photos_picker")
                }.value
                retainImage(imageData, name: "selected-photo", source: "photos_picker")
                finish(data)
            } catch {
                message = "照片載入或分析失敗：\(error.localizedDescription)"
            }
        }
    }

    /// 每次成功結果使用獨立匯出名稱，方便保留重複量測。
    private func finish(_ data: Data) {
        report = JSONReport(data: data)
        exportName = "vision-ocr-\(UUID().uuidString)"
        message = "分析完成。零筆文字也是有效結果；品質仍待人工確認。"
        if let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let observations = object["observations"] as? [[String: Any]] {
            recognizedText = observations.compactMap { $0["text"] as? String }.joined(separator: "\n")
            boxes = observations.compactMap { observation in
                guard let box = observation["bounding_box"] as? [String: Double],
                      let x = box["x"], let y = box["y"],
                      let width = box["width"], let height = box["height"] else { return nil }
                return CGRect(x: x, y: y, width: width, height: height)
            }
        }
    }

    /// 在背景工作執行緒分析選定檔案，UI 只在主執行緒更新。
    private func analyze(_ url: URL) {
        guard !busy else { return }
        busy = true
        clearImage()
        report = JSONReport()
        message = "讀取與分析中…"
        Task { @MainActor in
            defer { busy = false }
            do {
                let output = try await Task.detached(priority: .userInitiated) {
                    let bytes = try OCRExperiment.read(url: url)
                    let result = try OCRExperiment.run(data: bytes, filename: url.lastPathComponent,
                                                       source: "file_importer")
                    return (bytes, result)
                }.value
                retainImage(output.0, name: url.lastPathComponent, source: "file_importer")
                finish(output.1)
            } catch {
                message = "分析失敗：\(error.localizedDescription)"
            }
        }
    }
}

/// 匯出用文件，不會自動寫入共享目錄或連線至 worker。
struct JSONReport: FileDocument {
    static var readableContentTypes: [UTType] { [.json] }
    var data: Data

    init(data: Data = Data()) { self.data = data }

    init(configuration: ReadConfiguration) throws {
        data = configuration.file.regularFileContents ?? Data()
    }

    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper {
        FileWrapper(regularFileWithContents: data)
    }
}

/// 限定大小的單張圖片 OCR；報告格式獨立於正式 worker result.json。
enum OCRExperiment {
    /// 有界讀取使用者授權的檔案，後續由 run 驗證大小與影像內容。
    /// - Parameter url: 使用者授權選取的 PNG/JPEG。
    /// - Returns: 最多 20 MiB 加一個位元組，用於偵測超限。
    /// - Throws: 檔案讀取錯誤。
    static func read(url: URL) throws -> Data {
        let access = url.startAccessingSecurityScopedResource()
        defer { if access { url.stopAccessingSecurityScopedResource() } }
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        let limit = 20 * 1024 * 1024
        let data = try handle.read(upToCount: limit + 1) ?? Data()
        return data
    }

    /// 分析匯入的圖片位元組；耗時不包含選取、讀檔或 iCloud 下載。
    /// - Parameters:
    ///   - data: 實際送入 Vision 的圖片表示，最多 20 MiB。
    ///   - filename: 檔案名稱或照片選取器的替代標籤，不推測原始檔名。
    ///   - source: 匯入途徑，用於解釋雜湊的範圍。
    ///   - region: 套用 EXIF 方向後影像的正規化辨識區域，左下為原點。
    /// - Returns: v3 JSON 報告，保留整張輸入的雜湊與本次辨識區域。
    /// - Throws: 大小、解碼、方向、語言或辨識錯誤。
    static func run(data: Data, filename: String, source sourceKind: String,
                    region: CGRect = CGRect(x: 0, y: 0, width: 1, height: 1)) throws -> Data {
        let started = Date()
        let clock = ProcessInfo.processInfo.systemUptime
        let limit = 20 * 1024 * 1024
        guard data.count <= limit else { throw failure("圖片超過 20 MiB。") }
        guard let source = CGImageSourceCreateWithData(data as CFData, nil),
              CGImageSourceGetCount(source) == 1,
              let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
              let width = (properties[kCGImagePropertyPixelWidth] as? NSNumber)?.intValue,
              let height = (properties[kCGImagePropertyPixelHeight] as? NSNumber)?.intValue,
              width > 0, height > 0, Double(width) * Double(height) <= 12_000_000 else {
            throw failure("請使用單張、有效且不超過 1,200 萬像素的圖片。")
        }
        let rawOrientation = (properties[kCGImagePropertyOrientation] as? NSNumber)?.uint32Value ?? 1
        guard let orientation = CGImagePropertyOrientation(rawValue: rawOrientation) else {
            throw failure("不支援的圖片方向。")
        }
        let request = VNRecognizeTextRequest()
        guard region.width > 0, region.height > 0,
              region.minX >= 0, region.minY >= 0, region.maxX <= 1, region.maxY <= 1 else {
            throw failure("辨識範圍超出圖片。")
        }
        request.regionOfInterest = region
        request.recognitionLevel = .accurate
        request.usesLanguageCorrection = true
        let supported = try request.supportedRecognitionLanguages()
        let requested = ["zh-Hant", "en-US"]
        let selected = requested.filter { supported.contains($0) }
        guard !selected.isEmpty else { throw failure("此 Vision 版本不支援本實驗的語言。") }
        request.recognitionLanguages = selected
        let inferenceStart = ProcessInfo.processInfo.systemUptime
        try VNImageRequestHandler(data: data, orientation: orientation, options: [:]).perform([request])
        let inferenceSeconds = ProcessInfo.processInfo.systemUptime - inferenceStart
        let observations: [[String: Any]] = (request.results ?? []).compactMap { observation in
            guard let candidate = observation.topCandidates(1).first else { return nil }
            let box = observation.boundingBox
            return ["text": candidate.string, "confidence": Double(candidate.confidence),
                    "bounding_box": ["x": Double(box.minX), "y": Double(box.minY),
                                     "width": Double(box.width), "height": Double(box.height)]]
        }
        // 分別提供型別邊界，避免大型混合型別字典耗盡編譯器推導時間。
        let digest = SHA256.hash(data: data)
        let sha256 = digest.map { String(format: "%02x", $0) }.joined()
        let input: [String: Any] = [
            "filename": filename,
            "bytes": data.count,
            "source": sourceKind,
            "hash_scope": "imported_image_bytes",
            "sha256": sha256,
            "encoded_width": width,
            "encoded_height": height,
            "exif_orientation": rawOrientation
        ]
        let engine: [String: Any] = [
            "name": "Apple Vision",
            "request_revision": request.revision,
            "recognition_level": "accurate",
            "language_correction": true,
            "requested_languages": requested,
            "selected_languages": selected,
            "supported_languages": supported
        ]
        let regionReport: [String: Double] = [
            "x": Double(region.minX), "y": Double(region.minY),
            "width": Double(region.width), "height": Double(region.height)
        ]
        let analysisSeconds = ProcessInfo.processInfo.systemUptime - clock
        let timing: [String: Any] = [
            "scope": "excludes_import_and_json_export",
            "vision_seconds": inferenceSeconds,
            "analysis_seconds": analysisSeconds
        ]
        let result: [String: Any] = [
            "schema": "openbuildnet.ipad-vision-ocr.v3", "run_id": UUID().uuidString,
            "region_of_interest": regionReport,
            "status": "succeeded", "quality_verdict": "unverified",
            "started_at": ISO8601DateFormatter().string(from: started),
            "os_version": ProcessInfo.processInfo.operatingSystemVersionString,
            "input": input,
            "engine": engine,
            "timing": timing,
            "coordinates": "normalized 0..1, origin bottom-left, oriented image",
            "observations": observations
        ]
        return try JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys])
    }

    private static func failure(_ message: String) -> NSError {
        NSError(domain: "OpenBuildNet.VisionExperiment", code: 1,
                userInfo: [NSLocalizedDescriptionKey: message])
    }
}
