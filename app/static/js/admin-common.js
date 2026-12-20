/*
 * app/static/js/admin-common.js
 *
 * Purpose: Shared code for all Admin Module pages.
 *   1. Login     - checks the login before anything is shown, and logs out.
 *   2. API       - every request to /api/admin, with the Firebase ID token.
 *   3. UI helpers and the mobile menu button.
 *
 * It works like staff-common.js but is a separate file, so that changing the
 * admin pages cannot break the student or staff pages.
 *
 * API (app/routes/admin.py and admin_users.py):
 *   GET   /api/admin/me                          -> { admin: { full_name, email } }
 *   GET   /api/admin/dashboard                   -> { total, by_status, unassigned, staff, latest }
 *   GET   /api/admin/complaint-options           -> { departments, categories, statuses }
 *   GET   /api/admin/complaints?...              -> { complaints, total }
 *   GET   /api/admin/complaints/<id>             -> { complaint }
 *   POST  /api/admin/complaints/<id>/assignments -> 201 { complaint }
 *   GET   /api/admin/staff                       -> { staff, departments }
 *   GET   /api/admin/staff/<id>                  -> { staff }
 *   PATCH /api/admin/staff/<id>                  -> { staff }
 *   GET   /api/admin/users?...                   -> { users, total }
 *   POST  /api/admin/users                       -> 201 { user, email_sent }
 *   GET   /api/admin/users/<id>                  -> { user }
 *   PATCH /api/admin/users/<id>                  -> { user }
 *   PUT   /api/admin/users/<id>/account          -> { user, changed }
 *   POST  /api/admin/users/<id>/password-email   -> { email_sent }
 * 400 = not valid, 401 = not logged in, 403 = not an admin, 404 = not found,
 * 409 = not possible now, 429 = too soon, 500 and 503 = server problem (all
 * with { error }).
 */

const AdminApp = (function () {
  "use strict";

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
    leavingPage = true;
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

  /** Replace the whole page with one message (e.g. "Only administrators ..."). */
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
    return authModule()
      .then((auth) => auth.logout())
      .then(() => goToLogin(LOGIN_PAGE))
      .catch(() => window.alert("Sorry, you could not be logged out. Please try again."));
  }

  function showAdmin(admin) {
    document.querySelectorAll("[data-admin-name]").forEach((node) => {
      node.textContent = admin.full_name;
    });
    document.querySelectorAll("[data-admin-greeting]").forEach((node) => {
      node.textContent = ", " + admin.full_name;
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
      if (!leavingPage && uid !== currentUid) goToLogin(loginUrl(false));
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
        return requestJson("GET", "/api/admin/me").then((json) => {
          showAdmin(json.admin);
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
            error.body.error || "Only administrators can use this page.",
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

  /** A request of a page script: waits for the login check first. If the
   *  login has ended in the meantime, the browser goes to the login page. */
  function request(method, url, body) {
    return session.then(() => requestJson(method, url, body)).catch((error) => {
      if (error instanceof ApiError && error.status === 401) return goToLogin(loginUrl(true));
      throw error;
    });
  }

  /* =======================================================================
   * 3. UI helpers
   * ======================================================================= */

  /**
   * Create an element safely: text is always added as text, never as HTML, so
   * a name or complaint that contains "<script>" cannot run (XSS).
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

  // Can this person log in? (Firebase account)
  function accountBadge(account) {
    const look = { Active: "badge-resolved", Disabled: "badge-disabled", Inactive: "badge-disabled" }[account] || "badge-closed";
    return el("span", { className: "badge " + look, text: account });
  }

  function complaintUrl(id) {
    return "/admin/complaints/" + encodeURIComponent(id);
  }

  function staffUrl(id) {
    return "/admin/staff/" + encodeURIComponent(id);
  }

  function userUrl(id) {
    return "/admin/users/" + encodeURIComponent(id);
  }

  /** 1, "complaint" -> "1 complaint";  2, "complaint" -> "2 complaints" */
  function plural(count, word) {
    return count + " " + word + (count === 1 ? "" : "s");
  }

  /**
   * A table. Every row is a list of cells, in the same order as headings; a
   * cell is a text or an element. On small screens each row becomes a card
   * (admin.css), which uses data-label to show the heading next to the value.
   */
  function table(caption, headings, rows) {
    return el("table", { className: "data-table" }, [
      el("caption", { className: "visually-hidden", text: caption }),
      el("thead", {}, el("tr", {}, headings.map((text) => el("th", { scope: "col", text })))),
      el("tbody", {}, rows.map((cells) =>
        el("tr", {}, cells.map((cell, i) => el("td", { "data-label": headings[i] }, el("span", {}, [cell]))))))
    ]);
  }

  /** Grey boxes with a label and a value (a <dl>). items: [[label, value]] */
  function detailList(items) {
    return el("dl", { className: "detail-meta" }, items.map(([label, value]) =>
      el("div", {}, [el("dt", { text: label }), el("dd", {}, [value])])));
  }

  function emptyState(title, text) {
    return el("div", { className: "empty-state" }, [el("h3", { text: title }), el("p", { text })]);
  }

  /** Error box with a "Try again" button, for data that cannot be loaded. */
  function errorMessage(text) {
    return el("div", { className: "alert alert-error", role: "alert" }, [
      el("p", { text }),
      button("Try again", "btn-secondary", () => window.location.reload())
    ]);
  }

  /** Show one success or error message in box. No text: only clear the box. */
  function showMessage(box, type, text) {
    clear(box);
    if (!text) return;
    box.appendChild(el("div", {
      className: "alert alert-" + type, role: type === "error" ? "alert" : "status"
    }, [el("p", { text })]));
    box.scrollIntoView({ block: "nearest" });
  }

  /** What went wrong when saving: the server's own message if there is one. */
  function saveErrorText(error) {
    if (error instanceof ApiError) {
      return error.body.error || "Sorry, this could not be saved. Please try again later.";
    }
    return "The server did not answer, so this may or may not have been saved. " +
      "Please check your connection and reload the page before you try again.";
  }

  /* ---------- Filters that are also in the address bar ---------- */

  /** Copy ?name=value into the form. Values that a list does not offer are
   *  ignored. */
  function readFilters(form, names) {
    const params = new URLSearchParams(window.location.search);
    names.forEach((name) => {
      const field = form.elements[name];
      const value = params.get(name);
      if (value === null) return;
      if (!field.options || Array.from(field.options).some((o) => o.value === value)) field.value = value;
    });
  }

  /** The filters in use, as URLSearchParams. They are also written to the
   *  address bar, so links work and a page refresh keeps them. */
  function writeFilters(form, names) {
    const params = new URLSearchParams();
    names.forEach((name) => {
      const value = form.elements[name].value.trim();
      if (value && !(name === "sort" && value === "newest")) params.set(name, value);
    });
    const query = params.toString();
    history.replaceState(null, "", window.location.pathname + (query ? "?" + query : ""));
    return params;
  }

  function addOptions(select, items) {
    items.forEach((item) => select.appendChild(el("option", { value: item.id, text: item.name })));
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

  // Public interface used by the page scripts.
  return {
    ApiError, request,
    el, clear, plural, formatDate, formatDateTime, statusBadge, accountBadge, complaintUrl, staffUrl, userUrl,
    table, detailList, emptyState, errorMessage, showMessage, saveErrorText,
    readFilters, writeFilters, addOptions
  };
})();
