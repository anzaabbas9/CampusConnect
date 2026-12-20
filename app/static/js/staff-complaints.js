/*
 * app/static/js/staff-complaints.js
 * Purpose: "Assigned Complaints" page - loads the complaints once, then
 * searches, filters and sorts them in the browser.
 *
 * The filters are also written to the address bar
 * (e.g. /staff/complaints?status=Open), so dashboard links work and a page
 * refresh keeps them.
 */

(function () {
  "use strict";

  const { el, clear } = StaffApp;

  const form = document.getElementById("filters");
  const summary = document.getElementById("results-summary");
  const clearButton = document.getElementById("clear-filters");
  const results = document.getElementById("complaint-results");
  // The four fields by name: q, status, category, sort.
  const fields = form.elements;

  const newest = StaffApp.newestFirst("created_at");
  const SORTERS = {
    newest,
    oldest: (a, b) => newest(b, a),
    updated: StaffApp.newestFirst("updated_at")
  };

  let allComplaints = [];

  function readFiltersFromUrl() {
    const params = new URLSearchParams(window.location.search);
    fields.q.value = params.get("q") || "";
    ["status", "category", "sort"].forEach((name) => {
      // Only accept values that exist in the list (ignore made-up values).
      const value = params.get(name);
      if (Array.from(fields[name].options).some((o) => o.value === value)) fields[name].value = value;
    });
  }

  function writeFiltersToUrl() {
    const params = new URLSearchParams();
    ["q", "status", "category", "sort"].forEach((name) => {
      const value = fields[name].value.trim();
      if (value && !(name === "sort" && value === "newest")) params.set(name, value);
    });
    const query = params.toString();
    history.replaceState(null, "", window.location.pathname + (query ? "?" + query : ""));
  }

  function matchesSearch(c, text) {
    const q = text.trim().toLowerCase().replace(/^#/, "");
    return [c.id, c.title, c.description, c.category, c.student_name]
      .some((value) => String(value).toLowerCase().includes(q));
  }

  function emptyState(title, text) {
    return el("div", { className: "empty-state" }, [el("h3", { text: title }), el("p", { text })]);
  }

  function applyFilters() {
    writeFiltersToUrl();
    const shown = allComplaints
      .filter((c) => !fields.status.value || c.status === fields.status.value)
      .filter((c) => !fields.category.value || String(c.category_id) === fields.category.value)
      .filter((c) => matchesSearch(c, fields.q.value))
      .sort(SORTERS[fields.sort.value]);

    clearButton.hidden = !(fields.q.value.trim() || fields.status.value || fields.category.value);
    summary.textContent = "Showing " + shown.length + " of " + allComplaints.length +
      " complaint" + (allComplaints.length === 1 ? "" : "s");

    clear(results);
    if (allComplaints.length === 0) {
      results.appendChild(emptyState("No complaints yet", "No complaints are assigned to you at the moment."));
    } else if (shown.length === 0) {
      results.appendChild(emptyState("No matching complaints", "Try a different search word or clear the filters."));
    } else {
      results.appendChild(el("ul", { className: "complaint-list" }, shown.map(StaffApp.complaintListItem)));
    }
  }

  // The form is never actually submitted: it filters while typing.
  form.addEventListener("submit", (event) => event.preventDefault());
  form.addEventListener("input", applyFilters);

  clearButton.addEventListener("click", () => {
    ["q", "status", "category"].forEach((name) => { fields[name].value = ""; });
    applyFilters();
    fields.q.focus();
  });

  StaffApp.getComplaints()
    .then((complaints) => {
      allComplaints = complaints;
      StaffApp.STATUS_ORDER.forEach((status) =>
        fields.status.appendChild(el("option", { value: status, text: status })));
      // Only the categories that occur in this list.
      const categories = new Map(complaints.map((c) => [c.category_id, c.category]));
      Array.from(categories).sort((a, b) => a[1].localeCompare(b[1])).forEach(([id, name]) =>
        fields.category.appendChild(el("option", { value: id, text: name })));
      readFiltersFromUrl();
      applyFilters();
    })
    .catch(() => {
      summary.textContent = "";
      clear(results);
      results.appendChild(StaffApp.errorMessage("Sorry, your complaints could not be loaded."));
    });
})();
