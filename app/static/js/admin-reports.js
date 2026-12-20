/*
 * app/static/js/admin-reports.js
 * Purpose: "Reports" page. Sends the two dates to GET /api/admin/reports and
 * shows the answer. The SERVER checks the dates and calculates every number.
 */

(function () {
  "use strict";

  const { el, clear, plural } = AdminApp;
  const DATES = ["from", "to"];
  const STATUSES = ["Open", "In Progress", "Resolved", "Closed"];

  const form = document.getElementById("report-form");
  const clearButton = document.getElementById("clear-dates");
  const period = document.getElementById("report-period");
  const message = document.getElementById("report-message");
  const report = document.getElementById("report");

  let requestNumber = 0;

  function fill(id, node) {
    const box = document.getElementById(id);
    clear(box);
    box.appendChild(node);
  }

  /** "Complaints submitted from 1 Dec 2026 to 20 Dec 2026" */
  function periodText(params) {
    const day = (name) => AdminApp.formatDate(params.get(name) + "T00:00"); // midnight on this computer
    if (!params.has("from") && !params.has("to")) return "All complaints";
    return "Complaints submitted" + (params.has("from") ? " from " + day("from") : "") +
      (params.has("to") ? (params.has("from") ? " to " : " until ") + day("to") : "");
  }

  function averageText(summary) {
    if (summary.average_days === null) return "Average time to resolve: –";
    const days = summary.average_days < 0.1 ? "less than 0.1 days" : summary.average_days + " days";
    return "Average time to resolve: " + days + " (" + summary.resolved + " resolved or closed " +
      (summary.resolved === 1 ? "complaint" : "complaints") + ")";
  }

  function showReport(json) {
    const summary = json.summary;
    const numbers = { total: summary.total, ...summary.by_status };
    Object.entries(numbers).forEach(([name, count]) => {
      document.querySelector('[data-stat="' + name + '"]').textContent = count;
    });
    document.getElementById("report-unassigned").textContent =
      plural(summary.unassigned, "complaint") + (summary.unassigned === 1 ? " is" : " are") +
      " not assigned to anybody.";
    document.getElementById("report-average").textContent = averageText(summary);

    fill("report-departments", json.departments.length
      ? AdminApp.table("Complaints by department",
        ["Department", "Total", ...STATUSES, "Not assigned"],
        json.departments.map((d) =>
          [d.name, d.total, ...STATUSES.map((s) => d.by_status[s]), d.unassigned].map(String)))
      : AdminApp.emptyState("No departments yet", "Add them on the Departments page."));
    fill("report-categories", json.categories.length
      ? AdminApp.table("Complaints by category", ["Category", "Department", "Complaints"],
        json.categories.map((c) => [c.name, c.department, String(c.total)]))
      : AdminApp.emptyState("No complaints", "No complaint was submitted in this period."));
    report.hidden = false;
  }

  function load() {
    const params = AdminApp.writeFilters(form, DATES);
    clearButton.hidden = DATES.every((name) => !params.has(name));
    clear(message);
    period.textContent = "Loading…";

    // If an older answer arrives after a newer one, it is ignored.
    requestNumber += 1;
    const thisRequest = requestNumber;
    AdminApp.request("GET", "/api/admin/reports?" + params)
      .then((json) => {
        if (thisRequest !== requestNumber) return;
        showReport(json);
        period.textContent = periodText(params);
      })
      .catch((error) => {
        if (thisRequest !== requestNumber) return;
        report.hidden = true; // never show numbers of another period
        period.textContent = "";
        if (error instanceof AdminApp.ApiError && error.status === 400) {
          AdminApp.showMessage(message, "error", error.body.error);
        } else {
          message.appendChild(AdminApp.errorMessage("Sorry, the report could not be loaded."));
        }
      });
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault(); // the form never leaves the page
    load();
  });
  clearButton.addEventListener("click", () => {
    DATES.forEach((name) => { form.elements[name].value = ""; });
    load();
    form.elements.from.focus();
  });

  AdminApp.readFilters(form, DATES);
  load();
})();
