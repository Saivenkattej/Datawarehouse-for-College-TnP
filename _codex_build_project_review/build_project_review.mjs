import fs from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { Presentation, PresentationFile } from "@oai/artifact-tool";

const SKILL_DIR = "C:/Users/dell/.codex/plugins/cache/openai-primary-runtime/presentations/26.1025.11240/skills/presentations";
const RUNTIME_PYTHON = "C:/Users/dell/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe";
const workspaceDir = "C:/Users/dell/Desktop/DATAWAREHOUSE";
const TMP_DIR = path.join(workspaceDir, "_codex_build_project_review");
const OUTPUT_DIR = path.join(workspaceDir, "project_review_output");
const FINAL_PPTX = path.join(OUTPUT_DIR, "Campus_Data_Hub_Project_Review_Final.pptx");

const { resolvePresentationFont, applyPresentationChartFont, finalizePresentation } = await import(
  pathToFileURL(path.join(SKILL_DIR, "container_tools/artifact_tool_utils.mjs")).href,
);
const fontFamily = resolvePresentationFont();

const W = 1280, H = 720;
const C = {
  navy: "#112B45", navy2: "#1B3D5B", blue: "#1B6CA8", orange: "#F28C28",
  ink: "#24384D", muted: "#63788C", pale: "#F4F7FA", white: "#FFFFFF",
  line: "#DCE5ED", bluePale: "#EAF3FB", orangePale: "#FFF2E2", green: "#287D56",
};
const ppt = Presentation.create({ slideSize: { width: W, height: H } });

function shape(slide, geometry, name, left, top, width, height, fill = "none", stroke = "none", lineWidth = 0) {
  return slide.shapes.add({
    geometry, name,
    position: { left, top, width, height },
    fill,
    line: { style: "solid", fill: stroke, width: lineWidth },
  });
}

function text(slide, name, value, left, top, width, height, options = {}) {
  const box = shape(slide, "textbox", name, left, top, width, height, "none", "none", 0);
  box.text = value;
  box.text.style = {
    typeface: fontFamily,
    fontSize: options.size ?? 22,
    bold: options.bold ?? false,
    color: options.color ?? C.ink,
    alignment: options.align ?? "left",
    verticalAlignment: options.valign ?? "top",
    wrap: "square",
    autoFit: "none",
    insets: 0,
  };
  return box;
}

function line(slide, name, left, top, width, height, fill) {
  return shape(slide, "rect", name, left, top, width, height, fill, "none", 0);
}

function baseSlide(title, subtitle, number, opts = {}) {
  const slide = ppt.slides.add();
  slide.background.fill = opts.dark ? C.navy : C.pale;
  if (opts.dark) return slide;
  line(slide, `s${number}-orange-rule`, 66, 48, 46, 5, C.orange);
  text(slide, `s${number}-title`, title, 66, 72, 1136, 56, { size: 40, bold: true, color: C.navy });
  if (subtitle) text(slide, `s${number}-subtitle`, subtitle, 66, 132, 1120, 36, { size: 20, color: C.muted });
  line(slide, `s${number}-footer-rule`, 66, 663, 1148, 1, C.line);
  text(slide, `s${number}-footer`, "CAMPUS DATA HUB  /  PROJECT REVIEW", 66, 676, 600, 20, { size: 13, bold: true, color: C.muted });
  text(slide, `s${number}-page`, String(number).padStart(2, "0"), 1165, 674, 48, 22, { size: 14, bold: true, color: C.blue, align: "right" });
  return slide;
}

function note(slide, value) { slide.speakerNotes.text = value; }

// 1. Cover
{
  const s = ppt.slides.add();
  s.background.fill = C.navy;
  line(s, "cover-orange-accent", 82, 106, 8, 370, C.orange);
  text(s, "cover-overline", "COLLEGE PLACEMENT DATA WAREHOUSE", 116, 112, 700, 34, { size: 18, bold: true, color: "#F8B66B" });
  text(s, "cover-title", "Campus Data Hub", 112, 184, 1030, 90, { size: 66, bold: true, color: C.white });
  text(s, "cover-subtitle", "Project Review", 116, 294, 760, 56, { size: 39, color: "#D8E5F0" });
  line(s, "cover-short-rule", 116, 390, 86, 4, C.orange);
  text(s, "cover-detail", "Data ingestion  ·  Placement analytics  ·  Role-based access", 116, 416, 880, 42, { size: 22, color: "#D8E5F0" });
  text(s, "cover-date", "27 October 2026", 116, 596, 400, 28, { size: 17, color: "#AFC3D5" });
  note(s, "Project review of the local Campus Data Hub implementation. Demo figures in this deck are synthetic/local test data, not official institutional outcomes.");
}

// 2. Project brief
{
  const s = baseSlide("Project overview", "A single application connects uploaded files to trusted placement views.", 2);
  text(s, "s2-thesis", "Campus Data Hub is a Django-based warehouse for importing, cleaning, storing and exploring college placement data.", 68, 196, 1110, 80, { size: 30, bold: true, color: C.navy });
  const cols = [
    ["01", "COLLECT", "Accept common files even when their headers differ."],
    ["02", "STANDARDIZE", "Preview, map, validate and de-duplicate records before loading."],
    ["03", "USE", "Explore outcomes by cohort, department, employer and opportunity."],
  ];
  const x = [68, 456, 844];
  cols.forEach((item, i) => {
    if (i) line(s, `s2-divider-${i}`, x[i] - 24, 340, 1, 178, C.line);
    text(s, `s2-num-${i}`, item[0], x[i], 348, 72, 32, { size: 17, bold: true, color: C.orange });
    text(s, `s2-head-${i}`, item[1], x[i], 386, 315, 34, { size: 22, bold: true, color: C.blue });
    text(s, `s2-body-${i}`, item[2], x[i], 430, 330, 88, { size: 21, color: C.ink });
  });
  text(s, "s2-review-lens", "Review lens: reliable ingestion → usable reporting → controlled access", 68, 584, 1100, 34, { size: 20, bold: true, color: C.navy });
  note(s, "Source: project README.md and the current Django app structure. The system is a local college placement data warehouse implemented with Django, pandas and a relational database.");
}

// 3. Need and scope
{
  const s = baseSlide("Problem and project scope", "The project addresses inconsistent placement files and fragmented reporting.", 3);
  text(s, "s3-left-heading", "THE DATA CHALLENGE", 72, 200, 410, 32, { size: 17, bold: true, color: C.orange });
  text(s, "s3-left-body", "Different source files use different headers, formats and levels of completeness. Repeated uploads can also duplicate records or leave dashboards out of sync.", 72, 250, 430, 170, { size: 25, color: C.navy });
  line(s, "s3-divider", 540, 196, 1, 360, C.line);
  text(s, "s3-right-heading", "WHAT THE PROJECT DELIVERS", 592, 200, 560, 32, { size: 17, bold: true, color: C.blue });
  const rows = [
    ["01", "Flexible ingestion", "CSV, TSV, Excel, JSON and JSONL, with manual field mapping."],
    ["02", "Shared placement model", "Students, companies and placement records feed consistent summaries."],
    ["03", "Self-service views", "Dashboards, filters, student directory, dataset catalog and export."],
  ];
  rows.forEach((r, i) => {
    const y = 250 + i * 102;
    text(s, `s3-row-${i}-n`, r[0], 592, y, 46, 30, { size: 16, bold: true, color: C.orange });
    text(s, `s3-row-${i}-title`, r[1], 646, y - 2, 500, 30, { size: 22, bold: true, color: C.navy });
    text(s, `s3-row-${i}-body`, r[2], 646, y + 34, 500, 54, { size: 18, color: C.muted });
  });
  note(s, "Scope summary from README.md, tnp/etl/loader.py and tnp/views.py. Uploads can retain arbitrary cleaned source rows while recognized fields also synchronize to standard placement dimensions.");
}

// 4. Architecture
{
  const s = baseSlide("Application architecture", "A browser request and a data upload follow separate paths into the same warehouse.", 4);
  const nodes = [
    { x: 74, w: 230, title: "USERS", body: "Admin / faculty\nStudents", fill: C.white, stroke: C.line },
    { x: 354, w: 245, title: "DJANGO APP", body: "Authentication\nPages, filters, exports", fill: C.bluePale, stroke: "#BBD5E9" },
    { x: 650, w: 245, title: "DATA PIPELINE", body: "pandas readers\nClean, map, validate", fill: C.orangePale, stroke: "#F4D1A7" },
    { x: 946, w: 260, title: "RELATIONAL STORE", body: "SQLite local demo\nPostgreSQL configurable", fill: C.white, stroke: C.line },
  ];
  const boxes = nodes.map((n, i) => {
    const b = shape(s, "roundRect", `s4-node-${i}`, n.x, 252, n.w, 188, n.fill, n.stroke, 1.3);
    b.borderRadius = 16;
    text(s, `s4-node-${i}-title`, n.title, n.x + 20, 275, n.w - 40, 28, { size: 16, bold: true, color: i === 2 ? "#B66512" : C.blue });
    text(s, `s4-node-${i}-body`, n.body, n.x + 20, 324, n.w - 40, 74, { size: 21, bold: true, color: C.navy });
    return b;
  });
  [316, 611, 908].forEach((x, i) => text(s, `s4-arrow-${i}`, "→", x, 324, 30, 40, { size: 32, bold: true, color: C.orange, align: "center" }));
  text(s, "s4-store-caption", "Core records", 950, 464, 245, 26, { size: 16, bold: true, color: C.muted });
  text(s, "s4-store-list", "Student  ·  Company  ·  Placement\nDataset  ·  Source rows  ·  ETL job", 950, 495, 265, 60, { size: 18, color: C.ink });
  text(s, "s4-output-title", "REPORTING", 74, 503, 160, 25, { size: 16, bold: true, color: C.orange });
  text(s, "s4-output", "Dashboard  /  Analytics  /  OLAP  /  Directory  /  Catalog  /  CSV export", 74, 539, 820, 34, { size: 20, bold: true, color: C.navy });
  text(s, "s4-chart-note", "Chart.js charts load from a public CDN; tables and core pages remain server-rendered.", 74, 594, 950, 26, { size: 16, color: C.muted });
  note(s, "Sources: config/settings.py, config/urls.py, tnp/views.py, tnp/etl/loader.py, tnp/models.py. SQLite is the default local database; environment variables support PostgreSQL configuration.");
}

// 5. Ingestion workflow
{
  const s = baseSlide("Universal data ingestion", "The preview step makes mapping and data quality visible before import.", 5);
  text(s, "s5-formats-label", "SUPPORTED FORMATS", 74, 194, 210, 27, { size: 16, bold: true, color: C.orange });
  text(s, "s5-formats", "CSV  ·  TSV  ·  XLS/XLSX  ·  JSON  ·  JSONL", 294, 190, 852, 34, { size: 22, bold: true, color: C.navy });
  const stages = [
    ["1", "Upload", "Department\nOpportunity\nCohort year"],
    ["2", "Preview", "Sample rows\nDetected columns\nImport impact"],
    ["3", "Map & clean", "Aliases or manual map\nTrim blanks\nRemove exact duplicates"],
    ["4", "Validate", "Required fields\nEmail / CGPA / package\nPlacement eligibility"],
    ["5", "Load", "Rows retained\nDimensions updated\nRun recorded"],
  ];
  const sx = [74, 310, 546, 782, 1018];
  stages.forEach((a, i) => {
    const b = shape(s, "roundRect", `s5-stage-${i}`, sx[i], 272, 188, 234, i === 4 ? C.navy : C.white, i === 4 ? C.navy : C.line, 1.2);
    b.borderRadius = 14;
    text(s, `s5-step-${i}`, a[0], sx[i] + 18, 292, 34, 28, { size: 17, bold: true, color: C.orange });
    text(s, `s5-title-${i}`, a[1], sx[i] + 18, 333, 154, 32, { size: 22, bold: true, color: i === 4 ? C.white : C.navy });
    text(s, `s5-body-${i}`, a[2], sx[i] + 18, 382, 154, 98, { size: 17, color: i === 4 ? "#D8E5F0" : C.muted });
    if (i < stages.length - 1) text(s, `s5-arrow-${i}`, "→", sx[i] + 193, 360, 40, 38, { size: 29, bold: true, color: C.orange, align: "center" });
  });
  text(s, "s5-guardrail", "Upload size limit: 50 MB  ·  Repeat keys refresh matching student, company and placement records.", 74, 555, 1100, 34, { size: 18, color: C.ink });
  note(s, "Sources: tnp/etl/loader.py and tnp/templates/tnp/universal_upload.html. Supported formats and validation rules were confirmed from the current implementation.");
}

// 6. Data model
{
  const s = baseSlide("Warehouse data model", "Placement is the measurable event; student and company records provide its context.", 6);
  const boxes = [
    { x: 86, y: 244, w: 302, h: 182, title: "STUDENT", fields: "roll_no · name · department\ncohort year · CGPA · email", fill: C.bluePale },
    { x: 489, y: 244, w: 302, h: 182, title: "PLACEMENT", fields: "student key · company key\npackage · opportunity\nplacement year · status", fill: C.orangePale },
    { x: 892, y: 244, w: 302, h: 182, title: "COMPANY", fields: "company name\nindustry · location", fill: C.bluePale },
  ];
  const models = boxes.map((b, i) => {
    const box = shape(s, "roundRect", `s6-model-${i}`, b.x, b.y, b.w, b.h, b.fill, C.line, 1.2);
    box.borderRadius = 15;
    text(s, `s6-model-title-${i}`, b.title, b.x + 20, b.y + 20, b.w - 40, 28, { size: 17, bold: true, color: i === 1 ? "#B66512" : C.blue });
    text(s, `s6-model-fields-${i}`, b.fields, b.x + 20, b.y + 68, b.w - 40, 85, { size: 19, color: C.navy });
    return box;
  });
  s.shapes.connect(models[0], models[1], { kind: "straight", fromSide: "right", toSide: "left", line: { style: "solid", fill: C.blue, width: 2 }, head: { type: "arrow", width: "sm", length: "sm" } });
  s.shapes.connect(models[2], models[1], { kind: "straight", fromSide: "left", toSide: "right", line: { style: "solid", fill: C.blue, width: 2 }, head: { type: "arrow", width: "sm", length: "sm" } });
  text(s, "s6-rel-left", "student FK", 390, 204, 100, 24, { size: 14, color: C.muted, align: "center" });
  text(s, "s6-rel-right", "company FK", 780, 204, 110, 24, { size: 14, color: C.muted, align: "center" });
  line(s, "s6-support-rule", 86, 470, 1108, 1, C.line);
  text(s, "s6-support-label", "INGESTION RECORD", 88, 494, 206, 26, { size: 16, bold: true, color: C.orange });
  text(s, "s6-support", "WarehouseDataset tracks source metadata  →  WarehouseRecord keeps cleaned rows  →  ETLJob records the run and uploader.", 88, 534, 1090, 58, { size: 20, color: C.navy });
  note(s, "Source: tnp/models.py. Student, Company and Placement form the operational reporting dimensions; WarehouseDataset, WarehouseRecord and ETLJob preserve ingestion data and history.");
}

// 7. Local demo metrics
{
  const s = baseSlide("Current demo-data snapshot", "Metrics read from the local database on 27 October 2026; records are synthetic test data.", 7);
  text(s, "s7-kpi-large", "4,520", 74, 211, 270, 86, { size: 64, bold: true, color: C.navy });
  text(s, "s7-kpi-label", "student records", 78, 300, 250, 30, { size: 20, color: C.muted });
  line(s, "s7-orange-divider", 78, 360, 52, 4, C.orange);
  text(s, "s7-placement", "3,616 placed students", 78, 388, 370, 35, { size: 25, bold: true, color: C.blue });
  text(s, "s7-rate", "80.0% placement rate", 78, 438, 370, 35, { size: 25, bold: true, color: C.navy });
  text(s, "s7-package", "₹10.42 LPA average  ·  ₹18.00 LPA highest", 78, 490, 430, 54, { size: 19, color: C.ink });
  text(s, "s7-more", "41 companies  ·  7 datasets  ·  5,550 retained source rows", 78, 565, 470, 49, { size: 17, color: C.muted });
  text(s, "s7-chart-title", "Placement rate by graduating cohort", 568, 194, 620, 34, { size: 22, bold: true, color: C.navy });
  const chart = s.charts.add("bar", {
    position: { left: 548, top: 231, width: 650, height: 355 },
    categories: ["2022", "2023", "2024", "2025"],
    series: [{
      name: "Placed students",
      values: [0.8, 0.8, 0.8, 0.8],
      fill: C.blue,
      points: [{ idx: 3, fill: C.orange }],
      valuesFormatCode: "0.0%",
    }],
    barOptions: { direction: "column", grouping: "clustered", gapWidth: 90 },
    hasLegend: false,
    chartFill: "none",
    chartLine: { style: "solid", fill: "none", width: 0 },
    plotAreaFill: "none",
    plotAreaLine: { style: "solid", fill: "none", width: 0 },
    xAxis: { textStyle: { fontSize: 17, fill: C.muted }, line: { style: "solid", fill: C.line, width: 1 } },
    yAxis: { min: 0, max: 1, majorUnit: 0.2, numberFormatCode: "0%", textStyle: { fontSize: 15, fill: C.muted }, majorGridlines: { style: "solid", fill: C.line, width: 1 }, line: { style: "solid", fill: "none", width: 0 } },
    dataLabels: { showValue: true, position: "outEnd", numberFormatCode: "0.0%", textStyle: { fontSize: 16, fill: C.navy, bold: true } },
  });
  applyPresentationChartFont(chart, { fontFamily });
  text(s, "s7-data-note", "Cohorts in the database: 2022–2025. A 2026 filter is available, but no 2026 student records are loaded.", 568, 600, 640, 34, { size: 15, color: C.muted });
  note(s, "Source: local db.sqlite3, queried 27 October 2026. Counts: 4,520 students; 3,616 distinct placed students; 3,616 job placements; 41 companies; 7 datasets; 5,550 WarehouseRecord rows. Average package is ₹10.4218 LPA and maximum is ₹18 LPA. Cohorts: 2022 (900/1,125), 2023 (916/1,145), 2024 (900/1,125), 2025 (900/1,125). This is synthetic local test data and must not be presented as actual college outcomes.");
}

// 8. Access model
{
  const s = baseSlide("Role-based access", "Separate sign-in paths lead to a shared warehouse experience for approved users.", 8);
  const roles = [
    { x: 76, title: "ADMIN", accent: C.blue, body: "Manage users and approvals\nUpload and preview datasets\nView dashboards, catalog, ETL history\nExport filtered placement records" },
    { x: 470, title: "FACULTY", accent: C.orange, body: "Register; administrator approves\nFaculty login and profile page\nStaff-level warehouse access\nDepartment and student records" },
    { x: 864, title: "STUDENT", accent: C.blue, body: "Register using a warehouse roll\nSee own academic profile\nBrowse college-wide placements\nFilter by department, year, name" },
  ];
  roles.forEach((r, i) => {
    if (i) line(s, `s8-divider-${i}`, r.x - 28, 226, 1, 310, C.line);
    text(s, `s8-role-${i}`, r.title, r.x, 230, 310, 34, { size: 18, bold: true, color: r.accent });
    line(s, `s8-mark-${i}`, r.x, 280, 42, 4, i === 1 ? C.orange : C.blue);
    text(s, `s8-body-${i}`, r.body, r.x, 316, 320, 165, { size: 20, color: C.navy });
  });
  text(s, "s8-review-policy", "Review point: student accounts currently see full college placement details, as configured for this project.", 76, 560, 1100, 48, { size: 18, bold: true, color: C.ink });
  note(s, "Sources: tnp/forms.py, tnp/views.py and tnp/templates/tnp/base.html. Faculty registrations are inactive until admin approval. Student accounts are linked to existing roll-number records. Project decision: student users can view all placement details.");
}

// 9. Quality and readiness
{
  const s = baseSlide("Verification and release readiness", "Current code checks pass; data governance and production setup remain review items.", 9);
  text(s, "s9-verified-label", "VERIFIED IN THE PROJECT", 76, 203, 480, 28, { size: 16, bold: true, color: C.blue });
  const verified = [
    "Django system check: no issues found",
    "Model / migration consistency: no pending changes",
    "CSV, TSV, Excel, JSON and JSONL previews: accepted",
    "Import flow includes mapping, quality checks and duplicate handling",
  ];
  verified.forEach((v, i) => {
    const y = 253 + i * 62;
    text(s, `s9-check-${i}`, "✓", 78, y, 28, 32, { size: 22, bold: true, color: C.green });
    text(s, `s9-checktext-${i}`, v, 116, y + 1, 470, 42, { size: 18, color: C.ink });
  });
  line(s, "s9-divider", 636, 200, 1, 380, C.line);
  text(s, "s9-open-label", "BEFORE A REAL DEPLOYMENT", 690, 203, 470, 28, { size: 16, bold: true, color: C.orange });
  const opens = [
    "Replace synthetic data with approved college records",
    "Add automated regression coverage for auth, upload and filters",
    "Set DEBUG off; use a strong secret, valid hosts and HTTPS",
    "Review failed historical ETL runs before operational use",
  ];
  opens.forEach((v, i) => {
    const y = 253 + i * 62;
    text(s, `s9-open-num-${i}`, `0${i + 1}`, 690, y, 38, 28, { size: 15, bold: true, color: C.orange });
    text(s, `s9-opentext-${i}`, v, 740, y, 430, 48, { size: 18, color: C.ink });
  });
  text(s, "s9-testdata-note", "Local demo database: 8 successful and 9 failed ETL history entries; failures are retained for review.", 76, 572, 1090, 28, { size: 15, color: C.muted });
  note(s, "Django system check and migration check were run during the project review and passed. The included duplicate samples were previewed in CSV, TSV, XLSX, JSON and JSONL, each with 500 unique rows and 25 exact duplicates removed. Current local database contains eight SUCCESS and nine FAILED ETLJob entries; these may be historical development attempts. The tests module is a placeholder. Production settings default to DEBUG=true and a local development secret unless environment variables are changed.");
}

// 10. Review close
{
  const s = ppt.slides.add();
  s.background.fill = C.navy;
  line(s, "s10-orange-accent", 80, 84, 64, 5, C.orange);
  text(s, "s10-title", "Review priorities", 80, 122, 1040, 64, { size: 46, bold: true, color: C.white });
  text(s, "s10-intro", "Three decisions move the project from a working demo to a dependable college service.", 80, 197, 1040, 42, { size: 23, color: "#D8E5F0" });
  const next = [
    ["01", "Data", "Confirm year definitions and approve the production source dataset."],
    ["02", "Access", "Review faculty scope, student-wide placement visibility and export permissions."],
    ["03", "Operations", "Add repeatable checks, deployment secrets, HTTPS and backup procedures."],
  ];
  next.forEach((r, i) => {
    const y = 300 + i * 104;
    text(s, `s10-n-${i}`, r[0], 84, y, 54, 32, { size: 17, bold: true, color: "#F8B66B" });
    text(s, `s10-h-${i}`, r[1], 152, y - 2, 210, 34, { size: 24, bold: true, color: C.white });
    text(s, `s10-b-${i}`, r[2], 378, y, 770, 54, { size: 21, color: "#D8E5F0" });
    if (i < 2) line(s, `s10-rule-${i}`, 152, y + 70, 980, 1, "#36516B");
  });
  text(s, "s10-closing", "Campus Data Hub  ·  Project Review  ·  October 2026", 80, 652, 900, 26, { size: 15, color: "#AFC3D5" });
  note(s, "Suggested review discussion: confirm cohort and placement year semantics; validate the scope of student and faculty visibility; agree how synthetic seed data will be replaced; define acceptance coverage before deployment.");
}

await fs.mkdir(TMP_DIR, { recursive: true });
await fs.mkdir(OUTPUT_DIR, { recursive: true });

for (let i = 0; i < ppt.slides.items.length; i++) {
  const slide = ppt.slides.items[i];
  const blob = await ppt.export({ slide, format: "png", scale: 1 });
  await fs.writeFile(path.join(TMP_DIR, `slide-${String(i + 1).padStart(2, "0")}.png`), new Uint8Array(await blob.arrayBuffer()));
}
const montage = await ppt.export({ format: "webp", montage: true });
await fs.writeFile(path.join(TMP_DIR, "montage.webp"), new Uint8Array(await montage.arrayBuffer()));

const candidatePath = path.join(TMP_DIR, "candidate.pptx");
await (await PresentationFile.exportPptx(ppt)).save(candidatePath);

const requirements = {
  explicitTotalSlideCount: 10,
  requiredNativeChartOwnerSlides: [7],
  requiredNativeTableOwnerSlides: [],
  materializeLiteralChartWorkbooks: true,
  nativeChartTargetApplication: "powerpoint",
};
const expectedSlideSizeEmu = "12192000,6858000";
const result = await finalizePresentation({
  ...requirements,
  workspaceDir,
  candidatePath,
  finalPath: FINAL_PPTX,
  pythonExecutable: RUNTIME_PYTHON,
  integrityValidatorPath: path.join(SKILL_DIR, "container_tools/inspect_presentation_package_integrity.py"),
  layoutValidatorPath: path.join(SKILL_DIR, "container_tools/inspect_presentation_layout_geometry.py"),
  layoutArgs: [
    "--expected-slide-size-emu", expectedSlideSizeEmu,
    "--validate-bullet-geometry",
    "--validate-heading-fit",
  ],
  fontPolicy: { basis: "design", families: [fontFamily] },
  verifyArtifactToolImport: true,
  receiptPath: path.join(TMP_DIR, "Campus_Data_Hub_Project_Review_Final.validation.json"),
});
console.log(JSON.stringify({ finalPath: FINAL_PPTX, slideCount: ppt.slides.items.length, fontFamily, result }, null, 2));
