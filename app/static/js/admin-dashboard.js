/*
 * app/static/js/admin-dashboard.js
 * Purpose: Fills the admin dashboard: counts per status, a message about
 * complaints that nobody works on yet, and the newest complaints.
 */

(function () {
  "use strict";

  const { el, clear, plural } = AdminApp;
  const summary = document.getElementById("dashboard-summary");
  const message = document.getElementById("dashboard-message");
  const latest = document.getElementById("latest-complaints");

  function listItem(c) {
    return el("li", { className: "complaint-item" }, [
      el("a", { className: "complaint-link", href: AdminApp.complaintUrl(c.id) }, [
        el("span", { className: "complaint-title" }, [
          el("span", { className: "complaint-ref", text: "#" + c.id + " " }), c.title
        ]),
        AdminApp.statusBadge(c.status),
        el("span", {
          className: "complaint-meta",
          text: c.student_name + " · " + c.department + " · " + (c.assigned_to || "Not assigned") +
            " · Submitted " + AdminApp.formatDate(c.created_at)
        })
      ])
    ]);
  }

  AdminApp.request("GET", "/api/admin/dashboard")
    .then((data) => {
      document.querySelector('[data-stat="total"]').textContent = data.total;
      Object.entries(data.by_status).forEach(([status, count]) => {
        const box = document.querySelector('[data-stat="' + status + '"]');
        if (box) box.textContent = count;
      });
      summary.textContent = plural(data.total, "complaint") + " · " + plural(data.staff, "staff member");

      if (data.unassigned > 0) {
        message.appendChild(el("div", { className: "alert alert-info", role: "status" }, [
          el("p", {}, [
            plural(data.unassigned, "complaint") + (data.unassigned === 1 ? " is" : " are") +
              " not assigned to anybody yet. ",
            el("a", { href: "/admin/complaints?assigned=no", text: "Show them" })
          ])
        ]));
      }

      clear(latest);
      latest.appendChild(data.latest.length
        ? el("ul", { className: "complaint-list" }, data.latest.map(listItem))
        : AdminApp.emptyState("No complaints yet", "Complaints appear here when students submit them."));
    })
    .catch(() => {
      summary.textContent = "";
      clear(latest);
      latest.appendChild(AdminApp.errorMessage("Sorry, the dashboard could not be loaded."));
    });
})();
