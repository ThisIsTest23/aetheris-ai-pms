"""
Real-Time Integrated AI PMS Intelligence Engine
===============================================
Connects directly to e:/HRBP_TermV/hris_pms.db and computes:
  - NLP Manager Happiness Score (from qualitative manager feedback)
  - Team-Benchmarked AI Recommended Appraisal Score
  - System-Wide Internal & External Pay Parity + Recommended Hike %
  - Talent Type Classification (Criticality x Performance 2x3 Matrix)
  - Employee-Memory Personalized Engagement, Job Satisfaction & eNPS Forecast
  - Trained Logistic Flight Risk Model (10-year historical exit data + employee memory)
  - Replacement Contingency Planner (Internal Ready Successors vs External ATS Hire)
  - Career Growth & Open Vacancy Recommender (Promotion + Lateral Mobility)
  - Training Need Analysis (Role Gaps + Peer Benchmark + Career Prep -> LMS Programs)
  - Live Write-Back Operations (Payroll/Appraisal Commit, LMS Enroll, ATS Backfill, Feedback Update)
"""

import json
import math
import os
import sqlite3
from datetime import date
import numpy as np

from extend_hris_schema import POSITIVE_WEIGHTS, NEGATIVE_WEIGHTS, score_manager_feedback_text

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "hris_pms.db")

RATING_LABELS = {
    1: "Unsatisfactory",
    2: "Needs Improvement",
    3: "Meets Expectations",
    4: "Exceeds Expectations",
    5: "Outstanding",
}


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def ensure_sync_table():
    conn = get_conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS system_sync_meta (
            key TEXT PRIMARY KEY,
            version INTEGER NOT NULL DEFAULT 1,
            last_event TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        INSERT OR IGNORE INTO system_sync_meta (key, version, last_event, updated_at)
        VALUES ('hris_db', 1, 'Initialized', datetime('now'))
    """)
    conn.commit()
    conn.close()


def bump_db_version(event_desc: str) -> int:
    conn = get_conn()
    conn.execute("""
        UPDATE system_sync_meta
        SET version = version + 1, last_event = ?, updated_at = datetime('now')
        WHERE key = 'hris_db'
    """, (event_desc,))
    ver = conn.execute("SELECT version FROM system_sync_meta WHERE key = 'hris_db'").fetchone()[0]
    conn.commit()
    conn.close()
    return int(ver)


def get_db_version() -> dict:
    conn = get_conn()
    row = conn.execute("SELECT version, last_event, updated_at FROM system_sync_meta WHERE key = 'hris_db'").fetchone()
    conn.close()
    return dict(row) if row else {"version": 1, "last_event": "Initialized", "updated_at": ""}


ensure_sync_table()


def sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


class FlightRiskLogisticModel:
    """
    Real L2-regularized Logistic Regression trained in pure NumPy directly on
    the 10-year historical panel (v_pms_exit_risk_panel, cycles 2017-2025).
    Features:
      0: post_appraisal_satisfaction (1-10)
      1: post_appraisal_happiness (1-10)
      2: hike_gap_pct (actual - expected)
      3: market_compa_ratio
      4: burnout_risk_index (0-1)
      5: tenure_at_cycle (years)
      6: overall_rating (1-5)
      7: promo_passed_over (0 or 1)
    """

    def __init__(self):
        self.weights = None
        self.bias = 0.0
        self.means = None
        self.stds = None
        self.train_rows = 0
        self.train_auc_approx = 0.0
        self.fit_from_db()

    def fit_from_db(self):
        conn = get_conn()
        rows = conn.execute("""
            SELECT
                post_appraisal_satisfaction,
                post_appraisal_happiness,
                hike_gap_pct,
                market_compa_ratio,
                burnout_risk_index,
                tenure_at_cycle,
                overall_rating,
                CASE WHEN promotion_recommended = 1 AND promotion_granted = 0 THEN 1.0 ELSE 0.0 END AS promo_missed,
                exited_within_12m
            FROM v_pms_exit_risk_panel
            WHERE cycle_year BETWEEN 2017 AND 2025
              AND post_appraisal_satisfaction IS NOT NULL
              AND market_compa_ratio IS NOT NULL
              AND burnout_risk_index IS NOT NULL
        """).fetchall()
        conn.close()

        arr = np.array([tuple(r) for r in rows], dtype=np.float64)
        X = arr[:, :8]
        y = arr[:, 8]
        self.train_rows = len(y)

        self.means = X.mean(axis=0)
        self.stds = np.where(X.std(axis=0) < 1e-6, 1.0, X.std(axis=0))
        Xn = (X - self.means) / self.stds

        # Gradient descent with L2 regularization
        w = np.zeros(X.shape[1], dtype=np.float64)
        b = -2.5
        lr = 0.25
        reg = 1e-3
        n = float(len(y))
        for _ in range(280):
            z = np.clip(Xn @ w + b, -30, 30)
            p = 1.0 / (1.0 + np.exp(-z))
            diff = p - y
            grad_w = (Xn.T @ diff) / n + reg * w
            grad_b = float(diff.mean())
            w -= lr * grad_w
            b -= lr * grad_b

        self.weights = w
        self.bias = b

        # Compute Mann-Whitney / ROC-AUC approximation on a 4,000-row sample
        probs = 1.0 / (1.0 + np.exp(-np.clip(Xn @ w + b, -30, 30)))
        pos = probs[y == 1]
        neg = probs[y == 0]
        if len(pos) > 0 and len(neg) > 0:
            rng = np.random.default_rng(7)
            p_s = rng.choice(pos, size=min(1500, len(pos)), replace=False)
            n_s = rng.choice(neg, size=min(1500, len(neg)), replace=False)
            self.train_auc_approx = round(float(np.mean(p_s[:, None] > n_s[None, :])), 3)

    def predict_proba(self, features: list[float]) -> float:
        x = (np.array(features, dtype=np.float64) - self.means) / self.stds
        z = float(np.clip(np.dot(x, self.weights) + self.bias, -20.0, 20.0))
        return sigmoid(z)


# Singleton trained model (re-trainable live via API)
FLIGHT_MODEL = FlightRiskLogisticModel()


def analyze_feedback_signals(text: str) -> dict:
    score, label = score_manager_feedback_text(text)
    low = text.lower()
    pos_hits = sorted([k for k in POSITIVE_WEIGHTS if k in low], key=lambda k: -POSITIVE_WEIGHTS[k])
    neg_hits = sorted([k for k in NEGATIVE_WEIGHTS if k in low], key=lambda k: NEGATIVE_WEIGHTS[k])
    return {
        "score": score,
        "label": label,
        "positive_signals": pos_hits[:6],
        "negative_signals": neg_hits[:6],
    }


def score_to_rating_band(score: float) -> tuple[int, str]:
    """Standard HR appraisal band thresholds (4.0+ = Exceeds Expectations, 3.0-3.99 = Meets)."""
    if score >= 4.70:
        return 5, RATING_LABELS[5]
    if score >= 4.00:
        return 4, RATING_LABELS[4]
    if score >= 3.00:
        return 3, RATING_LABELS[3]
    if score >= 2.00:
        return 2, RATING_LABELS[2]
    return 1, RATING_LABELS[1]


def classify_talent_type(overall_rating: float, is_critical_role: int, job_level: int, hipo: int) -> dict:
    critical_seat = (is_critical_role == 1) or (job_level >= 5)
    if overall_rating >= 4.0 or (overall_rating >= 3.6 and hipo == 1):
        perf_band = "High Performer"
    elif overall_rating >= 2.6:
        perf_band = "Core Contributor"
    else:
        perf_band = "Underperformer"

    if perf_band == "High Performer" and critical_seat:
        code, title, color = "STAR_CRITICAL", "Critical Star in Critical Role", "emerald"
        action = "Top retention priority. Align pay >= Market P60, accelerate promotion/stock, and maintain succession backup."
    elif perf_band == "High Performer" and not critical_seat:
        code, title, color = "STAR_NONCRIT", "High Performer in Non-Critical Role", "cyan"
        action = "Prime candidate for lateral movement or promotion into a Critical AI Acceleration role."
    elif perf_band == "Core Contributor" and critical_seat:
        code, title, color = "CORE_CRITICAL", "Core Contributor in Critical Role", "blue"
        action = "Retain & upskill via targeted AI/GenAI LMS bootcamps to lift into Star tier."
    elif perf_band == "Core Contributor" and not critical_seat:
        code, title, color = "CORE_NONCRIT", "Solid Contributor in Non-Critical Role", "slate"
        action = "Standard merit progression; offer selective cross-skilling if career aspiration aligns."
    elif perf_band == "Underperformer" and critical_seat:
        code, title, color = "RISK_CRITICAL", "Underperformer in Critical Role", "rose"
        action = "Urgent action: Evaluate Lateral Move Rescue into better-fit role OR activate PIP + ATS Backfill Contingency."
    else:
        code, title, color = "RISK_NONCRIT", "Underperformer in Non-Critical Role", "amber"
        action = "Targeted LMS skill remediation & coaching; monitor next-cycle MBO recovery."

    return {
        "code": code,
        "label": title,
        "perf_band": perf_band,
        "role_criticality": "Critical Role" if critical_seat else "Non-Critical Role",
        "color": color,
        "recommended_strategy": action,
    }


def forecast_employee_response(
    emp_ctx: dict,
    memory: dict,
    proposed_rating: float,
    proposed_hike_pct: float,
    promote_flag: bool = False,
) -> dict:
    """
    Personalized Employee-Memory Engagement, eNPS, Job Satisfaction & Flight Risk Forecaster.
    Responds live to any What-If change in proposed_rating, proposed_hike_pct, or promote_flag!
    """
    is_india = (emp_ctx["region"] == "India Delivery")
    mid_sat = emp_ctx["midyear_satisfaction"]
    wlb = emp_ctx["midyear_wlb"]
    mgr_sup = emp_ctx["midyear_mgr_support"]
    comp_fair_mid = emp_ctx["midyear_comp_fairness"]
    growth_mid = emp_ctx["midyear_career_growth"]
    burnout = emp_ctx["burnout_risk_index"]

    # Employee's personalized expectations (incorporating historical bias from memory!)
    self_rating_est = float(np.clip(emp_ctx["self_rating"], 1.0, 5.0))
    expected_hike = float(emp_ctx["expected_hike_pct"])

    rating_gap = round(proposed_rating - self_rating_est, 2)
    hike_gap = round(proposed_hike_pct - expected_hike, 2)

    # Employee-level memory sensitivities!
    r_sens = memory["rating_sensitivity"]
    h_sens = memory["hike_sensitivity"]
    p_sens = memory["promotion_sensitivity"]
    w_sens = memory["wlb_sensitivity"]
    m_sens = memory["manager_feedback_sensitivity"]

    # Personalized causal effects
    region_hike_scale = 0.24 if is_india else 0.38
    hike_effect = hike_gap * region_hike_scale * h_sens
    rating_effect = rating_gap * 0.72 * r_sens

    promo_rec = emp_ctx["promotion_recommended"]
    if promote_flag:
        promo_effect = 0.90 * p_sens
    elif promo_rec == 1 and not promote_flag:
        promo_effect = -1.15 * p_sens
    else:
        promo_effect = 0.0

    pip_effect = -1.35 if proposed_rating < 1.8 else 0.0
    mgr_hap_norm = (emp_ctx["manager_happiness_score"] - 65.0) / 35.0  # -1.7 to +1.0
    mgr_effect = mgr_hap_norm * 0.45 * m_sens
    burnout_drag = -max(0.0, (burnout - 0.55) * 1.6) * w_sens

    # Post-appraisal projected scores
    sat_delta = round(0.52 * hike_effect + 0.52 * rating_effect + 0.60 * promo_effect + 0.55 * pip_effect + 0.35 * mgr_effect + 0.30 * burnout_drag, 2)
    post_sat = round(float(np.clip(mid_sat + sat_delta, 1.0, 10.0)), 2)
    actual_delta = round(post_sat - mid_sat, 2)

    comp_fair_post = round(float(np.clip(comp_fair_mid + hike_effect * 1.05, 1.0, 10.0)), 2)
    growth_post = round(float(np.clip(growth_mid + promo_effect * 0.85 + (0.45 if proposed_rating >= 4 else -0.35 if proposed_rating <= 2 else 0.0), 1.0, 10.0)), 2)

    post_hap = round(float(np.clip(0.58 * post_sat + 0.26 * wlb + 0.16 * comp_fair_post, 1.0, 10.0)), 2)
    post_eng = round(float(np.clip(0.54 * post_sat + 0.28 * growth_post + 0.18 * mgr_sup, 1.0, 10.0)), 2)

    # eNPS score (-100 to +100 individual propensity + category)
    enps_score = round((post_sat - 6.5) * 26.0, 0)
    enps_score = int(np.clip(enps_score, -100, 100))
    if post_sat >= 8.0:
        enps_cat = "Promoter"
    elif post_sat >= 6.0:
        enps_cat = "Passive"
    else:
        enps_cat = "Detractor"

    # New post-hike compa-ratio
    new_salary = emp_ctx["base_salary_usd"] * (1.0 + proposed_hike_pct / 100.0)
    new_compa = round(new_salary / max(1.0, emp_ctx["internal_mid_usd"]), 3)

    # Trained Logistic Flight Risk Model + Employee Memory Adjustment
    promo_missed_flag = 1.0 if (promo_rec == 1 and not promote_flag) else 0.0
    base_prob = FLIGHT_MODEL.predict_proba([
        post_sat, post_hap, hike_gap, new_compa, burnout,
        emp_ctx["tenure_years"], proposed_rating, promo_missed_flag
    ])

    # Apply personalized memory amplification (e.g. Comp-Sensitive moves faster on low hike; Stability-Focused stays longer)
    mem_logit = math.log(max(1e-4, base_prob) / max(1e-4, 1.0 - base_prob))
    if hike_gap < -1.5:
        mem_logit += (-hike_gap) * 0.06 * (h_sens - 1.0)
    if rating_gap < -0.5:
        mem_logit += (-rating_gap) * 0.22 * (r_sens - 1.0)
    if memory["persona_archetype"] in ("Stability & WLB Focused", "Risk-Averse Steady Contributor") and burnout < 0.65:
        mem_logit -= 0.35
    flight_prob = round(sigmoid(mem_logit) * 100.0, 1)

    if flight_prob >= 45.0:
        risk_tier = "Critical"
    elif flight_prob >= 25.0:
        risk_tier = "Elevated"
    elif flight_prob >= 12.0:
        risk_tier = "Moderate"
    else:
        risk_tier = "Low"

    # Explainable top drivers
    drivers = []
    if hike_gap < -1.0:
        drivers.append({"factor": f"Hike Gap ({hike_gap:+.1f}% vs expected {expected_hike:.1f}%)", "impact": "High Risk", "direction": "negative"})
    elif hike_gap >= 1.0:
        drivers.append({"factor": f"Above-Expectation Hike ({hike_gap:+.1f}%)", "impact": "Retaining", "direction": "positive"})
    if rating_gap < -0.4:
        drivers.append({"factor": f"Appraisal Rating Gap ({rating_gap:+.2f} vs self {self_rating_est:.1f})", "impact": "High Risk" if r_sens >= 1.2 else "Moderate Risk", "direction": "negative"})
    if new_compa < 0.92:
        drivers.append({"factor": f"Below-Band Compa-Ratio ({new_compa:.2f}x)", "impact": "High Risk", "direction": "negative"})
    if burnout >= 0.62:
        drivers.append({"factor": f"Elevated Burnout Index ({burnout:.2f})", "impact": "Moderate Risk" if w_sens < 1.3 else "High Risk", "direction": "negative"})
    if promo_missed_flag == 1.0:
        drivers.append({"factor": "Recommended Promotion Not Granted", "impact": "High Risk" if p_sens >= 1.2 else "Moderate Risk", "direction": "negative"})
    if promote_flag:
        drivers.append({"factor": "Promotion Granted (+Level Progression)", "impact": "Strong Retention", "direction": "positive"})
    if not drivers:
        drivers.append({"factor": "Balanced Comp, Rating & Engagement", "impact": "Stable", "direction": "positive"})

    return {
        "proposed_rating": round(proposed_rating, 2),
        "proposed_hike_pct": round(proposed_hike_pct, 2),
        "promote_flag": promote_flag,
        "projected_salary_usd": round(new_salary, 2),
        "projected_compa_ratio": new_compa,
        "expected_hike_pct": round(expected_hike, 2),
        "hike_gap_pct": hike_gap,
        "rating_gap": rating_gap,
        "job_satisfaction": post_sat,
        "satisfaction_delta": actual_delta,
        "happiness_index": post_hap,
        "engagement_score": post_eng,
        "comp_fairness": comp_fair_post,
        "career_growth_perception": growth_post,
        "enps_score": enps_score,
        "enps_category": enps_cat,
        "flight_risk_pct": flight_prob,
        "risk_tier": risk_tier,
        "drivers": drivers,
    }


def get_employee_dashboard_payload(
    employee_id: int,
    override_hike: float | None = None,
    override_rating: float | None = None,
    override_promote: bool | None = None,
) -> dict:
    """Builds the complete real-time integrated HRIS + AI PMS payload for one employee."""
    conn = get_conn()

    # 1. Core Employee Profile
    emp = conn.execute("""
        SELECT e.*, d.department_name, d.business_unit, d.is_billable_unit,
               l.city, l.country, l.region, l.currency, l.fx_to_usd, l.cost_of_living_idx,
               r.role_code, r.role_title, r.job_family, r.track, r.level_label,
               r.min_salary_usd, r.mid_salary_usd, r.max_salary_usd, r.is_critical_ai_role, r.bill_rate_usd_hr,
               m.first_name || ' ' || m.last_name AS manager_name
        FROM employees e
        JOIN departments d ON e.department_id = d.department_id
        JOIN locations l ON e.location_id = l.location_id
        JOIN job_roles r ON e.job_role_id = r.job_role_id
        LEFT JOIN employees m ON e.manager_id = m.employee_id
        WHERE e.employee_id = ?
    """, (employee_id,)).fetchone()
    if not emp:
        conn.close()
        raise ValueError(f"Employee {employee_id} not found")
    emp = dict(emp)

    # 2. Employee Memory Profile
    mem_row = conn.execute("SELECT * FROM employee_memory_profiles WHERE employee_id = ?", (employee_id,)).fetchone()
    memory = dict(mem_row) if mem_row else {
        "persona_archetype": "Risk-Averse Steady Contributor",
        "rating_sensitivity": 1.0, "hike_sensitivity": 1.0, "promotion_sensitivity": 1.0,
        "wlb_sensitivity": 1.0, "manager_feedback_sensitivity": 1.0,
        "career_aspiration": "Role Stability & Mastery",
        "historical_hike_expectation_bias": 0.5, "historical_self_rating_bias": 0.4,
        "memory_notes": "Default behavioral profile.",
    }

    # 3. Historical Appraisals (all cycles) + Latest FY2026
    apprs = [dict(r) for r in conn.execute("""
        SELECT * FROM performance_appraisals WHERE employee_id = ? ORDER BY cycle_year ASC
    """, (employee_id,)).fetchall()]
    latest_appr = apprs[-1] if apprs else None
    latest_cycle = latest_appr["cycle_year"] if latest_appr else 2026

    # 4. MBO Goals (Latest cycle + summary of prior cycles)
    mbo_latest = [dict(r) for r in conn.execute("""
        SELECT * FROM mbo_goals WHERE employee_id = ? AND cycle_year = ? ORDER BY weight_pct DESC, goal_id ASC
    """, (employee_id, latest_cycle)).fetchall()]

    # 5. Manager Qualitative Feedback (Latest + History) + Live NLP Analysis
    fb_hist = [dict(r) for r in conn.execute("""
        SELECT mf.*, m.first_name || ' ' || m.last_name AS reviewer_name
        FROM manager_feedback mf
        LEFT JOIN employees m ON mf.reviewer_id = m.employee_id
        WHERE mf.employee_id = ?
        ORDER BY mf.cycle_year ASC
    """, (employee_id,)).fetchall()]
    latest_fb = fb_hist[-1] if fb_hist else None
    fb_nlp = analyze_feedback_signals(latest_fb["feedback_text"]) if latest_fb else {"score": 60.0, "label": "Satisfied", "positive_signals": [], "negative_signals": []}

    # 6. Compensation History & Current Salary
    comp_hist = [dict(r) for r in conn.execute("""
        SELECT * FROM compensation_history WHERE employee_id = ? ORDER BY cycle_year ASC, comp_id ASC
    """, (employee_id,)).fetchall()]
    # Use pre-2026-hike base salary if viewing FY2026 cycle for live hike simulation, or latest base
    current_comp = comp_hist[-1] if comp_hist else {"base_salary_usd": 100000, "market_compa_ratio": 1.0, "hike_pct": 0.0}
    pre_hike_base = comp_hist[-2]["base_salary_usd"] if len(comp_hist) >= 2 and comp_hist[-1]["cycle_year"] == latest_cycle else current_comp["base_salary_usd"]

    # 7. Attendance & Project Allocation (Latest)
    att = conn.execute("""
        SELECT * FROM attendance_leave_annual WHERE employee_id = ? ORDER BY cycle_year DESC LIMIT 1
    """, (employee_id,)).fetchone()
    att = dict(att) if att else {"utilization_pct": 85.0, "avg_weekly_hours": 42.0, "burnout_risk_index": 0.30, "pto_days_taken": 14.0, "overtime_hours_annual": 40.0}

    alloc = conn.execute("""
        SELECT a.*, p.client_name, p.project_name, p.ai_focus_area, p.ai_complexity_tier
        FROM employee_project_allocations a
        JOIN client_projects p ON a.project_id = p.project_id
        WHERE a.employee_id = ?
        ORDER BY a.cycle_year DESC LIMIT 1
    """, (employee_id,)).fetchone()
    alloc = dict(alloc) if alloc else None

    # 8. Engagement Surveys (Mid-Year & Post-Appraisal history)
    surveys = [dict(r) for r in conn.execute("""
        SELECT * FROM engagement_surveys WHERE employee_id = ? ORDER BY cycle_year ASC, survey_date ASC
    """, (employee_id,)).fetchall()]
    mid_latest = next((s for s in reversed(surveys) if s["cycle_year"] == latest_cycle and s["survey_phase"] == "Mid-Year Pulse"), None)
    if not mid_latest:
        mid_latest = {"job_satisfaction_score": 7.0, "happiness_index": 7.0, "engagement_score": 7.0,
                      "compensation_fairness_score": 6.8, "manager_support_score": 7.2, "career_growth_score": 6.8, "work_life_balance_score": 7.2}

    # Role-average Engagement & Satisfaction reference points (for dotted benchmark lines)
    role_eng_avg = conn.execute("""
        SELECT ROUND(AVG(es.job_satisfaction_score), 2) AS avg_sat,
               ROUND(AVG(es.happiness_index), 2) AS avg_hap,
               ROUND(AVG(es.engagement_score), 2) AS avg_eng
        FROM engagement_surveys es
        JOIN employees e ON es.employee_id = e.employee_id
        WHERE e.employment_status = 'Active' AND e.job_role_id = ?
          AND es.cycle_year = ? AND es.survey_phase = 'Post-Appraisal Survey'
    """, (emp["job_role_id"], latest_cycle)).fetchone()
    role_eng_ref = dict(role_eng_avg) if role_eng_avg and role_eng_avg["avg_sat"] else {"avg_sat": 6.5, "avg_hap": 6.6, "avg_eng": 6.7}

    # 9. Team / Peer Benchmarking (ALL active peers in same role + region & same department)
    peer_mbo_rows = conn.execute("""
        SELECT pa.weighted_mbo_score, pa.overall_rating, pa.actual_hike_pct, c.base_salary_usd, e.employee_id
        FROM employees e
        JOIN locations l ON e.location_id = l.location_id
        JOIN performance_appraisals pa ON e.employee_id = pa.employee_id AND pa.cycle_year = ?
        LEFT JOIN compensation_history c ON e.employee_id = c.employee_id AND c.cycle_year = ?
            AND c.comp_id = (SELECT MAX(c2.comp_id) FROM compensation_history c2 WHERE c2.employee_id = e.employee_id AND c2.cycle_year = ?)
        WHERE e.employment_status = 'Active' AND e.job_role_id = ? AND l.region = ?
    """, (latest_cycle, latest_cycle, latest_cycle, emp["job_role_id"], emp["region"])).fetchall()

    peer_mbos = np.array([r["weighted_mbo_score"] for r in peer_mbo_rows], dtype=float) if peer_mbo_rows else np.array([80.0])
    peer_sals = np.array([r["base_salary_usd"] for r in peer_mbo_rows if r["base_salary_usd"]], dtype=float) if peer_mbo_rows else np.array([current_comp["base_salary_usd"]])
    emp_mbo = latest_appr["weighted_mbo_score"] if latest_appr else 80.0
    mbo_percentile = round(float(np.mean(peer_mbos <= emp_mbo) * 100.0), 1)
    sal_percentile = round(float(np.mean(peer_sals <= current_comp["base_salary_usd"]) * 100.0), 1)

    # Department budget pool stats
    dept_budget = conn.execute("""
        SELECT COUNT(*) AS headcount,
               ROUND(AVG(pa.actual_hike_pct), 2) AS dept_avg_hike,
               ROUND(AVG(pa.weighted_mbo_score), 1) AS dept_avg_mbo
        FROM employees e
        JOIN performance_appraisals pa ON e.employee_id = pa.employee_id AND pa.cycle_year = ?
        WHERE e.employment_status = 'Active' AND e.department_id = ?
    """, (latest_cycle, emp["department_id"])).fetchone()
    cycle_info = conn.execute("SELECT * FROM appraisal_cycles WHERE cycle_year = ?", (latest_cycle,)).fetchone()
    cycle_pool_pct = cycle_info["hike_budget_pool_pct"] if cycle_info else 9.2

    # External Market Benchmark for this role & region
    mkt = conn.execute("""
        SELECT * FROM market_benchmarks WHERE job_role_id = ? AND region = ? ORDER BY benchmark_year DESC LIMIT 1
    """, (emp["job_role_id"], emp["region"])).fetchone()
    mkt = dict(mkt) if mkt else {
        "market_p25_usd": emp["min_salary_usd"] * emp["cost_of_living_idx"],
        "market_p50_usd": emp["mid_salary_usd"] * emp["cost_of_living_idx"],
        "market_p75_usd": emp["max_salary_usd"] * emp["cost_of_living_idx"],
        "market_p90_usd": emp["max_salary_usd"] * emp["cost_of_living_idx"] * 1.12,
        "market_avg_hike_pct": 10.5 if emp["region"] == "India Delivery" else 5.2,
        "talent_scarcity_idx": 0.65, "source_survey": "Mercer AI Talent 2026"
    }

    internal_min = round(emp["min_salary_usd"] * emp["cost_of_living_idx"], 2)
    internal_mid = round(emp["mid_salary_usd"] * emp["cost_of_living_idx"], 2)
    internal_max = round(emp["max_salary_usd"] * emp["cost_of_living_idx"], 2)
    internal_compa = round(pre_hike_base / max(1.0, internal_mid), 3)
    external_compa = round(pre_hike_base / max(1.0, mkt["market_p50_usd"]), 3)

    # 10. AI Recommended Appraisal Score (Team-benchmarked + MBO + Manager Happiness + CSAT)
    mbo_norm = float(np.clip(1.0 + (emp_mbo - 45.0) / 16.5, 1.0, 5.0))
    peer_norm = float(np.clip(1.0 + (mbo_percentile / 100.0) * 4.0, 1.0, 5.0))
    mgr_norm = float(np.clip(1.0 + (fb_nlp["score"] / 100.0) * 4.0, 1.0, 5.0))
    csat_norm = float(alloc["client_csat_score"]) if (alloc and alloc["client_csat_score"]) else mbo_norm
    ai_rec_score = round(float(np.clip(0.45 * mbo_norm + 0.25 * peer_norm + 0.20 * mgr_norm + 0.10 * csat_norm, 1.0, 5.0)), 2)
    ai_rec_rating, ai_rec_label = score_to_rating_band(ai_rec_score)

    # 11. System-Wide Pay Parity & AI Recommended Hike % (avoiding overpayment!)
    region_mult = 1.15 if emp["region"] == "India Delivery" else 0.62
    rating_mult = {1: 0.0, 2: 0.35, 3: 0.95, 4: 1.38, 5: 1.75}[ai_rec_rating]
    base_merit = round(cycle_pool_pct * region_mult * rating_mult, 2)
    # Market parity & internal parity adjustments
    parity_adj = round(float(np.clip((1.0 - external_compa) * 14.0, -3.5, 5.5)), 2)
    scarcity_adj = round(mkt["talent_scarcity_idx"] * (1.8 if ai_rec_rating >= 4 else 0.6), 2) if ai_rec_rating >= 3 else 0.0
    raw_rec_hike = max(0.0, base_merit + parity_adj + scarcity_adj)
    # Guardrail against overpaying beyond Market P90 or Internal Max
    max_safe_salary = max(internal_max, mkt["market_p90_usd"])
    overpay_cap_pct = max(0.0, ((max_safe_salary / max(1.0, pre_hike_base)) - 1.0) * 100.0)
    overpayment_guardrail_applied = raw_rec_hike > overpay_cap_pct and ai_rec_rating >= 3
    ai_rec_hike_pct = round(min(raw_rec_hike, overpay_cap_pct if overpayment_guardrail_applied else 28.0), 2)
    if ai_rec_rating == 1:
        ai_rec_hike_pct = 0.0

    # Active simulation values (either HR What-If overrides OR AI recommended values!)
    sim_rating = float(override_rating) if override_rating is not None else float(ai_rec_score)
    sim_rating_band, sim_rating_label = score_to_rating_band(sim_rating)
    sim_hike = float(override_hike) if override_hike is not None else float(ai_rec_hike_pct)
    sim_promote = bool(override_promote) if override_promote is not None else bool(latest_appr["promotion_granted"] if latest_appr else False)

    emp_ctx = {
        "region": emp["region"],
        "base_salary_usd": pre_hike_base,
        "internal_mid_usd": internal_mid,
        "tenure_years": emp["tenure_years_at_anchor"],
        "self_rating": latest_appr["self_rating"] if latest_appr else 3.5,
        "expected_hike_pct": latest_appr["expected_hike_pct"] if latest_appr else mkt["market_avg_hike_pct"],
        "promotion_recommended": latest_appr["promotion_recommended"] if latest_appr else 0,
        "midyear_satisfaction": mid_latest["job_satisfaction_score"],
        "midyear_wlb": mid_latest["work_life_balance_score"],
        "midyear_mgr_support": mid_latest["manager_support_score"],
        "midyear_comp_fairness": mid_latest["compensation_fairness_score"],
        "midyear_career_growth": mid_latest["career_growth_score"],
        "burnout_risk_index": att["burnout_risk_index"],
        "manager_happiness_score": fb_nlp["score"],
    }

    # 12. Forecasted Engagement, eNPS, Job Satisfaction & Flight Risk (Employee Memory!)
    forecast = forecast_employee_response(emp_ctx, memory, sim_rating, sim_hike, sim_promote)

    # Sensitivity curve across hike 0%..20% so HR can visualize employee-level memory!
    hike_curve = []
    for h in range(0, 22, 2):
        pt = forecast_employee_response(emp_ctx, memory, sim_rating, float(h), sim_promote)
        hike_curve.append({
            "hike_pct": h,
            "satisfaction": pt["job_satisfaction"],
            "happiness": pt["happiness_index"],
            "flight_risk_pct": pt["flight_risk_pct"],
        })

    # 13. Talent Type Classification + Department 2x3 Grid counts
    talent_type = classify_talent_type(sim_rating, emp["is_critical_ai_role"], emp["job_level"], emp["high_potential_flag"])
    dept_talent_rows = conn.execute("""
        SELECT pa.overall_rating, r.is_critical_ai_role, e.job_level, e.high_potential_flag
        FROM employees e
        JOIN job_roles r ON e.job_role_id = r.job_role_id
        JOIN performance_appraisals pa ON e.employee_id = pa.employee_id AND pa.cycle_year = ?
        WHERE e.employment_status = 'Active' AND e.department_id = ?
    """, (latest_cycle, emp["department_id"])).fetchall()
    dept_grid = {}
    for dr in dept_talent_rows:
        tt = classify_talent_type(dr["overall_rating"], dr["is_critical_ai_role"], dr["job_level"], dr["high_potential_flag"])
        dept_grid[tt["code"]] = dept_grid.get(tt["code"], 0) + 1

    # 14. Training Need Analysis (Role Gaps + Peer Comparison + Next-Level Prep + LMS Programs)
    role_skills = [dict(r) for r in conn.execute("""
        SELECT rrs.skill_id, s.skill_name, s.skill_category, s.is_core_ai_skill,
               rrs.required_proficiency, rrs.is_mandatory,
               COALESCE(es.proficiency_level, 0) AS current_proficiency,
               COALESCE(es.verified_by_cert, 0) AS verified_by_cert
        FROM role_required_skills rrs
        JOIN skills_catalog s ON rrs.skill_id = s.skill_id
        LEFT JOIN employee_skills es ON es.employee_id = ? AND es.skill_id = rrs.skill_id
        WHERE rrs.job_role_id = ?
        ORDER BY (rrs.required_proficiency - COALESCE(es.proficiency_level, 0)) DESC
    """, (employee_id, emp["job_role_id"])).fetchall()]

    # Peer average proficiency among high performers (rating >= 4) in same role
    peer_skill_avgs = dict(conn.execute("""
        SELECT es.skill_id, ROUND(AVG(es.proficiency_level), 2)
        FROM employee_skills es
        JOIN employees e ON es.employee_id = e.employee_id
        JOIN performance_appraisals pa ON e.employee_id = pa.employee_id AND pa.cycle_year = ?
        WHERE e.employment_status = 'Active' AND e.job_role_id = ? AND pa.overall_rating >= 4
        GROUP BY es.skill_id
    """, (latest_cycle, emp["job_role_id"])).fetchall())

    # LMS training history
    train_hist = [dict(r) for r in conn.execute("""
        SELECT te.*, tp.program_name, tp.delivery_mode, tp.duration_hours, tp.cost_per_seat_usd, s.skill_name
        FROM training_enrollments te
        JOIN training_programs tp ON te.program_id = tp.program_id
        JOIN skills_catalog s ON tp.target_skill_id = s.skill_id
        WHERE te.employee_id = ?
        ORDER BY te.cycle_year DESC, te.enrollment_date DESC
    """, (employee_id,)).fetchall()]

    # Recommended LMS courses (combining role gaps, peer gaps, and career growth!)
    all_progs = {r["target_skill_id"]: dict(r) for r in conn.execute("SELECT * FROM training_programs").fetchall()}
    rec_courses = []
    for sk in role_skills:
        gap = sk["required_proficiency"] - sk["current_proficiency"]
        peer_avg = peer_skill_avgs.get(sk["skill_id"], sk["required_proficiency"])
        peer_gap = round(peer_avg - sk["current_proficiency"], 2)
        sk["peer_top_avg"] = peer_avg
        sk["gap"] = gap
        if gap > 0 or peer_gap >= 0.4:
            prog = all_progs.get(sk["skill_id"])
            if prog:
                priority = "Critical Role Gap" if gap >= 2 else ("Role Skill Gap" if gap == 1 else "Peer Benchmark Gap")
                rec_courses.append({
                    "program_id": prog["program_id"],
                    "program_code": prog["program_code"],
                    "program_name": prog["program_name"],
                    "skill_name": sk["skill_name"],
                    "delivery_mode": prog["delivery_mode"],
                    "duration_hours": prog["duration_hours"],
                    "cost_per_seat_usd": prog["cost_per_seat_usd"],
                    "priority": priority,
                    "current_level": sk["current_proficiency"],
                    "target_level": sk["required_proficiency"],
                    "peer_top_avg": peer_avg,
                    "expected_mbo_lift_pts": 6.2 if gap >= 1 else 3.8,
                })
    # If high performer with no role gaps, suggest Career Growth / Leadership / AI Architecture course
    if not rec_courses:
        growth_sid = 17 if "Management" in memory["career_aspiration"] else 16
        prog = all_progs.get(growth_sid)
        if prog:
            rec_courses.append({
                "program_id": prog["program_id"],
                "program_code": prog["program_code"],
                "program_name": prog["program_name"],
                "skill_name": "Next-Level Career Readiness",
                "delivery_mode": prog["delivery_mode"],
                "duration_hours": prog["duration_hours"],
                "cost_per_seat_usd": prog["cost_per_seat_usd"],
                "priority": "Career Growth Prep",
                "current_level": 3, "target_level": 4, "peer_top_avg": 4.2,
                "expected_mbo_lift_pts": 4.5,
            })

    # 15. Replacement Contingency (Internal Ready Successors vs External ATS Hire)
    # Find top 5 internal active candidates for THIS employee's role (same level or 1 level below, high rating)
    internal_cands = [dict(r) for r in conn.execute("""
        SELECT e.employee_id, e.employee_code, e.first_name || ' ' || e.last_name AS full_name,
               d.department_name, r.role_title, e.job_level, r.is_critical_ai_role,
               pa.overall_rating, pa.weighted_mbo_score, e.tenure_years_at_anchor,
               (SELECT COUNT(*) FROM role_required_skills rrs
                JOIN employee_skills es ON es.employee_id = e.employee_id AND es.skill_id = rrs.skill_id
                WHERE rrs.job_role_id = ? AND es.proficiency_level >= rrs.required_proficiency - 1
               ) AS matching_skills,
               (SELECT COUNT(*) FROM role_required_skills WHERE job_role_id = ?) AS total_req_skills
        FROM employees e
        JOIN departments d ON e.department_id = d.department_id
        JOIN job_roles r ON e.job_role_id = r.job_role_id
        JOIN performance_appraisals pa ON e.employee_id = pa.employee_id AND pa.cycle_year = ?
        WHERE e.employment_status = 'Active'
          AND e.employee_id != ?
          AND e.job_level IN (?, ?)
          AND pa.overall_rating >= 4
        ORDER BY matching_skills DESC, pa.weighted_mbo_score DESC
        LIMIT 5
    """, (emp["job_role_id"], emp["job_role_id"], latest_cycle, employee_id, emp["job_level"], max(1, emp["job_level"] - 1))).fetchall()]

    for ic in internal_cands:
        ic["skill_match_pct"] = round(100.0 * ic["matching_skills"] / max(1, ic["total_req_skills"]), 0)
        ic["readiness"] = "Ready Now (Lateral)" if ic["job_level"] == emp["job_level"] else "Ready Now (Promotion)"

    # External lateral hiring metrics from ATS history
    ats_bench = conn.execute("""
        SELECT COUNT(*) AS historical_hires,
               ROUND(AVG(time_to_fill_days), 0) AS avg_ttf_days,
               ROUND(AVG(cost_per_hire_usd), 0) AS avg_cph_usd
        FROM job_requisitions jr
        JOIN locations l ON jr.location_id = l.location_id
        WHERE jr.job_role_id = ? AND l.region = ? AND jr.status = 'Filled'
    """, (emp["job_role_id"], emp["region"])).fetchone()
    ats_bench = dict(ats_bench) if ats_bench and ats_bench["historical_hires"] else {"historical_hires": 12, "avg_ttf_days": 46, "avg_cph_usd": 4800}
    external_hire_total_cost = round((ats_bench["avg_cph_usd"] or 4800) + mkt["market_p50_usd"] * 0.22, 0)  # recruiting + ramp/productivity loss
    internal_move_cost = round(pre_hike_base * 0.06, 0)

    # 16. Career Growth & Open Internal Vacancies
    next_roles = [dict(r) for r in conn.execute("""
        SELECT r.*, d.department_name
        FROM job_roles r
        JOIN departments d ON r.department_id = d.department_id
        WHERE r.department_id = ? AND r.job_level = ?
    """, (emp["department_id"], emp["job_level"] + 1)).fetchall()]

    # Also find open 2026 requisitions for promotion (level + 1) or lateral movement (same level, different role)
    open_vacancies = [dict(r) for r in conn.execute("""
        SELECT jr.req_id, jr.req_code, jr.req_type, jr.target_salary_usd, jr.open_date,
               r.job_role_id, r.role_title, r.job_level, r.level_label, r.is_critical_ai_role,
               d.department_name, l.city, l.region
        FROM job_requisitions jr
        JOIN job_roles r ON jr.job_role_id = r.job_role_id
        JOIN departments d ON jr.department_id = d.department_id
        JOIN locations l ON jr.location_id = l.location_id
        WHERE jr.status = 'Open'
          AND l.region = ?
          AND (
              (r.department_id = ? AND r.job_level = ?)
              OR (r.job_level = ? AND r.job_role_id != ?)
          )
        ORDER BY CASE WHEN r.job_level = ? THEN 0 ELSE 1 END, r.is_critical_ai_role DESC
        LIMIT 6
    """, (emp["region"], emp["department_id"], emp["job_level"] + 1, emp["job_level"], emp["job_role_id"], emp["job_level"] + 1)).fetchall()]

    for v in open_vacancies:
        v["move_category"] = "Promotion Vacancy" if v["job_level"] > emp["job_level"] else "Lateral Mobility Vacancy"

    # Promotion readiness calculation
    recent_2_avg = round(float(np.mean([a["overall_rating"] for a in apprs[-2:]])), 2) if apprs else sim_rating
    req_met_cnt = sum(1 for s in role_skills if s["gap"] <= 0)
    skill_readiness_pct = round(100.0 * req_met_cnt / max(1, len(role_skills)), 0)
    if sim_rating >= 4.0 and skill_readiness_pct >= 75:
        promo_readiness = "Ready Now"
    elif sim_rating >= 3.3 and skill_readiness_pct >= 60:
        promo_readiness = "Ready in 6–12 Months"
    elif sim_rating <= 2.3:
        promo_readiness = "Lateral Rescue Recommended"
    else:
        promo_readiness = "Build Mastery in Current Level"

    next_role = next_roles[0] if next_roles else None
    promo_preview = forecast_employee_response(emp_ctx, memory, max(sim_rating, 4.0), min(28.0, sim_hike + (5.5 if emp["region"] == "India Delivery" else 3.5)), True)

    # 17. Internal Movement History
    moves_hist = [dict(r) for r in conn.execute("""
        SELECT im.*, r1.role_title AS from_role, r2.role_title AS to_role
        FROM internal_movements im
        JOIN job_roles r1 ON im.from_role_id = r1.job_role_id
        JOIN job_roles r2 ON im.to_role_id = r2.job_role_id
        WHERE im.employee_id = ?
        ORDER BY im.effective_date DESC
    """, (employee_id,)).fetchall()]

    conn.close()

    return {
        "employee": {
            "employee_id": emp["employee_id"],
            "employee_code": emp["employee_code"],
            "full_name": f"{emp['first_name']} {emp['last_name']}",
            "email": emp["email"],
            "department_id": emp["department_id"],
            "department_name": emp["department_name"],
            "business_unit": emp["business_unit"],
            "role_id": emp["job_role_id"],
            "role_title": emp["role_title"],
            "job_family": emp["job_family"],
            "job_level": emp["job_level"],
            "level_label": emp["level_label"],
            "is_critical_ai_role": emp["is_critical_ai_role"],
            "city": emp["city"],
            "country": emp["country"],
            "region": emp["region"],
            "currency": emp["currency"],
            "work_mode": emp["work_mode"],
            "hire_date": emp["hire_date"],
            "tenure_years": emp["tenure_years_at_anchor"],
            "manager_name": emp["manager_name"] or "Executive Committee",
            "high_potential_flag": emp["high_potential_flag"],
            "education_level": emp["education_level"],
            "source_of_hire": emp["source_of_hire"],
            "current_project": alloc,
        },
        "memory_profile": memory,
        "performance_data": {
            "cycle_year": latest_cycle,
            "weighted_mbo_score": emp_mbo,
            "peer_mbo_avg": round(float(peer_mbos.mean()), 1),
            "peer_mbo_percentile": mbo_percentile,
            "peer_count": len(peer_mbo_rows),
            "dept_avg_mbo": dept_budget["dept_avg_mbo"] if dept_budget else 80.0,
            "utilization_pct": att["utilization_pct"],
            "avg_weekly_hours": att["avg_weekly_hours"],
            "burnout_risk_index": att["burnout_risk_index"],
            "client_csat": alloc["client_csat_score"] if alloc else None,
            "draft_manager_rating": latest_appr["overall_rating"] if latest_appr else 3,
            "self_rating": latest_appr["self_rating"] if latest_appr else 3.5,
            "pip_flag": latest_appr["pip_flag"] if latest_appr else 0,
            "history": [
                {
                    "cycle_year": a["cycle_year"],
                    "mbo_score": a["weighted_mbo_score"],
                    "overall_rating": a["overall_rating"],
                    "self_rating": a["self_rating"],
                    "actual_hike_pct": a["actual_hike_pct"],
                    "expected_hike_pct": a["expected_hike_pct"],
                } for a in apprs
            ],
        },
        "recommended_appraisal": {
            "ai_score": ai_rec_score,
            "ai_rating": ai_rec_rating,
            "ai_rating_label": ai_rec_label,
            "active_sim_rating": round(sim_rating, 2),
            "active_sim_rating_band": sim_rating_band,
            "active_sim_rating_label": sim_rating_label,
            "variance_vs_draft": round(ai_rec_score - (latest_appr["overall_rating"] if latest_appr else 3), 2),
            "components": [
                {"name": "Individual MBO Attainment (45%)", "score": round(mbo_norm, 2), "detail": f"{emp_mbo:.1f}% weighted MBO"},
                {"name": "Team & Role Peer Percentile (25%)", "score": round(peer_norm, 2), "detail": f"P{mbo_percentile:.0f} of {len(peer_mbo_rows)} peers"},
                {"name": "AI Manager Happiness NLP (20%)", "score": round(mgr_norm, 2), "detail": f"{fb_nlp['score']:.1f}% ({fb_nlp['label']})"},
                {"name": "US Client CSAT Benchmark (10%)", "score": round(csat_norm, 2), "detail": f"{csat_norm:.2f} / 5.0"},
            ],
        },
        "hike_and_parity": {
            "ai_recommended_hike_pct": ai_rec_hike_pct,
            "active_sim_hike_pct": round(sim_hike, 2),
            "current_base_salary_usd": pre_hike_base,
            "projected_salary_usd": forecast["projected_salary_usd"],
            "internal_band": {"min": internal_min, "mid": internal_mid, "max": internal_max},
            "internal_compa_ratio": internal_compa,
            "projected_internal_compa": forecast["projected_compa_ratio"],
            "internal_peer_salary_percentile": sal_percentile,
            "internal_peer_median_usd": round(float(np.median(peer_sals)), 2),
            "external_market": mkt,
            "external_compa_ratio": external_compa,
            "dept_budget_pool_pct": cycle_pool_pct,
            "dept_current_avg_hike_pct": dept_budget["dept_avg_hike"] if dept_budget else cycle_pool_pct,
            "overpayment_guardrail_applied": overpayment_guardrail_applied,
            "hike_breakdown": [
                {"label": "Performance Merit Base", "pct": base_merit},
                {"label": "External/Internal Parity Adj", "pct": parity_adj},
                {"label": "AI Talent Scarcity Adj", "pct": scarcity_adj},
                {"label": "Overpayment Guardrail Cap", "pct": round(ai_rec_hike_pct - raw_rec_hike, 2) if overpayment_guardrail_applied else 0.0},
            ],
            "comp_history": [
                {
                    "cycle_year": c["cycle_year"],
                    "base_salary_usd": c["base_salary_usd"],
                    "hike_pct": c["hike_pct"],
                    "compa_ratio": c["market_compa_ratio"],
                    "reason": c["change_reason"],
                } for c in comp_hist
            ],
        },
        "goals": {
            "cycle_year": latest_cycle,
            "items": mbo_latest,
            "achieved_count": sum(1 for g in mbo_latest if g["goal_status"] in ("Met", "Exceeded")),
            "total_count": len(mbo_latest),
        },
        "manager_feedback": {
            "latest": latest_fb,
            "strengths": json.loads(latest_fb["key_strengths_tags"]) if latest_fb else [],
            "dev_areas": json.loads(latest_fb["development_areas_tags"]) if latest_fb else [],
            "ai_happiness": fb_nlp,
            "history": [
                {
                    "cycle_year": f["cycle_year"],
                    "score": f["ai_manager_happiness_score"],
                    "label": f["ai_sentiment_label"],
                    "text": f["feedback_text"],
                } for f in fb_hist
            ],
        },
        "talent_type": {
            **talent_type,
            "department_matrix_counts": dept_grid,
        },
        "engagement_forecast": {
            **forecast,
            "role_benchmark": role_eng_ref,
            "midyear_baseline": {
                "job_satisfaction": mid_latest["job_satisfaction_score"],
                "happiness_index": mid_latest["happiness_index"],
                "engagement_score": mid_latest["engagement_score"],
            },
            "hike_sensitivity_curve": hike_curve,
            "survey_history": [
                {
                    "cycle_year": s["cycle_year"],
                    "phase": s["survey_phase"],
                    "satisfaction": s["job_satisfaction_score"],
                    "happiness": s["happiness_index"],
                    "engagement": s["engagement_score"],
                } for s in surveys
            ],
        },
        "flight_risk": {
            "flight_risk_pct": forecast["flight_risk_pct"],
            "risk_tier": forecast["risk_tier"],
            "drivers": forecast["drivers"],
            "model_metadata": {
                "algorithm": "L2 Logistic Regression + Employee Memory Layer",
                "trained_employee_years": FLIGHT_MODEL.train_rows,
                "roc_auc": FLIGHT_MODEL.train_auc_approx,
            },
            "estimated_replacement_cost_usd": external_hire_total_cost,
            "retention_hike_cost_usd": round(pre_hike_base * (sim_hike / 100.0), 0),
        },
        "replacement_contingency": {
            "contingency_urgency": "Immediate" if (forecast["flight_risk_pct"] >= 30 or talent_type["code"] == "RISK_CRITICAL") else ("Proactive Watch" if forecast["flight_risk_pct"] >= 15 else "Standard Succession"),
            "recommended_path": "Internal Movement (Faster & Lower Cost)" if (internal_cands and internal_cands[0]["skill_match_pct"] >= 60) else "External Lateral Hire (ATS)",
            "internal_candidates": internal_cands,
            "external_benchmark": {
                "avg_time_to_fill_days": int(ats_bench["avg_ttf_days"] or 45),
                "avg_cost_per_hire_usd": round(float(ats_bench["avg_cph_usd"] or 4800), 0),
                "total_replacement_cost_usd": external_hire_total_cost,
                "internal_transfer_cost_usd": internal_move_cost,
                "estimated_savings_internal_usd": max(0, external_hire_total_cost - internal_move_cost),
            },
        },
        "career_growth": {
            "readiness": promo_readiness,
            "skill_readiness_pct": skill_readiness_pct,
            "recent_2yr_avg_rating": recent_2_avg,
            "aspiration": memory["career_aspiration"],
            "next_role": {
                "role_title": next_role["role_title"],
                "level_label": next_role["level_label"],
                "job_level": next_role["job_level"],
                "band_mid_usd": round(next_role["mid_salary_usd"] * emp["cost_of_living_idx"], 0),
            } if next_role else None,
            "if_promoted_preview": {
                "projected_satisfaction": promo_preview["job_satisfaction"],
                "projected_flight_risk_pct": promo_preview["flight_risk_pct"],
                "projected_salary_usd": promo_preview["projected_salary_usd"],
            },
            "open_vacancies": open_vacancies,
            "movement_history": moves_hist,
        },
        "training_need_analysis": {
            "role_skills": role_skills,
            "gap_count": sum(1 for s in role_skills if s["gap"] > 0),
            "recommended_courses": rec_courses,
            "training_history": train_hist,
        },
    }


# -----------------------------------------------------------------------------
# LIVE SYSTEM WRITE-BACK ACTIONS (Recalculated immediately on next fetch!)
# -----------------------------------------------------------------------------

def commit_appraisal_and_hike(employee_id: int, new_rating: int, new_hike_pct: float, promote_flag: bool) -> dict:
    """Writes HR's finalized appraisal & hike back to performance_appraisals & compensation_history."""
    conn = get_conn()
    cur = conn.cursor()
    appr = cur.execute("""
        SELECT * FROM performance_appraisals WHERE employee_id = ? ORDER BY cycle_year DESC LIMIT 1
    """, (employee_id,)).fetchone()
    if not appr:
        conn.close()
        raise ValueError("No appraisal record found")
    cy = appr["cycle_year"]
    new_rating = int(np.clip(round(new_rating), 1, 5))
    rating_gap = round(new_rating - appr["self_rating"], 2)
    hike_gap = round(new_hike_pct - appr["expected_hike_pct"], 2)
    pip_flag = 1 if new_rating == 1 else 0

    cur.execute("""
        UPDATE performance_appraisals
        SET overall_rating = ?, rating_label = ?, rating_gap = ?,
            actual_hike_pct = ?, hike_gap_pct = ?,
            promotion_granted = ?, pip_flag = ?
        WHERE appraisal_id = ?
    """, (new_rating, RATING_LABELS[new_rating], rating_gap, new_hike_pct, hike_gap, 1 if promote_flag else 0, pip_flag, appr["appraisal_id"]))

    # Update compensation_history for latest cycle
    comp = cur.execute("""
        SELECT * FROM compensation_history WHERE employee_id = ? ORDER BY cycle_year DESC, comp_id DESC LIMIT 2
    """, (employee_id,)).fetchall()
    if comp:
        latest_c = comp[0]
        prev_base = comp[1]["base_salary_usd"] if len(comp) > 1 else latest_c["base_salary_usd"]
        new_base = round(prev_base * (1.0 + new_hike_pct / 100.0), 2)
        emp_loc = cur.execute("""
            SELECT l.fx_to_usd, l.cost_of_living_idx, r.mid_salary_usd
            FROM employees e
            JOIN locations l ON e.location_id = l.location_id
            JOIN job_roles r ON e.job_role_id = r.job_role_id
            WHERE e.employee_id = ?
        """, (employee_id,)).fetchone()
        new_compa = round(new_base / max(1.0, emp_loc["mid_salary_usd"] * emp_loc["cost_of_living_idx"]), 3)
        cur.execute("""
            UPDATE compensation_history
            SET base_salary_usd = ?, local_base_salary = ?, hike_pct = ?, market_compa_ratio = ?,
                change_reason = ?
            WHERE comp_id = ?
        """, (new_base, round(new_base * emp_loc["fx_to_usd"], 2), new_hike_pct, new_compa,
              "Promotion" if promote_flag else "Annual Appraisal", latest_c["comp_id"]))

    conn.commit()
    conn.close()
    bump_db_version(f"Committed appraisal & {new_hike_pct}% hike for EMP#{employee_id}")
    return {"status": "committed", "cycle_year": cy, "rating": new_rating, "hike_pct": new_hike_pct, "promoted": promote_flag}


def update_manager_feedback_text(employee_id: int, new_text: str) -> dict:
    """Updates qualitative manager feedback in DB & immediately recalculates AI Manager Happiness Score."""
    nlp = analyze_feedback_signals(new_text)
    conn = get_conn()
    cur = conn.cursor()
    fb = cur.execute("""
        SELECT feedback_id, cycle_year FROM manager_feedback WHERE employee_id = ? ORDER BY cycle_year DESC LIMIT 1
    """, (employee_id,)).fetchone()
    if fb:
        cur.execute("""
            UPDATE manager_feedback
            SET feedback_text = ?, ai_manager_happiness_score = ?, ai_sentiment_label = ?, feedback_date = ?
            WHERE feedback_id = ?
        """, (new_text, nlp["score"], nlp["label"], date.today().isoformat(), fb["feedback_id"]))
    else:
        max_id = cur.execute("SELECT COALESCE(MAX(feedback_id), 0) FROM manager_feedback").fetchone()[0] + 1
        cur.execute("""
            INSERT INTO manager_feedback VALUES (?, ?, NULL, 2026, ?, ?, '[]', '[]', ?, ?)
        """, (max_id, employee_id, date.today().isoformat(), new_text, nlp["score"], nlp["label"]))
    conn.commit()
    conn.close()
    bump_db_version(f"Updated manager feedback for EMP#{employee_id} (AI Happiness {nlp['score']}%)")
    return {"status": "updated", "ai_happiness": nlp}


def enroll_employee_in_lms(employee_id: int, program_id: int) -> dict:
    """Writes a new LMS enrollment record directly into training_enrollments."""
    conn = get_conn()
    cur = conn.cursor()
    max_id = cur.execute("SELECT COALESCE(MAX(enrollment_id), 0) FROM training_enrollments").fetchone()[0] + 1
    cur.execute("""
        INSERT INTO training_enrollments
        VALUES (?, ?, ?, 2026, ?, NULL, 'PMS Recommended', 'Assigned', 55.0, NULL, NULL)
    """, (max_id, employee_id, program_id, date.today().isoformat()))
    prog = cur.execute("SELECT program_name FROM training_programs WHERE program_id = ?", (program_id,)).fetchone()
    conn.commit()
    conn.close()
    bump_db_version(f"Assigned LMS course #{program_id} to EMP#{employee_id}")
    return {"status": "enrolled", "enrollment_id": max_id, "program_name": prog["program_name"] if prog else ""}


def open_backfill_requisition(employee_id: int, req_type: str = "Backfill - Attrition") -> dict:
    """Creates a live Open ATS requisition in job_requisitions linked to this employee's role."""
    conn = get_conn()
    cur = conn.cursor()
    emp = cur.execute("""
        SELECT e.job_role_id, e.department_id, e.location_id, e.manager_id,
               r.mid_salary_usd * l.cost_of_living_idx AS target_sal
        FROM employees e
        JOIN job_roles r ON e.job_role_id = r.job_role_id
        JOIN locations l ON e.location_id = l.location_id
        WHERE e.employee_id = ?
    """, (employee_id,)).fetchone()
    max_id = cur.execute("SELECT COALESCE(MAX(req_id), 0) FROM job_requisitions").fetchone()[0] + 1
    req_code = f"REQ-2026-{max_id:05d}"
    cur.execute("""
        INSERT INTO job_requisitions
        VALUES (?, ?, ?, ?, ?, ?, NULL, 'Open', ?, ?, ?, NULL, 4800.0)
    """, (max_id, req_code, emp["job_role_id"], emp["department_id"], emp["location_id"],
          date.today().isoformat(), req_type, emp["manager_id"], round(emp["target_sal"], 2)))
    conn.commit()
    conn.close()
    bump_db_version(f"Opened ATS requisition {req_code} for EMP#{employee_id}")
    return {"status": "created", "req_id": max_id, "req_code": req_code, "req_type": req_type}


# -----------------------------------------------------------------------------
# AT-A-GLANCE HIGH-PERF / HIPO FLIGHT RISK WATCHLIST ("WHAT WILL WORK")
# -----------------------------------------------------------------------------

def get_hipo_flight_risk_watchlist(department_id: int | None = None, limit: int = 12) -> list[dict]:
    """
    Identifies High Performers / High Potentials with elevated 12-month flight risk
    and simulates personalized interventions using each employee's memory profile
    to prescribe exactly WHAT WILL WORK for that specific person!
    """
    conn = get_conn()
    sql = """
        SELECT
            e.employee_id, e.employee_code, e.first_name || ' ' || e.last_name AS full_name,
            d.department_name, r.role_title, r.is_critical_ai_role, e.job_level, r.level_label,
            l.region, l.cost_of_living_idx, r.mid_salary_usd, e.tenure_years_at_anchor,
            e.high_potential_flag,
            pa.overall_rating, pa.weighted_mbo_score, pa.self_rating, pa.expected_hike_pct,
            pa.actual_hike_pct, pa.hike_gap_pct, pa.promotion_recommended, pa.promotion_granted,
            c.base_salary_usd, c.market_compa_ratio,
            mid.job_satisfaction_score AS mid_sat, mid.work_life_balance_score AS mid_wlb,
            mid.manager_support_score AS mid_mgr, mid.compensation_fairness_score AS mid_cf,
            mid.career_growth_score AS mid_cg,
            post.job_satisfaction_score AS post_sat, post.happiness_index AS post_hap,
            att.burnout_risk_index,
            COALESCE(mf.ai_manager_happiness_score, 75.0) AS mgr_hap,
            mp.persona_archetype, mp.rating_sensitivity, mp.hike_sensitivity,
            mp.promotion_sensitivity, mp.wlb_sensitivity, mp.manager_feedback_sensitivity,
            mp.career_aspiration
        FROM employees e
        JOIN departments d ON e.department_id = d.department_id
        JOIN job_roles r ON e.job_role_id = r.job_role_id
        JOIN locations l ON e.location_id = l.location_id
        JOIN performance_appraisals pa ON e.employee_id = pa.employee_id AND pa.cycle_year = 2026
        JOIN employee_memory_profiles mp ON e.employee_id = mp.employee_id
        LEFT JOIN compensation_history c ON e.employee_id = c.employee_id AND c.cycle_year = 2026
            AND c.comp_id = (SELECT MAX(c2.comp_id) FROM compensation_history c2 WHERE c2.employee_id = e.employee_id AND c2.cycle_year = 2026)
        LEFT JOIN engagement_surveys mid ON e.employee_id = mid.employee_id AND mid.cycle_year = 2026 AND mid.survey_phase = 'Mid-Year Pulse'
        LEFT JOIN engagement_surveys post ON e.employee_id = post.employee_id AND post.cycle_year = 2026 AND post.survey_phase = 'Post-Appraisal Survey'
        LEFT JOIN attendance_leave_annual att ON e.employee_id = att.employee_id AND att.cycle_year = 2026
        LEFT JOIN manager_feedback mf ON e.employee_id = mf.employee_id AND mf.cycle_year = 2026
        WHERE e.employment_status = 'Active'
          AND (pa.overall_rating >= 4 OR e.high_potential_flag = 1)
    """
    params = []
    if department_id is not None:
        sql += " AND e.department_id = ?"
        params.append(department_id)
    # Pre-filter to the 120 most vulnerable high performers (lowest post_sat / highest hike_gap / burnout) for <40ms latency
    sql += " ORDER BY COALESCE(post.job_satisfaction_score, 7.0) ASC, pa.hike_gap_pct ASC LIMIT 120"

    rows = conn.execute(sql, params).fetchall()
    conn.close()

    results = []
    for r in rows:
        mem = {
            "persona_archetype": r["persona_archetype"],
            "rating_sensitivity": r["rating_sensitivity"],
            "hike_sensitivity": r["hike_sensitivity"],
            "promotion_sensitivity": r["promotion_sensitivity"],
            "wlb_sensitivity": r["wlb_sensitivity"],
            "manager_feedback_sensitivity": r["manager_feedback_sensitivity"],
        }
        ctx = {
            "region": r["region"],
            "base_salary_usd": r["base_salary_usd"] or 100000.0,
            "internal_mid_usd": r["mid_salary_usd"] * r["cost_of_living_idx"],
            "tenure_years": r["tenure_years_at_anchor"],
            "self_rating": r["self_rating"] or 4.0,
            "expected_hike_pct": r["expected_hike_pct"] or 10.0,
            "promotion_recommended": r["promotion_recommended"] or 0,
            "midyear_satisfaction": r["mid_sat"] or 6.5,
            "midyear_wlb": r["mid_wlb"] or 6.5,
            "midyear_mgr_support": r["mid_mgr"] or 7.0,
            "midyear_comp_fairness": r["mid_cf"] or 6.5,
            "midyear_career_growth": r["mid_cg"] or 6.5,
            "burnout_risk_index": r["burnout_risk_index"] or 0.35,
            "manager_happiness_score": r["mgr_hap"],
        }
        cur_hike = float(r["actual_hike_pct"] or 8.0)
        cur_rat = float(r["overall_rating"])
        cur_prom = bool(r["promotion_granted"])

        base_f = forecast_employee_response(ctx, mem, cur_rat, cur_hike, cur_prom)
        base_risk = base_f["flight_risk_pct"]

        # Test 3 personalized levers to see WHAT WILL WORK BEST for this individual!
        # Lever A: Retention Hike (+5% or match expected hike)
        hike_target = round(min(26.0, max(cur_hike + 5.0, ctx["expected_hike_pct"] + 1.0)), 1)
        f_hike = forecast_employee_response(ctx, mem, cur_rat, hike_target, cur_prom)

        # Lever B: Grant Promotion (+level & +3.5% hike)
        f_promo = forecast_employee_response(ctx, mem, max(cur_rat, 4.0), min(26.0, cur_hike + 3.5), True)

        # Lever C: WLB & Burnout Reset + Recognition (cut burnout to 0.28, bump rating +0.5)
        ctx_wlb = {**ctx, "burnout_risk_index": min(ctx["burnout_risk_index"], 0.25), "midyear_wlb": max(ctx["midyear_wlb"], 8.2)}
        f_wlb = forecast_employee_response(ctx_wlb, mem, min(5.0, cur_rat + 0.4), cur_hike + 1.5, cur_prom)

        options = [
            (base_risk - f_hike["flight_risk_pct"], f"Close Pay Gap (Hike {cur_hike:.1f}% → {hike_target:.1f}%)", f_hike["flight_risk_pct"], "Compensation"),
            (base_risk - f_promo["flight_risk_pct"], f"Fast-Track Promotion ({r['career_aspiration']})", f_promo["flight_risk_pct"], "Career Growth"),
            (base_risk - f_wlb["flight_risk_pct"], "Rebalance US Hours / Burnout Relief + Recognition", f_wlb["flight_risk_pct"], "WLB & Recognition"),
        ]
        options.sort(key=lambda x: -x[0])
        best_drop, best_action, new_risk, lever_cat = options[0]

        results.append({
            "employee_id": r["employee_id"],
            "employee_code": r["employee_code"],
            "full_name": r["full_name"],
            "department_name": r["department_name"],
            "role_title": r["role_title"],
            "level_label": r["level_label"],
            "is_critical_ai_role": r["is_critical_ai_role"],
            "overall_rating": r["overall_rating"],
            "weighted_mbo_score": r["weighted_mbo_score"],
            "high_potential_flag": r["high_potential_flag"],
            "persona_archetype": r["persona_archetype"],
            "current_flight_risk_pct": base_risk,
            "risk_tier": base_f["risk_tier"],
            "current_satisfaction": base_f["job_satisfaction"],
            "best_lever_category": lever_cat,
            "what_will_work": best_action,
            "projected_risk_after_pct": new_risk,
            "risk_reduction_pts": round(best_drop, 1),
        })

    results.sort(key=lambda x: -x["current_flight_risk_pct"])
    return results[:limit]


# -----------------------------------------------------------------------------
# SUB-SYSTEM OPERATIONS (LMS, Comp & Ben, Mobility/ATS, HRIS Backend Publisher)
# -----------------------------------------------------------------------------

def complete_lms_enrollment(enrollment_id: int, post_score: float = 88.0) -> dict:
    """Marks an LMS course Completed, raises the employee's skill proficiency by +1, and syncs DB."""
    conn = get_conn()
    cur = conn.cursor()
    row = cur.execute("""
        SELECT te.employee_id, tp.target_skill_id, tp.program_name
        FROM training_enrollments te
        JOIN training_programs tp ON te.program_id = tp.program_id
        WHERE te.enrollment_id = ?
    """, (enrollment_id,)).fetchone()
    if not row:
        conn.close()
        raise ValueError("Enrollment not found")
    cur.execute("""
        UPDATE training_enrollments
        SET status = 'Completed', completion_date = ?, post_assessment_score = ?, next_cycle_mbo_lift = 5.5
        WHERE enrollment_id = ?
    """, (date.today().isoformat(), post_score, enrollment_id))
    # Upgrade employee skill proficiency +1 (up to 5)
    existing = cur.execute("""
        SELECT proficiency_level FROM employee_skills WHERE employee_id = ? AND skill_id = ?
    """, (row["employee_id"], row["target_skill_id"])).fetchone()
    if existing:
        cur.execute("""
            UPDATE employee_skills SET proficiency_level = MIN(5, proficiency_level + 1), last_assessed_date = ?, verified_by_cert = 1
            WHERE employee_id = ? AND skill_id = ?
        """, (date.today().isoformat(), row["employee_id"], row["target_skill_id"]))
    else:
        cur.execute("""
            INSERT INTO employee_skills VALUES (?, ?, 3, ?, 1)
        """, (row["employee_id"], row["target_skill_id"], date.today().isoformat()))
    conn.commit()
    conn.close()
    bump_db_version(f"Completed LMS '{row['program_name']}' for EMP#{row['employee_id']} (+1 skill level)")
    return {"status": "completed", "enrollment_id": enrollment_id, "program_name": row["program_name"]}


def update_employee_skill_level(employee_id: int, skill_id: int, proficiency_level: int) -> dict:
    conn = get_conn()
    cur = conn.cursor()
    prof = int(np.clip(proficiency_level, 1, 5))
    cur.execute("""
        INSERT INTO employee_skills (employee_id, skill_id, proficiency_level, last_assessed_date, verified_by_cert)
        VALUES (?, ?, ?, ?, 0)
        ON CONFLICT(employee_id, skill_id) DO UPDATE SET proficiency_level = excluded.proficiency_level, last_assessed_date = excluded.last_assessed_date
    """, (employee_id, skill_id, prof, date.today().isoformat()))
    conn.commit()
    conn.close()
    bump_db_version(f"Updated Skill #{skill_id} to L{prof} for EMP#{employee_id}")
    return {"status": "updated", "employee_id": employee_id, "skill_id": skill_id, "proficiency_level": prof}


def execute_internal_movement(employee_id: int, target_role_id: int, movement_type: str, reason: str) -> dict:
    """Executes a live Promotion or Lateral Movement in Core HR and logs in internal_movements."""
    conn = get_conn()
    cur = conn.cursor()
    emp = cur.execute("SELECT job_role_id, department_id, job_level FROM employees WHERE employee_id = ?", (employee_id,)).fetchone()
    target = cur.execute("SELECT job_role_id, department_id, job_level, role_title FROM job_roles WHERE job_role_id = ?", (target_role_id,)).fetchone()
    appr = cur.execute("SELECT overall_rating FROM performance_appraisals WHERE employee_id = ? ORDER BY cycle_year DESC LIMIT 1", (employee_id,)).fetchone()
    max_mid = cur.execute("SELECT COALESCE(MAX(movement_id), 0) FROM internal_movements").fetchone()[0] + 1

    cur.execute("""
        INSERT INTO internal_movements
        VALUES (?, ?, ?, 2026, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
    """, (max_mid, employee_id, date.today().isoformat(), movement_type,
          emp["job_role_id"], target["job_role_id"], emp["department_id"], target["department_id"],
          emp["job_level"], target["job_level"], appr["overall_rating"] if appr else 3, reason))

    cur.execute("""
        UPDATE employees SET job_role_id = ?, department_id = ?, job_level = ? WHERE employee_id = ?
    """, (target["job_role_id"], target["department_id"], target["job_level"], employee_id))
    conn.commit()
    conn.close()
    bump_db_version(f"{movement_type}: EMP#{employee_id} moved to {target['role_title']}")
    return {"status": "moved", "movement_id": max_mid, "new_role": target["role_title"], "new_level": target["job_level"]}


def publish_hris_backend_changes(employee_id: int, updates: dict) -> dict:
    """
    Used by the dedicated HRIS Backend Publisher Server (Port 8766) & Comp&Ben Portal
    to update any backend HRIS table and immediately publish to the live dashboard!
    """
    conn = get_conn()
    cur = conn.cursor()
    changed_parts = []

    # 1. Core HR updates (high_potential_flag, work_mode, job_role_id)
    if "high_potential_flag" in updates:
        cur.execute("UPDATE employees SET high_potential_flag = ? WHERE employee_id = ?", (int(updates["high_potential_flag"]), employee_id))
        changed_parts.append("HiPo")
    if "work_mode" in updates:
        cur.execute("UPDATE employees SET work_mode = ? WHERE employee_id = ?", (str(updates["work_mode"]), employee_id))
        changed_parts.append("WorkMode")

    # 2. Base salary update (compensation_history)
    if "base_salary_usd" in updates and updates["base_salary_usd"] is not None:
        sal = float(updates["base_salary_usd"])
        emp_loc = cur.execute("""
            SELECT l.fx_to_usd, l.cost_of_living_idx, r.mid_salary_usd
            FROM employees e JOIN locations l ON e.location_id = l.location_id JOIN job_roles r ON e.job_role_id = r.job_role_id
            WHERE e.employee_id = ?
        """, (employee_id,)).fetchone()
        new_compa = round(sal / max(1.0, emp_loc["mid_salary_usd"] * emp_loc["cost_of_living_idx"]), 3)
        latest_c = cur.execute("SELECT comp_id FROM compensation_history WHERE employee_id = ? ORDER BY cycle_year DESC, comp_id DESC LIMIT 1", (employee_id,)).fetchone()
        if latest_c:
            cur.execute("UPDATE compensation_history SET base_salary_usd = ?, local_base_salary = ?, market_compa_ratio = ? WHERE comp_id = ?",
                        (round(sal, 2), round(sal * emp_loc["fx_to_usd"], 2), new_compa, latest_c["comp_id"]))
            # Also keep previous row synced if only 1 cycle or update base
            prev_c = cur.execute("SELECT comp_id FROM compensation_history WHERE employee_id = ? ORDER BY cycle_year DESC, comp_id DESC LIMIT 1 OFFSET 1", (employee_id,)).fetchone()
            if prev_c:
                cur.execute("UPDATE compensation_history SET base_salary_usd = ?, local_base_salary = ?, market_compa_ratio = ? WHERE comp_id = ?",
                            (round(sal, 2), round(sal * emp_loc["fx_to_usd"], 2), new_compa, prev_c["comp_id"]))
            changed_parts.append("Salary")

    # 3. MBO goals achievement updates -> automatically recalculates weighted_mbo_score!
    if "goals" in updates and isinstance(updates["goals"], list):
        for g in updates["goals"]:
            ach = float(np.clip(float(g["actual_achievement_pct"]), 0.0, 135.0))
            st = "Exceeded" if ach >= 102 else ("Met" if ach >= 80 else ("Partially Met" if ach >= 62 else "Missed"))
            cur.execute("UPDATE mbo_goals SET actual_achievement_pct = ?, goal_status = ? WHERE goal_id = ?", (ach, st, int(g["goal_id"])))
        # Recompute weighted MBO score for 2026
        g_rows = cur.execute("SELECT weight_pct, actual_achievement_pct FROM mbo_goals WHERE employee_id = ? AND cycle_year = 2026", (employee_id,)).fetchall()
        if g_rows:
            w_mbo = round(sum(gr["actual_achievement_pct"] * (gr["weight_pct"] / 100.0) for gr in g_rows), 2)
            cur.execute("UPDATE performance_appraisals SET weighted_mbo_score = ? WHERE employee_id = ? AND cycle_year = 2026", (w_mbo, employee_id))
            changed_parts.append(f"MBO({w_mbo}%)")

    # 4. Attendance & Burnout updates
    if any(k in updates for k in ("utilization_pct", "avg_weekly_hours", "burnout_risk_index")):
        att = cur.execute("SELECT attendance_id, utilization_pct, avg_weekly_hours, burnout_risk_index FROM attendance_leave_annual WHERE employee_id = ? ORDER BY cycle_year DESC LIMIT 1", (employee_id,)).fetchone()
        if att:
            cur.execute("""
                UPDATE attendance_leave_annual
                SET utilization_pct = ?, avg_weekly_hours = ?, burnout_risk_index = ?
                WHERE attendance_id = ?
            """, (
                float(updates.get("utilization_pct", att["utilization_pct"])),
                float(updates.get("avg_weekly_hours", att["avg_weekly_hours"])),
                float(np.clip(float(updates.get("burnout_risk_index", att["burnout_risk_index"])), 0.01, 0.99)),
                att["attendance_id"]
            ))
            changed_parts.append("Burnout/Util")

    # 5. Mid-year engagement baseline updates
    if "midyear_satisfaction" in updates or "midyear_wlb" in updates:
        ms = cur.execute("SELECT survey_id, job_satisfaction_score, work_life_balance_score FROM engagement_surveys WHERE employee_id = ? AND cycle_year = 2026 AND survey_phase = 'Mid-Year Pulse'", (employee_id,)).fetchone()
        if ms:
            cur.execute("UPDATE engagement_surveys SET job_satisfaction_score = ?, work_life_balance_score = ? WHERE survey_id = ?",
                        (float(updates.get("midyear_satisfaction", ms["job_satisfaction_score"])),
                         float(updates.get("midyear_wlb", ms["work_life_balance_score"])),
                         ms["survey_id"]))
            changed_parts.append("Engagement")

    # 6. Qualitative manager feedback update
    if "feedback_text" in updates and updates["feedback_text"] is not None:
        txt = str(updates["feedback_text"]).strip()
        nlp = analyze_feedback_signals(txt)
        fb = cur.execute("SELECT feedback_id FROM manager_feedback WHERE employee_id = ? ORDER BY cycle_year DESC LIMIT 1", (employee_id,)).fetchone()
        if fb:
            cur.execute("UPDATE manager_feedback SET feedback_text = ?, ai_manager_happiness_score = ?, ai_sentiment_label = ? WHERE feedback_id = ?",
                        (txt, nlp["score"], nlp["label"], fb["feedback_id"]))
            changed_parts.append(f"MgrFeedback({nlp['score']}%)")

    # 7. Employee Memory Profile update
    if any(k in updates for k in ("persona_archetype", "rating_sensitivity", "hike_sensitivity", "promotion_sensitivity", "wlb_sensitivity")):
        mp = cur.execute("SELECT * FROM employee_memory_profiles WHERE employee_id = ?", (employee_id,)).fetchone()
        if mp:
            cur.execute("""
                UPDATE employee_memory_profiles
                SET persona_archetype = ?, rating_sensitivity = ?, hike_sensitivity = ?, promotion_sensitivity = ?, wlb_sensitivity = ?, last_updated = ?
                WHERE employee_id = ?
            """, (
                str(updates.get("persona_archetype", mp["persona_archetype"])),
                float(updates.get("rating_sensitivity", mp["rating_sensitivity"])),
                float(updates.get("hike_sensitivity", mp["hike_sensitivity"])),
                float(updates.get("promotion_sensitivity", mp["promotion_sensitivity"])),
                float(updates.get("wlb_sensitivity", mp["wlb_sensitivity"])),
                date.today().isoformat(),
                employee_id
            ))
            changed_parts.append("MemoryProfile")

    conn.commit()
    conn.close()
    ver = bump_db_version(f"Published HRIS update for EMP#{employee_id}: {', '.join(changed_parts) or 'No-op'}")
    return {"status": "published", "db_version": ver, "changed": changed_parts}
