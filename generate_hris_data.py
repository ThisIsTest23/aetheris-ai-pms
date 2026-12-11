"""
Enterprise HRIS + AI Performance Management System (PMS) Data Generator
=======================================================================
Simulates 10 years (2016-2026) of an ITes & AI Acceleration Services firm
serving US enterprise clients (~5,500 active employees as of Dec 2026,
with ~70% at 7y+ tenure and ~30% at 1-5y tenure, plus ~2,400+ historical exits).

Outputs:
  - SQLite relational database: e:/HRBP_TermV/hris_pms.db
  - CSV exports for every table: e:/HRBP_TermV/csv_exports/*.csv
"""

import csv
import math
import os
import sqlite3
import time
from datetime import date, timedelta
import numpy as np

# -----------------------------------------------------------------------------
# CONFIGURATION & CONSTANTS
# -----------------------------------------------------------------------------
SEED = 42
ANCHOR_DATE = date(2026, 12, 11)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")
DB_PATH = os.path.join(BASE_DIR, "hris_pms.db")
CSV_DIR = os.path.join(BASE_DIR, "csv_exports")

# Cohort hiring volumes calibrated to yield ~5,500 active employees on 2026-12-11
# with ~70% having 7y+ tenure (hired 2016-2019) and ~30% having 1-5y tenure (hired 2022-2025).
# (2020-2021 reflects pandemic hiring freeze before the 2022-2025 GenAI hiring wave.)
COHORT_HIRES = {
    2016: 1780,
    2017: 1580,
    2018: 1420,
    2019: 1270,
    2020: 0,
    2021: 0,
    2022: 530,
    2023: 530,
    2024: 520,
    2025: 500,
}

# Realistic name pools (India Delivery + US Client Hub)
INDIA_FIRST_M = [
    "Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Ayaan", "Krishna", "Ishaan",
    "Rohan", "Siddharth", "Karthik", "Nikhil", "Pranav", "Rahul", "Vikram", "Deepak", "Suresh", "Amit",
    "Harsh", "Varun", "Kunal", "Manish", "Gaurav", "Rajesh", "Ankit", "Tarun", "Ashish", "Prashant",
    "Dev", "Akash", "Shubham", "Mayank", "Naveen", "Rakesh", "Sandeep", "Abhishek", "Yash", "Dhruv"
]
INDIA_FIRST_F = [
    "Aadhya", "Ananya", "Diya", "Isha", "Kavya", "Meera", "Neha", "Pooja", "Priya", "Riya",
    "Saanvi", "Shreya", "Sneha", "Swati", "Tanvi", "Aishwarya", "Divya", "Kritika", "Nandini", "Pallavi",
    "Rashmi", "Ritu", "Shruti", "Simran", "Sonal", "Tanya", "Vaishali", "Vidya", "Aditi", "Akanksha",
    "Bhavna", "Chitra", "Deepika", "Garima", "Jyoti", "Komal", "Madhuri", "Nisha", "Preeti", "Sunita"
]
INDIA_LAST = [
    "Sharma", "Verma", "Patel", "Reddy", "Nair", "Iyer", "Menon", "Rao", "Kulkarni", "Joshi",
    "Gupta", "Singh", "Kumar", "Mehta", "Shah", "Desai", "Bhat", "Chatterjee", "Banerjee", "Mukherjee",
    "Bose", "Das", "Kapoor", "Malhotra", "Khanna", "Agarwal", "Bansal", "Mittal", "Jain", "Sinha",
    "Mishra", "Pandey", "Tiwari", "Chauhan", "Yadav", "Pillai", "Subramanian", "Krishnamurthy", "Choudhary", "Saxena"
]
US_FIRST_M = [
    "James", "Michael", "Robert", "David", "William", "Daniel", "Matthew", "Joseph", "Christopher", "Andrew",
    "Joshua", "Ryan", "Brandon", "Justin", "Kevin", "Brian", "Eric", "Jason", "Nathan", "Tyler",
    "Lucas", "Ethan", "Noah", "Liam", "Mason", "Logan", "Caleb", "Owen", "Connor", "Dylan"
]
US_FIRST_F = [
    "Emily", "Sarah", "Jessica", "Ashley", "Jennifer", "Amanda", "Melissa", "Stephanie", "Nicole", "Elizabeth",
    "Rachel", "Lauren", "Megan", "Hannah", "Samantha", "Olivia", "Sophia", "Emma", "Ava", "Mia",
    "Chloe", "Grace", "Madison", "Abigail", "Natalie", "Claire", "Victoria", "Audrey", "Zoe", "Maya"
]
US_LAST = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis", "Rodriguez", "Martinez",
    "Hernandez", "Lopez", "Gonzalez", "Wilson", "Anderson", "Thomas", "Taylor", "Moore", "Jackson", "Martin",
    "Lee", "Perez", "Thompson", "White", "Harris", "Sanchez", "Clark", "Ramirez", "Lewis", "Robinson",
    "Walker", "Young", "Allen", "King", "Wright", "Scott", "Torres", "Nguyen", "Hill", "Flores"
]

# -----------------------------------------------------------------------------
# REFERENCE DATA DEFINITIONS
# -----------------------------------------------------------------------------

DEPARTMENTS = [
    (1, "DEPT-GENAI", "Generative AI & LLM Engineering", "AI Acceleration", "CC-101", 1, 95_000_000),
    (2, "DEPT-MLOPS", "MLOps & AI Platform Engineering", "AI Acceleration", "CC-102", 1, 68_000_000),
    (3, "DEPT-DATA",  "Data Engineering & Analytics",    "AI Acceleration", "CC-103", 1, 74_000_000),
    (4, "DEPT-CLD",   "Cloud & Agentic App Modernization","Digital Engineering", "CC-104", 1, 62_000_000),
    (5, "DEPT-DELIV", "US Client Delivery & Engagement", "Client Services", "CC-201", 1, 58_000_000),
    (6, "DEPT-QA",    "AI Safety, Evaluation & QA",      "Quality & Trust", "CC-202", 1, 36_000_000),
    (7, "DEPT-PROD",  "AI Strategy & Solution Architecture","AI Acceleration", "CC-105", 1, 44_000_000),
    (8, "DEPT-SALES", "US Enterprise Accounts & Growth", "Commercial",      "CC-301", 0, 28_000_000),
    (9, "DEPT-HR",    "People, HRBP & Talent Ops",       "Corporate",       "CC-401", 0, 18_000_000),
    (10,"DEPT-FIN",   "Finance, Legal & IT Operations",  "Corporate",       "CC-402", 0, 22_000_000),
]

# Department headcount weights (billable AI/tech heavy ~86%)
DEPT_WEIGHTS = np.array([0.20, 0.13, 0.15, 0.14, 0.12, 0.08, 0.06, 0.05, 0.035, 0.035])
DEPT_WEIGHTS = DEPT_WEIGHTS / DEPT_WEIGHTS.sum()

LOCATIONS = [
    # India Delivery Centers (~75% workforce)
    (1, "Bengaluru",     "India", "India Delivery", "INR", 84.0, 0.34, "Asia/Kolkata"),
    (2, "Hyderabad",     "India", "India Delivery", "INR", 84.0, 0.31, "Asia/Kolkata"),
    (3, "Pune",          "India", "India Delivery", "INR", 84.0, 0.30, "Asia/Kolkata"),
    (4, "Chennai",       "India", "India Delivery", "INR", 84.0, 0.29, "Asia/Kolkata"),
    (5, "Gurugram",      "India", "India Delivery", "INR", 84.0, 0.33, "Asia/Kolkata"),
    # US Client Hubs (~25% workforce)
    (6, "New York",      "USA",   "US Client Hub",  "USD", 1.0,  1.12, "America/New_York"),
    (7, "San Francisco", "USA",   "US Client Hub",  "USD", 1.0,  1.18, "America/Los_Angeles"),
    (8, "Austin",        "USA",   "US Client Hub",  "USD", 1.0,  0.96, "America/Chicago"),
    (9, "Chicago",       "USA",   "US Client Hub",  "USD", 1.0,  0.98, "America/Chicago"),
]
LOC_WEIGHTS_TECH = np.array([0.26, 0.18, 0.13, 0.10, 0.11, 0.06, 0.05, 0.06, 0.05])
LOC_WEIGHTS_TECH /= LOC_WEIGHTS_TECH.sum()
LOC_WEIGHTS_CLIENT = np.array([0.14, 0.10, 0.08, 0.06, 0.08, 0.18, 0.13, 0.12, 0.11])
LOC_WEIGHTS_CLIENT /= LOC_WEIGHTS_CLIENT.sum()

# (job_role_id, code, title, family, track, level, level_label, dept_id, min_usd, mid_usd, max_usd, critical_ai, bill_rate)
JOB_ROLES = [
    # Dept 1: GenAI & LLM Engineering
    (1,  "AI-IC1", "Associate AI/ML Engineer",        "AI/ML Engineering", "IC", 1, "L1 Associate",  1, 85000, 102000, 120000, 1, 95),
    (2,  "AI-IC2", "AI/ML Engineer",                  "AI/ML Engineering", "IC", 2, "L2 Engineer",   1, 110000, 132000, 155000, 1, 130),
    (3,  "AI-IC3", "Senior GenAI Engineer",           "AI/ML Engineering", "IC", 3, "L3 Senior",     1, 145000, 172000, 200000, 1, 175),
    (4,  "AI-IC4", "Staff LLM Architect",             "AI/ML Engineering", "IC", 4, "L4 Staff",      1, 185000, 218000, 255000, 1, 225),
    (5,  "AI-M1",  "AI Engineering Manager",          "AI/ML Engineering", "Management", 5, "M1 Manager", 1, 175000, 205000, 240000, 1, 210),
    (6,  "AI-M2",  "Director of AI Engineering",      "AI/ML Engineering", "Management", 6, "M2 Director",1, 220000, 260000, 305000, 1, 260),

    # Dept 2: MLOps & AI Platform
    (7,  "MLO-IC1","Associate MLOps Engineer",        "Data & MLOps",      "IC", 1, "L1 Associate",  2, 80000,  96000,  112000, 1, 90),
    (8,  "MLO-IC2","MLOps Platform Engineer",         "Data & MLOps",      "IC", 2, "L2 Engineer",   2, 105000, 126000, 148000, 1, 125),
    (9,  "MLO-IC3","Senior MLOps Architect",          "Data & MLOps",      "IC", 3, "L3 Senior",     2, 140000, 166000, 194000, 1, 165),
    (10, "MLO-M1", "MLOps Engineering Manager",       "Data & MLOps",      "Management", 5, "M1 Manager", 2, 168000, 198000, 230000, 1, 195),

    # Dept 3: Data Engineering & Analytics
    (11, "DAT-IC1","Associate Data Engineer",         "Data & MLOps",      "IC", 1, "L1 Associate",  3, 76000,  92000,  108000, 0, 85),
    (12, "DAT-IC2","Data & RAG Pipeline Engineer",    "Data & MLOps",      "IC", 2, "L2 Engineer",   3, 100000, 120000, 142000, 1, 118),
    (13, "DAT-IC3","Senior Data Scientist",           "Data & MLOps",      "IC", 3, "L3 Senior",     3, 136000, 162000, 190000, 1, 160),
    (14, "DAT-IC4","Principal Data Architect",        "Data & MLOps",      "IC", 4, "L4 Staff",      3, 175000, 206000, 240000, 1, 210),
    (15, "DAT-M1", "Data Engineering Manager",        "Data & MLOps",      "Management", 5, "M1 Manager", 3, 162000, 192000, 224000, 0, 190),

    # Dept 4: Cloud & Agentic App Modernization
    (16, "CLD-IC1","Junior Full-Stack AI Developer",  "Software & Cloud",  "IC", 1, "L1 Associate",  4, 75000,  90000,  106000, 0, 82),
    (17, "CLD-IC2","Full-Stack AI Developer",         "Software & Cloud",  "IC", 2, "L2 Engineer",   4, 98000,  118000, 140000, 1, 115),
    (18, "CLD-IC3","Senior Cloud & Agentic Engineer", "Software & Cloud",  "IC", 3, "L3 Senior",     4, 132000, 158000, 185000, 1, 155),
    (19, "CLD-M1", "Cloud Delivery Manager",          "Software & Cloud",  "Management", 5, "M1 Manager", 4, 158000, 188000, 220000, 0, 185),

    # Dept 5: US Client Delivery & Engagement
    (20, "DEL-IC2","AI Project Coordinator",          "Client Delivery",   "IC", 2, "L2 Engineer",   5, 88000,  106000, 125000, 0, 105),
    (21, "DEL-IC3","Senior Agile Delivery Lead",      "Client Delivery",   "IC", 3, "L3 Senior",     5, 122000, 146000, 172000, 0, 145),
    (22, "DEL-M1", "US Client Engagement Manager",    "Client Delivery",   "Management", 5, "M1 Manager", 5, 155000, 185000, 218000, 1, 190),
    (23, "DEL-M2", "VP of Client Delivery",           "Client Delivery",   "Management", 6, "M2 Director",5, 215000, 255000, 300000, 1, 255),

    # Dept 6: AI Safety, Evaluation & QA
    (24, "QA-IC1", "QA Automation Analyst",           "Quality & AI Safety","IC", 1, "L1 Associate", 6, 70000,  84000,  98000,  0, 75),
    (25, "QA-IC2", "LLM Evaluation & Red-Team Eng",   "Quality & AI Safety","IC", 2, "L2 Engineer",  6, 95000,  115000, 136000, 1, 112),
    (26, "QA-IC3", "Senior AI Governance & QA Lead",  "Quality & AI Safety","IC", 3, "L3 Senior",    6, 128000, 152000, 178000, 1, 148),
    (27, "QA-M1",  "AI Quality & Safety Manager",     "Quality & AI Safety","Management", 5, "M1 Manager", 6, 152000, 180000, 210000, 1, 175),

    # Dept 7: AI Strategy & Solution Architecture
    (28, "PRD-IC2","AI Business Analyst",             "Product & Strategy","IC", 2, "L2 Engineer",   7, 96000,  115000, 135000, 0, 118),
    (29, "PRD-IC3","AI Solutions Architect",          "Product & Strategy","IC", 3, "L3 Senior",     7, 145000, 174000, 205000, 1, 185),
    (30, "PRD-IC4","Principal AI Transformation Lead","Product & Strategy","IC", 4, "L4 Staff",      7, 185000, 220000, 258000, 1, 235),
    (31, "PRD-M1", "Director of AI Advisory",         "Product & Strategy","Management", 6, "M2 Director",7, 215000, 255000, 298000, 1, 265),

    # Dept 8: US Enterprise Accounts & Growth
    (32, "SLS-IC2","Enterprise Account Executive",    "Commercial",        "IC", 2, "L2 Engineer",   8, 105000, 128000, 152000, 0, 0),
    (33, "SLS-IC3","Senior Client Partner - US",      "Commercial",        "IC", 3, "L3 Senior",     8, 148000, 178000, 212000, 0, 0),
    (34, "SLS-M1", "VP Enterprise Sales",             "Commercial",        "Management", 6, "M2 Director",8, 210000, 250000, 295000, 0, 0),

    # Dept 9: People, HRBP & Talent Ops
    (35, "HR-IC1", "Talent Acquisition Specialist",   "People & HR",       "IC", 1, "L1 Associate",  9, 68000,  82000,  96000,  0, 0),
    (36, "HR-IC2", "HR Business Partner (HRBP)",      "People & HR",       "IC", 2, "L2 Engineer",   9, 92000,  112000, 132000, 0, 0),
    (37, "HR-M1",  "Senior People Partner / HR Mgr",  "People & HR",       "Management", 5, "M1 Manager", 9, 138000, 164000, 192000, 0, 0),

    # Dept 10: Finance, Legal & IT Operations
    (38, "FIN-IC2","FP&A & Billing Analyst",          "Corporate Ops",     "IC", 2, "L2 Engineer",   10, 86000, 104000, 122000, 0, 0),
    (39, "FIN-IC3","IT Security & Compliance Lead",   "Corporate Ops",     "IC", 3, "L3 Senior",     10, 118000,142000, 168000, 0, 0),
    (40, "FIN-M1", "Finance & Operations Manager",    "Corporate Ops",     "Management", 5, "M1 Manager", 10, 148000,176000, 206000, 0, 0),
]

SKILLS = [
    (1,  "SK-PY",    "Python & PyTorch",                 "AI & GenAI",          1),
    (2,  "SK-LLM",   "LLM Fine-Tuning & PEFT",           "AI & GenAI",          1),
    (3,  "SK-RAG",   "RAG & Vector Databases",           "AI & GenAI",          1),
    (4,  "SK-AGNT",  "Agentic AI Workflows",             "AI & GenAI",          1),
    (5,  "SK-EVAL",  "LLM Evaluation & Red-Teaming",     "AI & GenAI",          1),
    (6,  "SK-GOV",   "AI Governance & Responsible AI",   "AI & GenAI",          1),
    (7,  "SK-MLOPS", "MLOps & Model Serving (K8s)",      "Data & Cloud",        1),
    (8,  "SK-CLOUD", "AWS/Azure/GCP AI Architecture",    "Data & Cloud",        1),
    (9,  "SK-SPARK", "Data Engineering (Spark/Snowflake)","Data & Cloud",       0),
    (10, "SK-SQL",   "SQL & Data Modeling",              "Data & Cloud",        0),
    (11, "SK-FS",    "Full-Stack TypeScript / React",    "Software Engineering",0),
    (12, "SK-API",   "Microservices & API Engineering",  "Software Engineering",0),
    (13, "SK-QA",    "Automated Testing & CI/CD",        "Software Engineering",0),
    (14, "SK-AGILE", "Agile AI Program Delivery",        "Client & Delivery",   0),
    (15, "SK-CSAT",  "US Enterprise Stakeholder Mgmt",   "Client & Delivery",   0),
    (16, "SK-ARCH",  "Enterprise Solution Architecture", "Leadership & Strategy",1),
    (17, "SK-LEAD",  "People Leadership & Coaching",     "Leadership & Strategy",0),
    (18, "SK-SALES", "Enterprise Consultative Selling",  "Client & Delivery",   0),
    (19, "SK-HRBP",  "Talent Analytics & HRBP Advisory", "Leadership & Strategy",0),
    (20, "SK-FIN",   "SaaS/ITes Financial Modeling",     "Leadership & Strategy",0),
]

TRAINING_PROGRAMS = [
    (1,  "TRN-PY",   "Advanced Python & PyTorch for Production AI",   1,  "AI Bootcamp",          40, 1200, 1, 1),
    (2,  "TRN-LLM",  "LLM Fine-Tuning, LoRA & Alignment Lab",         2,  "AI Bootcamp",          48, 2200, 2, 1),
    (3,  "TRN-RAG",  "Enterprise RAG & Hybrid Vector Search",         3,  "Instructor-Led",       32, 1500, 1, 1),
    (4,  "TRN-AGNT", "Building Autonomous Agentic AI Systems",        4,  "AI Bootcamp",          45, 2400, 2, 1),
    (5,  "TRN-EVAL", "LLM Evaluation, Guardrails & Red-Teaming",      5,  "Instructor-Led",       28, 1400, 1, 1),
    (6,  "TRN-GOV",  "NIST & EU AI Act Governance Certification",     6,  "External Certification",24, 1800, 2, 1),
    (7,  "TRN-MLO",  "Kubernetes MLOps & GPU Inference Scaling",      7,  "AI Bootcamp",          40, 2100, 2, 1),
    (8,  "TRN-CLD",  "Multi-Cloud AI Architect Certification Prep",   8,  "External Certification",36, 1900, 2, 1),
    (9,  "TRN-SPK",  "Modern Data Pipelines with Spark & dbt",        9,  "Instructor-Led",       32, 1300, 1, 1),
    (10, "TRN-SQL",  "High-Performance SQL & Lakehouse Modeling",     10, "Self-Paced",           20,  450, 1, 1),
    (11, "TRN-FS",   "Full-Stack AI App Engineering (React/TS)",      11, "Self-Paced",           30,  650, 1, 1),
    (12, "TRN-API",  "Low-Latency Microservices & AI Gateways",       12, "Instructor-Led",       28, 1100, 1, 1),
    (13, "TRN-QA",   "AI-Assisted Test Automation & CI/CD",           13, "Self-Paced",           24,  600, 1, 1),
    (14, "TRN-AGL",  "Agile Delivery for Probabilistic AI Projects",  14, "Instructor-Led",       20,  950, 2, 1),
    (15, "TRN-CST",  "Executive Communication for US Clients",        15, "Instructor-Led",       16, 1100, 2, 1),
    (16, "TRN-ARC",  "Enterprise AI Transformation Architecture",     16, "External Certification",32, 2600, 3, 1),
    (17, "TRN-LED",  "Manager Excellence & Coaching Workshop",        17, "Instructor-Led",       24, 1600, 4, 1),
    (18, "TRN-SLS",  "Consultative AI Value Selling for US Accounts", 18, "Instructor-Led",       20, 1400, 2, 1),
    (19, "TRN-HRB",  "People Analytics & AI Workforce Planning",      19, "External Certification",24, 1500, 2, 1),
    (20, "TRN-FIN",  "ITes Margin Optimization & Cloud FinOps",       20, "Self-Paced",           18,  700, 2, 1),
]

# Role -> required skills mapping by job_family
FAMILY_SKILLS = {
    "AI/ML Engineering":   [1, 2, 3, 4, 7],
    "Data & MLOps":        [1, 7, 8, 9, 10],
    "Software & Cloud":    [8, 11, 12, 13, 4],
    "Client Delivery":     [14, 15, 6, 16, 17],
    "Quality & AI Safety": [5, 6, 13, 1, 14],
    "Product & Strategy":  [16, 15, 3, 4, 6],
    "Commercial":          [18, 15, 16, 14],
    "People & HR":         [19, 17, 15, 10],
    "Corporate Ops":       [20, 10, 15, 6],
}

CLIENT_PROJECTS = [
    (1,  "PRJ-FIN01", "Meridian Bancorp",       "BFSI",         "NY", "Wealth Advisory GenAI Copilot",      "GenAI Copilot",         "2023-03-01", None,         18_500_000, 3, "Active"),
    (2,  "PRJ-FIN02", "Vanguardia Capital",     "BFSI",         "IL", "Autonomous Fraud Triage Agents",     "Agentic Automation",    "2024-01-15", None,         14_200_000, 3, "Active"),
    (3,  "PRJ-HLT01", "Aegis Health Systems",   "Healthcare",   "MA", "Clinical Notes RAG & Summarizer",    "RAG & Knowledge AI",    "2022-09-01", None,         16_000_000, 3, "Active"),
    (4,  "PRJ-HLT02", "Solstice BioPharma",     "Healthcare",   "NJ", "R&D Literature Discovery Platform",  "RAG & Knowledge AI",    "2021-06-01", "2025-12-31", 11_400_000, 2, "Completed"),
    (5,  "PRJ-RET01", "Northstar Retail Group", "Retail",       "TX", "Demand Forecasting & Pricing AI",    "Predictive Analytics",  "2019-04-01", None,         12_800_000, 2, "Active"),
    (6,  "PRJ-RET02", "Crestline Commerce",     "Retail",       "WA", "Omnichannel Shopping AI Assistant",  "GenAI Copilot",         "2024-05-01", None,          9_600_000, 3, "Active"),
    (7,  "PRJ-TEC01", "CloudForge SaaS Inc.",   "Tech/SaaS",    "CA", "Enterprise LLM Inference MLOps",     "MLOps Modernization",   "2023-01-10", None,         15_400_000, 3, "Active"),
    (8,  "PRJ-TEC02", "Stratos Cybersecurity",  "Tech/SaaS",    "CA", "SOC Autonomous Incident Copilot",    "Agentic Automation",    "2024-07-01", None,         13_100_000, 3, "Active"),
    (9,  "PRJ-MFG01", "Ironclad Industrials",   "Manufacturing","MI", "Predictive Maintenance Vision AI",   "Predictive Analytics",  "2018-08-01", None,         10_900_000, 2, "Active"),
    (10, "PRJ-TEL01", "Apex Telecom US",        "Telecom",      "TX", "Customer Care Voice & Chat GenAI",   "GenAI Copilot",         "2022-02-01", None,         17_300_000, 2, "Active"),
    (11, "PRJ-FIN03", "Liberty Mutual Trust",   "BFSI",         "NY", "Claims Underwriting AI Governance",  "AI Safety & Governance","2023-10-01", None,          8_900_000, 3, "Active"),
    (12, "PRJ-INS01", "Pacific Shield Insure",  "BFSI",         "CA", "Legacy Core to Cloud AI Migration",  "MLOps Modernization",   "2017-05-01", "2024-06-30", 14_000_000, 2, "Completed"),
    (13, "PRJ-HLT03", "MedCore Diagnostics",    "Healthcare",   "TX", "HIPAA-Safe AI Evaluation Harness",   "AI Safety & Governance","2025-02-01", None,          7_500_000, 3, "Ramping Up"),
    (14, "PRJ-LOG01", "TransAmerica Logistics", "Manufacturing","GA", "Supply Chain Route Optimization AI", "Predictive Analytics",  "2020-03-01", None,         11_200_000, 2, "Active"),
    (15, "PRJ-TEC03", "Helios Enterprise Apps", "Tech/SaaS",    "NY", "Multi-Agent ERP Workflow Suite",     "Agentic Automation",    "2025-04-01", None,         12_400_000, 3, "Ramping Up"),
]

APPRAISAL_CYCLES = [
    (2017, "FY2017 Annual MBO Cycle", "2017-01-01", "2017-12-31", 8.5,  "Cloud & Digital Delivery Foundation",     "Closed"),
    (2018, "FY2018 Annual MBO Cycle", "2018-01-01", "2018-12-31", 9.0,  "Data Platform & Analytics Expansion",     "Closed"),
    (2019, "FY2019 Annual MBO Cycle", "2019-01-01", "2019-12-31", 9.2,  "Applied ML & US Account Scaling",         "Closed"),
    (2020, "FY2020 Annual MBO Cycle", "2020-01-01", "2020-12-31", 5.5,  "Resilience & Remote Delivery Continuity", "Closed"),
    (2021, "FY2021 Annual MBO Cycle", "2021-01-01", "2021-12-31", 11.5, "Post-Pandemic AI Talent Acceleration",    "Closed"),
    (2022, "FY2022 Annual MBO Cycle", "2022-01-01", "2022-12-31", 10.5, "MLOps & Production AI Scaling",           "Closed"),
    (2023, "FY2023 Annual MBO Cycle", "2023-01-01", "2023-12-31", 9.5,  "Enterprise GenAI & LLM Pivot",            "Closed"),
    (2024, "FY2024 Annual MBO Cycle", "2024-01-01", "2024-12-31", 9.0,  "RAG Productionization & AI Safety",       "Closed"),
    (2025, "FY2025 Annual MBO Cycle", "2025-01-01", "2025-12-31", 8.8,  "Agentic AI Workflows for US Fortune 500", "Closed"),
    (2026, "FY2026 Annual MBO Cycle", "2026-01-01", "2026-12-31", 9.2,  "Autonomous AI Acceleration & Margin Lift","In Review"),
]

RATING_LABELS = {
    1: "Unsatisfactory",
    2: "Needs Improvement",
    3: "Meets Expectations",
    4: "Exceeds Expectations",
    5: "Outstanding",
}

MBO_TEMPLATES = {
    "AI Delivery & Billability": [
        ("Maintain >=90% billable utilization on US AI client sprint deliverables", "Utilization >= 90% & 0 SLA misses"),
        ("Deliver production AI milestones on schedule with <2% defect escape rate", "On-time milestone rate >= 95%"),
        ("Optimize cloud & GPU inference cost across assigned client workloads", "Reduce inference cost by 15%"),
    ],
    "GenAI & Technical Innovation": [
        ("Build reusable RAG / Agentic accelerator modules for client reuse", "2 reusable AI accelerators shipped"),
        ("Improve LLM evaluation accuracy & latency on production pipelines", "Eval F1 >= 0.88 & P95 < 1.2s"),
        ("Automate CI/CD, MLOps monitoring, or drift detection pipelines", "100% automated model eval coverage"),
    ],
    "US Client CSAT": [
        ("Achieve >=4.4/5.0 quarterly US client stakeholder CSAT rating", "Client CSAT >= 4.4 / 5.0"),
        ("Drive proactive AI roadmap demos and account expansion proposals", "2+ executive AI demos delivered"),
        ("Zero critical security, PII, or AI governance audit findings", "0 critical compliance findings"),
    ],
    "Upskilling & Certification": [
        ("Complete role-aligned GenAI / Cloud / MLOps certification or bootcamp", "1+ verified certification completed"),
        ("Close identified role skill gaps by >=1 proficiency level", "Skill proficiency lift >= +1"),
    ],
    "Leadership & Mentorship": [
        ("Mentor junior engineers and lead internal AI guild brown-bag sessions", "Mentor 2+ peers, 2 guild talks"),
        ("Improve team retention, code review velocity, and MBO calibration quality", "Team engagement >= 7.8 / 10"),
    ],
}

SOURCES_OF_HIRE = ["LinkedIn", "Employee Referral", "Executive Agency", "Campus / University", "Job Portal", "Direct AI Community"]
SOURCE_WEIGHTS = [0.34, 0.28, 0.14, 0.10, 0.09, 0.05]

EDUCATION_LEVELS = ["B.Tech / B.S.", "M.Tech / M.S.", "MBA", "Ph.D. (AI/CS)", "B.A. / B.Com"]
EDU_WEIGHTS = [0.54, 0.31, 0.08, 0.04, 0.03]


def sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    else:
        z = math.exp(x)
        return z / (1.0 + z)


def random_date_in_year(rng: np.random.Generator, year: int, max_month: int = 12, max_day: int = 28) -> date:
    start = date(year, 1, 1)
    end = date(year, max_month, max_day)
    if year == 2026 and end > ANCHOR_DATE:
        end = ANCHOR_DATE
    delta = (end - start).days
    return start + timedelta(days=int(rng.integers(0, max(1, delta + 1))))


def build_role_lookups():
    roles_by_id = {r[0]: r for r in JOB_ROLES}
    roles_by_dept = {}
    for r in JOB_ROLES:
        roles_by_dept.setdefault(r[7], []).append(r)
    loc_by_id = {l[0]: l for l in LOCATIONS}
    return roles_by_id, roles_by_dept, loc_by_id


def generate_database():
    t0 = time.time()
    rng = np.random.default_rng(SEED)
    roles_by_id, roles_by_dept, loc_by_id = build_role_lookups()
    dept_ids = [d[0] for d in DEPARTMENTS]
    loc_ids = [l[0] for l in LOCATIONS]

    print("1. Generating initial employee cohorts (2016-2025) & recruitment records...")

    # Pre-build role_required_skills
    role_req_skills = []
    role_req_skills_map = {}
    for r in JOB_ROLES:
        rid, _, _, fam, track, lvl = r[0], r[1], r[2], r[3], r[4], r[5]
        s_ids = FAMILY_SKILLS[fam]
        req_list = []
        for idx, sid in enumerate(s_ids):
            base_req = min(5, max(2, lvl + (1 if idx < 2 else 0)))
            if lvl >= 5 and sid == 17:
                base_req = 4
            is_mand = 1 if idx < 3 else 0
            role_req_skills.append((rid, sid, base_req, is_mand))
            req_list.append((sid, base_req, is_mand))
        role_req_skills_map[rid] = req_list

    # In-memory employee state dicts for 10-year step-by-step simulation
    employees_state = {}
    used_emails = set()

    # Containers for bulk SQLite inserts
    job_requisitions = []
    candidates_recruitment = []
    compensation_history = []
    payroll_ledger = []
    mbo_goals = []
    performance_appraisals = []
    training_enrollments = []
    internal_movements = []
    engagement_surveys = []
    attendance_leave_annual = []
    employee_project_allocations = []
    exit_records = []

    next_emp_id = 1
    next_req_id = 1
    next_cand_id = 1
    next_comp_id = 1
    next_payroll_id = 1
    next_goal_id = 1
    next_appr_id = 1
    next_enroll_id = 1
    next_move_id = 1
    next_survey_id = 1
    next_att_id = 1
    next_alloc_id = 1
    next_exit_id = 1

    # Helper to pick starting role in a department
    def pick_initial_role(dept_id: int, hire_year: int):
        cand_roles = roles_by_dept[dept_id]
        # Weight toward IC1/IC2/IC3, fewer direct M1/M2 hires
        weights = []
        for r in cand_roles:
            lvl = r[5]
            if lvl == 1:
                w = 0.28 if hire_year <= 2019 else 0.22
            elif lvl == 2:
                w = 0.36
            elif lvl == 3:
                w = 0.24 if hire_year <= 2019 else 0.30
            elif lvl == 4:
                w = 0.06
            elif lvl == 5:
                w = 0.05
            else:
                w = 0.015
            weights.append(w)
        weights = np.array(weights, dtype=float)
        weights /= weights.sum()
        idx = int(rng.choice(len(cand_roles), p=weights))
        return cand_roles[idx]

    # Helper to compute location-adjusted salary midpoint in USD
    def loc_adjusted_mid_usd(role_tuple, loc_id: int) -> float:
        col = loc_by_id[loc_id][6]
        return role_tuple[9] * col

    # Step A: Spawn all cohorts by hire_year (2016..2025)
    cohorts_by_year = {}
    for hire_year, count in COHORT_HIRES.items():
        cohorts_by_year[hire_year] = []
        for _ in range(count):
            emp_id = next_emp_id
            next_emp_id += 1

            dept_id = int(rng.choice(dept_ids, p=DEPT_WEIGHTS))
            role = pick_initial_role(dept_id, hire_year)
            role_id = role[0]
            job_level = role[5]

            # US client-facing roles lean more toward US hubs
            loc_w = LOC_WEIGHTS_CLIENT if dept_id in (5, 7, 8) else LOC_WEIGHTS_TECH
            loc_id = int(rng.choice(loc_ids, p=loc_w))
            loc = loc_by_id[loc_id]
            is_india = (loc[2] == "India")

            gender = str(rng.choice(["Female", "Male", "Non-Binary"], p=[0.34, 0.64, 0.02]))
            if is_india:
                fname = str(rng.choice(INDIA_FIRST_F if gender == "Female" else INDIA_FIRST_M))
                lname = str(rng.choice(INDIA_LAST))
            else:
                fname = str(rng.choice(US_FIRST_F if gender == "Female" else US_FIRST_M))
                lname = str(rng.choice(US_LAST))

            base_email = f"{fname.lower()}.{lname.lower()}".replace(" ", "")
            email = f"{base_email}.{emp_id}@aetheris-ai.com"
            used_emails.add(email)

            # Hire date within the cohort year (ensure >= 1y tenure for 2025 hires as of 2026-12-11)
            if hire_year == 2025:
                h_date = random_date_in_year(rng, 2025, max_month=12, max_day=8)
            elif hire_year == 2019:
                h_date = random_date_in_year(rng, 2019, max_month=12, max_day=8)
            else:
                h_date = random_date_in_year(rng, hire_year, max_month=12, max_day=20)

            # Age & prior experience realistic for level
            prior_exp = max(0.0, round(float(rng.normal(job_level * 2.4 - 1.2, 1.8)), 1))
            age_at_hire = int(np.clip(round(22 + prior_exp + rng.normal(1.0, 2.0)), 21, 56))
            birth_year = hire_year - age_at_hire
            b_date = date(birth_year, int(rng.integers(1, 13)), int(rng.integers(1, 28)))

            edu = str(rng.choice(EDUCATION_LEVELS, p=EDU_WEIGHTS))
            source = str(rng.choice(SOURCES_OF_HIRE, p=SOURCE_WEIGHTS))
            emp_type = "Full-Time" if rng.random() < 0.94 else "Contractor-to-Hire"
            work_mode = str(rng.choice(["Hybrid", "Remote", "Onsite"], p=[0.62, 0.28, 0.10]))

            # Initial compensation (compa-ratio around 0.90-1.08)
            mid_usd = loc_adjusted_mid_usd(role, loc_id)
            # Slight salary inflation adjustment for earlier years (2016 salaries ~25% lower than 2026 bands)
            year_deflator = 1.0 - 0.025 * (2026 - hire_year)
            init_compa = float(np.clip(rng.normal(0.97, 0.07), 0.80, 1.18))
            base_usd = round(mid_usd * year_deflator * init_compa, 2)
            local_base = round(base_usd * loc[5], 2)
            var_pct = round(float(np.clip(8.0 + job_level * 2.5 + rng.normal(0, 1.5), 5.0, 30.0)), 1)

            # Latent traits driving realistic causal simulation
            ability = float(rng.normal(0.0, 1.0))
            role_fit = float(np.clip(rng.beta(5.0, 1.6), 0.15, 0.99))  # ~12% have poor role_fit (<0.55)
            eng_base = float(np.clip(rng.normal(7.35, 0.95), 4.2, 9.4))
            comp_sens = float(np.clip(rng.normal(1.0, 0.25), 0.5, 1.6))

            # Initial skills
            emp_skills = {}
            for sid, req_lvl, _ in role_req_skills_map[role_id]:
                # ~35% chance of having a skill gap of 1-2 levels at hire
                gap = int(rng.choice([0, 0, 0, -1, -1, -2, 1], p=[0.42, 0.12, 0.06, 0.22, 0.06, 0.06, 0.06]))
                prof = int(np.clip(req_lvl + gap, 1, 5))
                emp_skills[sid] = [prof, h_date.isoformat(), 1 if (prof >= 4 and rng.random() < 0.45) else 0]
            # Add 1-2 adjacent skills
            adj_sids = rng.choice([s[0] for s in SKILLS if s[0] not in emp_skills], size=2, replace=False)
            for asid in adj_sids:
                emp_skills[int(asid)] = [int(rng.integers(1, 4)), h_date.isoformat(), 0]

            # Create Recruitment Requisition + Candidate record (1 hired + 0-2 rejected candidates)
            req_id = next_req_id
            next_req_id += 1
            ttf = int(np.clip(rng.normal(38 + job_level * 6, 14), 14, 120))
            open_d = h_date - timedelta(days=ttf + 15)
            close_d = h_date - timedelta(days=10)
            cph = round(float(np.clip(rng.normal(2800 if is_india else 7800, 900), 1200, 18000)), 2)
            req_type = "New Headcount" if rng.random() < 0.72 else "Backfill - Attrition"
            job_requisitions.append((
                req_id, f"REQ-{hire_year}-{req_id:05d}", role_id, dept_id, loc_id,
                open_d.isoformat(), close_d.isoformat(), "Filled", req_type,
                None, round(mid_usd * year_deflator, 2), ttf, cph
            ))

            # Hired candidate
            tech_score = round(float(np.clip(74 + ability * 10 + rng.normal(0, 5), 55, 99)), 1)
            int_score = round(float(np.clip(3.8 + ability * 0.45 + rng.normal(0, 0.3), 2.8, 5.0)), 2)
            cult_score = round(float(np.clip(3.9 + role_fit * 0.4 + rng.normal(0, 0.35), 2.5, 5.0)), 2)
            candidates_recruitment.append((
                next_cand_id, req_id, emp_id, f"{fname} {lname}", source,
                (open_d + timedelta(days=int(rng.integers(3, 18)))).isoformat(),
                tech_score, int_score, cult_score, 1, base_usd, 1, "Hired",
                int(np.clip(ttf - rng.integers(5, 15), 10, 95))
            ))
            next_cand_id += 1

            # 1 rejected/declined candidate for ~45% of reqs (keeps ATS table rich ~11.5k rows)
            if rng.random() < 0.45:
                r_stage = str(rng.choice(["Rejected - Technical", "Rejected - Culture", "Offer Declined", "Withdrawn"], p=[0.48, 0.22, 0.18, 0.12]))
                r_off_ext = 1 if r_stage == "Offer Declined" else 0
                r_off_sal = round(base_usd * float(rng.uniform(0.92, 1.04)), 2) if r_off_ext else None
                r_off_acc = 0 if r_off_ext else None
                rf = str(rng.choice(INDIA_FIRST_M + INDIA_FIRST_F if is_india else US_FIRST_M + US_FIRST_F))
                rl = str(rng.choice(INDIA_LAST if is_india else US_LAST))
                candidates_recruitment.append((
                    next_cand_id, req_id, None, f"{rf} {rl}",
                    str(rng.choice(SOURCES_OF_HIRE, p=SOURCE_WEIGHTS)),
                    (open_d + timedelta(days=int(rng.integers(2, 22)))).isoformat(),
                    round(float(np.clip(rng.normal(58 if r_stage == "Rejected - Technical" else 76, 10), 30, 96)), 1),
                    round(float(np.clip(rng.normal(2.7 if "Rejected" in r_stage else 3.9, 0.5), 1.5, 4.9)), 2),
                    round(float(np.clip(rng.normal(2.8 if r_stage == "Rejected - Culture" else 3.8, 0.5), 1.5, 4.9)), 2),
                    r_off_ext, r_off_sal, r_off_acc, r_stage, int(rng.integers(8, 55))
                ))
                next_cand_id += 1

            # Initial Compensation record
            compensation_history.append((
                next_comp_id, emp_id, h_date.isoformat(), hire_year, base_usd,
                loc[4], local_base, var_pct, 0.0,
                round(base_usd * 0.10, 2) if job_level >= 3 else 0.0,
                0.0, round(init_compa, 3), "Initial Hire"
            ))
            next_comp_id += 1

            emp = {
                "employee_id": emp_id,
                "employee_code": f"EMP{emp_id:06d}",
                "first_name": fname,
                "last_name": lname,
                "email": email,
                "gender": gender,
                "birth_date": b_date.isoformat(),
                "hire_date": h_date,
                "termination_date": None,
                "status": "Active",
                "department_id": dept_id,
                "location_id": loc_id,
                "job_role_id": role_id,
                "job_level": job_level,
                "manager_id": None,
                "employment_type": emp_type,
                "work_mode": work_mode,
                "education_level": edu,
                "prior_experience_years": prior_exp,
                "source_of_hire": source,
                "high_potential_flag": 0,
                "base_salary_usd": base_usd,
                "var_pct": var_pct,
                "compa_ratio": init_compa,
                "ability": ability,
                "role_fit": role_fit,
                "eng_base": eng_base,
                "comp_sens": comp_sens,
                "skills": emp_skills,
                "consec_low_ratings": 0,
                "last_rating": 3,
                "last_mbo": 80.0,
                "training_boost": 0.0,
                "pending_training_enroll_idx": None,
                "pending_move_idx": None,
                "last_appraisal_date": None,
                "last_hike_pct": 0.0,
                "last_hike_gap_pct": 0.0,
                "last_post_sat": eng_base,
                "last_post_hap": eng_base,
                "project_id": None,
            }
            employees_state[emp_id] = emp
            cohorts_by_year[hire_year].append(emp_id)

    # Assign realistic reporting hierarchy (manager_id) within departments
    print("2. Assigning organizational hierarchy (managers)...")
    mgr_pool_by_dept = {}
    for emp in employees_state.values():
        if emp["job_level"] >= 4 and emp["hire_date"].year <= 2018:
            mgr_pool_by_dept.setdefault(emp["department_id"], []).append(emp["employee_id"])
    # Fallback if any dept has few managers
    for d in dept_ids:
        if len(mgr_pool_by_dept.get(d, [])) < 5:
            cands = [e["employee_id"] for e in employees_state.values() if e["department_id"] == d and e["job_level"] >= 3]
            mgr_pool_by_dept[d] = cands[:20]

    for emp in employees_state.values():
        pool = [m for m in mgr_pool_by_dept[emp["department_id"]] if m != emp["employee_id"]]
        if emp["job_level"] >= 6:
            # Top directors report to CEO/none or another lvl 6
            emp["manager_id"] = None
        elif pool:
            emp["manager_id"] = int(rng.choice(pool))

    # -------------------------------------------------------------------------
    # Step B: Year-by-year causal HRIS & PMS simulation (2016 -> 2026)
    # -------------------------------------------------------------------------
    print("3. Running 10-year causal HRIS/PMS simulation (2016-2026)...")

    active_ids = set()
    cycle_pool_map = {c[0]: c[4] for c in APPRAISAL_CYCLES}

    for year in range(2016, 2027):
        # Add new hires for this year
        for eid in cohorts_by_year.get(year, []):
            active_ids.add(eid)

        # Available client projects active in this year
        yr_projects = [
            p for p in CLIENT_PROJECTS
            if int(p[7][:4]) <= year and (p[8] is None or int(p[8][:4]) >= year)
        ]
        if not yr_projects:
            yr_projects = [CLIENT_PROJECTS[4], CLIENT_PROJECTS[8], CLIENT_PROJECTS[11]]

        # Annual summary or monthly payroll for active employees in this year
        # Also simulate attendance, project allocation, MBO, appraisal, engagement, training, mobility, exits
        to_exit_this_year = []
        year_deflator = 1.0 - 0.025 * (2026 - year)

        for eid in sorted(active_ids):
            emp = employees_state[eid]
            loc = loc_by_id[emp["location_id"]]
            role = roles_by_id[emp["job_role_id"]]
            is_india = (loc[2] == "India")
            is_billable_dept = (DEPARTMENTS[emp["department_id"] - 1][5] == 1)

            # Fraction of year employed (for pro-rata payroll in hire year)
            if emp["hire_date"].year == year:
                months_worked = max(1, 13 - emp["hire_date"].month)
            else:
                months_worked = 12

            # --- 1. Project Allocation ---
            if is_billable_dept and year >= 2017:
                if emp["project_id"] is None or rng.random() < 0.25:
                    proj = yr_projects[int(rng.integers(0, len(yr_projects)))]
                    emp["project_id"] = proj[0]
                alloc_pct = float(np.clip(rng.normal(88 if emp["job_level"] <= 3 else 65, 10), 40, 100))
                csat = round(float(np.clip(3.8 + emp["ability"] * 0.35 + emp["role_fit"] * 0.4 + rng.normal(0, 0.35), 2.0, 5.0)), 2)
                employee_project_allocations.append((
                    next_alloc_id, eid, emp["project_id"], year, round(alloc_pct, 1),
                    1 if role[12] > 0 else 0, csat, role[2]
                ))
                next_alloc_id += 1
            else:
                alloc_pct = 75.0

            # --- 2. Attendance, Leave & Burnout (2017-2026) ---
            if year >= 2017:
                # US client overlap creates higher weekly hours for some India delivery / critical AI roles
                base_hrs = 43.5 if (is_india and role[11] == 1) else 41.2
                avg_wk_hrs = round(float(np.clip(rng.normal(base_hrs, 4.8), 35.0, 62.0)), 1)
                ot_hrs = round(max(0.0, (avg_wk_hrs - 40.0) * 48.0 * (months_worked / 12.0)), 1)
                pto_days = round(float(np.clip(rng.normal(14.0 if is_india else 16.0, 4.5), 2.0, 28.0)) * (months_worked / 12.0), 1)
                sick_days = round(float(np.clip(rng.exponential(3.2), 0.0, 18.0)) * (months_worked / 12.0), 1)
                unplanned = int(np.clip(rng.poisson(1.4), 0, 10))
                util_pct = round(float(np.clip(alloc_pct + rng.normal(0, 4.5), 45.0, 105.0)), 1)
                burnout = round(float(np.clip(
                    0.18 + max(0.0, (avg_wk_hrs - 42.0) * 0.038)
                    + max(0.0, (util_pct - 88.0) * 0.012)
                    - (pto_days / 60.0)
                    + rng.normal(0, 0.06),
                    0.02, 0.98
                )), 3)
                attendance_leave_annual.append((
                    next_att_id, eid, year, int(252 * months_worked / 12.0),
                    pto_days, sick_days, unplanned, avg_wk_hrs, ot_hrs, util_pct, burnout
                ))
                next_att_id += 1
            else:
                avg_wk_hrs, ot_hrs, util_pct, burnout = 42.0, 40.0, 82.0, 0.25

            # --- 3. Mid-Year Pulse Survey (2017-2026) ---
            # Skip appraisal/surveys for employees hired in Q4 of the current year
            eligible_for_cycle = (year >= 2017) and (emp["hire_date"] <= date(year, 8, 31))

            if eligible_for_cycle:
                mgr_support = round(float(np.clip(rng.normal(7.2, 1.3), 2.0, 10.0)), 2)
                wlb_score = round(float(np.clip(8.6 - burnout * 4.5 + rng.normal(0, 0.65), 1.5, 10.0)), 2)
                comp_fair_mid = round(float(np.clip(6.8 + (emp["compa_ratio"] - 0.98) * 9.0 + rng.normal(0, 0.75), 1.5, 10.0)), 2)
                growth_mid = round(float(np.clip(6.6 + emp["role_fit"] * 1.4 + rng.normal(0, 0.8), 1.5, 10.0)), 2)
                mid_sat = round(float(np.clip(
                    0.42 * emp["eng_base"] + 0.18 * mgr_support + 0.18 * wlb_score
                    + 0.12 * comp_fair_mid + 0.10 * growth_mid + rng.normal(0, 0.45),
                    1.5, 9.9
                )), 2)
                mid_hap = round(float(np.clip(0.55 * mid_sat + 0.30 * wlb_score + 0.15 * mgr_support + rng.normal(0, 0.4), 1.5, 9.9)), 2)
                mid_eng = round(float(np.clip(0.50 * mid_sat + 0.30 * growth_mid + 0.20 * (emp["role_fit"] * 10.0) + rng.normal(0, 0.4), 1.5, 9.9)), 2)
                enps_mid = "Promoter" if mid_sat >= 8.0 else ("Passive" if mid_sat >= 6.0 else "Detractor")
                engagement_surveys.append((
                    next_survey_id, eid, year, "Mid-Year Pulse", f"{year}-06-20",
                    mid_sat, mid_hap, mid_eng, comp_fair_mid, mgr_support, growth_mid, wlb_score,
                    enps_mid, None
                ))
                next_survey_id += 1

                # --- 4. MBO Goals & Annual Performance Appraisal ---
                # Compute skill match ratio for current role
                req_skills = role_req_skills_map[emp["job_role_id"]]
                gaps = 0
                for sid, req_lvl, _ in req_skills:
                    cur_lvl = emp["skills"].get(sid, [0])[0]
                    if cur_lvl < req_lvl:
                        gaps += (req_lvl - cur_lvl)
                skill_penalty = gaps * 3.8

                # Underlying MBO performance score (0..115)
                raw_mbo = (
                    79.0
                    + emp["ability"] * 9.5
                    + (emp["role_fit"] - 0.72) * 24.0
                    - skill_penalty
                    + emp["training_boost"]
                    - max(0.0, (burnout - 0.65) * 14.0)
                    + rng.normal(0, 5.2)
                )
                # Backfill observed lift onto last year's completed training enrollment if present
                if emp["pending_training_enroll_idx"] is not None:
                    t_idx = emp["pending_training_enroll_idx"]
                    old_t = training_enrollments[t_idx]
                    lift = round(float(raw_mbo - emp["last_mbo"]), 2)
                    training_enrollments[t_idx] = old_t[:-1] + (lift,)
                    emp["pending_training_enroll_idx"] = None
                emp["training_boost"] *= 0.4  # decays over time as baseline rises

                # Generate 4 MBO goals summing to 100% weight
                weights = [35.0, 25.0, 20.0, 20.0]
                cats = [
                    "AI Delivery & Billability",
                    "GenAI & Technical Innovation" if is_billable_dept else "US Client CSAT",
                    "US Client CSAT" if emp["job_level"] <= 3 else "Leadership & Mentorship",
                    "Upskilling & Certification",
                ]
                weighted_sum = 0.0
                for g_i in range(4):
                    cat = cats[g_i]
                    tmpl_list = MBO_TEMPLATES[cat]
                    g_title, g_metric = tmpl_list[int(rng.integers(0, len(tmpl_list)))]
                    ach = round(float(np.clip(raw_mbo + rng.normal(0, 7.5), 28.0, 130.0)), 1)
                    weighted_sum += ach * (weights[g_i] / 100.0)
                    mgr_g_rat = round(float(np.clip(1.0 + (ach - 45.0) / 18.0, 1.0, 5.0)), 2)
                    self_g_rat = round(float(np.clip(mgr_g_rat + rng.normal(0.38, 0.35), 1.0, 5.0)), 2)
                    g_stat = "Exceeded" if ach >= 102 else ("Met" if ach >= 80 else ("Partially Met" if ach >= 62 else "Missed"))
                    mbo_goals.append((
                        next_goal_id, eid, year, cat, g_title, weights[g_i],
                        g_metric, ach, self_g_rat, mgr_g_rat, g_stat
                    ))
                    next_goal_id += 1

                weighted_mbo = round(weighted_sum, 2)
                comp_score = round(float(np.clip(1.0 + (weighted_mbo - 42.0) / 18.5 + rng.normal(0, 0.25), 1.0, 5.0)), 2)

                # Bell-curve calibrated overall rating 1..5
                if weighted_mbo < 58.0:
                    overall_rating = 1
                elif weighted_mbo < 70.0:
                    overall_rating = 2
                elif weighted_mbo < 88.5:
                    overall_rating = 3
                elif weighted_mbo < 100.5:
                    overall_rating = 4
                else:
                    overall_rating = 5

                # Backfill post_move_rating if employee had a lateral move/promotion last year
                if emp["pending_move_idx"] is not None:
                    m_idx = emp["pending_move_idx"]
                    old_m = internal_movements[m_idx]
                    internal_movements[m_idx] = old_m[:12] + (overall_rating,) + old_m[13:]
                    emp["pending_move_idx"] = None

                self_rating = round(float(np.clip(overall_rating + rng.normal(0.42, 0.45), 1.0, 5.0)), 2)
                rating_gap = round(overall_rating - self_rating, 2)

                # Track consecutive low ratings & HiPo flag
                if overall_rating <= 2:
                    emp["consec_low_ratings"] += 1
                else:
                    emp["consec_low_ratings"] = 0
                if overall_rating >= 4 and emp["ability"] > 0.7:
                    emp["high_potential_flag"] = 1

                # Hike Expectations vs System Recommendation vs Final Actual Hike
                pool_pct = cycle_pool_map[year]
                region_mult = 1.18 if is_india else 0.62
                # Employee expects hike based on self_rating + market gap
                exp_hike = round(float(np.clip(
                    (pool_pct * region_mult) * (0.55 + 0.22 * self_rating)
                    + max(0.0, (1.02 - emp["compa_ratio"]) * 24.0)
                    + rng.normal(0.8, 1.5),
                    2.0, 28.0
                )), 2)

                # Recommended hike based on actual rating & compa_ratio
                rating_hike_mult = {1: 0.0, 2: 0.35, 3: 0.95, 4: 1.42, 5: 1.85}[overall_rating]
                rec_hike = round(float(np.clip(
                    (pool_pct * region_mult) * rating_hike_mult
                    + (1.0 - emp["compa_ratio"]) * 10.0,
                    0.0, 26.0
                )), 2)

                # Actual hike has budget variance (sometimes squeezed below recommended, sometimes retention bump)
                budget_shock = rng.normal(-0.6, 1.8) if overall_rating >= 3 else rng.normal(-0.3, 0.7)
                actual_hike = round(float(np.clip(rec_hike + budget_shock, 0.0, 28.0)), 2)
                if overall_rating == 1:
                    actual_hike = 0.0
                hike_gap = round(actual_hike - exp_hike, 2)

                # Promotion logic
                promo_rec = 1 if (overall_rating >= 4 and emp["job_level"] < 6 and rng.random() < 0.32) else 0
                promo_granted = 1 if (promo_rec == 1 and rng.random() < 0.62) else 0
                if promo_granted:
                    actual_hike = round(min(30.0, actual_hike + (5.5 if is_india else 3.5)), 2)
                    hike_gap = round(actual_hike - exp_hike, 2)

                pip_flag = 1 if (overall_rating == 1 or (overall_rating == 2 and emp["consec_low_ratings"] >= 2)) else 0

                # PMS Action Recommendation
                if overall_rating >= 4:
                    pms_action = "Fast-Track / Retain"
                elif overall_rating == 3:
                    pms_action = "Targeted Upskilling" if gaps >= 2 else "Standard Progression"
                elif overall_rating == 2:
                    pms_action = "Lateral Move Candidate" if emp["role_fit"] < 0.58 else "Targeted Upskilling"
                else:
                    pms_action = "PIP / Backfill Watch"

                performance_appraisals.append((
                    next_appr_id, eid, year, emp["manager_id"],
                    weighted_mbo, comp_score, self_rating, overall_rating,
                    RATING_LABELS[overall_rating], rating_gap,
                    exp_hike, rec_hike, actual_hike, hike_gap,
                    promo_rec, promo_granted, pip_flag, pms_action
                ))
                next_appr_id += 1

                # Apply compensation update effective Jan 1 next year (recorded under cycle_year)
                new_base = round(emp["base_salary_usd"] * (1.0 + actual_hike / 100.0), 2)
                bonus_mult = {1: 0.0, 2: 0.5, 3: 1.0, 4: 1.25, 5: 1.55}[overall_rating]
                actual_bonus = round(emp["base_salary_usd"] * (emp["var_pct"] / 100.0) * bonus_mult, 2)
                eq_grant = round(new_base * (0.14 if overall_rating >= 4 else 0.06), 2) if emp["job_level"] >= 3 else 0.0
                new_role_id = emp["job_role_id"]
                new_level = emp["job_level"]

                # If promoted, move to next level role in same department if available
                if promo_granted:
                    higher_roles = [r for r in roles_by_dept[emp["department_id"]] if r[5] == emp["job_level"] + 1]
                    if higher_roles:
                        target_r = higher_roles[0]
                        internal_movements.append((
                            next_move_id, eid, f"{year}-12-15", year, "Promotion",
                            emp["job_role_id"], target_r[0], emp["department_id"], emp["department_id"],
                            emp["job_level"], target_r[5], overall_rating, None,
                            f"Annual appraisal promotion (Rating {overall_rating}, MBO {weighted_mbo}%)"
                        ))
                        emp["pending_move_idx"] = len(internal_movements) - 1
                        next_move_id += 1
                        new_role_id = target_r[0]
                        new_level = target_r[5]
                        emp["job_role_id"] = new_role_id
                        emp["job_level"] = new_level

                new_mid = loc_adjusted_mid_usd(roles_by_id[new_role_id], emp["location_id"]) * year_deflator
                new_compa = round(new_base / max(1.0, new_mid), 3)
                emp["base_salary_usd"] = new_base
                emp["compa_ratio"] = new_compa

                compensation_history.append((
                    next_comp_id, eid, f"{year}-12-15", year, new_base,
                    loc[4], round(new_base * loc[5], 2), emp["var_pct"], actual_bonus, eq_grant,
                    actual_hike, new_compa, "Promotion" if promo_granted else "Annual Appraisal"
                ))
                next_comp_id += 1

                # --- 5. Post-Appraisal Satisfaction, Happiness & Engagement Survey ---
                # Strongly causal on hike_gap, rating_gap, promo passed-over, PIP, compa_ratio!
                hike_effect = hike_gap * (0.24 if is_india else 0.38) * emp["comp_sens"]
                rating_effect = rating_gap * 0.72
                promo_effect = 0.85 if promo_granted else (-1.25 if (promo_rec == 1 and promo_granted == 0) else 0.0)
                pip_effect = -1.35 if pip_flag else 0.0
                comp_fair_post = round(float(np.clip(comp_fair_mid + hike_effect * 1.15 + rng.normal(0, 0.45), 1.0, 10.0)), 2)
                growth_post = round(float(np.clip(growth_mid + promo_effect * 0.9 + (0.45 if overall_rating >= 4 else -0.35 if overall_rating <= 2 else 0.0) + rng.normal(0, 0.45), 1.0, 10.0)), 2)

                sat_delta = round(float(
                    0.55 * hike_effect + 0.55 * rating_effect + 0.65 * promo_effect + 0.65 * pip_effect + rng.normal(0, 0.42)
                ), 2)
                post_sat = round(float(np.clip(mid_sat + sat_delta, 1.0, 10.0)), 2)
                actual_delta = round(post_sat - mid_sat, 2)
                post_hap = round(float(np.clip(0.60 * post_sat + 0.25 * wlb_score + 0.15 * comp_fair_post + rng.normal(0, 0.35), 1.0, 10.0)), 2)
                post_eng = round(float(np.clip(0.55 * post_sat + 0.28 * growth_post + 0.17 * mgr_support + rng.normal(0, 0.35), 1.0, 10.0)), 2)
                enps_post = "Promoter" if post_sat >= 8.0 else ("Passive" if post_sat >= 6.0 else "Detractor")

                engagement_surveys.append((
                    next_survey_id, eid, year, "Post-Appraisal Survey", f"{year}-12-22",
                    post_sat, post_hap, post_eng, comp_fair_post, mgr_support, growth_post, wlb_score,
                    enps_post, actual_delta
                ))
                next_survey_id += 1

                emp["last_rating"] = overall_rating
                emp["last_mbo"] = weighted_mbo
                emp["last_appraisal_date"] = date(year, 12, 15)
                emp["last_hike_pct"] = actual_hike
                emp["last_hike_gap_pct"] = hike_gap
                emp["last_post_sat"] = post_sat
                emp["last_post_hap"] = post_hap

                # --- 6. LMS Training Recommendations & Enrollments ---
                # Trigger training when employee has skill gaps or rating <= 3 (or self-enrolled)
                gap_sids = [sid for sid, req_lvl, _ in req_skills if emp["skills"].get(sid, [0])[0] < req_lvl]
                enroll_prob = 0.58 if (gap_sids and overall_rating <= 3) else (0.28 if gap_sids else 0.14)
                if rng.random() < enroll_prob:
                    target_sid = int(rng.choice(gap_sids)) if gap_sids else int(rng.choice([s[0] for s in SKILLS]))
                    prog = TRAINING_PROGRAMS[target_sid - 1]  # 1:1 skill_id -> program_id
                    e_source = "PMS Recommended" if (gap_sids and overall_rating <= 3) else str(rng.choice(["Self-Enrolled", "Manager Assigned", "Mandatory Compliance"], p=[0.50, 0.35, 0.15]))
                    e_date = random_date_in_year(rng, year, max_month=10, max_day=20)
                    # Completion rate ~78%
                    if year == 2026 and e_date.month >= 9:
                        t_status = "In Progress"
                        c_date = None
                    else:
                        t_status = str(rng.choice(["Completed", "Dropped"], p=[0.82, 0.18]))
                        c_date = (e_date + timedelta(days=int(rng.integers(14, 60)))).isoformat() if t_status == "Completed" else None
                    pre_sc = round(float(np.clip(rng.normal(54, 12), 20, 88)), 1)
                    post_sc = round(float(np.clip(pre_sc + rng.normal(24, 7), 45, 99)), 1) if t_status == "Completed" else None

                    training_enrollments.append((
                        next_enroll_id, eid, prog[0], year, e_date.isoformat(), c_date,
                        e_source, t_status, pre_sc, post_sc, None
                    ))
                    if t_status == "Completed":
                        # Raise skill proficiency & add next-cycle MBO lift!
                        cur_p = emp["skills"].get(target_sid, [1, e_date.isoformat(), 0])[0]
                        emp["skills"][target_sid] = [min(5, cur_p + 1), c_date, 1 if prog[4] == "External Certification" else 0]
                        emp["training_boost"] = float(rng.uniform(3.2, 6.8))
                        emp["pending_training_enroll_idx"] = len(training_enrollments) - 1
                    next_enroll_id += 1

                # --- 7. Lateral Movement Rescue for Underperformers (or Skill Fit Move) ---
                if not promo_granted and year < 2026:
                    if overall_rating <= 2 and emp["role_fit"] < 0.58 and rng.random() < 0.38:
                        # Lateral Move - Performance Rescue to another same-level role!
                        same_lvl_roles = [r for r in JOB_ROLES if r[5] == emp["job_level"] and r[0] != emp["job_role_id"]]
                        if same_lvl_roles:
                            new_r = same_lvl_roles[int(rng.integers(0, len(same_lvl_roles)))]
                            internal_movements.append((
                                next_move_id, eid, f"{year}-12-20", year, "Lateral Move - Performance Rescue",
                                emp["job_role_id"], new_r[0], emp["department_id"], new_r[7],
                                emp["job_level"], new_r[5], overall_rating, None,
                                "Low role-fit underperformance; PMS recommended lateral transfer to better-aligned AI/delivery role"
                            ))
                            emp["pending_move_idx"] = len(internal_movements) - 1
                            next_move_id += 1
                            emp["job_role_id"] = new_r[0]
                            emp["department_id"] = new_r[7]
                            emp["role_fit"] = float(np.clip(emp["role_fit"] + rng.uniform(0.32, 0.48), 0.78, 0.96))
                            emp["consec_low_ratings"] = 0
                            # Align skills to the better-fitting target role (reason for the skill-fit rescue)
                            for sid, req_lvl, _ in role_req_skills_map[new_r[0]]:
                                cur_p = emp["skills"].get(sid, [0])[0]
                                emp["skills"][sid] = [max(cur_p, req_lvl), f"{year}-12-20", 0]
                    elif overall_rating >= 3 and rng.random() < 0.035:
                        # Voluntary/Skill-Fit Lateral Move
                        same_lvl_roles = [r for r in JOB_ROLES if r[5] == emp["job_level"] and r[0] != emp["job_role_id"]]
                        if same_lvl_roles:
                            new_r = same_lvl_roles[int(rng.integers(0, len(same_lvl_roles)))]
                            m_type = "Lateral Move - Skill Fit" if rng.random() < 0.65 else "Department Transfer"
                            internal_movements.append((
                                next_move_id, eid, f"{year}-09-01", year, m_type,
                                emp["job_role_id"], new_r[0], emp["department_id"], new_r[7],
                                emp["job_level"], new_r[5], overall_rating, None,
                                "Cross-functional AI acceleration mobility"
                            ))
                            emp["pending_move_idx"] = len(internal_movements) - 1
                            next_move_id += 1
                            emp["job_role_id"] = new_r[0]
                            emp["department_id"] = new_r[7]

                # --- 8. Exit Risk Simulation (exits occurring in the next 12 months, up to 2026-12-10) ---
                # Calibrated so 2016-2019 cohort retains ~69% (~3,850) and 2022-2025 cohort retains ~75% (~1,650)
                if year <= 2025:
                    is_core_cohort = (emp["hire_date"].year <= 2019)
                    base_intercept = -4.65 if is_core_cohort else -3.60

                    # Logistic voluntary exit logit driven strongly by post-appraisal satisfaction, happiness, hike_gap, burnout!
                    vol_logit = (
                        base_intercept
                        + (5.8 - post_sat) * 0.65
                        + (5.8 - post_hap) * 0.35
                        + max(0.0, -hike_gap) * 0.14
                        + max(0.0, 0.94 - emp["compa_ratio"]) * 3.8
                        + max(0.0, burnout - 0.58) * 2.0
                        + (0.70 if (promo_rec == 1 and promo_granted == 0) else 0.0)
                    )
                    p_vol = sigmoid(vol_logit)

                    # Involuntary exit driven by consecutive poor ratings / PIP
                    p_invol = 0.0
                    if pip_flag == 1:
                        p_invol = 0.17 if overall_rating == 1 else 0.09
                    elif overall_rating == 2 and emp["consec_low_ratings"] >= 2:
                        p_invol = 0.05

                    u = rng.random()
                    if u < p_invol:
                        to_exit_this_year.append((eid, "Involuntary - Performance", year + 1))
                    elif u < (p_invol + p_vol):
                        to_exit_this_year.append((eid, "Voluntary", year + 1))
                    elif rng.random() < 0.0018:
                        to_exit_this_year.append((eid, "Involuntary - Restructuring", year + 1))

            # --- 9. Payroll Ledger ---
            # Annual Summary for 2016-2024; Granular Monthly runs for 2025-2026
            tax_rate = 0.24 if is_india else 0.28
            ben_rate = 0.12 if is_india else 0.18
            if year <= 2024:
                gross = round(emp["base_salary_usd"] * (months_worked / 12.0), 2)
                b_pay = round(emp["base_salary_usd"] * (emp["var_pct"] / 100.0) * (months_worked / 12.0), 2) if year >= 2017 else 0.0
                ot_pay = round((emp["base_salary_usd"] / 2080.0) * ot_hrs * 0.5, 2) if emp["job_level"] <= 2 else 0.0
                ben_usd = round(gross * ben_rate, 2)
                tax_usd = round((gross + b_pay + ot_pay) * tax_rate, 2)
                net_usd = round((gross + b_pay + ot_pay) - tax_usd, 2)
                payroll_ledger.append((
                    next_payroll_id, eid, "Annual Summary", year, None,
                    gross, b_pay, ot_pay, ben_usd, tax_usd, net_usd, loc[4]
                ))
                next_payroll_id += 1
            else:
                start_m = emp["hire_date"].month if emp["hire_date"].year == year else 1
                end_m = 12
                m_gross = round(emp["base_salary_usd"] / 12.0, 2)
                for m in range(start_m, end_m + 1):
                    b_pay = round(emp["base_salary_usd"] * (emp["var_pct"] / 100.0), 2) if m == 12 else 0.0
                    ot_pay = round(((emp["base_salary_usd"] / 2080.0) * (ot_hrs / 12.0) * 0.5), 2) if emp["job_level"] <= 2 else 0.0
                    ben_usd = round(m_gross * ben_rate, 2)
                    tax_usd = round((m_gross + b_pay + ot_pay) * tax_rate, 2)
                    net_usd = round((m_gross + b_pay + ot_pay) - tax_usd, 2)
                    payroll_ledger.append((
                        next_payroll_id, eid, "Monthly", year, m,
                        m_gross, b_pay, ot_pay, ben_usd, tax_usd, net_usd, loc[4]
                    ))
                    next_payroll_id += 1

        # Process exits occurring in year+1 (post-appraisal wave: Q1-Q3 heavy!)
        for eid, ex_type, ex_year in to_exit_this_year:
            emp = employees_state[eid]
            # Resignation date skewed to 15-240 days after Dec 15 appraisal
            days_after = int(np.clip(rng.gamma(2.2, 55.0), 14, 345))
            res_date = date(year, 12, 15) + timedelta(days=days_after)
            if res_date > ANCHOR_DATE - timedelta(days=15):
                res_date = ANCHOR_DATE - timedelta(days=int(rng.integers(15, 45)))
            notice = 30 if loc_by_id[emp["location_id"]][2] == "USA" else 60
            lwd = min(ANCHOR_DATE - timedelta(days=1), res_date + timedelta(days=notice))

            emp["status"] = "Exited"
            emp["termination_date"] = lwd
            active_ids.discard(eid)

            # Determine primary exit reason causally
            if ex_type == "Involuntary - Performance":
                reason = "Performance Termination / Failed PIP"
                regrettable = 0
                rehire = 0
                sentiment = round(float(np.clip(rng.normal(-0.62, 0.22), -1.0, 0.1)), 2)
            elif ex_type == "Involuntary - Restructuring":
                reason = "Role Redundancy / Account Sunset"
                regrettable = 0
                rehire = 1
                sentiment = round(float(np.clip(rng.normal(-0.35, 0.25), -0.9, 0.3)), 2)
            else:
                # Voluntary exit reason aligned with actual drivers
                if emp["last_hike_gap_pct"] < -2.5 or emp["compa_ratio"] < 0.92:
                    reason = str(rng.choice(["Compensation / Low Hike", "Better AI Role / External Offer"], p=[0.65, 0.35]))
                elif emp["last_post_sat"] < 5.5:
                    reason = str(rng.choice(["Dissatisfied with Appraisal", "Manager Issues", "Lack of Career Growth"], p=[0.50, 0.25, 0.25]))
                else:
                    reason = str(rng.choice(["Better AI Role / External Offer", "Burnout / US Client Hours", "Personal / Relocation", "Lack of Career Growth"], p=[0.42, 0.24, 0.18, 0.16]))
                regrettable = 1 if emp["last_rating"] >= 3 else 0
                rehire = 1 if emp["last_rating"] >= 3 else 0
                sentiment = round(float(np.clip((emp["last_post_sat"] - 5.5) / 5.0 + rng.normal(0, 0.2), -1.0, 0.85)), 2)

            # Create a Backfill Requisition for ~75% of exits
            repl_req_id = None
            if rng.random() < 0.75:
                repl_req_id = next_req_id
                next_req_id += 1
                b_type = "Backfill - Performance" if ex_type == "Involuntary - Performance" else "Backfill - Attrition"
                b_status = "Open" if res_date >= date(2026, 10, 1) else "Filled"
                b_ttf = None if b_status == "Open" else int(np.clip(rng.normal(42, 14), 15, 110))
                b_close = None if b_status == "Open" else (res_date + timedelta(days=b_ttf)).isoformat()
                role_t = roles_by_id[emp["job_role_id"]]
                b_mid = round(loc_adjusted_mid_usd(role_t, emp["location_id"]), 2)
                b_cph = round(float(rng.uniform(2500, 9500)), 2)
                job_requisitions.append((
                    repl_req_id, f"REQ-{res_date.year}-{repl_req_id:05d}",
                    emp["job_role_id"], emp["department_id"], emp["location_id"],
                    res_date.isoformat(), b_close, b_status, b_type,
                    emp["manager_id"], b_mid, b_ttf, b_cph
                ))

            exit_records.append((
                next_exit_id, eid, res_date.isoformat(), lwd.isoformat(),
                ex_type, reason, regrettable, days_after,
                emp["last_rating"], emp["last_hike_pct"], emp["last_hike_gap_pct"],
                emp["last_post_sat"], emp["last_post_hap"], rehire, repl_req_id, sentiment
            ))
            next_exit_id += 1

    # Prepare final employees & employee_skills rows
    employees_rows = []
    employee_skills_rows = []
    for eid in sorted(employees_state.keys()):
        e = employees_state[eid]
        end_ref = e["termination_date"] if e["termination_date"] is not None else ANCHOR_DATE
        tenure_yrs = round((end_ref - e["hire_date"]).days / 365.25, 2)
        employees_rows.append((
            e["employee_id"], e["employee_code"], e["first_name"], e["last_name"], e["email"],
            e["gender"], e["birth_date"], e["hire_date"].isoformat(),
            e["termination_date"].isoformat() if e["termination_date"] else None,
            e["status"], e["department_id"], e["location_id"], e["job_role_id"], e["job_level"],
            e["manager_id"], e["employment_type"], e["work_mode"], e["education_level"],
            e["prior_experience_years"], e["source_of_hire"], e["high_potential_flag"], tenure_yrs
        ))
        for sid, (prof, assessed_d, cert_flag) in e["skills"].items():
            employee_skills_rows.append((eid, sid, prof, assessed_d, cert_flag))

    # -------------------------------------------------------------------------
    # Step C: Write to SQLite Database
    # -------------------------------------------------------------------------
    print(f"4. Writing relational database to {DB_PATH}...")
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("PRAGMA synchronous = OFF;")
    cur.execute("PRAGMA journal_mode = MEMORY;")
    cur.execute("PRAGMA foreign_keys = OFF;")

    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())

    # Disable FK checks during bulk load (employees.manager_id self-references out of ID order)
    cur.execute("PRAGMA foreign_keys = OFF;")

    # Bulk insert all 22 tables
    inserts = [
        ("departments",                 DEPARTMENTS),
        ("locations",                   LOCATIONS),
        ("job_roles",                   JOB_ROLES),
        ("employees",                   employees_rows),
        ("client_projects",             CLIENT_PROJECTS),
        ("employee_project_allocations",employee_project_allocations),
        ("job_requisitions",            job_requisitions),
        ("candidates_recruitment",      candidates_recruitment),
        ("compensation_history",        compensation_history),
        ("payroll_ledger",              payroll_ledger),
        ("appraisal_cycles",            APPRAISAL_CYCLES),
        ("mbo_goals",                   mbo_goals),
        ("performance_appraisals",      performance_appraisals),
        ("skills_catalog",              SKILLS),
        ("role_required_skills",        role_req_skills),
        ("employee_skills",             employee_skills_rows),
        ("training_programs",           TRAINING_PROGRAMS),
        ("training_enrollments",        training_enrollments),
        ("internal_movements",          internal_movements),
        ("engagement_surveys",          engagement_surveys),
        ("attendance_leave_annual",     attendance_leave_annual),
        ("exit_records",                exit_records),
    ]

    for tbl, rows in inserts:
        if not rows:
            continue
        placeholders = ",".join(["?"] * len(rows[0]))
        cur.executemany(f"INSERT INTO {tbl} VALUES ({placeholders})", rows)
        print(f"   - {tbl:30s}: {len(rows):>8,} rows")

    conn.commit()
    cur.execute("PRAGMA foreign_keys = ON;")
    fk_errors = cur.execute("PRAGMA foreign_key_check;").fetchall()
    if fk_errors:
        print(f"WARNING: {len(fk_errors)} foreign key violations found! Sample: {fk_errors[:5]}")
    else:
        print("   - Foreign key integrity check: PASSED (0 violations)")

    cur.execute("PRAGMA journal_mode = WAL;")
    cur.execute("PRAGMA synchronous = NORMAL;")
    conn.commit()

    # -------------------------------------------------------------------------
    # Step D: Export all tables to CSV
    # -------------------------------------------------------------------------
    print(f"5. Exporting all 22 tables to {CSV_DIR}...")
    os.makedirs(CSV_DIR, exist_ok=True)
    for tbl, _ in inserts:
        csv_path = os.path.join(CSV_DIR, f"{tbl}.csv")
        cursor = conn.execute(f"SELECT * FROM {tbl}")
        col_names = [desc[0] for desc in cursor.description]
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(col_names)
            while True:
                batch = cursor.fetchmany(20000)
                if not batch:
                    break
                writer.writerows(batch)

    conn.close()
    db_size_mb = os.path.getsize(DB_PATH) / (1024 * 1024)
    elapsed = time.time() - t0
    print(f"\nDone in {elapsed:.1f}s! SQLite DB size: {db_size_mb:.1f} MB")


if __name__ == "__main__":
    generate_database()
