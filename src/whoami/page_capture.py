"""Extract visible identity values from an approved self-profile page."""

import re

from .model import CREDENTIAL_VALUE, now, text

LABELS = {
    "username": (
        "username",
        "user name",
        "handle",
        "account name",
        "用户名",
        "账号名",
        "账户名",
    ),
    "nickname": (
        "display name",
        "profile name",
        "nickname",
        "name",
        "显示昵称",
        "显示名称",
        "昵称",
        "姓名",
    ),
    "identifier": (
        "user id",
        "account id",
        "uid",
        "用户id",
        "账号id",
        "账号标识",
        "微信号",
        "qq号",
        "qq号码",
        "抖音号",
        "快手号",
        "小红书号",
        "微博uid",
    ),
    "email": (
        "email",
        "e-mail",
        "email address",
        "account email",
        "邮箱",
        "电子邮箱",
        "电子邮件",
        "电子邮件地址",
        "账号邮箱",
        "绑定邮箱",
    ),
    "phone": (
        "phone",
        "phone number",
        "mobile number",
        "mobile phone",
        "手机号",
        "手机号码",
        "绑定手机",
        "绑定手机号",
        "联系电话",
    ),
}
MASK_MARKS = "*•…"
EMAIL = re.compile(r"[^\s@<>]+@[^\s@<>]+\Z")
MASKED_EMAIL = re.compile(r"[A-Za-z0-9.*@+_•…-]{4,180}\Z")
PHONE = re.compile(r"\+?[\d() .*•…-]{5,30}\Z")
JWT = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
UNAVAILABLE = {
    "登录",
    "未登录",
    "未绑定",
    "暂无",
    "添加",
    "编辑",
    "设置",
    "验证",
    "请登录",
    "请绑定",
    "sign in",
    "log in",
    "edit",
    "add",
    "none",
    "not set",
    "verified",
    "not verified",
    "unknown",
    "-",
}


def observation(key, value, source):
    if not text(value, 180) or not value or any(ch in value for ch in "\r\n\t"):
        return None
    value = value.strip()
    if (
        not value
        or value.casefold() in UNAVAILABLE
        or CREDENTIAL_VALUE.search(value)
        or JWT.search(value)
    ):
        return None
    if key not in LABELS or value.strip(" :：").casefold() in LABELS[key]:
        return None
    if re.search(
        r"password|one-time code|verification code|验证码|登录口令|访问令牌",
        value,
        re.IGNORECASE,
    ):
        return None
    partial = key in ("email", "phone", "identifier") and any(
        mark in value for mark in MASK_MARKS
    )
    if key == "email" and not (
        EMAIL.fullmatch(value) or (partial and MASKED_EMAIL.fullmatch(value))
    ):
        return None
    if key == "phone" and (
        not PHONE.fullmatch(value)
        or sum(ch.isdecimal() for ch in value) < (2 if partial else 6)
    ):
        return None
    if key in ("username", "identifier") and value.isdecimal() and len(value) <= 4:
        return None
    return {
        "value": value,
        "partial": partial,
        "reason": "",
        "location": source,
        "observed": now(),
    }


# The script reads values next to exact labels, or a single selection made by the user.
# It never reads sign-in inputs, page storage, hidden fields, or a whole page.
DOM_FIELDS = r"""
({aliases, mode, expected}) => {
    const loginControl = 'input[type="password"], input[autocomplete="one-time-code"], ' +
        'input[autocomplete*="password" i], input[name="code" i], input[id*="otp" i]';
    const secret = loginControl + ', input[type="hidden"], ' +
        'input[name*="password" i], input[name*="token" i], input[name*="otp" i], ' +
        '[data-testid*="qrcode" i], [data-testid*="captcha" i]';
    const outsideProfile = 'script, style, textarea, [contenteditable="true"], [role="log"], ' +
        '[data-testid="conversation-panel-wrapper"], [data-message-id], [data-testid*="chat-message" i], ' +
        '[data-testid*="order-details" i], [aria-hidden="true"]';
    const visible = (element) => {
        if (!element || !element.getClientRects().length ||
            element.closest(secret) || element.closest(outsideProfile)) return false;
        const style = getComputedStyle(element);
        if (style.visibility !== 'visible' || !element.checkVisibility({
            opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true
        })) return false;
        const form = element.closest('form');
        if (!form) return true;
        if (form.querySelector(loginControl)) return false;
        return !Array.from(form.querySelectorAll('button[type="submit"], input[type="submit"]'))
            .some((button) => /^(log in|sign in|continue with|登录|获取验证码)/i.test(
                (button.innerText || button.value || '').trim()
            ));
    };
    const normalize = (value) => value.trim().toLowerCase().replace(/[\s:：]+$/, '');
    const elementAt = (node) => node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement;
    if (mode === 'selection') {
        const selection = window.getSelection();
        if (!selection || selection.isCollapsed || selection.rangeCount !== 1) return '';
        const range = selection.getRangeAt(0);
        const start = elementAt(range.startContainer);
        const end = elementAt(range.endContainer);
        if (start !== end || !visible(start) || start.closest('input, button[type="submit"]') ||
            !range.getClientRects().length) return '';
        return selection.toString().slice(0, 181);
    }
    if (mode === 'click') {
        return new Promise((resolve) => {
            function stop(value) {
                clearTimeout(timeout);
                document.removeEventListener('click', read, true);
                document.removeEventListener('keydown', escape, true);
                resolve(value);
            }
            const escape = (event) => { if (event.key === 'Escape') stop(''); };
            const read = (event) => {
                if (!event.isTrusted) return;
                event.preventDefault();
                event.stopImmediatePropagation();
                const element = event.composedPath()[0];
                if (!(element instanceof Element) || !visible(element) ||
                    element.closest('button[type="submit"], select')) return stop('');
                if (element instanceof HTMLInputElement) {
                    const names = [
                        element.getAttribute('aria-label') || '',
                        ...Array.from(element.labels || [], (item) => item.innerText || ''),
                    ];
                    const known = names.some((name) => aliases[expected].includes(normalize(name)));
                    return stop(known && ['text', 'email', 'tel'].includes(element.type) ? element.value.slice(0, 181) : '');
                }
                const value = element.querySelector(secret) ? '' : element.innerText || '';
                return stop(value.slice(0, 181));
            };
            const timeout = setTimeout(() => stop(''), 20000);
            document.addEventListener('click', read, true);
            document.addEventListener('keydown', escape, true);
        });
    }
    const keyByLabel = new Map();
    for (const [key, labels] of Object.entries(aliases)) {
        for (const name of labels) keyByLabel.set(name, key);
    }
    const seen = new Map();
    const candidates = document.querySelectorAll(
        'label, dt, th, [role=rowheader], [role=term], [role=textbox][aria-label], input[aria-label]'
    );
    for (const label of Array.from(candidates).slice(0, 800)) {
        if (!visible(label)) continue;
        const key = keyByLabel.get(normalize(label.getAttribute('aria-label') || label.innerText || ''));
        if (!key) continue;
        const adjacent = label.control || (label.matches('input,[role=textbox]') ? label : label.nextElementSibling);
        if (!visible(adjacent) || adjacent.matches('button, select') || adjacent.querySelector(secret)) continue;
        if (adjacent.tagName === 'INPUT' &&
            !['text', 'email', 'tel'].includes(adjacent.type)) continue;
        const value = (adjacent.tagName === 'INPUT' ? adjacent.value : (adjacent.innerText || '')).trim();
        if (!value || value.length > 180 || value.includes('\n')) continue;
        if (!seen.has(key)) seen.set(key, new Set());
        seen.get(key).add(value);
    }
    return Object.fromEntries(
        Array.from(seen.entries())
            .filter(([, values]) => values.size === 1)
            .map(([key, values]) => [key, Array.from(values)[0]])
    );
}
"""


async def read_selection(page, site, key, *, click=False):
    source = site.source(page.url)
    if not source or key not in LABELS:
        return None
    options = {
        "aliases": LABELS,
        "mode": "click" if click else "selection",
        "expected": key,
    }
    value = await page.evaluate(DOM_FIELDS, options)
    # A navigation during capture may have moved away from the approved profile.
    return observation(key, value, source) if site.source(page.url) == source else None


async def read_profile(page, site):
    source = site.source(page.url)
    if not source:
        return {}
    fields = await page.evaluate(
        DOM_FIELDS, {"aliases": LABELS, "mode": "labels", "expected": ""}
    )
    if not isinstance(fields, dict) or site.source(page.url) != source:
        return {}
    return {
        key: result
        for key, value in fields.items()
        if (result := observation(key, value, source)) is not None
    }
