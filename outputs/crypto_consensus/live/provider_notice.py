"""Only static local descriptions may reach the private terminal and event log."""
_REASONS = {
    400: "rejected the request (400).",
    401: "requires authorization (401).",
    403: "denied access (403).",
    404: "did not find the requested resource (404).",
    408: "timed out (408).",
    422: "could not process the request (422).",
    429: "limited requests (429).",
    451: "reported a legal restriction (451).",
    500: "reported a server error (500).",
    502: "reported a gateway error (502).",
    503: "was unavailable (503).",
    504: "reported a gateway timeout (504).",
}
_PREFIX = "Market provider refused this request"
_REFUSED = {name: {code: f"{_PREFIX}. {name} {description}"
                   for code, description in {**_REASONS, None:"returned a non-200 response."}.items()}
            for name in ("Jupiter", "Kraken")}
_EXIT = {text: "The provider refused the exit quote. " + text[len(_PREFIX)+2:]
         for text in _REFUSED["Jupiter"].values()}


def refusal(service, code):
    if type(service) is not str or service not in _REFUSED:
        return _PREFIX
    labels = _REFUSED[service]
    return labels.get(code, labels[None]) if type(code) is int else labels[None]


def exit_refusal(reason):
    fallback = "The exit quote could not be verified."
    return _EXIT.get(reason, fallback) if type(reason) is str else fallback
