from __future__ import annotations

from pathlib import Path

import numpy as np
import opentimelineio as otio
import pytest
from pydantic import ValidationError
from scipy.io import wavfile

from editing_dsl.critic import joins, sync_check
from editing_dsl.donations import unify_donations
from editing_dsl.otio_export import export_project_to_otio, project_to_otio
from editing_dsl.schema import (
    CameraReframeOp,
    CameraZoomOp,
    CaptionItem,
    EditProject,
    MemePopupOp,
    Scene,
    SfxOp,
    SourceAsset,
)


def _sample_project(source_path: str = "/media/vod_01.mp4") -> EditProject:
    return EditProject(
        project_id="proj-001",
        channel_id="demo_channel",
        title="Demo Highlight Cut",
        format="shorts",
        width=1080,
        height=1920,
        fps=30,
        sources=[
            SourceAsset(
                source_id="src1",
                path=source_path,
                member_id="host_a",
                vod_is_public=True,
                vod_duration_sec=300.0,
            )
        ],
        scenes=[
            Scene(
                scene_id="s1",
                active_source_id="src1",
                source_in=10.0,
                source_out=22.0,
                intent="opening hook",
                captions=[
                    CaptionItem(start=0.5, end=2.5, speaker_id="host_a", text="Wait what just happened", style="shock"),
                    CaptionItem(start=3.0, end=5.5, speaker_id="donation", text="Nice save!"),
                ],
                operations=[
                    CameraZoomOp(time=0.5, duration=1.5, scale=1.35, easing="snap"),
                    SfxOp(time=0.5, asset="boom"),
                    MemePopupOp(time=3.2, duration=2.0, style="donation_alert", text="Nice save!"),
                ],
            )
        ],
    )


def test_schema_validation_and_discriminated_union() -> None:
    proj = _sample_project()
    assert proj.scenes[0].duration == pytest.approx(12.0)
    assert len(proj.scenes[0].operations) == 3

    dumped = proj.model_dump()
    reloaded = EditProject.model_validate(dumped)
    assert reloaded.project_id == "proj-001"
    assert isinstance(reloaded.scenes[0].operations[0], CameraZoomOp)

    with pytest.raises(ValidationError):
        CaptionItem(start=3.0, end=2.0, speaker_id="host_a", text="bad timing")


def test_otio_export_and_roundtrip(tmp_path: Path) -> None:
    proj = _sample_project()
    tl = project_to_otio(proj)
    assert len(tl.tracks) == 2
    v_track, a_track = tl.tracks
    assert v_track.name == "V1_Main"
    assert a_track.name == "A1_Main"
    assert len(v_track) == 1
    assert len(v_track[0].markers) == 5  # 2 captions + 3 operations

    out_path = tmp_path / "demo.otio"
    export_project_to_otio(proj, out_path)
    assert out_path.exists()

    loaded = otio.adapters.read_from_file(str(out_path))
    assert loaded.name == "Demo Highlight Cut"
    assert len(loaded.tracks[0][0].markers) == 5


def test_unify_donations_dedup_and_zoom_exclusion() -> None:
    proj = _sample_project()
    unified = unify_donations(proj)
    sc = unified.scenes[0]
    # Duplicate donation_alert popup should be stripped
    assert not any(isinstance(op, MemePopupOp) and op.style == "donation_alert" for op in sc.operations)
    don_caps = [c for c in sc.captions if c.speaker_id == "donation"]
    assert len(don_caps) == 1
    assert don_caps[0].kind == "chat_box"

    # When a donation zoom covers the card interval, overlapping card is trimmed away
    with_zoom = proj.model_copy(
        update={
            "scenes": [
                proj.scenes[0].model_copy(
                    update={
                        "operations": [
                            CameraReframeOp(time=3.0, duration=2.5, scale=2.0, target="donation"),
                        ]
                    }
                )
            ]
        }
    )
    unified_zoom = unify_donations(with_zoom)
    assert [c for c in unified_zoom.scenes[0].captions if c.speaker_id == "donation"] == []


def test_sync_check_detects_fft_drift(tmp_path: Path) -> None:
    sr = sync_check.SR
    rng = np.random.default_rng(42)
    source = rng.standard_normal(sr * 15).astype(np.float32) * 0.25
    # Slice [2.0s, 10.0s] from source and shift audio +0.35s late in rendered video
    drift_sec = 0.35
    cut = source[int(2.0 * sr) : int(10.0 * sr)]
    rendered = np.zeros(len(cut) + int(1.0 * sr), dtype=np.float32)
    shift = int(drift_sec * sr)
    rendered[shift : shift + len(cut)] = cut

    src_wav = tmp_path / "source.wav"
    out_wav = tmp_path / "rendered.wav"
    wavfile.write(src_wav, sr, source)
    wavfile.write(out_wav, sr, rendered)

    proj = EditProject(
        project_id="sync-test",
        channel_id="demo",
        title="Sync Drift Test",
        format="shorts",
        sources=[SourceAsset(source_id="s", path=str(src_wav), member_id="host", vod_is_public=True, vod_duration_sec=15.0)],
        scenes=[
            Scene(
                scene_id="sc1",
                active_source_id="s",
                source_in=2.0,
                source_out=10.0,
                captions=[CaptionItem(start=1.0, end=2.5, speaker_id="host", text="hello world")],
            )
        ],
    )
    report = sync_check.check(proj, out_wav)
    assert report["lines"] == 1
    assert report["middle"] == pytest.approx(drift_sec, abs=0.02)
    assert len(report["off"]) == 1


def test_joins_detects_stray_syllable_at_cut() -> None:
    words = [
        (0.0, 0.5, "안녕"),
        (0.5, 1.0, "하세요"),
        (1.05, 1.35, "잠깐"),  # stray leaked word right at end cut boundary
    ]
    captions = [(0.0, 1.0, "안녕하세요")]
    found = joins.let_in(words, captions, a=0.0, b=1.4)
    assert len(found) == 1
    assert found[0][1] == "잠깐"
