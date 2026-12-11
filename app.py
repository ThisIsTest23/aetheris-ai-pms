"""
Hugging Face Spaces (Free Gradio SDK) Entry Point
=================================================
1. Deterministically generates hris_pms.db on first boot (~35s) if absent.
2. Launches the unified Aetheris AI PMS + HRIS Publisher server on 0.0.0.0:7860.
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "hris_pms.db")

if not os.path.exists(DB_PATH):
    print("[HF-Space] First boot detected: generating 10-year 5,500-employee HRIS database...")
    import generate_hris_data
    import extend_hris_schema

    generate_hris_data.generate_database()
    extend_hris_schema.main()
    print("[HF-Space] Database ready!")

os.environ.setdefault("HOST", "0.0.0.0")
os.environ.setdefault("PORT", "7860")

import server

if __name__ == "__main__":
    server.run_server()
