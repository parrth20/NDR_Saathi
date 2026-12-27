"""Security headers for our own pages (customer chat and ops console)."""

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


def security_headers(get_response):
    def middleware(request):
        response = get_response(request)
        if request.path.startswith(("/c/", "/ops/")):
            response.setdefault("Content-Security-Policy", CSP)  # only our static JS/CSS can run
            # same-origin: token never leaks to other sites. ("no-referrer" makes Chrome send
            # Origin: null on form posts, which fails Django CSRF.)
            response.setdefault("Referrer-Policy", "same-origin")
            response.setdefault("Cache-Control", "no-store")
        return response
    return middleware
