"""
Real-Time HRIS + AI PMS HTTP API & Dashboard Server (Port 8765)
===============================================================
Serves:
  - Main Executive HR Dashboard:         http://127.0.0.1:8765/
  - Integrated LMS Portal (new tab):     http://127.0.0.1:8765/lms
  - Integrated Comp & Ben (new tab):     http://127.0.0.1:8765/compben
  - Integrated Mobility & ATS (new tab): http://127.0.0.1:8765/mobility
  - Live JSON REST API + DB-version real-time sync with Backend Publisher (Port 8766)
"""

import json
import mimetypes
import os
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from ai_pms_engine import (
    FLIGHT_MODEL,
    bump_db_version,
    commit_appraisal_and_hike,
    complete_lms_enrollment,
    enroll_employee_in_lms,
    execute_internal_movement,
    get_conn,
    get_db_version,
    get_employee_dashboard_payload,
    get_hipo_flight_risk_watchlist,
    open_backfill_requisition,
    publish_hris_backend_changes,
    update_employee_skill_level,
    update_manager_feedback_text,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8765"))


class HRISRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f"[PMS-8765] {self.address_string()} - {fmt % args}")

    def _send_json(self, data, status=200):
        body = json.dumps(data, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_static(self, rel_path: str):
        safe_path = os.path.normpath(os.path.join(STATIC_DIR, rel_path.lstrip("/")))
        if not safe_path.startswith(STATIC_DIR) or not os.path.isfile(safe_path):
            self.send_error(404, "File not found")
            return
        mime, _ = mimetypes.guess_type(safe_path)
        with open(safe_path, "rb") as f:
            content = f.read()
        self.send_response(200)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        try:
            # HTML Views & Sub-system Portals
            if path in ("/", "/index.html"):
                return self._send_static("index.html")
            if path == "/publisher":
                return self._send_static("hris_publisher.html")
            if path == "/lms":
                return self._send_static("lms.html")
            if path == "/compben":
                return self._send_static("compben.html")
            if path == "/mobility":
                return self._send_static("mobility.html")
            if path.startswith("/static/"):
                return self._send_static(path[len("/static/"):])

            if path == "/api/publisher/employees":
                search = (qs.get("search", [""])[0] or "").strip()
                pin_emp = (qs.get("emp", [""])[0] or "").strip()
                conn = get_conn()
                if search:
                    like = f"%{search}%"
                    rows = [dict(r) for r in conn.execute("""
                        SELECT e.employee_id, e.employee_code, e.first_name || ' ' || e.last_name AS full_name,
                               d.department_name, r.role_title, pa.overall_rating
                        FROM employees e
                        JOIN departments d ON e.department_id = d.department_id
                        JOIN job_roles r ON e.job_role_id = r.job_role_id
                        LEFT JOIN performance_appraisals pa ON e.employee_id = pa.employee_id AND pa.cycle_year = 2026
                        WHERE e.employment_status = 'Active'
                          AND (e.first_name || ' ' || e.last_name LIKE ? OR e.employee_code LIKE ? OR r.role_title LIKE ?)
                        ORDER BY e.employee_id ASC LIMIT 120
                    """, (like, like, like)).fetchall()]
                else:
                    rows = [dict(r) for r in conn.execute("""
                        SELECT e.employee_id, e.employee_code, e.first_name || ' ' || e.last_name AS full_name,
                               d.department_name, r.role_title, pa.overall_rating
                        FROM employees e
                        JOIN departments d ON e.department_id = d.department_id
                        JOIN job_roles r ON e.job_role_id = r.job_role_id
                        LEFT JOIN performance_appraisals pa ON e.employee_id = pa.employee_id AND pa.cycle_year = 2026
                        WHERE e.employment_status = 'Active'
                        ORDER BY e.employee_id ASC LIMIT 120
                    """).fetchall()]
                if pin_emp.isdigit() and not any(r["employee_id"] == int(pin_emp) for r in rows):
                    pinned = conn.execute("""
                        SELECT e.employee_id, e.employee_code, e.first_name || ' ' || e.last_name AS full_name,
                               d.department_name, r.role_title, pa.overall_rating
                        FROM employees e
                        JOIN departments d ON e.department_id = d.department_id
                        JOIN job_roles r ON e.job_role_id = r.job_role_id
                        LEFT JOIN performance_appraisals pa ON e.employee_id = pa.employee_id AND pa.cycle_year = 2026
                        WHERE e.employee_id = ?
                    """, (int(pin_emp),)).fetchone()
                    if pinned:
                        rows.insert(0, dict(pinned))
                conn.close()
                return self._send_json({"employees": rows, "sync": get_db_version()})

            if path == "/api/health":
                return self._send_json({
                    "status": "ok",
                    "flight_model_rows": FLIGHT_MODEL.train_rows,
                    "flight_model_auc": FLIGHT_MODEL.train_auc_approx,
                    "db_sync": get_db_version(),
                })

            if path == "/api/db-version":
                return self._send_json(get_db_version())

            if path == "/api/departments":
                conn = get_conn()
                rows = [dict(r) for r in conn.execute("""
                    SELECT d.department_id, d.department_code, d.department_name, d.business_unit,
                           COUNT(e.employee_id) AS active_count,
                           ROUND(AVG(pa.weighted_mbo_score), 1) AS avg_mbo
                    FROM departments d
                    LEFT JOIN employees e ON d.department_id = e.department_id AND e.employment_status = 'Active'
                    LEFT JOIN performance_appraisals pa ON e.employee_id = pa.employee_id AND pa.cycle_year = 2026
                    GROUP BY d.department_id
                    ORDER BY active_count DESC
                """).fetchall()]
                conn.close()
                return self._send_json({"departments": rows})

            if path == "/api/employees":
                dept_id = qs.get("department_id", [None])[0]
                search = (qs.get("search", [""])[0] or "").strip()
                talent_filter = (qs.get("filter", ["all"])[0] or "all").strip()
                limit = min(300, int(qs.get("limit", ["120"])[0]))

                where = ["e.employment_status = 'Active'"]
                params = []
                if dept_id and dept_id != "all":
                    where.append("e.department_id = ?")
                    params.append(int(dept_id))
                if search:
                    where.append("(e.first_name || ' ' || e.last_name LIKE ? OR e.employee_code LIKE ? OR r.role_title LIKE ?)")
                    like = f"%{search}%"
                    params.extend([like, like, like])
                if talent_filter == "stars":
                    where.append("pa.overall_rating >= 4")
                elif talent_filter == "underperformers":
                    where.append("pa.overall_rating <= 2")
                elif talent_filter == "tenured":
                    where.append("e.tenure_years_at_anchor >= 7.0")
                elif talent_filter == "newer":
                    where.append("e.tenure_years_at_anchor < 6.0")

                where_sql = " AND ".join(where)
                # FIX: 'all' uses natural employee_id ordering so ALL rating tiers (1-5) appear instead of only stars!
                if talent_filter == "stars":
                    order_sql = "pa.overall_rating DESC, pa.weighted_mbo_score DESC"
                elif talent_filter == "underperformers":
                    order_sql = "pa.overall_rating ASC, pa.weighted_mbo_score ASC"
                else:
                    order_sql = "e.employee_id ASC"

                conn = get_conn()
                total_matching = conn.execute(f"""
                    SELECT COUNT(*)
                    FROM employees e
                    JOIN job_roles r ON e.job_role_id = r.job_role_id
                    LEFT JOIN performance_appraisals pa ON e.employee_id = pa.employee_id AND pa.cycle_year = 2026
                    WHERE {where_sql}
                """, params).fetchone()[0]

                rows = [dict(r) for r in conn.execute(f"""
                    SELECT e.employee_id, e.employee_code,
                           e.first_name || ' ' || e.last_name AS full_name,
                           d.department_name, r.role_title, e.job_level, r.level_label,
                           l.city, l.region, e.tenure_years_at_anchor AS tenure_years,
                           r.is_critical_ai_role, e.high_potential_flag,
                           pa.overall_rating, pa.weighted_mbo_score, pa.pip_flag,
                           mp.persona_archetype
                    FROM employees e
                    JOIN departments d ON e.department_id = d.department_id
                    JOIN job_roles r ON e.job_role_id = r.job_role_id
                    JOIN locations l ON e.location_id = l.location_id
                    LEFT JOIN performance_appraisals pa ON e.employee_id = pa.employee_id AND pa.cycle_year = 2026
                    LEFT JOIN employee_memory_profiles mp ON e.employee_id = mp.employee_id
                    WHERE {where_sql}
                    ORDER BY {order_sql}
                    LIMIT ?
                """, params + [limit]).fetchall()]
                conn.close()
                return self._send_json({"employees": rows, "total_matching": total_matching})

            if path == "/api/flight-risk-watchlist":
                dept_id = qs.get("department_id", [None])[0]
                dept_int = int(dept_id) if (dept_id and dept_id != "all") else None
                limit = min(30, int(qs.get("limit", ["10"])[0]))
                items = get_hipo_flight_risk_watchlist(dept_int, limit)
                return self._send_json({"watchlist": items})

            if path.startswith("/api/employee/") and path.endswith("/dashboard"):
                parts = path.strip("/").split("/")
                emp_id = int(parts[2])
                ov_hike = float(qs["hike"][0]) if "hike" in qs and qs["hike"][0] != "" else None
                ov_rat = float(qs["rating"][0]) if "rating" in qs and qs["rating"][0] != "" else None
                ov_prom = (qs["promote"][0].lower() == "true") if "promote" in qs and qs["promote"][0] != "" else None
                payload = get_employee_dashboard_payload(emp_id, ov_hike, ov_rat, ov_prom)
                return self._send_json(payload)

            # Sub-system GET endpoints
            if path == "/api/lms/catalog":
                conn = get_conn()
                progs = [dict(r) for r in conn.execute("""
                    SELECT tp.*, s.skill_name, s.skill_category,
                           (SELECT COUNT(*) FROM training_enrollments te WHERE te.program_id = tp.program_id AND te.status='Completed') AS total_completions,
                           (SELECT ROUND(AVG(te.next_cycle_mbo_lift), 2) FROM training_enrollments te WHERE te.program_id = tp.program_id AND te.next_cycle_mbo_lift IS NOT NULL) AS avg_mbo_lift
                    FROM training_programs tp
                    JOIN skills_catalog s ON tp.target_skill_id = s.skill_id
                    ORDER BY tp.program_id
                """).fetchall()]
                conn.close()
                return self._send_json({"programs": progs})

            if path.startswith("/api/compben/employee/"):
                emp_id = int(path.strip("/").split("/")[-1])
                payload = get_employee_dashboard_payload(emp_id)
                conn = get_conn()
                payroll = [dict(r) for r in conn.execute("""
                    SELECT * FROM payroll_ledger WHERE employee_id = ? ORDER BY pay_year DESC, COALESCE(pay_month, 13) DESC LIMIT 18
                """, (emp_id,)).fetchall()]
                peers = [dict(r) for r in conn.execute("""
                    SELECT e.employee_code, e.first_name || ' ' || e.last_name AS full_name,
                           l.city, c.base_salary_usd, c.market_compa_ratio, pa.overall_rating, pa.actual_hike_pct
                    FROM employees e
                    JOIN locations l ON e.location_id = l.location_id
                    JOIN performance_appraisals pa ON e.employee_id = pa.employee_id AND pa.cycle_year = 2026
                    JOIN compensation_history c ON e.employee_id = c.employee_id AND c.cycle_year = 2026
                        AND c.comp_id = (SELECT MAX(c2.comp_id) FROM compensation_history c2 WHERE c2.employee_id = e.employee_id AND c2.cycle_year = 2026)
                    WHERE e.employment_status = 'Active' AND e.job_role_id = ? AND l.region = ?
                    ORDER BY c.base_salary_usd DESC LIMIT 25
                """, (payload["employee"]["role_id"], payload["employee"]["region"])).fetchall()]
                conn.close()
                return self._send_json({"dashboard": payload, "payroll_ledger": payroll, "role_peers": peers})

            if path == "/api/mobility/roles":
                conn = get_conn()
                roles = [dict(r) for r in conn.execute("""
                    SELECT r.job_role_id, r.role_code, r.role_title, r.level_label, r.job_level, r.is_critical_ai_role,
                           d.department_name
                    FROM job_roles r JOIN departments d ON r.department_id = d.department_id
                    ORDER BY d.department_name, r.job_level
                """).fetchall()]
                open_reqs = [dict(r) for r in conn.execute("""
                    SELECT jr.req_id, jr.req_code, jr.req_type, jr.open_date, jr.target_salary_usd,
                           r.role_title, r.level_label, r.job_level, d.department_name, l.city, l.region
                    FROM job_requisitions jr
                    JOIN job_roles r ON jr.job_role_id = r.job_role_id
                    JOIN departments d ON jr.department_id = d.department_id
                    JOIN locations l ON jr.location_id = l.location_id
                    WHERE jr.status = 'Open'
                    ORDER BY jr.req_id DESC LIMIT 80
                """).fetchall()]
                conn.close()
                return self._send_json({"roles": roles, "open_requisitions": open_reqs})

            self.send_error(404, "Endpoint not found")
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": str(e)}, status=500)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
            if path == "/api/model/retrain":
                FLIGHT_MODEL.fit_from_db()
                return self._send_json({"status": "retrained", "trained_rows": FLIGHT_MODEL.train_rows, "roc_auc": FLIGHT_MODEL.train_auc_approx})

            if path == "/api/lms/complete":
                return self._send_json(complete_lms_enrollment(int(body["enrollment_id"]), float(body.get("post_score", 88.0))))

            if path == "/api/lms/update-skill":
                return self._send_json(update_employee_skill_level(int(body["employee_id"]), int(body["skill_id"]), int(body["proficiency_level"])))

            if path == "/api/compben/update-benchmark":
                conn = get_conn()
                conn.execute("""
                    UPDATE market_benchmarks
                    SET market_p25_usd = ?, market_p50_usd = ?, market_p75_usd = ?, market_p90_usd = ?, market_avg_hike_pct = ?
                    WHERE job_role_id = ? AND region = ?
                """, (float(body["market_p25_usd"]), float(body["market_p50_usd"]), float(body["market_p75_usd"]),
                      float(body["market_p90_usd"]), float(body["market_avg_hike_pct"]),
                      int(body["job_role_id"]), str(body["region"])))
                conn.commit()
                conn.close()
                bump_db_version(f"Updated external market benchmark for role #{body['job_role_id']} ({body['region']})")
                return self._send_json({"status": "updated"})

            if path == "/api/mobility/execute-move":
                return self._send_json(execute_internal_movement(
                    int(body["employee_id"]), int(body["target_role_id"]),
                    str(body.get("movement_type", "Lateral Move - Skill Fit")),
                    str(body.get("reason", "Executed via Mobility Portal"))
                ))

            parts = path.strip("/").split("/")
            if len(parts) == 4 and parts[0] == "api" and parts[1] == "employee":
                emp_id = int(parts[2])
                action = parts[3]

                if action == "commit-appraisal":
                    return self._send_json(commit_appraisal_and_hike(
                        emp_id, int(round(float(body["rating"]))), float(body["hike_pct"]), bool(body.get("promote", False))
                    ))
                if action == "feedback":
                    return self._send_json(update_manager_feedback_text(emp_id, str(body["feedback_text"])))
                if action == "enroll-lms":
                    return self._send_json(enroll_employee_in_lms(emp_id, int(body["program_id"])))
                if action == "open-backfill":
                    return self._send_json(open_backfill_requisition(emp_id, str(body.get("req_type", "Backfill - Attrition"))))
                if action == "publish-backend":
                    return self._send_json(publish_hris_backend_changes(emp_id, body))

            self.send_error(404, "POST endpoint not found")
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": str(e)}, status=500)


def run_server():
    server = ThreadingHTTPServer((HOST, PORT), HRISRequestHandler)
    print(f"============================================================")
    print(f"  Aetheris AI PMS — Main Dashboard & Integrated Portals")
    print(f"  Dashboard : http://{HOST}:{PORT}/")
    print(f"  LMS Tab   : http://{HOST}:{PORT}/lms")
    print(f"  Comp&Ben  : http://{HOST}:{PORT}/compben")
    print(f"  Mobility  : http://{HOST}:{PORT}/mobility")
    print(f"============================================================")
    server.serve_forever()


if __name__ == "__main__":
    run_server()
