"""Entry point for one visible, throwaway Chromium task."""

import asyncio
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from .browser_policy import (
    REDIRECT_STATUSES,
    SIGN_IN_PAGES,
    allowed_redirect,
    allowed_request,
    is_profile,
)
from .model import COLLECTED_FIELDS, github_profile, now, valid_github_name

BROWSER_ARGS = [
    "--disable-quic",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-domain-reliability",
    "--disable-sync",
    "--no-pings",
    "--disable-extensions",
    "--disable-save-password-bubble",
    "--password-store=basic",
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--proxy-bypass-list=<-loopback>",
    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
]
EMAIL = re.compile(r"[^\s@<>]+@[^\s@<>]+\Z")


class CollectionFailure(Exception):
    pass


def send(stage, **details):
    print(json.dumps({"stage": stage, **details}, ensure_ascii=True), flush=True)


async def visible_text(page, css):
    for item in await page.locator(css).all():
        if await item.is_visible():
            text = (await item.inner_text()).strip()
            if text and len(text) <= 500 and "\0" not in text:
                return text
    return ""


async def capture(page, username):
    if not is_profile(page.url, username):
        raise CollectionFailure("浏览器仍未打开所选账号的个人主页，资料未取得。")
    handle = await visible_text(
        page, ".vcard-names .p-nickname, .vcard-names [itemprop=additionalName]"
    )
    if not valid_github_name(handle) or handle.casefold() != username.casefold():
        raise CollectionFailure(
            "页面未能确认所选账号，可能受限、尚未加载或页面结构已变化。"
        )
    name = await visible_text(
        page, ".vcard-names .p-name, .vcard-names [itemprop=name]"
    )
    email = await visible_text(
        page, ".vcard-details li[itemprop=email] a, .vcard-details a[itemprop=email]"
    )
    if not EMAIL.fullmatch(email):
        email = ""
    values = {
        "username": handle,
        "nickname": name,
        "url": github_profile(handle),
        "public_email": email,
    }
    return {
        key: {
            "value": value,
            "partial": key == "public_email"
            and any(char in value for char in ("*", "•", "…")),
            "reason": "" if value else f"本次主页未显示可确认的{COLLECTED_FIELDS[key]}",
        }
        for key, value in values.items()
    }


async def watch_redirects(session, username, sign_in):
    # Playwright's route callback receives the first URL of a redirect chain.
    # Inspect Chromium's redirect response before it contacts the next URL.
    async def inspect(event):
        result = event.get("responseStatusCode")
        if result in REDIRECT_STATUSES:
            location = next(
                (
                    header["value"]
                    for header in event["responseHeaders"]
                    if header["name"].lower() == "location"
                ),
                "",
            )
            request = event["request"]
            if location and not allowed_redirect(
                request["url"],
                location,
                result,
                request["method"],
                event["resourceType"] == "Document",
                username,
                sign_in,
            ):
                await session.send(
                    "Fetch.failRequest",
                    {"requestId": event["requestId"], "errorReason": "BlockedByClient"},
                )
                return
        await session.send("Fetch.continueResponse", {"requestId": event["requestId"]})

    session.on("Fetch.requestPaused", inspect)
    await session.send(
        "Fetch.enable", {"patterns": [{"urlPattern": "*", "requestStage": "Response"}]}
    )


async def collect(settings, directory, commands):
    from playwright.async_api import Error, async_playwright

    username, sign_in = settings["username"], settings["sign_in"]
    async with async_playwright() as playwright:
        executable = os.environ.get("WHOAMI_CHROMIUM")
        if not Path(executable or playwright.chromium.executable_path).is_file():
            raise CollectionFailure(
                "采集浏览器尚未安装。打开项目说明查看采集组件安装方式。"
            )
        browser = await playwright.chromium.launch(
            executable_path=executable,
            headless=False,
            chromium_sandbox=True,
            downloads_path=str(directory / "downloads"),
            proxy=settings["proxy"],
            args=BROWSER_ARGS,
            timeout=12000,
        )
        try:
            context = await browser.new_context(
                accept_downloads=False,
                service_workers="block",
                no_viewport=True,
            )
            await context.route_web_socket("**/*", lambda socket: socket.close())
            page = await context.new_page()
            session = await context.new_cdp_session(page)
            await watch_redirects(session, username, sign_in)

            async def guard(route):
                request = route.request
                navigation = request.is_navigation_request()
                allowed = allowed_request(
                    request.url,
                    request.method,
                    navigation,
                    username,
                    sign_in,
                )
                if allowed and navigation:
                    try:
                        allowed = request.frame == page.main_frame
                    except Error:
                        allowed = False
                if allowed:
                    await route.continue_()
                else:
                    await route.abort("blockedbyclient")

            await context.route("**/*", guard)
            page.set_default_timeout(2500)
            page.on("popup", lambda popup: asyncio.create_task(popup.close()))
            profile = github_profile(username)
            entry = (
                "https://github.com/login?" + urlencode({"return_to": "/" + username})
                if sign_in
                else profile
            )
            response = await page.goto(
                entry, wait_until="domcontentloaded", timeout=12000
            )
            if not response or not response.ok:
                raise CollectionFailure("本次页面访问失败或受限，可手工记录。")
            send("ready")
            while not page.is_closed():
                try:
                    command = await asyncio.wait_for(commands.get(), timeout=0.2)
                except TimeoutError:
                    continue
                if command == "read":
                    if sign_in and not is_profile(page.url, username):
                        # No clicks or form submissions are automated.
                        if urlsplit(page.url).path in SIGN_IN_PAGES:
                            raise CollectionFailure("登录尚未结束，无法确认目标主页。")
                        await page.goto(
                            profile, wait_until="domcontentloaded", timeout=12000
                        )
                    return await capture(page, username)
            raise CollectionFailure("浏览器窗口已关闭，资料未取得。")
        finally:
            await browser.close()


async def run(settings, task_dir):
    commands = asyncio.Queue()
    loop = asyncio.get_running_loop()
    task = asyncio.create_task(collect(settings, task_dir, commands))

    def receive():
        command = os.read(sys.stdin.fileno(), 64)
        if not command:
            loop.remove_reader(sys.stdin.fileno())
            task.cancel()
        elif b"read\n" in command:
            commands.put_nowait("read")

    loop.add_reader(sys.stdin.fileno(), receive)
    try:
        fields = await task
    except asyncio.CancelledError:
        return
    finally:
        loop.remove_reader(sys.stdin.fileno())
    send("complete", observed=now(), fields=fields)


def main():
    try:
        from playwright.async_api import Error as BrowserError
    except ImportError:
        send("error", message="未安装可选采集组件。当前仍可离线录入和管理资料。")
        return

    try:
        task_dir = Path(sys.argv[1]).resolve(strict=True)
        os.environ["TMPDIR"] = str(task_dir)
        # Read the launch message without buffering later control commands.
        initial = bytearray()
        while not initial.endswith(b"\n") and len(initial) < 4096:
            char = os.read(sys.stdin.fileno(), 1)
            if not char:
                return
            initial += char
        settings = json.loads(initial)
        if (
            not valid_github_name(settings["username"])
            or type(settings["sign_in"]) is not bool
        ):
            raise CollectionFailure("所选采集目标无效。")
        asyncio.run(run(settings, task_dir))
    except CollectionFailure as exc:
        send("error", message=str(exc))
    except (BrowserError, OSError, IndexError, KeyError, ValueError, TypeError):
        send(
            "error",
            message="浏览器启动、隔离或页面访问失败。请检查采集组件、系统沙箱和网络连接。",
        )


if __name__ == "__main__":
    main()
