# Enterprise HRIS + AI PMS Database Documentation

**Company Profile (Simulated):** *Aetheris AI Solutions* — ITes & AI Acceleration Services company serving US Fortune 500 enterprise clients across BFSI, Healthcare, Retail, Tech/SaaS, Manufacturing, and Telecom.  
**HRIS Architecture Style:** Modeled after **Workday HCM / SAP SuccessFactors** with end-to-end system-level integration across Core HR, ATS/Recruiting, Payroll/Compensation, MBO Performance Management, Skills/LMS, Internal Mobility, Engagement Surveys, Time/Attendance, and Offboarding.  
**Historical Window:** 10 years (`2016-01-01` to `2026-12-11`, 10 annual MBO appraisal cycles `FY2017`–`FY2026`).

---

## 1. Verified Workforce & Simulation Metrics

| Metric | Value |
| :--- | :--- |
| **SQLite Database** | `hris_pms.db` (99.1 MB, 0 FK violations) |
| **CSV Exports** | `csv_exports/*.csv` (all 22 tables) |
| **Active Workforce (as of 2026-12-11)** | **5,527** employees |
| **Historical Exited Employees (2017–2026)** | **2,603** employees (Total history: **8,130**) |
| **Active Tenure: 7y+ (hired 2016–2019)** | **3,889 (70.4%)** — incl. **1,087 (19.7%)** at 10y+ |
| **Active Tenure: 1–5y (hired 2022–2025)** | **1,638 (29.6%)** — incl. 1-year hires from 2025 |
| **Geography Split (Active)** | **69.7%** India Delivery (5 hubs) / **30.3%** US Client Hubs (4 cities) |
| **Exits Breakdown** | Voluntary: **1,651** · Involuntary–Performance: **880** · Restructuring: **72** |

---

## 2. Embedded Causal Signals for AI PMS Modeling

The database is not random noise — it embeds realistic HR causal mechanics so ML/AI models can learn and forecast every target PMS capability:

1. **Appraisal & Hike → Post-Appraisal Happiness/Satisfaction Forecast:**
   - `Corr(hike_gap_pct, satisfaction_delta_from_midyear)` = **+0.715**
   - `Corr(hike_gap_pct, post_appraisal_satisfaction)` = **+0.566**
   - `Corr(post_appraisal_satisfaction, happiness_index)` = **+0.887**
   - Drivers include `hike_gap_pct` (`actual_hike - expected_hike`), `rating_gap` (`overall_rating - self_rating`), `market_compa_ratio`, passed-over promotions (`promotion_recommended=1, promotion_granted=0`), `pip_flag`, and `burnout_risk_index`.
2. **Post-Appraisal Satisfaction → 12-Month Exit Risk:**
   - Satisfaction `< 5.0`: **22.91%** 12-month exit rate
   - Satisfaction `5.0 – 6.5`: **5.46%** 12-month exit rate
   - Satisfaction `6.5 – 8.0`: **1.36%** 12-month exit rate
   - Satisfaction `8.0+`: **0.26%** 12-month exit rate
3. **Skill Gaps → LMS Training Recommendations:**
   - Completed trainings (`12,398` tracked) produce an average **+6.25 pts** next-cycle MBO score lift and raise employee skill proficiency.
4. **Underperformers → Lateral Move vs. Backfill Hire:**
   - Employees with low `role_fit` rescued via `Lateral Move - Performance Rescue` (`473` tracked) improve from avg rating **1.74 → 3.22 (+1.48)**.
   - Unrescued chronic underperformers (`pip_flag = 1`) transition to `Involuntary - Performance` exits linked directly to `Backfill - Performance` requisitions in `job_requisitions`.

---

## 3. Complete Table Inventory (22 Tables)

| # | HRIS Domain | Table Name | Rows | Purpose |
|---:|:---|:---|---:|:---|
| 1 | Core HR | `departments` | 10 | Business units, cost centers, billable flag, budgets |
| 2 | Core HR | `locations` | 9 | 5 India delivery centers + 4 US hubs, FX & COL index |
| 3 | Core HR | `job_roles` | 40 | IC (L1–L4) & Mgmt (M1–M2) roles, salary bands, bill rates |
| 4 | Core HR | `employees` | 8,130 | Master employee directory (5,527 Active, 2,603 Exited) |
| 5 | Delivery | `client_projects` | 15 | US Fortune 500 AI acceleration client programs |
| 6 | Delivery | `employee_project_allocations` | 44,755 | Annual billable allocation %, client CSAT, project role |
| 7 | Recruiting (ATS) | `job_requisitions` | 10,066 | New headcount, attrition backfills, performance backfills |
| 8 | Recruiting (ATS) | `candidates_recruitment` | 11,824 | Hired + rejected/declined candidates, interview & tech scores |
| 9 | Compensation | `compensation_history` | 58,007 | Hire, annual appraisal, and promotion salary/bonus/compa-ratio |
| 10 | Payroll | `payroll_ledger` | 176,554 | Annual summaries (2016–2024) + Monthly runs (2025–2026) |
| 11 | PMS (MBO) | `appraisal_cycles` | 10 | Annual cycle definitions (`FY2017`–`FY2026`) & hike pools |
| 12 | PMS (MBO) | `mbo_goals` | 199,508 | 4 weighted MBO goals per employee-year (sum = 100%) |
| 13 | PMS (MBO) | `performance_appraisals` | 49,877 | MBO score, rating 1–5, self vs mgr gap, expected/rec/actual hike, PIP |
| 14 | Skills & LMS | `skills_catalog` | 20 | Core GenAI, MLOps, Cloud, Delivery, and Leadership skills |
| 15 | Skills & LMS | `role_required_skills` | 191 | Required proficiency (1–5) per role for gap analysis |
| 16 | Skills & LMS | `employee_skills` | 60,267 | Current employee skill proficiency & certification flags |
| 17 | Skills & LMS | `training_programs` | 20 | Bootcamps, certifications, duration, cost mapped to skills |
| 18 | Skills & LMS | `training_enrollments` | 18,099 | Enrollment status, pre/post scores, observed next-cycle MBO lift |
| 19 | Mobility | `internal_movements` | 3,018 | Promotions, skill-fit lateral moves, performance rescues (`pre`/`post` rating) |
| 20 | Engagement | `engagement_surveys` | 99,754 | Bi-annual Mid-Year Pulse & Post-Appraisal Satisfaction/Happiness/Engagement |
| 21 | Time & Absence | `attendance_leave_annual` | 51,828 | Weekly hours, overtime, PTO, utilization %, burnout risk index |
| 22 | Offboarding | `exit_records` | 2,603 | Exit type, primary reason, regrettable flag, days post-appraisal, backfill req |

---

## 4. Pre-Built AI-PMS Analytical Views

Ready-to-query SQL views are included inside `hris_pms.db`:

- **`v_pms_employee_360`** (`5,527` rows): Active employee snapshot joining Core HR, FY2026 compensation/compa-ratio, MBO appraisal, post-appraisal satisfaction/happiness, and burnout index.
- **`v_pms_exit_risk_panel`** (`49,877` rows): Employee-year longitudinal ML training table with Mid-Year vs Post-Appraisal engagement shifts, `hike_gap_pct`, `rating_gap`, `compa_ratio`, `burnout_risk_index`, and binary `exited_within_12m` target label.
- **`v_skill_gap_training_match`** (`5,454` rows): Active employees with `skill_gap > 0` automatically joined to matching LMS `training_programs` with cost and duration.
- **`v_underperformer_action_panel`** (`1,238` rows): Active FY2026 underperformers (`overall_rating <= 2`) with prior-year rating, PIP status, engagement, burnout, and role skill-gap counts to drive Lateral Move vs. Backfill Hire decisions.

---

## 5. Reproducibility

To regenerate or re-validate the database at any time:
```powershell
python generate_hris_data.py
python validate_database.py
```
