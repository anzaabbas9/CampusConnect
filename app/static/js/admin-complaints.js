/*
 * app/static/js/admin-complaints.js
 * Purpose: "Complaints" page. The SERVER searches, filters and sorts
 * (GET /api/admin/complaints), because this list contains the complaints of
 * the whole university. This script sends the filters and shows the answer.
 */

(function () {
  "use strict";

  const { el, clear } = AdminApp;
  const FILTERS = ["q", "department", "category", "status", "assigned"];
  const TYPING_PAUSE_MS = 300; // do not send a request for every letter

  const form = document.getElementById("filters");
  const fields = form.elements;
  const summary = document.getElementById("results-summary");
  const clearButton = document.getElementById("clear-filters");
  const results = document.getElementById("complaint-results");

  let options = { departments: [], categories: [], statuses: [] };
  let requestNumber = 0;
  let typingTimer = null;

  /** Categories of the chosen department, or of all departments in groups
   *  (names such as "Other" exist in several departments). */
  function showCategories() {
    const chosen = fields.category.value;
    clear(fields.category);
    fields.category.appendChild(el("option", { value: "", text: "All categories" }));
    options.departments
      .filter((d) => !fields.department.value || String(d.id) === fields.department.value)
      .forEach((d) => {
        const group = el("optgroup", { label: d.name });
        AdminApp.addOptions(group, options.categories.filter((c) => c.department_id === d.id));
        fields.category.appendChild(group);
      });
    fields.category.value = chosen;
    // The old category belongs to another department: show all again.
    if (fields.category.selectedIndex < 0) fields.category.value = "";
  }

  function tableRow(c) {
    return [
      "#" + c.id,
      el("a", { href: AdminApp.complaintUrl(c.id), text: c.title }),
      c.student_name,
      c.department,
      c.category,
      AdminApp.statusBadge(c.status),
      c.assigned_to || el("span", { className: "not-assigned", text: "Not assigned" }),
      AdminApp.formatDate(c.created_at),
      AdminApp.formatDate(c.updated_at)
    ];
  }

  function showResults(complaints, total) {
    summary.textContent = "Showing " + complaints.length + " of " + AdminApp.plural(total, "complaint");
    clear(results);
    if (total === 0) {
      results.appendChild(AdminApp.emptyState("No complaints yet", "Complaints appear here when students submit them."));
    } else if (complaints.length === 0) {
      results.appendChild(AdminApp.emptyState("No matching complaints", "Try a different search word or clear the filters."));
    } else {
      results.appendChild(AdminApp.table("Complaints",
        ["ID", "Title", "Student", "Department", "Category", "Status", "Assigned to", "Submitted", "Updated"],
        complaints.map(tableRow)));
    }
  }

  function showError() {
    summary.textContent = "";
    clear(results);
    results.appendChild(AdminApp.errorMessage("Sorry, the complaints could not be loaded."));
  }

  function load() {
    clearTimeout(typingTimer);
    const params = AdminApp.writeFilters(form, FILTERS.concat("sort"));
    clearButton.hidden = FILTERS.every((name) => !params.has(name));
    summary.textContent = "Loading…";

    // If an older answer arrives after a newer one, it is ignored.
    requestNumber += 1;
    const thisRequest = requestNumber;
    AdminApp.request("GET", "/api/admin/complaints?" + params)
      .then((json) => {
        if (thisRequest === requestNumber) showResults(json.complaints, json.total);
      })
      .catch(() => {
        if (thisRequest === requestNumber) showError();
      });
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault(); // the form never leaves the page
    load();
  });
  fields.q.addEventListener("input", () => {
    clearTimeout(typingTimer);
    typingTimer = setTimeout(load, TYPING_PAUSE_MS);
  });
  form.addEventListener("change", (event) => {
    if (event.target === fields.q) return; // handled while typing
    if (event.target === fields.department) showCategories();
    load();
  });
  clearButton.addEventListener("click", () => {
    FILTERS.forEach((name) => { fields[name].value = ""; });
    showCategories();
    load();
    fields.q.focus();
  });

  AdminApp.request("GET", "/api/admin/complaint-options")
    .then((json) => {
      options = json;
      AdminApp.addOptions(fields.department, options.departments);
      AdminApp.addOptions(fields.status, options.statuses.map((name) => ({ id: name, name })));
      // The department decides which categories are offered, so it goes first.
      AdminApp.readFilters(form, ["department"]);
      showCategories();
      AdminApp.readFilters(form, FILTERS.concat("sort"));
      load();
    })
    .catch(showError);
})();
