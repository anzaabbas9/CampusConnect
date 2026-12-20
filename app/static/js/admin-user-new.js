/*
 * app/static/js/admin-user-new.js
 * Purpose: "Create user" page - a new student or staff account.
 *
 * The checks here only help the admin to see mistakes early. The server checks
 * everything again and decides (app/routes/admin_users.py).
 */

(function () {
  "use strict";

  const { el, clear } = AdminApp;
  const NAMES = ["full_name", "email", "role", "department_id"];
  const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

  const form = document.getElementById("user-form");
  const fields = form.elements;
  const card = document.getElementById("user-card");
  const messageBox = document.getElementById("user-message");
  const departmentGroup = document.getElementById("department-group");
  const createButton = document.getElementById("create-button");

  /** Only staff have a department. */
  function showDepartment() {
    const isStaff = fields.role.value === "Staff";
    departmentGroup.hidden = !isStaff;
    if (!isStaff) fields.department_id.value = "";
  }

  function readForm() {
    const values = {
      full_name: fields.full_name.value.trim(),
      email: fields.email.value.trim().toLowerCase(),
      role: fields.role.value
    };
    if (values.role === "Staff") values.department_id = Number(fields.department_id.value) || null;
    return values;
  }

  function findErrors(values) {
    const errors = {};
    if (!values.full_name) errors.full_name = "Please enter the name.";
    if (!EMAIL_PATTERN.test(values.email)) errors.email = "Please enter a valid e-mail address.";
    if (!values.role) errors.role = "Please choose Student or Staff.";
    if (values.role === "Staff" && !values.department_id) errors.department_id = "Please choose a department.";
    return errors;
  }

  /** Show each message under its field and go to the first one. */
  function showErrors(errors) {
    NAMES.forEach((name) => {
      document.getElementById(name + "-error").textContent = errors[name] || "";
      if (errors[name]) fields[name].setAttribute("aria-invalid", "true");
      else fields[name].removeAttribute("aria-invalid");
    });
    const first = NAMES.find((name) => errors[name]);
    if (first) fields[first].focus();
  }

  /* ---------- After the account was created ---------- */

  function showEmailResult(user, sent) {
    if (sent) {
      AdminApp.showMessage(messageBox, "success",
        "Firebase was asked to send an e-mail to " + user.email + " with a link for choosing a password.");
    } else {
      AdminApp.showMessage(messageBox, "error",
        "The account exists, but the e-mail for choosing a password could not be sent. Please send it again.");
    }
  }

  function sendAgainButton(user) {
    const button = el("button", { type: "button", className: "btn btn-secondary", text: "Send the e-mail again" });
    button.addEventListener("click", () => {
      button.disabled = true;
      AdminApp.showMessage(messageBox);
      AdminApp.request("POST", "/api/admin/users/" + user.id + "/password-email")
        .then(() => showEmailResult(user, true))
        .catch((error) => {
          if (error instanceof AdminApp.ApiError && error.status === 429) {
            AdminApp.showMessage(messageBox, "info", error.body.error); // too soon: how long to wait
          } else {
            showEmailResult(user, false);
          }
        })
        .finally(() => { button.disabled = false; });
    });
    return button;
  }

  function showCreated(user, emailSent) {
    const items = [["Name", user.full_name], ["E-mail", user.email], ["Role", user.role]];
    if (user.department) items.push(["Department", user.department]);
    const heading = el("h2", { text: "Account created", tabindex: "-1" });
    clear(card);
    card.append(
      heading,
      AdminApp.detailList(items),
      el("p", {
        className: "hint",
        text: "The new user opens the link in the e-mail, chooses a password and can then log in. If nothing " +
          "arrives, the spam folder is the first place to look."
      }),
      el("div", { className: "form-actions" }, [
        el("a", { className: "btn btn-primary", href: "/admin/users", text: "Back to Users" }),
        el("a", { className: "btn btn-secondary", href: "/admin/users/new", text: "Create another user" }),
        sendAgainButton(user)
      ])
    );
    heading.focus();
    showEmailResult(user, emailSent);
  }

  /* ---------- Form ---------- */

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (createButton.disabled) return; // ignore double clicks
    AdminApp.showMessage(messageBox);
    const values = readForm();
    const errors = findErrors(values);
    showErrors(errors);
    if (Object.keys(errors).length) return;
    // A wrong address would give the account to somebody else.
    if (!window.confirm("Create a " + values.role + " account for " + values.full_name +
        "?\n\nThe link for choosing the password will be sent to:\n" + values.email)) return;

    createButton.disabled = true;
    createButton.textContent = "Creating…";
    AdminApp.request("POST", "/api/admin/users", values)
      .then((json) => showCreated(json.user, json.email_sent))
      .catch((error) => {
        createButton.disabled = false;
        createButton.textContent = "Create user";
        AdminApp.showMessage(messageBox, "error", AdminApp.saveErrorText(error));
        if (error instanceof AdminApp.ApiError) showErrors(error.body.errors || {});
      });
  });

  fields.role.addEventListener("change", showDepartment);
  showDepartment(); // the browser may have kept the old choice after a refresh

  // The same list of departments as on the complaints page.
  AdminApp.request("GET", "/api/admin/complaint-options")
    .then((json) => AdminApp.addOptions(fields.department_id, json.departments))
    .catch(() => {
      clear(card);
      card.appendChild(AdminApp.errorMessage("Sorry, the list of departments could not be loaded."));
    });
})();
