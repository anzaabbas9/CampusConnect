/*
 * app/static/js/login-offline.js
 *
 * Purpose: Tells the user when the login page cannot load Firebase (for
 * example without an internet connection). login.js cannot do this itself:
 * if Firebase is missing, login.js never starts.
 *
 * This is an ordinary script that loads BEFORE login.js. The browser sends an
 * "error" event to the <script id="login-module"> element when login.js or
 * one of the files it imports could not be loaded.
 */
window.addEventListener("error", (event) => {
  if (!event.target || event.target.id !== "login-module") return;
  document.getElementById("login-loading").hidden = true;
  document.getElementById("login-offline").hidden = false;
}, true); // true: this event is only visible in the capture phase

document.getElementById("reload-button").addEventListener("click", () => window.location.reload());
