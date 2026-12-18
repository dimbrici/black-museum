def http_label(code):
    if isinstance(code, bool):
        raise ValueError(f"bad status: {code}")  # noqa: TRY004
    if isinstance(code, str):
        code = int(code)
    if code == 200:
        return "OK"
    elif code == 201:
        return "Created"
    elif code == 204:
        return "No Content"
    elif 200 <= code <= 299:
        return "Success"
    elif code == 301 or code == 302:
        return "Redirect"
    elif 300 <= code <= 399:
        return "Redirection"
    elif code == 404:
        return "Not Found"
    elif code == 418:
        return "Teapot"
    elif code == 429:
        return "Slow Down"
    elif 400 <= code <= 499:
        return "Client Error"
    elif 500 <= code <= 599:
        return "Server Error"
    elif 100 <= code <= 199:
        return "Info"
    raise ValueError(f"bad status: {code}")
