/*
 * app/static/js/login.js
 *
 * Purpose: Runs the login page (app/templates/login.html): checks the form,
 * signs in with Firebase (auth.js), shows clear error messages, and then
 * sends the student to the dashboard (or the page they wanted to open).
 *
 * Before leaving this page it asks the SERVER who is logged in
 * (GET /api/student/me). Only if the server accepts the login does the page
 * move on. That also prevents an endless loop between /login and /student/
 * when Firebase accepts a login but the server does not.
 *
 * This is an ES module. Text is always shown with textContent (never as
 * HTML), so nothing typed or returned can run as code.
 */

import { getIdToken, isConfigured, login, loginErrorMessage, logout, onUserChanged } from "./auth.js";

const form = document.getElementById("login-form");
const fields = document.getElementById("login-fields");
const emailInput = document.getElementById("email");
const passwordInput = document.getElementById("password");
const submitButton = document.getElementById("login-button");
const errorBox = document.getElementById("login-error");
const signedInPanel = document.getElementById("signed-in");
const signedInEmail = document.getElementById("signed-in-email");
const signedInStatus = document.getElementById("signed-in-status");
const continueButton = document.getElementById("continue-button");
const logoutButton = document.getElementById("logout-button");
const notice = document.getElementById("login-notice");

const STUDENT_HOME = "/student/";
const pageParams = new URLSearchParams(window.location.search);

// A simple check only; Firebase does the real check.
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function showFieldError(input, message) {
  document.getElementById(input.id + "-error").textContent = message || "";
  if (message) input.setAttribute("aria-invalid", "true");
  else input.removeAttribute("aria-invalid");
}

function showError(message) {
  errorBox.textContent = message || "";
  errorBox.hidden = !message;
}

function setBusy(busy, label) {
  submitButton.disabled = busy;
  submitButton.textContent = busy ? label : "Log in";
}

function validate() {
  const email = emailInput.value.trim();
  const password = passwordInput.value;
  let emailError = null;
  let passwordError = null;

  if (!email) emailError = "Please enter your email address.";
  else if (!EMAIL_PATTERN.test(email)) emailError = "Please enter a valid email address.";
  if (!password) passwordError = "Please enter your password.";

  showFieldError(emailInput, emailError);
  showFieldError(passwordInput, passwordError);
  if (emailError) emailInput.focus();
  else if (passwordError) passwordInput.focus();
  return emailError || passwordError ? null : { email, password };
}

/**
 * Where to go after login: the student page in ?next=..., or the dashboard.
 * Only pages of this site under /student/ are accepted, so a prepared link
 * cannot use the login page to send somebody to another website.
 */
function destination() {
  try {
    const url = new URL(pageParams.get("next") || STUDENT_HOME, window.location.origin);
    if (url.origin === window.location.origin && url.pathname.startsWith(STUDENT_HOME)) {
      return url.pathname + url.search;
    }
  } catch (error) {
    /* Not a valid address: use the dashboard. */
  }
  return STUDENT_HOME;
}

async function askServer(forceRefresh) {
  const token = await getIdToken(forceRefresh);
  return fetch("/api/student/me", {
    cache: "no-store",
    headers: { Accept: "application/json", Authorization: "Bearer " + token }
  });
}

/** Returns null if the server accepts this login, or a message if not. */
async function serverProblem() {
  try {
    let response = await askServer(false);
    if (response.status === 401) response = await askServer(true); // with a new token
    if (response.ok) return null;
    if (response.status === 401) {
      return "Your email and password are correct, but the CampusConnect server could not confirm " +
        "your login. Please log out and try again. If it keeps happening, contact the university help desk.";
    }
    const body = await response.json().catch(() => ({}));
    if (response.status === 403 && body.error) return body.error;
    return "Sorry, something went wrong on the server. Please try again later.";
  } catch (error) {
    return "Could not reach the CampusConnect server. Please check your connection and try again.";
  }
}

// Counts sign-ins and sign-outs, so a slow answer for an earlier user is ignored.
let visit = 0;

async function showSignedIn(user) {
  const thisVisit = ++visit;
  signedInEmail.textContent = user.email || "your account";
  signedInStatus.textContent = "Opening your dashboard…";
  signedInPanel.hidden = false;
  continueButton.hidden = true;
  form.hidden = true;
  notice.hidden = true;
  showError(null);

  const problem = await serverProblem();
  if (thisVisit !== visit) return;
  if (problem) {
    signedInStatus.textContent = "";
    continueButton.hidden = false;
    showError(problem);
    return;
  }
  window.location.replace(destination());
}

function showSignedOut() {
  visit += 1;
  signedInPanel.hidden = true;
  form.hidden = false;
  showError(null);
  notice.hidden = pageParams.get("reason") !== "expired";
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submitButton.disabled) return; // ignore double clicks
  showError(null);

  const values = validate();
  if (!values) return;

  setBusy(true, "Logging in…");
  try {
    await login(values.email, values.password);
    // onUserChanged() below shows the signed-in panel.
  } catch (error) {
    showError(loginErrorMessage(error));
    passwordInput.focus();
  } finally {
    passwordInput.value = ""; // never keep the password on the page
    setBusy(false);
  }
});

// "Try again" after a server problem.
continueButton.addEventListener("click", () => window.location.reload());

logoutButton.addEventListener("click", async () => {
  logoutButton.disabled = true;
  try {
    await logout();
  } catch (error) {
    showError("Sorry, you could not be logged out. Please try again.");
  } finally {
    logoutButton.disabled = false;
  }
});

if (isConfigured()) {
  onUserChanged((user) => (user ? showSignedIn(user) : showSignedOut()));
  document.getElementById("login-loading").hidden = true;
  fields.disabled = false;
}
// When Firebase is not configured, the form stays disabled and the page
// already shows a message (rendered by Flask).
