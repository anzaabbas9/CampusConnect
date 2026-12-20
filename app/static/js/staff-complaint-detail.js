/*
 * app/static/js/staff-complaint-detail.js
 * Purpose: One assigned complaint - details, the update form (note and/or
 * status change) and the update history.
 *
 * The checks here are only for quick feedback. The server checks everything
 * again and decides (app/routes/staff.py).
 */

(function () {
  "use strict";

  const { el, clear } = StaffApp;
  const container = document.getElementById("complaint-detail");
  const messageBox = document.getElementById("update-message");
  const complaintId = Number(container.dataset.complaintId);
  const NOTE_MAX = Number(container.dataset.noteMax);

  function showMessage(type, text, extra) {
    clear(messageBox);
    if (!text) return;
    messageBox.appendChild(el("div", {
      className: "alert alert-" + type, role: type === "error" ? "alert" : "status"
    }, [el("p", { text }), extra]));
    messageBox.scrollIntoView({ block: "nearest" });
  }

  function metaItem(label, value) {
    return el("div", {}, [el("dt", { text: label }), el("dd", { text: value })]);
  }

  function renderHeader(c) {
    return el("section", { className: "card" }, [
      el("div", { className: "detail-header" }, [
        el("div", {}, [StaffApp.statusBadge(c.status)]),
        el("h1", {}, [el("span", { className: "complaint-ref", text: "#" + c.id + " " }), c.title])
      ]),
      el("dl", { className: "detail-meta" }, [
        metaItem("Student", c.student_name),
        metaItem("Category", c.category),
        metaItem("Department", c.department),
        metaItem("Submitted", StaffApp.formatDateTime(c.created_at)),
        metaItem("Assigned to you", StaffApp.formatDateTime(c.assigned_at)),
        metaItem("Last updated", StaffApp.formatDateTime(c.updated_at))
      ])
    ]);
  }

  function renderDescription(c) {
    return el("section", { className: "card", "aria-labelledby": "description-heading" }, [
      el("h2", { id: "description-heading", text: "Description" }),
      el("p", { className: "description-text", text: c.description })
    ]);
  }

  function renderHistory(c) {
    const updates = c.updates.slice().sort(StaffApp.newestFirst("created_at"));
    return el("section", { className: "card", "aria-labelledby": "history-heading" }, [
      el("div", { className: "card-header" }, [
        el("h2", { id: "history-heading", text: "Update history" }),
        el("span", {
          className: "results-summary",
          text: updates.length + " update" + (updates.length === 1 ? "" : "s")
        })
      ]),
      updates.length
        ? el("ol", { className: "timeline" }, updates.map((u) => StaffApp.timelineItem(u)))
        : el("p", { className: "empty-state", text: "No updates yet." })
    ]);
  }

  /* ---------- Update form ---------- */

  function renderForm(c, keptNote) {
    const heading = el("h2", { id: "update-heading", text: "Add an update" });
    if (c.next_statuses.length === 0) {
      StaffApp.setUnsavedWorkCheck(() => false);
      return el("section", { className: "card", "aria-labelledby": "update-heading" }, [
        heading,
        el("p", { className: "alert alert-info", text: "This complaint is closed and cannot be changed any more." })
      ]);
    }

    const status = el("select", { id: "new-status", "aria-describedby": "new-status-error" }, [
      el("option", { value: "", text: "Keep “" + c.status + "”" }),
      ...c.next_statuses.map((name) => el("option", { value: name, text: "Change to “" + name + "”" }))
    ]);
    const statusError = el("p", { className: "field-error", id: "new-status-error" });
    const note = el("textarea", { id: "note", "aria-describedby": "note-hint note-error note-count" });
    note.value = keptNote || "";
    const noteError = el("p", { className: "field-error", id: "note-error" });
    const count = el("p", { className: "char-count", id: "note-count" });
    const save = el("button", { type: "submit", className: "btn btn-primary", text: "Save update" });

    function showErrors(errors) {
      [[status, statusError, errors.new_status], [note, noteError, errors.note]]
        .forEach(([input, box, text]) => {
          box.textContent = text || "";
          if (text) input.setAttribute("aria-invalid", "true");
          else input.removeAttribute("aria-invalid");
        });
      if (errors.new_status) status.focus();
      else if (errors.note) note.focus();
    }

    function updateCount() {
      const length = note.value.trim().length;
      count.textContent = length + " / " + NOTE_MAX;
      count.classList.toggle("over", length > NOTE_MAX);
    }

    function validate() {
      const text = note.value.trim();
      if (text.length > NOTE_MAX) return { note: "The note must be " + NOTE_MAX + " characters or fewer." };
      if (!text && !status.value) return { note: "Please write a note or choose a new status." };
      if (!text && status.value === "Resolved") {
        return { note: "Please write a note that tells the student what was done." };
      }
      return {};
    }

    function handleError(error) {
      const httpStatus = error instanceof StaffApp.ApiError ? error.status : 0;
      if (httpStatus === 400 && error.body.errors) {
        showErrors(error.body.errors);
      } else if (httpStatus === 401) {
        showMessage("error", "Your login has ended, so the update was not saved. Your note is still here: " +
          "log in again in a new tab, then come back and save it.",
          el("a", { href: "/login", target: "_blank", rel: "noopener", text: "Open the login page" }));
      } else if (httpStatus === 409) {
        const reload = el("button", { type: "button", className: "btn btn-secondary", text: "Show the latest version" });
        reload.addEventListener("click", () => { showMessage(); load(note.value); });
        showMessage("error", "Nothing was saved. Somebody changed this complaint after you opened it.", reload);
      } else if (httpStatus === 404) {
        StaffApp.setUnsavedWorkCheck(() => false);
        renderNotFound();
      } else if (httpStatus) {
        showMessage("error", error.body.error || "Sorry, the update could not be saved. Please try again later.");
      } else {
        // No answer arrived, so it is not known whether the update was saved.
        showMessage("error", "The server did not answer, so the update may or may not have been saved. " +
          "Please check your connection, then open this page in a new tab and look at the update history " +
          "before you save again.");
      }
    }

    const form = el("form", { novalidate: true }, [
      el("div", { className: "form-group" }, [
        el("label", { for: "new-status", text: "Status" }), status, statusError
      ]),
      el("div", { className: "form-group" }, [
        el("label", { for: "note", text: "Note" }), note,
        el("p", { className: "hint", id: "note-hint", text: "The student can read this note. It is required when you change the status to Resolved." }),
        noteError, count
      ]),
      el("div", { className: "form-actions" }, [save])
    ]);

    note.addEventListener("input", updateCount);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (save.disabled) return; // ignore double clicks
      showMessage();
      const errors = validate();
      showErrors(errors);
      if (Object.keys(errors).length) return;
      if (status.value === "Closed" &&
          !window.confirm("A closed complaint cannot be changed any more. Close it?")) return;

      save.disabled = true;
      save.textContent = "Saving…";
      StaffApp.addUpdate(c.id, {
        note: note.value.trim(), new_status: status.value || null, current_status: c.status
      })
        .then((updated) => {
          render(updated);
          showMessage("success", "The update was saved.");
        })
        .catch(handleError)
        .finally(() => {
          save.disabled = false;
          save.textContent = "Save update";
        });
    });

    updateCount();
    StaffApp.setUnsavedWorkCheck(() => Boolean(note.value.trim() || status.value));
    return el("section", { className: "card", "aria-labelledby": "update-heading" }, [heading, form]);
  }

  /* ---------- Whole page ---------- */

  function renderNotFound() {
    showMessage();
    clear(container);
    container.appendChild(el("section", { className: "card empty-state" }, [
      el("h1", { text: "Complaint not found" }),
      el("p", { text: "This complaint does not exist, or it is not assigned to you." }),
      el("a", { className: "btn btn-primary", href: "/staff/complaints", text: "Back to Assigned Complaints" })
    ]));
    document.title = "Complaint not found · CampusConnect";
  }

  function render(c, keptNote) {
    clear(container);
    container.appendChild(renderHeader(c));
    container.appendChild(el("div", { className: "detail-layout" }, [
      el("div", {}, [renderDescription(c), renderHistory(c)]),
      el("div", {}, [renderForm(c, keptNote)])
    ]));
  }

  function load(keptNote) {
    return StaffApp.getComplaint(complaintId)
      .then((complaint) => (complaint ? render(complaint, keptNote) : renderNotFound()))
      .catch(() => {
        // Keep the form (and the typed note) if only the reload failed.
        if (keptNote) {
          showMessage("error", "Sorry, the latest version could not be loaded. Please try again.");
          return;
        }
        clear(container);
        container.appendChild(StaffApp.errorMessage("Sorry, this complaint could not be loaded."));
      });
  }

  load();
})();
