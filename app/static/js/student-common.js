/*
 * app/static/js/student-common.js
 *
 * Purpose: Shared code for all Student Module pages.
 *   1. Data layer  - one place that decides WHERE complaint data comes from:
 *                    the SAMPLE data file (preview mode) or the real API.
 *                    In real mode it also checks the login first (1B).
 *   2. UI helpers  - create elements safely, format dates, status badges.
 *   3. Navigation  - the mobile menu button.
 *
 * Every page script calls StudentApp.getComplaints(), StudentApp.getComplaint(),
 * etc. The pages never touch the sample data directly, so switching to the real
 * API only means setting USE_SAMPLE_DATA = False in app/routes/student.py.
 *
 * ---------------------------------------------------------------------------
 * API CONTRACT (implemented in app/routes/student.py)
 * ---------------------------------------------------------------------------
 * Every request needs a logged-in student: it sends the header
 * "Authorization: Bearer <Firebase ID token>" (see authHeaders() below).
 *
 * GET  /api/student/me
 *      -> 200 { "student": { "full_name", "email" } }
 * GET  /api/student/complaints
 *      -> 200 { "complaints": [Complaint, ...] }   (only the logged-in student's)
 * GET  /api/student/complaints/<id>
 *      -> 200 { "complaint": Complaint }           (includes "updates")
 *      -> 404 if it does not exist OR belongs to another student
 * GET  /api/student/complaint-options
 *      -> 200 { "categories": [{ id, name, department_id, department }],
 *               "statuses": ["Open", "In Progress", "Resolved", "Closed"] }
 * POST /api/student/complaints
 *      body  { "title", "category_id", "description" }
 *      (no department: it follows from the category)
 *      -> 201 { "complaint": Complaint }
 *      -> 400 { "errors": { "<field>": "<message>" } }
 * 401 = not logged in, 403 = not a student, 500 = server error ({ "error" }).
 *
 * Complaint = { id, title, description, category_id, category, department,
 *               status, assigned_to (string or null), created_at, updated_at,
 *               updates: [{ id, created_at, author_name, author_role, note,
 *                           old_status, new_status }] }
 * Dates are UTC ISO 8601 strings, e.g. "2026-11-26T08:15:00Z".
 * ---------------------------------------------------------------------------
 */

const StudentApp = (function () {
  "use strict";

  const useSampleData = document.body.dataset.useSampleData === "true";

  // Workflow order of statuses (used for the progress tracker and sorting).
  const STATUS_ORDER = ["Open", "In Progress", "Resolved", "Closed"];

  /* =======================================================================
   * 1A. SAMPLE source (preview mode only)
   * ======================================================================= */
  // Complaints "submitted" in preview mode are kept in sessionStorage, i.e.
  // only in this browser tab, and disappear when the tab is closed.
  const PREVIEW_STORAGE_KEY = "campusconnect.preview.submittedComplaints";

  function copy(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function readPreviewSubmissions() {
    try {
      const saved = sessionStorage.getItem(PREVIEW_STORAGE_KEY);
      return saved ? JSON.parse(saved) : [];
    } catch (error) {
      return []; // Storage blocked or corrupted: just show the sample list.
    }
  }

  function savePreviewSubmissions(list) {
    try {
      sessionStorage.setItem(PREVIEW_STORAGE_KEY, JSON.stringify(list));
    } catch (error) {
      /* Storage blocked: the submission is shown once but not remembered. */
    }
  }

  function nowIso() {
    // UTC without milliseconds, the same format as the API:
    // "2026-11-26T08:15:00Z".
    return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
  }

  const sampleSource = {
    getComplaints() {
      const sample = window.STUDENT_SAMPLE_DATA;
      if (!sample) {
        return Promise.reject(new Error("Sample data file is not loaded."));
      }
      return Promise.resolve(readPreviewSubmissions().concat(copy(sample.complaints)));
    },

    getComplaint(id) {
      return this.getComplaints().then((list) => list.find((c) => c.id === id) || null);
    },

    getFormOptions() {
      const s = window.STUDENT_SAMPLE_DATA;
      return Promise.resolve({
        categories: copy(s.categories),
        statuses: copy(s.statuses)
      });
    },

    submitComplaint(data) {
      const s = window.STUDENT_SAMPLE_DATA;
      // The department follows from the category, as on the real server.
      const category = s.categories.find((c) => c.id === data.category_id) || {};

      return this.getComplaints().then((all) => {
        const nextId = all.reduce((max, c) => Math.max(max, c.id), 0) + 1;
        const time = nowIso();
        const complaint = {
          id: nextId,
          title: data.title,
          description: data.description,
          category_id: category.id,
          category: category.name,
          department: category.department,
          status: "Open",
          assigned_to: null,
          created_at: time,
          updated_at: time,
          updates: [{
            id: Date.now(), created_at: time, author_name: "You", author_role: "Student",
            note: "Complaint submitted.", old_status: null, new_status: "Open"
          }]
        };
        savePreviewSubmissions([complaint].concat(readPreviewSubmissions()));
        return complaint;
      });
    }
  };

  /* =======================================================================
   * 1B. LOGIN SESSION (used when USE_SAMPLE_DATA = False)
   *
   * The page content stays hidden (body data-auth="checking", see student.css)
   * until the server has confirmed the login with GET /api/student/me:
   *   - not logged in            -> go to /login, and come back afterwards
   *   - not a student account    -> show the server's message and "Log out"
   *   - server/network problem   -> show an error and "Try again"
   * This is for a good experience only. The real protection is the API, which
   * checks every single request.
   * ======================================================================= */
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
  // The submit form sets this to a function that returns true when the
  // student has typed something that has not been sent yet.
  let hasUnsavedWork = () => false;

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
    setAuthState("checking"); // hide the student's data immediately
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
      const script = document.getElementById("auth-module");
      if (script) script.addEventListener("error", fail);
    });
  }

  /** The Firebase ID token, or null if nobody is logged in (any more). */
  function idToken(forceRefresh) {
    return authModule()
      .then((auth) => auth.getIdToken(forceRefresh))
      .catch((error) => {
        if (ENDED_LOGIN_CODES.includes(error && error.code)) return null;
        throw error;
      });
  }

  // The header that tells Flask which student is making the request. The
  // token is never stored or logged by this code.
  function authHeaders(forceRefresh) {
    return idToken(forceRefresh).then((token) => (token ? { Authorization: "Bearer " + token } : null));
  }

  /** Replace the whole page with one message (e.g. "Only students ..."). */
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
        !window.confirm("You have a complaint that is not submitted yet. Log out and lose it?")) {
      return Promise.resolve();
    }
    return authModule()
      .then((auth) => auth.logout())
      .then(() => goToLogin(LOGIN_PAGE))
      .catch(() => window.alert("Sorry, you could not be logged out. Please try again."));
  }

  function showStudent(student) {
    document.querySelectorAll("[data-student-name]").forEach((node) => {
      node.textContent = student.full_name;
    });
    document.querySelectorAll("[data-student-greeting]").forEach((node) => {
      node.textContent = ", " + student.full_name;
    });
  }

  /** Keep watching: logging out (or switching account) in another tab of this
   *  browser must also close this page. */
  function watchLogin(auth) {
    let currentUid;
    auth.onUserChanged((user) => {
      const uid = user ? user.uid : null;
      if (currentUid === undefined) {
        currentUid = uid;
        return;
      }
      if (leavingPage || uid === currentUid) return;
      // The login ended while a complaint is being written: keep the page, so
      // the text is not lost. Submitting it asks the student to log in again.
      // (If somebody ELSE logs in, uid is different and the page does close.)
      if (uid === null && hasUnsavedWork()) return;
      goToLogin(loginUrl(false));
    });
  }

  function startSession() {
    const logoutButton = document.getElementById("logout-button");
    if (logoutButton) logoutButton.addEventListener("click", logout);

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
        return requestJson("GET", "/api/student/me").then((json) => {
          showStudent(json.student);
          setAuthState("ok");
          watchLogin(auth);
          return json.student;
        });
      })
      .catch((error) => {
        if (error instanceof ApiError && error.status === 401) {
          return goToLogin(loginUrl(error.body.hadLogin));
        }
        if (error instanceof ApiError && error.status === 403) {
          return blockPage("You cannot open this page",
            error.body.error || "Only students can use this page.",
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
   * 1C. REAL API source (used when USE_SAMPLE_DATA = False)
   * ======================================================================= */

  // Thrown when the server answers with an error status.
  class ApiError extends Error {
    constructor(status, body) {
      super("Request failed with status " + status);
      this.status = status;
      this.body = body || {};
    }
  }

  /**
   * One API request with the student's token. If the server answers 401, the
   * token is renewed and the request is sent ONE more time (safe, because a
   * request that was refused with 401 has not changed anything).
   */
  function requestJson(method, url, body, isRetry) {
    return authHeaders(isRetry).then((headers) => {
      // hadLogin: was there a login that stopped working, or none at all?
      if (!headers) throw new ApiError(401, { hadLogin: Boolean(isRetry) });

      const options = {
        method,
        cache: "no-store",
        headers: Object.assign({ Accept: "application/json" }, headers)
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

  let session = null; // set below in real mode: resolves when the login is confirmed

  function apiRequest(method, url, body) {
    return session.then(() => requestJson(method, url, body)).catch((error) => {
      // The login ended while the page was open. Reading pages go to /login;
      // the submit form handles it itself, so the typed text is not lost.
      if (method === "GET" && error instanceof ApiError && error.status === 401) {
        return goToLogin(loginUrl(true));
      }
      throw error;
    });
  }

  const apiSource = {
    getComplaints() {
      return apiRequest("GET", "/api/student/complaints").then((json) => json.complaints || []);
    },
    getComplaint(id) {
      return apiRequest("GET", "/api/student/complaints/" + encodeURIComponent(id))
        .then((json) => json.complaint)
        .catch((error) => {
          if (error instanceof ApiError && error.status === 404) return null;
          throw error;
        });
    },
    getFormOptions() {
      return apiRequest("GET", "/api/student/complaint-options");
    },
    submitComplaint(data) {
      return apiRequest("POST", "/api/student/complaints", data).then((json) => json.complaint);
    }
  };

  const source = useSampleData ? sampleSource : apiSource;

  /* =======================================================================
   * 2. UI helpers
   * ======================================================================= */

  /**
   * Create an element safely.
   *   el("a", { href: "/x", className: "link" }, ["Text", otherElement])
   * Text is always added with textContent, never as HTML, so user input such
   * as "<script>" is displayed as plain text and cannot run (prevents XSS).
   */
  function el(tag, props, children) {
    const node = document.createElement(tag);
    Object.entries(props || {}).forEach(([key, value]) => {
      if (value === null || value === undefined || value === false) return;
      if (key === "className") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key === "dataset") Object.assign(node.dataset, value);
      else node.setAttribute(key, value === true ? "" : value);
    });
    [].concat(children || []).forEach((child) => {
      if (child === null || child === undefined || child === false) return;
      node.appendChild(typeof child === "string" || typeof child === "number"
        ? document.createTextNode(String(child)) : child);
    });
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function parseDate(iso) {
    const d = new Date(iso);
    return isNaN(d.getTime()) ? null : d;
  }

  function formatDate(iso) {
    const d = parseDate(iso);
    return d ? d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—";
  }

  function formatDateTime(iso) {
    const d = parseDate(iso);
    return d ? d.toLocaleString(undefined, {
      day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit"
    }) : "—";
  }

  // "In Progress" -> "badge badge-in-progress"
  function statusBadge(status) {
    const slug = String(status || "unknown").toLowerCase().replace(/[^a-z0-9]+/g, "-");
    return el("span", { className: "badge badge-" + slug, text: status || "Unknown" });
  }

  function complaintRef(id) {
    return "#" + id;
  }

  function complaintUrl(id) {
    return "/student/complaints/" + encodeURIComponent(id);
  }

  // { name: "Other", department: "Hostel Management" } -> "Other (Hostel Management)"
  // Several departments have a category with the same name, so the
  // department is always shown with it.
  function categoryLabel(category) {
    return category.department ? category.name + " (" + category.department + ")" : category.name;
  }

  /** One row of a complaint list (used on the dashboard and My Complaints). */
  function complaintListItem(c) {
    return el("li", { className: "complaint-item" }, [
      el("a", { className: "complaint-link", href: complaintUrl(c.id) }, [
        el("span", { className: "complaint-title" }, [
          el("span", { className: "complaint-ref", text: complaintRef(c.id) + " " }),
          c.title
        ]),
        statusBadge(c.status),
        el("span", {
          className: "complaint-meta",
          text: c.category + " · " + c.department + " · Submitted " + formatDate(c.created_at) +
            " · Updated " + formatDate(c.updated_at)
        })
      ])
    ]);
  }

  /** Friendly error box, with a "Try again" button, for data that cannot be loaded. */
  function errorMessage(text) {
    return el("div", { className: "alert alert-error", role: "alert" }, [
      el("p", { text }),
      button("Try again", "btn-secondary", () => window.location.reload())
    ]);
  }

  /** Sort helper: newest first by a date field; equal dates by highest id. */
  function newestFirst(field) {
    return (a, b) => String(b[field]).localeCompare(String(a[field])) || b.id - a.id;
  }

  /* =======================================================================
   * 3. Mobile navigation toggle
   * ======================================================================= */
  function setUpNavToggle() {
    const toggle = document.querySelector(".nav-toggle");
    const nav = document.getElementById("main-nav");
    if (!toggle || !nav) return;
    toggle.addEventListener("click", () => {
      const open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", String(open));
      toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    });
  }
  setUpNavToggle();

  if (!useSampleData) session = startSession();

  // Leaving the page with an unsent complaint: the browser asks first.
  window.addEventListener("beforeunload", (event) => {
    if (!leavingPage && hasUnsavedWork()) event.preventDefault();
  });

  // Public interface used by the page scripts.
  return {
    useSampleData,
    STATUS_ORDER,
    getComplaints: () => source.getComplaints(),
    getComplaint: (id) => source.getComplaint(id),
    getFormOptions: () => source.getFormOptions(),
    submitComplaint: (data) => source.submitComplaint(data),
    ApiError,
    loginUrl,
    setUnsavedWorkCheck: (check) => { hasUnsavedWork = check; },
    newestFirst,
    el,
    clear,
    formatDate,
    formatDateTime,
    statusBadge,
    complaintRef,
    complaintUrl,
    categoryLabel,
    complaintListItem,
    errorMessage
  };
})();
