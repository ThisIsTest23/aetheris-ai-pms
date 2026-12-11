-- =============================================================================
-- Enterprise HRIS + AI Performance Management System (PMS) Database Schema
-- Modeled after Workday HCM / SAP SuccessFactors
-- Company Profile: ITes & AI Acceleration Services (~5,500 active employees,
--                  US enterprise clients, 10-year historical data: 2016-2026)
-- =============================================================================

PRAGMA foreign_keys = ON;

-- -----------------------------------------------------------------------------
-- 1. CORE HR & ORGANIZATION STRUCTURE
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS departments (
    department_id       INTEGER PRIMARY KEY,
    department_code     TEXT NOT NULL UNIQUE,
    department_name     TEXT NOT NULL,
    business_unit       TEXT NOT NULL,
    cost_center_code    TEXT NOT NULL,
    is_billable_unit    INTEGER NOT NULL CHECK (is_billable_unit IN (0, 1)),
    annual_budget_usd   REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS locations (
    location_id         INTEGER PRIMARY KEY,
    city                TEXT NOT NULL,
    country             TEXT NOT NULL,
    region              TEXT NOT NULL, -- 'India Delivery' or 'US Client Hub'
    currency            TEXT NOT NULL, -- 'INR' or 'USD'
    fx_to_usd           REAL NOT NULL, -- Local currency units per 1 USD
    cost_of_living_idx  REAL NOT NULL, -- 1.00 = US baseline
    timezone            TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_roles (
    job_role_id         INTEGER PRIMARY KEY,
    role_code           TEXT NOT NULL UNIQUE,
    role_title          TEXT NOT NULL,
    job_family          TEXT NOT NULL, -- 'AI/ML Engineering', 'Data & MLOps', 'Client Delivery', etc.
    track               TEXT NOT NULL CHECK (track IN ('IC', 'Management')),
    job_level           INTEGER NOT NULL CHECK (job_level BETWEEN 1 AND 8),
    level_label         TEXT NOT NULL, -- 'L1 Associate', ..., 'M4 VP'
    department_id       INTEGER NOT NULL REFERENCES departments(department_id),
    min_salary_usd      REAL NOT NULL, -- US-normalized band min
    mid_salary_usd      REAL NOT NULL, -- US-normalized band midpoint
    max_salary_usd      REAL NOT NULL, -- US-normalized band max
    is_critical_ai_role INTEGER NOT NULL CHECK (is_critical_ai_role IN (0, 1)),
    bill_rate_usd_hr    REAL NOT NULL  -- 0 for non-billable corporate roles
);

CREATE TABLE IF NOT EXISTS employees (
    employee_id             INTEGER PRIMARY KEY,
    employee_code           TEXT NOT NULL UNIQUE,
    first_name              TEXT NOT NULL,
    last_name               TEXT NOT NULL,
    email                   TEXT NOT NULL UNIQUE,
    gender                  TEXT NOT NULL,
    birth_date              TEXT NOT NULL,
    hire_date               TEXT NOT NULL,
    termination_date        TEXT, -- NULL if Active
    employment_status       TEXT NOT NULL CHECK (employment_status IN ('Active', 'Exited')),
    department_id           INTEGER NOT NULL REFERENCES departments(department_id),
    location_id             INTEGER NOT NULL REFERENCES locations(location_id),
    job_role_id             INTEGER NOT NULL REFERENCES job_roles(job_role_id),
    job_level               INTEGER NOT NULL,
    manager_id              INTEGER REFERENCES employees(employee_id),
    employment_type         TEXT NOT NULL CHECK (employment_type IN ('Full-Time', 'Contractor-to-Hire')),
    work_mode               TEXT NOT NULL CHECK (work_mode IN ('Hybrid', 'Remote', 'Onsite')),
    education_level         TEXT NOT NULL,
    prior_experience_years  REAL NOT NULL,
    source_of_hire          TEXT NOT NULL,
    high_potential_flag     INTEGER NOT NULL DEFAULT 0 CHECK (high_potential_flag IN (0, 1)),
    tenure_years_at_anchor  REAL NOT NULL -- Tenure as of 2026-12-11 (or at termination_date if Exited)
);

CREATE TABLE IF NOT EXISTS client_projects (
    project_id          INTEGER PRIMARY KEY,
    project_code        TEXT NOT NULL UNIQUE,
    client_name         TEXT NOT NULL,
    client_industry     TEXT NOT NULL, -- 'BFSI', 'Healthcare', 'Retail', 'Tech/SaaS', 'Manufacturing', 'Telecom'
    client_hq_state     TEXT NOT NULL, -- US State
    project_name        TEXT NOT NULL,
    ai_focus_area       TEXT NOT NULL, -- 'GenAI Copilot', 'RAG & Knowledge AI', 'MLOps Modernization', 'Agentic Automation', 'Predictive Analytics', 'AI Safety & Governance'
    start_date          TEXT NOT NULL,
    end_date            TEXT,
    contract_value_usd  REAL NOT NULL,
    ai_complexity_tier  INTEGER NOT NULL CHECK (ai_complexity_tier BETWEEN 1 AND 3),
    status              TEXT NOT NULL CHECK (status IN ('Active', 'Completed', 'Ramping Up'))
);

CREATE TABLE IF NOT EXISTS employee_project_allocations (
    allocation_id       INTEGER PRIMARY KEY,
    employee_id         INTEGER NOT NULL REFERENCES employees(employee_id),
    project_id          INTEGER NOT NULL REFERENCES client_projects(project_id),
    cycle_year          INTEGER NOT NULL,
    allocation_pct      REAL NOT NULL CHECK (allocation_pct BETWEEN 0 AND 100),
    is_billable         INTEGER NOT NULL CHECK (is_billable IN (0, 1)),
    client_csat_score   REAL, -- 1.0 to 5.0
    role_on_project     TEXT NOT NULL
);

-- -----------------------------------------------------------------------------
-- 2. RECRUITMENT & APPLICANT TRACKING SYSTEM (ATS)
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS job_requisitions (
    req_id              INTEGER PRIMARY KEY,
    req_code            TEXT NOT NULL UNIQUE,
    job_role_id         INTEGER NOT NULL REFERENCES job_roles(job_role_id),
    department_id       INTEGER NOT NULL REFERENCES departments(department_id),
    location_id         INTEGER NOT NULL REFERENCES locations(location_id),
    open_date           TEXT NOT NULL,
    close_date          TEXT,
    status              TEXT NOT NULL CHECK (status IN ('Filled', 'Open', 'Cancelled')),
    req_type            TEXT NOT NULL CHECK (req_type IN ('New Headcount', 'Backfill - Attrition', 'Backfill - Performance', 'Internal Mobility')),
    hiring_manager_id   INTEGER REFERENCES employees(employee_id),
    target_salary_usd   REAL NOT NULL,
    time_to_fill_days   INTEGER,
    cost_per_hire_usd   REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS candidates_recruitment (
    candidate_id                INTEGER PRIMARY KEY,
    req_id                      INTEGER NOT NULL REFERENCES job_requisitions(req_id),
    hired_employee_id           INTEGER REFERENCES employees(employee_id), -- NULL if not hired
    candidate_name              TEXT NOT NULL,
    source_channel              TEXT NOT NULL,
    application_date            TEXT NOT NULL,
    technical_assessment_score  REAL NOT NULL, -- 0 to 100
    interview_score             REAL NOT NULL, -- 1.0 to 5.0
    culture_fit_score           REAL NOT NULL, -- 1.0 to 5.0
    offer_extended              INTEGER NOT NULL CHECK (offer_extended IN (0, 1)),
    offer_salary_usd            REAL,
    offer_accepted              INTEGER CHECK (offer_accepted IN (0, 1)),
    final_stage                 TEXT NOT NULL, -- 'Hired', 'Offer Declined', 'Rejected - Technical', 'Rejected - Culture', 'Withdrawn'
    days_in_pipeline            INTEGER NOT NULL
);

-- -----------------------------------------------------------------------------
-- 3. COMPENSATION & PAYROLL
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS compensation_history (
    comp_id                     INTEGER PRIMARY KEY,
    employee_id                 INTEGER NOT NULL REFERENCES employees(employee_id),
    effective_date              TEXT NOT NULL,
    cycle_year                  INTEGER NOT NULL,
    base_salary_usd             REAL NOT NULL, -- Normalized USD equivalent
    local_currency              TEXT NOT NULL,
    local_base_salary           REAL NOT NULL,
    variable_bonus_target_pct   REAL NOT NULL,
    actual_bonus_paid_usd       REAL NOT NULL,
    equity_grant_usd            REAL NOT NULL,
    hike_pct                    REAL NOT NULL, -- % change over previous base
    market_compa_ratio          REAL NOT NULL, -- base_salary_usd / role location-adjusted midpoint
    change_reason               TEXT NOT NULL CHECK (change_reason IN (
                                    'Initial Hire', 'Annual Appraisal', 'Promotion',
                                    'Market Adjustment', 'Retention Counteroffer', 'Lateral Transfer'
                                ))
);

CREATE TABLE IF NOT EXISTS payroll_ledger (
    payroll_id              INTEGER PRIMARY KEY,
    employee_id             INTEGER NOT NULL REFERENCES employees(employee_id),
    period_type             TEXT NOT NULL CHECK (period_type IN ('Annual Summary', 'Monthly')),
    pay_year                INTEGER NOT NULL,
    pay_month               INTEGER, -- NULL for Annual Summary, 1-12 for Monthly (2025-2026)
    gross_pay_usd           REAL NOT NULL,
    bonus_payout_usd        REAL NOT NULL,
    overtime_pay_usd        REAL NOT NULL,
    benefits_employer_usd   REAL NOT NULL,
    tax_withheld_usd        REAL NOT NULL,
    net_pay_usd             REAL NOT NULL,
    currency                TEXT NOT NULL
);

-- -----------------------------------------------------------------------------
-- 4. PERFORMANCE MANAGEMENT SYSTEM (MBO ANNUAL CYCLE)
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS appraisal_cycles (
    cycle_year              INTEGER PRIMARY KEY,
    cycle_name              TEXT NOT NULL,
    start_date              TEXT NOT NULL,
    end_date                TEXT NOT NULL,
    hike_budget_pool_pct    REAL NOT NULL,
    ai_focus_theme          TEXT NOT NULL,
    status                  TEXT NOT NULL CHECK (status IN ('Closed', 'In Review'))
);

CREATE TABLE IF NOT EXISTS mbo_goals (
    goal_id                 INTEGER PRIMARY KEY,
    employee_id             INTEGER NOT NULL REFERENCES employees(employee_id),
    cycle_year              INTEGER NOT NULL REFERENCES appraisal_cycles(cycle_year),
    goal_category           TEXT NOT NULL, -- 'AI Delivery & Billability', 'GenAI & Technical Innovation', 'US Client CSAT', 'Upskilling & Certification', 'Leadership & Mentorship'
    goal_title              TEXT NOT NULL,
    weight_pct              REAL NOT NULL, -- Sums to 100 per employee-year
    target_metric           TEXT NOT NULL,
    actual_achievement_pct  REAL NOT NULL, -- 0 to 135
    self_goal_rating        REAL NOT NULL, -- 1.0 to 5.0
    manager_goal_rating     REAL NOT NULL, -- 1.0 to 5.0
    goal_status             TEXT NOT NULL CHECK (goal_status IN ('Exceeded', 'Met', 'Partially Met', 'Missed'))
);

CREATE TABLE IF NOT EXISTS performance_appraisals (
    appraisal_id                INTEGER PRIMARY KEY,
    employee_id                 INTEGER NOT NULL REFERENCES employees(employee_id),
    cycle_year                  INTEGER NOT NULL REFERENCES appraisal_cycles(cycle_year),
    reviewer_id                 INTEGER REFERENCES employees(employee_id),
    weighted_mbo_score          REAL NOT NULL, -- 0 to 100+
    competency_score            REAL NOT NULL, -- 1.0 to 5.0
    self_rating                 REAL NOT NULL, -- 1.0 to 5.0
    overall_rating              INTEGER NOT NULL CHECK (overall_rating BETWEEN 1 AND 5),
    rating_label                TEXT NOT NULL, -- 'Unsatisfactory', 'Needs Improvement', 'Meets Expectations', 'Exceeds Expectations', 'Outstanding'
    rating_gap                  REAL NOT NULL, -- overall_rating - self_rating (negative = employee feels underrated)
    expected_hike_pct           REAL NOT NULL, -- Employee's expectation
    recommended_hike_pct        REAL NOT NULL, -- System/Manager recommendation
    actual_hike_pct             REAL NOT NULL, -- Final approved hike
    hike_gap_pct                REAL NOT NULL, -- actual_hike_pct - expected_hike_pct
    promotion_recommended       INTEGER NOT NULL CHECK (promotion_recommended IN (0, 1)),
    promotion_granted           INTEGER NOT NULL CHECK (promotion_granted IN (0, 1)),
    pip_flag                    INTEGER NOT NULL CHECK (pip_flag IN (0, 1)),
    pms_action_recommendation   TEXT NOT NULL  -- 'Fast-Track / Retain', 'Standard Progression', 'Targeted Upskilling', 'Lateral Move Candidate', 'PIP / Backfill Watch'
);

-- -----------------------------------------------------------------------------
-- 5. SKILLS & LEARNING MANAGEMENT SYSTEM (LMS)
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS skills_catalog (
    skill_id            INTEGER PRIMARY KEY,
    skill_code          TEXT NOT NULL UNIQUE,
    skill_name          TEXT NOT NULL,
    skill_category      TEXT NOT NULL, -- 'AI & GenAI', 'Data & Cloud', 'Software Engineering', 'Client & Delivery', 'Leadership & Strategy'
    is_core_ai_skill    INTEGER NOT NULL CHECK (is_core_ai_skill IN (0, 1))
);

CREATE TABLE IF NOT EXISTS role_required_skills (
    job_role_id             INTEGER NOT NULL REFERENCES job_roles(job_role_id),
    skill_id                INTEGER NOT NULL REFERENCES skills_catalog(skill_id),
    required_proficiency    INTEGER NOT NULL CHECK (required_proficiency BETWEEN 1 AND 5),
    is_mandatory            INTEGER NOT NULL CHECK (is_mandatory IN (0, 1)),
    PRIMARY KEY (job_role_id, skill_id)
);

CREATE TABLE IF NOT EXISTS employee_skills (
    employee_id         INTEGER NOT NULL REFERENCES employees(employee_id),
    skill_id            INTEGER NOT NULL REFERENCES skills_catalog(skill_id),
    proficiency_level   INTEGER NOT NULL CHECK (proficiency_level BETWEEN 1 AND 5),
    last_assessed_date  TEXT NOT NULL,
    verified_by_cert    INTEGER NOT NULL CHECK (verified_by_cert IN (0, 1)),
    PRIMARY KEY (employee_id, skill_id)
);

CREATE TABLE IF NOT EXISTS training_programs (
    program_id          INTEGER PRIMARY KEY,
    program_code        TEXT NOT NULL UNIQUE,
    program_name        TEXT NOT NULL,
    target_skill_id     INTEGER NOT NULL REFERENCES skills_catalog(skill_id),
    delivery_mode       TEXT NOT NULL CHECK (delivery_mode IN ('Instructor-Led', 'Self-Paced', 'AI Bootcamp', 'External Certification')),
    duration_hours      INTEGER NOT NULL,
    cost_per_seat_usd   REAL NOT NULL,
    target_min_level    INTEGER NOT NULL,
    expected_skill_gain INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS training_enrollments (
    enrollment_id           INTEGER PRIMARY KEY,
    employee_id             INTEGER NOT NULL REFERENCES employees(employee_id),
    program_id              INTEGER NOT NULL REFERENCES training_programs(program_id),
    cycle_year              INTEGER NOT NULL,
    enrollment_date         TEXT NOT NULL,
    completion_date         TEXT,
    enrollment_source       TEXT NOT NULL CHECK (enrollment_source IN ('PMS Recommended', 'Manager Assigned', 'Self-Enrolled', 'Mandatory Compliance')),
    status                  TEXT NOT NULL CHECK (status IN ('Completed', 'In Progress', 'Dropped', 'Assigned')),
    pre_assessment_score    REAL NOT NULL,
    post_assessment_score   REAL,
    next_cycle_mbo_lift     REAL -- Observed delta in MBO score next cycle (NULL if latest cycle/exited)
);

-- -----------------------------------------------------------------------------
-- 6. INTERNAL MOBILITY & LATERAL MOVEMENTS
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS internal_movements (
    movement_id             INTEGER PRIMARY KEY,
    employee_id             INTEGER NOT NULL REFERENCES employees(employee_id),
    effective_date          TEXT NOT NULL,
    cycle_year              INTEGER NOT NULL,
    movement_type           TEXT NOT NULL CHECK (movement_type IN (
                                'Promotion', 'Lateral Move - Skill Fit',
                                'Lateral Move - Performance Rescue', 'Department Transfer',
                                'Location Transfer'
                            )),
    from_role_id            INTEGER NOT NULL REFERENCES job_roles(job_role_id),
    to_role_id              INTEGER NOT NULL REFERENCES job_roles(job_role_id),
    from_dept_id            INTEGER NOT NULL REFERENCES departments(department_id),
    to_dept_id              INTEGER NOT NULL REFERENCES departments(department_id),
    from_level              INTEGER NOT NULL,
    to_level                INTEGER NOT NULL,
    pre_move_rating         INTEGER,
    post_move_rating        INTEGER, -- Next cycle rating after move (measures rescue success!)
    reason_notes            TEXT NOT NULL
);

-- -----------------------------------------------------------------------------
-- 7. EMPLOYEE ENGAGEMENT, HAPPINESS & SATISFACTION SURVEYS
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS engagement_surveys (
    survey_id                       INTEGER PRIMARY KEY,
    employee_id                     INTEGER NOT NULL REFERENCES employees(employee_id),
    cycle_year                      INTEGER NOT NULL,
    survey_phase                    TEXT NOT NULL CHECK (survey_phase IN ('Mid-Year Pulse', 'Post-Appraisal Survey')),
    survey_date                     TEXT NOT NULL,
    job_satisfaction_score          REAL NOT NULL CHECK (job_satisfaction_score BETWEEN 1.0 AND 10.0),
    happiness_index                 REAL NOT NULL CHECK (happiness_index BETWEEN 1.0 AND 10.0),
    engagement_score                REAL NOT NULL CHECK (engagement_score BETWEEN 1.0 AND 10.0),
    compensation_fairness_score     REAL NOT NULL CHECK (compensation_fairness_score BETWEEN 1.0 AND 10.0),
    manager_support_score           REAL NOT NULL CHECK (manager_support_score BETWEEN 1.0 AND 10.0),
    career_growth_score             REAL NOT NULL CHECK (career_growth_score BETWEEN 1.0 AND 10.0),
    work_life_balance_score         REAL NOT NULL CHECK (work_life_balance_score BETWEEN 1.0 AND 10.0),
    enps_category                   TEXT NOT NULL CHECK (enps_category IN ('Promoter', 'Passive', 'Detractor')),
    satisfaction_delta_from_midyear REAL -- Populated on Post-Appraisal Survey
);

-- -----------------------------------------------------------------------------
-- 8. TIME, ATTENDANCE & BURNOUT SIGNALS
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS attendance_leave_annual (
    attendance_id           INTEGER PRIMARY KEY,
    employee_id             INTEGER NOT NULL REFERENCES employees(employee_id),
    cycle_year              INTEGER NOT NULL,
    scheduled_work_days     INTEGER NOT NULL,
    pto_days_taken          REAL NOT NULL,
    sick_leave_days         REAL NOT NULL,
    unplanned_absences      INTEGER NOT NULL,
    avg_weekly_hours        REAL NOT NULL,
    overtime_hours_annual   REAL NOT NULL,
    utilization_pct         REAL NOT NULL, -- Billable / productive utilization %
    burnout_risk_index      REAL NOT NULL CHECK (burnout_risk_index BETWEEN 0.0 AND 1.0)
);

-- -----------------------------------------------------------------------------
-- 9. OFFBOARDING & EXIT INTELLIGENCE
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS exit_records (
    exit_id                         INTEGER PRIMARY KEY,
    employee_id                     INTEGER NOT NULL UNIQUE REFERENCES employees(employee_id),
    resignation_date                TEXT NOT NULL,
    last_working_day                TEXT NOT NULL,
    exit_type                       TEXT NOT NULL CHECK (exit_type IN (
                                        'Voluntary', 'Involuntary - Performance',
                                        'Involuntary - Restructuring', 'Retirement'
                                    )),
    primary_exit_reason             TEXT NOT NULL,
    regrettable_attrition_flag      INTEGER NOT NULL CHECK (regrettable_attrition_flag IN (0, 1)),
    days_since_last_appraisal       INTEGER,
    last_appraisal_rating           INTEGER,
    last_hike_pct                   REAL,
    last_hike_gap_pct               REAL,
    last_post_appraisal_satisfaction REAL,
    last_happiness_index            REAL,
    rehire_eligible                 INTEGER NOT NULL CHECK (rehire_eligible IN (0, 1)),
    replacement_req_id              INTEGER REFERENCES job_requisitions(req_id),
    exit_interview_sentiment        REAL NOT NULL CHECK (exit_interview_sentiment BETWEEN -1.0 AND 1.0)
);

-- =============================================================================
-- INDEXES FOR FAST ANALYTICAL & ML QUERIES
-- =============================================================================

CREATE INDEX IF NOT EXISTS idx_emp_status_dept ON employees(employment_status, department_id);
CREATE INDEX IF NOT EXISTS idx_emp_hire_date ON employees(hire_date);
CREATE INDEX IF NOT EXISTS idx_emp_manager ON employees(manager_id);
CREATE INDEX IF NOT EXISTS idx_comp_emp_year ON compensation_history(employee_id, cycle_year);
CREATE INDEX IF NOT EXISTS idx_payroll_emp_year ON payroll_ledger(employee_id, pay_year, period_type);
CREATE INDEX IF NOT EXISTS idx_mbo_emp_year ON mbo_goals(employee_id, cycle_year);
CREATE INDEX IF NOT EXISTS idx_appr_emp_year ON performance_appraisals(employee_id, cycle_year);
CREATE INDEX IF NOT EXISTS idx_appr_rating ON performance_appraisals(cycle_year, overall_rating);
CREATE INDEX IF NOT EXISTS idx_survey_emp_year ON engagement_surveys(employee_id, cycle_year, survey_phase);
CREATE INDEX IF NOT EXISTS idx_train_emp_year ON training_enrollments(employee_id, cycle_year);
CREATE INDEX IF NOT EXISTS idx_move_emp ON internal_movements(employee_id, cycle_year);
CREATE INDEX IF NOT EXISTS idx_att_emp_year ON attendance_leave_annual(employee_id, cycle_year);
CREATE INDEX IF NOT EXISTS idx_exit_type ON exit_records(exit_type, primary_exit_reason);
CREATE INDEX IF NOT EXISTS idx_alloc_emp_year ON employee_project_allocations(employee_id, cycle_year);

-- =============================================================================
-- AI-PMS READY ANALYTICAL VIEWS
-- =============================================================================

-- View 1: Current Active Workforce 360 Snapshot (Latest FY2026 metrics)
CREATE VIEW IF NOT EXISTS v_pms_employee_360 AS
SELECT
    e.employee_id,
    e.employee_code,
    e.first_name || ' ' || e.last_name AS full_name,
    d.department_name,
    l.city,
    l.region,
    r.role_title,
    r.job_family,
    e.job_level,
    e.hire_date,
    e.tenure_years_at_anchor,
    e.high_potential_flag,
    c.base_salary_usd,
    c.market_compa_ratio,
    pa.weighted_mbo_score,
    pa.overall_rating,
    pa.rating_gap,
    pa.expected_hike_pct,
    pa.recommended_hike_pct,
    pa.actual_hike_pct,
    pa.hike_gap_pct,
    pa.pip_flag,
    pa.pms_action_recommendation,
    es.job_satisfaction_score AS post_appraisal_satisfaction,
    es.happiness_index AS post_appraisal_happiness,
    es.engagement_score AS post_appraisal_engagement,
    es.satisfaction_delta_from_midyear,
    att.utilization_pct,
    att.burnout_risk_index
FROM employees e
JOIN departments d ON e.department_id = d.department_id
JOIN locations l ON e.location_id = l.location_id
JOIN job_roles r ON e.job_role_id = r.job_role_id
LEFT JOIN compensation_history c
    ON e.employee_id = c.employee_id AND c.cycle_year = 2026
    AND c.comp_id = (SELECT MAX(c2.comp_id) FROM compensation_history c2 WHERE c2.employee_id = e.employee_id AND c2.cycle_year = 2026)
LEFT JOIN performance_appraisals pa
    ON e.employee_id = pa.employee_id AND pa.cycle_year = 2026
LEFT JOIN engagement_surveys es
    ON e.employee_id = es.employee_id AND es.cycle_year = 2026 AND es.survey_phase = 'Post-Appraisal Survey'
LEFT JOIN attendance_leave_annual att
    ON e.employee_id = att.employee_id AND att.cycle_year = 2026
WHERE e.employment_status = 'Active';

-- View 2: ML Training Panel for Satisfaction Forecast & 12-Month Exit Risk
CREATE VIEW IF NOT EXISTS v_pms_exit_risk_panel AS
SELECT
    pa.employee_id,
    pa.cycle_year,
    e.department_id,
    e.job_role_id,
    e.job_level,
    l.region,
    (pa.cycle_year - CAST(strftime('%Y', e.hire_date) AS INTEGER)) AS tenure_at_cycle,
    pa.weighted_mbo_score,
    pa.competency_score,
    pa.self_rating,
    pa.overall_rating,
    pa.rating_gap,
    pa.expected_hike_pct,
    pa.recommended_hike_pct,
    pa.actual_hike_pct,
    pa.hike_gap_pct,
    pa.promotion_recommended,
    pa.promotion_granted,
    pa.pip_flag,
    c.base_salary_usd,
    c.market_compa_ratio,
    mid.job_satisfaction_score AS midyear_satisfaction,
    mid.happiness_index AS midyear_happiness,
    mid.engagement_score AS midyear_engagement,
    post.job_satisfaction_score AS post_appraisal_satisfaction,
    post.happiness_index AS post_appraisal_happiness,
    post.engagement_score AS post_appraisal_engagement,
    post.compensation_fairness_score,
    post.manager_support_score,
    post.career_growth_score,
    post.satisfaction_delta_from_midyear,
    att.avg_weekly_hours,
    att.utilization_pct,
    att.burnout_risk_index,
    CASE
        WHEN ex.employee_id IS NOT NULL
         AND CAST(strftime('%Y', ex.resignation_date) AS INTEGER) IN (pa.cycle_year, pa.cycle_year + 1)
         AND (julianday(ex.resignation_date) - julianday(pa.cycle_year || '-12-15')) BETWEEN 0 AND 365
        THEN 1 ELSE 0
    END AS exited_within_12m,
    ex.exit_type
FROM performance_appraisals pa
JOIN employees e ON pa.employee_id = e.employee_id
JOIN locations l ON e.location_id = l.location_id
LEFT JOIN compensation_history c
    ON pa.employee_id = c.employee_id AND pa.cycle_year = c.cycle_year
    AND c.comp_id = (SELECT MAX(c2.comp_id) FROM compensation_history c2 WHERE c2.employee_id = pa.employee_id AND c2.cycle_year = pa.cycle_year)
LEFT JOIN engagement_surveys mid
    ON pa.employee_id = mid.employee_id AND pa.cycle_year = mid.cycle_year AND mid.survey_phase = 'Mid-Year Pulse'
LEFT JOIN engagement_surveys post
    ON pa.employee_id = post.employee_id AND pa.cycle_year = post.cycle_year AND post.survey_phase = 'Post-Appraisal Survey'
LEFT JOIN attendance_leave_annual att
    ON pa.employee_id = att.employee_id AND pa.cycle_year = att.cycle_year
LEFT JOIN exit_records ex
    ON pa.employee_id = ex.employee_id;

-- View 3: Skill Gaps Matched to Recommended LMS Training Programs
CREATE VIEW IF NOT EXISTS v_skill_gap_training_match AS
SELECT
    e.employee_id,
    e.employee_code,
    e.first_name || ' ' || e.last_name AS full_name,
    r.role_title,
    s.skill_name,
    rrs.required_proficiency,
    COALESCE(es.proficiency_level, 0) AS current_proficiency,
    (rrs.required_proficiency - COALESCE(es.proficiency_level, 0)) AS skill_gap,
    tp.program_id,
    tp.program_name,
    tp.delivery_mode,
    tp.duration_hours,
    tp.cost_per_seat_usd
FROM employees e
JOIN job_roles r ON e.job_role_id = r.job_role_id
JOIN role_required_skills rrs ON r.job_role_id = rrs.job_role_id
JOIN skills_catalog s ON rrs.skill_id = s.skill_id
LEFT JOIN employee_skills es ON e.employee_id = es.employee_id AND rrs.skill_id = es.skill_id
JOIN training_programs tp ON tp.target_skill_id = s.skill_id
WHERE e.employment_status = 'Active'
  AND (rrs.required_proficiency - COALESCE(es.proficiency_level, 0)) > 0;

-- View 4: Underperformers Requiring Lateral Move vs PIP/Backfill Decision
CREATE VIEW IF NOT EXISTS v_underperformer_action_panel AS
SELECT
    e.employee_id,
    e.employee_code,
    e.first_name || ' ' || e.last_name AS full_name,
    d.department_name,
    r.role_title,
    e.job_level,
    e.tenure_years_at_anchor,
    pa26.overall_rating AS fy2026_rating,
    pa25.overall_rating AS fy2025_rating,
    pa26.weighted_mbo_score AS fy2026_mbo,
    pa26.pip_flag,
    pa26.pms_action_recommendation,
    es.engagement_score,
    es.job_satisfaction_score,
    att.burnout_risk_index,
    (SELECT COUNT(*) FROM role_required_skills rrs
     LEFT JOIN employee_skills esk ON esk.employee_id = e.employee_id AND esk.skill_id = rrs.skill_id
     WHERE rrs.job_role_id = e.job_role_id AND COALESCE(esk.proficiency_level, 0) < rrs.required_proficiency
    ) AS current_role_skill_gaps
FROM employees e
JOIN departments d ON e.department_id = d.department_id
JOIN job_roles r ON e.job_role_id = r.job_role_id
JOIN performance_appraisals pa26 ON e.employee_id = pa26.employee_id AND pa26.cycle_year = 2026
LEFT JOIN performance_appraisals pa25 ON e.employee_id = pa25.employee_id AND pa25.cycle_year = 2025
LEFT JOIN engagement_surveys es ON e.employee_id = es.employee_id AND es.cycle_year = 2026 AND es.survey_phase = 'Post-Appraisal Survey'
LEFT JOIN attendance_leave_annual att ON e.employee_id = att.employee_id AND att.cycle_year = 2026
WHERE e.employment_status = 'Active'
  AND pa26.overall_rating <= 2;
