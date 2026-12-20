/*
 * app/static/js/admin-complaint-detail.js
 * Purpose: One complaint - details, the assignment form, the update history
 * and the assignment history.
 *
 * An admin reads the complaint and chooses who works on it. Status changes
 * and notes are made by staff. The server checks every rule again
 * (app/routes/admin.py and app/assign.py).
 */

(function () {
  "use strict";

  const { el, clear, statusBadge, formatDateTime } = AdminApp;
  const container = document.getElementById("complaint-detail");
  const messageBox = document.getElementById("assign-message");
  const apiUrl = "/api/admin/complaints/" + Number(container.dataset.complaintId);

  /** A white box with a heading. */
  function card(id, title, children) {
    return el("section", { className: "card", "aria-labelledby": id },
      [el("h2", { id, text: title })].concat(children));
  }

  function renderHeader(c) {
    return el("section", { className: "card" }, [
      el("div", { className: "detail-header" }, [
        el("div", {}, [statusBadge(c.status)]),
        el("h1", {}, [el("span", { className: "complaint-ref", text: "#" + c.id + " " }), c.title])
      ]),
      AdminApp.detailList([
        ["Student", c.student.full_name],
        ["Student e-mail", c.student.email],
        ["Assigned to", c.assigned_to
          ? el("a", { href: AdminApp.staffUrl(c.assigned_to.id), text: c.assigned_to.full_name })
          : "Not assigned"],
        ["Department", c.department],
        ["Category", c.category],
        ["Submitted", formatDateTime(c.created_at)],
        ["Last updated", formatDateTime(c.updated_at)]
      ])
    ]);
  }

  /* ---------- Histories, oldest first (the server sorts them) ---------- */

  function updateItem(u) {
    let status = null;
    if (u.new_status) {
      status = el("div", { className: "timeline-status" }, u.old_status
        ? ["Status changed: ", statusBadge(u.old_status), " → ", statusBadge(u.new_status)]
        : ["Status: ", statusBadge(u.new_status)]);
    }
    return el("li", { className: "timeline-item" }, [
      el("div", { className: "timeline-head" }, [
        el("span", { className: "timeline-author", text: u.author_name }),
        el("span", { className: "timeline-role", text: "(" + u.author_role + ")" }),
        el("time", { className: "timeline-date", datetime: u.created_at, text: formatDateTime(u.created_at) })
      ]),
      status,
      u.note ? el("p", { className: "timeline-note", text: u.note }) : null
    ]);
  }

  function assignmentItem(a) {
    return el("li", { className: "timeline-item" }, [
      el("div", { className: "timeline-head" }, [
        el("span", { className: "timeline-author", text: a.staff_name }),
        a.unassigned_at ? null : el("span", { className: "badge badge-resolved", text: "Current" })
      ]),
      el("p", {
        className: "timeline-note",
        text: "From " + formatDateTime(a.assigned_at) +
          (a.unassigned_at ? " to " + formatDateTime(a.unassigned_at) : "")
      }),
      el("p", {
        className: "hint",
        text: a.assigned_by ? "Assigned by " + a.assigned_by : "Assigned with the server command"
      })
    ]);
  }

  function timeline(items, emptyText) {
    return items.length
      ? el("ol", { className: "timeline" }, items)
      : el("p", { className: "empty-state", text: emptyText });
  }

  /* ---------- Assignment form ---------- */

  function renderAssignment(c) {
    const title = c.assigned_to ? "Reassign" : "Assign";
    const info = (text) => card("assign-heading", title, [el("p", { className: "alert alert-info", text })]);
    const choices = c.eligible_staff.filter((s) => !c.assigned_to || s.id !== c.assigned_to.id);

    if (!c.can_assign) return info("This complaint is closed, so it cannot be assigned any more.");
    if (choices.length === 0) {
      return info("There is no " + (c.assigned_to ? "other " : "") + "staff member in " + c.department +
        " who can take this complaint.");
    }

    const select = el("select", { id: "staff-id", "aria-describedby": "staff-hint staff-error" }, [
      el("option", { value: "", text: "Choose a staff member" }),
      ...choices.map((s) => el("option", {
        value: s.id, text: s.full_name + " (" + s.active_complaints + " active)"
      }))
    ]);
    const fieldError = el("p", { className: "field-error", id: "staff-error" });
    const save = el("button", { type: "submit", className: "btn btn-primary", text: title });
    const form = el("form", { novalidate: true }, [
      el("div", { className: "form-group" }, [
        el("label", { for: "staff-id", text: "Staff member" }), select,
        el("p", {
          className: "hint", id: "staff-hint",
          text: "Only staff of " + c.department + " are listed. “Active” counts their open and in-progress complaints." +
            (c.assigned_to ? " " + c.assigned_to.full_name + " will no longer see this complaint." : "")
        }),
        fieldError
      ]),
      el("div", { className: "form-actions" }, [save])
    ]);

    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (save.disabled) return; // ignore double clicks
      AdminApp.showMessage(messageBox);
      fieldError.textContent = select.value ? "" : "Please choose a staff member.";
      if (!select.value) {
        select.setAttribute("aria-invalid", "true");
        select.focus();
        return;
      }
      select.removeAttribute("aria-invalid");

      save.disabled = true;
      save.textContent = "Saving…";
      AdminApp.request("POST", apiUrl + "/assignments", { staff_id: Number(select.value) })
        .then((json) => {
          render(json.complaint);
          AdminApp.showMessage(messageBox, "success",
            "The complaint is now assigned to " + json.complaint.assigned_to.full_name + ".");
        })
        .catch((error) => {
          AdminApp.showMessage(messageBox, "error", AdminApp.saveErrorText(error));
          save.disabled = false;
          save.textContent = title;
          // The server refused it: this page may be old, so load it again.
          if (error instanceof AdminApp.ApiError && error.status < 500) load(true);
        });
    });
    return card("assign-heading", title, [form]);
  }

  /* ---------- Whole page ---------- */

  function renderNotFound() {
    AdminApp.showMessage(messageBox);
    clear(container);
    container.appendChild(el("section", { className: "card empty-state" }, [
      el("h1", { text: "Complaint not found" }),
      el("p", { text: "There is no complaint with this number." }),
      el("a", { className: "btn btn-primary", href: "/admin/complaints", text: "Back to Complaints" })
    ]));
    document.title = "Complaint not found · CampusConnect";
  }

  function render(c) {
    clear(container);
    container.appendChild(renderHeader(c));
    container.appendChild(el("div", { className: "detail-layout" }, [
      el("div", {}, [
        card("description-heading", "Description",
          [el("p", { className: "description-text", text: c.description })]),
        card("history-heading", "Update history", [timeline(c.updates.map(updateItem), "No updates yet.")])
      ]),
      el("div", {}, [
        renderAssignment(c),
        card("assignments-heading", "Assignment history",
          [timeline(c.assignments.map(assignmentItem), "This complaint has not been assigned yet.")])
      ])
    ]));
  }

  /** keepPage: if loading fails, keep what is shown (with its message). */
  function load(keepPage) {
    AdminApp.request("GET", apiUrl)
      .then((json) => render(json.complaint))
      .catch((error) => {
        if (error instanceof AdminApp.ApiError && error.status === 404) {
          renderNotFound();
        } else if (!keepPage) {
          clear(container);
          container.appendChild(AdminApp.errorMessage("Sorry, this complaint could not be loaded."));
        }
      });
  }

  load();
})();
