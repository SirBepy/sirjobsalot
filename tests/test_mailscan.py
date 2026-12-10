"""The scam checks on employer mails and their links. Every mail here is made up."""

from __future__ import annotations

import io
import json
import time
import urllib.error
from datetime import date

import pytest

from job_hunt import mailscan as ms

TODAY = date(2026, 12, 4)


def mail(**over):
    base = {"company": "Acme", "company_domains": ["acme.com"], "from": "Ana from Acme <ana@acme.com>",
            "subject": "Your application", "text": "Thanks for applying. We will be in touch.", "attachments": [], "auth": None}
    return {**base, **over}


def scanned(**over):
    return ms.scan(mail(**over), TODAY)


def codes(result, level=None):
    return {r["code"] for r in result["reasons"] if level is None or r["level"] == level}


def test_a_plain_mail_from_the_company_domain_looks_fine():
    out = scanned(text="Pick a time here: https://acme.com/book/123", action={"summary": "Book a call", "link": "https://acme.com/book/123"})
    assert out["verdict"] == "fine" and out["action"]["verdict"] == "fine"
    assert "sender-company" in codes(out, "info") and "auth-unknown" in codes(out, "info")


def test_a_hiring_system_rejection_that_mentions_wallets_and_a_code_is_not_flagged():
    out = scanned(**{"from": "Globex <no-reply@us.greenhouse-mail.io>", "company": "Globex", "company_domains": ["globex-group.example"],
                     "text": "Your wallet experience is great, but we will not move forward. Here's your security code: 12345. "
                             "We will send you a verification code if you apply again."})
    assert out["verdict"] == "fine", out["reasons"]


def test_an_address_written_as_a_product_name_is_not_a_link_text_mismatch():
    out = scanned(text="We use Node.js (https://acme.com/stack) and ASP.NET (https://acme.com/net).")
    assert "text-mismatch" not in codes(out)


@pytest.mark.parametrize("sender, code", [
    ("jobs@acrne.com", "lookalike"),          # rn for m
    ("jobs@acme.com.hiring-desk.net", "lookalike"),
    ("jobs@xn--cme-5cd.com", "punycode"),
    ("jobs@аcme.com", "punycode"),             # Cyrillic a
    ("security@linkedln.com", "lookalike"),
    ("jobs@paypa1.com", "lookalike"),
])
def test_lookalike_and_punycode_sender_domains_are_likely_scam(sender, code):
    out = scanned(**{"from": f"Acme <{sender}>"})
    assert out["verdict"] == "scam" and code in codes(out, "high"), out["reasons"]


def test_the_company_name_with_another_ending_or_added_words_only_asks_for_care():
    for sender in ("jobs@acme.io", "jobs@acme-careers.com"):
        assert scanned(**{"from": f"Acme <{sender}>"})["verdict"] == "careful", sender


def test_an_unrelated_sender_asks_for_care():
    out = scanned(**{"from": "Hiring <team@brightpath.net>"})
    assert out["verdict"] == "careful" and "sender-unrelated" in codes(out, "warn")


def test_without_a_known_company_domain_the_name_has_to_match():
    assert scanned(company_domains=[], **{"from": "x <ana@acme.hr>"})["verdict"] == "fine"
    assert scanned(company_domains=[], **{"from": "x <ana@zebra.hr>"})["verdict"] == "careful"


@pytest.mark.parametrize("company", ["Tofu (Bright AI)", "Bright AI", "Bright AI (Tofu Ltd)"])
def test_a_domain_that_spells_the_name_with_its_ending_counts_as_the_name_but_earns_no_trust(company):
    link = "https://bright.ai/next"
    out = scanned(company=company, company_domains=[], text=f"Next step: {link}", action={"summary": "Go on", "link": link},
                  **{"from": "x <no-reply@bright.ai>"})
    assert "sender-company" in codes(out, "info") and "sender-unrelated" not in codes(out)
    assert "unrelated-action" in codes(out, "warn")
    other = scanned(company=company, company_domains=[], **{"from": "x <no-reply@bright.net>"})
    assert "sender-unrelated" in codes(other, "warn")


@pytest.mark.parametrize("company, domain", [
    ("Intercom", "inter.com"), ("Acme (Berlin)", "berl.in"), ("Acme Co", "acme.co"), ("Acme (Remote EU)", "remote.eu"),
    ("Initrode", "initro.de"), ("Acme (Fintech)", "fin.tech"), ("Brightai", "bright.ai"), ("Acme (Bright)", "bright.ai"),
])
def test_a_name_that_only_runs_into_a_domain_by_its_letters_does_not_count(company, domain):
    out = scanned(company=company, company_domains=[], **{"from": f"x <no-reply@{domain}>"})
    assert "sender-unrelated" in codes(out, "warn")


def test_free_mail_claiming_the_company_is_likely_scam_and_a_plain_free_mail_is_careful():
    assert scanned(**{"from": "Acme Hiring <acme.hr.team@gmail.com>"})["verdict"] == "scam"
    assert scanned(**{"from": "Ana <ana.k@gmail.com>"})["verdict"] == "careful"


@pytest.mark.parametrize("sender", ['"ana@acme.com" <ana@mailer-77.net>', "LinkedIn Security <alerts@mailer-77.net>"])
def test_a_display_name_that_borrows_another_address_or_brand_is_spoofing(sender):
    out = scanned(**{"from": sender})
    assert out["verdict"] == "scam" and "display-name" in codes(out, "high")


def test_replies_going_to_another_domain_are_flagged():
    assert "reply-to" in codes(scanned(reply_to="hr@elsewhere.org"), "warn")
    assert "reply-to" not in codes(scanned(reply_to="Ana <ana@acme.com>"))


def test_authentication_results_count_when_the_tools_give_them():
    assert scanned(auth={"dmarc": "fail"})["verdict"] == "scam"
    assert scanned(auth={"spf": "softfail"})["verdict"] == "careful"
    assert "auth-pass" in codes(scanned(auth={"spf": "pass", "dkim": "pass", "dmarc": "pass"}))


@pytest.mark.parametrize("url, code, verdict", [
    ("http://192.168.4.7/login", "ip", "scam"),
    ("https://3232235521/x", "ip", "scam"),
    ("https://acme.com@evil.net/x", "user-part", "scam"),
    ("https://xn--acm-dma.com/x", "punycode", "scam"),
    ("https://linkedin.com.jobs-verify.net/x", "lookalike", "scam"),
    ("https://files.example.net/Interview.exe", "download", "scam"),
    ("javascript:alert(1)", "scheme", "scam"),
    ("https://bit.ly/3abc", "shortener", "careful"),
    ("https://acme.com/brief.zip", "download", "careful"),
    ("http://acme.com/apply", "plain-http", "careful"),
    ("https://acme.com:8443/apply", "port", "careful"),
    ("https://t.me/acme_hr", "messenger", "careful"),
    ("https://drive.google.com/file/d/1", "file-share", "careful"),
    ("https://acme.com/apply", None, "fine"),
    ("https://acme.com/domains/example.com", None, "fine"),
])
def test_one_link(url, code, verdict):
    out = ms.check_link(url, {"acme.com"}, {"acme.com"})
    assert out["verdict"] == verdict, out["reasons"]
    if code:
        assert code in {r["code"] for r in out["reasons"]}


def test_link_text_showing_one_site_and_going_to_another_is_likely_scam():
    out = scanned(text="Log in at www.acme.com <https://acme-portal.example.net/session>")
    assert out["verdict"] == "scam" and "text-mismatch" in codes(out, "high")
    assert [link["url"] for link in out["links"]] == ["https://acme-portal.example.net/session"]


def test_links_named_by_the_mail_tool_keep_their_text():
    out = scanned(links=[{"url": "https://other.example.org/x", "text": "acme.com/careers"}])
    assert "text-mismatch" in codes(out, "high")


def test_the_link_to_press_is_held_higher_than_a_footer_link():
    footer = scanned(text="Hello. Unsubscribe: https://mailer.example.org/u")
    assert footer["verdict"] == "fine"
    pressed = scanned(text="Verify: https://mailer.example.org/u", action={"summary": "Verify", "link": "https://mailer.example.org/u"})
    assert pressed["verdict"] == "careful" and "unrelated-action" in codes(pressed, "warn")


def test_a_link_to_press_that_the_mail_does_not_contain_is_flagged():
    out = scanned(action={"summary": "Open", "link": "https://acme.com/secret"})
    assert "action-link-absent" in codes(out, "warn")


@pytest.mark.parametrize("text, code, verdict", [
    ("Please pay the $50 processing fee to continue.", "money", "scam"),
    ("To start, please send 100 USDT to our account.", "crypto", "scam"),
    ("Share your recovery phrase with the team.", "crypto", "scam"),
    ("Reply with the verification code you received.", "password", "scam"),
    ("Please send us a scan of your passport.", "id-documents", "careful"),
    ("Add our manager on Telegram to start the interview.", "messenger", "careful"),
    ("Please don't hesitate to message me on WhatsApp.", "messenger", "careful"),
    ("Clone the repository and start the app before the call.", "run-code", "careful"),
    ("Respond immediately or the offer is gone.", "urgency", "careful"),
    ("Guaranteed income from day one.", "too-good", "careful"),
])
def test_what_the_mail_asks_for(text, code, verdict):
    out = scanned(text=text)
    assert out["verdict"] == verdict and code in codes(out), out["reasons"]


def test_a_warning_against_scams_is_not_read_as_a_request():
    out = scanned(text="We will never charge a registration fee. Do not share your password with anyone.")
    assert out["verdict"] == "fine", out["reasons"]


def test_an_unconfirmed_sender_asking_for_documents_is_likely_scam():
    out = scanned(text="Please send us a scan of your passport.", **{"from": "Acme <hr@mailer-77.net>"})
    assert out["verdict"] == "scam" and "combined" in codes(out, "high")


@pytest.mark.parametrize("name, verdict", [("offer.exe", "scam"), ("form.html", "scam"), ("task.zip", "careful"),
                                           ("contract.pdf", "careful"), ("invite.ics", "fine")])
def test_attachments(name, verdict):
    assert scanned(attachments=[{"name": name}])["verdict"] == verdict


def test_three_warnings_alone_stay_careful_and_reasons_are_ordered_worst_first():
    out = scanned(text="Respond immediately: https://bit.ly/1 and http://acme.com/x", attachments=[{"name": "a.pdf"}])
    levels = [r["level"] for r in out["reasons"]]
    assert out["verdict"] == "careful" and levels == sorted(levels, key=("high", "warn", "info").index)


def test_a_mail_without_a_link_address_says_links_behind_buttons_were_not_checked():
    note = scanned()["notes"][0]
    assert "behind a button" in note and "before Claude has verified it" in note
    assert scanned(text="https://acme.com/x")["notes"] == []


def test_domain_age_is_asked_for_bare_registrable_domains_only_and_judged_by_days():
    asked = []

    def age(domain):
        asked.append(domain)
        return {"brandnew.net": date(2026, 11, 20), "acme.com": date(2001, 1, 1), "halfyear.org": date(2026, 9, 1)}.get(domain)

    out = ms.scan(mail(text="https://careers.acme.com/j?token=SECRET https://a.b.brandnew.net/p?mail=sam@x.test "
                            "https://halfyear.org/x https://nobody.dev/y https://www.linkedin.com/z http://10.0.0.1/"), TODAY, age)
    assert sorted(asked) == ["acme.com", "brandnew.net", "halfyear.org", "nobody.dev"]
    by_text = {r["text"].split(" ")[0]: r["level"] for r in out["reasons"]
               if r["code"] in ("new-domain", "new-link-domain", "domain-age")}
    assert by_text == {"brandnew.net": "high", "halfyear.org": "warn", "acme.com": "info"}
    assert "age-unknown" in codes(out, "info") and out["looked_up"] is True


def test_a_mail_full_of_links_makes_a_bounded_number_of_lookups():
    asked = []
    ms.scan(mail(text=" ".join(f"https://site{i}.example{i}.net/x" for i in range(40))), TODAY, lambda d: asked.append(d))
    assert len(asked) == ms.MAX_LOOKUPS


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def test_rdap_sends_the_bare_domain_with_a_generic_client_name():
    sent = []

    def opener(request, timeout):
        sent.append((request.full_url, request.get_header("User-agent")))
        return Answer(json.dumps({"events": [{"eventAction": "registration", "eventDate": "2020-02-03T04:05:06Z"}]}).encode())

    assert ms.rdap_registered("acme.com", opener) == date(2020, 2, 3)
    assert sent == [("https://rdap.org/domain/acme.com", "job-hunt-mail-check")]


def test_rdap_refuses_anything_that_is_not_a_bare_domain():
    for value in ("https://acme.com/x", "acme.com/x?token=1", "sam@acme.com", "acme"):
        with pytest.raises(ValueError):
            ms.rdap_registered(value, lambda *a, **k: pytest.fail("a request went out"))


def test_rdap_without_an_answer_is_unknown():
    def down(request, timeout):
        raise urllib.error.URLError("down")

    assert ms.rdap_registered("acme.com", down) is None
    assert ms.rdap_registered("acme.com", lambda request, timeout: Answer(b"not json")) is None


@pytest.mark.parametrize("url, goes_to", [("https://evil.example\\.acme.com/login", "evil.example"),
                                          ("https://evil.example\\.linkedin.com/login", "evil.example"),
                                          ("https://evil.example\\@acme.com/x", "evil.example")])
def test_a_backslash_cannot_pass_an_address_off_as_a_trusted_one(url, goes_to):
    out = ms.check_link(url, {"acme.com"}, {"acme.com"})
    assert out["verdict"] == "scam" and out["host"] == goes_to, out
    pressed = scanned(text=url, action={"summary": "Log in", "link": url})["action"]
    assert pressed["verdict"] == "scam" and "\\" not in pressed["url"]


def test_a_site_name_with_odd_characters_is_never_looked_up():
    asked = []
    out = ms.scan(mail(text="https://evil.com\\reset\\user.john.smith and https://evil.net,reset.jane.doe/x"), TODAY,
                  lambda d: asked.append(d))
    assert sorted(asked) == ["acme.com", "evil.com"] and out["verdict"] == "scam", asked


@pytest.mark.parametrize("link", ["https://bit.ly/abc", "https://forms.gle/abc", "https://sites.google.com/view/x",
                                  "https://drive.google.com/file/d/1", "https://github.com/someone/task", "t.me/acme_hr"])
def test_urgency_from_a_stranger_towards_a_page_anyone_can_make_is_likely_scam(link):
    out = scanned(text=f"Please respond within 24 hours: {link}", action={"summary": "Respond", "link": link},
                  **{"from": "Bob <bob123@gmail.com>"})
    assert out["verdict"] == "scam" and out["action"]["verdict"] != "fine", out["reasons"]
    assert out["action"]["url"].startswith("https://")


@pytest.mark.parametrize("text", [
    "Please send us your salary expectation in EUR, for example 4000 EUR gross.",
    "Please pay attention to the budget of 4000 EUR.",
    "We thank every candidate with a $25 gift card.",
    "We will send every candidate a $25 gift card.",
    "You will design how private key and seed phrase storage works.",
    "We will send a verification code to your email when you log in.",
    "Workable will send a one-time code to confirm it is you.",
])
def test_ordinary_hiring_text_is_not_read_as_a_theft(text):
    out = scanned(text=text, **{"from": "Acme <no-reply@candidates.workablemail.com>"})
    assert out["verdict"] == "fine", out["reasons"]


@pytest.mark.parametrize("text, code", [
    ("Don't worry, you must pay a registration fee of $200.", "money"),
    ("If you have not yet, please send 200 USD today.", "money"),
    ("Kindly send a $50 deposit.", "money"),
    ("Please buy three gift cards for the client.", "money"),
    ("Enter your seed phrase to receive the salary.", "crypto"),
    ("Not a problem, just reply with the verification code.", "password"),
])
def test_a_no_that_denies_something_else_hides_nothing(text, code):
    out = scanned(text=text)
    assert out["verdict"] == "scam" and code in codes(out, "high"), out["reasons"]


@pytest.mark.parametrize("text", ["We will never, under any circumstances, ask you to send your password.",
                                  "Nobody from our team will ever ask you to reply with a verification code.",
                                  "There is no application fee."])
def test_longer_warnings_against_scams_stay_quiet(text):
    assert scanned(text=text)["verdict"] == "fine"


def test_prose_brackets_and_click_tracking_are_not_a_forged_link():
    signature = scanned(text="Ana, jane@acme.com (https://www.linkedin.com/in/ana)\nacme.com (https://calendly.com/ana/30min)")
    assert "text-mismatch" not in codes(signature), signature["reasons"]
    tracked = scanned(text="www.acme.com <https://u1.ct.sendgrid.net/ls/click?x=1>")
    assert tracked["verdict"] == "careful" and "text-mismatch" in codes(tracked, "warn")
    assert "text-mismatch" in codes(scanned(text="www.acme.com (https://elsewhere.test/x)"), "high")


def test_a_hiring_system_mail_with_replies_to_the_employer_and_a_test_to_take_is_not_a_scam():
    link = "https://app.testgorilla.com/s/1"
    out = scanned(company_domains=[], reply_to="talent@acme.com", text=f"Please complete the test within 72 hours: {link}",
                  action={"summary": "Take the test", "link": link}, **{"from": "Acme <noreply@candidates.workablemail.com>"})
    assert out["verdict"] == "careful" and "reply-to" not in codes(out), out["reasons"]


def test_a_young_footer_link_casts_no_doubt_on_the_sender():
    out = ms.scan(mail(text="Clone the repository. Footer https://halfyear.org/x"), TODAY,
                  lambda d: date(2026, 9, 1) if d == "halfyear.org" else date(2001, 1, 1))
    assert out["verdict"] == "careful" and "new-link-domain" in codes(out, "warn"), out["reasons"]


@pytest.mark.parametrize("sender", ["service@paypal.com <x@mailer-77.net>", "LinkedIn, Inc <x@mailer-77.net>"])
def test_a_sender_name_the_parser_chokes_on_is_still_judged(sender):
    out = scanned(**{"from": sender})
    assert out["verdict"] == "scam" and "display-name" in codes(out, "high"), out["reasons"]


def test_a_messenger_address_without_https_is_seen():
    assert "messenger" in codes(scanned(text="Our manager: t.me/hr_anna"), "warn")


@pytest.mark.parametrize("url, verdict", [("https://www.total.com/careers", "fine"), ("https://breeze.io/x", "fine"),
                                          ("https://lever-tools.com/x", "careful"), ("https://toptai.com/x", "scam")])
def test_words_near_a_platform_name(url, verdict):
    assert ms.check_link(url, set(), set())["verdict"] == verdict


def test_a_www_link_to_press_becomes_a_web_address():
    out = scanned(text="Book here: www.acme.com/book", action={"summary": "Book", "link": "www.acme.com/book"})
    assert out["verdict"] == "fine" and out["action"]["url"] == "https://www.acme.com/book", out["reasons"]


@pytest.mark.parametrize("text", ["a" * 40000, "-" * 40000, "a." * 20000, "www." * 10000, "=a.aa/" * 6000, "@" * 40000,
                                  "\n" * 40000, ". " * 20000, ", just" * 6000])
def test_hostile_text_does_not_stall_the_scan(text):
    started = time.perf_counter()
    scanned(text=text, **{"from": text + " <x@acme.com>"})
    assert time.perf_counter() - started < 5


@pytest.mark.parametrize("sender, link, text", [
    ("hr@stripe-careers.com", "https://stripe-careers.com/f", "Please send us a scan of your passport within 24 hours: "),
    ("hr@stripe.work", "https://stripe.work/login", "Please send a scan of your passport and confirm immediately: "),
    ("hr@stripe-careers.com", "https://stripe-careers.com/t", "Add us on Telegram, clone the repository and run it: "),
    ("hr@stripe.top", "https://stripe.top/x", "Please send us a copy of your ID card: "),
])
def test_a_lookalike_sender_asking_for_something_risky_is_likely_scam(sender, link, text):
    out = scanned(company="Stripe", company_domains=["stripe.com"] if "top" not in sender else [], text=text + link,
                  action={"summary": "Reply", "link": link}, **{"from": f"Stripe HR <{sender}>"})
    assert out["verdict"] == "scam" and "combined" in codes(out, "high"), out["reasons"]


@pytest.mark.parametrize("sender, sender_verdict", [("hr@stripe.com", "careful"), ("hr@stripe.top", "careful")])
def test_a_matching_name_alone_never_makes_the_button_green(sender, sender_verdict):
    link = f"https://{sender.split('@')[1]}/offer"
    out = scanned(company="Stripe", company_domains=[], text=f"Start here: {link}", action={"summary": "Start", "link": link},
                  **{"from": f"Stripe HR <{sender}>"})
    assert out["verdict"] == sender_verdict and out["action"]["verdict"] == "careful", out["reasons"]
    assert "not confirmed as the company's" in " ".join(r["text"] for r in out["action"]["reasons"])


@pytest.mark.parametrize("text, code", [
    ("We don't require experience, just pay the $200 training fee.", "money"),
    ("No experience required, just pay the registration fee of $200.", "money"),
    ("Pay a $200 deposit today to secure your position.", "money"),
    ("New hires will reply with the verification code they receive.", "password"),
    ("Successful applicants will send 100 USDT to activate the account.", "crypto"),
    ("Please buy bitcoin for the onboarding.", "crypto"),
    ("Transfer the crypto to our wallet.", "crypto"),
])
def test_a_request_dressed_as_a_denial_or_as_news_is_still_a_request(text, code):
    out = scanned(text=text)
    assert out["verdict"] == "scam" and code in codes(out, "high"), out["reasons"]


@pytest.mark.parametrize("text", [
    "Benefits: remote work and we cover your certification fee.",
    "Our process is free of any application fee.",
    "Our mission is to help people buy and sell crypto.",
    "You can buy, send and receive bitcoin in our app.",
    "The role is remote, pay $60,000 to start.",
])
def test_benefits_disclaimers_and_what_an_exchange_does_are_no_theft(text):
    out = scanned(text=text)
    assert out["verdict"] == "fine", out["reasons"]


@pytest.mark.parametrize("url", [
    "https://www.greenhouse.com/privacy", "https://www.google.co.uk/maps/place/x", "https://www.google.de/maps",
    "https://github.blog/post", "https://www.google-analytics.com/x", "https://github.com/vercel/next.js",
    "https://github.com/chartjs/Chart.js",
])
def test_the_brands_other_sites_and_projects_named_js_are_fine(url):
    assert ms.check_link(url, set(), set())["verdict"] == "fine"


def test_a_script_elsewhere_asks_for_care_and_a_program_stays_a_scam():
    assert ms.check_link("https://files.test/install.js", set(), set())["verdict"] == "careful"
    assert ms.check_link("https://github.com/a/b/tool.exe", set(), set())["verdict"] == "scam"


@pytest.mark.parametrize("sender, link, text", [
    ("noreply@testgorilla.com", "https://app.testgorilla.com/s/1", "Please complete the assessment within 72 hours: "),
    ("notifications@calendly.com", "https://calendly.com/ana/30", "Please confirm within 48 hours: "),
    ("noreply@hackerrankforwork.com", "https://www.hackerrank.com/t/1", "Clone the repository and run it locally: "),
])
def test_test_and_scheduling_platforms_are_not_strangers(sender, link, text):
    out = scanned(text=text + link, action={"summary": "Do it", "link": link}, **{"from": sender})
    assert out["verdict"] == "careful" and "combined" not in codes(out), out["reasons"]


def test_a_shared_host_trusts_only_its_own_tenant_and_asks_nobody_about_it():
    asked = []
    out = ms.scan(mail(company_domains=["tiny.vercel.app"], text="https://evil-login.vercel.app/x",
                       action={"summary": "Log in", "link": "https://evil-login.vercel.app/x"},
                       **{"from": "x@tiny.vercel.app"}), TODAY, lambda d: asked.append(d))
    assert out["action"]["verdict"] == "careful" and asked == [], (out["reasons"], asked)


@pytest.mark.parametrize("over", [
    {"company_domains": ["stripe-labs.com"], "from": "a@stripelabs.com"},
    {"company_domains": ["stripe.com"], "from": "a@stripe.com", "text": "www.stripe.dev <https://stripe.com/>"},
    {"company_domains": ["stripe.com"], "from": "a@stripe.com", "text": "We build with Socket.io <https://github.com/socketio>"},
])
def test_a_companys_second_name_asks_for_care_only(over):
    out = scanned(company="Stripe", **over)
    assert out["verdict"] == "careful", out["reasons"]


def test_a_missing_space_after_an_address_is_not_a_lookalike():
    asked = []
    out = ms.scan(mail(text="See https://acme.com.Thanks"), TODAY, lambda d: asked.append(d))
    assert out["verdict"] == "fine" and asked == ["acme.com"], (out["reasons"], asked)
    assert scanned(text="See https://acme.com.hiring-desk.net")["verdict"] == "scam"


@pytest.mark.parametrize("text, code", [
    ("We cover the laptop and you must pay a $200 fee.", "money"),
    ("With zero delay please pay a $200 deposit.", "money"),
    ("We will cover your salary once you pay the training fee.", "money"),
    ("Once you see it reply with the verification code.", "password"),
    ("Hi John, send bitcoin to the wallet address below.", "crypto"),
    ("To continue you should send bitcoin to wallet bc1qxyz.", "crypto"),
])
def test_an_order_next_to_a_promise_is_still_an_order(text, code):
    out = scanned(text=text)
    assert out["verdict"] == "scam" and code in codes(out, "high"), out["reasons"]


@pytest.mark.parametrize("text", [
    "Details: 6 months, remote. Pay $60/h, no agency fee.",
    "Great news, pay 4000 EUR per month plus timesheets to confirm.",
    "We never ask for money, including but not limited to a processing fee.",
    "What you will build:\nDeposit and crypto withdrawal flows",
    "About the role.\nTransfer and bitcoin payment features in React.",
])
def test_rates_feature_lists_and_long_warnings_are_no_theft(text):
    assert scanned(text=text)["verdict"] == "fine", scanned(text=text)["reasons"]


@pytest.mark.parametrize("url", ["https://linkedin.com.ac-me.com/login", "https://paypal.com.ac-me.com/login"])
def test_a_hyphen_variant_cannot_excuse_a_borrowed_domain(url):
    assert scanned(text=url, action={"summary": "Log in", "link": url})["verdict"] == "scam"


@pytest.mark.parametrize("url", ["https://www.google.com/url?q=https://evil.test/login", "https://calendly.com/evil/interview",
                                 "https://app.testgorilla.com/s/abc"])
def test_a_forged_link_text_towards_a_page_anyone_can_make_is_likely_scam(url):
    out = scanned(text=f"paypal.com <{url}>", action={"summary": "Log in", "link": url}, company_domains=[],
                  **{"from": "HR <hr.team@gmail.com>"})
    assert out["verdict"] == "scam" and out["action"]["verdict"] == "scam", out["reasons"]


def test_a_strangers_scheduling_page_is_not_a_green_button():
    url = "https://calendly.com/somebody/call"
    out = scanned(text=url, action={"summary": "Book", "link": url})
    assert out["action"]["verdict"] == "careful", out["reasons"]


@pytest.mark.parametrize("sender", ["jo@acme.tech", "jo@acme.so", "jo@acme.digital"])
def test_a_take_home_from_a_newer_company_ending_is_not_a_scam(sender):
    out = scanned(company_domains=[], text="Please clone the repository and send your solution by Friday.",
                  **{"from": sender})
    assert out["verdict"] == "careful", out["reasons"]


def test_a_script_offered_as_a_release_download_is_pointed_out():
    out = ms.check_link("https://github.com/x/y/releases/download/v1/Interview.js", set(), set())
    assert out["verdict"] == "careful" and "download" in [r["code"] for r in out["reasons"]]


def test_a_second_at_sign_does_not_hide_a_borrowed_name():
    out = scanned(company="PayPal", **{"from": "PayPal <service@paypal.com@evil.test>"})
    assert out["verdict"] == "scam" and "display-name" in codes(out, "high"), out["reasons"]


def test_junk_from_and_underscore_sites_never_break_a_scan():
    asked = []
    ms.scan(mail(text="see https://my_site.com/x", **{"from": "https://x/" * 4000}), TODAY, lambda d: asked.append(d))
    assert asked == [], asked


@pytest.mark.parametrize("host, reg", [("mail.jobs.acme.co.uk", "acme.co.uk"), ("acme.com", "acme.com"),
                                       ("a.b.acme.com.au", "acme.com.au"), ("us.greenhouse-mail.io", "greenhouse-mail.io")])
def test_registrable_domain(host, reg):
    assert ms.registrable(host) == reg
