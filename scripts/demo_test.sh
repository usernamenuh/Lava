#!/usr/bin/env bash
# Quick end-to-end smoke test & hackathon demo script for LAVA Backend
set -euo pipefail

BASE_URL="${LAVA_URL:-http://localhost:8005}"
API_KEY="${MS_KEY:-}"
if [[ -z "${API_KEY}" && -f "backend/.env" ]]; then
  API_KEY="$(grep -E '^MS_KEY=' backend/.env | head -n1 | cut -d= -f2- | tr -d '\r\n')"
fi
if [[ -z "${API_KEY}" ]]; then
  echo "ERROR: Set MS_KEY di environment atau backend/.env sebelum menjalankan demo_test.sh." >&2
  exit 1
fi
DEMO_PHONE="${DEMO_PHONE:-6281234567890}"

echo "=== 1. Health Check ==="
curl -fsS "${BASE_URL}/health" | python3 -m json.tool

echo ""
echo "=== 2. Greeting & Help ==="
curl -fsS -X POST "${BASE_URL}/api/v1/whatsapp/analyze" \
  -H "Authorization: Bearer ${API_KEY}" \
  -H "Content-Type: application/json" \
  -d "{\"phone_number\":\"${DEMO_PHONE}\",\"user_input\":\"Halo LAVA\"}" | python3 -m json.tool

echo ""
echo "=== 3. Tanya Status Gunung Api (Bahasa Jawa) ==="
curl -fsS -X POST "${BASE_URL}/api/v1/whatsapp/analyze" \
  -H "Authorization: Bearer ${API_KEY}" \
  -H "Content-Type: application/json" \
  -d "{\"phone_number\":\"${DEMO_PHONE}\",\"user_input\":\"Piye kabare Gunung Merapi saiki?\"}" | python3 -m json.tool

echo ""
echo "=== 4. Share Location (Sleman, dekat Merapi) + Tawaran Consent ==="
curl -fsS -X POST "${BASE_URL}/api/v1/whatsapp/analyze" \
  -H "Authorization: Bearer ${API_KEY}" \
  -H "Content-Type: application/json" \
  -d "{\"phone_number\":\"${DEMO_PHONE}\",\"latitude\":-7.65,\"longitude\":110.42,\"location_name\":\"Kec. Pakem, Sleman\"}" | python3 -m json.tool

echo ""
echo "=== 5. Konfirmasi Persetujuan Lokasi (SETUJU) ==="
curl -fsS -X POST "${BASE_URL}/api/v1/whatsapp/analyze" \
  -H "Authorization: Bearer ${API_KEY}" \
  -H "Content-Type: application/json" \
  -d "{\"phone_number\":\"${DEMO_PHONE}\",\"user_input\":\"SETUJU\"}" | python3 -m json.tool

echo ""
echo "=== 6. Simulasi Peringatan Kebencanaan Otomatis (Dry Run) ==="
curl -fsS -X POST "${BASE_URL}/api/v1/admin/alerts/trigger" \
  -H "Authorization: Bearer ${API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{
    "disaster_type": "volcano_eruption",
    "title": "Simulasi Erupsi Gunung Merapi",
    "severity": "critical",
    "summary": "Teramati awan panas guguran sejauh 4 km ke arah barat daya.",
    "recommendation": "Masyarakat dalam radius 7 km harap segera mengungsi mengikuti arahan PVMBG dan BPBD.",
    "latitude": -7.5407,
    "longitude": 110.4457,
    "radius_km": 30,
    "volcano_code": "MER",
    "volcano_name": "Merapi",
    "is_simulation": true,
    "dry_run": true
  }' | python3 -m json.tool
