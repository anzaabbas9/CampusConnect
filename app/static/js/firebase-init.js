/*
 * app/static/js/firebase-init.js
 *
 * Purpose: Starts the Firebase Web SDK in the browser (Member 3).
 *
 * The configuration is the project's PUBLIC web-app config. Flask puts it in
 * the page as
 *     <script type="application/json" id="firebase-web-config">{...}</script>
 * from the FIREBASE_WEB_* settings in .env (see config.py). It is NOT written
 * in this file, so no project values are hard-coded here.
 *
 * NEVER put the service-account key (FIREBASE_CREDENTIALS_PATH) or any other
 * private key in browser JavaScript. It belongs only on the Flask server.
 *
 * This is an ES module. The Firebase SDK is loaded from Google's CDN, pinned
 * to one version so it cannot change unexpectedly.
 *
 * Exports:
 *   auth  - the Firebase Auth object, or null if the page has no web config
 */

import { initializeApp, getApps } from "https://www.gstatic.com/firebasejs/13.4.0/firebase-app.js";
import { getAuth } from "https://www.gstatic.com/firebasejs/13.4.0/firebase-auth.js";

const REQUIRED_KEYS = ["apiKey", "authDomain", "projectId", "appId"];

function readWebConfig() {
  const node = document.getElementById("firebase-web-config");
  if (!node) return null;
  try {
    const config = JSON.parse(node.textContent);
    const complete = config && REQUIRED_KEYS.every((key) => typeof config[key] === "string" && config[key]);
    return complete ? config : null;
  } catch (error) {
    return null; // Broken config: behave as "not configured".
  }
}

const webConfig = readWebConfig();

// Start Firebase only once per page, even if this module is imported twice.
export const auth = webConfig ? getAuth(getApps()[0] || initializeApp(webConfig)) : null;
