"""
Extends hris_pms.db with:
  1. manager_feedback          - Qualitative manager review text for all 49,877 appraisals
  2. employee_memory_profiles  - Per-employee behavioral memory & learned sensitivities
  3. market_benchmarks         - External market P25/P50/P75/P90 salary & hike benchmarks
  4. Open 2026 internal requisitions across departments/levels for Career Growth & Replacement
Also exports the new tables to csv_exports/.
"""

import csv
import json
import os
import sqlite3
import time
import numpy as np

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "hris_pms.db")
CSV_DIR = os.path.join(BASE_DIR, "csv_exports")
SEED = 108

# -----------------------------------------------------------------------------
# NLP LEXICON SCORER (shared logic with ai_pms_engine.py for Manager Happiness)
# -----------------------------------------------------------------------------
POSITIVE_WEIGHTS = {
    "exceptional": 14, "outstanding": 14, "exemplary": 13, "transformative": 13,
    "exceeded": 10, "exceeds": 10, "consistently": 7, "reliable": 7, "strong": 8,
    "delighted": 12, "praised": 11, "commended": 10, "accelerator": 8, "leadership": 8,
    "mentored": 8, "proactive": 8, "ownership": 8, "innovative": 9, "trusted": 9,
    "high-impact": 11, "scalable": 6, "production": 4, "impressive": 10, "solid": 6,
    "steady": 5, "dependable": 7, "collaborative": 7, "ready for promotion": 12,
    "top performer": 13, "role model": 12, "zero defects": 9, "autonomous": 7,
    "fast-track": 10, "champion": 9, "elevated": 8, "thriving": 10, "great": 8,
    "excellent": 12, "stellar": 13, "commendable": 9, "ahead of schedule": 9,
}

NEGATIVE_WEIGHTS = {
    "missed": -11, "underperformed": -14, "unsatisfactory": -15, "concern": -9,
    "concerns": -9, "struggled": -10, "inconsistent": -9, "delayed": -8, "escalation": -12,
    "escalations": -13, "pip": -16, "improvement plan": -15, "gaps": -7, "gap": -6,
    "rework": -9, "missed deadlines": -13, "below expectations": -14, "needs coaching": -7,
    "needs improvement": -10, "supervision": -8, "friction": -9, "misaligned": -10,
    "role fit": -7, "burnout": -6, "disengaged": -11, "unresponsive": -12, "failed": -14,
    "critical risk": -13, "defects": -8, "slippage": -9, "lacking": -8, "weak": -10,
    "poor": -13, "behind schedule": -9, "intervention": -10, "reassignment": -8,
}


def score_manager_feedback_text(text: str) -> tuple[float, str]:
    """Deterministic NLP sentiment/lexicon scorer returning (0-100 happiness, label)."""
    low = text.lower()
    score = 58.0
    for phrase, w in POSITIVE_WEIGHTS.items():
        if phrase in low:
            score += w
    for phrase, w in NEGATIVE_WEIGHTS.items():
        if phrase in low:
            score += w
    # Exclamation / positive closure nuance
    score = round(float(np.clip(score, 5.0, 100.0)), 1)
    if score >= 88:
        label = "Delighted"
    elif score >= 74:
        label = "Very Positive"
    elif score >= 58:
        label = "Satisfied"
    elif score >= 42:
        label = "Mixed / Cautious"
    elif score >= 26:
        label = "Concerned"
    else:
        label = "Critical"
    return score, label


# -----------------------------------------------------------------------------
# QUALITATIVE MANAGER FEEDBACK TEMPLATES BY RATING BAND
# -----------------------------------------------------------------------------
FEEDBACK_TEMPLATES = {
    5: [
        "{name} had an outstanding and transformative {year} cycle as {role}. Consistently exceeded all MBO targets ({mbo:.1f}%), shipped reusable GenAI accelerators ahead of schedule, and was directly praised by US client executives for zero defects and exceptional ownership. A true role model and top performer who mentored peers across {dept} and is ready for promotion.",
        "Exemplary performance from {name} throughout {year}. Delivered high-impact production AI outcomes ({mbo:.1f}% MBO attainment) and elevated team engineering standards in {dept}. US stakeholders are delighted with their proactive leadership, innovative architecture decisions, and stellar execution. Strongly recommend fast-track progression.",
        "{name} is a trusted technical champion in {dept}. Achieved an impressive {mbo:.1f}% MBO score while driving autonomous client delivery and mentoring junior engineers. Their reliability, deep AI craft, and commendable executive presence make them an exceptional asset ready for promotion to the next level.",
    ],
    4: [
        "{name} delivered a strong and commendable {year} cycle in {role}, achieving {mbo:.1f}% MBO attainment. Consistently reliable on US client deliverables, proactive in solving complex AI pipeline issues, and collaborative across {dept}. With continued focus on executive stakeholder influence, {name} is on a great trajectory for broader leadership.",
        "Very solid and impressive year from {name}. Exceeded key delivery and innovation targets ({mbo:.1f}% MBO) and earned strong client feedback on production quality. Demonstrates dependable ownership and mentored teammates effectively. Minor growth opportunity in cross-account architecture visibility, but overall an excellent contributor.",
        "{name} showed consistent strength and proactive ownership throughout {year} ({mbo:.1f}% MBO). Delivered scalable outcomes for our US client team ahead of schedule and maintained collaborative energy within {dept}. Thriving in their current role and building readiness for next-level responsibilities.",
    ],
    3: [
        "{name} had a steady and dependable {year} cycle as {role}, meeting core MBO expectations at {mbo:.1f}%. Reliable on sprint execution and collaborative with peers in {dept}. To move to the next tier, {name} should close minor skill gaps in modern GenAI tooling and take more proactive ownership during US client reviews.",
        "Solid, consistent contribution from {name} in {year} ({mbo:.1f}% MBO). Met assigned targets with dependable quality and steady work ethic. Needs coaching on architectural depth and stakeholder communication to handle higher-complexity AI acceleration workstreams independently.",
        "{name} met expectations across core {dept} deliverables ({mbo:.1f}% MBO) and maintained solid team relationships. While execution is reliable, there are targeted skill gaps that structured LMS upskilling can address so {name} can take on more autonomous, high-impact client deliverables next cycle.",
    ],
    2: [
        "{name} had an inconsistent {year} cycle in {role}, finishing below expectations at {mbo:.1f}% MBO. Struggled with delivery velocity and required frequent supervision on complex AI tasks, leading to occasional rework and schedule slippage. Needs improvement in core technical skills; we should evaluate targeted LMS training or a better-aligned lateral role fit.",
        "Mixed results with notable concerns for {name} in {year} ({mbo:.1f}% MBO). Several milestone deadlines were delayed due to skill gaps and role fit friction within {dept}. While {name} remains willing to learn, structured coaching and either focused upskilling or reassignment to a better-matched function is needed.",
        "{name} needs improvement following a challenging {year} ({mbo:.1f}% MBO). Execution was inconsistent on US client sprints with minor escalations around defects and responsiveness. Recommend immediate skill-gap intervention and reviewing whether a lateral move would unlock stronger performance.",
    ],
    1: [
        "{name} significantly underperformed in {year} as {role} ({mbo:.1f}% MBO), with unsatisfactory delivery across primary MBO goals. Repeated missed deadlines, client escalations, and critical skill gaps required heavy manager intervention and rework. Placed on a formal Performance Improvement Plan (PIP); if performance does not rapidly recover, backfill planning is necessary.",
        "Critical risk and unsatisfactory performance from {name} during {year} ({mbo:.1f}% MBO). Failed to meet core quality and billability standards in {dept}, appearing disengaged and misaligned with role expectations. Immediate PIP intervention is active; HR should prepare contingency reassignment or replacement options.",
        "Serious concerns regarding {name}'s {year} execution ({mbo:.1f}% MBO). Consistent slippage, poor technical output, and multiple client escalations have created team friction. Despite prior coaching, delivery remains well below expectations and formal PIP / role exit contingency is underway.",
    ],
}

STRENGTHS_BY_RATING = {
    5: [["GenAI Architecture", "US Client Executive Presence", "Team Mentorship", "Zero-Defect Delivery"],
        ["Technical Leadership", "AI Accelerator Innovation", "High Ownership", "Cross-Team Influence"]],
    4: [["Reliable Delivery", "Strong AI Engineering", "Client Collaboration", "Proactive Problem Solving"],
        ["Production Quality", "Peer Mentoring", "Fast Execution", "Domain Depth"]],
    3: [["Steady Execution", "Team Collaboration", "Process Adherence"],
        ["Dependable Delivery", "Domain Familiarity", "Positive Attitude"]],
    2: [["Willingness to Learn", "Team Rapport"], ["Domain Context", "Effort on Routine Tasks"]],
    1: [["Legacy System Familiarity"], ["Attendance Punctuality"]],
}

DEV_AREAS_BY_RATING = {
    5: [["Enterprise Multi-Account Strategy"], ["Org-Wide AI Thought Leadership"]],
    4: [["Executive Storytelling", "Cross-BU Architecture"], ["Delegation & Scaling Impact"]],
    3: [["GenAI / Agentic Tooling Depth", "Proactive Client Ownership"], ["System Design & MLOps Scale"]],
    2: [["Core Role Skill Gaps", "Delivery Velocity & Estimation", "Role Fit Alignment"],
        ["Technical Autonomy", "Defect Reduction", "US Client Communication"]],
    1: [["Formal PIP Milestones", "Core Competency Remediation", "Accountability & Responsiveness"],
        ["Immediate Quality Recovery", "Role Alignment / Transition"]],
}

ARCHETYPES = [
    # (name, rating_sens, hike_sens, promo_sens, wlb_sens, mgr_sens, aspiration_choices, desc)
    ("Achievement-Driven High Performer", 1.75, 1.15, 1.55, 0.70, 1.40,
     ["Staff/Principal IC Track", "People Management Track", "AI Architecture & Advisory"],
     "Strongly motivated by top performance recognition, challenging AI problems, and visible career velocity. A lower-than-expected appraisal rating causes sharp satisfaction drops even when pay is fair."),
    ("Compensation-Sensitive Market Mover", 0.85, 1.85, 1.05, 0.75, 0.80,
     ["US Client Onsite Rotation", "Staff/Principal IC Track", "AI Architecture & Advisory"],
     "Closely benchmarks total compensation against external US/India AI market rates. Highly sensitive to hike gaps and compa-ratio lag; strong flight risk if underpaid vs market P50."),
    ("Stability & WLB Focused", 0.40, 0.75, 0.45, 1.80, 1.15,
     ["Role Stability & Mastery", "Cross-Functional Lateral Pivot"],
     "Values predictable work-life balance, psychological safety, and supportive management over aggressive ratings or titles. Tolerates moderate ratings as long as job security and hours remain healthy."),
    ("Promotion & Career Climber", 1.35, 1.25, 1.90, 0.80, 1.25,
     ["People Management Track", "US Client Onsite Rotation", "AI Architecture & Advisory"],
     "Focused on rapid level progression and title advancement. Being recommended but passed over for promotion creates an acute engagement drop and high 12-month attrition risk."),
    ("Craft & AI Innovation Seeker", 1.25, 0.90, 0.95, 1.05, 1.20,
     ["Staff/Principal IC Track", "AI Architecture & Advisory", "Cross-Functional Lateral Pivot"],
     "Driven by cutting-edge LLM/Agentic work, continuous LMS learning, and technical autonomy. Responds strongly to upskilling opportunities and innovative client assignments."),
    ("Risk-Averse Steady Contributor", 0.55, 0.95, 0.50, 1.35, 1.10,
     ["Role Stability & Mastery"],
     "Loyal, tenured contributor who prioritizes fair incremental hikes and clear expectations. Low baseline flight risk unless hit by consecutive negative appraisal shocks or severe burnout."),
]


def main():
    t0 = time.time()
    rng = np.random.default_rng(SEED)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    print("1. Creating new tables (manager_feedback, employee_memory_profiles, market_benchmarks)...")
    cur.executescript("""
        CREATE TABLE IF NOT EXISTS manager_feedback (
            feedback_id                 INTEGER PRIMARY KEY,
            employee_id                 INTEGER NOT NULL REFERENCES employees(employee_id),
            reviewer_id                 INTEGER REFERENCES employees(employee_id),
            cycle_year                  INTEGER NOT NULL REFERENCES appraisal_cycles(cycle_year),
            feedback_date               TEXT NOT NULL,
            feedback_text               TEXT NOT NULL,
            key_strengths_tags          TEXT NOT NULL,
            development_areas_tags      TEXT NOT NULL,
            ai_manager_happiness_score  REAL NOT NULL CHECK (ai_manager_happiness_score BETWEEN 0.0 AND 100.0),
            ai_sentiment_label          TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS employee_memory_profiles (
            employee_id                     INTEGER PRIMARY KEY REFERENCES employees(employee_id),
            persona_archetype               TEXT NOT NULL,
            rating_sensitivity              REAL NOT NULL,
            hike_sensitivity                REAL NOT NULL,
            promotion_sensitivity           REAL NOT NULL,
            wlb_sensitivity                 REAL NOT NULL,
            manager_feedback_sensitivity    REAL NOT NULL,
            career_aspiration               TEXT NOT NULL,
            historical_hike_expectation_bias REAL NOT NULL,
            historical_self_rating_bias     REAL NOT NULL,
            memory_notes                    TEXT NOT NULL,
            last_updated                    TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS market_benchmarks (
            benchmark_id        INTEGER PRIMARY KEY,
            job_role_id         INTEGER NOT NULL REFERENCES job_roles(job_role_id),
            region              TEXT NOT NULL CHECK (region IN ('India Delivery', 'US Client Hub')),
            benchmark_year      INTEGER NOT NULL,
            market_p25_usd      REAL NOT NULL,
            market_p50_usd      REAL NOT NULL,
            market_p75_usd      REAL NOT NULL,
            market_p90_usd      REAL NOT NULL,
            market_avg_hike_pct REAL NOT NULL,
            talent_scarcity_idx REAL NOT NULL CHECK (talent_scarcity_idx BETWEEN 0.0 AND 1.0),
            source_survey       TEXT NOT NULL,
            UNIQUE(job_role_id, region, benchmark_year)
        );

        CREATE INDEX IF NOT EXISTS idx_mgr_fb_emp_yr ON manager_feedback(employee_id, cycle_year);
        CREATE INDEX IF NOT EXISTS idx_mkt_bench_role ON market_benchmarks(job_role_id, region);
    """)

    # Clear in case of re-run
    cur.execute("DELETE FROM manager_feedback;")
    cur.execute("DELETE FROM employee_memory_profiles;")
    cur.execute("DELETE FROM market_benchmarks;")

    # -------------------------------------------------------------------------
    # 2. Populate market_benchmarks (40 roles x 2 regions = 80 rows)
    # -------------------------------------------------------------------------
    print("2. Generating external market benchmarks (Radford / Mercer 2026)...")
    roles = cur.execute("""
        SELECT job_role_id, role_title, job_family, job_level, min_salary_usd, mid_salary_usd, max_salary_usd, is_critical_ai_role
        FROM job_roles
    """).fetchall()

    bench_rows = []
    bid = 1
    for rid, rtitle, fam, lvl, smin, smid, smax, is_ai in roles:
        for region in ("India Delivery", "US Client Hub"):
            col_factor = 0.315 if region == "India Delivery" else 1.06
            # External market runs ~3-7% hotter for critical AI roles
            ai_prem = 1.055 if is_ai else 1.01
            p50 = round(smid * col_factor * ai_prem * float(rng.uniform(0.98, 1.04)), 2)
            p25 = round(p50 * 0.86, 2)
            p75 = round(p50 * 1.15, 2)
            p90 = round(p50 * 1.30, 2)
            mkt_hike = round(float(rng.uniform(9.5, 13.5) if region == "India Delivery" else rng.uniform(4.2, 6.8)) + (1.2 if is_ai else 0.0), 2)
            scarcity = round(float(np.clip((0.72 if is_ai else 0.38) + lvl * 0.04 + rng.normal(0, 0.05), 0.15, 0.98)), 2)
            src = "Mercer AI Talent 2026" if is_ai else "Radford / Aon Tech 2026"
            bench_rows.append((bid, rid, region, 2026, p25, p50, p75, p90, mkt_hike, scarcity, src))
            bid += 1

    cur.executemany("INSERT INTO market_benchmarks VALUES (?,?,?,?,?,?,?,?,?,?,?)", bench_rows)
    print(f"   - market_benchmarks: {len(bench_rows)} rows")

    # -------------------------------------------------------------------------
    # 3. Populate manager_feedback for all appraisals
    # -------------------------------------------------------------------------
    print("3. Generating qualitative manager feedback & AI Manager Happiness scores...")
    appr_rows = cur.execute("""
        SELECT pa.employee_id, pa.reviewer_id, pa.cycle_year, pa.overall_rating, pa.weighted_mbo_score,
               e.first_name, d.department_name, r.role_title
        FROM performance_appraisals pa
        JOIN employees e ON pa.employee_id = e.employee_id
        JOIN departments d ON e.department_id = d.department_id
        JOIN job_roles r ON e.job_role_id = r.job_role_id
        ORDER BY pa.cycle_year, pa.employee_id
    """).fetchall()

    fb_rows = []
    for idx, (eid, rev_id, cy, rat, mbo, fname, dname, rtitle) in enumerate(appr_rows, start=1):
        tmpls = FEEDBACK_TEMPLATES[rat]
        txt = tmpls[int(rng.integers(0, len(tmpls)))].format(
            name=fname, year=cy, role=rtitle, mbo=mbo, dept=dname
        )
        # Add slight authentic nuance for realism so scores aren't identical within a rating band
        if rat == 5 and rng.random() < 0.4:
            txt += " Client sponsor specifically requested them for next year's flagship AI program."
        elif rat == 4 and rng.random() < 0.35:
            txt += " Strong candidate for expanded scope or promotion in the upcoming cycle."
        elif rat == 3 and rng.random() < 0.30:
            txt += " Consistent team player with clear potential to step up after completing recommended LMS modules."
        elif rat == 2 and rng.random() < 0.35:
            txt += " Manager recommends bi-weekly check-ins and evaluating internal lateral mobility."

        str_tags = json.dumps(STRENGTHS_BY_RATING[rat][int(rng.integers(0, len(STRENGTHS_BY_RATING[rat])))])
        dev_tags = json.dumps(DEV_AREAS_BY_RATING[rat][int(rng.integers(0, len(DEV_AREAS_BY_RATING[rat])))])
        ai_score, ai_lbl = score_manager_feedback_text(txt)
        fb_rows.append((
            idx, eid, rev_id, cy, f"{cy}-12-12", txt, str_tags, dev_tags, ai_score, ai_lbl
        ))

    cur.executemany("INSERT INTO manager_feedback VALUES (?,?,?,?,?,?,?,?,?,?)", fb_rows)
    print(f"   - manager_feedback: {len(fb_rows):,} rows")

    # -------------------------------------------------------------------------
    # 4. Populate employee_memory_profiles (for all 8,130 employees)
    # -------------------------------------------------------------------------
    print("4. Building employee-level memory profiles from 10-year behavioral history...")
    emp_stats = cur.execute("""
        SELECT
            e.employee_id,
            e.tenure_years_at_anchor,
            e.job_level,
            e.high_potential_flag,
            COALESCE(AVG(pa.overall_rating), 3.0) AS avg_rat,
            COALESCE(AVG(pa.expected_hike_pct - pa.recommended_hike_pct), 0.5) AS hike_bias,
            COALESCE(AVG(pa.self_rating - pa.overall_rating), 0.4) AS self_bias,
            COALESCE(AVG(att.burnout_risk_index), 0.3) AS avg_burnout
        FROM employees e
        LEFT JOIN performance_appraisals pa ON e.employee_id = pa.employee_id
        LEFT JOIN attendance_leave_annual att ON e.employee_id = att.employee_id
        GROUP BY e.employee_id
    """).fetchall()

    mem_rows = []
    for eid, tenure, lvl, hipo, avg_rat, hike_bias, self_bias, avg_burn in emp_stats:
        # Assign archetype conditioned on historical traits so memory aligns with 10-year data!
        if avg_rat >= 3.8 or hipo == 1:
            probs = [0.36, 0.22, 0.06, 0.20, 0.14, 0.02]
        elif tenure >= 7.0 and avg_rat >= 2.8:
            probs = [0.10, 0.14, 0.28, 0.10, 0.14, 0.24]
        elif tenure < 5.0:
            probs = [0.18, 0.32, 0.10, 0.20, 0.16, 0.04]
        else:
            probs = [0.12, 0.18, 0.26, 0.12, 0.14, 0.18]

        arch = ARCHETYPES[int(rng.choice(len(ARCHETYPES), p=probs))]
        arch_name, r_s, h_s, p_s, w_s, m_s, asp_list, desc = arch

        # Individualize each employee's sensitivities with bounded personal variance
        r_sens = round(float(np.clip(r_s + rng.normal(0, 0.18), 0.20, 2.00)), 2)
        h_sens = round(float(np.clip(h_s + rng.normal(0, 0.18), 0.20, 2.00)), 2)
        p_sens = round(float(np.clip(p_s + rng.normal(0, 0.18), 0.20, 2.00)), 2)
        w_sens = round(float(np.clip(w_s + rng.normal(0, 0.18), 0.20, 2.00)), 2)
        m_sens = round(float(np.clip(m_s + rng.normal(0, 0.15), 0.20, 2.00)), 2)
        aspiration = str(rng.choice(asp_list))

        mem_rows.append((
            eid, arch_name, r_sens, h_sens, p_sens, w_sens, m_sens,
            aspiration, round(float(hike_bias), 2), round(float(self_bias), 2),
            desc, "2026-12-11"
        ))

    cur.executemany("INSERT INTO employee_memory_profiles VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", mem_rows)
    print(f"   - employee_memory_profiles: {len(mem_rows):,} rows")

    # -------------------------------------------------------------------------
    # 5. Ensure rich Open 2026 internal vacancies across all departments/levels
    # -------------------------------------------------------------------------
    open_cnt = cur.execute("SELECT COUNT(*) FROM job_requisitions WHERE status = 'Open'").fetchone()[0]
    if open_cnt < 75:
        print(f"5. Adding open 2026 internal mobility/growth vacancies (currently {open_cnt})...")
        max_req = cur.execute("SELECT COALESCE(MAX(req_id), 0) FROM job_requisitions").fetchone()[0]
        dept_mgrs = {}
        for mid, did in cur.execute("SELECT employee_id, department_id FROM employees WHERE employment_status='Active' AND job_level >= 5"):
            dept_mgrs.setdefault(did, []).append(mid)

        new_reqs = []
        for r in roles:
            rid, rtitle, fam, lvl, smin, smid, smax, is_ai = r
            did = cur.execute("SELECT department_id FROM job_roles WHERE job_role_id=?", (rid,)).fetchone()[0]
            # Create 2 open vacancies (1 India, 1 US) for L2-M2 roles
            if lvl >= 2:
                for loc_id, col in [(1, 0.34), (6, 1.12)]:
                    max_req += 1
                    mgr_id = int(rng.choice(dept_mgrs[did])) if dept_mgrs.get(did) else None
                    new_reqs.append((
                        max_req, f"REQ-2026-{max_req:05d}", rid, did, loc_id,
                        "2026-11-15", None, "Open", "Internal Mobility" if rng.random() < 0.55 else "New Headcount",
                        mgr_id, round(smid * col, 2), None, round(float(rng.uniform(2800, 8200)), 2)
                    ))
        cur.executemany("INSERT INTO job_requisitions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", new_reqs)
        print(f"   - Added {len(new_reqs)} open 2026 requisitions")

    conn.commit()

    # Export new tables to CSV
    print("6. Exporting new tables to CSV...")
    os.makedirs(CSV_DIR, exist_ok=True)
    for tbl in ("manager_feedback", "employee_memory_profiles", "market_benchmarks", "job_requisitions"):
        csv_path = os.path.join(CSV_DIR, f"{tbl}.csv")
        cursor = conn.execute(f"SELECT * FROM {tbl}")
        cols = [d[0] for d in cursor.description]
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(cols)
            while True:
                batch = cursor.fetchmany(20000)
                if not batch:
                    break
                w.writerows(batch)

    fk_errs = cur.execute("PRAGMA foreign_key_check;").fetchall()
    print(f"   - Foreign key check: {'PASSED (0 violations)' if not fk_errs else f'FAILED ({len(fk_errs)})'}")
    conn.close()
    print(f"Done in {time.time() - t0:.1f}s!")


if __name__ == "__main__":
    main()
