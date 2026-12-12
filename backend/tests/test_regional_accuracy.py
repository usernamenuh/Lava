"""Regression coverage for language routing and factual translation boundaries."""

import json
import re
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services.regional_language import (  # noqa: E402
    SUPPORTED_LANGUAGES,
    detect_and_translate_to_indonesian,
    detect_regional_language_heuristic,
    localize_response,
)
from utils.extraction import detect_volcano_codes, restore_volcano_entities, shield_volcano_entities  # noqa: E402


VOLCANOES = [
    {"ga_code": "IBU", "ga_nama_gapi": "Ibu"},
    {"ga_code": "MER", "ga_nama_gapi": "Merapi"},
    {"ga_code": "MAR", "ga_nama_gapi": "Marapi"},
    {"ga_code": "LWK", "ga_nama_gapi": "Lewotobi Laki-laki"},
    {"ga_code": "LWP", "ga_nama_gapi": "Lewotobi Perempuan"},
    {"ga_code": "KLD", "ga_nama_gapi": "Kelud"},
]


@pytest.mark.parametrize(("text", "expected"), [
    ("Kumaha aktivitas gunung ibu", ["IBU"]),
    ("Gunung Ibu dan Kelut", ["IBU", "KLD"]),
    ("status Lewotobi Perempuan", ["LWP"]),
    ("status Sorik Marapi", ["SOR"]),
    ("gunung marapi dan merapi", ["MAR", "MER"]),
    ("Ibu saya bertanya tentang Gunung Ibu", ["IBU"]),
    ("ibu saya tinggal di sleman", None),
    ("iya terima kasih", None),
    ("gempa gede di Bandung", None),
    ("gunung murapi", None),
    ("gunung merap", ["MER"]),
    ("batur abdi bade ka kota", None),
])
def test_exact_mentions_and_aliases(text, expected):
    assert detect_volcano_codes(text, VOLCANOES) == expected


def test_every_repeated_name_is_shielded_without_shielding_mother():
    original = "Ibu saya bertanya: Gunung Ibu, Gunung Ibu, Gunung Ibu"
    shielded, placeholders, codes = shield_volcano_entities(original, VOLCANOES)
    assert codes == ["IBU"]
    assert len(placeholders) == 3
    assert "Ibu saya" in shielded
    assert "Gunung Ibu" not in shielded
    assert restore_volcano_entities(shielded, placeholders) == original


def test_no_duplicate_gunung_prefix_from_catalog():
    text, placeholders, _ = shield_volcano_entities("Gunung Ibu", [{"ga_code": "IBU", "ga_nama_gapi": "Gunung Ibu"}])
    assert restore_volcano_entities(text, placeholders) == "Gunung Ibu"


def test_local_language_path_never_fetches_magma():
    with patch("services.magma_client.get_mount_code", side_effect=AssertionError("language routing must be local")), patch(
        "services.regional_language.model_chat", return_value=None,
    ):
        prepared = detect_and_translate_to_indonesian("Kumaha aktivitas gunung ibu")
        assert prepared.target_language == "su"
        assert prepared.preserved_volcano_codes == ["IBU"]
        followup = detect_and_translate_to_indonesian("Gunung Ibu", previous_language="su")
        assert followup.target_language == "su"
        assert localize_response("Gunung Ibu berstatus Level II (Waspada).", "su").endswith("\n\nGunung Ibu berstatus Level II (Waspada).")


@pytest.mark.parametrize("translated", [
    "Bagaimana aktivitas gunung api",  # Entity was dropped.
    "Bagaimana aktivitas VOLCANO_ENTITY_0 dan Gunung Merapi",  # Invented entity.
    "Bagaimana aktivitas VOLCANO_ENTITY_0 dalam radius 7 km",  # Invented distance.
    "Bagaimana aktivitas VOLCANO_ENTITY_0 VOLCANO_ENTITY_0",  # Duplicated entity.
])
def test_corrupt_query_translation_keeps_original(translated):
    original = "Kumaha aktivitas gunung ibu"
    with patch("services.regional_language.model_chat", return_value=json.dumps({"detected_lang": "su", "indonesian_text": translated})):
        prepared = detect_and_translate_to_indonesian(original, volcano_list=VOLCANOES)
    assert prepared.indonesian_query == original
    assert prepared.target_language == "su"
    assert prepared.preserved_volcano_codes == ["IBU"]


def test_valid_query_translation_preserves_name_and_regional_choice():
    with patch("services.regional_language.model_chat", return_value=json.dumps({"detected_lang": "jv", "indonesian_text": "Bagaimana aktivitas VOLCANO_ENTITY_0"})):
        prepared = detect_and_translate_to_indonesian("Kumaha aktivitas gunung ibu", volcano_list=VOLCANOES)
    assert prepared.indonesian_query == "Bagaimana aktivitas Gunung Ibu"
    assert prepared.target_language == "su"


def test_indonesian_safety_question_is_not_misclassified_as_javanese():
    assert detect_regional_language_heuristic("apa Gunung Merapi aman?") is None


SOURCE = (
    "Gunung Ibu berstatus Level II (Waspada).\n"
    "Laporan: 10 Desember 2026 pukul 06:00 WIT, kolom abu 500 m ke barat laut.\n\n"
    "Rekomendasi Resmi PVMBG:\nMasyarakat dilarang beraktivitas dalam radius 3 km dari kawah.\n\n"
    "Sumber: https://magma.esdm.go.id/report/123\nKetik /lokasi untuk informasi lokasi."
)


def _translated_prompt(messages, **kwargs):
    text = messages[-1].content.split("TEKS ASLI (Bahasa Indonesia):\n", 1)[1]
    return (text.replace("berstatus", "statusna").replace("Laporan:", "Laporan pangamatan:")
            .replace("Rekomendasi Resmi", "Pituduh resmi")
            .replace("Masyarakat dilarang beraktivitas dalam radius", "Warga teu meunang ngalakukeun kagiatan dina radius")
            .replace("dari kawah", "ti kawah"))


def test_response_localization_keeps_safety_facts_verbatim():
    def translate_or_review(messages, **kwargs):
        if messages[0].content.startswith("Check an Indonesian"):
            return json.dumps({"complete": True, "equivalent": True})
        return _translated_prompt(messages, **kwargs)

    with patch("services.regional_language.model_chat", side_effect=translate_or_review):
        translated = localize_response(SOURCE, "su")
    assert "Gunung Ibu statusna Level II (Waspada)" in translated
    for fact in ("10 Desember 2026", "06:00 WIT", "500 m", "barat laut", "Warga teu meunang ngalakukeun kagiatan dina radius 3 km ti kawah.", "https://magma.esdm.go.id/report/123", "/lokasi"):
        assert fact in translated
    assert not re.search(r"(?:LAVA_FACT|VOLCANO_ENTITY)_\d+", translated)


@pytest.mark.parametrize("corruption", ["drop_fact", "duplicate_fact", "swap_facts", "invent_radius", "invent_status", "invent_volcano"])
def test_corrupt_response_translation_returns_grounded_original(corruption):
    def translator(messages, **kwargs):
        text = _translated_prompt(messages, **kwargs)
        if corruption == "drop_fact":
            return re.sub(r"LAVA_FACT_\d+", "", text, count=1)
        if corruption == "duplicate_fact":
            return text + " " + re.search(r"LAVA_FACT_\d+", text).group()
        if corruption == "swap_facts":
            a, b = re.findall(r"LAVA_FACT_\d+", text)[:2]
            return text.replace(a, "TEMP_FACT").replace(b, a).replace("TEMP_FACT", b)
        if corruption == "invent_radius":
            return text + " Aman dina radius 9 km."
        if corruption == "invent_status":
            return text + " Level IV (Awas)."
        return text + " Gunung Merapi ogé."

    with patch("services.regional_language.model_chat", side_effect=translator):
        assert localize_response(SOURCE, "su").endswith("\n\n" + SOURCE)

@pytest.mark.parametrize("code", sorted(set(SUPPORTED_LANGUAGES) - {"id"}))
def test_all_regional_targets_expose_full_report_to_translator(code):
    report = (
        "📈 Kegempaan Terekam:\n- 1 kali gempa Tektonik Jauh dengan amplitudo 4.0 mm.\n"
        "📋 Rekomendasi Resmi PVMBG:\n1) Pengunjung tidak menuruni kawah.\n"
        "2) Jangan berlama-lama di Kawah Domas.\n3) Periksa peringatan penerbangan."
    )

    def inspect_request(messages, **kwargs):
        prompt = messages[-1].content
        assert SUPPORTED_LANGUAGES[code]["name"] in prompt
        for phrase in ("Kegempaan Terekam", "kali gempa Tektonik Jauh", "Pengunjung tidak menuruni",
                       "Jangan berlama-lama", "Periksa peringatan penerbangan"):
            assert phrase in prompt
        assert "4.0 mm" not in prompt
        return None

    with patch("services.regional_language.model_chat", side_effect=inspect_request), patch(
        "services.regional_language._translate_via_deep_translator", return_value=None
    ):
        fallback = localize_response(report, code)
        assert fallback.startswith(f"🌐 Bahasa Indonesia (Balasan {SUPPORTED_LANGUAGES[code]['name']} dialihkan sementara demi akurasi keselamatan)\n\n")
        assert fallback.endswith("\n\n" + report)


def test_incomplete_or_reversed_advice_must_pass_review_before_delivery():
    def unsafe_translation(messages, **kwargs):
        if messages[0].content.startswith("Check an Indonesian"):
            assert "meunang ngalakukeun" in json.loads(messages[-1].content)["terjemahan"]
            return json.dumps({"complete": True, "equivalent": False, "issue": "Larangan dibalik."})
        return _translated_prompt(messages).replace("teu meunang", "meunang")

    with patch("services.regional_language.model_chat", side_effect=unsafe_translation), patch(
        "services.regional_language._translate_via_deep_translator", return_value=None
    ):
        assert localize_response(SOURCE, "su").endswith("\n\n" + SOURCE)


def test_indonesian_response_bypasses_translation():
    with patch("services.regional_language.model_chat", side_effect=AssertionError("unnecessary translation")):
        assert localize_response(SOURCE, "id") == SOURCE


@pytest.mark.parametrize(("language", "translation"), [
    ("su", "Nu daratang teu meunang nginep di kawah."),
    ("jv", "Para tamu ora oleh nginep ing kawah."),
    ("min", "Urang nan datang indak buliah bamalam di kawah."),
])
def test_retries_partial_copy_and_delivers_verified_target(language, translation):
    original = "Pengunjung tidak boleh bermalam di kawah."
    with patch("services.regional_language.model_chat", side_effect=[original, translation, json.dumps({"complete": True, "equivalent": True})]) as chat:
        assert localize_response(original, language) == translation
    assert chat.call_count == 3


@pytest.mark.parametrize(("code", "instruction"), [
    ("su", "ulah turun atawa nginep di kawah"),
    ("jv", "ora oleh mudhun utawa nginep ing kawah"),
])
def test_descent_and_overnight_prohibition_keeps_both_actions(code, instruction):
    def translator(messages, **kwargs):
        if messages[0].content.startswith("Check an Indonesian"):
            return json.dumps({"complete": True, "equivalent": True})
        body = messages[-1].content.split("TEKS ASLI (Bahasa Indonesia):\n")[1]
        assert "tidak menuruni" not in body
        return body.replace("Pengunjung", "Nu daratang" if code == "su" else "Para tamu")

    with patch("services.regional_language.model_chat", side_effect=translator):
        answer = localize_response(
            "Pengunjung tidak menuruni dan bermalam di kawah Gunung Tangkuban Parahu.\n"
            "1. Cek daftar gunung api di Jawa Barat.", code,
        )
    assert instruction in answer
    assert "Gunung Tangkuban Parahu." in answer
    assert "Cek daftar" not in answer
    assert answer.endswith("Jawa Barat.")


TANGKUBAN_REPORT = """Status aktivitas Gunung Tangkuban Parahu pada data MAGMA yang tersedia: Level I (Normal). Lokasi: KABUPATEN SUBANG, KABUPATEN BANDUNG BARAT, Jawa Barat. Berlaku sejak: 2026-12-10.
🌋 Laporan aktivitas terakhir yang tersedia (2026-12-10):
Gunung api terlihat jelas hingga tertutup Kabut 0-III. Teramati asap kawah utama berwarna putih dengan intensitas tipis hingga sedang tinggi sekitar 5-30 meter dari puncak. (Pelapor: Ade Yasser Akhmad Purwata)
📈 Kegempaan Terekam:
- 1 kali gempa Tektonik Jauh dengan amplitudo 4.0 mm, S-P tidak teramati dan lama gempa 154.0 detik.
📋 Rekomendasi Resmi PVMBG (2026-12-10):
1) Masyarakat dan pengunjung/wisatawan tidak menuruni dan bermalam di kawah G. Tangkuban Parahu (Kawah Ratu dan Kawah Upas)
2) Masyarakat dan pengunjung/wisatawan tidak berlama-lama di Kawah Domas untuk mewaspadai potensi gas beracun.
Sumber: MAGMA Indonesia, PVMBG — https://magma.esdm.go.id/report/123

💬 Langkah lanjutan yang bisa LAVA bantu (balas angka 1, 2, atau 3):
1. Cek catatan erupsi terakhir Gunung Tangkuban Parahu
2. Lihat peringatan penerbangan (VONA) Gunung Tangkuban Parahu
3. Cek daftar gunung api di Jawa Barat"""


@pytest.mark.parametrize(("code", "heading", "prohibition"), [
    ("su", "Lini anu kacatet", "ulah turun atawa nginep"),
    ("jv", "Lindhu sing kacathet", "ora oleh mudhun utawa nginep"),
])
def test_complete_template_report_without_provider(code, heading, prohibition):
    with patch("services.regional_language.model_chat", side_effect=AssertionError("known report needs no AI")):
        result = localize_response(TANGKUBAN_REPORT, code)
    assert heading in result and prohibition in result
    for fact in ("4.0 mm", "154.0 detik", "5-30 meter", "Kawah Domas", "Kawah Ratu",
                 "Kawah Upas", "Level I (Normal)", "https://magma.esdm.go.id/report/123"):
        assert fact in result
    assert "Cek daftar" not in result and "LAVA_FACT" not in result


def test_unrecognized_observation_is_never_silently_dropped_by_local_renderer():
    report = TANGKUBAN_REPORT.replace("Teramati asap", "Tidak teramati asap")
    with patch("services.regional_language.model_chat", return_value=None) as chat, patch(
        "services.regional_language._translate_via_deep_translator", return_value=None
    ):
        assert localize_response(report, "su").endswith("\n\n" + report)
    chat.assert_called_once()


def test_kaba_guard_elongated_merapi_and_vona_local_templates():
    volcanoes = VOLCANOES + [{"ga_code": "KAB", "ga_nama_gapi": "Kaba"}]
    # Minangkabau greeting "Baa kaba" must never trigger Gunung Kaba
    assert detect_volcano_codes("Baa kaba status Gunuang Marapi kini?", volcanoes) == ["MAR"]
    assert detect_volcano_codes("Bagaimana status Gunung Kaba?", volcanoes) == ["KAB"]
    # Elongated repeated letters K8
    assert detect_volcano_codes("gunungg meraapiii", volcanoes) == ["MER"]
    assert detect_volcano_codes("gunung murapi", volcanoes) is None

    # Local offline templates for Sunda & Jawa VONA and Earthquake notices
    vona_msg = (
        "Saat ini belum ada peringatan penerbangan (VONA) terbaru dari MAGMA Indonesia untuk Gunung Tangkuban Parahu.\n\n"
        "💬 Langkah lanjutan yang bisa LAVA bantu (balas angka 1 atau 2):\n"
        "1. Cek catatan erupsi terakhir Gunung Tangkuban Parahu\n"
        "2. Pahami arti 4 kode warna penerbangan VONA"
    )
    with patch("services.regional_language.model_chat", side_effect=AssertionError("offline VONA template")):
        su_vona = localize_response(vona_msg, "su")
        jv_vona = localize_response(vona_msg, "jv")
    assert "Ayeuna teu acan aya béwara penerbangan (VONA)" in su_vona
    assert "Gunung Tangkuban Parahu" in su_vona
    assert "Saiki durung ana pépéling penerbangan (VONA)" in jv_vona

    # Markdown-fenced reviewer JSON is parsed cleanly without discarding valid translation
    def fenced_reviewer(messages, **kwargs):
        if messages[0].content.startswith("Check an Indonesian"):
            return '```json\n{"complete": true, "equivalent": true}\n```'
        return _translated_prompt(messages, **kwargs)

    with patch("services.regional_language.model_chat", side_effect=fenced_reviewer):
        translated = localize_response(SOURCE, "su")
    assert "Gunung Ibu statusna Level II (Waspada)" in translated
