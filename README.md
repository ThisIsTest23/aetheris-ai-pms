---
title: Aetheris AI PMS — Integrated HRIS Dashboard
emoji: 🧠
colorFrom: blue
colorTo: purple
sdk: gradio
sdk_version: 5.12.0
app_file: app.py
pinned: false
---

# Aetheris AI PMS — Integrated HRIS Dashboard

An end-to-end **Workday / SAP SuccessFactors-style HRIS + AI Performance Management System (PMS)** built on a simulated 10-year enterprise dataset (**5,527 active employees**, 70.4% at 7y+ tenure / 29.6% at 1–5y tenure, plus 2,603 historical exits across 22 normalized relational tables).

## Integrated Portals (All Live on One Free Space)
- **Main AI PMS Dashboard:** `/` — Department & Employee selector, What-If Appraisal/Hike Simulator, Employee-Level Memory, AI Recommended Appraisal, Internal/External Pay Parity, NLP Manager Happiness, Engagement & eNPS Forecast, Logistic Flight Risk (AUC 0.853), Replacement Contingency, Career Growth, and High-Perf Flight Risk Watchlist.
- **HRIS Backend Data Publisher:** `/publisher` — Edit live backend HRIS records (Salary, MBO Goals, Burnout, Engagement, Manager Feedback, Employee Memory) and publish changes that auto-sync to the Main Dashboard in real time.
- **LMS & Skills Portal:** `/lms` — Edit skill proficiency levels, browse all 20 LMS programs, assign courses, and mark completions.
- **Comp & Benefits Portal:** `/compben` — Adjust salaries, edit external Industry Market Benchmarks (P25/P50/P75/P90), compare internal peers, and inspect payroll runs.
- **Career Growth, Mobility & ATS Portal:** `/mobility` — Execute live Promotions/Lateral Moves and open live ATS backfill requisitions.

## Deploy to Hugging Face Spaces (100% Free — Gradio SDK)
1. Create a new Space on [huggingface.co/new-space](https://huggingface.co/new-space) and choose **Gradio** (Free CPU Basic).
2. From `e:\HRBP_TermV`, run:
   ```powershell
   git init
   git branch -M main
   git add .
   git commit -m "Deploy Aetheris AI PMS Dashboard"
   git remote add hf https://huggingface.co/spaces/<YOUR_USERNAME>/<YOUR_SPACE_NAME>
   git push -u hf main
   ```
3. On first boot (~35s), `app.py` builds the 10-year SQLite database and launches your full Material 3 dashboard + all integrated portals on port `7860`!
