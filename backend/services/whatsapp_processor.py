"""Unified WhatsApp Message Processor for LAVA.

Orchestrates:
1. Voice Note STT (Groq Whisper, regional-friendly)
2. Slash commands (/help, /voice, /text, /bahasa, /lokasi, /ubah-lokasi, /henti-peringatan, /hapus-lokasi, /reset)
3. Explicit Location Sharing + Consent State Machine (DB persistence for proactive disaster alerts)
4. Indonesian Regional Language auto-detection, query translation & grounded localization
5. Multi-turn Conversation Context + MAGMA AgentRouter + Follow-ups
6. Accessibility Auto-Voice Reply (TTS Voice Note for visually impaired & /voice mode)
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from models.whatsapp_session import WhatsAppSession
from services.agent_router import AgentRouter
from services.chat_history_service import ChatHistoryService
from services.evolution_client import clean_phone_number, evolution_client
from services.llm_client import run_with_chat_model
from services.location_subscription_service import LocationSubscriptionService
from services.regional_language import (
    SUPPORTED_LANGUAGES,
    detect_and_translate_to_indonesian,
    language_display_name,
    localize_response,
    parse_language_code,
)
from services.tts_service import send_whatsapp_voice_note
from services.whatsapp_follow_ups import DynamicFollowUpGenerator, format_lava_follow_up
from services.whatsapp_location import handle_whatsapp_location_query, parse_whatsapp_coordinates
from services.whatsapp_volcano_region import (
    answer_named_volcano_query,
    answer_ranked_volcano_query,
    answer_regional_volcano_query,
)
from services.whisper_transcriber import transcribe_base64_audio
from utils.follow_ups import AFFIRM_RE, DECLINE_RE, OFFER_MARKER
from utils.location_answers import detect_location_question

logger = logging.getLogger(__name__)


def strip_whatsapp_asterisks(text: str) -> str:
    """Clean markdown asterisks so WhatsApp messages render cleanly as plain text."""
    if not text:
        return ""
    text = re.sub(r"(?m)^\s*\*\s+", "- ", text)
    text = re.sub(r"\*{1,3}(.*?)\*{1,3}", r"\1", text)
    return text.replace("*", "")


def _greeting_match(clean_msg: str) -> bool:
    greetings = {
        "lava", "hai lava", "halo lava", "hallo lava", "hi lava", "hey lava",
        "siapa lava", "apa itu lava", "tentang lava", "kamu siapa", "siapa kamu",
        "halo", "hai", "hi", "hey", "hallo", "assalamualaikum", "assalamualaikum wr wb",
        "selamat pagi", "selamat siang", "selamat sore", "selamat malam",
        "sugeng enjang", "sugeng siang", "sugeng sonten", "sugeng dalu",
        "wilujeng enjing", "wilujeng siang", "wilujeng sonten", "wilujeng wengi",
        "om swastyastu", "rahajeng semeng", "sampurasun", "horas", "p", "permisi", "info", "bantuan",
    }
    if clean_msg in greetings:
        return True
    if re.match(r"^(?:hai|halo|hallo|hi|hey|selamat\s+(?:pagi|siang|sore|malam))\s+lava\b", clean_msg):
        return True
    return clean_msg.startswith(("siapa lava", "apa itu lava"))


def _build_help_text() -> str:
    return (
        "🌋 Panduan LAVA - Asisten AI Kebencanaan Geologi PVMBG (MAGMA Indonesia):\n\n"
        "Anda dapat bertanya lewat teks, Voice Note (pesan suara), atau Bahasa Daerah Indonesia "
        "(Jawa, Sunda, Bali, Minang, Madura, Bugis, Batak, dll).\n\n"
        "Perintah WhatsApp LAVA:\n"
        "- Share Location (Lampiran > Lokasi) : Cek potensi bahaya terdekat & daftar Peringatan Otomatis berbasis lokasi\n"
        "- /lokasi : Cek lokasi terdaftar & status peringatan otomatis Anda\n"
        "- /ubah-lokasi : Panduan memperbarui lokasi terdaftar Anda\n"
        "- /henti-peringatan : Nonaktifkan peringatan bencana otomatis\n"
        "- /hapus-lokasi : Cabut persetujuan & hapus data lokasi dari database\n"
        "- /bahasa <nama> : Pilih bahasa jawaban (mis. /bahasa jawa, /bahasa sunda, /bahasa bali, /bahasa minang, /bahasa auto)\n"
        "- /voice : Aktifkan balasan Voice Note di setiap jawaban & peringatan (ramah tunanetra)\n"
        "- /text : Kembali ke balasan teks saja (Voice Note masuk tetap otomatis dibalas suara)\n"
        "- /help : Tampilkan panduan ini\n\n"
        "Contoh pertanyaan:\n"
        "- Bagaimana status Gunung Merapi saat ini?\n"
        "- Gunung api apa saja yang berstatus Siaga?\n"
        "- Piye kabare Gunung Semeru saiki?\n"
        "- Kumaha status Gunung Tangkuban Parahu ayeuna?\n"
        "- Apa info gempa bumi atau longsor terbaru?"
    )


def _build_intro_text() -> str:
    return (
        "Halo! Saya LAVA, asisten AI informasi kebencanaan geologi melalui WhatsApp "
        "yang terintegrasi dengan MAGMA Indonesia (PVMBG - Badan Geologi, Kementerian ESDM).\n\n"
        "Layanan utama LAVA:\n"
        "1. Info Real-Time MAGMA: Status gunung api Indonesia, erupsi terbaru, gempa bumi/tsunami, dan gerakan tanah (longsor).\n"
        "2. Peringatan Dini Otomatis Berbasis Lokasi: Kirim Share Location Anda dan berikan persetujuan agar LAVA otomatis mengirim peringatan jika ada bencana resmi di sekitar wilayah Anda.\n"
        "3. Inklusif & Ramah Tunanetra: Kirim Voice Note kapan saja dan LAVA akan menjawab dengan teks sekaligus Voice Note.\n"
        "4. Bahasa Daerah Indonesia: Anda bisa bertanya dalam Bahasa Jawa, Sunda, Bali, Minang, Madura, Bugis, Batak, dan lainnya.\n\n"
        "Ketik /help untuk melihat semua perintah, atau langsung tanyakan kondisi gunung api, gempa, maupun kirim lokasi Anda!"
    )


class WhatsAppProcessor:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.history_service = ChatHistoryService(db)
        self.sub_service = LocationSubscriptionService(db)

    async def _get_or_create_session(
        self,
        session_id: str,
        phone_number: str,
        display_name: Optional[str] = None,
    ) -> WhatsAppSession:
        state = await self.db.get(WhatsAppSession, session_id)
        if state is None:
            state = WhatsAppSession(
                session_id=session_id,
                phone_number=phone_number,
                display_name=display_name,
            )
            self.db.add(state)
            await self.db.flush()
        else:
            if display_name and not state.display_name:
                state.display_name = display_name
        return state

    async def process_incoming(
        self,
        *,
        phone_number: str,
        user_input: str = "",
        display_name: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        location_name: Optional[str] = None,
        audio_base64: Optional[str] = None,
        audio_mimetype: Optional[str] = None,
        model: Optional[str] = None,
        deliver_via_whatsapp: bool = False,
    ) -> dict[str, Any]:
        """Process a single WhatsApp message end-to-end and optionally push reply via Evolution API."""
        clean_phone = clean_phone_number(phone_number)
        session_id = f"whatsapp-{clean_phone}"
        state = await self._get_or_create_session(session_id, clean_phone, display_name)

        if deliver_via_whatsapp:
            await evolution_client.send_presence(clean_phone, "composing")

        is_voice_note = False
        transcribed_text: Optional[str] = None
        input_type = "text"

        # 1. Handle Voice Note STT
        if audio_base64 and audio_base64.strip():
            input_type = "voice"
            try:
                mime = audio_mimetype or "audio/ogg"
                transcribed_text = await asyncio.to_thread(
                    transcribe_base64_audio, audio_base64, mimetype=mime, language=None
                )
                if transcribed_text and transcribed_text.strip():
                    message = transcribed_text.strip()
                    is_voice_note = True
                else:
                    return await self._finalize(
                        state=state,
                        output=(
                            "LAVA belum dapat menangkap suara dari pesan suara ini dengan jelas. "
                            "Silakan rekam ulang lebih dekat atau ketik pertanyaan Anda."
                        ),
                        intent="VOICE_UNREADABLE",
                        detected_lang=state.last_detected_language or "id",
                        is_voice_note=True,
                        transcribed_text=None,
                        deliver_via_whatsapp=deliver_via_whatsapp,
                    )
            except Exception as exc:
                logger.error("[WA] Voice transcription error: %s", exc)
                return await self._finalize(
                    state=state,
                    output="Maaf, terjadi kendala saat memproses pesan suara. Silakan coba kembali atau kirim pesan teks.",
                    intent="VOICE_ERROR",
                    detected_lang=state.last_detected_language or "id",
                    is_voice_note=True,
                    transcribed_text=None,
                    deliver_via_whatsapp=deliver_via_whatsapp,
                )
        else:
            message = (user_input or "").strip()

        has_coords = latitude is not None and longitude is not None
        if has_coords:
            input_type = "location"
        if not message and not has_coords:
            return await self._finalize(
                state=state,
                output="Silakan tulis pertanyaan kebencanaan, kirim Voice Note, Share Location, atau ketik /help.",
                intent="EMPTY",
                detected_lang=state.last_detected_language or "id",
                is_voice_note=False,
                transcribed_text=None,
                deliver_via_whatsapp=deliver_via_whatsapp,
            )
        if not message and has_coords:
            loc_label = f", {location_name}" if location_name else ""
            message = f"[LOKASI: {latitude}, {longitude}{loc_label}]"

        # 2. Slash Commands
        cmd_result, inline_msg = await self._handle_commands(
            state, message, is_voice_note, transcribed_text, deliver_via_whatsapp
        )
        if cmd_result is not None:
            return cmd_result
        if inline_msg is not None:
            message = inline_msg

        # 3. Explicit Location Consent Reply Handling
        if state.awaiting_location_consent and state.pending_lat is not None and state.pending_lon is not None:
            consent_res = await self._handle_consent_reply(
                state=state,
                message=message,
                is_voice_note=is_voice_note,
                transcribed_text=transcribed_text,
                model=model,
                deliver_via_whatsapp=deliver_via_whatsapp,
            )
            if consent_res is not None:
                return consent_res

        # 4. Share Location / Coordinates Handling (Immediate Hazard Check + Consent Prompt)
        lat, lon, loc_name = parse_whatsapp_coordinates(
            message, latitude=latitude, longitude=longitude, location_name=location_name
        )
        if lat is not None and lon is not None:
            loc_output, follow_up_target, nearest_list, resolved = await asyncio.to_thread(
                handle_whatsapp_location_query, lat, lon, loc_name, True
            )
            state.awaiting_location_consent = True
            state.pending_lat = lat
            state.pending_lon = lon
            state.pending_locality = resolved.display_name
            state.pending_regency = resolved.regency
            state.pending_province = resolved.province
            state.pending_follow_up = follow_up_target or None
            await self.db.commit()

            target_lang = (
                state.preferred_language
                if state.preferred_language in SUPPORTED_LANGUAGES
                else (state.last_detected_language or "id")
            )
            localized_loc = await asyncio.to_thread(localize_response, loc_output, target_lang, "reply", model)

            await self.history_service.create_message(
                session_id=session_id,
                phone_number=clean_phone,
                role="user",
                message=message,
                input_type="location",
                detected_language=target_lang,
                geo_location=[lat, lon],
            )
            await self.history_service.create_message(
                session_id=session_id,
                phone_number=clean_phone,
                role="assistant",
                message=localized_loc,
                input_type="location",
                detected_language=target_lang,
                intent="LOCATION_SHARE_CONSENT_PROMPT",
                geo_location=[lat, lon],
            )
            return await self._finalize(
                state=state,
                output=localized_loc,
                intent="LOCATION_SHARE_CONSENT_PROMPT",
                detected_lang=target_lang,
                is_voice_note=is_voice_note,
                transcribed_text=transcribed_text,
                deliver_via_whatsapp=deliver_via_whatsapp,
                extra={"awaiting_consent": True, "nearest_volcanoes": nearest_list},
            )

        # 5. Detect Regional Language & Translate Query to Indonesian for Exact MAGMA Routing
        prepared = await asyncio.to_thread(
            detect_and_translate_to_indonesian,
            message,
            state.preferred_language or "auto",
            model,
        )
        effective_lang = prepared.target_language or "id"
        state.last_detected_language = prepared.detected_language or "id"
        await self.db.commit()

        # Sync detected regional language to active subscription if user is in auto mode
        if state.preferred_language == "auto" and prepared.detected_language in SUPPORTED_LANGUAGES:
            await self.sub_service.sync_user_preferences(
                clean_phone, preferred_language=prepared.detected_language
            )

        # 6. Greetings
        clean_msg = re.sub(r"[^\w\s]", "", message.lower()).strip()
        if _greeting_match(clean_msg):
            state.pending_follow_up = None
            await self.db.commit()
            intro = _build_intro_text()
            if effective_lang != "id":
                intro = await asyncio.to_thread(localize_response, intro, effective_lang, "reply", model)
            await self.history_service.create_message(
                session_id=session_id,
                phone_number=clean_phone,
                role="user",
                message=message,
                input_type=input_type,
                detected_language=prepared.detected_language,
            )
            await self.history_service.create_message(
                session_id=session_id,
                phone_number=clean_phone,
                role="assistant",
                message=intro,
                input_type=input_type,
                detected_language=effective_lang,
                intent="GREETING",
            )
            return await self._finalize(
                state=state,
                output=intro,
                intent="GREETING",
                detected_lang=effective_lang,
                is_voice_note=is_voice_note,
                transcribed_text=transcribed_text,
                deliver_via_whatsapp=deliver_via_whatsapp,
            )

        # 7. Follow-up Confirmation ("ya", "nggih", "muhun") / Decline ("tidak", "mboten")
        indonesian_query = prepared.indonesian_query
        if AFFIRM_RE.fullmatch(message) and state.pending_follow_up:
            indonesian_query = state.pending_follow_up
        elif DECLINE_RE.fullmatch(message) and state.pending_follow_up:
            state.pending_follow_up = None
            await self.db.commit()
            decline_txt = "Baik. Silakan tanyakan informasi kebencanaan geologi lainnya kapan saja."
            if effective_lang != "id":
                decline_txt = await asyncio.to_thread(localize_response, decline_txt, effective_lang, "reply", model)
            return await self._finalize(
                state=state,
                output=decline_txt,
                intent="FOLLOW_UP_DECLINED",
                detected_lang=effective_lang,
                is_voice_note=is_voice_note,
                transcribed_text=transcribed_text,
                deliver_via_whatsapp=deliver_via_whatsapp,
            )
        state.pending_follow_up = None

        # 8. Load Saved User Location (if consented in DB) + Conversation History Context
        saved_loc = await self.sub_service.get_by_phone(clean_phone)
        saved_coords = (
            (saved_loc.latitude, saved_loc.longitude)
            if (saved_loc and saved_loc.consent_given)
            else None
        )
        saved_loc_name = saved_loc.locality_name if (saved_loc and saved_loc.consent_given) else None

        # Quick safety check when user asks "apakah lokasi saya aman?" and has saved DB location
        is_asking_own_loc = bool(
            detect_location_question(indonesian_query)
            and re.search(r"\b(saya|aku|disini|di\s+sini|rumah|lokasiku|posisiku)\b", indonesian_query, re.IGNORECASE)
        )
        if is_asking_own_loc and saved_coords:
            loc_output, follow_up_target, nearest_list, _ = await asyncio.to_thread(
                handle_whatsapp_location_query, saved_coords[0], saved_coords[1], saved_loc_name, False
            )
            state.pending_follow_up = follow_up_target or None
            await self.db.commit()
            final_loc = (
                await asyncio.to_thread(localize_response, loc_output, effective_lang, "reply", model)
                if effective_lang != "id"
                else loc_output
            )
            await self.history_service.create_message(
                session_id=session_id,
                phone_number=clean_phone,
                role="user",
                message=message,
                input_type=input_type,
                detected_language=prepared.detected_language,
                geo_location=list(saved_coords),
            )
            await self.history_service.create_message(
                session_id=session_id,
                phone_number=clean_phone,
                role="assistant",
                message=final_loc,
                input_type=input_type,
                detected_language=effective_lang,
                intent="SAVED_LOCATION_CHECK",
                geo_location=list(saved_coords),
            )
            return await self._finalize(
                state=state,
                output=final_loc,
                intent="SAVED_LOCATION_CHECK",
                detected_lang=effective_lang,
                is_voice_note=is_voice_note,
                transcribed_text=transcribed_text,
                deliver_via_whatsapp=deliver_via_whatsapp,
                extra={"nearest_volcanoes": nearest_list},
            )

        # 9. Retrieve Multi-Turn History Context
        recent_msgs = await self.history_service.get_recent_messages(session_id, limit=10)
        history_context = self.history_service.build_history_context(recent_msgs)

        # Clean filler before volcano name (e.g. "iyaa gunung Merapi")
        cleaned_query = re.sub(
            r"(?i)^\s*(?:iya+|ya+|oke+|ok|betul|nggih|muhun)\s+(?=(?:gunung|gn\.?)\b)",
            "",
            indonesian_query,
        ).strip()

        # 10. Fast Volcano Region / Ranked / Exact Lookup or Central MAGMA AgentRouter
        volcano_result = await answer_ranked_volcano_query(cleaned_query)
        if not volcano_result and re.search(r"(?i)\bgunung\b", cleaned_query):
            volcano_result = await answer_regional_volcano_query(cleaned_query)
        if not volcano_result:
            volcano_result = await answer_named_volcano_query(cleaned_query)

        if volcano_result:
            raw_answer, raw_data = volcano_result
            result = {
                "status": "success",
                "output": raw_answer,
                "api_call": "/api/v2/volcano/list",
                "response": raw_data,
                "intent": "VOLCANO_LOOKUP",
            }
        else:
            result = await asyncio.to_thread(
                run_with_chat_model,
                model,
                AgentRouter.route_and_execute,
                cleaned_query,
                saved_coords,
                history_context,
                saved_loc_name,
                model,
            )

        answer = str(result.get("output") or "").split(f"\n\n{OFFER_MARKER}", 1)[0].strip()
        if not answer:
            answer = "LAVA belum berhasil mendapatkan data dari MAGMA untuk pertanyaan tersebut. Silakan coba lagi."

        intent = result.get("intent") or "MAGMA_QA"

        # 11. Contextual Non-Repeating Follow-Up Offer
        previous_questions = [m.message for m in recent_msgs if m.role == "user"]
        prior_offers = list(state.recent_follow_ups or [])
        suggestion = None
        if intent not in {"GRATITUDE", "OUT_OF_SCOPE", "GREETING"}:
            suggestion = await DynamicFollowUpGenerator.generate(
                question=cleaned_query,
                answer=answer,
                previous=previous_questions + prior_offers,
                model=model,
            )
            if suggestion:
                state.pending_follow_up = suggestion
                state.recent_follow_ups = (prior_offers + [suggestion])[-12:]
                answer += f"\n\n{format_lava_follow_up(suggestion)}"

        await self.db.commit()

        # 12. Localize Final Answer to Regional Language if Needed
        final_answer = answer
        if effective_lang not in ("id", "auto"):
            final_answer = await asyncio.to_thread(
                localize_response, answer, effective_lang, "reply", model
            )

        # 13. Persist Conversation Turn
        await self.history_service.create_message(
            session_id=session_id,
            phone_number=clean_phone,
            role="user",
            message=message,
            input_type=input_type,
            detected_language=prepared.detected_language,
            geo_location=list(saved_coords) if saved_coords else None,
        )
        await self.history_service.create_message(
            session_id=session_id,
            phone_number=clean_phone,
            role="assistant",
            message=final_answer,
            input_type=input_type,
            detected_language=effective_lang,
            intent=intent,
            api_call=result.get("api_call"),
            geo_location=list(saved_coords) if saved_coords else None,
        )

        return await self._finalize(
            state=state,
            output=final_answer,
            intent=intent,
            detected_lang=effective_lang,
            is_voice_note=is_voice_note,
            transcribed_text=transcribed_text,
            deliver_via_whatsapp=deliver_via_whatsapp,
            extra={
                "translated_query": cleaned_query if prepared.was_translated else None,
                "suggested_follow_up": suggestion,
                "api_call": result.get("api_call"),
            },
        )

    async def _handle_commands(
        self,
        state: WhatsAppSession,
        message: str,
        is_voice_note: bool,
        transcribed_text: Optional[str],
        deliver_via_whatsapp: bool,
    ) -> tuple[Optional[dict[str, Any]], Optional[str]]:
        command, _, arg = message.strip().partition(" ")
        cmd = command.casefold()
        arg_clean = arg.strip()

        if cmd == "/help":
            return (
                await self._finalize(
                    state=state,
                    output=_build_help_text(),
                    intent="CMD_HELP",
                    detected_lang=state.last_detected_language or "id",
                    is_voice_note=is_voice_note,
                    transcribed_text=transcribed_text,
                    deliver_via_whatsapp=deliver_via_whatsapp,
                ),
                None,
            )

        if cmd in {"/voice", "/suara", "/voice-mode"}:
            sub = arg_clean.casefold()
            if sub in {"off", "mati", "nonaktif", "disable"}:
                state.voice_mode = False
                await self.db.commit()
                await self.sub_service.sync_user_preferences(state.phone_number, voice_alert_enabled=False)
                return (
                    await self._finalize(
                        state=state,
                        output="Mode balasan Voice Note dinonaktifkan. LAVA akan membalas dengan teks saja (Voice Note masuk tetap otomatis dibalas suara untuk aksesibilitas).",
                        intent="CMD_VOICE_OFF",
                        detected_lang=state.last_detected_language or "id",
                        is_voice_note=False,
                        transcribed_text=transcribed_text,
                        deliver_via_whatsapp=deliver_via_whatsapp,
                    ),
                    None,
                )
            state.voice_mode = True
            await self.db.commit()
            await self.sub_service.sync_user_preferences(state.phone_number, voice_alert_enabled=True)
            if sub and sub not in {"on", "aktif", "enable"}:
                # Inline question with voice enabled: e.g. "/voice Bagaimana status Merapi?"
                return None, arg_clean
            return (
                await self._finalize(
                    state=state,
                    output=(
                        "🎙️ Mode Voice Note aktif!\n"
                        "Setiap jawaban dan peringatan kebencanaan otomatis dari LAVA akan disertai Pesan Suara (Voice Note).\n"
                        "Ketik /text atau /voice off kapan saja untuk kembali ke mode teks."
                    ),
                    intent="CMD_VOICE_ON",
                    detected_lang=state.last_detected_language or "id",
                    is_voice_note=is_voice_note,
                    transcribed_text=transcribed_text,
                    deliver_via_whatsapp=deliver_via_whatsapp,
                ),
                None,
            )

        if cmd in {"/text", "/teks"}:
            state.voice_mode = False
            await self.db.commit()
            await self.sub_service.sync_user_preferences(state.phone_number, voice_alert_enabled=False)
            return (
                await self._finalize(
                    state=state,
                    output="Mode teks aktif. LAVA akan membalas pesan teks dengan teks saja. Ketik /voice untuk mengaktifkan balasan suara.",
                    intent="CMD_TEXT",
                    detected_lang=state.last_detected_language or "id",
                    is_voice_note=False,
                    transcribed_text=transcribed_text,
                    deliver_via_whatsapp=deliver_via_whatsapp,
                ),
                None,
            )

        if cmd in {"/bahasa", "/lang", "/language"}:
            if not arg_clean:
                supported_str = ", ".join(f"{k} ({v['name']})" for k, v in SUPPORTED_LANGUAGES.items())
                return (
                    await self._finalize(
                        state=state,
                        output=(
                            f"Bahasa aktif saat ini: {language_display_name(state.preferred_language)}.\n\n"
                            "Cara mengganti bahasa:\n"
                            "- /bahasa auto (deteksi otomatis)\n"
                            "- /bahasa jawa\n"
                            "- /bahasa sunda\n"
                            "- /bahasa bali\n"
                            "- /bahasa minang\n"
                            "- /bahasa indonesia\n\n"
                            f"Bahasa didukung: {supported_str}"
                        ),
                        intent="CMD_LANG_INFO",
                        detected_lang=state.last_detected_language or "id",
                        is_voice_note=is_voice_note,
                        transcribed_text=transcribed_text,
                        deliver_via_whatsapp=deliver_via_whatsapp,
                    ),
                    None,
                )
            parsed = parse_language_code(arg_clean)
            if not parsed:
                return (
                    await self._finalize(
                        state=state,
                        output=f"Bahasa '{arg_clean}' belum dikenali. Coba: /bahasa auto, /bahasa indonesia, /bahasa jawa, /bahasa sunda, /bahasa bali, /bahasa minang, /bahasa madura, /bahasa bugis, /bahasa batak.",
                        intent="CMD_LANG_UNKNOWN",
                        detected_lang=state.last_detected_language or "id",
                        is_voice_note=is_voice_note,
                        transcribed_text=transcribed_text,
                        deliver_via_whatsapp=deliver_via_whatsapp,
                    ),
                    None,
                )
            state.preferred_language = parsed
            await self.db.commit()
            await self.sub_service.sync_user_preferences(state.phone_number, preferred_language=parsed)
            msg = f"Preferensi bahasa LAVA diubah ke: {language_display_name(parsed)}.\nJawaban dan peringatan kebencanaan otomatis akan menyesuaikan bahasa pilihan Anda."
            if parsed not in ("id", "auto"):
                msg = await asyncio.to_thread(localize_response, msg, parsed, "reply")
            return (
                await self._finalize(
                    state=state,
                    output=msg,
                    intent="CMD_LANG_SET",
                    detected_lang=parsed if parsed != "auto" else "id",
                    is_voice_note=is_voice_note,
                    transcribed_text=transcribed_text,
                    deliver_via_whatsapp=deliver_via_whatsapp,
                ),
                None,
            )

        if cmd == "/lokasi":
            sub = await self.sub_service.get_by_phone(state.phone_number)
            if not sub or not sub.consent_given:
                out = (
                    "Anda belum memiliki lokasi terdaftar untuk peringatan kebencanaan otomatis.\n\n"
                    "Untuk mengaktifkannya, kirim Share Location melalui tombol lampiran (📎) di WhatsApp > pilih Lokasi, "
                    "lalu balas SETUJU."
                )
            else:
                status_str = "AKTIF ✅" if sub.alert_active else "NONAKTIF ⏸️"
                voice_str = "Aktif (Teks + Voice Note)" if sub.voice_alert_enabled else "Teks saja"
                out = (
                    "📍 Status Lokasi Terdaftar Anda di LAVA:\n"
                    f"- Wilayah: {sub.locality_name or '-'}\n"
                    f"- Koordinat: {sub.latitude:.5f}, {sub.longitude:.5f}\n"
                    f"- Peringatan Otomatis: {status_str}\n"
                    f"- Radius Pantau: {sub.alert_radius_km:.0f} km\n"
                    f"- Bahasa Peringatan: {language_display_name(sub.preferred_language)}\n"
                    f"- Mode Suara Peringatan: {voice_str}\n\n"
                    "Kirim Share Location baru kapan saja untuk memperbarui lokasi, atau ketik /hapus-lokasi untuk menghapus data lokasi Anda."
                )
            return (
                await self._finalize(
                    state=state,
                    output=out,
                    intent="CMD_LOKASI",
                    detected_lang=state.last_detected_language or "id",
                    is_voice_note=is_voice_note,
                    transcribed_text=transcribed_text,
                    deliver_via_whatsapp=deliver_via_whatsapp,
                ),
                None,
            )

        if cmd == "/ubah-lokasi":
            return (
                await self._finalize(
                    state=state,
                    output=(
                        "Untuk memperbarui lokasi terdaftar Anda:\n"
                        "Klik tombol lampiran (📎) di WhatsApp > pilih Lokasi > kirim lokasi terbaru Anda, lalu balas SETUJU."
                    ),
                    intent="CMD_UBAH_LOKASI",
                    detected_lang=state.last_detected_language or "id",
                    is_voice_note=is_voice_note,
                    transcribed_text=transcribed_text,
                    deliver_via_whatsapp=deliver_via_whatsapp,
                ),
                None,
            )

        if cmd in {"/henti-peringatan", "/stop", "/unsubscribe"}:
            updated = await self.sub_service.deactivate_or_delete(state.phone_number, hard_delete=False)
            out = (
                "Peringatan kebencanaan otomatis untuk nomor Anda telah dinonaktifkan. "
                "Kirim Share Location kapan saja jika ingin mengaktifkannya kembali."
                if updated
                else "Nomor Anda saat ini tidak terdaftar pada layanan peringatan kebencanaan otomatis."
            )
            return (
                await self._finalize(
                    state=state,
                    output=out,
                    intent="CMD_STOP_ALERT",
                    detected_lang=state.last_detected_language or "id",
                    is_voice_note=is_voice_note,
                    transcribed_text=transcribed_text,
                    deliver_via_whatsapp=deliver_via_whatsapp,
                ),
                None,
            )

        if cmd == "/hapus-lokasi":
            deleted = await self.sub_service.deactivate_or_delete(state.phone_number, hard_delete=True)
            state.awaiting_location_consent = False
            state.pending_lat = None
            state.pending_lon = None
            state.pending_locality = None
            await self.db.commit()
            out = (
                "Data lokasi dan persetujuan Anda telah dihapus permanen dari database LAVA."
                if deleted
                else "Tidak ada data lokasi tersimpan untuk nomor Anda di database LAVA."
            )
            return (
                await self._finalize(
                    state=state,
                    output=out,
                    intent="CMD_DELETE_LOCATION",
                    detected_lang=state.last_detected_language or "id",
                    is_voice_note=is_voice_note,
                    transcribed_text=transcribed_text,
                    deliver_via_whatsapp=deliver_via_whatsapp,
                ),
                None,
            )

        if cmd == "/reset":
            state.pending_follow_up = None
            state.awaiting_location_consent = False
            state.pending_lat = None
            state.pending_lon = None
            await self.db.commit()
            return (
                await self._finalize(
                    state=state,
                    output="Sesi percakapan LAVA telah direset. Silakan ajukan pertanyaan baru.",
                    intent="CMD_RESET",
                    detected_lang=state.last_detected_language or "id",
                    is_voice_note=is_voice_note,
                    transcribed_text=transcribed_text,
                    deliver_via_whatsapp=deliver_via_whatsapp,
                ),
                None,
            )

        return None, None

    async def _handle_consent_reply(
        self,
        *,
        state: WhatsAppSession,
        message: str,
        is_voice_note: bool,
        transcribed_text: Optional[str],
        model: Optional[str],
        deliver_via_whatsapp: bool,
    ) -> Optional[dict[str, Any]]:
        target_lang = (
            state.preferred_language
            if state.preferred_language in SUPPORTED_LANGUAGES
            else (state.last_detected_language or "id")
        )

        if AFFIRM_RE.fullmatch(message.strip()):
            sub = await self.sub_service.save_consented_location(
                phone_number=state.phone_number,
                session_id=state.session_id,
                latitude=state.pending_lat,
                longitude=state.pending_lon,
                locality_name=state.pending_locality,
                regency=state.pending_regency,
                province=state.pending_province,
                display_name=state.display_name,
                preferred_language=target_lang,
                voice_alert_enabled=bool(state.voice_mode or is_voice_note),
            )
            state.awaiting_location_consent = False
            state.pending_lat = None
            state.pending_lon = None
            await self.db.commit()

            confirm_msg = (
                "✅ Persetujuan diterima! Lokasi Anda telah disimpan dengan aman di LAVA.\n\n"
                f"📍 Wilayah Terdaftar: {sub.locality_name}\n"
                f"🛡️ Radius Pemantauan Otomatis: {sub.alert_radius_km:.0f} km\n"
                f"🗣️ Bahasa Peringatan: {language_display_name(sub.preferred_language)}\n\n"
                "Ketika ada informasi kebencanaan resmi dari PVMBG / MAGMA Indonesia (erupsi, kenaikan status gunung api, "
                "gempa bumi signifikan, atau gerakan tanah) yang mencakup wilayah Anda, LAVA akan otomatis mengirim peringatan melalui WhatsApp.\n"
                "Ketik /lokasi untuk cek status, atau /hapus-lokasi kapan saja untuk menghapus data lokasi Anda."
            )
            if target_lang != "id":
                confirm_msg = await asyncio.to_thread(localize_response, confirm_msg, target_lang, "reply", model)

            await self.history_service.create_message(
                session_id=state.session_id,
                phone_number=state.phone_number,
                role="user",
                message=message,
                input_type="voice" if is_voice_note else "text",
                detected_language=target_lang,
            )
            await self.history_service.create_message(
                session_id=state.session_id,
                phone_number=state.phone_number,
                role="assistant",
                message=confirm_msg,
                input_type="text",
                detected_language=target_lang,
                intent="LOCATION_CONSENT_ACCEPTED",
            )
            return await self._finalize(
                state=state,
                output=confirm_msg,
                intent="LOCATION_CONSENT_ACCEPTED",
                detected_lang=target_lang,
                is_voice_note=is_voice_note,
                transcribed_text=transcribed_text,
                deliver_via_whatsapp=deliver_via_whatsapp,
                extra={"consent_saved": True, "location_id": sub.id},
            )

        if DECLINE_RE.fullmatch(message.strip()):
            state.awaiting_location_consent = False
            state.pending_lat = None
            state.pending_lon = None
            state.pending_locality = None
            await self.db.commit()

            decline_msg = (
                "Baik, lokasi Anda TIDAK disimpan di database LAVA. Privasi Anda tetap terjaga.\n"
                "Anda tetap dapat bertanya informasi kebencanaan kapan saja, atau mengirim Share Location lagi jika suatu saat ingin mengaktifkan peringatan otomatis."
            )
            if target_lang != "id":
                decline_msg = await asyncio.to_thread(localize_response, decline_msg, target_lang, "reply", model)

            return await self._finalize(
                state=state,
                output=decline_msg,
                intent="LOCATION_CONSENT_DECLINED",
                detected_lang=target_lang,
                is_voice_note=is_voice_note,
                transcribed_text=transcribed_text,
                deliver_via_whatsapp=deliver_via_whatsapp,
                extra={"consent_saved": False},
            )

        # User asked a new unrelated question instead of replying to consent -> clear pending consent and proceed
        state.awaiting_location_consent = False
        await self.db.commit()
        return None

    async def _finalize(
        self,
        *,
        state: WhatsAppSession,
        output: str,
        intent: str,
        detected_lang: str,
        is_voice_note: bool,
        transcribed_text: Optional[str],
        deliver_via_whatsapp: bool,
        extra: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        clean_output = strip_whatsapp_asterisks(output)
        display_output = clean_output
        if is_voice_note and transcribed_text:
            display_output = f'🎙️ Pesan Suara: "{transcribed_text}"\n\n{clean_output}'

        should_send_voice = bool(
            state.voice_mode
            or (is_voice_note and settings.AUTO_VOICE_REPLY_ON_AUDIO and state.auto_voice_on_audio)
        )

        wa_text_sent = False
        wa_voice_sent = False
        if deliver_via_whatsapp:
            send_res = await evolution_client.send_text(state.phone_number, display_output)
            wa_text_sent = bool(send_res.get("ok"))
            if should_send_voice and clean_output.strip():
                wa_voice_sent = await send_whatsapp_voice_note(
                    state.phone_number, clean_output, language=detected_lang
                )

        payload: dict[str, Any] = {
            "status": "success",
            "date": datetime.utcnow().isoformat(),
            "session_id": state.session_id,
            "phone_number": state.phone_number,
            "intent": intent,
            "language": detected_lang,
            "voice_reply_enabled": should_send_voice,
            "output": display_output,
            "whatsapp_delivered": {"text": wa_text_sent, "voice": wa_voice_sent} if deliver_via_whatsapp else None,
        }
        if extra:
            payload.update(extra)
        return payload
