# editing-dsl-otio

![Tests](https://img.shields.io/badge/Tests-5_passed-10B981?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063?style=flat-square&logo=pydantic&logoColor=white)
![OpenTimelineIO](https://img.shields.io/badge/OpenTimelineIO-ASWF-0EA5E9?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-blue?style=flat-square)

**Declarative, strongly-typed video editing AST** built on **Pydantic v2**, featuring **OpenTimelineIO** export for DaVinci Resolve / Premiere Pro handoff, overlay normalization, and **signal-level critics** for post-render AV-sync drift and cut-boundary syllable leakage.

Designed as an intermediate representation (IR) between LLM editing directors and deterministic NLE / FFmpeg backends—so every cut, caption, camera move, and audio cue is schema-validated before rendering.

---

## Architecture

```mermaid
flowchart LR
    Agent["LLM Director / Editor"] --> AST["EditProject AST<br/>(Pydantic v2)<br/>editing_dsl.schema"]
    AST --> Norm["Overlay Normalizer<br/>editing_dsl.donations"]
    Norm --> OTIO["OpenTimelineIO Exporter<br/>editing_dsl.otio_export<br/>(.otio Timeline + Markers)"]
    Norm --> Critic["Post-Render Critics<br/>editing_dsl.critic"]
    Critic --> Sync["FFT Cross-Correlation<br/>AV-Sync Drift (sync_check.py)"]
    Critic --> Joins["Cut-Boundary Slip Detector<br/>(joins.py)"]
```

### Core Components

- **`editing_dsl.schema`** — Strongly-typed `EditProject`, `SourceAsset`, `Scene`, `CaptionItem`, and discriminated-union editing operations (`CameraZoomOp`, `CameraReframeOp`, `CameraShakeOp`, `GlitchOp`, `BgmCutOp`, `SfxOp`, `MemePopupOp`, etc.) with strict timestamp/range invariants.
- **`editing_dsl.otio_export`** — Compiles `EditProject` into a Pixar/ASWF `opentimelineio.schema.Timeline` with frame-accurate `RationalTime` ranges on `V1_Main`/`A1_Main` tracks and color-coded markers preserving speaker IDs, styles, and operation payloads for human NLE editors.
- **`editing_dsl.donations`** — Single-source-of-truth normalizer ensuring alert popups and zoomed alert windows never overlap/flicker on screen (`unify_donations`).
- **`editing_dsl.critic.sync_check`** — Normalized FFT cross-correlation (`scipy.signal.fftconvolve`) comparing source speech slices against the rendered output to detect cumulative frame-rounding or padding drift down to milliseconds (flags errors > `120 ms`).
- **`editing_dsl.critic.joins`** — Inspects uncut source windows around edit join boundaries via `difflib.SequenceMatcher` opcode alignment to flag stray leaked syllables clipped by early/late cuts.

---

## Quickstart

```bash
pip install -e ".[dev]"
pytest -v
```

### Example: Validate AST & Export `.otio`

```python
from pathlib import Path
from editing_dsl.schema import EditProject, SourceAsset, Scene, CaptionItem, CameraZoomOp
from editing_dsl.donations import unify_donations
from editing_dsl.otio_export import export_project_to_otio

project = EditProject(
    project_id="proj-001",
    channel_id="demo",
    title="Highlight Cut",
    format="shorts",
    sources=[
        SourceAsset(
            source_id="vod1",
            path="/media/source.mp4",
            member_id="host_a",
            vod_is_public=True,
            vod_duration_sec=600.0,
        )
    ],
    scenes=[
        Scene(
            scene_id="s1",
            active_source_id="vod1",
            source_in=42.0,
            source_out=54.0,
            captions=[CaptionItem(start=0.5, end=2.5, speaker_id="host_a", text="Wait—what?!", style="shock")],
            operations=[CameraZoomOp(time=0.5, duration=1.2, scale=1.35, easing="snap")],
        )
    ],
)

project = unify_donations(project)
export_project_to_otio(project, Path("out/highlight.otio"))
```

### Example: Post-Render AV-Sync Drift Audit

```python
from pathlib import Path
from editing_dsl.critic import sync_check

report = sync_check.check(project, Path("out/rendered.mp4"))
# {"lines": 12, "middle": 0.008, "off": []}
```

---

## Project Layout

```text
editing-dsl-otio/
├── src/editing_dsl/
│   ├── schema.py            # Pydantic v2 editing AST & discriminated unions
│   ├── otio_export.py       # OpenTimelineIO timeline compiler
│   ├── donations.py         # Alert/overlay mutual-exclusion normalizer
│   └── critic/
│       ├── sync_check.py    # FFT cross-correlation AV-sync drift detector
│       └── joins.py         # Cut-boundary stray-syllable detector
├── tests/test_editing_dsl.py
├── pyproject.toml
└── .github/workflows/ci.yml
```

## License

MIT © 2026 Latrahisondesimages
