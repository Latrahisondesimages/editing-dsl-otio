from __future__ import annotations

from typing import Any, Annotated, Literal, Union, get_args
from pydantic import BaseModel, Field, field_validator, model_validator


class SourceAsset(BaseModel):
    source_id: str
    path: str
    member_id: str
    sync_offset_sec: float = 0.0
    # None = release status not verified.  The rights gate treats anything other
    # than an explicit True as a block, so an omitted flag cannot silently pass.
    vod_is_public: bool | None = None
    # Length of the *whole* original broadcast, for the 20% coverage rule.
    # None = unknown; the rights gate blocks rather than guessing a length.
    vod_duration_sec: float | None = Field(default=None, gt=0)
    content_tags: list[str] = Field(default_factory=list)


CaptionStyle = Literal["normal", "shock", "deadpan", "hype", "shout", "anger", "tremble", "laugh", "whisper"]
CAPTION_STYLES = get_args(CaptionStyle)
CaptionKind = Literal[
    "dialogue",
    "dialogue_pastel",
    "meta",
    "impact",
    "tsukkomi",
    "chat_box",
    "reaction",
]
CAPTION_KINDS = get_args(CaptionKind)


class CaptionItem(BaseModel):
    start: float = Field(..., ge=0)  # relative to scene start
    end: float = Field(..., gt=0)
    speaker_id: str
    text: str
    style: CaptionStyle = "normal"
    kind: CaptionKind | None = None
    # Optional explicit motion override (e.g. 'wobble'/'panic' for shouting, 'shrink_whisper' for shrinking shaky voice).
    motion: Literal["none", "shock", "shout", "anger", "tremble", "wobble", "panic", "shrink_whisper", "hype", "laugh",
                    "typewriter"] | None = None
    # Punchline keyword painted in the highlight colour (must be a substring of text).
    emphasis: str | None = Field(default=None, max_length=12)
    # Optional expressive layered positioning & tilt (for stacked/overlapping multi-member choruses).
    angle_deg: float = Field(default=0.0, ge=-35.0, le=35.0)
    x_ratio: float | None = Field(default=None, ge=0.05, le=0.95)
    y_ratio: float | None = Field(default=None, ge=0.25, le=0.82)
    scale: float = Field(default=1.0, ge=0.5, le=1.6)
    # Situation/META cards are narration, not someone talking, so they must not
    # borrow a member's face or name badge. In Shorts, character speaker pills
    # are disabled at the project level by default (`show_speaker_pill=False`).
    show_speaker: bool = True
    # Voice ID could not settle who said this: draw it in a neutral colour with no
    # name pill, and never cut to a face for it.
    speaker_uncertain: bool = False
    # Long-form. ``calm``: plain explanation, set in the small name bar, so the loud
    # captions keep their force. ``as_member``: the speaker is quoting this person
    # (or "other"), so the line takes that person's colour. ``shot``: how the picture
    # is framed from this line until the next one.
    calm: bool = False
    as_member: str | None = None
    shot: Literal["wide", "mid", "close", "left", "right", "push", "pull", "chat", "donation"] | None = None

    @model_validator(mode="after")
    def check_times(self) -> "CaptionItem":
        if self.end <= self.start:
            raise ValueError(f"Caption end ({self.end}) must be > start ({self.start})")
        return self


class CameraZoomOp(BaseModel):
    type: Literal["camera.zoom"] = "camera.zoom"
    time: float = Field(..., ge=0)
    duration: float = Field(..., gt=0)
    scale: float = Field(default=1.4, ge=1.0, le=3.0)
    roi: Literal["center", "bottom_right", "top_left"] = "center"
    easing: Literal["snap", "smooth_in", "crash_zoom"] = "snap"


class CameraReframeOp(BaseModel):
    """Director-authored reframing: which part of the source to show, when."""

    type: Literal["camera.reframe"] = "camera.reframe"
    time: float = Field(..., ge=0)
    duration: float = Field(..., gt=0)
    # Crop centre in the source frame: 0.0 left/top, 0.5 centre, 1.0 right/bottom.
    x_ratio: float = Field(default=0.5, ge=0.0, le=1.0)
    y_ratio: float = Field(default=0.5, ge=0.0, le=1.0)
    scale: float = Field(default=1.0, ge=1.0, le=4.5)
    # push / pull: the camera creeps in / out for the whole shot. punch: 9/10 of the way in
    # one frame, the rest in a third of a second.
    easing: Literal["snap", "punch", "smooth_in", "push", "pull"] = "snap"
    # True for the engine's speaker-focus face shots; they are rebuilt from the
    # captions whenever speakers change in review. Director reframes stay False.
    auto: bool = False
    # What this shot zooms into, when it is a chat / donation cutaway.
    target: Literal["chat", "donation"] | None = None
    # Where on screen the face belongs (x, y). Set on line shots; engines/render/aim.py measures the
    # face again before the render and moves the crop to put it there.
    face_at: tuple[float, float] | None = None


class CameraShakeOp(BaseModel):
    type: Literal["camera.shake"] = "camera.shake"
    time: float = Field(..., ge=0)
    duration: float = Field(..., gt=0)
    intensity: float = Field(default=8.0, ge=1.0, le=30.0)
    freq_hz: float = Field(default=18.0, ge=4.0, le=40.0)


class GlitchOp(BaseModel):
    """Scanline tearing: every row of the picture jumps sideways by a random amount,
    so all edges comb/tear (the "signal breaking" beat for shouting, rage, meltdowns)."""
    type: Literal["fx.glitch"] = "fx.glitch"
    time: float = Field(..., ge=0)
    duration: float = Field(..., gt=0, le=4.0)
    intensity: float = Field(default=18.0, ge=4.0, le=60.0)   # peak row shift in px at 1080w
    # horizontal: rows slide left/right (scanline tear). vertical: columns slide up/down
    # (the picture "drips"/rains). both: the two at once, the heaviest breakdown.
    direction: Literal["horizontal", "vertical", "both"] = "horizontal"
    # Tear the captions too (as in the reference meme edits). Title bands never tear.
    include_captions: bool = True
    seed: int = 0


class ColorGradeOp(BaseModel):
    type: Literal["fx.color_grade"] = "fx.color_grade"
    time: float = Field(..., ge=0)
    duration: float = Field(..., gt=0)
    preset: Literal["grayscale_deadpan", "flash_impact", "cool_freeze", "dark_menace"] = "grayscale_deadpan"

    @field_validator("preset", mode="before")
    @classmethod
    def _legacy_preset(cls, v):
        # Retired presets (too subtle to read on a phone) load as their nearest look.
        return {"warm_hype": "flash_impact", "vignette_focus": "grayscale_deadpan"}.get(v, v)


class MemePopupOp(BaseModel):
    type: Literal["overlay.meme_popup"] = "overlay.meme_popup"
    time: float = Field(..., ge=0)
    duration: float = Field(..., gt=0)
    text: str = Field(..., min_length=1)
    style: Literal[
        "stamp", "emoji_pop", "tsukkomi_tag", "donation_alert", "focus_circle"
    ] = "tsukkomi_tag"
    position: Literal["top_left", "top_right", "center_top", "bottom_right"] = "top_right"
    # donation_alert only: "닉네임 · 1,000치즈" line drawn above the original text.
    header: str | None = Field(default=None, max_length=40)


class AudioFxOp(BaseModel):
    type: Literal["audio.fx"] = "audio.fx"
    time: float = Field(..., ge=0)
    duration: float = Field(..., gt=0)
    effect: Literal["muffle"] = "muffle"

    @field_validator("effect", mode="before")
    @classmethod
    def _legacy_effect(cls, v):
        return "muffle" if v in ("echo", "bass_boost") else v


class BgmCutOp(BaseModel):
    type: Literal["audio.bgm_cut"] = "audio.bgm_cut"
    time: float = Field(..., ge=0)
    duration: float = Field(..., gt=0)


class ChatBurstOp(BaseModel):
    type: Literal["overlay.chat_burst"] = "overlay.chat_burst"
    time: float = Field(..., ge=0)
    duration: float = Field(..., gt=0)
    messages: list[str] = Field(..., min_length=1)
    position: Literal["top_left", "top_right", "bottom_left"] = "top_right"


class SourceMagnifierOp(BaseModel):
    """Crop a chat/donation/UI region from the raw source frame and pop it out magnified."""

    type: Literal["overlay.source_magnifier"] = "overlay.source_magnifier"
    time: float = Field(..., ge=0)
    duration: float = Field(..., gt=0)
    src_x: float = Field(default=0.86, ge=0.0, le=1.0)
    src_y: float = Field(default=0.14, ge=0.0, le=1.0)
    src_w: float = Field(default=0.24, gt=0.03, le=1.0)
    src_h: float = Field(default=0.18, gt=0.03, le=1.0)
    target_width_ratio: float = Field(default=0.78, ge=0.25, le=0.96)
    dst_x_ratio: float = Field(default=0.50, ge=0.05, le=0.95)
    dst_y_ratio: float = Field(default=0.38, ge=0.26, le=0.72)
    border_color: Literal["white", "yellow", "mint", "violet", "red"] = "white"
    dim_background: bool = True
    target: Literal["chat", "donation"] | None = None


class KkBurstOp(BaseModel):
    """Scattered 'ㅋ / ㅋㅋ / ㅋㅋㅋ' laugh particles bursting around the character."""

    type: Literal["overlay.kk_burst"] = "overlay.kk_burst"
    time: float = Field(..., ge=0)
    duration: float = Field(default=1.1, gt=0)
    intensity: Literal["light", "medium", "explosion"] = "medium"
    color: Literal["white", "yellow", "mint"] = "white"


class MiaPingOp(BaseModel):
    """Iconic LoL '?' Missing Ping ring & icon pop over nonsense/brain-freeze moments."""

    type: Literal["overlay.mia_ping"] = "overlay.mia_ping"
    time: float = Field(..., ge=0)
    duration: float = Field(default=1.0, gt=0)
    x_ratio: float = Field(default=0.64, ge=0.1, le=0.9)
    y_ratio: float = Field(default=0.38, ge=0.26, le=0.72)
    count: int = Field(default=1, ge=1, le=3)


class BonkSquashOp(BaseModel):
    """Comic toy hammer strike on character's head with elastic squash-and-stretch distortion."""

    type: Literal["camera.bonk_squash"] = "camera.bonk_squash"
    time: float = Field(..., ge=0)
    duration: float = Field(default=0.65, gt=0)
    x_ratio: float = Field(default=0.50, ge=0.15, le=0.85)
    y_ratio: float = Field(default=0.42, ge=0.26, le=0.72)
    squash_amount: float = Field(default=0.30, ge=0.10, le=0.45)


class SourceRequest(BaseModel):
    """Structured request from the Director asking the user for another member's VOD/POV."""

    member_id: str
    reason: str
    needed_timecode_hint: str
    requested_platforms: list[str] = Field(default_factory=lambda: ["youtube_vod", "chzzk_vod"])


class VfxStickerOp(BaseModel):
    """Clean transparent APNG/MOV full-band variety & atmosphere VFX overlay."""

    type: Literal["overlay.vfx_sticker"] = "overlay.vfx_sticker"
    time: float = Field(..., ge=0)
    duration: float = Field(default=1.0, gt=0)
    effect: Literal[
        "speedlines",
        "dark_menace",
        "sparkle_loop",
        "iris_out",
        "emote_exclaim",
        "emote_question",
        "emote_heart",
        "emote_sweat",
        "emote_anger",
    ] = "speedlines"

    @field_validator("effect", mode="before")
    @classmethod
    def _legacy_effect(cls, v):
        return "dark_menace" if v == "horror_noise" else v
    x_ratio: float = Field(default=0.50, ge=0.05, le=0.95)
    y_ratio: float = Field(default=0.50, ge=0.25, le=0.75)
    scale: float = Field(default=1.0, ge=0.4, le=2.0)


class BgmTrackOp(BaseModel):
    """Background music track bound to a catalog key with automatic ducking & BgmCutOp muting."""

    type: Literal["audio.bgm_track"] = "audio.bgm_track"
    track: str
    time: float = Field(default=0.0, ge=0)
    duration: float | None = Field(default=None, gt=0)
    gain_db: float = Field(default=-20.0, ge=-40.0, le=0.0)


class ImagePopupOp(BaseModel):
    """Pop a custom meme/fanart image (e.g. Hiyori's Ronaldo drawing) with clean white frame."""

    type: Literal["overlay.image_popup"] = "overlay.image_popup"
    time: float = Field(..., ge=0)
    duration: float = Field(default=2.0, gt=0)
    image_path: str
    x_ratio: float = Field(default=0.22, ge=0.05, le=0.95)
    y_ratio: float = Field(default=0.40, ge=0.26, le=0.72)
    width_ratio: float = Field(default=0.34, ge=0.12, le=0.75)
    border_px: int = Field(default=8, ge=0, le=20)
    # >0 turns the pop into an alpha fade (in at op.time, out ending at op.time+duration)
    # so a cut-out sticker can dissolve instead of vanishing on a hard cut.
    fade_in: float = Field(default=0.0, ge=0.0, le=2.0)
    fade_out: float = Field(default=0.0, ge=0.0, le=3.0)
    # The picture takes the whole screen for a moment (a stage photo the talk is about), creeping
    # in towards (x_ratio, y_ratio) of the picture. Captions stay on top.
    full_frame: bool = False


SPEAKER_CUTOUT_EXPRESSIONS = (
    "default",
    "laugh",
    "cry",
    "pout",
    "eat",
    "panic",
    "shock",
    "smug",
    "angry",
    "deadpan",
    "shy",
    "cheer",
    "sleepy",
    "think",
)


class SpeakerCutoutOp(BaseModel):
    """Contextual bust cutout pop-in when an off-screen member speaks (Director-judged, anti-spam)."""

    type: Literal["overlay.speaker_cutout"] = "overlay.speaker_cutout"
    time: float = Field(..., ge=0)
    duration: float = Field(default=1.8, gt=0)
    member_id: str
    expression: Literal[
        "default",
        "laugh",
        "cry",
        "pout",
        "eat",
        "panic",
        "shock",
        "smug",
        "angry",
        "deadpan",
        "shy",
        "cheer",
        "sleepy",
        "think",
    ] = "default"
    variant: int | None = Field(default=None, ge=1, le=9)
    side: Literal["left", "right"] = "left"
    scale: float = Field(default=0.28, ge=0.18, le=0.40)
    motion: Literal["slide", "pop", "bounce"] = "slide"


class StageOp(BaseModel):
    """Long-form story re-enactment: the people in the story, full screen, for a quoted line."""

    type: Literal["overlay.stage"] = "overlay.stage"
    time: float = Field(..., ge=0)
    duration: float = Field(default=2.5, gt=0)
    background: Literal["blur", "dark", "memory", "color"] = "blur"
    left: str | None = None
    left_expression: str = "default"
    right: str | None = None
    right_expression: str = "default"
    # The streamer's own face at this second of the broadcast, instead of a stored drawing.
    left_t: float | None = Field(default=None, ge=0)
    right_t: float | None = Field(default=None, ge=0)
    left_file: str | None = None      # filled in just before the render (engines/render/supply.py)
    right_file: str | None = None
    # Who is talking; the other one stands back in shade. None = both the same.
    focus: Literal["left", "right"] | None = None


class PropOp(BaseModel):
    """A picture of what the talk is about. It is looked up just before the render (engines/render/supply.py)."""

    type: Literal["overlay.prop"] = "overlay.prop"
    time: float = Field(..., ge=0)
    duration: float = Field(default=2.5, gt=0)
    ko: str = Field(..., min_length=1, max_length=30)
    en: str = Field(default="", max_length=60)
    kind: Literal["thing", "meme"] = "thing"
    look: Literal["cutout", "photo"] = "cutout"
    side: Literal["left", "right"] = "left"


class LetterboxOp(BaseModel):
    """Film bars slide over the top and bottom: a mock-serious or dramatic stretch."""

    type: Literal["fx.letterbox"] = "fx.letterbox"
    time: float = Field(..., ge=0)
    duration: float = Field(default=4.0, gt=0)


class SpotlightOp(BaseModel):
    """Everything but one spot of the finished picture goes dark."""

    type: Literal["fx.spotlight"] = "fx.spotlight"
    time: float = Field(..., ge=0)
    duration: float = Field(default=2.5, gt=0)
    x_ratio: float = Field(default=0.5, ge=0.0, le=1.0)
    y_ratio: float = Field(default=0.42, ge=0.0, le=1.0)
    radius: float = Field(default=0.34, ge=0.12, le=0.6)     # of the frame height


class BigWordOp(BaseModel):
    """One feeling as a huge word across the lower half while everything else goes grey."""

    type: Literal["overlay.big_word"] = "overlay.big_word"
    time: float = Field(..., ge=0)
    duration: float = Field(default=1.3, gt=0)
    text: str = Field(..., min_length=1, max_length=7)
    tone: Literal["white", "red"] = "white"


class SourceBox(BaseModel):
    x: float = Field(..., ge=0.0, le=1.0)      # top-left corner, source ratios
    y: float = Field(..., ge=0.0, le=1.0)
    w: float = Field(..., gt=0.02, le=1.0)
    h: float = Field(..., gt=0.02, le=1.0)


class SplitOp(BaseModel):
    """Two parts of the broadcast side by side: two people talking, or a face and what it reacts to."""

    type: Literal["overlay.split"] = "overlay.split"
    time: float = Field(..., ge=0)
    duration: float = Field(default=3.0, gt=0)
    left: SourceBox
    right: SourceBox


class FreezeFrameOp(BaseModel):
    """Hold the exact reaction frame for 0.5~1.0s with a short tsukkomi line.

    The held frame is inserted (the scene gets longer by ``duration``); audio is
    silent while frozen so the beat lands as a pause, not a stutter.
    """

    type: Literal["fx.freeze_frame"] = "fx.freeze_frame"
    time: float = Field(..., ge=0)
    duration: float = Field(default=0.7, ge=0.3, le=1.5)
    text: str = Field(default="", max_length=16)
    zoom: float = Field(default=1.15, ge=1.0, le=1.6)


class SpeedRampOp(BaseModel):
    """Re-time a span: ``replay_slow`` plays it, then shows it again at 0.5x
    ("다시 보기"); ``fast_forward`` plays it at 2x with "(빨리감기)"."""

    type: Literal["fx.speed_ramp"] = "fx.speed_ramp"
    time: float = Field(..., ge=0)
    duration: float = Field(..., gt=0.2, le=20.0)
    mode: Literal["replay_slow", "fast_forward"] = "replay_slow"
    rate: float = Field(default=0.5, ge=0.25, le=4.0)
    label: str = Field(default="", max_length=12)

    @property
    def added_sec(self) -> float:
        if self.mode == "replay_slow":
            return self.duration / self.rate
        return -(self.duration - self.duration / self.rate)


class BlurRegionOp(BaseModel):
    """Mosaic/blur a rectangle of the *source* frame (nicknames, personal info, UI)."""

    type: Literal["fx.blur_region"] = "fx.blur_region"
    time: float = Field(default=0.0, ge=0)
    duration: float = Field(..., gt=0)
    # Rectangle in source-frame ratios (top-left corner + size).
    x: float = Field(..., ge=0.0, le=1.0)
    y: float = Field(..., ge=0.0, le=1.0)
    w: float = Field(..., gt=0.01, le=1.0)
    h: float = Field(..., gt=0.01, le=1.0)
    mode: Literal["mosaic", "blur"] = "mosaic"


class SfxOp(BaseModel):
    type: Literal["audio.sfx"] = "audio.sfx"
    asset: str
    time: float = Field(..., ge=0)
    gain_db: float = -16.0


Operation = Annotated[
    Union[
        CameraZoomOp,
        CameraReframeOp,
        CameraShakeOp,
        BonkSquashOp,
        GlitchOp,
        ColorGradeOp,
        BgmCutOp,
        BgmTrackOp,
        ChatBurstOp,
        SourceMagnifierOp,
        KkBurstOp,
        MiaPingOp,
        VfxStickerOp,
        ImagePopupOp,
        SpeakerCutoutOp,
        StageOp,
        PropOp,
        MemePopupOp,
        SfxOp,
        AudioFxOp,
        FreezeFrameOp,
        BlurRegionOp,
        SpeedRampOp,
        LetterboxOp,
        SpotlightOp,
        SplitOp,
        BigWordOp,
    ],
    Field(discriminator="type"),
]


class JumpCut(BaseModel):
    """A span (scene-relative, pre-cut time) removed from the output: dead air or filler."""

    start: float = Field(..., ge=0)
    end: float = Field(..., gt=0)


BOX_LEAD_SEC = 0.86          # the "box" change stands this long before its scene (render/clip_cards.py)


class Scene(BaseModel):
    scene_id: str
    active_source_id: str
    source_in: float = Field(..., ge=0)
    source_out: float = Field(..., gt=0)
    intent: str = "general"
    transition_in: Literal["cut", "flash_white", "pixel_dissolve", "dissolve", "fade_black", "whip", "push_up",
                           "zoom_in", "iris", "glitch", "box"] = "cut"
    captions: list[CaptionItem] = Field(default_factory=list)
    operations: list[Operation] = Field(default_factory=list)
    # Long-form YouTube chapter title for this scene (None = continues the previous one).
    chapter: str | None = None
    # Collections: whose clip this is and the day of its broadcast ("12.14 방송"), when the clips differ.
    member_id: str | None = None
    broadcast_label: str | None = Field(default=None, max_length=16)
    # Long-form time jump between this scene and the previous one, e.g. "(30분 뒤)":
    # rendered as a pixel wipe + card at the head of the scene.
    time_skip: str | None = Field(default=None, max_length=12)
    # Dead air / filler spans cut out of the rendered clip (sorted, non-overlapping).
    jump_cuts: list[JumpCut] = Field(default_factory=list)

    @field_validator("transition_in", mode="before")
    @classmethod
    def _legacy_transition(cls, v):
        return "pixel_dissolve" if v == "crossfade" else v

    @property
    def duration(self) -> float:
        """Source span length; every caption/op time lives on this timeline."""
        return round(self.source_out - self.source_in, 4)

    @property
    def lead_sec(self) -> float:
        """What stands before the scene's own first frame."""
        return BOX_LEAD_SEC if self.transition_in == "box" else 0.0

    @property
    def output_duration(self) -> float:
        """Length of the rendered clip: jump cuts removed, freeze frames added."""
        cut = sum(max(0.0, min(j.end, self.duration) - j.start) for j in self.jump_cuts)
        held = sum(op.duration for op in self.operations if op.type == "fx.freeze_frame")
        ramp = sum(op.added_sec for op in self.operations if op.type == "fx.speed_ramp")
        return round(self.lead_sec + self.duration - cut + held + ramp, 4)

    def map_time(self, t: float) -> float:
        """Scene time (pre-cut) -> rendered clip time."""
        out = t + self.lead_sec
        for j in self.jump_cuts:
            if t >= j.end:
                out -= j.end - j.start
            elif t > j.start:
                out -= t - j.start
        for op in self.operations:
            if op.type == "fx.freeze_frame" and t > op.time:
                out += op.duration
            elif op.type == "fx.speed_ramp":
                end = op.time + op.duration
                if op.mode == "fast_forward" and t > op.time:
                    out -= (min(t, end) - op.time) * (1 - 1 / op.rate)
                elif op.mode == "replay_slow" and t >= end:
                    out += op.added_sec
        return round(max(0.0, out), 4)

    @model_validator(mode="after")
    def validate_scene_bounds(self) -> "Scene":
        if self.source_out <= self.source_in:
            raise ValueError(
                f"Scene {self.scene_id}: source_out ({self.source_out}) must be > source_in ({self.source_in})"
            )
        dur = self.duration
        for cap in self.captions:
            if cap.end > dur + 0.05:
                raise ValueError(
                    f"Scene {self.scene_id}: caption end ({cap.end}) exceeds scene duration ({dur})"
                )
        for op in self.operations:
            if op.time > dur:
                raise ValueError(
                    f"Scene {self.scene_id}: operation {op.type} at {op.time}s exceeds scene duration ({dur})"
                )
        return self


class EditProject(BaseModel):
    project_id: str
    channel_id: str
    title: str
    format: Literal["longform", "shorts"] = "longform"
    layout_mode: Literal[
        "full_bleed", "blur_pad", "split_top_bottom", "title_bands"
    ] = "full_bleed"
    shorts_template: str = "aose_title_bands"
    # Protagonist member id driving the unified-yet-member-specific video theme.
    primary_member_id: str | None = None
    # Structured requests when the Director needs another member's VOD/POV for cross-cutting.
    source_requests: list[SourceRequest] = Field(default_factory=list)
    # None -> False for shorts (9/12 viral Shorts use no speaker pill), True for longform.
    show_speaker_pill: bool | None = None
    # Horizontal centre (0..1 of source width) of the default crop in cropped layouts.
    # None = centre crop. Set so the VTuber avatar is not cut off.
    frame_x: float | None = Field(default=None, ge=0.0, le=1.0)
    # Speaker-focus framing inputs ({"pov": member id, "avatar_box": {...}}) kept so
    # face shots can be rebuilt after review edits. None = automatic framing off.
    auto_framing: dict[str, Any] | None = None
    # Long-form: when the stream was, shown as the video opens ("2026.12.21 방송").
    broadcast_label: str | None = Field(default=None, max_length=24)
    # A song plays behind the talk all through the broadcast: taken out before the render.
    remove_song: bool = False
    # Long-form: the kind of video this is (engines/director/video_formats.py).
    video_format: str | None = Field(default=None, max_length=20)
    # Long-form: what this video is about, large under the date ("후야와 단둘이 듀엣").
    subtitle: str | None = Field(default=None, max_length=30)
    top_banner_text: str | None = None
    bottom_banner_text: str | None = None
    # None = format default (Shorts -14 LUFS, long-form -16); set explicitly to override.
    normalize_lufs: float | None = None
    # Seconds of end-screen card appended (long-form, room for YouTube end elements).
    end_screen_sec: float = Field(default=0.0, ge=0.0, le=20.0)
    # Shorts: soften the last/first audio edges so the auto-loop does not click.
    loop_seam: bool | None = None
    fps: int = 30
    width: int = 1280
    height: int = 720
    sources: list[SourceAsset] = Field(..., min_length=1)
    scenes: list[Scene] = Field(..., min_length=1)
    # Per-project override of the channel's visual skin (None = use the channel's).
    visual_theme: str | None = None
    pixel_skin: str | None = None
    uses_official_logo: bool = False
    is_monetized: bool = True
    new_ip_age_days: int | None = None
    human_approved: bool = False

    @property
    def speaker_pill_enabled(self) -> bool:
        if self.show_speaker_pill is not None:
            return self.show_speaker_pill
        return self.format != "shorts"

    @property
    def total_duration(self) -> float:
        return round(sum(s.output_duration for s in self.scenes) + self.end_screen_sec, 4)

    def source_map(self) -> dict[str, SourceAsset]:
        return {s.source_id: s for s in self.sources}

    @model_validator(mode="after")
    def validate_references(self) -> "EditProject":
        smap = self.source_map()
        for sc in self.scenes:
            if sc.active_source_id not in smap:
                raise ValueError(
                    f"Scene {sc.scene_id} references unknown source_id '{sc.active_source_id}'"
                )
        return self
