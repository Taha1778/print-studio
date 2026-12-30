# 3MF colour preservation

Updated 3 December 2026. Scope: upload analysis, a private colour-accurate preview and per-region filament selection. This does not certify slicer output or physical printability; live checkout/pricing remain deferred.

## Supported paths

- Standard 3MF base-material / flat vertex-colour regions retain the native loader path.
- Bambu `Metadata/project_settings.config` supplies the filament palette. Only slots actually assigned to model surfaces are offered, not every unused project spool.
- Object defaults and per-part `extruder` settings in `Metadata/model_settings.config` are resolved through the build/component graph, including external `p:path` parts, repeated instances and transforms.
- Triangle `paint_color` (and the equivalent namespaced `mmu_segmentation` when stored in a Bambu-style package) takes precedence over the inherited part slot. State zero inherits the part default.
- Split paint trees preserve the location and winding of each coloured subtriangle. All three split shapes, recursive subdivision, extended states and malformed streams are covered by tests.
- Logical filament slots remain independent even when their RGB values are identical. `analysis.sourceRegions` contains stable slot IDs, labels and original screen colours. `sourceColors` stays a backwards-compatible list of actual RGB values.
- Simple slicer modifier volumes without colour overrides are excluded from the printable preview and flagged internally for production review. They remain present in the untouched original.

## Files and access

`shop_3mf.py` builds a separate standard 3MF preview with decoded material names (`bambu-slot-N`). The worker validates this preview and writes `<item>.preview.3mf` atomically with private permissions. The original upload is unchanged. The authenticated, owner-scoped file route serves the derived file only with `?preview=3`; `?download` always serves the original. Both files follow the same retention/deletion lifecycle. No public preview URLs are issued.

Analysis normalizer version 3 distinguishes the new results. The API checks complete source-region mappings before approval. Existing active 3MF drafts, when reprocessed, must have stale colour approvals/maps cleared. Placed orders must not be changed. No active 3MF drafts existed at the deployment check.

## Explicit limits

Four assigned filaments maximum online, matching the selected A1/AMS lite workflow. Negative solids, modifier-based colour overrides, mixed proprietary painting plus standard material tables, textured/blended materials, unsupported extensions, malformed paint streams and missing component/filament references require manual handling rather than silently losing regions. Deep/large expansion is bounded. Ordinary topology uncertainty still goes to production review without calling the upload broken.

The converter does not modify the production original or apply chosen shop filament IDs into a Bambu project. The original plus the saved slot-to-filament map is the production-service handoff. End-to-end physical slicing/stock/pricing validation remains dependent on that service.

## Evidence

- Backend suite: 140 tests, including decoded split geometry, area/winding, used slots, identical-RGB slots, unchanged originals, external parts/transforms, standard-colour compatibility, malformed streams, negative parts and missing references.
- Isolated browser: `web/tests/bambu-color-preview.cjs` tests four detected regions, partial-map approval blocking, full-map approval, desktop/mobile preview and no JavaScript errors. The fixture is authored locally against the wire format; it is not a Bambu Studio screenshot comparison.
- All retained uploaded 3MF examples load: these Bambu examples use one assigned slot despite listing other available filaments. The Prusa example without proprietary painting retains the native path.
- Real public Bambu project from [issue 9403](https://github.com/bambulab/BambuStudio/issues/9403): two detected slots; 225,154 triangles; bounds 60.00099 × 31.004 × 48 mm.
- Real public Bambu project from [issue 7095](https://github.com/bambulab/BambuStudio/issues/7095): 106 painted faces, including 14 split-paint encodings; two detected slots; 127,003 output triangles; source modifiers retained only in the original and flagged for production review. These downloaded examples stay in the private QA directory and are not redistributed in the repository.

## Wire-format references

Bambu Studio's [TriangleSelector.cpp](https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/TriangleSelector.cpp) defines subdivision and paint-state decoding. [Model.cpp](https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/Model.cpp) defines reversed hexadecimal serialization. [bbs_3mf.cpp](https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/Format/bbs_3mf.cpp) defines project metadata and paint attributes. The implementation interprets that file format independently; no original model repair takes place.

Live deployment check: `web/tests/bambu-live-preview.cjs` passed using the existing QA account on the Tailscale HTTPS shop. Verified four regions, saved slot mappings, derived preview, byte-identical original, anonymous denial for both file forms and no page errors. Fixture item removed through the QA account afterward.
