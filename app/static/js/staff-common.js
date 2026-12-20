/*
 * app/static/js/staff-common.js
 *
 * Purpose: Shared code for all Staff Module pages.
 *   1. Login     - checks the login before anything is shown, and logs out.
 *   2. API       - every request to /api/staff, with the Firebase ID token.
 *   3. UI helpers and the mobile menu button.
 *
 * It works like student-common.js (without its preview mode) but is a
 * separate file, so that changing the staff pages cannot break the student
 * pages.
 *
 * API (app/routes/staff.py):
 *   GET  /api/staff/me                       -> { staff: { full_name, email, department } }
 *   GET  /api/staff/complaints               -> { complaints: [Complaint] }
 *   GET  /api/staff/complaints/<id>          -> { complaint: Complaint }, or 404
 *   POST /api/staff/complaints/<id>/updates  -> 201 { complaint }, 400 { errors },
 *                                               404, or 409 if it has changed
 * 401 = not logged in, 403 = not staff, 500 = server error ({ error }).
 */

const StaffApp = (function () {
  "use strict";

  const STATUS_ORDER = ["Open", "In Progress", "Resolved", "Closed"];
  const LOGIN_PAGE = "/login";
  const AUTH_LOAD_TIMEOUT_MS = 20000;

  // Returned when the page is being left or replaced by a message: the page
  // scripts simply keep waiting instead of showing a second error.
  const NEVER = new Promise(() => {});

  // Firebase errors that mean "this login is no longer valid".
  const ENDED_LOGIN_CODES = [
    "auth/user-token-expired", "auth/user-disabled", "auth/user-not-found", "auth/invalid-user-token"
  ];

  let leavingPage = false;
  // The update form sets this to a function that returns true when something
  // has been typed that is not saved yet.
  let hasUnsavedWork = () => false;

  // Thrown when the server answers with an error status.
  class ApiError extends Error {
    constructor(status, body) {
      super("Request failed with status " + status);
      this.status = status;
      this.body = body || {};
    }
  }

  /* =======================================================================
   * 1. Login
   *
   * The page content stays hidden (body data-auth="checking", see
   * student.css) until the server has confirmed the login. This is for a good
   * experience only: the real protection is the API, which checks every
   * single request.
   * ======================================================================= */
  function setAuthState(state) {
    document.body.dataset.auth = state; // "checking", "ok" or "blocked"
  }

  function loginUrl(expired) {
    const params = new URLSearchParams();
    params.set("next", window.location.pathname + window.location.search);
    if (expired) params.set("reason", "expired");
    return LOGIN_PAGE + "?" + params.toString();
  }

  function goToLogin(url) {
    leavingPage = true; // no "unsaved changes" question on the way out
    setAuthState("checking"); // hide the data immediately
    window.location.replace(url);
    return NEVER;
  }

  /** Wait until auth.js (an ES module, which loads later) is ready. */
  function authModule() {
    return new Promise((resolve, reject) => {
      if (window.CampusConnectAuth) {
        resolve(window.CampusConnectAuth);
        return;
      }
      const fail = () => reject(new Error("The login service could not be loaded."));
      const timer = setTimeout(fail, AUTH_LOAD_TIMEOUT_MS);
      window.addEventListener("campusconnect:auth-ready", () => {
        clearTimeout(timer);
        resolve(window.CampusConnectAuth);
      }, { once: true });
      document.getElementById("auth-module").addEventListener("error", fail);
    });
  }

  /** Replace the whole page with one message (e.g. "Only staff ..."). */
  function blockPage(title, message, buttons) {
    const main = document.getElementById("main");
    clear(main);
    main.appendChild(el("section", { className: "card empty-state", role: "alert" }, [
      el("h1", { text: title }),
      el("p", { text: message }),
      el("div", { className: "form-actions form-actions-center" }, buttons)
    ]));
    setAuthState("blocked");
    return NEVER;
  }

  function button(text, className, onClick) {
    const node = el("button", { type: "button", className: "btn " + className, text });
    node.addEventListener("click", onClick);
    return node;
  }

  function logout() {
    if (hasUnsavedWork() &&
        !window.confirm("You have an update that is not saved yet. Log out and lose it?")) {
      return Promise.resolve();
    }
    return authModule()
      .then((auth) => auth.logout())
      .then(() => goToLogin(LOGIN_PAGE))
      .catch(() => window.alert("Sorry, you could not be logged out. Please try again."));
  }

  function showStaff(staff) {
    const texts = {
      "[data-staff-name]": staff.full_name,
      "[data-staff-greeting]": ", " + staff.full_name,
      "[data-staff-department]": staff.department
    };
    Object.entries(texts).forEach(([selector, text]) => {
      document.querySelectorAll(selector).forEach((node) => { node.textContent = text; });
    });
  }

  /** Logging out (or switching account) in another tab closes this page too. */
  function watchLogin(auth) {
    let currentUid;
    auth.onUserChanged((user) => {
      const uid = user ? user.uid : null;
      if (currentUid === undefined) {
        currentUid = uid;
        return;
      }
      if (leavingPage || uid === currentUid) return;
      // The login ended while a note is being written: keep the page, so the
      // text is not lost. Saving it asks for a new login. (If somebody ELSE
      // logs in, uid is different and the page does close.)
      if (uid === null && hasUnsavedWork()) return;
      goToLogin(loginUrl(false));
    });
  }

  function startSession() {
    document.getElementById("logout-button").addEventListener("click", logout);

    // "Back" after logging out can show a frozen copy of the page: load it
    // again, so the login is checked again.
    window.addEventListener("pageshow", (event) => {
      if (event.persisted) window.location.reload();
    });

    return authModule()
      .then((auth) => {
        if (!auth.isConfigured()) {
          return blockPage("Login is not available",
            "Firebase is not configured on this server yet, so nobody can log in.", []);
        }
        return requestJson("GET", "/api/staff/me").then((json) => {
          showStaff(json.staff);
          setAuthState("ok");
          watchLogin(auth);
        });
      })
      .catch((error) => {
        if (error instanceof ApiError && error.status === 401) {
          return goToLogin(loginUrl(error.body.hadLogin));
        }
        if (error instanceof ApiError && error.status === 403) {
          return blockPage("You cannot open this page",
            error.body.error || "Only staff can use this page.",
            [button("Log out", "btn-secondary", logout)]);
        }
        if (error instanceof ApiError && error.status === 503 && error.body.error) {
          // The server cannot reach Firebase, so it could not check the login.
          return blockPage("Service not available", error.body.error,
            [button("Try again", "btn-primary", () => window.location.reload())]);
        }
        return blockPage("Something went wrong",
          "We could not load your account. Please check your internet connection and try again.",
          [button("Try again", "btn-primary", () => window.location.reload())]);
      });
  }

  /* =======================================================================
   * 2. API
   * ======================================================================= */

  /** The Firebase ID token, or null if nobody is logged in (any more). It is
   *  never stored or logged by this code. */
  function idToken(forceRefresh) {
    return authModule()
      .then((auth) => auth.getIdToken(forceRefresh))
      .catch((error) => {
        if (ENDED_LOGIN_CODES.includes(error && error.code)) return null;
        throw error;
      });
  }

  /**
   * One API request with the token. If the server answers 401, the token is
   * renewed and the request is sent ONE more time (safe, because a request
   * that was refused with 401 has not changed anything).
   */
  function requestJson(method, url, body, isRetry) {
    return idToken(isRetry).then((token) => {
      // hadLogin: was there a login that stopped working, or none at all?
      if (!token) throw new ApiError(401, { hadLogin: Boolean(isRetry) });

      const options = {
        method,
        cache: "no-store",
        headers: { Accept: "application/json", Authorization: "Bearer " + token }
      };
      if (body !== undefined) {
        options.headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(body);
      }
      return fetch(url, options).then((response) => {
        if (response.status === 401 && !isRetry) return requestJson(method, url, body, true);
        return response.json().catch(() => ({})).then((json) => {
          if (response.status === 401) json.hadLogin = true;
          if (!response.ok) throw new ApiError(response.status, json);
          return json;
        });
      });
    });
  }

  function apiRequest(method, url, body) {
    return session.then(() => requestJson(method, url, body)).catch((error) => {
      // The login ended while the page was open. Reading pages go to /login;
      // the update form handles it itself, so the typed note is not lost.
      if (method === "GET" && error instanceof ApiError && error.status === 401 && !hasUnsavedWork()) {
        return goToLogin(loginUrl(true));
      }
      throw error;
    });
  }

  function apiUrl(id) {
    return "/api/staff/complaints/" + encodeURIComponent(id);
  }

  function getComplaints() {
    return apiRequest("GET", "/api/staff/complaints").then((json) => json.complaints);
  }

  /** The complaint, or null if it does not exist or is not assigned to me. */
  function getComplaint(id) {
    return apiRequest("GET", apiUrl(id))
      .then((json) => json.complaint)
      .catch((error) => {
        if (error instanceof ApiError && error.status === 404) return null;
        throw error;
      });
  }

  function addUpdate(id, data) {
    return apiRequest("POST", apiUrl(id) + "/updates", data).then((json) => json.complaint);
  }

  /* =======================================================================
   * 3. UI helpers
   * ======================================================================= */

  /**
   * Create an element safely: text is always added as text, never as HTML, so
   * a complaint that contains "<script>" is displayed and cannot run (XSS).
   */
  function el(tag, props, children) {
    const node = document.createElement(tag);
    Object.entries(props || {}).forEach(([key, value]) => {
      if (value === null || value === undefined || value === false) return;
      if (key === "className") node.className = value;
      else if (key === "text") node.textContent = value;
      else node.setAttribute(key, value === true ? "" : value);
    });
    [].concat(children || []).forEach((child) => {
      if (child) node.append(child); // append() adds a string as plain text
    });
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function formatDate(iso) {
    return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  }

  function formatDateTime(iso) {
    return new Date(iso).toLocaleString(undefined, {
      day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit"
    });
  }

  // "In Progress" -> "badge badge-in-progress"
  function statusBadge(status) {
    return el("span", { className: "badge badge-" + status.toLowerCase().replace(/ /g, "-"), text: status });
  }

  function complaintUrl(id) {
    return "/staff/complaints/" + encodeURIComponent(id);
  }

  /** One row of a complaint list (dashboard and Assigned Complaints). */
  function complaintListItem(c) {
    return el("li", { className: "complaint-item" }, [
      el("a", { className: "complaint-link", href: complaintUrl(c.id) }, [
        el("span", { className: "complaint-title" }, [
          el("span", { className: "complaint-ref", text: "#" + c.id + " " }), c.title
        ]),
        statusBadge(c.status),
        el("span", {
          className: "complaint-meta",
          text: c.student_name + " · " + c.category + " · Submitted " + formatDate(c.created_at) +
            " · Updated " + formatDate(c.updated_at)
        })
      ])
    ]);
  }

  /** One update in a timeline. link: an optional link to its complaint. */
  function timelineItem(update, link) {
    let status = null;
    if (update.new_status) {
      status = el("div", { className: "timeline-status" }, update.old_status
        ? ["Status changed: ", statusBadge(update.old_status), " → ", statusBadge(update.new_status)]
        : ["Status: ", statusBadge(update.new_status)]);
    }
    return el("li", { className: "timeline-item" }, [
      el("div", { className: "timeline-head" }, [
        link,
        el("span", { className: "timeline-author", text: update.author_name }),
        el("span", { className: "timeline-role", text: "(" + update.author_role + ")" }),
        el("time", {
          className: "timeline-date", datetime: update.created_at, text: formatDateTime(update.created_at)
        })
      ]),
      status,
      update.note ? el("p", { className: "timeline-note", text: update.note }) : null
    ]);
  }

  /** Error box with a "Try again" button, for data that cannot be loaded. */
  function errorMessage(text) {
    return el("div", { className: "alert alert-error", role: "alert" }, [
      el("p", { text }),
      button("Try again", "btn-secondary", () => window.location.reload())
    ]);
  }

  /** Sort helper: newest first by a date field; equal dates by highest id. */
  function newestFirst(field) {
    return (a, b) => b[field].localeCompare(a[field]) || b.id - a.id;
  }

  function setUpNavToggle() {
    const toggle = document.querySelector(".nav-toggle");
    const nav = document.getElementById("main-nav");
    toggle.addEventListener("click", () => {
      const open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", String(open));
      toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    });
  }

  setUpNavToggle();
  const session = startSession(); // resolves when the login is confirmed

  // Leaving the page with an unsaved update: the browser asks first.
  window.addEventListener("beforeunload", (event) => {
    if (!leavingPage && hasUnsavedWork()) event.preventDefault();
  });

  // Public interface used by the page scripts.
  return {
    STATUS_ORDER,
    ApiError,
    getComplaints,
    getComplaint,
    addUpdate,
    setUnsavedWorkCheck: (check) => { hasUnsavedWork = check; },
    newestFirst,
    el,
    clear,
    formatDateTime,
    statusBadge,
    complaintUrl,
    complaintListItem,
    timelineItem,
    errorMessage
  };
})();
