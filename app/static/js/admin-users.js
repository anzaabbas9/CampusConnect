/*
 * app/static/js/admin-users.js
 * Purpose: "Users" page: the list of all users. The SERVER searches and filters
 * (GET /api/admin/users), because a university has many students. This script
 * sends the filters and shows the answer.
 */

(function () {
  "use strict";

  const { el, clear } = AdminApp;
  const FILTERS = ["q", "role", "department"];
  const TYPING_PAUSE_MS = 300; // do not send a request for every letter

  const form = document.getElementById("filters");
  const fields = form.elements;
  const summary = document.getElementById("results-summary");
  const clearButton = document.getElementById("clear-filters");
  const results = document.getElementById("user-results");

  let requestNumber = 0;
  let typingTimer = null;

  function tableRow(u) {
    return [
      el("a", { href: AdminApp.userUrl(u.id), text: u.full_name }),
      u.email,
      u.role,
      u.department || "–",
      AdminApp.accountBadge(u.account),
      // Admins can only be viewed.
      el("a", {
        href: AdminApp.userUrl(u.id), text: u.role === "Admin" ? "View" : "Edit",
        "aria-label": (u.role === "Admin" ? "View " : "Edit ") + u.full_name
      })
    ];
  }

  function showResults(users, total) {
    summary.textContent = "Showing " + users.length + " of " + AdminApp.plural(total, "user");
    clear(results);
    if (users.length === 0) {
      results.appendChild(AdminApp.emptyState("No matching users", "Try a different search word or clear the filters."));
      return;
    }
    if (users.some((u) => u.account === "Unknown")) {
      results.appendChild(el("p", {
        className: "alert alert-info", role: "status",
        text: "Firebase did not answer, so it is not known which accounts are active."
      }));
    }
    results.appendChild(AdminApp.table("Users",
      ["Name", "E-mail", "Role", "Department", "Account", "Action"], users.map(tableRow)));
  }

  function showError() {
    summary.textContent = "";
    clear(results);
    results.appendChild(AdminApp.errorMessage("Sorry, the users could not be loaded."));
  }

  function load() {
    clearTimeout(typingTimer);
    const params = AdminApp.writeFilters(form, FILTERS);
    clearButton.hidden = !params.toString();
    summary.textContent = "Loading…";

    // If an older answer arrives after a newer one, it is ignored.
    requestNumber += 1;
    const thisRequest = requestNumber;
    AdminApp.request("GET", "/api/admin/users?" + params)
      .then((json) => {
        if (thisRequest === requestNumber) showResults(json.users, json.total);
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
    if (event.target !== fields.q) load(); // the search runs while typing
  });
  clearButton.addEventListener("click", () => {
    FILTERS.forEach((name) => { fields[name].value = ""; });
    load();
    fields.q.focus();
  });

  // The same list of departments as on the complaints page.
  AdminApp.request("GET", "/api/admin/complaint-options")
    .then((json) => {
      AdminApp.addOptions(fields.department, json.departments);
      AdminApp.readFilters(form, FILTERS);
      load();
    })
    .catch(showError);
})();
