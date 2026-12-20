/*
 * app/static/js/staff-dashboard.js
 * Purpose: Fills the staff dashboard: counts per status, the complaints that
 * still need work (oldest first), and the latest updates.
 */

(function () {
  "use strict";

  const { el, clear } = StaffApp;
  const LIMIT = 5;
  const newest = StaffApp.newestFirst("created_at");

  function renderStats(complaints, active) {
    StaffApp.STATUS_ORDER.forEach((status) => {
      document.querySelector('[data-stat="' + status + '"]').textContent =
        complaints.filter((c) => c.status === status).length;
    });
    document.querySelector('[data-stat="total"]').textContent = complaints.length;
    document.getElementById("dashboard-summary").textContent =
      active.length + " complaint" + (active.length === 1 ? "" : "s") + " to work on";
  }

  function renderWork(active) {
    const box = document.getElementById("work-list");
    clear(box);
    if (active.length === 0) {
      box.appendChild(el("div", { className: "empty-state" }, [
        el("h3", { text: "Nothing to work on" }),
        el("p", { text: "New complaints appear here when they are assigned to you." })
      ]));
      return;
    }
    const list = el("ul", { className: "complaint-list" });
    active.slice().sort((a, b) => newest(b, a)).slice(0, LIMIT)
      .forEach((c) => list.appendChild(StaffApp.complaintListItem(c)));
    box.appendChild(list);
  }

  function renderActivity(complaints) {
    const box = document.getElementById("latest-activity");
    clear(box);
    const updates = complaints
      .flatMap((c) => c.updates.map((update) => ({ complaint: c, update })))
      .sort((a, b) => newest(a.update, b.update));
    if (updates.length === 0) {
      box.appendChild(el("p", { className: "empty-state", text: "No updates yet." }));
      return;
    }
    const list = el("ul", { className: "timeline" });
    updates.slice(0, LIMIT).forEach(({ complaint, update }) => {
      list.appendChild(StaffApp.timelineItem(update,
        el("a", { href: StaffApp.complaintUrl(complaint.id), text: "#" + complaint.id })));
    });
    box.appendChild(list);
  }

  StaffApp.getComplaints()
    .then((complaints) => {
      const active = complaints.filter((c) => c.status === "Open" || c.status === "In Progress");
      renderStats(complaints, active);
      renderWork(active);
      renderActivity(complaints);
    })
    .catch(() => {
      document.getElementById("dashboard-summary").textContent = "";
      clear(document.getElementById("latest-activity"));
      const box = document.getElementById("work-list");
      clear(box);
      box.appendChild(StaffApp.errorMessage("Sorry, your complaints could not be loaded."));
    });
})();
