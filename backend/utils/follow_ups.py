"""Conversational follow-up & consent confirmation helpers (Indonesian + regional variants)."""

from __future__ import annotations

import re

OFFER_MARKER = "💬"

# Affirmation matches Indonesian + common regional Indonesian responses (single or combined, e.g. "ya setuju", "nggih setuju", "muhun mangga")
_AFFIRM_WORD = (
    r"(?:ya+|iy+a+|iyes|y|yup|yap|yoi|boleh|mau|oke+|okeh|ok|okay|okey|siap|lanjut|lanjutkan|tentu|"
    r"silakan|silahkan|gas+|betul|benar|setuju+|satuju|sarujuk|saruju|acc|deal|aktif|aktifkan|simpan|"
    r"nggih|injih|iyo+|monggo|muhun|sumuhun|enya|mangga|inggih|yes|yeah|yep|sure|agree)"
)
_POLITE_TAIL = r"(?:dong|deh|tolong|please|saja|aja|kak|min|sih|banget|lah|pak|bu|mas|mbak|kang|teh|da|uni)"

GRATITUDE_RE = re.compile(
    r"(?i)\b(?:terima\s*kasih|terimakasih|makasih|makasi|trims|tengkyu|matur\s*nuwun|hatur\s*nuhun|"
    r"suksma|tarimo\s*kasiah|mauliate|sakalangkong|thanks|thank\s+you|thx)\b"
)

AFFIRM_RE = re.compile(
    rf"^\s*{_AFFIRM_WORD}(?:[\s,]+(?:{_AFFIRM_WORD}|{_POLITE_TAIL})){{0,4}}\s*[.!?]*\s*$",
    re.IGNORECASE,
)

_DECLINE_WORD = (
    r"(?:tidak|tdk|ga|gak|nggak|ngga|enggak|engga|no|nope|nah|nanti|ndak|tolak|batal|jangan|"
    r"mboten|boten|ora|henteu|teu|alok|indak|sing|ten)"
)
_DECLINE_TAIL = r"(?:setuju|usah|perlu|dulu|deh|kok|kak|min|saja|aja|terima\s+kasih|makasih|thanks|ya|pak|bu|mas|mbak|kang|teh|simpan)"

DECLINE_RE = re.compile(
    rf"^\s*{_DECLINE_WORD}(?:[\s,]+(?:{_DECLINE_WORD}|{_DECLINE_TAIL})){{0,4}}\s*[.!?]*\s*$",
    re.IGNORECASE,
)


def extract_executed_topics(history: str) -> set[str]:
    """Identify which topics/actions were already asked or answered in conversation history."""
    if not history:
        return set()
    hist_l = history.lower()
    executed: set[str] = set()
    if re.search(r"mitigasi.*gempa|panduan.*gempa|keselamatan.*gempa|aftershocks|drop, cover", hist_l):
        executed.add("quake_mitigation")
    if re.search(r"daftar.*gempa|kejadian gempa|catatan gempa|analisis geologi kejadian gempa", hist_l):
        executed.add("quake_list")
        executed.add("quake_latest")
    if re.search(r"gerakan tanah|tanah longsor|sigertan", hist_l):
        if re.search(r"mitigasi.*gerakan tanah|rekomendasi teknis mitigasi", hist_l):
            executed.add("ground_movement_mitigation")
        if re.search(r"laporan tanggap|kejadian gerakan tanah", hist_l):
            executed.add("ground_movement_latest")
            executed.add("ground_movement_list")
    if re.search(r"erupsi.*terakhir|catatan erupsi|letusan terakhir|tinggi kolom abu", hist_l):
        executed.add("erupt_history")
    if re.search(r"status.*level|rekomendasi resmi pvmbg|tingkat aktivitas", hist_l):
        executed.add("status")
    if re.search(r"terdekat adalah|jarak.*km|posisi anda", hist_l):
        executed.add("nearest")
        executed.add("safety")
    return executed
