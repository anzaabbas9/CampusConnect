/*
 * app/static/js/admin-departments.js
 * Purpose: "Departments" page - add and rename departments and categories.
 *
 * The server checks everything again and decides
 * (app/routes/admin_departments.py). It also refuses a rename if the numbers
 * that the admin has confirmed are not right any more.
 */

(function () {
  "use strict";

  const { el, clear, plural } = AdminApp;
  const API = "/api/admin/departments";

  const messageBox = document.getElementById("department-message");
  const newDepartment = document.getElementById("new-department");
  const list = document.getElementById("departments");

  let departments = [];
  // The one name that is being changed now: { key: "department-5", value: "..." }
  let editing = null;
  let saving = false;

  /** 1 -> "1 category", 4 -> "4 categories" */
  function categoryCount(count) {
    return count === 1 ? "1 category" : count + " categories";
  }

  /* ---------- Saving ---------- */

  function showMessage(type, text) {
    AdminApp.showMessage(messageBox, type, text);
    messageBox.focus();
  }

  /** Send the request, then show the list again as it is in the database. */
  function save(form, method, url, body, successText) {
    const input = form.elements.name;
    const button = form.querySelector("button[type=submit]");
    const errorText = form.querySelector(".field-error");
    saving = true;
    button.disabled = true;
    AdminApp.showMessage(messageBox);

    AdminApp.request(method, url, body)
      .then(() => {
        editing = null;
        input.value = "";
        return load().then(() => showMessage("success", successText));
      })
      .catch((error) => {
        const answer = error instanceof AdminApp.ApiError ? error.body : {};
        if (answer.errors && answer.errors.name) {
          errorText.textContent = answer.errors.name;
          input.setAttribute("aria-invalid", "true");
          input.focus();
        } else if (answer.affected) { // the numbers have changed: show the new ones
          editing.value = input.value;
          return load().then(() => showMessage("error", answer.error));
        } else {
          showMessage("error", AdminApp.saveErrorText(error));
        }
      })
      .finally(() => {
        saving = false;
        button.disabled = false;
      });
  }

  /* ---------- Forms ---------- */

  /**
   * A small form with one name. onSubmit(form, name) is called when there is a
   * name. With onCancel, the form also gets a "Cancel" button.
   */
  function nameForm(id, label, value, buttonText, onSubmit, onCancel) {
    const input = el("input", {
      type: "text", id, name: "name", maxlength: list.dataset.nameMax, autocomplete: "off",
      "aria-describedby": id + "-error"
    });
    input.value = value;
    const errorText = el("p", { className: "field-error", id: id + "-error" });
    const row = el("div", { className: "name-form-row" }, [
      input,
      el("button", { type: "submit", className: "btn " + (onCancel ? "btn-primary" : "btn-secondary"), text: buttonText })
    ]);
    if (onCancel) {
      const cancel = el("button", { type: "button", className: "btn btn-secondary", text: "Cancel" });
      cancel.addEventListener("click", onCancel);
      row.append(cancel);
    }
    const form = el("form", { className: "name-form", novalidate: true }, [
      el("label", { for: id, text: label }), row, errorText
    ]);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (saving) return; // ignore double clicks
      const name = input.value.trim().replace(/\s+/g, " ");
      errorText.textContent = name ? "" : "Please enter the name.";
      if (name) {
        input.removeAttribute("aria-invalid");
        onSubmit(form, name);
      } else {
        input.setAttribute("aria-invalid", "true");
        input.focus();
      }
    });
    return form;
  }

  function renameForm(key, label, name, onSubmit) {
    return nameForm(key + "-name", label, editing.value, "Save", (form, newName) => {
      if (newName === name) stopEditing(); // nothing to change
      else onSubmit(form, newName);
    }, stopEditing);
  }

  function startEditing(key, name) {
    if (saving) return;
    AdminApp.showMessage(messageBox);
    editing = { key, value: name };
    render();
    const input = document.getElementById(key + "-name");
    input.focus();
    input.select();
  }

  function stopEditing() {
    if (saving) return; // the answer of the server decides
    const key = editing.key;
    editing = null;
    render();
    document.getElementById(key + "-rename").focus();
  }

  function renameButton(key, name, className) {
    const button = el("button", {
      type: "button", id: key + "-rename", className, text: "Rename", "aria-label": "Rename " + name
    });
    button.addEventListener("click", () => startEditing(key, name));
    return button;
  }

  /* ---------- Departments ---------- */

  function renameDepartment(department, form, newName) {
    const confirmed = {
      staff: department.staff,
      categories: department.categories.length,
      complaints: department.complaints
    };
    if (!window.confirm("Rename the department “" + department.name + "” to “" + newName + "”?\n\n" +
        "This affects:\n" +
        "- " + plural(confirmed.staff, "staff member") + "\n" +
        "- " + categoryCount(confirmed.categories) + "\n" +
        "- " + plural(confirmed.complaints, "complaint") + "\n\n" +
        "They stay in this department. Old complaints will also show the new name.")) return;
    save(form, "PATCH", API + "/" + department.id, { name: newName, confirmed },
      "The department is now called “" + newName + "”.");
  }

  function departmentCard(department) {
    const key = "department-" + department.id;
    const numbers = [
      department.staff ? plural(department.staff, "staff member") : el("span", { className: "not-assigned", text: "No staff yet" }),
      " · " + categoryCount(department.categories.length) + " · " + plural(department.complaints, "complaint")
    ];
    return el("section", { className: "card department", "aria-labelledby": key }, [
      el("div", { className: "card-header" }, [
        el("div", {}, [
          el("h2", { id: key, text: department.name }),
          el("p", { className: "hint" }, numbers)
        ]),
        editing && editing.key === key ? null : renameButton(key, department.name, "btn btn-secondary")
      ]),
      editing && editing.key === key
        ? renameForm(key, "New name of the department", department.name,
          (form, name) => renameDepartment(department, form, name))
        : null,
      AdminApp.table("Categories of " + department.name, ["Category", "Complaints", "Change"],
        department.categories.map((category) => categoryRow(category))),
      nameForm(key + "-new-category", "New category in " + department.name, "", "Add category",
        (form, name) => save(form, "POST", API + "/" + department.id + "/categories", { name },
          "The category “" + name + "” was added to " + department.name + "."))
    ]);
  }

  /* ---------- Categories ---------- */

  function renameCategory(category, form, newName) {
    if (category.complaints && !window.confirm(
      "Rename the category “" + category.name + "” to “" + newName + "”?\n\n" +
        "This affects " + plural(category.complaints, "complaint") + ". Old complaints will also show the new name.")) return;
    save(form, "PATCH", "/api/admin/categories/" + category.id,
      { name: newName, confirmed: { complaints: category.complaints } },
      "The category is now called “" + newName + "”.");
  }

  function categoryRow(category) {
    const key = "category-" + category.id;
    const isEditing = editing && editing.key === key;
    let change = "";
    if (!category.can_rename) change = el("span", { className: "hint", text: "Fixed name" });
    else if (!isEditing) change = renameButton(key, category.name, "btn-link");
    return [
      isEditing
        ? renameForm(key, "New name of the category", category.name,
          (form, name) => renameCategory(category, form, name))
        : category.name,
      String(category.complaints),
      change
    ];
  }

  /* ---------- Loading ---------- */

  function render() {
    clear(list);
    if (departments.length === 0) {
      list.appendChild(AdminApp.emptyState("No departments yet", "Add the first department above."));
    }
    departments.forEach((department) => list.appendChild(departmentCard(department)));
  }

  function load() {
    return AdminApp.request("GET", API)
      .then((json) => {
        departments = json.departments;
        newDepartment.hidden = false;
        render();
      })
      .catch(() => {
        newDepartment.hidden = true;
        clear(list);
        list.appendChild(AdminApp.errorMessage("Sorry, the departments could not be loaded."));
      });
  }

  newDepartment.append(
    nameForm("new-department-name", "New department", "", "Add department",
      (form, name) => save(form, "POST", API, { name }, "The department “" + name + "” was added.")),
    el("p", { className: "hint", text: "The category “Other” is added automatically." })
  );
  load();
})();
