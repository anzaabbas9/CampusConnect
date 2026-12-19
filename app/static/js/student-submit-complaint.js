/*
 * app/static/js/student-submit-complaint.js
 * Purpose: Runs the "Submit a complaint" form:
 *   - fills the Department and Category dropdowns. Choosing a department only
 *     shortens the category list; it is NOT sent to the server, because every
 *     category already belongs to exactly one department
 *   - shows character counters
 *   - checks each field (live, and again on Submit) using StudentValidation
 *   - sends the complaint and shows a success message
 */

(function () {
  "use strict";

  const { el, clear } = StudentApp;
  const RULES = StudentValidation.RULES;
  const FIELDS = ["title", "category_id", "description"];
  const LABELS = { title: "Title", category_id: "Category", description: "Description" };

  const form = document.getElementById("complaint-form");
  const formCard = document.getElementById("form-card");
  const submitButton = document.getElementById("submit-button");
  const errorSummary = document.getElementById("error-summary");
  const successBox = document.getElementById("submit-success");

  const departmentSelect = document.getElementById("department-filter");

  let categories = [];
  let options = { categoryIds: [] };
  let submitting = false;
  const touched = new Set(); // Fields the student has already left once.

  /* ---------- Helpers ---------- */
  function field(name) {
    return form.elements[name];
  }

  function formValues() {
    const values = {};
    FIELDS.forEach((name) => { values[name] = field(name).value; });
    return values;
  }

  function showFieldError(name, message) {
    const input = field(name);
    const box = document.getElementById(name + "-error");
    box.textContent = message || "";
    if (message) input.setAttribute("aria-invalid", "true");
    else input.removeAttribute("aria-invalid");
  }

  // items: [{ value, text }]
  function fillSelect(select, items, placeholder) {
    clear(select);
    select.appendChild(el("option", { value: "", text: placeholder }));
    items.forEach((item) => select.appendChild(el("option", item)));
  }

  function fillDepartments() {
    const names = new Map(categories.map((c) => [String(c.department_id), c.department]));
    fillSelect(departmentSelect,
      Array.from(names, ([value, text]) => ({ value, text })), "All departments");
  }

  // Show the categories of the chosen department (or all of them), and keep
  // the chosen category if it is still in the list.
  function fillCategories() {
    const select = field("category_id");
    const chosen = select.value;
    const departmentId = departmentSelect.value;
    const shown = categories.filter((c) => !departmentId || String(c.department_id) === departmentId);
    fillSelect(select, shown.map((c) => ({
      value: String(c.id),
      text: departmentId ? c.name : StudentApp.categoryLabel(c)
    })), "Choose a category…");
    select.value = shown.some((c) => String(c.id) === chosen) ? chosen : "";
  }

  function updateCounter(name, max) {
    const length = field(name).value.length;
    const counter = document.getElementById(name + "-count");
    counter.textContent = length + " / " + max;
    counter.classList.toggle("over", length > max);
  }

  function hideErrorSummary() {
    errorSummary.hidden = true;
    clear(errorSummary);
  }

  function showErrorSummary(errors) {
    clear(errorSummary);
    const names = FIELDS.filter((name) => errors[name]);
    errorSummary.appendChild(el("p", {}, [el("strong", {
      text: "Please fix " + (names.length === 1 ? "this problem" : "these " + names.length + " problems") + ":"
    })]));
    const list = el("ul");
    names.forEach((name) => {
      // Each item links to its field so the student can jump straight to it.
      const link = el("a", { href: "#" + name, text: LABELS[name] + ": " + errors[name] });
      link.addEventListener("click", (event) => {
        event.preventDefault();
        field(name).focus();
      });
      list.appendChild(el("li", {}, [link]));
    });
    errorSummary.appendChild(list);
    errorSummary.hidden = false;
    errorSummary.focus();
  }

  function showGeneralError(...content) {
    clear(errorSummary);
    errorSummary.appendChild(el("p", {}, content));
    errorSummary.hidden = false;
    errorSummary.focus();
  }

  function setSubmitting(on) {
    submitting = on;
    submitButton.disabled = on;
    submitButton.textContent = on ? "Submitting…" : "Submit complaint";
  }

  /* ---------- Live validation ---------- */
  function validateOne(name) {
    showFieldError(name, StudentValidation.validateField(name, formValues(), options));
  }

  FIELDS.forEach((name) => {
    const input = field(name);
    // Check a field when the student leaves it...
    input.addEventListener("blur", () => {
      touched.add(name);
      validateOne(name);
    });
    // ...and re-check while typing once it has been visited, so errors
    // disappear as soon as they are fixed.
    input.addEventListener("input", () => {
      if (touched.has(name)) validateOne(name);
    });
    input.addEventListener("change", () => {
      if (input.tagName === "SELECT") { touched.add(name); validateOne(name); }
    });
  });

  departmentSelect.addEventListener("change", () => {
    fillCategories();
    if (touched.has("category_id")) validateOne("category_id");
  });

  field("title").addEventListener("input", () => updateCounter("title", RULES.TITLE_MAX));
  field("description").addEventListener("input", () => updateCounter("description", RULES.DESCRIPTION_MAX));

  /* ---------- Success message ---------- */
  function showSuccess(complaint) {
    clear(successBox);
    const children = [
      el("p", {}, [el("strong", { text: "Your complaint has been submitted." })]),
      el("p", {}, [
        "Reference number: ",
        el("a", { href: StudentApp.complaintUrl(complaint.id), text: StudentApp.complaintRef(complaint.id) }),
        ". You can follow its status on the complaint page."
      ])
    ];
    if (StudentApp.useSampleData) {
      children.push(el("p", {
        text: "Preview only: this complaint was NOT saved to the database. It is kept in this browser tab until you close it."
      }));
    }
    const again = el("button", { type: "button", className: "btn btn-secondary", text: "Submit another complaint" });
    again.addEventListener("click", resetForm);
    children.push(el("div", { className: "form-actions" }, [
      el("a", { className: "btn btn-primary", href: StudentApp.complaintUrl(complaint.id), text: "View complaint" }),
      again
    ]));

    successBox.appendChild(el("div", { className: "alert alert-success", role: "status" }, children));
    successBox.hidden = false;
    formCard.hidden = true;
    successBox.querySelector("a").focus();
  }

  function resetForm() {
    form.reset();
    fillCategories();
    touched.clear();
    FIELDS.forEach((name) => showFieldError(name, null));
    hideErrorSummary();
    updateCounter("title", RULES.TITLE_MAX);
    updateCounter("description", RULES.DESCRIPTION_MAX);
    successBox.hidden = true;
    formCard.hidden = false;
    field("title").focus();
  }

  /* ---------- Submit ---------- */
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (submitting) return; // Ignore double clicks.

    const result = StudentValidation.validateComplaint(formValues(), options);
    FIELDS.forEach((name) => { touched.add(name); showFieldError(name, result.errors[name]); });

    if (!result.valid) {
      showErrorSummary(result.errors);
      return;
    }

    hideErrorSummary();
    setSubmitting(true);
    StudentApp.submitComplaint(result.cleaned)
      .then((complaint) => {
        setSubmitting(false);
        form.reset(); // sent: nothing is unsaved any more
        showSuccess(complaint);
      })
      .catch((error) => {
        setSubmitting(false);
        // The server rejected some fields (HTTP 400): show its messages.
        const fromServer = error instanceof StudentApp.ApiError;
        const serverErrors = fromServer && error.body.errors;
        if (serverErrors && FIELDS.some((name) => serverErrors[name])) {
          FIELDS.forEach((name) => showFieldError(name, serverErrors[name]));
          showErrorSummary(serverErrors);
        } else if (fromServer && error.status === 401) {
          // Keep the page open, so the text the student typed is not lost.
          showGeneralError("Your login has ended, so the complaint was not sent. Your text is still here: ",
            el("a", { href: StudentApp.loginUrl(true), target: "_blank", rel: "noopener", text: "log in again in a new tab" }),
            ", then come back and press Submit.");
        } else if (fromServer) {
          showGeneralError(error.body.error || "Sorry, your complaint could not be submitted. Please try again later.");
        } else {
          // No answer arrived, so it is not known whether it was saved.
          showGeneralError("We could not reach the server. Please check your connection, then look in ",
            el("a", { href: "/student/complaints", target: "_blank", rel: "noopener", text: "My Complaints" }),
            " to see if your complaint arrived before you submit it again.");
        }
      });
  });

  /* ---------- Start ---------- */
  updateCounter("title", RULES.TITLE_MAX);
  updateCounter("description", RULES.DESCRIPTION_MAX);
  submitButton.disabled = true; // Until the dropdowns are loaded.

  // Ask before leaving (or logging out) with text that has not been sent.
  StudentApp.setUnsavedWorkCheck(() =>
    Boolean(field("title").value.trim() || field("description").value.trim()));

  StudentApp.getFormOptions()
    .then((opts) => {
      categories = opts.categories || [];
      options = { categoryIds: categories.map((c) => c.id) };
      fillDepartments();
      fillCategories();
      submitButton.disabled = false;
    })
    .catch(() => {
      showGeneralError("Sorry, the form could not be loaded. Please refresh the page or try again later.");
    });
})();
