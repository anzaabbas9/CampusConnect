/*
 * app/static/js/admin-staff-detail.js
 * Purpose: One staff member - details, the complaints they work or worked
 * on, and the form for correcting the name or department.
 *
 * The server checks everything again and decides (app/routes/admin.py).
 */

(function () {
  "use strict";

  const { el, clear, formatDate } = AdminApp;
  const container = document.getElementById("staff-detail");
  const messageBox = document.getElementById("staff-message");
  const apiUrl = "/api/admin/staff/" + Number(container.dataset.staffId);

  function renderHeader(s) {
    return el("section", { className: "card" }, [
      el("div", { className: "detail-header" }, [el("h1", { text: s.full_name })]),
      AdminApp.detailList([
        ["E-mail", s.email],
        ["Department", s.department.name],
        ["Account", AdminApp.accountBadge(s.account)],
        ["Active complaints", String(s.active_complaints)],
        ["Added", formatDate(s.created_at)]
      ]),
      el("div", { className: "form-actions" }, [
        el("a", { href: AdminApp.userUrl(s.id), text: "Change the role, or activate or deactivate the account" })
      ])
    ]);
  }

  function renderDisabledWarning() {
    return el("p", {
      className: "alert alert-error",
      text: "This account is disabled or deleted in Firebase, so this person cannot log in or receive " +
        "complaints. Complaints that are still assigned to them should be reassigned."
    });
  }

  function assignmentsCard(id, title, assignments, emptyText) {
    const rows = assignments.map((a) => [
      "#" + a.complaint_id,
      el("a", { href: AdminApp.complaintUrl(a.complaint_id), text: a.title }),
      AdminApp.statusBadge(a.status),
      formatDate(a.assigned_at) + (a.assigned_by ? " by " + a.assigned_by : ""),
      a.unassigned_at ? formatDate(a.unassigned_at) : "Now"
    ]);
    return el("section", { className: "card", "aria-labelledby": id }, [
      el("h2", { id, text: title }),
      rows.length
        ? AdminApp.table(title, ["ID", "Title", "Status", "Assigned", "Until"], rows)
        : el("p", { className: "empty-state", text: emptyText })
    ]);
  }

  /* ---------- Edit form ---------- */

  function renderForm(s) {
    const name = el("input", {
      type: "text", id: "full-name", maxlength: container.dataset.nameMax,
      autocomplete: "off", "aria-describedby": "full-name-error"
    });
    name.value = s.full_name;
    const department = el("select", {
      id: "department-id", "aria-describedby": "department-hint department-id-error"
    });
    AdminApp.addOptions(department, s.departments);
    department.value = s.department.id;
    const nameError = el("p", { className: "field-error", id: "full-name-error" });
    const departmentError = el("p", { className: "field-error", id: "department-id-error" });
    const save = el("button", { type: "submit", className: "btn btn-primary", text: "Save changes" });

    function showErrors(errors) {
      [[name, nameError, errors.full_name], [department, departmentError, errors.department_id]]
        .forEach(([input, box, text]) => {
          box.textContent = text || "";
          if (text) input.setAttribute("aria-invalid", "true");
          else input.removeAttribute("aria-invalid");
        });
      if (errors.full_name) name.focus();
      else if (errors.department_id) department.focus();
    }

    const form = el("form", { novalidate: true }, [
      el("div", { className: "form-group" }, [
        el("label", { for: "full-name", text: "Full name" }), name, nameError
      ]),
      el("div", { className: "form-group" }, [
        el("label", { for: "department-id", text: "Department" }), department,
        el("p", {
          className: "hint", id: "department-hint",
          text: "Can only be changed when all complaints assigned to this person are closed."
        }),
        departmentError
      ]),
      el("div", { className: "form-actions" }, [save])
    ]);

    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (save.disabled) return; // ignore double clicks
      AdminApp.showMessage(messageBox);
      const errors = name.value.trim() ? {} : { full_name: "Please enter the name." };
      showErrors(errors);
      if (errors.full_name) return;

      save.disabled = true;
      save.textContent = "Saving…";
      AdminApp.request("PATCH", apiUrl, {
        full_name: name.value, department_id: Number(department.value)
      })
        .then((json) => {
          render(json.staff);
          AdminApp.showMessage(messageBox, "success", "The changes were saved.");
        })
        .catch((error) => {
          save.disabled = false;
          save.textContent = "Save changes";
          AdminApp.showMessage(messageBox, "error", AdminApp.saveErrorText(error));
          if (error instanceof AdminApp.ApiError) showErrors(error.body.errors || {});
        });
    });
    return el("section", { className: "card", "aria-labelledby": "edit-heading" }, [
      el("h2", { id: "edit-heading", text: "Edit staff member" }), form
    ]);
  }

  /* ---------- Whole page ---------- */

  function render(s) {
    document.title = s.full_name + " · CampusConnect";
    clear(container);
    if (s.account === "Disabled") container.appendChild(renderDisabledWarning());
    container.appendChild(renderHeader(s));
    container.appendChild(el("div", { className: "detail-layout" }, [
      el("div", {}, [
        assignmentsCard("current-heading", "Assigned now",
          s.assignments.filter((a) => !a.unassigned_at), "No complaints are assigned at the moment."),
        assignmentsCard("earlier-heading", "Assigned earlier",
          s.assignments.filter((a) => a.unassigned_at), "No earlier assignments.")
      ]),
      el("div", {}, [renderForm(s)])
    ]));
  }

  AdminApp.request("GET", apiUrl)
    .then((json) => render(json.staff))
    .catch((error) => {
      clear(container);
      if (error instanceof AdminApp.ApiError && error.status === 404) {
        document.title = "Staff member not found · CampusConnect";
        container.appendChild(el("section", { className: "card empty-state" }, [
          el("h1", { text: "Staff member not found" }),
          el("p", { text: "There is no staff member with this number." }),
          el("a", { className: "btn btn-primary", href: "/admin/staff", text: "Back to Staff" })
        ]));
      } else {
        container.appendChild(AdminApp.errorMessage("Sorry, this staff member could not be loaded."));
      }
    });
})();
