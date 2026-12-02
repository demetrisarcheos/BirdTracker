import CoreGraphics
import Foundation
import simd

/// What the UI shows for one tracked bird.
struct BirdReadout: Identifiable, Equatable {
    let id: Int
    /// Normalised rect in the upright image (origin top-left).
    let rect: CGRect
    let confidence: Float
    /// Straight-line distance from the phone, metres.
    let distance: Double
    /// Height above the phone, metres (+ = above).
    let heightAboveCamera: Double
    /// Total 3D speed, m/s (nil until the track is old enough).
    let speed: Double?
    /// Flight direction, degrees clockwise from north (nil if hovering / not yet known).
    let bearing: Double?
    /// m/s, + = climbing.
    let verticalSpeed: Double?
    /// m/s, + = moving away from you, − = approaching.
    let radialSpeed: Double?
    /// No movement clearly above the measurement noise (perched or hovering).
    let perched: Bool
    /// Best species guess (display name) and its averaged confidence, if any.
    let species: String?
    let speciesConfidence: Float?
    /// Wingspan of the bird, and whether it came from the species.
    let wingspan: Double
    let wingspanFromSpecies: Bool
    /// Hunting simulation: where to aim and how close the reticle is to it.
    let lead: LeadSolution?
    /// A clay target (shooter mode) rather than a bird; `wingspan` is then the clay's diameter.
    var isClay = false
    /// Real size the distance was worked out from: the wingspan, or for a perched bird with folded
    /// wings its body length (`sizeIsBody`).
    var sizeUsed: Double = 0
    var sizeIsBody = false
}

/// Associates detections across frames, runs a 3D Kalman filter per bird and
/// accumulates species guesses per bird.
final class MultiBirdTracker {
    private final class Track {
        let id: Int
        let firstSeen: Double
        var lastSeen: Double
        var motionStart: Double             // reset when the wingspan (distance scale) changes
        var rect: CGRect
        var confidence: Float
        var hits = 0
        /// Apparent sizes (px) with their weight: zoom boxes count 3×, full-frame boxes 1×.
        var sizeHistory: [(size: Double, weight: Double)] = []
        /// Measured distance over the last ~1.2 s (to tell real approach/retreat from size jitter).
        var depthHistory: [(t: Double, d: Double)] = []
        var filter = KalmanCV3D()
        var wingspanInUse: Double?
        /// Body length to use instead while the bird sits still with folded wings.
        var bodyLengthInUse: Double?
        var lastClassified = -Double.infinity
        var speciesHistory: [[String: Float]] = []
        /// Clays: last time the track was clearly flying (−∞ = never). Things that never move —
        /// mugs, furniture, decorations — are never shown as clays.
        var lastFlying = -Double.infinity

        init(id: Int, rect: CGRect, confidence: Float, time: Double) {
            self.id = id
            self.rect = rect
            self.confidence = confidence
            firstSeen = time
            lastSeen = time
            motionStart = time
        }

        /// Species with the highest probability averaged over recent classifications.
        var bestSpecies: (label: String, confidence: Float)? {
            guard !speciesHistory.isEmpty else { return nil }
            var sums: [String: Float] = [:]
            for result in speciesHistory {
                for (label, p) in result { sums[label, default: 0] += p }
            }
            guard let best = sums.max(by: { $0.value < $1.value }) else { return nil }
            return (best.key, best.value / Float(speciesHistory.count))
        }
    }

    var maxCoastTime = 0.7          // s without detections before a track is dropped
    var minAgeForMotion = 0.4       // s of tracking before speed/direction are shown
    var sizeWindow = 15             // frames used for the median apparent size
    var pixelNoise = 4.0            // px, box jitter of a full-frame detection
    var zoomPrecision = 3.0         // centre-zoom boxes are about this much finer
    var flapNoise = 0.15            // 15 % frame-to-frame size jitter from wing beats
    /// Birds or clays. Clays: never perched, aimed at the centre, smaller size jitter (no wings).
    var targetKind: TargetKind = .bird {
        didSet { flapNoise = targetKind == .clay ? 0.06 : 0.15 }
    }
    /// Slower than this (m/s) counts as not moving: across the view / towards-away.
    var minLateralSpeed = 0.8
    static let minRadialSpeed = 3.0

    /// Clays only: a thrown clay always flies, so a track is shown only once it moves faster than this
    /// (m/s, ~11 km/h; real clays fly at 50–100 km/h and stay well above it even at the top of the arc)…
    var clayMinSpeed = 3.0
    /// …and keeps being shown for this long after it last did (s), so a slow apex does not drop it.
    var clayFlyingHold = 0.8
    /// Clays only: boxes taller than this × their width are rejected. A clay seen from any angle is
    /// round or a flat ellipse; tall shapes (glasses, bottles, chair and couch legs, people) are not clays.
    var clayMaxAspect = 1.5

    var classifyInterval = 0.2      // s between species classifications of one bird (~5/s)
    var minClassifySizePx = 32.0    // smaller birds are too blurry to identify
    var speciesHistoryLength = 6     // ~1.2 s of guesses averaged
    var showSpeciesAbove: Float = 0.50  // shown from the very first guess
    var useSpeciesSizeAbove: Float = 0.60

    private var tracks: [Track] = []
    private var nextID = 1

    func reset() { tracks.removeAll() }

    func update(detections: [Detection], time: Double, geometry: CameraGeometry,
                presetSizeMeters: Double, useSpeciesSize: Bool,
                loadout: Loadout = .default,
                leadGeometry: CameraGeometry? = nil, leadAhead: Double = 0) -> [BirdReadout] {
        let w = Double(geometry.imageSize.width), h = Double(geometry.imageSize.height)

        var detections = detections
        if targetKind == .clay {
            detections.removeAll { d in
                Double(d.rect.height) * h > clayMaxAspect * Double(d.rect.width) * w
            }
        }

        // Greedy association by centre distance (in pixels), gated by box size.
        var candidates: [(track: Int, det: Int, cost: Double)] = []
        for (ti, track) in tracks.enumerated() {
            for (di, det) in detections.enumerated() {
                let dx = (Double(track.rect.midX) - Double(det.rect.midX)) * w
                let dy = (Double(track.rect.midY) - Double(det.rect.midY)) * h
                let scale = max(Double(track.rect.width) * w, Double(track.rect.height) * h,
                                Double(det.rect.width) * w, Double(det.rect.height) * h, 20)
                let cost = hypot(dx, dy) / (2.0 * scale)
                if cost < 1 { candidates.append((ti, di, cost)) }
            }
        }
        candidates.sort { $0.cost < $1.cost }

        var usedTracks = Set<Int>()
        var usedDetections = Set<Int>()
        for c in candidates where !usedTracks.contains(c.track) && !usedDetections.contains(c.det) {
            usedTracks.insert(c.track)
            usedDetections.insert(c.det)
            apply(detections[c.det], to: tracks[c.track], time: time, geometry: geometry,
                  presetSize: presetSizeMeters, useSpeciesSize: useSpeciesSize)
        }

        for (di, det) in detections.enumerated() where !usedDetections.contains(di) {
            let track = Track(id: nextID, rect: det.rect, confidence: det.confidence, time: time)
            nextID += 1
            apply(det, to: track, time: time, geometry: geometry,
                  presetSize: presetSizeMeters, useSpeciesSize: useSpeciesSize)
            tracks.append(track)
        }

        tracks.removeAll { time - $0.lastSeen > maxCoastTime }

        return snapshot(captureTime: time, geometry: geometry, leadGeometry: leadGeometry,
                        leadAhead: leadAhead, presetSize: presetSizeMeters, loadout: loadout)
    }

    /// Current readouts without a new frame.
    /// - Parameters:
    ///   - captureTime: when the latest frame was taken.
    ///   - leadGeometry: where the barrel points *now* (gun camera; nil = same as `geometry`).
    ///   - leadAhead: seconds from that frame to now; birds are moved forward by that much for the lead.
    func snapshot(captureTime time: Double, geometry: CameraGeometry, leadGeometry: CameraGeometry?,
                  leadAhead: Double, presetSize: Double, loadout: Loadout) -> [BirdReadout] {
        tracks
            .filter { $0.hits >= 3 && time - $0.lastSeen < 0.25 && $0.filter.isInitialized }
            .map { ($0, readout(for: $0, time: time, presetSize: presetSize, geometry: geometry,
                                leadGeometry: leadGeometry, leadAhead: leadAhead, loadout: loadout)) }
            .filter { pair in
                guard targetKind == .clay else { return true }
                if let speed = pair.1.speed, speed >= clayMinSpeed { pair.0.lastFlying = time }
                return time - pair.0.lastFlying <= clayFlyingHold
            }
            .map { $0.1 }
    }

    // MARK: - Species

    /// Birds visible in this frame that are due for (re-)classification, most overdue first.
    func classificationCandidates(time: Double, imageSize: CGSize, limit: Int) -> [(id: Int, rect: CGRect)] {
        let w = Double(imageSize.width), h = Double(imageSize.height)
        return tracks
            .filter { t in
                t.lastSeen == time
                    && time - t.lastClassified >= classifyInterval
                    && max(Double(t.rect.width) * w, Double(t.rect.height) * h) >= minClassifySizePx
            }
            .sorted { $0.lastClassified < $1.lastClassified }
            .prefix(limit)
            .map { ($0.id, $0.rect) }
    }

    func addSpeciesGuesses(_ guesses: [SpeciesClassifier.Guess], toTrack id: Int, time: Double) {
        guard let track = tracks.first(where: { $0.id == id }) else { return }
        track.lastClassified = time
        guard !guesses.isEmpty else { return }
        var result: [String: Float] = [:]
        for g in guesses { result[g.label] = g.confidence }
        track.speciesHistory.append(result)
        if track.speciesHistory.count > speciesHistoryLength { track.speciesHistory.removeFirst() }
    }

    /// Confidently identified species label, if any.
    private func confidentSpecies(of track: Track) -> String? {
        guard track.speciesHistory.count >= 2,
              let best = track.bestSpecies, best.confidence >= useSpeciesSizeAbove else { return nil }
        return best.label
    }

    /// Wingspan from a confidently identified species, if known.
    private func speciesWingspan(of track: Track) -> Double? {
        confidentSpecies(of: track).flatMap(SpeciesWingspan.meters(for:))
    }

    /// Body length of a perched bird: the species' when known, otherwise a typical share of the wingspan.
    private func bodyLength(of track: Track, wingspan: Double, useSpeciesSize: Bool) -> Double {
        (useSpeciesSize ? confidentSpecies(of: track).flatMap(SpeciesWingspan.bodyLength(for:)) : nil)
            ?? wingspan * SpeciesWingspan.bodyToWingspan
    }

    /// A still bird whose box is not wide has its wings folded (a hovering bird spreads them).
    static let foldedMaxWidthToHeight = 1.25

    // MARK: - Measurement update

    private func apply(_ det: Detection, to track: Track, time: Double, geometry: CameraGeometry,
                       presetSize: Double, useSpeciesSize: Bool) {
        track.rect = det.rect
        track.confidence = det.confidence
        track.lastSeen = time
        track.hits += 1

        let w = Double(geometry.imageSize.width), h = Double(geometry.imageSize.height)
        let sizePx = max(Double(det.rect.width) * w, Double(det.rect.height) * h)

        // A box cut off by the frame edge under-reports the bird's size.
        let r = det.rect
        let clipped = r.minX < 0.01 || r.minY < 0.01 || r.maxX > 0.99 || r.maxY > 0.99
        if !clipped || track.sizeHistory.isEmpty {
            track.sizeHistory.append((sizePx, det.zoomed ? zoomPrecision : 1))
            if track.sizeHistory.count > sizeWindow { track.sizeHistory.removeFirst() }
        }

        // Weighted median size: smooths out wing-beat changes of the box and lets the sharper
        // centre-zoom boxes outvote rough full-frame ones.
        let medianSize = Self.weightedMedian(track.sizeHistory)
        guard medianSize > 3 else { return }

        // Changing the assumed wingspan rescales every position; restart the filter so the
        // jump is not mistaken for motion.
        let wingspan = (useSpeciesSize ? speciesWingspan(of: track) : nil) ?? presetSize
        if let current = track.wingspanInUse, abs(current - wingspan) > 0.01 * current {
            track.filter = KalmanCV3D()
            track.motionStart = time
            track.depthHistory.removeAll()
        }
        track.wingspanInUse = wingspan
        track.bodyLengthInUse = bodyLength(of: track, wingspan: wingspan, useSpeciesSize: useSpeciesSize)

        let depth = geometry.depth(realSizeMeters: wingspan, sizePixels: medianSize)
        track.depthHistory.append((time, depth))
        track.depthHistory.removeAll { time - $0.t > 1.2 }
        let centre = CGPoint(x: r.midX * CGFloat(w), y: r.midY * CGFloat(h))
        let pointCamera = geometry.ray(throughPixel: centre) * depth

        let toWorld = geometry.cameraToWorld
        let pointWorld = toWorld * pointCamera

        // Measurement noise: precise across the image, poor along the viewing ray.
        // Box jitter is ~4 px for a full-frame detection and ~3× less for a centre-zoom one; along the
        // ray it adds to the wing-beat size jitter (it dominates for small, distant birds).
        let boxNoise = det.zoomed ? pixelNoise / zoomPrecision : pixelNoise
        let lateral = max(0.05, depth * boxNoise / geometry.focalPx)
        let relativeDepth = (flapNoise * flapNoise + pow(boxNoise / medianSize, 2)).squareRoot()
        let along = max(0.2, depth * relativeDepth)
        let rCamera = simd_double3x3(diagonal: SIMD3(lateral * lateral, lateral * lateral, along * along))
        let rWorld = toWorld * rCamera * toWorld.transpose

        track.filter.update(measurement: pointWorld, covariance: rWorld, time: time)
    }

    /// Is the distance really changing (in the direction the filter says), or just jittering?
    /// Straight-line fit over the last ~1 s: the slope must be fast and well above its own uncertainty.
    private static func distanceTrendIsReal(_ history: [(t: Double, d: Double)], sign: Double) -> Bool {
        guard history.count >= 8, let first = history.first, let last = history.last,
              last.t - first.t >= 0.5 else { return false }
        let n = Double(history.count)
        let meanT = history.reduce(0) { $0 + $1.t } / n
        let meanD = history.reduce(0) { $0 + $1.d } / n
        let sTT = history.reduce(0) { $0 + ($1.t - meanT) * ($1.t - meanT) }
        let sTD = history.reduce(0) { $0 + ($1.t - meanT) * ($1.d - meanD) }
        guard sTT > 0 else { return false }
        let slope = sTD / sTT
        let residual = history.reduce(0) { r, e in
            let fit = meanD + slope * (e.t - meanT)
            return r + (e.d - fit) * (e.d - fit)
        }
        let slopeSE = (residual / max(1, n - 2) / sTT).squareRoot()
        return slope * sign > 0 && abs(slope) > max(minRadialSpeed, 3 * slopeSE)
    }

    /// Flying: how far the target moves from the box centre towards the front edge (birds fly head first).
    static let headShift = 0.35
    /// Perched: how far above the box centre the target sits, as a fraction of the box height
    /// (the head, neck and upper chest are in the upper part whichever way the bird faces).
    static let perchedRaise = 0.25

    /// World-frame offset (m) from the box centre to the head/neck/chest target.
    /// - Flying: along the bird's direction of motion on screen, scaled by how much of its motion is
    ///   sideways (a bird flying straight at you or away shows its head near the centre).
    /// - Perched: straight up.
    /// - Motion not known yet: no offset.
    static func vitalsOffset(rect: CGRect, distance: Double, motion: SIMD3<Double>, perched: Bool,
                             known: Bool, geometry: CameraGeometry) -> SIMD3<Double> {
        guard known, distance > 0, geometry.focalPx > 0 else { return .zero }
        let metresPerPixel = distance / geometry.focalPx
        let halfW = Double(rect.width * geometry.imageSize.width) / 2 * metresPerPixel
        let halfH = Double(rect.height * geometry.imageSize.height) / 2 * metresPerPixel
        if perched { return SIMD3(0, 0, perchedRaise * 2 * halfH) }

        let speed = simd_length(motion)
        guard speed > 0 else { return .zero }
        let m = geometry.cameraToWorld.transpose * motion       // camera: x right, y down, z forward
        let sideways = hypot(m.x, m.y)
        guard sideways > 0.1 else { return .zero }
        let dx = m.x / sideways, dy = m.y / sideways
        let toEdge = min(abs(dx) > 1e-6 ? halfW / abs(dx) : .infinity,
                         abs(dy) > 1e-6 ? halfH / abs(dy) : .infinity)
        let shift = headShift * toEdge * min(1, sideways / speed)
        return geometry.cameraToWorld * SIMD3(dx * shift, dy * shift, 0)
    }

    private static func weightedMedian(_ items: [(size: Double, weight: Double)]) -> Double {
        let sorted = items.sorted { $0.size < $1.size }
        let half = sorted.reduce(0) { $0 + $1.weight } / 2
        var running = 0.0
        for item in sorted {
            running += item.weight
            if running >= half { return item.size }
        }
        return sorted.last?.size ?? 0
    }

    private func readout(for track: Track, time: Double, presetSize: Double,
                         geometry: CameraGeometry, leadGeometry: CameraGeometry?, leadAhead: Double,
                         loadout: Loadout) -> BirdReadout {
        var p = track.filter.position
        let v = track.filter.velocity
        var distance = simd_length(p)

        var speed: Double?, bearing: Double?, vertical: Double?, radial: Double?
        var motion = SIMD3<Double>.zero          // velocity that is actually believed
        var perched = false
        if time - track.motionStart >= minAgeForMotion {
            // Split the velocity into across the view (measured precisely from the image position) and
            // towards/away (measured poorly, from the bird's size). Each part only counts when it is
            // clearly bigger than its noise; otherwise size jitter on a perched bird reads as 30–60 km/h.
            let u = distance > 0 ? p / distance : SIMD3<Double>(0, 0, 1)
            let cov = track.filter.velocityCovariance
            let vRadial = simd_dot(v, u)
            let vLateral = v - vRadial * u
            let sigmaRadial = max(0, simd_dot(u, cov * u)).squareRoot()
            let sigmaLateral = max(0, (cov[0, 0] + cov[1, 1] + cov[2, 2] - sigmaRadial * sigmaRadial) / 2).squareRoot()
            let lateralReal = simd_length(vLateral) > max(minLateralSpeed, 3 * sigmaLateral)
            let radialReal = abs(vRadial) > max(Self.minRadialSpeed, 3 * sigmaRadial)
                && Self.distanceTrendIsReal(track.depthHistory, sign: vRadial)

            motion = (lateralReal ? vLateral : .zero) + (radialReal ? vRadial * u : .zero)
            // A clay in the air is never perched (at the top of its arc it may just be slow).
            perched = targetKind == .bird && !lateralReal && !radialReal
            speed = simd_length(motion)
            vertical = motion.z
            radial = radialReal ? vRadial : 0
            let horizontal = hypot(motion.x, motion.y)
            if horizontal > 0.7 {
                // World x = north, y = west  →  east = −y
                var deg = atan2(-motion.y, motion.x) * 180 / .pi
                if deg < 0 { deg += 360 }
                bearing = deg
            }
        }

        var species: String?, speciesConfidence: Float?
        if let best = track.bestSpecies, best.confidence >= showSpeciesAbove {
            species = SpeciesWingspan.displayName(best.label)
            speciesConfidence = best.confidence
        }
        let wingspan = track.wingspanInUse ?? presetSize
        // Distances are measured against the wingspan. A perched bird with folded wings shows only its
        // body, so it is nearer than that by body length ÷ wingspan. It is not moving, so scaling the
        // position at readout time is exact and the filter keeps running on one scale.
        var sizeUsed = wingspan
        let wPx = Double(track.rect.width * geometry.imageSize.width)
        let hPx = Double(track.rect.height * geometry.imageSize.height)
        if perched, let body = track.bodyLengthInUse, wPx <= Self.foldedMaxWidthToHeight * hPx {
            sizeUsed = body
            p *= body / wingspan
            distance = simd_length(p)
        }
        // Gun camera: the video arrives a little late, so move the bird to where it is now.
        let leadPosition = speed == nil ? p : p + motion * leadAhead
        // Birds: aim at the head, neck and chest rather than the middle of the box (wings and lower
        // body). Clays: the centre.
        let isClay = targetKind == .clay
        let target = isClay ? leadPosition
            : leadPosition + Self.vitalsOffset(rect: track.rect, distance: distance, motion: motion,
                                               perched: perched, known: speed != nil, geometry: geometry)
        let lead = LeadSolver.solve(position: target, velocity: speed == nil ? nil : motion,
                                    geometry: leadGeometry ?? geometry,
                                    body: isClay ? .clay(diameter: wingspan) : .bird(wingspan: wingspan),
                                    loadout: loadout)

        return BirdReadout(id: track.id, rect: track.rect, confidence: track.confidence,
                           distance: distance, heightAboveCamera: p.z,
                           speed: speed, bearing: bearing,
                           verticalSpeed: vertical, radialSpeed: radial, perched: perched,
                           species: species, speciesConfidence: speciesConfidence,
                           wingspan: wingspan,
                           wingspanFromSpecies: abs(wingspan - presetSize) > 1e-6,
                           lead: lead, isClay: isClay,
                           sizeUsed: sizeUsed, sizeIsBody: sizeUsed != wingspan)
    }
}
