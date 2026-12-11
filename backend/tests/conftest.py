"""Set isolated test configuration before any service modules are imported."""

import os
from pathlib import Path


_test_db = Path(__file__).parent / "test_lava.db"
os.environ.update({
    "DATABASE_URL": f"sqlite+aiosqlite:///{_test_db}",
    "SYNC_DATABASE_URL": f"sqlite:///{_test_db}",
    "ALERT_MONITOR_ENABLED": "false",
    "REGIONAL_DEEP_TRANSLATOR_FALLBACK": "false",
    "MS_KEY": "test-lava-ms-key",
    "DEFAULT_ADMIN_EMAIL": "admin@lava.pvmbg.go.id",
    "DEFAULT_ADMIN_PASSWORD": "testpass123",
    "APP_ID": "",
    "SECRET_KEY": "",
    "MAGMA_API_TOKEN": "",
    "GROQ_API_KEY": "",
    "GEMINI_API_KEY": "",
    "OPENROUTER_API_KEY": "",
})
