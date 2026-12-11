"""
Separate HRIS Source-System Backend Editor & Real-Time Publisher (Port 8766)
===========================================================================
Simulates Workday / SAP HRIS backend source systems.
Any edits published here commit directly to hris_pms.db and bump the live
sync version so the AI PMS Dashboard (Port 8765) recalculates in real time!
"""

import json
import mimetypes
import os
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from ai_pms_engine import (
    get_conn,
    get_db_version,
    get_employee_dashboard_payload,
    publish_hris_backend_changes,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
HOST = "127.0.0.1"
PORT = 8766


class HRISPublisherHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f"[HRIS-PUB-8766] {self.address_string()} - {fmt % args}")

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
            self.send_error(404, "Not found")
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

    def _read_json(self):
        n = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if path in ("/", "/index.html"):
                return self._send_static("hris_publisher.html")
            if path.startswith("/static/"):
                return self._send_static(path[len("/static/"):])

            if path == "/api/employees":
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
                # Always include the pinned ?emp=<id> employee at the top if not already in the list!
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

            if path.startswith("/api/employee/"):
                emp_id = int(path.strip("/").split("/")[-1])
                return self._send_json(get_employee_dashboard_payload(emp_id))

            self.send_error(404, "Endpoint not found")
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": str(e)}, status=500)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json()
            if path.startswith("/api/publish/"):
                emp_id = int(path.strip("/").split("/")[-1])
                res = publish_hris_backend_changes(emp_id, body)
                return self._send_json(res)
            self.send_error(404, "POST endpoint not found")
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": str(e)}, status=500)


def run_publisher():
    server = ThreadingHTTPServer((HOST, PORT), HRISPublisherHandler)
    print(f"============================================================")
    print(f"  HRIS Source-System Backend Publisher (Workday/SAP Sim)")
    print(f"  URL: http://{HOST}:{PORT}/")
    print(f"  Publishes live updates directly to hris_pms.db -> Port 8765")
    print(f"============================================================")
    server.serve_forever()


if __name__ == "__main__":
    run_publisher()
