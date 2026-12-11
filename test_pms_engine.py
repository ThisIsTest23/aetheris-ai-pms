"""Smoke test for ai_pms_engine.py and employee-memory What-If sensitivity."""
import ai_pms_engine as eng


def main():
    print(f"Flight Risk Model: {eng.FLIGHT_MODEL.train_rows:,} employee-years | ROC-AUC = {eng.FLIGHT_MODEL.train_auc_approx}")
    conn = eng.get_conn()
    emps = conn.execute("""
        SELECT e.employee_id, e.first_name || ' ' || e.last_name AS name, mp.persona_archetype
        FROM employees e
        JOIN employee_memory_profiles mp ON e.employee_id = mp.employee_id
        WHERE e.employment_status = 'Active'
        GROUP BY mp.persona_archetype
        LIMIT 4
    """).fetchall()
    conn.close()

    for r in emps:
        eid = r["employee_id"]
        d_ai = eng.get_employee_dashboard_payload(eid)
        d_low = eng.get_employee_dashboard_payload(eid, override_hike=2.0, override_rating=2.5, override_promote=False)
        d_hi = eng.get_employee_dashboard_payload(eid, override_hike=18.0, override_rating=4.8, override_promote=True)
        print(f"\nEmployee #{eid}: {r['name']} | Memory: {r['persona_archetype']}")
        print(f"  Talent Type : {d_ai['talent_type']['label']} | Mgr Happiness: {d_ai['manager_feedback']['ai_happiness']['score']}% ({d_ai['manager_feedback']['ai_happiness']['label']})")
        print(f"  AI Rec      : Score {d_ai['recommended_appraisal']['ai_score']} | Hike {d_ai['hike_and_parity']['ai_recommended_hike_pct']}% | Sat {d_ai['engagement_forecast']['job_satisfaction']} | Flight {d_ai['flight_risk']['flight_risk_pct']}%")
        print(f"  What-If LOW : Sat {d_low['engagement_forecast']['job_satisfaction']} ({d_low['engagement_forecast']['enps_category']}) | Flight {d_low['flight_risk']['flight_risk_pct']}%")
        print(f"  What-If HIGH: Sat {d_hi['engagement_forecast']['job_satisfaction']} ({d_hi['engagement_forecast']['enps_category']}) | Flight {d_hi['flight_risk']['flight_risk_pct']}%")
        print(f"  Integrations: {len(d_ai['replacement_contingency']['internal_candidates'])} internal successors | {len(d_ai['career_growth']['open_vacancies'])} open vacancies | {len(d_ai['training_need_analysis']['recommended_courses'])} LMS courses")


if __name__ == "__main__":
    main()
