"""
app/security_headers.py

Purpose: Adds security headers to every answer of the server. They tell the
browser what a CampusConnect page is allowed to do.

Content-Security-Policy is the most important one: the browser loads scripts
only from this site and from Google's Firebase address. A script that somebody
managed to write into a page would not run.

Adding something new to a page later? Keep scripts and styles in files under
app/static/ (no <script>code</script>, no style="..."), or the browser will
block them.

On phones, the browser console shows one blocked script from apis.google.com.
Firebase wants it for logins in a pop-up window. We do not use those, so it
stays blocked; the login with email and password works without it.
"""

CONTENT_SECURITY_POLICY = {
    "default-src": "'self'",
    # The Firebase Web SDK (see app/static/js/firebase-init.js).
    "script-src": "'self' https://www.gstatic.com",
    # Firebase: log in, and renew the login.
    "connect-src": "'self' https://identitytoolkit.googleapis.com "
                   "https://securetoken.googleapis.com",
    "object-src": "'none'",
    "base-uri": "'self'",
    "form-action": "'self'",
    # No other website may show CampusConnect inside its own page.
    "frame-ancestors": "'none'",
}

SECURITY_HEADERS = {
    "Content-Security-Policy": "; ".join(
        f"{name} {value}" for name, value in CONTENT_SECURITY_POLICY.items()
    ),
    "X-Frame-Options": "DENY",  # the same as frame-ancestors, for old browsers
    "X-Content-Type-Options": "nosniff",  # never guess the type of a file
    # Other websites only learn our address, never the full page address.
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=()",
}


def _add_security_headers(response):
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response


def init_security_headers(app):
    app.after_request(_add_security_headers)
