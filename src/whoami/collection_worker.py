"""Entry point for one visible, throwaway Chromium task."""

import asyncio
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

from .browser_policy import (
    REDIRECT_STATUSES,
    SIGN_IN_PAGES,
    Scope,
    is_profile,
)
from .model import (
    COLLECTED_FIELDS,
    collection_fields,
    github_profile,
    now,
    text,
    valid_github_name,
)
from .page_capture import read_profile, read_selection
from .platforms import BUILT_IN_PLATFORMS, GITHUB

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


async def watch_redirects(session, scope):
    # The ordinary Playwright route handles the first URL. Inspect redirects before following them.
    response = await session.send("Page.getFrameTree")
    main_frame = response["frameTree"]["frame"]["id"]

    async def inspect(event):
        result = event.get("responseStatusCode")
        if result in REDIRECT_STATUSES:
            location = next(
                (
                    header["value"]
                    for header in event.get("responseHeaders", ())
                    if header["name"].lower() == "location"
                ),
                "",
            )
            request = event["request"]
            navigation = event["resourceType"] == "Document"
            if location and not scope.redirect(
                request["url"],
                location,
                result,
                request["method"],
                navigation,
                resource_type=event["resourceType"],
                embedded=navigation and event["frameId"] != main_frame,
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


async def install_scope(context, page, scope):
    from playwright.async_api import Error

    async def guard(route):
        request = route.request
        navigation = request.is_navigation_request()
        embedded = False
        if navigation:
            try:
                if request.frame.page != page:
                    await route.abort("blockedbyclient")
                    return
                embedded = request.frame != page.main_frame
            except Error:
                await route.abort("blockedbyclient")
                return
        if scope.request(
            request.url,
            request.method,
            navigation,
            resource_type=request.resource_type,
            embedded=embedded,
        ):
            await route.continue_()
        else:
            await route.abort("blockedbyclient")

    async def websocket(socket):
        if scope.websocket(socket.url):
            socket.connect_to_server()
        else:
            await socket.close()

    await context.route("**/*", guard)
    await context.route_web_socket("**/*", websocket)
    await watch_redirects(await context.new_cdp_session(page), scope)


async def take_observations(page, scope, commands):
    site, target = scope.site, scope.target
    selected = {}
    while not page.is_closed():
        try:
            command = await asyncio.wait_for(commands.get(), timeout=0.2)
        except TimeoutError:
            continue
        if command.startswith("pick:") and site.id != GITHUB:
            field = command[5:]
            value = await read_selection(page, site, field)
            if not value and site.source(page.url):
                send(
                    "working",
                    message="请在临时浏览器内点击对应值。20 秒后可重试，也可以按 Esc 取消点选。",
                )
                await page.bring_to_front()
                value = await read_selection(page, site, field, click=True)
            if value:
                selected[field] = value
                send(
                    "ready",
                    message="已读取 "
                    + "、".join(COLLECTED_FIELDS[key] for key in selected),
                )
            else:
                send(
                    "ready", message="请在本人资料区选中一个可见值，再按对应字段读取。"
                )
            continue
        if command != "read":
            continue
        if site.id == GITHUB:
            if scope.sign_in and not is_profile(page.url, target):
                if urlsplit(page.url).path in SIGN_IN_PAGES:
                    send("ready", message="请在临时浏览器完成登录后再读取主页。")
                    continue
                await page.goto(
                    github_profile(target), wait_until="domcontentloaded", timeout=12000
                )
            fields = await capture(page, target)
            return fields, github_profile(target)

        fields = (await read_profile(page, site)) | selected
        if not fields:
            send(
                "ready",
                message="暂未读取到账号字段。请打开本人资料页，或选中网页上的一个值再读取。",
            )
            continue
        source = next(iter(fields.values()))["location"]
        missing = {
            key: {
                "value": "",
                "partial": False,
                "reason": "本次未读取到可核对的" + label,
            }
            for key, label in collection_fields(site.id).items()
            if key not in fields
        }
        return fields | missing, source
    raise CollectionFailure("浏览器窗口已关闭，资料未取得。")


async def collect(settings, scope, directory, commands):
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        executable = os.environ.get("WHOAMI_CHROMIUM")
        if not Path(executable or playwright.chromium.executable_path).is_file():
            raise CollectionFailure("采集浏览器尚未安装。请查看项目说明中的安装方式。")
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
            page = await context.new_page()
            await install_scope(context, page, scope)
            page.set_default_timeout(2500)
            page.on("popup", lambda popup: asyncio.create_task(popup.close()))
            response = await page.goto(
                scope.entry, wait_until="domcontentloaded", timeout=15000
            )
            if not response or response.status >= 500:
                raise CollectionFailure("本次页面访问失败或受限，可手工记录。")
            send("ready", message=scope.site.hint)
            return await take_observations(page, scope, commands)
        finally:
            await browser.close()


async def run(settings, scope, task_dir):
    commands = asyncio.Queue()
    loop = asyncio.get_running_loop()
    task = asyncio.create_task(collect(settings, scope, task_dir, commands))
    pending = bytearray()

    def receive():
        raw = os.read(sys.stdin.fileno(), 256)
        if not raw:
            loop.remove_reader(sys.stdin.fileno())
            task.cancel()
            return
        pending.extend(raw)
        lines = pending.split(b"\n")
        pending[:] = lines.pop()
        if len(pending) > 256:
            pending.clear()
        for line in lines:
            commands.put_nowait(line.decode("ascii", errors="ignore"))

    loop.add_reader(sys.stdin.fileno(), receive)
    try:
        fields, source = await task
    except asyncio.CancelledError:
        return
    finally:
        loop.remove_reader(sys.stdin.fileno())
    send("complete", observed=now(), fields=fields, location=source)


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
        site = BUILT_IN_PLATFORMS[settings["platform"]]
        target, sign_in = settings["target"], settings["sign_in"]
        valid = (
            valid_github_name(target)
            if site.id == GITHUB
            else text(target, 100) and target.strip()
        )
        if not valid or type(sign_in) is not bool:
            raise CollectionFailure("所选采集目标无效。")
        asyncio.run(run(settings, Scope(site, target, sign_in), task_dir))
    except CollectionFailure as exc:
        send("error", message=str(exc))
    except (BrowserError, OSError, IndexError, KeyError, ValueError, TypeError):
        send(
            "error",
            message="网页访问或隔离浏览器启动失败。请检查系统沙箱、网络和平台可用状态。",
        )


if __name__ == "__main__":
    main()
