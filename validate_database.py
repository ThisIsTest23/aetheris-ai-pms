"""
Validation & Statistical Audit for the HRIS + AI PMS Database
Checks headcount, tenure mix, foreign keys, views, and causal ML signals.
"""

import os
import sqlite3
import numpy as np

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "hris_pms.db")


def main():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    print("=" * 72)
    print("1. WORKFORCE SUMMARY & TENURE MIX")
    print("=" * 72)
    for status, cnt in cur.execute(
        "SELECT employment_status, COUNT(*) FROM employees GROUP BY employment_status"
    ):
        print(f"  {status:10s}: {cnt:,}")

    active_total = cur.execute(
        "SELECT COUNT(*) FROM employees WHERE employment_status='Active'"
    ).fetchone()[0]

    tenure_buckets = cur.execute("""
        SELECT
            CASE
                WHEN tenure_years_at_anchor >= 10.0 THEN '10y+ (Founding/2016)'
                WHEN tenure_years_at_anchor >= 7.0  THEN '7y - 10y (2017-2019)'
                WHEN tenure_years_at_anchor >= 5.0  THEN '5y - 7y'
                WHEN tenure_years_at_anchor >= 1.0  THEN '1y - 5y (2021-2025)'
                ELSE '<1y'
            END AS bucket,
            COUNT(*) AS cnt
        FROM employees
        WHERE employment_status = 'Active'
        GROUP BY bucket
        ORDER BY MIN(tenure_years_at_anchor) DESC
    """).fetchall()

    cnt_7plus = cur.execute(
        "SELECT COUNT(*) FROM employees WHERE employment_status='Active' AND tenure_years_at_anchor >= 7.0"
    ).fetchone()[0]
    cnt_1_5 = cur.execute(
        "SELECT COUNT(*) FROM employees WHERE employment_status='Active' AND tenure_years_at_anchor >= 1.0 AND tenure_years_at_anchor < 6.0"
    ).fetchone()[0]

    print(f"\n  Active Tenure Breakdown (Total Active = {active_total:,}):")
    for b, c in tenure_buckets:
        print(f"    {b:25s}: {c:>5,} ({100.0 * c / active_total:5.1f}%)")
    print(f"  --> Combined 7y+  : {cnt_7plus:,} ({100.0 * cnt_7plus / active_total:.1f}%)")
    print(f"  --> Combined 1-5y : {cnt_1_5:,} ({100.0 * cnt_1_5 / active_total:.1f}%)")

    print("\n" + "=" * 72)
    print("2. GEOGRAPHY & DEPARTMENT DISTRIBUTION (ACTIVE)")
    print("=" * 72)
    for reg, c in cur.execute("""
        SELECT l.region, COUNT(*)
        FROM employees e JOIN locations l ON e.location_id = l.location_id
        WHERE e.employment_status='Active'
        GROUP BY l.region
    """):
        print(f"  {reg:20s}: {c:>5,} ({100.0 * c / active_total:5.1f}%)")

    print("\n" + "=" * 72)
    print("3. FY2026 MBO APPRAISAL DISTRIBUTION (ACTIVE)")
    print("=" * 72)
    for r, lbl, c, avg_mbo, avg_hike, avg_sat in cur.execute("""
        SELECT pa.overall_rating, pa.rating_label, COUNT(*),
               ROUND(AVG(pa.weighted_mbo_score), 1),
               ROUND(AVG(pa.actual_hike_pct), 2),
               ROUND(AVG(es.job_satisfaction_score), 2)
        FROM performance_appraisals pa
        JOIN employees e ON pa.employee_id = e.employee_id
        LEFT JOIN engagement_surveys es
            ON pa.employee_id = es.employee_id AND pa.cycle_year = es.cycle_year
           AND es.survey_phase = 'Post-Appraisal Survey'
        WHERE pa.cycle_year = 2026 AND e.employment_status = 'Active'
        GROUP BY pa.overall_rating, pa.rating_label
        ORDER BY pa.overall_rating
    """):
        print(f"  Rating {r} ({lbl:20s}): {c:>5,} | Avg MBO: {avg_mbo:5.1f} | Avg Hike: {avg_hike:5.2f}% | Post-Sat: {avg_sat:4.2f}")

    print("\n" + "=" * 72)
    print("4. CAUSAL ML SIGNALS AUDIT (FORECASTING HAPPINESS & EXIT RISK)")
    print("=" * 72)
    rows = cur.execute("""
        SELECT pa.hike_gap_pct, es.satisfaction_delta_from_midyear, es.job_satisfaction_score, es.happiness_index
        FROM performance_appraisals pa
        JOIN engagement_surveys es
          ON pa.employee_id = es.employee_id AND pa.cycle_year = es.cycle_year
         AND es.survey_phase = 'Post-Appraisal Survey'
        WHERE es.satisfaction_delta_from_midyear IS NOT NULL
    """).fetchall()
    arr = np.array(rows, dtype=float)
    corr_hike_delta = np.corrcoef(arr[:, 0], arr[:, 1])[0, 1]
    corr_hike_sat = np.corrcoef(arr[:, 0], arr[:, 2])[0, 1]
    corr_sat_hap = np.corrcoef(arr[:, 2], arr[:, 3])[0, 1]
    print(f"  Corr(hike_gap_pct, post-appraisal satisfaction delta): r = {corr_hike_delta:+.3f}")
    print(f"  Corr(hike_gap_pct, post-appraisal satisfaction)      : r = {corr_hike_sat:+.3f}")
    print(f"  Corr(post-appraisal satisfaction, happiness_index)   : r = {corr_sat_hap:+.3f}")

    print("\n  12-Month Exit Rate by Post-Appraisal Satisfaction Bucket (2017-2025 cycles):")
    for bkt, n, ex_n, rate in cur.execute("""
        SELECT
            CASE
                WHEN post_appraisal_satisfaction < 5.0 THEN '1. Very Low (<5.0)'
                WHEN post_appraisal_satisfaction < 6.5 THEN '2. Low (5.0-6.5)'
                WHEN post_appraisal_satisfaction < 8.0 THEN '3. Moderate (6.5-8.0)'
                ELSE '4. High (8.0+)'
            END AS sat_bucket,
            COUNT(*) AS n,
            SUM(exited_within_12m) AS exits,
            ROUND(100.0 * AVG(exited_within_12m), 2) AS exit_rate_pct
        FROM v_pms_exit_risk_panel
        WHERE cycle_year BETWEEN 2017 AND 2025
          AND post_appraisal_satisfaction IS NOT NULL
        GROUP BY sat_bucket
        ORDER BY sat_bucket
    """):
        print(f"    {bkt:24s}: n={n:>6,} | exits={ex_n:>4,} | 12m exit rate = {rate:5.2f}%")

    print("\n  LMS Training Effectiveness (Completed Trainings with Next-Cycle MBO Lift):")
    t_cnt, t_lift = cur.execute("""
        SELECT COUNT(*), ROUND(AVG(next_cycle_mbo_lift), 2)
        FROM training_enrollments
        WHERE status = 'Completed' AND next_cycle_mbo_lift IS NOT NULL
    """).fetchone()
    print(f"    Completed trainings tracked: {t_cnt:,} | Avg Next-Cycle MBO Lift: {t_lift:+.2f} pts")

    print("\n  Lateral Move - Performance Rescue Effectiveness:")
    m_cnt, pre_r, post_r = cur.execute("""
        SELECT COUNT(*), ROUND(AVG(pre_move_rating), 2), ROUND(AVG(post_move_rating), 2)
        FROM internal_movements
        WHERE movement_type = 'Lateral Move - Performance Rescue'
          AND post_move_rating IS NOT NULL
    """).fetchone()
    print(f"    Performance rescues tracked: {m_cnt:,} | Avg Rating Before: {pre_r} -> After: {post_r} ({post_r - pre_r:+.2f})")

    print("\n" + "=" * 72)
    print("5. AI-PMS VIEWS SMOKE TEST & EXIT BREAKDOWN")
    print("=" * 72)
    for v in ["v_pms_employee_360", "v_pms_exit_risk_panel", "v_skill_gap_training_match", "v_underperformer_action_panel"]:
        c = cur.execute(f"SELECT COUNT(*) FROM {v}").fetchone()[0]
        print(f"  View {v:32s}: {c:>8,} rows")

    print("\n  Exits by Type:")
    for et, c in cur.execute("SELECT exit_type, COUNT(*) FROM exit_records GROUP BY exit_type ORDER BY COUNT(*) DESC"):
        print(f"    {et:30s}: {c:>5,}")

    fk_errs = cur.execute("PRAGMA foreign_key_check;").fetchall()
    print(f"\n  Foreign Key Check: {'PASSED (0 errors)' if not fk_errs else f'FAILED ({len(fk_errs)} errors)'}")
    conn.close()


if __name__ == "__main__":
    main()
