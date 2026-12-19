/*
 * app/static/js/auth.js
 *
 * Purpose: Firebase login helpers used by every page (Member 3):
 *   login(email, password)   sign in with email + password
 *   logout()                 sign out
 *   getIdToken()             a fresh Firebase ID token for API requests
 *   onUserChanged(callback)  be told when the user signs in or out
 *   isConfigured()           false if the page has no Firebase web config
 *   loginErrorMessage(error) a friendly message for a failed login
 *
 * This is an ES module. Pages that use ordinary (non-module) scripts, such as
 * the Student pages, can use the same functions through
 *     window.CampusConnectAuth
 * which is set when this module has loaded (the "campusconnect:auth-ready"
 * event is sent on window at that moment).
 *
 * For API requests (Student API, see docs/student-module-integration.md):
 *     const token = await CampusConnectAuth.getIdToken();
 *     headers.Authorization = "Bearer " + token;   // only if token is not null
 *
 * There is NO sign-up and NO role choice here. Roles are stored in the
 * CampusConnect users table and decided on the server; the browser never
 * chooses or sends a role.
 */

import {
  onAuthStateChanged,
  signInWithEmailAndPassword,
  signOut
} from "https://www.gstatic.com/firebasejs/13.4.0/firebase-auth.js";
import { auth } from "./firebase-init.js";

/** True when the page has a complete Firebase web config. */
export function isConfigured() {
  return auth !== null;
}

function notConfiguredError() {
  const error = new Error("Firebase is not configured on this page.");
  error.code = "campusconnect/not-configured";
  return error;
}

/** Sign in. Resolves with the Firebase user, or rejects with the Firebase error. */
export async function login(email, password) {
  if (!auth) throw notConfiguredError();
  const credential = await signInWithEmailAndPassword(auth, email, password);
  return credential.user;
}

/** Sign out (does nothing if nobody is signed in). */
export async function logout() {
  if (!auth) return;
  await signOut(auth);
}

/**
 * A Firebase ID token for the signed-in user, or null if nobody is signed in.
 *
 * Firebase keeps the token in memory and renews it automatically when it is
 * about to expire (tokens last about one hour), so calling this before EVERY
 * API request always gives a valid token. forceRefresh = true asks Firebase
 * for a brand-new token (for example after a 401 from the API).
 */
export async function getIdToken(forceRefresh = false) {
  if (!auth) return null;
  await auth.authStateReady(); // wait until Firebase knows who is signed in
  const user = auth.currentUser;
  return user ? user.getIdToken(forceRefresh) : null;
}

/**
 * Call callback(user) now and every time the user signs in or out.
 * user is the Firebase user or null. Returns a function that stops listening.
 */
export function onUserChanged(callback) {
  if (!auth) {
    callback(null);
    return () => {};
  }
  return onAuthStateChanged(auth, callback);
}

/**
 * A message that is safe and helpful to show to the user.
 * Wrong email and wrong password get the SAME message, so the page does not
 * reveal which email addresses have accounts.
 */
export function loginErrorMessage(error) {
  switch (error && error.code) {
    case "auth/invalid-credential":
    case "auth/invalid-login-credentials":
    case "auth/wrong-password":
    case "auth/user-not-found":
      return "Incorrect email or password.";
    case "auth/invalid-email":
      return "Please enter a valid email address.";
    case "auth/user-disabled":
      return "This account has been disabled. Please contact the university help desk.";
    case "auth/too-many-requests":
      return "Too many failed attempts. Please wait a few minutes and try again.";
    case "auth/network-request-failed":
      return "Could not reach the login service. Please check your internet connection.";
    case "auth/operation-not-allowed": // Email/Password is off in the Firebase Console
    case "auth/configuration-not-found": // Authentication is not set up in the project
      return "Login is not set up correctly. Please contact the university help desk.";
    case "campusconnect/not-configured":
      return "Login is not available yet because Firebase is not configured.";
    default:
      return "Sorry, you could not be logged in. Please try again.";
  }
}

// For ordinary (non-module) scripts.
window.CampusConnectAuth = Object.freeze({
  isConfigured,
  login,
  logout,
  getIdToken,
  onUserChanged,
  loginErrorMessage
});
window.dispatchEvent(new Event("campusconnect:auth-ready"));
