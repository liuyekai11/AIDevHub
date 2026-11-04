"""Run minimal DeepSeek API tests and write a JSON summary to docs/reports."""
from __future__ import annotations

import os
import json
import time
from pathlib import Path
from dotenv import load_dotenv

# Ensure project root is on sys.path so this script can be executed directly
import sys
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from app.ai.deepseek_provider import DeepSeekProvider


def run_tests():
    api_key = os.getenv("DEEPSEEK_API_KEY")
    base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")

    out = {"auth": {}, "models": None, "flash": None, "pro": None}

    provider = DeepSeekProvider(api_key=api_key, base_url=base_url, timeout=30.0)

    # Test connection / models
    t0 = time.time()
    auth_res = provider.test_connection()
    out["auth"] = auth_res
    out["auth"]["checked_at"] = time.time() - t0

    # Perform minimal chat tests via HTTP fallback (or SDK if available)
    prompt = "请用一句话介绍你自己。"
    params = {
        "max_tokens": 16,
        "temperature": 0,
    }

    for key, model in (("flash", "deepseek-flash"), ("pro", "deepseek-v4-pro")):
        try:
            t0 = time.time()
            res = provider.chat(model=model, prompt=prompt, max_tokens=params["max_tokens"])  # provider.chat will use HTTP fallback if needed
            res["checked_at"] = time.time() - t0
            # sanitize: remove any Authorization headers or key traces (provider.chat does not return headers)
            out[key] = res
        except Exception as e:
            out[key] = {"ok": False, "error": str(e)}

    # Write results
    reports_dir = ROOT / "docs" / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    out_file = reports_dir / "deepseek_test_result.json"
    with out_file.open("w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print("DeepSeek test written to:", str(out_file))
    return out


if __name__ == "__main__":
    res = run_tests()
    print(json.dumps(res, ensure_ascii=False, indent=2))
