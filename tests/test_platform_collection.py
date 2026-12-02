import unittest

from whoami.browser_policy import Scope
from whoami.model import (
    GITHUB,
    InvalidData,
    blank_data,
    now,
    object_record,
    review_platform,
    validate,
)
from whoami.operations import review_changes, stage_review
from whoami.page_capture import observation
from whoami.platforms import BUILT_IN_PLATFORMS, BY_KEY, SITES


class CatalogTests(unittest.TestCase):
    def test_each_entry_has_a_unique_local_identity_and_scoped_start(self):
        self.assertEqual(len(SITES), len(BY_KEY))
        self.assertEqual(len(SITES), len(BUILT_IN_PLATFORMS))
        for site in SITES:
            with self.subTest(site=site.key):
                scope = Scope(site, "fixture-user", True)
                self.assertTrue(scope.request(scope.entry, "GET", True))
                self.assertFalse(
                    scope.request("https://other.example.invalid/account", "GET", True)
                )
                self.assertFalse(scope.request(scope.entry, "DELETE", False))

    def test_login_routes_do_not_authorize_profile_writes_or_cross_site_capture(self):
        site = BY_KEY["pinduoduo"]
        scope = Scope(site, "fixture-user", True)
        self.assertTrue(
            scope.request("https://mobile.yangkeduo.com/login.html", "GET", True)
        )
        self.assertFalse(
            scope.request("https://mobile.yangkeduo.com/personal.html", "POST", False)
        )
        self.assertFalse(
            scope.request(
                "https://mobile.yangkeduo.com/personal.html?action=delete", "GET", True
            )
        )
        self.assertFalse(
            scope.redirect(scope.entry, "https://x.com/", 302, "GET", True)
        )
        self.assertFalse(
            scope.redirect(
                scope.entry,
                "http://mobile.yangkeduo.com/personal.html",
                302,
                "GET",
                True,
            )
        )
        self.assertEqual(site.source("https://mobile.yangkeduo.com/login.html"), "")
        self.assertEqual(
            site.source(
                "https://mobile.yangkeduo.com/personal.html?temporary=fixture#tab"
            ),
            "https://mobile.yangkeduo.com/personal.html",
        )
        self.assertEqual(
            site.source(
                "https://mobile.yangkeduo.com@other.example.invalid/personal.html"
            ),
            "",
        )
        self.assertEqual(
            site.source("https://mobile.yangkeduo.com:443/personal.html"),
            "https://mobile.yangkeduo.com/personal.html",
        )

    def test_shared_login_and_realtime_transport_are_limited_to_selected_sites(self):
        google = Scope(BY_KEY["gmail"], "fixture", True)
        self.assertTrue(
            google.request(
                "https://accounts.google.com/v3/signin/identifier", "POST", True
            )
        )
        self.assertFalse(
            google.request("https://myaccount.google.com/security", "POST", False)
        )
        self.assertFalse(
            google.request("https://passport.baidu.com/center", "GET", True)
        )
        spotify = Scope(BY_KEY["spotify"], "fixture", True)
        self.assertTrue(
            spotify.request("https://www.spotify.com/us/account/profile/", "GET", True)
        )
        self.assertFalse(
            spotify.request(
                "https://www.spotify.com/unknown/account/profile/", "GET", True
            )
        )
        telegram = Scope(BY_KEY["telegram"], "fixture", True)
        self.assertTrue(telegram.websocket("wss://pluto.web.telegram.org/apiws"))
        self.assertFalse(telegram.websocket("wss://pluto.web.telegram.org/another"))
        self.assertFalse(google.websocket("wss://pluto.web.telegram.org/apiws"))


class ObservationTests(unittest.TestCase):
    def test_existing_github_observation_is_compatible(self):
        obj = object_record("account", {"nickname": "虚构旧账号"}, GITHUB)
        data = blank_data()
        key = "a" * 32
        data["objects"][key] = obj
        data = stage_review(
            data,
            target="fixture",
            observed=now(),
            account_id=key,
            fields={
                "username": {"value": "fixture", "partial": False, "reason": ""},
            },
        )
        job = next(iter(data["reviews"]))
        del data["reviews"][job]["platform"]
        validate(data)
        self.assertEqual(review_platform(data["reviews"][job]), GITHUB)
        result = review_changes(data, job, {"username": "accept"})
        self.assertEqual(result["objects"][key]["fields"]["username"], "fixture")

    def test_page_observations_preserve_platform_source_and_unknown_contact_purpose(
        self,
    ):
        site = BY_KEY["jd"]
        loc = "https://my.jd.com/personal/userinfo.action"
        fields = {
            "nickname": observation("nickname", "虚构买家", loc),
            "phone": observation("phone", "1••••0019", loc),
            "email": observation("email", "a***@example.invalid", loc),
            "identifier": {"value": "", "partial": False, "reason": "未取得"},
        }
        data = stage_review(
            blank_data(),
            platform=site.id,
            target="工作账号",
            observed=now(),
            location=loc,
            fields=fields,
        )
        job = next(iter(data["reviews"]))
        result = review_changes(data, job, {key: "accept" for key in fields})
        validate(result)
        [account] = [
            value for value in result["objects"].values() if value["kind"] == "account"
        ]
        self.assertEqual(account["platform"], site.id)
        self.assertEqual(account["fields"], {"nickname": "虚构买家"})
        self.assertEqual(account["field_evidence"]["nickname"]["location"], loc)
        self.assertEqual(
            {edge["type"] for edge in result["relations"].values()}, {"unknown"}
        )
        self.assertTrue(
            all(edge["evidence"]["partial"] for edge in result["relations"].values())
        )
        self.assertEqual(len(result["reviews"]), 0)

    def test_stage_rejects_another_platform_or_auth_only_source(self):
        site = BY_KEY["instagram"]
        with self.assertRaises(InvalidData):
            stage_review(
                blank_data(),
                platform=site.id,
                target="工作",
                observed=now(),
                location="https://www.instagram.com/accounts/login/",
                fields={},
            )
        with self.assertRaises(InvalidData):
            stage_review(
                blank_data(),
                platform=site.id,
                target="工作",
                observed=now(),
                location="https://www.facebook.com/me/",
                fields={},
            )
        self.assertIsNone(observation("phone", "123456 验证码", "fixture"))
        self.assertIsNone(observation("email", "add an email", "fixture"))
