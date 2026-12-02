import Foundation

enum AppSettings {
    static let birdSizeKey = "birdSizeMeters"
    /// Detection confidence threshold, one per mode: the bird and clay models score differently.
    static let birdConfidenceKey = "birdConfidenceThreshold"
    static let confidenceKey = "confidenceThreshold"          // clays (the original shared key)
    static let speedUnitKey = "speedUnit"
    static let identifySpeciesKey = "identifySpecies"
    static let showLeadPointKey = "showLeadPoint"
    static let shotSoundKey = "shotSound"
    static let aimBeepsKey = "aimBeeps"
    static let shootVibrationKey = "shootVibration"
    static let highFrameRateKey = "highFrameRate"
    static let centreZoomKey = "centreZoom"
    static let cameraZoomKey = "cameraZoom"
    static let userModeKey = "userMode"
    static let clayTypeKey = "clayType"

    /// Bird detector: YOLO26n fine-tuned on ShotKam pigeon footage plus COCO bird photos
    /// (training/birds/train_birds.py). One class, 0 = bird. Xcode generates a Swift class named
    /// after each model, so this must not be the name of one of our types (e.g. BirdDetector).
    static let modelName = "BirdModel"
    /// Clay-target detector trained by .github/workflows/train-clay.yml.
    static let clayModelName = "ClayDetector"

    static func registerDefaults() {
        var defaults: [String: Any] = [
            birdSizeKey: BirdSizePreset.pigeon.meters,
            birdConfidenceKey: 0.50,
            confidenceKey: 0.30,
            speedUnitKey: SpeedUnit.kmh.rawValue,
            identifySpeciesKey: true,
            showLeadPointKey: true,
            shotSoundKey: true,
            aimBeepsKey: true,
            shootVibrationKey: true,
            highFrameRateKey: true,
            centreZoomKey: true,
            cameraZoomKey: 1.0,
            userModeKey: UserMode.hunter.rawValue,
            clayTypeKey: ClayType.standard.rawValue,
        ]
        defaults.merge(gunCameraDefaults) { current, _ in current }
        UserDefaults.standard.register(defaults: defaults)
    }
}

/// Typical wingspans. Distance (and therefore speed) scales linearly with this value,
/// so picking the right size class is the single biggest accuracy factor.
enum BirdSizePreset: String, CaseIterable, Identifiable {
    case sparrow, starling, pigeon, crow, gull, buzzard, heron, eagle

    var id: String { rawValue }

    var meters: Double {
        switch self {
        case .sparrow:  return 0.23
        case .starling: return 0.40
        case .pigeon:   return 0.65
        case .crow:     return 0.95
        case .gull:     return 1.30
        case .buzzard:  return 1.25
        case .heron:    return 1.80
        case .eagle:    return 2.10
        }
    }

    var title: String {
        switch self {
        case .sparrow:  return "Sparrow / small songbird"
        case .starling: return "Starling / swallow"
        case .pigeon:   return "Pigeon / dove"
        case .crow:     return "Crow / duck"
        case .gull:     return "Gull"
        case .buzzard:  return "Buzzard / hawk"
        case .heron:    return "Heron / stork / pelican"
        case .eagle:    return "Eagle / vulture"
        }
    }
}

enum SpeedUnit: String, CaseIterable, Identifiable {
    case kmh, ms, mph

    var id: String { rawValue }
    var label: String {
        switch self {
        case .kmh: return "km/h"
        case .ms:  return "m/s"
        case .mph: return "mph"
        }
    }

    func convert(_ metersPerSecond: Double) -> Double {
        switch self {
        case .kmh: return metersPerSecond * 3.6
        case .ms:  return metersPerSecond
        case .mph: return metersPerSecond * 2.236_94
        }
    }
}
