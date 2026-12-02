"""The GitHub adapter's fixed page and resource scope."""

from urllib.parse import parse_qs, urljoin, urlsplit

from .model import github_profile

HOSTS = frozenset(
    {"github.com", "github.githubassets.com", "avatars.githubusercontent.com"}
)
SIGN_IN_PAGES = frozenset(
    {
        "/login",
        "/session",
        "/sessions/two-factor",
        "/sessions/two-factor/app",
        "/sessions/two-factor/totp",
        "/sessions/two-factor/recovery",
    }
)
SIGN_IN_FORMS = SIGN_IN_PAGES - {"/login"}
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
RESERVED_PATHS = {
    "account",
    "billing",
    "codespaces",
    "dashboard",
    "issues",
    "join",
    "login",
    "logout",
    "new",
    "notifications",
    "organizations",
    "orgs",
    "pulls",
    "search",
    "session",
    "sessions",
    "settings",
    "signup",
}


def is_profile(url, username):
    target = urlsplit(github_profile(username))
    actual = urlsplit(url)
    return (
        actual.scheme == "https"
        and actual.netloc.lower() == target.netloc
        and username.casefold() not in RESERVED_PATHS
        and actual.path.rstrip("/").casefold() == target.path.casefold()
    )


def allowed_request(url, method, navigation, username, sign_in):
    try:
        destination = urlsplit(url)
    except ValueError:
        return False
    host = destination.netloc.lower()
    if destination.scheme != "https" or host not in HOSTS:
        return False
    if host != "github.com":
        return not navigation and method in ("GET", "HEAD")
    if sign_in and destination.path in SIGN_IN_PAGES:
        query = parse_qs(destination.query, keep_blank_values=True)
        redirects = query.get("return_to", ())
        if any(
            value and value.casefold() != "/" + username.casefold()
            for value in redirects
        ):
            return False
        return navigation and (
            method in ("GET", "HEAD")
            or (method == "POST" and destination.path in SIGN_IN_FORMS)
        )
    return method in ("GET", "HEAD") and is_profile(url, username)


def allowed_redirect(
    request_url, location, status, method, navigation, username, sign_in
):
    if status in (301, 302, 303) and method == "POST":
        method = "GET"
    try:
        destination = urljoin(request_url, location)
    except ValueError:
        return False
    return allowed_request(destination, method, navigation, username, sign_in)
