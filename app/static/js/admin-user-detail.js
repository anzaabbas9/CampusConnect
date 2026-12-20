/*
 * app/static/js/admin-user-detail.js
 * Purpose: One user - details, the form for changing the name, role or
 * department, and activating or deactivating the account. Admins can only be
 * viewed.
 *
 * The server checks everything again and decides (app/routes/admin_users.py).
 */

(function () {
  "use strict";

  const { el, clear, formatDate } = AdminApp;
  const ROLES = ["Student", "Staff"]; // nobody can become an Admin here
  const container = document.getElementById("user-detail");
  const messageBox = document.getElementById("user-message");
  const apiUrl = "/api/admin/users/" + Number(container.dataset.userId);

  let busy = false; // only one request at a time: double clicks are ignored

  /**
   * Send one change. While it runs, the button is off and shows busyText.
   * Afterwards the page is drawn again with the user that the server sent.
   */
  function send(button, busyText, method, url, body, successText, onError) {
    if (busy) return;
    busy = true;
    const oldText = button.textContent;
    button.disabled = true;
    button.textContent = busyText;
    AdminApp.showMessage(messageBox);
    AdminApp.request(method, url, body)
      .then((json) => {
        render(json.user);
        AdminApp.showMessage(messageBox, "success", successText(json));
      })
      .catch((error) => {
        button.disabled = false;
        button.textContent = oldText;
        AdminApp.showMessage(messageBox, "error", AdminApp.saveErrorText(error));
        if (error instanceof AdminApp.ApiError) onError(error.body);
      })
      .finally(() => { busy = false; });
  }

  function renderHeader(u) {
    const items = [["E-mail", u.email], ["Role", u.role]];
    if (u.department) items.push(["Department", u.department]);
    items.push(["Account", AdminApp.accountBadge(u.account)], ["Added", formatDate(u.created_at)]);
    return el("section", { className: "card" }, [
      el("div", { className: "detail-header" }, [el("h1", { text: u.full_name })]),
      AdminApp.detailList(items),
      u.role === "Staff" && el("div", { className: "form-actions" }, [
        el("a", { href: AdminApp.staffUrl(u.id), text: "Show the complaints of this staff member" })
      ])
    ]);
  }

  /* ---------- Edit form ---------- */

  /** A label, a field, a hint and a place for the error message. */
  function formGroup(id, label, input, hint) {
    input.id = id;
    input.setAttribute("aria-describedby", id + "-hint " + id + "-error");
    return el("div", { className: "form-group" }, [
      el("label", { for: id, text: label }),
      input,
      el("p", { className: "hint", id: id + "-hint", text: hint }),
      el("p", { className: "field-error", id: id + "-error" })
    ]);
  }

  function renderForm(u) {
    const name = el("input", { type: "text", maxlength: container.dataset.nameMax, autocomplete: "off" });
    name.value = u.full_name;
    const role = el("select", { disabled: Boolean(u.role_locked) },
      ROLES.map((text) => el("option", { value: text, text })));
    role.value = u.role;
    const department = el("select", {}, [el("option", { value: "", text: "Choose a department" })]);
    AdminApp.addOptions(department, u.departments);
    department.value = u.department_id || "";
    const fields = { full_name: name, role, department_id: department };

    const departmentGroup = formGroup("department_id", "Department", department,
      "Only staff have a department. It can only be changed when all complaints assigned to this person are closed.");
    const save = el("button", { type: "submit", className: "btn btn-primary", text: "Save changes" });
    const form = el("form", { novalidate: true }, [
      formGroup("full_name", "Full name", name, "The e-mail address cannot be changed."),
      formGroup("role", "Role", role, u.role_locked ||
        "Can be changed, because this user is not part of the complaint history yet."),
      departmentGroup,
      el("div", { className: "form-actions" }, [
        save, el("a", { className: "btn btn-secondary", href: "/admin/users", text: "Back to Users" })
      ])
    ]);

    function showDepartment() {
      departmentGroup.hidden = role.value !== "Staff";
    }
    role.addEventListener("change", showDepartment);
    showDepartment();

    /** Show each message under its field and go to the first one. */
    function showErrors(errors) {
      Object.entries(fields).forEach(([key, input]) => {
        document.getElementById(key + "-error").textContent = errors[key] || "";
        if (errors[key]) input.setAttribute("aria-invalid", "true");
        else input.removeAttribute("aria-invalid");
      });
      const first = Object.keys(fields).find((key) => errors[key]);
      if (first) fields[first].focus();
    }

    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (busy) return;
      AdminApp.showMessage(messageBox);
      const isStaff = role.value === "Staff";
      const errors = {};
      if (!name.value.trim()) errors.full_name = "Please enter the name.";
      if (isStaff && !department.value) errors.department_id = "Please choose a department.";
      showErrors(errors);
      if (Object.keys(errors).length) return;

      const body = { full_name: name.value };
      if (isStaff) body.department_id = Number(department.value);
      if (role.value !== u.role) {
        body.role = role.value; // only sent when the admin has changed it
        if (!window.confirm("Change the role of " + u.full_name + " from " + u.role + " to " + role.value +
            "?\n\nThis person can then only open the " + role.value + " pages.")) return;
      }
      send(save, "Saving…", "PATCH", apiUrl, body, () => "The changes were saved.",
        (answer) => showErrors(answer.errors || {}));
    });
    return el("section", { className: "card", "aria-labelledby": "edit-heading" }, [
      el("h2", { id: "edit-heading", text: "Edit user" }), form
    ]);
  }

  /* ---------- Activate and deactivate ---------- */

  /** Which complaints nobody would work on. Empty text: no warning needed. */
  function openComplaintsText(u) {
    if (!u.open_assignments) return "";
    return AdminApp.plural(u.open_assignments, "complaint") + " assigned to " + u.full_name +
      (u.open_assignments === 1 ? " is" : " are") + " not closed.";
  }

  function renderAccount(u) {
    const card = el("section", { className: "card", "aria-labelledby": "account-heading" }, [
      el("h2", { id: "account-heading", text: "Account" })
    ]);
    if (u.account === "Unknown") {
      card.appendChild(el("p", {
        className: "alert alert-info",
        text: "Firebase did not answer, so it is not known whether this account is active. Please reload the page later."
      }));
      return card;
    }

    const isActive = u.account === "Active";
    const warning = openComplaintsText(u);
    card.appendChild(el("p", {
      text: isActive
        ? "This person can log in. Deactivating stops that at once. Nothing is deleted: the user, the complaints " +
          "and the history stay, and the account can be activated again."
        : "This person cannot log in. After activating, the old e-mail and password work again."
    }));
    if (warning) {
      card.appendChild(el("div", { className: "alert alert-error" }, [
        el("p", {
          text: warning + (isActive
            ? " They stay assigned when you deactivate this account, but nobody will work on them."
            : " Nobody can work on them.") + " Please reassign them: open each complaint and choose another person."
        }),
        el("a", { href: AdminApp.staffUrl(u.id), text: "Show these complaints" })
      ]));
    }

    const button = el("button", {
      type: "button", className: "btn " + (isActive ? "btn-danger" : "btn-primary"),
      text: isActive ? "Deactivate account" : "Activate account"
    });
    button.addEventListener("click", () => {
      if (busy) return;
      const question = isActive
        ? "Deactivate the account of " + u.full_name + "?\n\nThis person is logged out and cannot log in again." +
          (warning ? "\n\nWARNING: " + warning + " You have to reassign them yourself." : "")
        : "Activate the account of " + u.full_name + "?\n\nThis person can log in again.";
      if (!window.confirm(question)) return;
      const body = { active: !isActive };
      // The number that the admin has just confirmed. The server compares it.
      if (isActive && u.role === "Staff") body.open_assignments = u.open_assignments;
      send(button, isActive ? "Deactivating…" : "Activating…", "PUT", apiUrl + "/account", body,
        (json) => "The account " + (json.changed ? "is now " : "already was ") +
          (isActive ? "inactive." : "active."),
        (answer) => {
          if (answer.open_assignments === undefined) return;
          u.open_assignments = answer.open_assignments;
          render(u); // show the right number
        });
    });
    card.appendChild(el("div", { className: "form-actions" }, [button]));
    return card;
  }

  /* ---------- Whole page ---------- */

  function render(u) {
    document.title = u.full_name + " · CampusConnect";
    clear(container);
    container.appendChild(renderHeader(u));
    if (u.editable) {
      container.appendChild(el("div", { className: "detail-layout" }, [renderForm(u), renderAccount(u)]));
    } else {
      container.appendChild(el("p", {
        className: "alert alert-info", text: "Admin accounts can only be viewed here. They cannot be changed."
      }));
    }
  }

  AdminApp.request("GET", apiUrl)
    .then((json) => render(json.user))
    .catch((error) => {
      clear(container);
      if (error instanceof AdminApp.ApiError && error.status === 404) {
        document.title = "User not found · CampusConnect";
        container.appendChild(el("section", { className: "card empty-state" }, [
          el("h1", { text: "User not found" }),
          el("p", { text: "There is no user with this number." }),
          el("a", { className: "btn btn-primary", href: "/admin/users", text: "Back to Users" })
        ]));
      } else {
        container.appendChild(AdminApp.errorMessage("Sorry, this user could not be loaded."));
      }
    });
})();
