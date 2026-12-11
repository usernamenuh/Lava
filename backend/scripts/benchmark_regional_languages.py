"""Live multi-turn benchmark for all 13 Indonesian regional languages supported by LAVA.

Evaluates each regional language across 3 consecutive turns on a dedicated test session:
  Turn 1: Native regional initial disaster query (auto-detect + MAGMA data + follow-up menu)
  Turn 2: Follow-up option selection ("2") (follow-up execution + language continuity + anti-repeat)
  Turn 3: Continued natural regional question on a new disaster topic/facet

Scoring (12 objective points per language = 4 criteria x 3 turns):
  Turn 1: (1) auto language detection, (2) intent/entity & fact integrity,
          (3) follow-up menu generated (>=2 options), (4) verified regional localization
  Turn 2: (5) language continuity, (6) chosen follow-up executed cleanly,
          (7) fresh non-repeating menu & clean tokens, (8) verified regional localization
  Turn 3: (9) language maintained/detected, (10) regional intent understanding & grounding,
          (11) follow-up menu generated, (12) verified regional localization

Run inside the lava-backend container:
  docker compose exec -T lava-backend python3 scripts/benchmark_regional_languages.py
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]) if "__file__" in globals() else "/app")

from core.config import settings
from services.ai_config_service import get_ai_providers_dashboard
from services.regional_language import SUPPORTED_LANGUAGES

API_URL = os.getenv("LAVA_BENCHMARK_URL", "http://127.0.0.1:8000/api/v1/whatsapp/analyze")
FALLBACK_MARKER = "🌐 Bahasa Indonesia ("
LEAK_RE = re.compile(r"\b(?:VOLCANO_ENTITY|LAVA_FACT)_\d+\b")

OPTION_INTENT_MAP: dict[str, set[str]] = {
    "volcano_mitigation": {"OFFICIAL_GUIDANCE"},
    "volcano_eruption": {"VOLCANO_ERUPTION"},
    "volcano_vona": {"VONA"},
    "volcano_recommendation": {"VOLCANO_STATUS"},
    "volcano_status": {"VOLCANO_STATUS"},
    "volcano_province": {"VOLCANO_LOOKUP"},
    "volcano_active_list": {"VOLCANO_ACTIVE_LIST"},
    "volcano_weekly_eruption": {"VOLCANO_ERUPTION"},
    "volcano_status_levels": {"OFFICIAL_GUIDANCE"},
    "vona_definition": {"OFFICIAL_GUIDANCE"},
    "earthquake_latest": {"EARTHQUAKE"},
    "earthquake_list": {"EARTHQUAKE"},
    "earthquake_mitigation": {"EARTHQUAKE_MITIGATION"},
    "ground_movement_latest": {"GROUND_MOVEMENT"},
    "ground_movement_list": {"GROUND_MOVEMENT"},
    "ground_movement_mitigation": {"OFFICIAL_GUIDANCE"},
    "location_optin": {"CMD_LOKASI"},
    "location_check": {"SAVED_LOCATION_CHECK"},
}


@dataclass(frozen=True)
class RegionalScenario:
    code: str
    phone: str
    turn1_query: str
    turn1_expected_intent: str
    turn1_expected_keyword: str
    turn2_reply: str
    turn3_query: str
    turn3_expected_intent: str
    turn3_expected_keyword: str


SCENARIOS: list[RegionalScenario] = [
    RegionalScenario(
        code="jv",
        phone="628999001001",
        turn1_query="Piye kabare status Gunung Merapi saiki?",
        turn1_expected_intent="VOLCANO_STATUS",
        turn1_expected_keyword="Merapi",
        turn2_reply="2",
        turn3_query="Wonten lindhu paling anyar saiki?",
        turn3_expected_intent="EARTHQUAKE",
        turn3_expected_keyword="Magnitudo",
    ),
    RegionalScenario(
        code="su",
        phone="628999001002",
        turn1_query="Kumaha status Gunung Tangkuban Parahu ayeuna?",
        turn1_expected_intent="VOLCANO_STATUS",
        turn1_expected_keyword="Tangkuban Parahu",
        turn2_reply="2",
        turn3_query="Naha aya lini panganyarna ayeuna?",
        turn3_expected_intent="EARTHQUAKE",
        turn3_expected_keyword="Magnitudo",
    ),
    RegionalScenario(
        code="ban",
        phone="628999001003",
        turn1_query="Kenken kabare status Gunung Agung jani?",
        turn1_expected_intent="VOLCANO_STATUS",
        turn1_expected_keyword="Agung",
        turn2_reply="2",
        turn3_query="Wenten linuh terbaru jani di Indonesia?",
        turn3_expected_intent="EARTHQUAKE",
        turn3_expected_keyword="Magnitudo",
    ),
    RegionalScenario(
        code="min",
        phone="628999001004",
        turn1_query="Baa kaba status Gunuang Marapi kini?",
        turn1_expected_intent="VOLCANO_STATUS",
        turn1_expected_keyword="Marapi",
        turn2_reply="2",
        turn3_query="Bilo Gunuang Marapi malatuih tarakhia?",
        turn3_expected_intent="VOLCANO_ERUPTION",
        turn3_expected_keyword="Marapi",
    ),
    RegionalScenario(
        code="mad",
        phone="628999001005",
        turn1_query="Beremma status Gunung Bromo sateya?",
        turn1_expected_intent="VOLCANO_STATUS",
        turn1_expected_keyword="Bromo",
        turn2_reply="2",
        turn3_query="Bila Gunung Bromo erupsi terakhir sateya?",
        turn3_expected_intent="VOLCANO_ERUPTION",
        turn3_expected_keyword="Bromo",
    ),
    RegionalScenario(
        code="bug",
        phone="628999001006",
        turn1_query="Pekkogi status Gunung Lokon makkokkoe?",
        turn1_expected_intent="VOLCANO_STATUS",
        turn1_expected_keyword="Lokon",
        turn2_reply="2",
        turn3_query="Uppanna Gunung Lokon erupsi terakhir?",
        turn3_expected_intent="VOLCANO_ERUPTION",
        turn3_expected_keyword="Lokon",
    ),
    RegionalScenario(
        code="bbc",
        phone="628999001007",
        turn1_query="Boha do status Gunung Sinabung saonari?",
        turn1_expected_intent="VOLCANO_STATUS",
        turn1_expected_keyword="Sinabung",
        turn2_reply="2",
        turn3_query="Andigan do Gunung Sinabung erupsi terakhir?",
        turn3_expected_intent="VOLCANO_ERUPTION",
        turn3_expected_keyword="Sinabung",
    ),
    RegionalScenario(
        code="ace",
        phone="628999001008",
        turn1_query="Pakriban status Gunung Bur Ni Telong jinoe?",
        turn1_expected_intent="VOLCANO_STATUS",
        turn1_expected_keyword="Bur Ni Telong",
        turn2_reply="2",
        turn3_query="Na geumpa terbaru jinoe di Indonesia?",
        turn3_expected_intent="EARTHQUAKE",
        turn3_expected_keyword="Magnitudo",
    ),
    RegionalScenario(
        code="bjn",
        phone="628999001009",
        turn1_query="Kayapa status Gunung Semeru wayahini?",
        turn1_expected_intent="VOLCANO_STATUS",
        turn1_expected_keyword="Semeru",
        turn2_reply="2",
        turn3_query="Kayapa info gempa bumi terbaru wayahini?",
        turn3_expected_intent="EARTHQUAKE",
        turn3_expected_keyword="Magnitudo",
    ),
    RegionalScenario(
        code="mak",
        phone="628999001010",
        turn1_query="Antekamma status Gunung Karangetang sekarang?",
        turn1_expected_intent="VOLCANO_STATUS",
        turn1_expected_keyword="Karangetang",
        turn2_reply="2",
        turn3_query="Antekamma info gempa bumi terbaru?",
        turn3_expected_intent="EARTHQUAKE",
        turn3_expected_keyword="Magnitudo",
    ),
    RegionalScenario(
        code="bew",
        phone="628999001011",
        turn1_query="Gimane status Gunung Gede sekarang?",
        turn1_expected_intent="VOLCANO_STATUS",
        turn1_expected_keyword="Gede",
        turn2_reply="2",
        turn3_query="Ape Gunung Gede aman kagak buat didaki?",
        turn3_expected_intent="VOLCANO_STATUS",
        turn3_expected_keyword="Gede",
    ),
    RegionalScenario(
        code="pal",
        phone="628999001012",
        turn1_query="Cakmano status Gunung Dempo sekarang dulur?",
        turn1_expected_intent="VOLCANO_STATUS",
        turn1_expected_keyword="Dempo",
        turn2_reply="2",
        turn3_query="Cakmano info gempa bumi terbaru dulur?",
        turn3_expected_intent="EARTHQUAKE",
        turn3_expected_keyword="Magnitudo",
    ),
    RegionalScenario(
        code="sas",
        phone="628999001013",
        turn1_query="Berembe status Gunung Rinjani nane?",
        turn1_expected_intent="VOLCANO_STATUS",
        turn1_expected_keyword="Rinjani",
        turn2_reply="2",
        turn3_query="Gunung Rinjani aman ndeq untuk didaki nane?",
        turn3_expected_intent="VOLCANO_STATUS",
        turn3_expected_keyword="Rinjani",
    ),
]


def _parse_reset_seconds(raw: str | None) -> float:
    if not raw:
        return 12.0
    total = 0.0
    for val, unit in re.findall(r"(\d+(?:\.\d+)?)(ms|s|m|h)", str(raw)):
        num = float(val)
        if unit == "ms":
            total += num / 1000.0
        elif unit == "s":
            total += num
        elif unit == "m":
            total += num * 60.0
        elif unit == "h":
            total += num * 3600.0
    return total if total > 0 else 12.0


def _pace_groq_budget(min_tokens: int = 5800, min_gap_seconds: float = 10.0) -> None:
    """Wait only the remaining seconds until Groq's per-minute token bucket refills."""
    try:
        dash = get_ai_providers_dashboard()
        groq = next((p for p in dash.get("providers", []) if p.get("provider") == "groq"), None)
        if not groq:
            return
        last_used = groq.get("last_used_at")
        age_s = 999.0
        if last_used:
            dt = datetime.fromisoformat(str(last_used).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age_s = max(0.0, (datetime.now(timezone.utc) - dt).total_seconds())

        rl = groq.get("rate_limit") or {}
        rem = rl.get("remaining_tokens")
        reset_s = _parse_reset_seconds(rl.get("reset_tokens"))
        needed = 0.0
        if rem is not None and rem < min_tokens and age_s < reset_s + 2.0:
            needed = min(max(0.0, reset_s - age_s + 2.0), 50.0)
        if age_s < min_gap_seconds:
            needed = max(needed, min_gap_seconds - age_s)
        if needed >= 1.0:
            print(f"  [pace] Groq rem={rem}, age={age_s:.1f}s -> sleeping {needed:.1f}s...", flush=True)
            time.sleep(needed)
    except Exception:
        time.sleep(5.0)


def _call_analyze(phone: str, text: str) -> tuple[dict, float]:
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.MS_KEY}",
    }
    payload = json.dumps(
        {"phone_number": phone, "user_input": text, "deliver_via_whatsapp": False}
    ).encode("utf-8")
    req = urllib.request.Request(API_URL, data=payload, headers=headers, method="POST")
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data, round(time.monotonic() - t0, 2)


def _is_localized(output: str) -> bool:
    if not output or not output.strip():
        return False
    return not output.strip().startswith(FALLBACK_MARKER)


def _has_no_leak(output: str) -> bool:
    return not bool(LEAK_RE.search(output or ""))


def run_benchmark() -> dict:
    results = []
    started_at = datetime.now(timezone.utc).isoformat()

    for idx, sc in enumerate(SCENARIOS, 1):
        lang_name = SUPPORTED_LANGUAGES[sc.code]["name"]
        print(f"[{idx:02d}/{len(SCENARIOS)}] Testing {sc.code} ({lang_name})...", flush=True)

        # Turn 1
        _pace_groq_budget(5800, 10.0)
        t1, t1_sec = _call_analyze(sc.phone, sc.turn1_query)
        t1_out = t1.get("output") or ""
        t1_opts = t1.get("follow_up_options") or []
        c1_detect = t1.get("language") == sc.code
        c1_intent = (
            t1.get("intent") == sc.turn1_expected_intent
            and sc.turn1_expected_keyword.casefold() in t1_out.casefold()
            and _has_no_leak(t1_out)
        )
        c1_menu = len(t1_opts) >= 2
        c1_localized = _is_localized(t1_out)

        chosen_opt = t1_opts[int(sc.turn2_reply) - 1] if len(t1_opts) >= int(sc.turn2_reply) else None
        expected_t2_intents = OPTION_INTENT_MAP.get(chosen_opt["id"], set()) if chosen_opt else set()

        # Turn 2 (Follow-up selection)
        _pace_groq_budget(5800, 10.0)
        t2, t2_sec = _call_analyze(sc.phone, sc.turn2_reply)
        t2_out = t2.get("output") or ""
        t2_opts = t2.get("follow_up_options") or []
        c2_lang = t2.get("language") == sc.code
        c2_exec = bool(expected_t2_intents) and (t2.get("intent") in expected_t2_intents) and _has_no_leak(t2_out)
        t2_opt_ids = {o.get("id") for o in t2_opts}
        is_slash_followup = bool(chosen_opt and str(chosen_opt.get("query") or "").startswith("/"))
        c2_norepeat = (
            (is_slash_followup or len(t2_opts) >= 1)
            and (chosen_opt is None or chosen_opt["id"] not in t2_opt_ids)
            and _has_no_leak(t2_out)
        )
        c2_localized = _is_localized(t2_out)

        # Turn 3 (Continued regional question)
        _pace_groq_budget(5800, 10.0)
        t3, t3_sec = _call_analyze(sc.phone, sc.turn3_query)
        t3_out = t3.get("output") or ""
        t3_opts = t3.get("follow_up_options") or []
        c3_lang = t3.get("language") == sc.code
        c3_intent = (
            t3.get("intent") == sc.turn3_expected_intent
            and (
                sc.turn3_expected_keyword.casefold() in t3_out.casefold()
                or (sc.turn3_expected_intent == "EARTHQUAKE" and bool(re.search(r"(?i)\bm\s*\d|gempa|lindhu|lini|linuh|geumpa", t3_out)))
            )
            and _has_no_leak(t3_out)
        )
        c3_menu = len(t3_opts) >= 1
        c3_localized = _is_localized(t3_out)

        checks = {
            "t1_detect": c1_detect,
            "t1_intent_facts": c1_intent,
            "t1_followup_menu": c1_menu,
            "t1_localized": c1_localized,
            "t2_lang_continuity": c2_lang,
            "t2_followup_exec": c2_exec,
            "t2_no_repeat": c2_norepeat,
            "t2_localized": c2_localized,
            "t3_detect": c3_lang,
            "t3_intent_facts": c3_intent,
            "t3_followup_menu": c3_menu,
            "t3_localized": c3_localized,
        }
        understanding_keys = [
            "t1_detect", "t1_intent_facts", "t1_followup_menu",
            "t2_lang_continuity", "t2_followup_exec", "t2_no_repeat",
            "t3_detect", "t3_intent_facts", "t3_followup_menu",
        ]
        loc_keys = ["t1_localized", "t2_localized", "t3_localized"]

        u_score = sum(1 for k in understanding_keys if checks[k])
        l_score = sum(1 for k in loc_keys if checks[k])
        total_score = u_score + l_score

        row = {
            "code": sc.code,
            "name": lang_name,
            "understanding_passed": u_score,
            "understanding_total": len(understanding_keys),
            "understanding_pct": round(u_score / len(understanding_keys) * 100, 1),
            "localization_passed": l_score,
            "localization_total": len(loc_keys),
            "localization_pct": round(l_score / len(loc_keys) * 100, 1),
            "total_passed": total_score,
            "total_checks": len(checks),
            "total_pct": round(total_score / len(checks) * 100, 1),
            "avg_latency_s": round((t1_sec + t2_sec + t3_sec) / 3.0, 2),
            "checks": checks,
            "turns": [
                {
                    "turn": 1,
                    "input": sc.turn1_query,
                    "lang": t1.get("language"),
                    "intent": t1.get("intent"),
                    "translated": t1.get("translated_query"),
                    "localized": c1_localized,
                    "latency_s": t1_sec,
                    "chosen_next": chosen_opt["id"] if chosen_opt else None,
                    "head": t1_out.splitlines()[0][:140] if t1_out else "",
                },
                {
                    "turn": 2,
                    "input": sc.turn2_reply,
                    "lang": t2.get("language"),
                    "intent": t2.get("intent"),
                    "localized": c2_localized,
                    "latency_s": t2_sec,
                    "head": t2_out.splitlines()[0][:140] if t2_out else "",
                },
                {
                    "turn": 3,
                    "input": sc.turn3_query,
                    "lang": t3.get("language"),
                    "intent": t3.get("intent"),
                    "translated": t3.get("translated_query"),
                    "localized": c3_localized,
                    "latency_s": t3_sec,
                    "head": t3_out.splitlines()[0][:140] if t3_out else "",
                },
            ],
        }
        results.append(row)
        print(
            f"  -> {sc.code}: pemahaman={u_score}/9 ({row['understanding_pct']}%), "
            f"lokalisasi={l_score}/3 ({row['localization_pct']}%), "
            f"total={total_score}/12 ({row['total_pct']}%), avg={row['avg_latency_s']}s",
            flush=True,
        )

    total_u = sum(r["understanding_passed"] for r in results)
    max_u = sum(r["understanding_total"] for r in results)
    total_l = sum(r["localization_passed"] for r in results)
    max_l = sum(r["localization_total"] for r in results)
    total_all = total_u + total_l
    max_all = max_u + max_l

    summary = {
        "started_at": started_at,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "languages_tested": len(results),
        "turns_per_language": 3,
        "total_turns": len(results) * 3,
        "overall": {
            "understanding_passed": total_u,
            "understanding_total": max_u,
            "understanding_pct": round(total_u / max_u * 100, 1),
            "localization_passed": total_l,
            "localization_total": max_l,
            "localization_pct": round(total_l / max_l * 100, 1),
            "total_passed": total_all,
            "total_checks": max_all,
            "total_pct": round(total_all / max_all * 100, 1),
        },
        "results": results,
    }
    return summary


if __name__ == "__main__":
    report = run_benchmark()
    out_path = Path(os.getenv("BENCHMARK_OUT", "/tmp/regional_benchmark_results.json"))
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== SUMMARY ===", flush=True)
    print(json.dumps(report["overall"], indent=2), flush=True)
    print(f"Detailed results written to {out_path}", flush=True)
