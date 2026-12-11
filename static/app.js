/* Aetheris AI PMS — Interactive Integrated HRIS Dashboard Frontend */

let STATE = {
  departments: [],
  employees: [],
  currentEmployeeId: null,
  currentFilter: "all",
  data: null,
  overrideHike: null,
  overrideRating: null,
  overridePromote: null,
  activeModal: null,
  dbVersion: null,
};

const $ = (id) => document.getElementById(id);
const fmtUSD = (v) => "$" + Math.round(Number(v || 0)).toLocaleString("en-US");

function showToast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("show");
  setTimeout(() => t.classList.remove("show"), 3800);
}

async function apiGet(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

async function apiPost(url, payload) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

// -----------------------------------------------------------------------------
// LIGHTWEIGHT VECTOR SVG CHART WITH DOTTED BENCHMARK REFERENCE LINES
// -----------------------------------------------------------------------------
function svgLineChart(points, {
  width = 480, height = 185, minY = 0, maxY = 100,
  color = "#8ab4f8", labelKey = "x", valKey = "y", unit = "",
  secondaryKey = null, secondaryColor = "#ffb4ab",
  refLines = []
} = {}) {
  if (!points || points.length === 0) return "<p style='color:#939eb2'>No historical data.</p>";
  const padL = 44, padR = 20, padT = 18, padB = 28;
  const w = width - padL - padR;
  const h = height - padT - padB;

  const xPos = (i) => padL + (points.length === 1 ? w / 2 : (i / (points.length - 1)) * w);
  const yPos = (val) => padT + h - ((Math.max(minY, Math.min(maxY, val)) - minY) / Math.max(1e-6, maxY - minY)) * h;

  const pathD = points.map((p, i) => `${i === 0 ? "M" : "L"}${xPos(i).toFixed(1)},${yPos(p[valKey]).toFixed(1)}`).join(" ");
  let secPath = "";
  if (secondaryKey) {
    secPath = `<path d="${points.map((p, i) => `${i === 0 ? "M" : "L"}${xPos(i).toFixed(1)},${yPos(p[secondaryKey]).toFixed(1)}`).join(" ")}" fill="none" stroke="${secondaryColor}" stroke-width="2.4" stroke-dasharray="5,4" />`;
  }

  const gridLines = [minY, (minY + maxY) / 2, maxY].map((gv) => {
    const y = yPos(gv).toFixed(1);
    return `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="#2e3543" stroke-width="1" />
            <text x="${padL - 6}" y="${Number(y) + 4}" fill="#939eb2" font-size="10.5" font-weight="600" text-anchor="end">${Math.round(gv)}${unit}</text>`;
  }).join("");

  // Dotted horizontal benchmark reference lines (Industry Benchmark / Role Average)
  const refSvg = refLines.map((rl) => {
    const y = yPos(rl.value).toFixed(1);
    const c = rl.color || "#ffd084";
    return `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="${c}" stroke-width="2" stroke-dasharray="5,4" />
            <rect x="${width - padR - 176}" y="${Number(y) - 15}" width="174" height="16" rx="4" fill="#15181f" fill-opacity="0.92" />
            <text x="${width - padR - 5}" y="${Number(y) - 3.5}" fill="${c}" font-size="10" font-weight="700" text-anchor="end">${rl.label}</text>`;
  }).join("");

  const dots = points.map((p, i) => {
    const cx = xPos(i).toFixed(1);
    const cy = yPos(p[valKey]).toFixed(1);
    const showLbl = points.length <= 12 || i % 2 === 0 || i === points.length - 1;
    return `<circle cx="${cx}" cy="${cy}" r="3.8" fill="${color}" stroke="#15181f" stroke-width="1.5" />
            ${showLbl ? `<text x="${cx}" y="${height - 8}" fill="#b8c1d1" font-size="10.5" font-weight="600" text-anchor="middle">${p[labelKey]}</text>` : ""}`;
  }).join("");

  return `<svg viewBox="0 0 ${width} ${height}" style="width:100%;height:auto;display:block;background:#15181f;border-radius:10px;border:1px solid #2e3543;">
    ${gridLines}
    ${refSvg}
    <path d="${pathD}" fill="none" stroke="${color}" stroke-width="2.8" />
    ${secPath}
    ${dots}
  </svg>`;
}

// -----------------------------------------------------------------------------
// INITIALIZATION, LIVE SYNC POLLING & WATCHLIST
// -----------------------------------------------------------------------------
async function init() {
  try {
    const health = await apiGet("/api/health");
    STATE.dbVersion = health.db_sync?.version || 1;
    $("system-status").textContent = `Workday/SAP HRIS Live · 5,527 Active · Flight Risk ML (AUC ${health.flight_model_auc}) · DB v${STATE.dbVersion}`;

    const { departments } = await apiGet("/api/departments");
    STATE.departments = departments;
    const deptSel = $("dept-select");
    deptSel.innerHTML = `<option value="all">All Departments (5,527 Active)</option>` +
      departments.map((d) => `<option value="${d.department_id}">${d.department_name} (${d.active_count})</option>`).join("");

    await Promise.all([loadEmployees(), loadWatchlist()]);
    startRealtimeSyncPoller();
  } catch (err) {
    console.error(err);
    showToast("Error connecting to HRIS API: " + err.message);
  }
}

function startRealtimeSyncPoller() {
  setInterval(async () => {
    try {
      const sync = await apiGet("/api/db-version");
      if (STATE.dbVersion !== null && sync.version !== STATE.dbVersion) {
        STATE.dbVersion = sync.version;
        $("system-status").textContent = `Workday/SAP HRIS Live · 5,527 Active · Synced DB v${sync.version}`;
        showToast(`🔄 Live HRIS Sync (v${sync.version}): ${sync.last_event}`);
        if (STATE.currentEmployeeId) {
          STATE.overrideHike = null;
          STATE.overrideRating = null;
          STATE.overridePromote = null;
          await Promise.all([loadEmployeeDashboard(STATE.currentEmployeeId, true), loadWatchlist()]);
        }
      }
    } catch (_) {}
  }, 1600);
}

async function loadWatchlist() {
  const dept = $("dept-select").value || "all";
  const { watchlist } = await apiGet(`/api/flight-risk-watchlist?department_id=${encodeURIComponent(dept)}&limit=8`);
  $("watchlist-count").textContent = `${watchlist.length} High-Perf / HiPo Stars Monitored`;
  if (!watchlist.length) {
    $("watchlist-body").innerHTML = "<p style='color:var(--on-surface-muted)'>No high-risk high performers found in this department.</p>";
    return;
  }
  $("watchlist-body").innerHTML = `
    <table class="data-table">
      <thead>
        <tr>
          <th>High Performer / HiPo</th>
          <th>Role &amp; Dept</th>
          <th>Rating / MBO</th>
          <th>Employee Memory Archetype</th>
          <th>Flight Risk</th>
          <th>🎯 What Will Work for This Person (AI Memory Prescription)</th>
        </tr>
      </thead>
      <tbody>
        ${watchlist.map((w) => {
          const rCls = w.current_flight_risk_pct >= 30 ? "rose" : (w.current_flight_risk_pct >= 15 ? "amber" : "cyan");
          return `<tr class="clickable-row watchlist-row" data-eid="${w.employee_id}" title="Click to load ${w.full_name} in dashboard">
            <td><b>${w.full_name}</b> <span style="color:#64748b;font-size:11.5px;">${w.employee_code}</span> ${w.is_critical_ai_role ? '<span class="badge badge-purple" style="font-size:10.5px;">Critical AI</span>' : ''}</td>
            <td>${w.role_title}<br/><span style="font-size:11.5px;color:var(--on-surface-muted);">${w.department_name}</span></td>
            <td><b>${w.overall_rating}/5</b> · ${w.weighted_mbo_score}%</td>
            <td><span class="badge badge-slate">${w.persona_archetype}</span></td>
            <td><span class="badge badge-${rCls}">${w.current_flight_risk_pct.toFixed(1)}% Risk</span></td>
            <td>
              <b style="color:var(--emerald);">${w.what_will_work}</b>
              <span style="font-size:12px;color:var(--on-surface-variant);"> → Risk drops to <b>${w.projected_risk_after_pct.toFixed(1)}%</b> (-${w.risk_reduction_pts} pts)</span>
            </td>
          </tr>`;
        }).join("")}
      </tbody>
    </table>
  `;
  document.querySelectorAll(".watchlist-row").forEach((row) => {
    row.onclick = () => {
      const eid = Number(row.dataset.eid);
      STATE.overrideHike = null;
      STATE.overrideRating = null;
      STATE.overridePromote = null;
      loadEmployeeDashboard(eid, true);
      showToast(`Loaded ${row.querySelector("b").textContent} from Flight Risk Watchlist`);
    };
  });
}

async function loadEmployees() {
  const dept = $("dept-select").value;
  const search = $("emp-search").value.trim();
  const url = `/api/employees?department_id=${encodeURIComponent(dept)}&search=${encodeURIComponent(search)}&filter=${encodeURIComponent(STATE.currentFilter)}&limit=150`;
  const { employees, total_matching } = await apiGet(url);
  STATE.employees = employees;
  $("emp-count-label").textContent = `Showing ${employees.length} of ${total_matching.toLocaleString()} matching employees`;

  const sel = $("emp-select");
  if (!employees.length) {
    sel.innerHTML = `<option value="">No employees match filter</option>`;
    return;
  }
  sel.innerHTML = employees.map((e) => {
    const rTag = e.overall_rating ? `R${e.overall_rating}` : "R-";
    const icon = e.overall_rating >= 4 ? "★" : (e.overall_rating <= 2 ? "⚠" : "●");
    return `<option value="${e.employee_id}">${icon} [${rTag}] ${e.full_name} (${e.employee_code}) — ${e.role_title} [${e.tenure_years}y]</option>`;
  }).join("");

  const targetId = employees.some((e) => e.employee_id === STATE.currentEmployeeId)
    ? STATE.currentEmployeeId
    : employees[0].employee_id;
  sel.value = targetId;
  STATE.overrideHike = null;
  STATE.overrideRating = null;
  STATE.overridePromote = null;
  await loadEmployeeDashboard(targetId);
}

async function loadEmployeeDashboard(empId, syncSliders = true) {
  STATE.currentEmployeeId = Number(empId);
  // Keep top integrated sub-system links synced to the selected employee!
  $("nav-lms").href = `/lms?emp=${empId}`;
  $("nav-compben").href = `/compben?emp=${empId}`;
  $("nav-mobility").href = `/mobility?emp=${empId}`;
  $("nav-publisher").href = `/publisher?emp=${empId}`;

  const qs = new URLSearchParams();
  if (STATE.overrideHike !== null) qs.set("hike", STATE.overrideHike);
  if (STATE.overrideRating !== null) qs.set("rating", STATE.overrideRating);
  if (STATE.overridePromote !== null) qs.set("promote", STATE.overridePromote);
  const url = `/api/employee/${empId}/dashboard${qs.toString() ? "?" + qs.toString() : ""}`;
  const data = await apiGet(url);
  STATE.data = data;

  // Keep #emp-select dropdown synced even if employee was opened via Flight Risk Watchlist!
  const sel = $("emp-select");
  if (sel && !Array.from(sel.options).some((o) => Number(o.value) === Number(empId))) {
    const opt = document.createElement("option");
    opt.value = empId;
    opt.textContent = `★ [R${data.performance_data.draft_manager_rating}] ${data.employee.full_name} (${data.employee.employee_code}) — ${data.employee.role_title} [${data.employee.tenure_years}y]`;
    sel.insertBefore(opt, sel.firstChild);
  }
  if (sel) sel.value = String(empId);

  if (syncSliders) {
    $("sim-rating").value = data.recommended_appraisal.active_sim_rating;
    $("sim-rating-val").textContent = Number(data.recommended_appraisal.active_sim_rating).toFixed(1);
    $("sim-hike").value = data.hike_and_parity.active_sim_hike_pct;
    $("sim-hike-val").textContent = Number(data.hike_and_parity.active_sim_hike_pct).toFixed(1) + "%";
    $("sim-promote").checked = data.engagement_forecast.promote_flag;
  }

  renderDashboard(data);
  if (STATE.activeModal) {
    openModal(STATE.activeModal);
  }
}

// -----------------------------------------------------------------------------
// MAIN WHITEBOARD DASHBOARD RENDERER
// -----------------------------------------------------------------------------
function renderDashboard(d) {
  const e = d.employee;
  const mem = d.memory_profile;
  const perf = d.performance_data;
  const appr = d.recommended_appraisal;
  const hp = d.hike_and_parity;
  const fb = d.manager_feedback;
  const tt = d.talent_type;
  const eng = d.engagement_forecast;
  const fl = d.flight_risk;
  const rep = d.replacement_contingency;
  const cg = d.career_growth;
  const tna = d.training_need_analysis;

  // Top Memory Ribbon
  $("memory-archetype-label").textContent = `${mem.persona_archetype}`;
  $("memory-sens-badge").textContent = `Hike ×${mem.hike_sensitivity} · Rating ×${mem.rating_sensitivity}`;

  // AT-A-GLANCE HERO STRIP
  $("hk-appraisal").textContent = `${appr.active_sim_rating.toFixed(2)} / 5.0`;
  $("hk-appraisal").style.color = appr.active_sim_rating >= 4 ? "var(--emerald)" : (appr.active_sim_rating < 3.0 ? "var(--rose)" : "var(--primary)");
  $("hk-appraisal-sub").textContent = `${appr.active_sim_rating_label} · Peer P${Math.round(perf.peer_mbo_percentile)}`;

  $("hk-hike").textContent = `${hp.active_sim_hike_pct.toFixed(1)}%`;
  $("hk-hike").style.color = "var(--cyan)";
  $("hk-hike-sub").textContent = `AI Rec ${hp.ai_recommended_hike_pct.toFixed(1)}% · Mkt Parity ${hp.external_compa_ratio}x`;

  $("hk-goals").textContent = `${d.goals.achieved_count}/${d.goals.total_count} Met`;
  $("hk-goals").style.color = d.goals.achieved_count >= 3 ? "var(--emerald)" : "var(--amber)";
  $("hk-goals-sub").textContent = `${perf.weighted_mbo_score.toFixed(1)}% Weighted MBO Score`;

  $("hk-happy").textContent = `${fb.ai_happiness.score.toFixed(0)}%`;
  $("hk-happy").style.color = fb.ai_happiness.score >= 74 ? "var(--emerald)" : (fb.ai_happiness.score >= 50 ? "var(--amber)" : "var(--rose)");
  $("hk-happy-sub").textContent = `NLP Sentiment: ${fb.ai_happiness.label}`;

  $("hk-flight").textContent = `${fl.flight_risk_pct.toFixed(1)}%`;
  $("hk-flight").style.color = fl.flight_risk_pct >= 25 ? "var(--rose)" : (fl.flight_risk_pct >= 12 ? "var(--amber)" : "var(--emerald)");
  $("hk-flight-sub").textContent = `${fl.risk_tier} Risk · eNPS: ${eng.enps_category}`;

  // 1. Employee Meta Box
  $("emp-meta-box").innerHTML = `
    <div class="emp-meta-name">${e.full_name} <span style="font-size:12px;color:var(--on-surface-muted);font-weight:600;">${e.employee_code}</span></div>
    <div class="emp-meta-role">${e.role_title} · ${e.level_label}</div>
    <div class="emp-meta-grid">
      <span>Dept: <b>${e.department_name.split(" ")[0]}</b></span>
      <span>Tenure: <b>${e.tenure_years} yrs</b></span>
      <span>Hub: <b>${e.city}</b></span>
      <span>Mgr: <b>${e.manager_name.split(" ")[0]}</b></span>
    </div>
    ${e.current_project ? `<div style="margin-top:6px;padding-top:6px;border-top:1px solid var(--outline-variant);font-size:12px;color:var(--on-surface-variant);">Client: <b>${e.current_project.client_name}</b> (${e.current_project.ai_focus_area})</div>` : ""}
  `;

  // 2. % Hike Card
  const parityBadge = hp.external_compa_ratio < 0.94
    ? `<span class="badge badge-rose">Below Market P50 (${hp.external_compa_ratio}x)</span>`
    : (hp.overpayment_guardrail_applied
      ? `<span class="badge badge-amber">Overpay Guardrail</span>`
      : `<span class="badge badge-emerald">Market Aligned (${hp.external_compa_ratio}x)</span>`);
  $("hike-body").innerHTML = `
    <div style="display:flex;align-items:baseline;justify-content:space-between;gap:8px;flex-wrap:wrap;">
      <div class="big-metric" style="color:var(--cyan);">${hp.active_sim_hike_pct.toFixed(1)}%</div>
      ${parityBadge}
    </div>
    <div style="font-size:12.5px;color:var(--on-surface-variant);margin-top:5px;">
      AI Rec: <b>${hp.ai_recommended_hike_pct.toFixed(1)}%</b> · ${fmtUSD(hp.current_base_salary_usd)} → <b>${fmtUSD(hp.projected_salary_usd)}</b>
    </div>
    <div class="metric-row">
      <div class="metric-mini"><div class="lbl">Internal Compa</div><div class="val">${hp.internal_compa_ratio}x → ${hp.projected_internal_compa}x</div></div>
      <div class="metric-mini"><div class="lbl">Industry P50</div><div class="val">${fmtUSD(hp.external_market.market_p50_usd)}</div></div>
    </div>
    <a class="subsystem-link" href="/compben?emp=${e.employee_id}" target="_blank" onclick="event.stopPropagation()">💰 Open Comp &amp; Ben Portal ↗</a>
  `;

  // 3. Goals Achieved / Targets Card
  $("goals-subtitle").textContent = `FY${d.goals.cycle_year} MBO · ${d.goals.achieved_count}/${d.goals.total_count} Targets Met/Exceeded`;
  $("goals-body").innerHTML = d.goals.items.map((g) => {
    const barColor = g.actual_achievement_pct >= 100 ? "var(--emerald)" : (g.actual_achievement_pct >= 80 ? "var(--primary)" : (g.actual_achievement_pct >= 62 ? "var(--amber)" : "var(--rose)"));
    return `<div class="goal-item">
      <div class="goal-head">
        <span class="goal-title" title="${g.goal_title}">${g.goal_category} (${g.weight_pct}%)</span>
        <b style="color:${barColor};">${g.actual_achievement_pct}%</b>
      </div>
      <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, g.actual_achievement_pct)}%;background:${barColor};"></div></div>
    </div>`;
  }).join("");

  // 4. Performance Data Card
  const mboColor = perf.weighted_mbo_score >= 90 ? "var(--emerald)" : (perf.weighted_mbo_score >= 75 ? "var(--primary)" : "var(--rose)");
  $("perf-body").innerHTML = `
    <div style="display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:6px;">
      <div class="big-metric" style="color:${mboColor};">${perf.weighted_mbo_score.toFixed(1)}<span style="font-size:15px;color:var(--on-surface-muted);">% MBO</span></div>
      <span class="badge badge-blue">Top ${(100 - perf.peer_mbo_percentile).toFixed(0)}% of ${perf.peer_count} Peers</span>
    </div>
    <div class="metric-row">
      <div class="metric-mini"><div class="lbl">Peer Avg MBO</div><div class="val">${perf.peer_mbo_avg}%</div></div>
      <div class="metric-mini"><div class="lbl">Utilization</div><div class="val">${perf.utilization_pct}%</div></div>
      <div class="metric-mini"><div class="lbl">US Client CSAT</div><div class="val">${perf.client_csat ? perf.client_csat.toFixed(2) + " / 5" : "Corporate"}</div></div>
      <div class="metric-mini"><div class="lbl">Burnout Risk</div><div class="val" style="color:${perf.burnout_risk_index > 0.6 ? "var(--rose)" : "var(--emerald)"};">${Math.round(perf.burnout_risk_index * 100)}%</div></div>
    </div>
  `;

  // 5. Talent Type Card
  $("talent-body").innerHTML = `
    <span class="badge badge-${tt.color}" style="font-size:13px;padding:5px 11px;">${tt.label}</span>
    <div style="display:flex;gap:8px;margin-top:8px;font-size:12.5px;color:var(--on-surface-variant);">
      <span>Role: <b>${tt.role_criticality}</b></span> ·
      <span>Tier: <b>${tt.perf_band}</b></span>
    </div>
    <p style="font-size:12.5px;color:var(--on-surface);margin-top:7px;">${tt.recommended_strategy}</p>
  `;

  // 6. Manager Feedback Card
  const fbText = fb.latest ? fb.latest.feedback_text : "No qualitative review recorded yet.";
  $("feedback-body").innerHTML = `
    <div class="feedback-quote">“${fbText}”</div>
    <div class="tag-list">
      ${fb.strengths.slice(0, 3).map((s) => `<span class="badge badge-emerald" style="font-size:11px;padding:2px 8px;">+ ${s}</span>`).join("")}
      ${fb.dev_areas.slice(0, 2).map((s) => `<span class="badge badge-amber" style="font-size:11px;padding:2px 8px;">△ ${s}</span>`).join("")}
    </div>
  `;

  // 7. Recommended Appraisal Card
  const ratColor = appr.active_sim_rating >= 4.0 ? "var(--emerald)" : (appr.active_sim_rating >= 3.0 ? "var(--primary)" : "var(--rose)");
  $("appraisal-body").innerHTML = `
    <div style="display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:6px;">
      <div class="big-metric" style="color:${ratColor};">${appr.active_sim_rating.toFixed(2)}<span style="font-size:15px;color:var(--on-surface-muted);"> / 5.0</span></div>
      <span class="badge badge-${appr.active_sim_rating_band >= 4 ? "emerald" : (appr.active_sim_rating_band <= 2 ? "rose" : "blue")}">${appr.active_sim_rating_label}</span>
    </div>
    <div style="font-size:12.5px;color:var(--on-surface-variant);margin-top:5px;">
      AI Calibrated: <b>${appr.ai_score.toFixed(2)}</b> · Draft Mgr: <b>${perf.draft_manager_rating}.0</b> · Self: <b>${perf.self_rating.toFixed(1)}</b>
    </div>
    <div class="list-compact">
      ${appr.components.slice(0, 3).map((c) => `<div class="list-row"><span>${c.name.split("(")[0]}</span><b>${c.score.toFixed(2)} / 5</b></div>`).join("")}
    </div>
  `;

  // 8. Training Need Analysis Card
  const topCourse = tna.recommended_courses[0];
  $("training-body").innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
      <span class="badge badge-${tna.gap_count > 0 ? "amber" : "emerald"}">${tna.gap_count} Skill Gap${tna.gap_count === 1 ? "" : "s"} Detected</span>
      <span style="font-size:12px;color:var(--on-surface-muted);font-weight:600;">${tna.training_history.length} past courses</span>
    </div>
    ${topCourse ? `
      <div style="background:var(--surface-dim);border:1px solid var(--outline-variant);border-radius:10px;padding:10px 12px;">
        <div style="font-size:11px;color:var(--cyan);font-weight:700;">TOP LMS RECOMMENDATION · ${topCourse.priority}</div>
        <div style="font-size:13.5px;font-weight:700;color:var(--on-surface);margin-top:3px;">${topCourse.program_name}</div>
        <div style="font-size:12px;color:var(--on-surface-variant);margin-top:4px;">${topCourse.delivery_mode} · ${topCourse.duration_hours}h · Est. Next-Cycle MBO Lift <b style="color:var(--emerald);">+${topCourse.expected_mbo_lift_pts} pts</b></div>
      </div>
    ` : "<p style='color:var(--on-surface-muted)'>All role skills met.</p>"}
    <a class="subsystem-link" href="/lms?emp=${e.employee_id}" target="_blank" onclick="event.stopPropagation()">📚 Open LMS &amp; Skills Portal ↗</a>
  `;

  // 9. AI Manager Happiness Card
  const mh = fb.ai_happiness;
  const emoji = mh.score >= 82 ? "😄" : (mh.score >= 65 ? "🙂" : (mh.score >= 45 ? "😐" : "😟"));
  const mhColor = mh.score >= 74 ? "var(--emerald)" : (mh.score >= 50 ? "var(--amber)" : "var(--rose)");
  $("happiness-body").innerHTML = `
    <div class="happiness-row">
      <div>
        <div class="big-metric" style="color:${mhColor};">${mh.score.toFixed(0)}%</div>
        <span class="badge badge-${mh.score >= 74 ? "emerald" : (mh.score >= 50 ? "amber" : "rose")}" style="margin-top:5px;">${mh.label}</span>
      </div>
      <div class="emoji-face">${emoji}</div>
    </div>
    <div class="bar-track" style="margin-top:10px;"><div class="bar-fill" style="width:${mh.score}%;background:${mhColor};"></div></div>
    <div style="font-size:12px;color:var(--on-surface-variant);margin-top:7px;">
      NLP Signals: ${mh.positive_signals.slice(0, 2).map((s) => `<b style="color:var(--emerald);">+${s}</b>`).join(", ") || "—"} ${mh.negative_signals.length ? " | " + mh.negative_signals.slice(0, 2).map((s) => `<b style="color:var(--rose);">-${s}</b>`).join(", ") : ""}
    </div>
  `;

  // 10. Engagement Forecast Card
  const enpsColor = eng.enps_category === "Promoter" ? "emerald" : (eng.enps_category === "Passive" ? "amber" : "rose");
  const deltaSign = eng.satisfaction_delta >= 0 ? "+" : "";
  $("engagement-body").innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:6px;">
      <div class="big-metric sm" style="color:var(--${enpsColor});">${eng.job_satisfaction.toFixed(2)}<span style="font-size:13px;color:var(--on-surface-muted);"> / 10 Sat</span></div>
      <span class="badge badge-${enpsColor}">eNPS: ${eng.enps_category} (${eng.enps_score > 0 ? "+" : ""}${eng.enps_score})</span>
    </div>
    <div class="metric-row">
      <div class="metric-mini"><div class="lbl">Role Avg Sat</div><div class="val">${eng.role_benchmark.avg_sat} / 10</div></div>
      <div class="metric-mini"><div class="lbl">Delta vs Mid-Yr</div><div class="val" style="color:${eng.satisfaction_delta >= 0 ? "var(--emerald)" : "var(--rose)"};">${deltaSign}${eng.satisfaction_delta.toFixed(2)}</div></div>
    </div>
  `;

  // 11. Flight Risk Card
  const flColor = fl.risk_tier === "Critical" ? "rose" : (fl.risk_tier === "Elevated" ? "amber" : (fl.risk_tier === "Moderate" ? "cyan" : "emerald"));
  $("flight-body").innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:baseline;">
      <div class="big-metric sm" style="color:var(--${flColor});">${fl.flight_risk_pct.toFixed(1)}%</div>
      <span class="badge badge-${flColor}">${fl.risk_tier} Risk</span>
    </div>
    <div class="bar-track" style="margin:8px 0;"><div class="bar-fill" style="width:${Math.min(100, fl.flight_risk_pct)}%;background:var(--${flColor});"></div></div>
    <div style="font-size:12px;color:var(--on-surface-variant);">
      Top Driver: <b>${fl.drivers[0]?.factor || "Stable"}</b>
    </div>
  `;

  // 12. Replacement Contingency Card
  const topCand = rep.internal_candidates[0];
  $("replacement-body").innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;flex-wrap:wrap;gap:5px;">
      <span class="badge badge-${rep.contingency_urgency === "Immediate" ? "rose" : "blue"}">${rep.contingency_urgency}</span>
      <span style="font-size:12px;color:var(--emerald);font-weight:800;">Save ${fmtUSD(rep.external_benchmark.estimated_savings_internal_usd)} internally</span>
    </div>
    <div style="font-size:12.5px;color:var(--on-surface);">
      ${topCand ? `Top Internal: <b>${topCand.full_name}</b> (${topCand.skill_match_pct}% match)` : "No immediate internal match — ATS Hire"}
    </div>
    <div style="font-size:12px;color:var(--on-surface-muted);margin-top:4px;">
      External ATS: <b>${rep.external_benchmark.avg_time_to_fill_days} days</b> · Cost <b>${fmtUSD(rep.external_benchmark.total_replacement_cost_usd)}</b>
    </div>
    <a class="subsystem-link" href="/mobility?emp=${e.employee_id}" target="_blank" onclick="event.stopPropagation()">🚀 Open Mobility &amp; ATS Portal ↗</a>
  `;

  // 13. Career Growth Card
  $("career-body").innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;flex-wrap:wrap;gap:5px;">
      <span class="badge badge-${cg.readiness === "Ready Now" ? "emerald" : (cg.readiness.includes("Lateral") ? "amber" : "cyan")}">${cg.readiness}</span>
      <span style="font-size:12px;color:var(--cyan);font-weight:800;">${cg.open_vacancies.length} Open Vacancies</span>
    </div>
    <div style="font-size:12.5px;color:var(--on-surface);">
      Next Role: <b>${cg.next_role ? `${cg.next_role.role_title} (${cg.next_role.level_label})` : "Executive / Lateral Track"}</b>
    </div>
    <div style="font-size:12px;color:var(--on-surface-muted);margin-top:4px;">
      If Promoted → Sat: <b style="color:var(--emerald);">${cg.if_promoted_preview.projected_satisfaction}</b> · Flight Risk: <b style="color:var(--emerald);">${cg.if_promoted_preview.projected_flight_risk_pct}%</b>
    </div>
  `;
}

// -----------------------------------------------------------------------------
// INTERACTIVE DEEP-DIVE MODALS (WITH DOTTED BENCHMARK LINES & NEW-TAB PORTAL LINKS)
// -----------------------------------------------------------------------------
function openModal(type) {
  if (!STATE.data) return;
  STATE.activeModal = type;
  const d = STATE.data;
  const e = d.employee;
  let title = "", subtitle = "", html = "";

  if (type === "memory") {
    const m = d.memory_profile;
    title = `🧠 Employee-Level Memory Profile — ${e.full_name}`;
    subtitle = `Learned behavioral archetype & sensitivity weights from 10-year HRIS history`;
    const sensBars = [
      ["Appraisal Rating Sensitivity", m.rating_sensitivity],
      ["Hike & Compensation Sensitivity", m.hike_sensitivity],
      ["Promotion & Title Sensitivity", m.promotion_sensitivity],
      ["Work-Life Balance & Burnout Sensitivity", m.wlb_sensitivity],
      ["Manager Feedback Sentiment Sensitivity", m.manager_feedback_sensitivity],
    ];
    html = `
      <div class="detail-grid-2">
        <div class="detail-box">
          <h3>Behavioral Archetype</h3>
          <span class="badge badge-purple" style="font-size:13.5px;padding:6px 12px;">${m.persona_archetype}</span>
          <p style="margin-top:10px;color:var(--on-surface);font-size:13.5px;">${m.memory_notes}</p>
          <div class="metric-row" style="margin-top:14px;">
            <div class="metric-mini"><div class="lbl">Career Aspiration</div><div class="val" style="font-size:13px;">${m.career_aspiration}</div></div>
            <div class="metric-mini"><div class="lbl">Hist. Hike Exp Bias</div><div class="val">${m.historical_hike_expectation_bias >= 0 ? "+" : ""}${m.historical_hike_expectation_bias}%</div></div>
          </div>
          <a class="subsystem-link" href="/publisher?emp=${e.employee_id}" target="_blank">🗄️ Edit Memory in HRIS Publisher ↗</a>
        </div>
        <div class="detail-box">
          <h3>Personalized Sensitivity Weights (1.0x = Company Avg)</h3>
          ${sensBars.map(([lbl, val]) => `
            <div style="margin-bottom:11px;">
              <div style="display:flex;justify-content:space-between;font-size:13px;font-weight:600;"><span>${lbl}</span><b>${val.toFixed(2)}x</b></div>
              <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, val * 50)}%;background:${val >= 1.35 ? "var(--rose)" : (val <= 0.7 ? "var(--emerald)" : "var(--purple)")};"></div></div>
            </div>
          `).join("")}
        </div>
      </div>
    `;
  } else if (type === "hike") {
    const hp = d.hike_and_parity;
    const mkt = hp.external_market;
    title = `% Hike, Internal Pay Parity & Industry Benchmarks — ${e.full_name}`;
    subtitle = `${e.role_title} · ${e.region} · Survey Source: ${mkt.source_survey}`;
    const compPts = hp.comp_history.map((c) => ({ x: c.cycle_year, y: c.base_salary_usd / 1000 }));
    const maxSalK = Math.max(mkt.market_p75_usd / 1000, ...compPts.map((p) => p.y)) * 1.12;
    const hikePts = d.performance_data.history.map((h) => ({ x: h.cycle_year, y: h.actual_hike_pct }));
    html = `
      <div style="display:flex;justify-content:flex-end;">
        <a class="btn btn-primary btn-sm" href="/compben?emp=${e.employee_id}" target="_blank">💰 Open Full Comp &amp; Benefits Portal in New Tab ↗</a>
      </div>
      <div class="detail-grid-3">
        <div class="detail-box"><h3>AI Recommended Hike</h3><div class="big-metric" style="color:var(--cyan);">${hp.ai_recommended_hike_pct.toFixed(1)}%</div><p style="color:var(--on-surface-muted);margin-top:4px;">Industry Avg Hike: <b>${mkt.market_avg_hike_pct}%</b> · Dept Pool: ${hp.dept_budget_pool_pct}%</p></div>
        <div class="detail-box"><h3>Internal Pay Parity</h3><div class="big-metric" style="color:var(--blue);">${hp.internal_compa_ratio}x</div><p style="color:var(--on-surface-muted);margin-top:4px;">Peer Median: ${fmtUSD(hp.internal_peer_median_usd)} (P${Math.round(hp.internal_peer_salary_percentile)})</p></div>
        <div class="detail-box"><h3>External Market Parity</h3><div class="big-metric" style="color:${hp.external_compa_ratio < 0.94 ? "var(--rose)" : "var(--emerald)"};">${hp.external_compa_ratio}x</div><p style="color:var(--on-surface-muted);margin-top:4px;">Market P50: ${fmtUSD(mkt.market_p50_usd)}</p></div>
      </div>
      <div class="detail-grid-2">
        <div class="detail-box">
          <h3>Annual Hike % vs. Industry Benchmark (Dotted Line)</h3>
          ${svgLineChart(hikePts, {
            minY: 0, maxY: Math.max(24, mkt.market_avg_hike_pct + 6), unit: "%", color: "#0284c7",
            refLines: [
              { value: mkt.market_avg_hike_pct, label: `Industry Benchmark (${mkt.market_avg_hike_pct}%)`, color: "var(--amber)" },
              { value: hp.dept_budget_pool_pct, label: `Company Pool (${hp.dept_budget_pool_pct}%)`, color: "var(--purple)" }
            ]
          })}
        </div>
        <div class="detail-box">
          <h3>10-Year Salary Trajectory vs. Industry Market P50 (Dotted Line)</h3>
          ${svgLineChart(compPts, {
            minY: 0, maxY: maxSalK, unit: "k", color: "var(--primary)",
            refLines: [
              { value: mkt.market_p50_usd / 1000, label: `Industry P50 (${fmtUSD(mkt.market_p50_usd)})`, color: "var(--rose)" },
              { value: hp.internal_band.mid / 1000, label: `Internal Mid (${fmtUSD(hp.internal_band.mid)})`, color: "var(--emerald)" }
            ]
          })}
        </div>
      </div>
      <div class="detail-box">
        <h3>Hike Formula &amp; Overpayment Guardrail Breakdown</h3>
        <table class="data-table">
          <thead><tr><th>Component</th><th>Impact</th></tr></thead>
          <tbody>
            ${hp.hike_breakdown.map((b) => `<tr><td>${b.label}</td><td><b>${b.pct >= 0 ? "+" : ""}${b.pct}%</b></td></tr>`).join("")}
            <tr><td><b>Final AI Recommended Hike</b></td><td><b style="color:var(--cyan);">${hp.ai_recommended_hike_pct}%</b></td></tr>
          </tbody>
        </table>
      </div>
    `;
  } else if (type === "goals") {
    title = `MBO Goals Achieved & Target Review — ${e.full_name} (FY${d.goals.cycle_year})`;
    subtitle = `Weighted MBO Attainment: ${d.performance_data.weighted_mbo_score}% across ${d.goals.total_count} weighted objectives`;
    html = `
      <div style="display:flex;justify-content:flex-end;">
        <a class="btn btn-emerald btn-sm" href="/publisher?emp=${e.employee_id}" target="_blank">🗄️ Edit MBO Goals in HRIS Publisher ↗</a>
      </div>
      <div class="detail-box">
        <h3>Annual MBO Goal Scorecard</h3>
        <table class="data-table">
          <thead><tr><th>Category</th><th>Objective &amp; Target Metric</th><th>Weight</th><th>Achieved</th><th>Self</th><th>Mgr</th><th>Status</th></tr></thead>
          <tbody>
            ${d.goals.items.map((g) => `
              <tr>
                <td><b>${g.goal_category}</b></td>
                <td>${g.goal_title}<br/><span style="font-size:12px;color:var(--on-surface-muted);">Target: ${g.target_metric}</span></td>
                <td>${g.weight_pct}%</td>
                <td><b>${g.actual_achievement_pct}%</b></td>
                <td>${g.self_goal_rating}</td>
                <td>${g.manager_goal_rating}</td>
                <td><span class="badge badge-${g.goal_status === "Exceeded" ? "emerald" : (g.goal_status === "Met" ? "blue" : (g.goal_status === "Partially Met" ? "amber" : "rose"))}">${g.goal_status}</span></td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  } else if (type === "performance" || type === "appraisal") {
    const p = d.performance_data;
    const a = d.recommended_appraisal;
    title = type === "performance" ? `Performance Data & 10-Year Benchmark — ${e.full_name}` : `AI Recommended Appraisal Breakdown — ${e.full_name}`;
    subtitle = `Benchmarked against ${p.peer_count} active peers in ${e.role_title} (${e.region})`;
    html = `
      <div class="detail-grid-2">
        <div class="detail-box">
          <h3>AI Appraisal Score Synthesis (${a.ai_score.toFixed(2)} / 5.00)</h3>
          <table class="data-table">
            <thead><tr><th>Signal Component</th><th>Normalized Score</th><th>Evidence</th></tr></thead>
            <tbody>
              ${a.components.map((c) => `<tr><td>${c.name}</td><td><b>${c.score.toFixed(2)} / 5</b></td><td style="color:var(--on-surface-muted);">${c.detail}</td></tr>`).join("")}
            </tbody>
          </table>
        </div>
        <div class="detail-box">
          <h3>Multi-Year MBO Score vs. Peer Role Average (Dotted Line)</h3>
          ${svgLineChart(p.history.map((h) => ({ x: h.cycle_year, y: h.mbo_score })), {
            minY: 40, maxY: 120, unit: "%", color: "var(--emerald)",
            refLines: [{ value: p.peer_mbo_avg, label: `Role Peer Avg (${p.peer_mbo_avg}%)`, color: "var(--amber)" }]
          })}
        </div>
      </div>
      <div class="detail-box">
        <h3>Historical Annual Appraisal Cycles</h3>
        <table class="data-table">
          <thead><tr><th>Cycle</th><th>MBO Score</th><th>Overall Rating</th><th>Self Rating</th><th>Expected Hike</th><th>Actual Hike</th></tr></thead>
          <tbody>
            ${p.history.slice().reverse().map((h) => `
              <tr><td><b>FY${h.cycle_year}</b></td><td>${h.mbo_score}%</td><td><b>${h.overall_rating} / 5</b></td><td>${h.self_rating}</td><td>${h.expected_hike_pct}%</td><td>${h.actual_hike_pct}%</td></tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  } else if (type === "talent") {
    const tt = d.talent_type;
    const g = tt.department_matrix_counts;
    title = `Talent Type Matrix (Criticality × Performance) — ${e.department_name}`;
    subtitle = `${e.full_name} is classified as: ${tt.label}`;
    const cell = (code, label, color) => `
      <div class="detail-box" style="border-color:${tt.code === code ? `var(--${color})` : "var(--outline-variant)"};background:${tt.code === code ? "var(--primary-container)" : "#ffffff"};">
        <div style="font-size:12px;font-weight:800;color:var(--${color});">${label}</div>
        <div class="big-metric sm" style="margin-top:6px;">${g[code] || 0} <span style="font-size:12px;color:var(--on-surface-muted);">employees</span></div>
        ${tt.code === code ? `<span class="badge badge-${color}" style="margin-top:6px;">● ${e.full_name}</span>` : ""}
      </div>`;
    html = `
      <div class="detail-box"><h3>Recommended HR Strategy for ${e.full_name}</h3><p style="font-size:14px;color:var(--on-surface);">${tt.recommended_strategy}</p></div>
      <div class="detail-grid-3">
        ${cell("STAR_CRITICAL", "Critical Star · Critical Role", "emerald")}
        ${cell("CORE_CRITICAL", "Core Contributor · Critical Role", "blue")}
        ${cell("RISK_CRITICAL", "Underperformer · Critical Role", "rose")}
        ${cell("STAR_NONCRIT", "High Performer · Non-Critical Role", "cyan")}
        ${cell("CORE_NONCRIT", "Solid Contributor · Non-Critical Role", "slate")}
        ${cell("RISK_NONCRIT", "Underperformer · Non-Critical Role", "amber")}
      </div>
    `;
  } else if (type === "feedback" || type === "happiness") {
    const fb = d.manager_feedback;
    const mh = fb.ai_happiness;
    title = `Qualitative Manager Feedback & AI Manager Happiness NLP — ${e.full_name}`;
    subtitle = `Edit qualitative feedback below and click Re-Score to update DB & recalculate the entire dashboard live!`;
    html = `
      <div class="detail-grid-2">
        <div class="detail-box">
          <h3>Live Qualitative Manager Feedback (FY2026)</h3>
          <textarea id="edit-fb-text" class="textarea-field" rows="6">${fb.latest ? fb.latest.feedback_text : ""}</textarea>
          <button class="btn btn-primary" id="btn-save-fb">⚡ Save Feedback &amp; Recalculate AI Happiness Live</button>
          <div style="margin-top:12px;">
            <div style="font-size:11.5px;color:var(--on-surface-muted);font-weight:700;margin-bottom:5px;">EXTRACTED NLP SIGNALS</div>
            <div class="tag-list">
              ${mh.positive_signals.map((s) => `<span class="badge badge-emerald">+ ${s}</span>`).join("")}
              ${mh.negative_signals.map((s) => `<span class="badge badge-rose">- ${s}</span>`).join("")}
            </div>
          </div>
        </div>
        <div class="detail-box">
          <h3>AI Manager Happiness Trend (0–100%)</h3>
          <div style="display:flex;align-items:center;gap:14px;margin-bottom:8px;">
            <div class="big-metric" style="color:var(--emerald);">${mh.score.toFixed(1)}%</div>
            <span class="badge badge-purple">${mh.label}</span>
          </div>
          ${svgLineChart(fb.history.map((h) => ({ x: h.cycle_year, y: h.score })), { minY: 0, maxY: 100, unit: "%", color: "var(--purple)" })}
        </div>
      </div>
    `;
  } else if (type === "engagement" || type === "flight") {
    const eng = d.engagement_forecast;
    const fl = d.flight_risk;
    const roleSat = eng.role_benchmark.avg_sat;
    const postHist = eng.survey_history.filter((s) => s.phase === "Post-Appraisal Survey").map((s) => ({ x: s.cycle_year, y: s.satisfaction }));
    title = type === "engagement" ? `Personalized Engagement, eNPS & Role Benchmark — ${e.full_name}` : `12-Month Flight Risk & Retention Intelligence — ${e.full_name}`;
    subtitle = `Employee Memory: ${d.memory_profile.persona_archetype} · Role Avg Satisfaction: ${roleSat}/10 · Logistic Model AUC ${fl.model_metadata.roc_auc}`;
    html = `
      <div class="detail-grid-3">
        <div class="detail-box"><h3>Forecasted Job Sat</h3><div class="big-metric" style="color:var(--cyan);">${eng.job_satisfaction.toFixed(2)} / 10</div><p style="color:var(--on-surface-muted);">Role Average: <b>${roleSat} / 10</b></p></div>
        <div class="detail-box"><h3>Forecasted eNPS</h3><div class="big-metric" style="color:var(--emerald);">${eng.enps_category}</div><p style="color:var(--on-surface-muted);">Happiness: ${eng.happiness_index} · Role Avg: ${eng.role_benchmark.avg_hap}</p></div>
        <div class="detail-box"><h3>12-Month Flight Risk</h3><div class="big-metric" style="color:var(--rose);">${fl.flight_risk_pct.toFixed(1)}%</div><p style="color:var(--on-surface-muted);">Replacement Cost: ${fmtUSD(fl.estimated_replacement_cost_usd)}</p></div>
      </div>
      <div class="detail-grid-2">
        <div class="detail-box">
          <h3>Employee-Memory Curve: Hike % → Satisfaction (Blue) &amp; Flight Risk % (Red)</h3>
          ${svgLineChart(eng.hike_sensitivity_curve.map((pt) => ({ x: pt.hike_pct + "%", y: pt.satisfaction * 10, fr: pt.flight_risk_pct })), {
            minY: 0, maxY: 100, unit: "", color: "#0284c7", secondaryKey: "fr", secondaryColor: "var(--rose)",
            refLines: [{ value: roleSat * 10, label: `Role Avg Sat (${roleSat}/10)`, color: "var(--emerald)" }]
          })}
        </div>
        <div class="detail-box">
          <h3>10-Year Satisfaction History vs. Role Average (Dotted Line)</h3>
          ${svgLineChart(postHist, {
            minY: 1, maxY: 10, unit: "", color: "var(--primary)",
            refLines: [{ value: roleSat, label: `Role Avg (${roleSat}/10)`, color: "var(--amber)" }]
          })}
        </div>
      </div>
      <div class="detail-box">
        <h3>Top Flight Risk &amp; Retention Drivers</h3>
        <table class="data-table">
          <thead><tr><th>Driver</th><th>Impact</th></tr></thead>
          <tbody>${fl.drivers.map((dr) => `<tr><td>${dr.factor}</td><td><span class="badge badge-${dr.direction === "positive" ? "emerald" : "rose"}">${dr.impact}</span></td></tr>`).join("")}</tbody>
        </table>
      </div>
    `;
  } else if (type === "replacement") {
    const rep = d.replacement_contingency;
    title = `Replacement Contingency: Internal Movement vs. Lateral Hiring — ${e.full_name}`;
    subtitle = `Role: ${e.role_title} (${e.region}) · Urgency: ${rep.contingency_urgency}`;
    html = `
      <div style="display:flex;justify-content:flex-end;gap:10px;">
        <a class="btn btn-primary btn-sm" href="/mobility?emp=${e.employee_id}" target="_blank">🚀 Open Mobility &amp; ATS Portal in New Tab ↗</a>
      </div>
      <div class="detail-grid-2">
        <div class="detail-box">
          <h3>Internal Transfer vs. External ATS Hire Cost &amp; Speed</h3>
          <table class="data-table">
            <tbody>
              <tr><td>Recommended Strategy</td><td><b style="color:var(--emerald);">${rep.recommended_path}</b></td></tr>
              <tr><td>External ATS Avg Time-to-Fill</td><td><b>${rep.external_benchmark.avg_time_to_fill_days} days</b></td></tr>
              <tr><td>External Total Replacement Cost</td><td><b>${fmtUSD(rep.external_benchmark.total_replacement_cost_usd)}</b></td></tr>
              <tr><td>Internal Movement Cost</td><td><b>${fmtUSD(rep.external_benchmark.internal_transfer_cost_usd)}</b></td></tr>
              <tr><td>Estimated Savings via Internal Move</td><td><b style="color:var(--emerald);">${fmtUSD(rep.external_benchmark.estimated_savings_internal_usd)}</b></td></tr>
            </tbody>
          </table>
          <button class="btn btn-rose" id="btn-open-backfill" style="margin-top:12px;">+ Open Live ATS Backfill Requisition Now</button>
        </div>
        <div class="detail-box">
          <h3>Top 5 Ready Internal Successors (Queried Live Across 5,527 Staff)</h3>
          <table class="data-table">
            <thead><tr><th>Candidate</th><th>Current Role</th><th>Rating</th><th>Skill Match</th></tr></thead>
            <tbody>
              ${rep.internal_candidates.map((c) => `
                <tr>
                  <td><b>${c.full_name}</b><br/><span style="font-size:11.5px;color:var(--on-surface-muted);">${c.readiness}</span></td>
                  <td>${c.role_title}</td>
                  <td><b>${c.overall_rating}</b> (${c.weighted_mbo_score}%)</td>
                  <td><span class="badge badge-emerald">${c.skill_match_pct}%</span></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  } else if (type === "career") {
    const cg = d.career_growth;
    title = `Career Growth, Promotion Simulation & Open Vacancies — ${e.full_name}`;
    subtitle = `Readiness: ${cg.readiness} · Aspiration: ${cg.aspiration}`;
    html = `
      <div style="display:flex;justify-content:flex-end;">
        <a class="btn btn-primary btn-sm" href="/mobility?emp=${e.employee_id}" target="_blank">🚀 Execute Promotion / Lateral Move in Mobility Portal ↗</a>
      </div>
      <div class="detail-grid-3">
        <div class="detail-box"><h3>Next Role &amp; Level</h3><div style="font-size:16px;font-weight:800;color:var(--cyan);">${cg.next_role ? cg.next_role.role_title : "Lateral / Exec Track"}</div><p style="color:var(--on-surface-muted);margin-top:4px;">${cg.next_role ? `${cg.next_role.level_label} · Mid ${fmtUSD(cg.next_role.band_mid_usd)}` : "Max dept level reached"}</p></div>
        <div class="detail-box"><h3>If Promoted → Satisfaction</h3><div class="big-metric sm" style="color:var(--emerald);">${cg.if_promoted_preview.projected_satisfaction} / 10</div><p style="color:var(--on-surface-muted);">Est. Salary: ${fmtUSD(cg.if_promoted_preview.projected_salary_usd)}</p></div>
        <div class="detail-box"><h3>If Promoted → Flight Risk</h3><div class="big-metric sm" style="color:var(--emerald);">${cg.if_promoted_preview.projected_flight_risk_pct}%</div><p style="color:var(--on-surface-muted);">Skill Readiness: ${cg.skill_readiness_pct}%</p></div>
      </div>
      <div class="detail-box">
        <h3>Live Open 2026 Internal Vacancies (Promotion &amp; Lateral Mobility)</h3>
        <table class="data-table">
          <thead><tr><th>Req Code</th><th>Role &amp; Level</th><th>Department</th><th>Hub</th><th>Type</th><th>Target Salary</th></tr></thead>
          <tbody>
            ${cg.open_vacancies.length ? cg.open_vacancies.map((v) => `
              <tr>
                <td><b>${v.req_code}</b></td>
                <td>${v.role_title} (${v.level_label})</td>
                <td>${v.department_name}</td>
                <td>${v.city}</td>
                <td><span class="badge badge-${v.move_category.includes("Promotion") ? "emerald" : "cyan"}">${v.move_category}</span></td>
                <td>${fmtUSD(v.target_salary_usd)}</td>
              </tr>
            `).join("") : `<tr><td colspan="6" style="color:var(--on-surface-muted);">No matching open vacancies in ${e.region}.</td></tr>`}
          </tbody>
        </table>
      </div>
    `;
  } else if (type === "training") {
    const tna = d.training_need_analysis;
    title = `Training Need Analysis & LMS Course Integration — ${e.full_name}`;
    subtitle = `Skill gap comparison vs. Role Requirements & Top-Performing Peers (Rating 4–5)`;
    html = `
      <div style="display:flex;justify-content:flex-end;">
        <a class="btn btn-primary btn-sm" href="/lms?emp=${e.employee_id}" target="_blank">📚 Open Full LMS &amp; Skills Portal in New Tab ↗</a>
      </div>
      <div class="detail-grid-2">
        <div class="detail-box">
          <h3>Role Skill Profile vs. Top-Peer Benchmark</h3>
          <table class="data-table">
            <thead><tr><th>Skill</th><th>Current</th><th>Required</th><th>Top Peers</th><th>Gap</th></tr></thead>
            <tbody>
              ${tna.role_skills.map((s) => `
                <tr>
                  <td><b>${s.skill_name}</b></td>
                  <td>L${s.current_proficiency}</td>
                  <td>L${s.required_proficiency}</td>
                  <td>L${s.peer_top_avg}</td>
                  <td><span class="badge badge-${s.gap > 0 ? "rose" : "emerald"}">${s.gap > 0 ? "-" + s.gap : "Met"}</span></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
        <div class="detail-box">
          <h3>AI Recommended LMS Programs (Assign Live)</h3>
          <table class="data-table">
            <thead><tr><th>Program</th><th>Priority</th><th>Est. Lift</th><th>Action</th></tr></thead>
            <tbody>
              ${tna.recommended_courses.map((c) => `
                <tr>
                  <td><b>${c.program_name}</b><br/><span style="font-size:11.5px;color:var(--on-surface-muted);">${c.delivery_mode} · ${c.duration_hours}h · ${fmtUSD(c.cost_per_seat_usd)}</span></td>
                  <td><span class="badge badge-amber">${c.priority}</span></td>
                  <td style="color:var(--emerald);font-weight:700;">+${c.expected_mbo_lift_pts} pts</td>
                  <td><button class="btn btn-emerald btn-sm btn-enroll-lms" data-prog="${c.program_id}">Assign LMS</button></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  $("modal-title").textContent = title;
  $("modal-subtitle").textContent = subtitle;
  $("modal-body").innerHTML = html;
  $("modal-overlay").classList.add("open");

  const saveFbBtn = $("btn-save-fb");
  if (saveFbBtn) {
    saveFbBtn.onclick = async () => {
      const txt = $("edit-fb-text").value.trim();
      if (!txt) return;
      await apiPost(`/api/employee/${STATE.currentEmployeeId}/feedback`, { feedback_text: txt });
      showToast("✓ Manager feedback saved & AI Manager Happiness recalculated live!");
      await loadEmployeeDashboard(STATE.currentEmployeeId, false);
    };
  }
  const backfillBtn = $("btn-open-backfill");
  if (backfillBtn) {
    backfillBtn.onclick = async () => {
      const res = await apiPost(`/api/employee/${STATE.currentEmployeeId}/open-backfill`, { req_type: "Backfill - Attrition" });
      showToast(`✓ Opened live ATS Requisition ${res.req_code} in job_requisitions!`);
      await loadEmployeeDashboard(STATE.currentEmployeeId, false);
    };
  }
  document.querySelectorAll(".btn-enroll-lms").forEach((btn) => {
    btn.onclick = async () => {
      const pid = Number(btn.dataset.prog);
      const res = await apiPost(`/api/employee/${STATE.currentEmployeeId}/enroll-lms`, { program_id: pid });
      showToast(`✓ Assigned "${res.program_name}" in LMS (Enrollment #${res.enrollment_id})!`);
      await loadEmployeeDashboard(STATE.currentEmployeeId, false);
    };
  });
}

function closeModal() {
  STATE.activeModal = null;
  $("modal-overlay").classList.remove("open");
}

// -----------------------------------------------------------------------------
// EVENT LISTENERS
// -----------------------------------------------------------------------------
$("dept-select").addEventListener("change", () => {
  loadEmployees();
  loadWatchlist();
});
$("emp-search").addEventListener("input", () => {
  clearTimeout(window._searchTimer);
  window._searchTimer = setTimeout(loadEmployees, 220);
});
$("emp-select").addEventListener("change", (ev) => {
  if (ev.target.value) {
    STATE.overrideHike = null;
    STATE.overrideRating = null;
    STATE.overridePromote = null;
    loadEmployeeDashboard(ev.target.value, true);
  }
});

document.querySelectorAll("#filter-pills .pill").forEach((p) => {
  p.addEventListener("click", () => {
    document.querySelectorAll("#filter-pills .pill").forEach((x) => x.classList.remove("active"));
    p.classList.add("active");
    STATE.currentFilter = p.dataset.filter;
    loadEmployees();
  });
});

$("watchlist-toggle").addEventListener("click", () => {
  const b = $("watchlist-body");
  b.classList.toggle("collapsed");
  $("watchlist-toggle-lbl").textContent = b.classList.contains("collapsed") ? "▼ Expand" : "▲ Collapse";
});

let simTimer = null;
function triggerSimUpdate() {
  STATE.overrideRating = Number($("sim-rating").value);
  STATE.overrideHike = Number($("sim-hike").value);
  STATE.overridePromote = $("sim-promote").checked;
  $("sim-rating-val").textContent = STATE.overrideRating.toFixed(1);
  $("sim-hike-val").textContent = STATE.overrideHike.toFixed(1) + "%";
  clearTimeout(simTimer);
  simTimer = setTimeout(() => loadEmployeeDashboard(STATE.currentEmployeeId, false), 90);
}
$("sim-rating").addEventListener("input", triggerSimUpdate);
$("sim-hike").addEventListener("input", triggerSimUpdate);
$("sim-promote").addEventListener("change", triggerSimUpdate);

$("btn-reset-ai").addEventListener("click", () => {
  STATE.overrideHike = null;
  STATE.overrideRating = null;
  STATE.overridePromote = null;
  loadEmployeeDashboard(STATE.currentEmployeeId, true);
  showToast("↺ Reset to AI Recommended Appraisal & Hike");
});

$("btn-commit-hris").addEventListener("click", async () => {
  if (!STATE.currentEmployeeId) return;
  const res = await apiPost(`/api/employee/${STATE.currentEmployeeId}/commit-appraisal`, {
    rating: Number($("sim-rating").value),
    hike_pct: Number($("sim-hike").value),
    promote: $("sim-promote").checked,
  });
  showToast(`✓ Committed Rating ${res.rating}/5 & ${res.hike_pct}% Hike to HRIS Payroll (FY${res.cycle_year})!`);
  await loadEmployeeDashboard(STATE.currentEmployeeId, false);
});

document.querySelectorAll(".card.clickable, .hero-kpi").forEach((el) => {
  el.addEventListener("click", () => openModal(el.dataset.modal));
});
$("memory-ribbon").addEventListener("click", () => openModal("memory"));
$("modal-close").addEventListener("click", closeModal);
$("modal-overlay").addEventListener("click", (ev) => {
  if (ev.target === $("modal-overlay")) closeModal();
});
document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") closeModal();
});

init();
