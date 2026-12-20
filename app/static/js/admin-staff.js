/*
 * app/static/js/admin-staff.js
 * Purpose: "Staff" page - loads the staff list once, then searches and
 * filters it in the browser (it is a short list).
 */

(function () {
  "use strict";

  const { el, clear } = AdminApp;
  const FILTERS = ["q", "department", "account"];

  const form = document.getElementById("filters");
  const fields = form.elements;
  const summary = document.getElementById("results-summary");
  const clearButton = document.getElementById("clear-filters");
  const results = document.getElementById("staff-results");
  let allStaff = [];

  function tableRow(s) {
    return [
      el("a", { href: AdminApp.staffUrl(s.id), text: s.full_name }),
      s.email,
      s.department.name,
      AdminApp.accountBadge(s.account),
      String(s.active_complaints)
    ];
  }

  function applyFilters() {
    const params = AdminApp.writeFilters(form, FILTERS);
    const text = fields.q.value.trim().toLowerCase();
    const shown = allStaff
      .filter((s) => !fields.department.value || String(s.department.id) === fields.department.value)
      .filter((s) => !fields.account.value || s.account === fields.account.value)
      .filter((s) => (s.full_name + "\n" + s.email).toLowerCase().includes(text));

    clearButton.hidden = !params.toString();
    summary.textContent = "Showing " + shown.length + " of " + AdminApp.plural(allStaff.length, "staff member");
    clear(results);
    if (allStaff.length === 0) {
      results.appendChild(AdminApp.emptyState("No staff yet", "There are no staff accounts in CampusConnect."));
    } else if (shown.length === 0) {
      results.appendChild(AdminApp.emptyState("No matching staff", "Try a different search word or clear the filters."));
    } else {
      results.appendChild(AdminApp.table("Staff members",
        ["Name", "E-mail", "Department", "Account", "Active complaints"], shown.map(tableRow)));
    }
  }

  AdminApp.request("GET", "/api/admin/staff")
    .then((json) => {
      allStaff = json.staff;
      AdminApp.addOptions(fields.department, json.departments);
      AdminApp.readFilters(form, FILTERS);
      applyFilters();
      form.addEventListener("input", applyFilters);
    })
    .catch(() => {
      summary.textContent = "";
      clear(results);
      results.appendChild(AdminApp.errorMessage("Sorry, the staff list could not be loaded."));
    });

  // The form is never actually submitted: it filters while typing.
  form.addEventListener("submit", (event) => event.preventDefault());
  clearButton.addEventListener("click", () => {
    FILTERS.forEach((name) => { fields[name].value = ""; });
    applyFilters();
    fields.q.focus();
  });
})();
