from __future__ import annotations

from pathlib import Path

import opentimelineio as otio

from .schema import EditProject


def project_to_otio(project: EditProject) -> otio.schema.Timeline:
    """Convert a declarative EditProject AST into a Pixar/ASWF
    OpenTimelineIO Timeline for handoff to DaVinci Resolve / Premiere Pro.
    """
    fps = float(project.fps)
    timeline = otio.schema.Timeline(
        name=project.title,
        metadata={
            "studio": {
                "project_id": project.project_id,
                "channel_id": project.channel_id,
                "format": project.format,
                "width": project.width,
                "height": project.height,
            }
        },
    )

    video_track = otio.schema.Track(name="V1_Main", kind=otio.schema.TrackKind.Video)
    audio_track = otio.schema.Track(name="A1_Main", kind=otio.schema.TrackKind.Audio)

    smap = project.source_map()
    for scene in project.scenes:
        src = smap[scene.active_source_id]
        source_range = otio.opentime.TimeRange(
            start_time=otio.opentime.RationalTime(round(scene.source_in * fps), fps),
            duration=otio.opentime.RationalTime(round(scene.duration * fps), fps),
        )
        media_ref = otio.schema.ExternalReference(
            target_url=src.path,
            available_range=otio.opentime.TimeRange(
                start_time=otio.opentime.RationalTime(0, fps),
                duration=otio.opentime.RationalTime(round(src.vod_duration_sec * fps), fps),
            ),
        )

        # Attach captions & operations as OTIO markers so human editors see them in NLEs
        markers: list[otio.schema.Marker] = []
        for cap in scene.captions:
            markers.append(
                otio.schema.Marker(
                    name=f"[{cap.speaker_id}] {cap.text}",
                    marked_range=otio.opentime.TimeRange(
                        start_time=otio.opentime.RationalTime(round((scene.source_in + cap.start) * fps), fps),
                        duration=otio.opentime.RationalTime(round((cap.end - cap.start) * fps), fps),
                    ),
                    color=otio.schema.MarkerColor.CYAN if cap.style == "normal" else otio.schema.MarkerColor.RED,
                    metadata={"speaker_id": cap.speaker_id, "style": cap.style},
                )
            )
        for op in scene.operations:
            markers.append(
                otio.schema.Marker(
                    name=f"OP:{op.type}",
                    marked_range=otio.opentime.TimeRange(
                        start_time=otio.opentime.RationalTime(round((scene.source_in + op.time) * fps), fps),
                        duration=otio.opentime.RationalTime(1, fps),
                    ),
                    color=otio.schema.MarkerColor.YELLOW,
                    metadata=op.model_dump(),
                )
            )

        v_clip = otio.schema.Clip(
            name=scene.scene_id,
            media_reference=media_ref,
            source_range=source_range,
            markers=markers,
            metadata={"intent": scene.intent, "member_id": src.member_id},
        )
        a_clip = otio.schema.Clip(
            name=f"{scene.scene_id}_audio",
            media_reference=media_ref.deepcopy(),
            source_range=source_range,
        )
        video_track.append(v_clip)
        audio_track.append(a_clip)

    timeline.tracks.append(video_track)
    timeline.tracks.append(audio_track)
    return timeline


def export_project_to_otio(project: EditProject, output_path: Path) -> Path:
    """Serialize an EditProject to an .otio file on disk."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tl = project_to_otio(project)
    otio.adapters.write_to_file(tl, str(output_path))
    return output_path
