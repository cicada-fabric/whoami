"""Per-task navigation, resource, and authentication scope."""

from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlencode, urljoin, urlsplit

from .model import github_profile
from .platforms import GITHUB, Site, match_route, split_web_url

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
WRITES = {
    "bind",
    "cancel",
    "checkout",
    "change-password",
    "delete",
    "deactivate",
    "logout",
    "revoke",
    "signout",
    "unlink",
    "unfollow",
    "unsubscribe",
    "withdraw",
    "purchase",
    "payment",
    "pay",
    "reset-password",
    "reset",
    "register",
    "remove",
    "sign-out",
    "signup",
    "terminate",
}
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


@dataclass(frozen=True, slots=True)
class Scope:
    site: Site
    target: str
    sign_in: bool

    @property
    def entry(self):
        if self.site.id != GITHUB:
            return self.site.entry
        if self.sign_in:
            return "https://github.com/login?" + urlencode(
                {"return_to": "/" + self.target}
            )
        return github_profile(self.target)

    @property
    def hosts(self):
        return HOSTS if self.site.id == GITHUB else self.site.hosts

    def request(self, url, method, navigation, *, resource_type="", embedded=False):
        if self.site.id == GITHUB:
            return not embedded and allowed_request(
                url, method, navigation, self.target, self.sign_in
            )
        parts = split_web_url(url)
        if parts is None or parts.hostname not in self.hosts:
            return False
        site = self.site
        segments = {
            segment.partition(".")[0].casefold()
            for segment in unquote(parts.path).split("/")
        }
        if segments & WRITES:
            return False
        actions = parse_qs(parts.query).get("action", ())
        if any(action.casefold() in WRITES for action in actions):
            return False
        if embedded and not match_route(parts, site.embedded):
            return False
        if method == "POST":
            # These are browser-owned login forms and specific read requests only.
            if match_route(parts, site.read_posts):
                return not navigation
            if not self.sign_in or not match_route(parts, site.auth_posts):
                return False
            if parts.hostname == "passport.baidu.com" and parts.path == "/v2/api/":
                return parts.query.partition("&")[0].partition("=")[0] in (
                    "login",
                    "logincheck",
                )
            return True
        if method == "OPTIONS":
            return not navigation and (
                match_route(parts, site.auth_posts)
                or match_route(parts, site.read_posts)
            )
        if method not in ("GET", "HEAD"):
            return False
        if navigation:
            routes = (
                site.profiles + site.pages + (site.auth_pages if self.sign_in else ())
            )
            entry = urlsplit(self.entry)
            return match_route(parts, routes + (entry.hostname + (entry.path or "/"),))
        return resource_type.lower() not in {"media", "ping", "texttrack"}

    def redirect(self, request_url, location, status, method, navigation, **options):
        if status in (301, 302, 303) and method == "POST":
            method = "GET"
        try:
            destination = urljoin(request_url, location)
        except ValueError:
            return False
        return self.request(destination, method, navigation, **options)

    def websocket(self, url):
        parts = split_web_url(url, "wss")
        return parts is not None and match_route(parts, self.site.sockets)
