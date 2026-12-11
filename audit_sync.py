"""Audit consistency across HRIS DB tables and verify 8765 <-> 8766 sync."""
import sqlite3
import ai_pms_engine as eng

conn = sqlite3.connect("e:/HRBP_TermV/hris_pms.db")
cur = conn.cursor()

active = cur.execute("SELECT COUNT(*) FROM employees WHERE employment_status='Active'").fetchone()[0]
appr26 = cur.execute("SELECT COUNT(*) FROM performance_appraisals pa JOIN employees e ON pa.employee_id=e.employee_id WHERE e.employment_status='Active' AND pa.cycle_year=2026").fetchone()[0]
mbo26 = cur.execute("SELECT COUNT(DISTINCT g.employee_id) FROM mbo_goals g JOIN employees e ON g.employee_id=e.employee_id WHERE e.employment_status='Active' AND g.cycle_year=2026").fetchone()[0]
fb26 = cur.execute("SELECT COUNT(DISTINCT f.employee_id) FROM manager_feedback f JOIN employees e ON f.employee_id=e.employee_id WHERE e.employment_status='Active' AND f.cycle_year=2026").fetchone()[0]

mismatches = cur.execute("""
    SELECT COUNT(*) FROM (
        SELECT g.employee_id, ROUND(SUM(g.actual_achievement_pct * g.weight_pct / 100.0), 2) AS calc_mbo, pa.weighted_mbo_score
        FROM mbo_goals g
        JOIN performance_appraisals pa ON g.employee_id = pa.employee_id AND g.cycle_year = pa.cycle_year
        WHERE g.cycle_year = 2026
        GROUP BY g.employee_id
        HAVING ABS(calc_mbo - pa.weighted_mbo_score) > 0.05
    )
""").fetchone()[0]

print(f"Active: {active} | Appr26: {appr26} | MBO26 emps: {mbo26} | FB26 emps: {fb26} | MBO calc mismatches: {mismatches}")

# Check goal ordering & exact values for a sample employee (#4120 or #115)
sample_id = cur.execute("SELECT employee_id FROM employees WHERE employment_status='Active' ORDER BY employee_id DESC LIMIT 1").fetchone()[0]
p1 = eng.get_employee_dashboard_payload(sample_id)
print(f"\nSample high-ID active employee #{sample_id}: {p1['employee']['full_name']} ({p1['employee']['employee_code']})")
print("  Weighted MBO:", p1["performance_data"]["weighted_mbo_score"])
for g in p1["goals"]["items"]:
    print(f"   - Goal #{g['goal_id']} | {g['goal_category']} ({g['weight_pct']}%): {g['actual_achievement_pct']}% [{g['goal_status']}]")
conn.close()
