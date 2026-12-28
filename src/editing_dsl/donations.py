"""Donations on screen have exactly two looks: the original alert window zoomed
in, or the normalized overlay card. Never both at the same moment.

``unify_donations`` is the single place that enforces this. The director runs it
on every plan and the renderer runs it again, so review edits and old saved
projects come out in the same style.
"""

from __future__ import annotations

from .schema import CaptionItem, EditProject, MemePopupOp, Scene

DONATION_SPEAKER = "donation"
# A card left over next to a zoom for less than this is a flicker, not a caption.
_MIN_CARD_SEC = 1.0
# A popup turned into a card sits high in the picture, clear of the spoken line.
_POPUP_CARD_Y = 0.30


def donation_card(cap: CaptionItem) -> CaptionItem:
    """The normalized donation caption card representation."""
    return cap.model_copy(update={
        "kind": "chat_box", "style": "normal", "motion": None, "emphasis": None,
        "angle_deg": 0.0, "scale": 1.0, "speaker_uncertain": False,
    })


def _squash(text: str) -> str:
    return "".join((text or "").split())


def _popup_cards(scene: Scene, captions: list[CaptionItem]) -> list[CaptionItem]:
    """Old ``donation_alert`` popups become cards, unless a card already says it."""
    said = "".join(_squash(c.text) for c in captions)
    out = []
    for op in scene.operations:
        if not isinstance(op, MemePopupOp) or op.style != "donation_alert" or _squash(op.text) in said:
            continue
        out.append(donation_card(CaptionItem(
            start=op.time, end=op.time + op.duration, speaker_id=DONATION_SPEAKER,
            text=op.text, y_ratio=_POPUP_CARD_Y,
        )))
    return out


def _outside_zooms(card: CaptionItem, zooms: list[tuple[float, float]]) -> CaptionItem | None:
    """The card without the time a zoom already shows the donation; None if too little is left."""
    start, end = card.start, card.end
    for a, b in zooms:
        if b <= start or a >= end:
            continue
        if a - start >= end - b:
            end = a
        else:
            start = b
        if end - start < _MIN_CARD_SEC:
            return None
    if (start, end) == (card.start, card.end):
        return card
    return card.model_copy(update={"start": round(start, 3), "end": round(end, 3)})


def unify_donation_scene(scene: Scene) -> Scene:
    zooms = sorted(
        (op.time, op.time + op.duration) for op in scene.operations
        if getattr(op, "target", None) == "donation"
    )
    donations = [donation_card(c) for c in scene.captions if c.speaker_id == DONATION_SPEAKER]
    donations += _popup_cards(scene, donations)
    cards = [c for c in (_outside_zooms(c, zooms) for c in donations) if c is not None]
    captions = [c for c in scene.captions if c.speaker_id != DONATION_SPEAKER] + cards
    captions.sort(key=lambda c: (c.start, c.end))
    ops = [op for op in scene.operations
           if not (isinstance(op, MemePopupOp) and op.style == "donation_alert")]
    return scene.model_copy(update={"captions": captions, "operations": ops})


def unify_donations(project: EditProject) -> EditProject:
    return project.model_copy(update={"scenes": [unify_donation_scene(s) for s in project.scenes]})
