The iOS build puts the Core ML models here: `BirdModel.mlpackage` (exported from
`models/BirdModel.pt` by `scripts/export_yolo26.py`), plus `BirdSpecies` and `ClayDetector`
copied from `models/`. Xcode compiles each into a `.mlmodelc` that the app loads by name.
