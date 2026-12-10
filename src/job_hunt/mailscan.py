"""Safety checks on one employer mail and every link in it (the owner's private mail notes "Safety checks").

A mail is untrusted data and these rules only read it. No link is ever opened or fetched, and the one thing that leaves
the machine is a bare registrable domain, sent to RDAP for the day it was registered (`rdap_registered`).

A reason has a level: "high" makes a mail "scam" (shown as likely scam) on its own, "warn" makes it "careful", "info"
only informs. An unconfirmed sender who also asks for something risky adds a "high" of its own (`_combine`).
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import re
import urllib.error
import urllib.request
from datetime import date
from email.utils import parseaddr
from urllib.parse import urlsplit

VERDICTS = ("fine", "careful", "scam")
YOUNG_DAYS, NEWISH_DAYS = 30, 180
MAX_LOOKUPS = 10  # per mail: a mail stuffed with links must not turn into a flood of lookups

FREE_MAIL = frozenset("""gmail.com googlemail.com outlook.com hotmail.com live.com msn.com yahoo.com ymail.com icloud.com
me.com aol.com proton.me protonmail.com pm.me gmx.com gmx.net gmx.de mail.com mail.ru yandex.com yandex.ru zoho.com
zohomail.com tutanota.com tuta.io fastmail.com hey.com inbox.com net.hr""".split())

# Hiring systems and job platforms: their mail carries many employers' names, so the sender is not the company. That
# proves who delivered a mail, not that its contents are honest: the text and link rules still apply.
SYSTEMS = {
    "linkedin.com": "LinkedIn", "lnkd.in": "LinkedIn", "licdn.com": "LinkedIn",
    "greenhouse.io": "Greenhouse", "greenhouse-mail.io": "Greenhouse",
    "workable.com": "Workable", "workablemail.com": "Workable",
    "recruitee.com": "Recruitee", "recruitee-email.com": "Recruitee",
    "manatal.com": "Manatal", "careers-page.com": "Manatal", "lever.co": "Lever", "ashbyhq.com": "Ashby",
    "smartrecruiters.com": "SmartRecruiters", "teamtailor.com": "Teamtailor", "teamtailor-mail.com": "Teamtailor",
    "bamboohr.com": "BambooHR", "personio.de": "Personio", "personio.com": "Personio", "myworkday.com": "Workday",
    "workday.com": "Workday", "myworkdayjobs.com": "Workday", "breezy.hr": "Breezy", "breezy-mail.com": "Breezy",
    "applytojob.com": "JazzHR", "icims.com": "iCIMS", "jobvite.com": "Jobvite",
    "jobgether.com": "Jobgether", "toptal.com": "Toptal", "proxify.io": "Proxify", "wellfound.com": "Wellfound",
    "himalayas.app": "Himalayas", "justjoin.it": "justjoin.it", "weworkremotely.com": "We Work Remotely",
    "remotive.com": "Remotive", "remoteok.com": "Remote OK", "ycombinator.com": "Hacker News",
    "mycompas.net": "Compas",
    "testgorilla.com": "TestGorilla", "hackerrank.com": "HackerRank", "hackerrankforwork.com": "HackerRank",
    "codility.com": "Codility", "codesignal.com": "CodeSignal", "coderbyte.com": "Coderbyte", "testdome.com": "TestDome",
    "devskiller.com": "Devskiller", "hirevue.com": "HireVue", "calendly.com": "Calendly", "cal.com": "Cal.com",
    "savvycal.com": "SavvyCal",
}
# Test and scheduling platforms: their own mail is no stranger's, but anyone can set up a page there.
OPEN_PAGES = frozenset("""testgorilla.com hackerrank.com hackerrankforwork.com codility.com codesignal.com coderbyte.com
testdome.com devskiller.com hirevue.com calendly.com cal.com savvycal.com""".split())
# Names a scammer borrows, with the domains that really are theirs besides the ones above.
BRANDS = {
    "linkedin": {"linkedin.com"}, "greenhouse": {"greenhouse.io", "greenhouse-mail.io"}, "workable": {"workable.com"},
    "toptal": {"toptal.com"}, "proxify": {"proxify.io"}, "jobgether": {"jobgether.com"}, "wellfound": {"wellfound.com"},
    "upwork": {"upwork.com"}, "fiverr": {"fiverr.com"}, "google": {"google.com", "google.hr"},
    "microsoft": {"microsoft.com"}, "paypal": {"paypal.com"}, "github": {"github.com", "github.io"},
}
# More domains the brands (and Greenhouse) really own: country sites, asset and analytics hosts.
BRAND_EXTRA = frozenset("""googleusercontent.com googleapis.com googletagmanager.com google-analytics.com google.dev
google.hr google.de google.co.uk google.fr google.it google.es google.nl google.pl google.at google.ch google.be
google.se google.no google.dk google.fi google.ie google.pt google.cz google.si google.ro google.bg google.gr google.lt
google.lv google.ee google.ca google.com.au google.co.in google.com.br google.co.jp github.blog githubassets.com
githubusercontent.com microsoftonline.com greenhouse.com paypal.me paypalobjects.com linkedin.cn""".split())
# Links nearly every mail footer carries.
COMMON = frozenset("""twitter.com x.com facebook.com instagram.com youtube.com apple.com google.com glassdoor.com
github.com medium.com w3.org""".split())
TRACKERS = frozenset("""sendgrid.net mailgun.org mandrillapp.com list-manage.com hubspotlinks.com hs-sites.com
mailchimp.com sparkpostmail.com amazonses.com customeriomail.com mjt.lu sendibt3.com""".split())
SHORTENERS = frozenset("""bit.ly tinyurl.com t.co goo.gl ow.ly is.gd buff.ly rebrand.ly cutt.ly shorturl.at rb.gy tiny.cc
s.id t.ly bl.ink lnkd.in tinylink.in v.gd qr.ae""".split())
MESSENGERS = {"t.me": "Telegram", "telegram.me": "Telegram", "telegram.org": "Telegram", "wa.me": "WhatsApp",
              "api.whatsapp.com": "WhatsApp", "chat.whatsapp.com": "WhatsApp", "discord.gg": "Discord"}
FILE_HOSTS = ("drive.google.com", "dropbox.com", "wetransfer.com", "we.tl", "mega.nz", "mediafire.com", "1drv.ms",
              "sendspace.com", "gofile.io")
FORM_HOSTS = ("forms.gle", "docs.google.com", "forms.office.com", "jotform.com")
RUNNABLE = frozenset("exe msi scr bat cmd ps1 vbs js jse wsf jar apk dmg pkg iso img lnk hta docm xlsm pptm".split())
# Endings that make a bare word in a link's text read as an address. Without the list "Node.js" would be one.
ADDRESS_ENDINGS = frozenset("""com net org io ai co app dev hr de eu uk fr nl pl es it at ch se no dk fi ie pt cz si ro bg
gr lt lv ee us ca au in br me xyz info biz online site tech top link click ru cn""".split())
ARCHIVES = frozenset("zip rar 7z gz tgz tar".split())
# Anyone gets a site under these, so each name below them belongs to somebody else.
SHARED_HOSTS = frozenset("""vercel.app netlify.app pages.dev workers.dev web.app firebaseapp.com github.io herokuapp.com
onrender.com webflow.io wixsite.com blogspot.com wordpress.com notion.site carrd.co glitch.me azurewebsites.net
framer.website framer.app surge.sh fly.dev ngrok.io ngrok-free.app trycloudflare.com r2.dev""".split())
# Endings an employer's own domain plausibly has, when nothing but the name says it is theirs.
PLAIN_ENDINGS = frozenset("""com net org io ai co app dev hr de eu uk fr nl pl es it at ch se no dk fi ie pt cz si ro bg gr
lt lv ee us ca au br nz in il is lu rs ba sk hu me sh so gg tech digital agency studio software solutions cloud""".split())
# Where a ".js" at the end of a path is a project's name or a source page, not a download.
CODE_HOSTS = frozenset({"github.com", "gitlab.com", "bitbucket.org", "npmjs.com"})
# Second labels under a country ending ("co.uk"), so a registrable domain is not cut to the ending itself.
SECOND_LEVEL = frozenset("co com org net ac gov edu".split())

# Addresses people write without "https://" and mail programs still turn into links.
_BARE_HOSTS = r"(?:t\.me|telegram\.me|wa\.me|discord\.gg|bit\.ly|tinyurl\.com|cutt\.ly|rb\.gy|forms\.gle)/"
_SCHEMELESS = re.compile(r"www\.|" + _BARE_HOSTS, re.I)
_LINK = re.compile(r"(?:\bhttps?:[\\/]{2}|\bwww\.|(?<![\w@./-])" + _BARE_HOSTS + r")[^\s<>\"'\])}]+", re.I)
# "https://acme.com.Thanks": a missing space after the full stop. Only words that are no domain ending are cut off.
_GLUED = re.compile(r"^((?:https?://|www\.)[^/?#]+\.(?:com|org|net|io|ai|dev|app|co|hr|de|eu))\."
                    r"(?:Thanks|Thank|Regards|Please|Kindly|Cheers|Sincerely|Looking|Hope|Let|Our|If|We)$")
_SCHEME_LINK = re.compile(r"\b(?:javascript|data|file|vbscript):[^\s<>\"']{4,}", re.I)
# "www.acme.com <https://elsewhere.test>": how a plain-text part writes a link whose visible text is another address.
# It starts only at the start of a word and every repeat is bounded: a mail full of dots must not stall the scan.
_LABELLED = re.compile(r"(?<![\w@./-])((?:https?://)?(?:[a-z0-9-]{1,63}\.){1,10}[a-z]{2,63}(?:/[^\s<>()\[\]]{0,300})?)"
                       r"\s{0,20}([<(\[])\s{0,20}(https?://[^\s<>()\[\]]+)\s{0,20}[>)\]]", re.I)
# A host as sites are really named. Anything else is never looked up: it can carry path text.
_HOST_CHARS = re.compile(r"[\w.-]+")
_LOOKUP_HOST = re.compile(r"[a-z0-9_-]+(\.[a-z0-9_-]+)+")
# A "no" counts only when it belongs to the request: right before it, or through a verb of asking. "Don't worry, you
# must pay" denies nothing.
_NEGATED = re.compile(
    r"\b(?:no|not|never|without|don't|do not|won't|will not|nobody|cannot|can't)\b"
    r"(?:(?:\s+(?:a|an|any|the|ever|to|be|you|need|have|has|required))*\s*$"
    r"|(?:,[^,.!?;\n]{0,30},)?[^,.!?;:\n]{0,40}?\b(?:ask|asks|asked|require|requires|required|request|requests|charge|"
    r"charges|expect|expects)\b[^.!?;\n]{0,60}$)", re.I)
# "We will send a verification code", "Workable will send": the sender says what they do, they ask for nothing. Anyone
# else who "will send" ("new hires will reply with the code") is the reader.
_SENDERS = "|".join(sorted({re.escape(name.lower()) for name in SYSTEMS.values()}))
# "it" needs the future tense: "once you see it reply with the code" is an order.
_SENDER_ACTS = re.compile(r"\b(?:(?:we|they|(?:our|the)\s+(?:system|platform|portal|site|team)|" + _SENDERS + r")"
                          r"(?:'ll| will| may| might| shall| can)?|it(?:'ll| will| may| might| shall))"
                          r"(?:\s+(?:also|then|automatically|now))?\s+$", re.I)
# "We don't require experience, just pay": what follows the turn is no longer denied.
_TURNS = re.compile(r"(?:[,;:]|\s-)\s*(?:and\s+)?(?:just|but|simply|only|so|instead|however)\b(?!\s+not\s+limited)|"
                    r"\bbut\b(?!\s+not\s+limited)", re.I)
# Only the fee itself may follow: "we cover the laptop and you pay" covers nothing that is asked for.
_COVERED = re.compile(r"\b(?:we(?:'ll| will)?(?:\s+also)?\s+(?:cover|reimburse|waive|pay for)s?|free of|zero)\s+"
                      r"(?:(?:the|your|a|an|any|all|of|our|full|exam|cost|costs)\s+){0,4}$", re.I)
# An amount that is not a rate: "$60/h" and "4000 EUR per month" are what a job pays.
_SUM = (r"(?:[$€£]\s?\d{1,9}(?:[.,]\d{1,3})?|\d{1,9}(?:[.,]\d{1,3})?\s?(?:usd|eur|dollars|euros)\b)"
        r"(?![\d.,]*(?:\s?(?:usd|eur))?\s?(?:k\b|/|per\b|an? (?:hour|day|week|month|year)\b))")
_COINS = r"(usdt|usdc|btc|bitcoin|ethereum|crypto(currency)?)"
_TELLS_OF_ITSELF = frozenset({"money", "crypto", "password"})
# Ordinary words one letter from a platform's name.
_PLAIN_WORDS = frozenset({"total", "breeze", "himalaya", "goggles"})

# (code, level, what the panel says, patterns)
TEXT_RULES = [
    ("money", "high", "Asks for money or a fee", [
        r"\b(you (must|need to|have to|are required to|will need to)|please|kindly)\s+(pay|transfer|wire|deposit)\b"
        r"(?!\s+(close\s+)?attention)[^.\n]{0,60}(\bfee\b|\bdeposit\b|\bmoney\b|\bfunds\b|[$€£]\s?\d|\b\d+\s?(usd|eur)\b)",
        # "Send" is how anything is asked for ("send us your salary expectation in EUR"), so money must be what is sent.
        r"\b(you (must|need to|have to|are required to|will need to)|please|kindly)\s+send\s+((us|me|over)\s+)?"
        r"((a|an|the)\s+)?([$€£]\s?\d|\d+\s?(usd|eur|dollars|euros)\b|(money|funds|payment|deposit)\b)",
        # A bare order opening a sentence, when it names what the money buys.
        r"(?:\A|(?<=[.!?:,\n])|(?<=\bjust))[ \t]{0,5}(pay|send|transfer|wire|deposit)[ \t]+((us|me)[ \t]+)?((a|an|the)[ \t]+)?"
        + _SUM + r"[^.\n]{0,40}"
        r"\b(deposit|fee|to (secure|activate|unlock|confirm|reserve|register|receive))\b",
        r"\b(registration|processing|application|training|placement|onboarding|certification)\s+fee\b",
        r"\b(western union|moneygram)\b",
        r"\b(buy|purchase|send|pay)\b(?!\s+you\b)[^.\n]{0,40}\bgift ?cards?\b",
        r"\b(buy|purchase)\b[^.\n]{0,40}\b(equipment|laptop|software)\b[^\n]{0,80}\b(reimburs\w*|refund\w*|che(ck|que))\b",
    ]),
    ("crypto", "high", "Asks for crypto or wallet secrets", [
        # Exchanges describe themselves with these words ("help people buy crypto"), so the reader has to be the one
        # told: politely, with an amount, with a destination, or as an order opening the sentence.
        r"\b(you (must|need to|have to|are required to|will need to)|please|kindly)\s+(send|transfer|deposit|buy|pay)\b"
        r"(?!\s+you\b)[^.\n]{0,40}\b" + _COINS + r"\b",
        r"\b(send|transfer|deposit|buy|pay)\b(?!\s+you\b)[^.\n]{0,20}\b\d{1,9}([.,]\d{1,8})?\s?" + _COINS + r"\b",
        r"\b(send|transfer|deposit|pay)\b(?!\s+you\b)[^.\n]{0,40}\b" + _COINS + r"\b[^.\n]{0,40}"
        r"\bto (us|me|this|our|my|the following|the below|the wallet|the address|wallet)\b",
        # "Deposit and crypto withdrawal flows" is a feature list, not an order.
        r"(?:\A|(?<=[.!?\n]))[ \t]{0,5}(send|transfer|deposit)[ \t]+(?!(?:and|or|of)\b)[^.\n]{0,20}\b" + _COINS + r"\b",
        # Job texts talk about keys; only a request for the reader's own is the theft.
        r"\b(share|send|enter|provide|give|type|paste|import|submit|confirm|verify)\b(?!\s+you\b)[^.\n]{0,40}\byour\b"
        r"[^.\n]{0,20}\b((seed|recovery) phrase|private key)\b",
        r"\b(share|send|give)\s+(us|me)\b[^.\n]{0,30}\b((seed|recovery) phrase|private key)\b",
        r"\bconnect your (crypto )?wallet\b",
    ]),
    ("password", "high", "Asks for a password or a one-time code", [
        # "We will send you a verification code" is a sign-up step, not a request for one.
        r"\b(send|share|reply with|tell|forward|give)\b(?!\s+you\b)[^.\n]{0,40}\b(password|passcode|verification code|"
        r"security code|one[- ]time (code|password)|otp|2fa code|pin code)\b",
    ]),
    ("id-documents", "warn", "Asks for ID or bank documents", [
        r"\b(send|share|upload|attach|provide|submit|e-?mail|copy of|scan of|photo of|picture of)\b[^.\n]{0,60}"
        r"\b(passport|national id|id card|identity (card|document)|driver'?s licen[cs]e|social security|ssn|oib|"
        r"bank (account|details|statement)|iban|credit card)\b",
    ]),
    ("messenger", "warn", "Wants to move the talk to Telegram or WhatsApp", [
        r"\b(contact|message|add|reach|text|chat|continue|join|write|interview)\b[^.\n]{0,60}\b(telegram|whats ?app)\b",
        r"\b(telegram|whats ?app)\b[^.\n]{0,30}(\bid\b|\bnumber\b|\binterview\b|@\w{4,})",
    ]),
    ("run-code", "warn", "Asks you to download or run something: unknown code can steal files and keys", [
        r"\b(download|install)\b[^.\n]{0,60}\b(run|execute|install)\b",
        r"\bclone\b[^.\n]{0,60}\b(repo|repository|project)\b",
    ]),
    ("urgency", "warn", "Pushes you to act in a hurry", [
        r"\b(respond|reply|act|click|confirm|verify|register|pay|send|complete)\b[^.\n]{0,40}"
        r"\b(urgently|immediately|right away|within (the next )?\d+ ?(hours?|hrs|minutes))\b",
        r"\burgent(ly)? (action|response|reply)\b", r"\b(act now|last chance)\b",
        r"\baccount (will be )?(suspended|locked|closed|deleted)\b",
    ]),
    ("too-good", "warn", "Promises that sound too good", [
        r"\bguaranteed (income|salary|job|hire)\b", r"\bearn\b[^.\n]{0,20}[$€£]\s?\d+[^.\n]{0,12}\b(a|per) day\b",
    ]),
]
_TEXT_RULES = [(code, level, said, [re.compile(p, re.I) for p in patterns]) for code, level, said, patterns in TEXT_RULES]

SENDER_DOUBT = frozenset({"free-mail", "sender-unrelated", "reply-to", "new-domain", "auth"})
RISKY_ASKS = {"id-documents": "ID or bank documents", "messenger": "a move to Telegram or WhatsApp",
              "run-code": "you to run something", "urgency-link": "you to act fast"}


def reason(level: str, code: str, text: str) -> dict:
    return {"level": level, "code": code, "text": text}


def verdict_of(reasons: list[dict]) -> str:
    levels = {r["level"] for r in reasons}
    return "scam" if "high" in levels else "careful" if "warn" in levels else "fine"


def registrable(host: str) -> str:
    """The part of a host its owner registered: "mail.jobs.acme.co.uk" is "acme.co.uk"."""
    labels = [p for p in host.lower().rstrip(".").split(".") if p]
    if len(labels) > 2 and (len(labels[-1]) == 2 and labels[-2] in SECOND_LEVEL or ".".join(labels[-2:]) in SHARED_HOSTS):
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def full_url(url: str) -> str:
    """The address the way a browser takes it: a scheme-less one gets https, and in a web address a backslash is a slash."""
    text = url.strip()
    if _SCHEMELESS.match(text):
        text = "https://" + text
    if text.lower().startswith(("http:", "https:")):
        text = text.replace("\\", "/")
    return text


def split_url(url: str) -> tuple[str, str, int | None, bool]:
    """(scheme, host, port, has a user part). Raises ValueError for an address that cannot be read."""
    parts = urlsplit(full_url(url))
    return parts.scheme.lower(), (parts.hostname or "").rstrip("."), parts.port, "@" in parts.netloc


def web_link(url: str) -> bool:
    try:
        scheme, host, _, _ = split_url(url)
    except (ValueError, AttributeError):
        return False
    return scheme in ("http", "https") and bool(host)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:  # browsers also read a bare or hex number as an address
        return bool(re.fullmatch(r"(0x[0-9a-f]+|\d+)(\.(0x[0-9a-f]+|\d+))*", host))


def _unusual_letters(host: str) -> bool:
    return not host.isascii() or any(label.startswith("xn--") for label in host.split("."))


def _skeleton(label: str) -> str:
    return label.replace("-", "").replace("rn", "m").replace("vv", "w").translate(str.maketrans("0135", "oles"))


def _one_off(a: str, b: str) -> bool:
    """One letter added, dropped, changed or swapped with its neighbour."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    if len(a) == len(b):
        return a[i + 1:] == b[i + 1:] or (a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:])
    longer, shorter = (a, b) if len(a) > len(b) else (b, a)
    return longer[i + 1:] == shorter[i:]


def _really_known(reg: str) -> bool:
    return reg in SYSTEMS or reg in BRAND_EXTRA or reg in FREE_MAIL or reg in COMMON \
        or any(reg in domains for domains in BRANDS.values())


def lookalike(host: str, company_domains: set[str]) -> dict | None:
    """A host dressed up as the company or as a name the owner trusts."""
    reg = registrable(host)
    if reg in company_domains or _really_known(reg):
        return None
    label = reg.split(".")[0]
    targets = [(d, d.split(".")[0], "company") for d in sorted(company_domains)]
    targets += [(min(domains), name, "brand") for name, domains in sorted(BRANDS.items())]
    targets += [(d, d.split(".")[0], "system") for d in sorted(SYSTEMS)]
    # Judged against every name first: "linkedin.com.ac-me.com" must not pass as a mere variant of "acme.com".
    for domain, _, _ in targets:
        if host != domain and (host.startswith(domain + ".") or f".{domain}." in host):
            return reason("high", "lookalike", f"{host} carries {domain} inside another domain ({reg})")
    for domain, name, kind in targets:
        if kind == "company" and label != name and label.replace("-", "") == name.replace("-", ""):
            return reason("warn", "lookalike", f"{reg} differs from {domain} only by a hyphen")
        if label == name:
            if kind == "company":
                return reason("warn", "lookalike", f"{reg} has the company's name with a different ending than {domain}")
            if kind == "brand":
                return reason("high", "lookalike", f"{reg} uses the name {name} but is not {domain}")
            continue
        # A swapped-in look-alike letter is deliberate enough to judge the company's own short name too.
        if len(name) >= (4 if kind == "company" else 5) and _skeleton(label) == _skeleton(name):
            return reason("high", "lookalike", f"{reg} is dressed up to look like {domain}")
        if label in _PLAIN_WORDS:
            continue
        # Many lesser platforms' names sit close to ordinary words, so those only ask for care.
        if len(name) >= 6 and _one_off(label, name):
            return reason("warn" if kind == "system" else "high", "lookalike", f"{reg} is one letter away from {domain}")
        if len(name) >= 5 and name in label.split("-"):
            return reason("high" if kind == "brand" else "warn", "lookalike", f"{reg} adds words to {name}: it is not {domain}")
    return None


def company_token(company: str) -> str:
    """"Acme (Cloud AI)" is "acme", "Initech Pay Ltd" is "initechpay": what the company's own domain would be called."""
    name = re.sub(r"\(.*?\)", " ", company.lower())
    name = re.sub(r"\.(com|io|ai|app|dev|co|tech)\b", " ", name)
    words = [w for w in re.split(r"[^a-z0-9]+", name)
             if w and w not in ("ltd", "llc", "inc", "gmbh", "ag", "sa", "doo", "the", "limited", "group")]
    return "".join(words)


def spelled_by(domain: str, company: str) -> bool:
    """Whether the whole domain reads as one of the row's names with the ending as its own last word: "cloud.ai" for
    "Acme (Cloud AI)". Only endings companies put in their name; otherwise "Intercom" would spell inter.com."""
    label, _, ending = domain.partition(".")
    if ending not in ("ai", "io"):
        return False
    names = [re.sub(r"\(.*?\)", " ", company), *re.findall(r"\((.*?)\)", company)]
    for name in names:
        words = re.findall(r"[a-z0-9]+", name.lower())
        if len(words) > 1 and words[-1] == ending and "".join(words[:-1]) == label.replace("-", ""):
            return True
    return False


def extract_links(text: str, listed: list[dict] = ()) -> list[dict]:
    """[{"url", "label"}] in order of appearance, once per address. `listed` are links the mail tool named itself."""
    found: dict[str, str | None] = {}
    for link in listed:
        found.setdefault(link["url"].strip(), (link.get("text") or "").strip() or None)
    for label, bracket, url in _LABELLED.findall(text or ""):
        # Round brackets are ordinary prose ("acme.com (https://...)") unless the text is written out as an address.
        if bracket == "(" and not re.match(r"https?://|www\.", label, re.I):
            continue
        url = url.rstrip(".,;:!?")
        found[url] = found.get(url) or label
    labels = {label for label in found.values() if label}
    for match in [*_LINK.findall(text or ""), *_SCHEME_LINK.findall(text or "")]:
        url = _GLUED.sub(r"\1", match.rstrip(".,;:!?*_"))
        if url not in labels:  # the visible text of a labelled link is not a second link
            found.setdefault(url, None)
    return [{"url": url, "label": label} for url, label in found.items()]


def _label_host(label: str) -> str | None:
    """The host a link's visible text claims, when the text is itself an address."""
    text = label.strip()
    shape = re.fullmatch(r"(https?://|www\.)?(?:[a-z0-9-]+\.)+([a-z]{2,})(?:/\S*)?", text, re.I)
    # "ASP.NET" is a product name: a bare address is not written with a capital ending.
    if not shape or not (shape[1] or (shape[2] in ADDRESS_ENDINGS)):
        return None
    return split_url(text if "://" in text else "https://" + text)[1]


def _extension(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def check_link(url: str, trusted: set[str], company_domains: set[str], label: str | None = None) -> dict:
    """One address, judged without opening it."""
    reasons: list[dict] = []
    try:
        scheme, host, port, user = split_url(url)
        claimed = _label_host(label) if label else None
    except ValueError:
        return {"url": url, "host": "", "label": label, "verdict": "scam",
                "reasons": [reason("high", "unreadable", "The address is malformed")]}
    if scheme not in ("http", "https") or not host:
        said = f"Not a web address ({scheme or 'no scheme'}): do not open it"
        return {"url": url, "host": host, "label": label, "verdict": "scam", "reasons": [reason("high", "scheme", said)]}
    reg = registrable(host)
    if "\\" in url:
        reasons.append(reason("high", "backslash", f"The address holds a backslash, which disguises where it goes: {host}"))
    if user:
        reasons.append(reason("high", "user-part", f"The address hides its real site behind an @: it goes to {host}"))
    if _is_ip(host):
        reasons.append(reason("high", "ip", f"Points at a bare number address ({host}), not a named site"))
    elif not _HOST_CHARS.fullmatch(host):
        reasons.append(reason("high", "unreadable", f"The site name holds characters no real site has: {host}"))
    elif _unusual_letters(host):
        reasons.append(reason("high", "punycode", f"{host} uses look-alike letters (an internationalised domain)"))
    else:
        dressed = lookalike(host, company_domains)
        if dressed:
            reasons.append(dressed)
    if claimed and registrable(claimed) != reg:
        # Hiring systems and mailing tools rewrite every link to count the click.
        # Nor is it a forgery when it lands on the employer's own site or the front site of a big one.
        # A page anyone can make there, or a front site that forwards to another address, stays a forgery.
        harmless = reg in TRACKERS or reg in trusted or reg in company_domains \
            or (reg in SYSTEMS and reg not in OPEN_PAGES and reg not in SHORTENERS) \
            or (reg in COMMON and host in (reg, "www." + reg) and "http" not in urlsplit(full_url(url)).query.lower())
        level = "warn" if harmless else "high"
        reasons.append(reason(level, "text-mismatch", f"The link text says {claimed} but it goes to {host}"))
    if reg in SHORTENERS or host in SHORTENERS:
        reasons.append(reason("warn", "shortener", f"{host} is a link shortener: the real destination is hidden"))
    messenger = MESSENGERS.get(host) or MESSENGERS.get(reg)
    if messenger:
        reasons.append(reason("warn", "messenger", f"Opens a {messenger} chat"))
    extension = _extension(urlsplit(full_url(url)).path.rsplit("/", 1)[-1])
    if extension == "js":  # a browser only shows a script, and many projects are called something.js
        if reg not in CODE_HOSTS or re.search(r"/(releases/download|raw)/", urlsplit(full_url(url)).path):
            reasons.append(reason("warn", "download", "Points at a script file (.js)"))
    elif extension in RUNNABLE:
        reasons.append(reason("high", "download", f"Downloads a file that can run code (.{extension})"))
    elif extension in ARCHIVES:
        reasons.append(reason("warn", "download", f"Downloads an archive (.{extension})"))
    if scheme == "http":
        reasons.append(reason("warn", "plain-http", f"{host} is linked without encryption (http)"))
    if port not in (None, 80, 443):
        reasons.append(reason("warn", "port", f"{host} is linked on an unusual port ({port})"))
    if any(host == h or host.endswith("." + h) for h in FILE_HOSTS):
        reasons.append(reason("warn", "file-share", f"{host} serves shared files: do not open anything unexpected"))
    elif any(host == h or host.endswith("." + h) for h in FORM_HOSTS):
        reasons.append(reason("info", "form", f"{host} is an online form: look at what it asks before filling it"))
    elif reg not in trusted and reg not in COMMON and not messenger and reg not in SHORTENERS:
        if reg in SYSTEMS:
            reasons.append(reason("info", "system", f"{host} belongs to {SYSTEMS[reg]}"))
        elif reg in TRACKERS:
            reasons.append(reason("info", "tracker", f"{host} is a tracking redirect: the real destination is hidden"))
        else:
            reasons.append(reason("info", "unrelated", f"{host} is neither the sender's nor the company's site"))
    return {"url": url, "host": host, "label": label, "verdict": verdict_of(reasons), "reasons": reasons}


def _address(value: str) -> tuple[str, str]:
    """(display name, address). The last <...> is the address: "service@paypal.com <x@evil.test>" is a sender with a
    borrowed name, not an unreadable one."""
    angled = re.search(r"<([^<>\s]+@[^<>\s@]+)>\s*$", value)
    if angled:
        return value[:angled.start()].strip().strip('"'), angled[1]
    try:
        return parseaddr(value)
    except RecursionError:  # the standard parser recurses on some junk
        return "", ""


def _check_sender(mail: dict, company_domains: set[str]) -> tuple[list[dict], str]:
    """(reasons, the sender's registrable domain, empty when there is no readable address)."""
    name, address = _address(mail.get("from") or "")
    local, _, host = address.rpartition("@")
    host = host.lower().rstrip(".")
    if "@" not in address or not _HOST_CHARS.fullmatch(host):
        return [reason("warn", "sender-unrelated", "The sender has no readable address")], ""
    reg = registrable(host)
    company = mail.get("company") or ""
    token = company_token(company)
    out: list[dict] = []
    if _unusual_letters(host):
        out.append(reason("high", "punycode", f"The sender's domain {host} uses look-alike letters"))
    dressed = lookalike(host, company_domains) if host.isascii() else None
    if dressed:
        out.append(dressed)
    said = re.sub(r"[^a-z0-9]", "", f"{name} {local}".lower())
    if reg in FREE_MAIL:
        if len(token) >= 4 and token in said:
            out.append(reason("high", "free-mail", f"Claims to be {company} but writes from a free {reg} address"))
        else:
            out.append(reason("warn", "free-mail", f"Writes from a free {reg} address, not from a company domain"))
    elif reg in company_domains:
        out.append(reason("info", "sender-company", f"Sent from the company's own domain, {reg}"))
    elif reg in SYSTEMS:
        out.append(reason("info", "sender-system", f"Sent through {SYSTEMS[reg]} ({reg})"))
    elif not dressed:
        label = reg.split(".")[0].replace("-", "")
        if company_domains:
            out.append(reason("warn", "sender-unrelated",
                              f"Sent from {reg}, not from the company's domain ({', '.join(sorted(company_domains))})"))
        elif (token and label == token and reg.rsplit(".", 1)[-1] in PLAIN_ENDINGS) or spelled_by(reg, company):
            out.append(reason("info", "sender-company",
                              f"The sender's domain {reg} matches the company's name; its real domain is not on record"))
        elif token and label == token:
            out.append(reason("warn", "sender-unrelated",
                              f"{reg} has the company's name on an unusual ending, and its real domain is not on record"))
        else:
            out.append(reason("warn", "sender-unrelated", f"Sent from {reg}, which does not match the name {company}"))
    for other in re.findall(r"(?<![\w.+-])[\w.+-]+@([\w-]+(?:\.[\w-]+)+)", name):
        if registrable(other) != reg:
            out.append(reason("high", "display-name", f"The sender name shows an address at {other}, the real one is at {reg}"))
    if reg not in SYSTEMS:
        for brand, domains in BRANDS.items():
            if re.search(rf"\b{brand}\b", name, re.I) and reg not in domains | BRAND_EXTRA | company_domains:
                out.append(reason("high", "display-name", f"The sender name says {brand} but the address is at {reg}"))
    _, answer = _address(mail.get("reply_to") or "")
    if "@" in answer:
        back = registrable(answer.rsplit("@", 1)[1])
        # A hiring system sends for the employer, so replies going to the employer's own name are how it works.
        employer = bool(token) and back.split(".")[0].replace("-", "") == token
        expected = back == reg or back in company_domains or (reg in SYSTEMS and (back in SYSTEMS or employer))
        if not expected:
            out.append(reason("warn", "reply-to", f"Replies would go to {back}, not to the sender's {reg}"))
    return out, reg


def _check_auth(auth: dict | None) -> list[dict]:
    if not auth:
        return [reason("info", "auth-unknown", "Sender authentication (SPF, DKIM, DMARC) is not exposed by the mail tools")]
    out = []
    for method in ("dmarc", "spf", "dkim"):
        result = str(auth.get(method) or "").lower()
        if result == "fail":
            out.append(reason("high" if method == "dmarc" else "warn", "auth", f"{method.upper()} failed: the sender may be forged"))
        elif result and result != "pass":
            out.append(reason("warn", "auth", f"{method.upper()} result is {result}"))
    return out or [reason("info", "auth-pass", "Sender authentication passed")]


def _no_request(code: str, before: str) -> bool:
    """Whether the words in front of a hit turn it into something that is not asked of the reader."""
    before = _TURNS.split(before)[-1]
    if code == "money" and _COVERED.search(before):
        return True
    # "Don't hesitate to message us" invites; it does not deny.
    if _NEGATED.search(re.sub(r"(do not|don't) hesitate", "", before, flags=re.I)):
        return True
    return code in _TELLS_OF_ITSELF and bool(_SENDER_ACTS.search(before))


def _check_text(text: str) -> list[dict]:
    out = []
    for code, level, said, patterns in _TEXT_RULES:
        for pattern in patterns:
            # "We will never ask you to pay a fee" is a warning against scams, not a request.
            hit = next((m for m in pattern.finditer(text) if not _no_request(code, text[max(0, m.start() - 60):m.start()])), None)
            if hit:
                quote = " ".join(hit.group(0).split())[:90]
                out.append(reason(level, code, f'{said}: "{quote}"'))
                break
    return out


def _check_attachments(attachments: list[dict]) -> list[dict]:
    out = []
    for item in attachments:
        name = str(item.get("name") or "unnamed file")
        extension = _extension(name)
        if extension in RUNNABLE or extension in ("html", "htm", "svg"):
            out.append(reason("high", "attachment", f"Attached file can run code: {name}"))
        elif extension in ARCHIVES:
            out.append(reason("warn", "attachment", f"Attached archive, contents unknown: {name}"))
        elif extension != "ics":
            out.append(reason("warn", "attachment", f"Has an attachment, open it only if you expected it: {name}"))
    return out


def _combine(reasons: list[dict], sender_dressed: bool) -> list[dict]:
    """`sender_dressed`: the sender itself is a lookalike (the same code on a link says nothing about who writes)."""
    codes = {r["code"] for r in reasons if r["level"] != "info"}
    asks = [said for code, said in RISKY_ASKS.items() if code in codes]
    if "urgency" in codes and "unrelated-action" in codes:
        asks.append(RISKY_ASKS["urgency-link"])
    if (sender_dressed or codes & SENDER_DOUBT) and asks:
        return [reason("high", "combined", f"A sender that could not be confirmed asks for {' and '.join(asks)}")]
    return []


def _age_reasons(domains: list[str], sender: str, age, today: date) -> list[dict]:
    out = []
    for domain in domains[:MAX_LOOKUPS]:
        registered = age(domain)
        if registered is None:
            out.append(reason("info", "age-unknown", f"The registration date of {domain} could not be read"))
            continue
        days = (today - registered).days
        said = f"{domain} was registered {registered.isoformat()}"
        # Only the sender's own young domain casts doubt on who is writing; a footer link's does not.
        code = "new-domain" if domain == sender else "new-link-domain"
        if days < YOUNG_DAYS:
            out.append(reason("high", code, f"{said}, only {max(days, 0)} days ago"))
        elif days < NEWISH_DAYS:
            out.append(reason("warn", code, f"{said}, less than six months ago"))
        else:
            out.append(reason("info", "domain-age", said))
    return out


def scan(mail: dict, today: date, age=None) -> dict:
    """Every check on one stored mail. `age(domain)` returns the registration date or None; without it no lookup is made."""
    company_domains = {registrable(d) for d in mail.get("company_domains") or [] if d}
    company_domains -= set(SYSTEMS) | FREE_MAIL
    sender_reasons, sender = _check_sender(mail, company_domains)
    trusted = set(company_domains)
    # A name that merely matches earns no trust: anyone can register it.
    if sender in company_domains | set(SYSTEMS) and not any(r["level"] != "info" for r in sender_reasons):
        trusted.add(sender)
    text = mail.get("text") or ""
    links = [check_link(l["url"], trusted, company_domains, l["label"]) for l in extract_links(text, mail.get("links") or [])]

    action_link = (mail.get("action") or {}).get("link")
    pressed = full_url(action_link) if action_link else None
    action = None
    action_reasons: list[dict] = []
    if action_link:
        same = [l for l in links if full_url(l["url"]) == pressed]
        action = check_link(action_link, trusted, company_domains, next((l["label"] for l in same if l["label"]), None))
        action_reasons = [r for r in action["reasons"] if r["code"] not in ("unrelated", "tracker")]
        # The one link the owner is asked to press is held higher than a footer link: anyone can put a form, a short link or a
        # page on a big site, so only the sender's, the company's and a hiring system's own pass without a word.
        reg = registrable(action["host"])
        if action["host"] and reg not in trusted and (reg not in SYSTEMS or reg in SHORTENERS | OPEN_PAGES):
            said = f"{action['host']} is the sender's site, but not confirmed as the company's" if reg == sender else \
                next((r["text"] for r in action["reasons"] if r["code"] in ("unrelated", "tracker")),
                     f"{action['host']} is neither the sender's nor the company's site")
            action_reasons.append(reason("warn", "unrelated-action", "The link to press: " + said))
        if not same:
            action_reasons.append(reason("warn", "action-link-absent", "The link to press is not in the stored mail text"))
        # The button gets the address exactly as it was judged.
        action = {**action, "url": pressed, "reasons": action_reasons, "verdict": verdict_of(action_reasons)}

    reasons = [*sender_reasons, *_check_auth(mail.get("auth")), *_check_text(text), *_check_attachments(mail.get("attachments") or [])]
    reasons += action_reasons
    reasons += [r for link in links if full_url(link["url"]) != pressed for r in link["reasons"] if r["level"] != "info"]
    if age is not None:
        hosts = [sender, *(registrable(l["host"]) for l in [*([action] if action else []), *links]
                           if _LOOKUP_HOST.fullmatch(l["host"]) and not _is_ip(l["host"]))]
        # Nothing below a shared host is asked about (it is no registration), nor a "com.something" a typo made up.
        wanted = [d for d in dict.fromkeys(hosts) if _LOOKUP_HOST.fullmatch(d) and "_" not in d and not _really_known(d)
                  and d.split(".", 1)[1] not in SHARED_HOSTS and d.split(".")[0] not in ("com", "org", "net")
                  and d not in SHORTENERS and d not in TRACKERS and d not in MESSENGERS]
        reasons += _age_reasons(wanted, sender, age, today)
    reasons += _combine(reasons, any(r["code"] == "lookalike" for r in sender_reasons))

    unique = list({(r["code"], r["text"]): r for r in reasons}.values())
    unique.sort(key=lambda r: ("high", "warn", "info").index(r["level"]))
    notes = []
    if not links and not action:
        notes.append("No link address is in the stored text. The mail tools return plain text only, so a link behind a "
                     "button was not checked: do not press one in Gmail before Claude has verified it.")
    return {"verdict": verdict_of(unique), "reasons": unique, "links": links, "action": action, "notes": notes,
            "checked_on": today.isoformat(), "looked_up": age is not None}


def rdap_registered(domain: str, opener=urllib.request.urlopen, timeout: float = 8) -> date | None:
    """The day `domain` was registered, from RDAP. Sends the bare domain and nothing else; None when no answer names it
    (some country endings publish no RDAP at all)."""
    if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", domain):
        raise ValueError(f"not a bare domain: {domain!r}")
    request = urllib.request.Request(f"https://rdap.org/domain/{domain}",
                                     headers={"Accept": "application/rdap+json", "User-Agent": "job-hunt-mail-check"})
    try:
        with opener(request, timeout=timeout) as response:
            events = json.load(response).get("events") or []
        for event in events:
            if event.get("eventAction") == "registration":
                return date.fromisoformat(str(event.get("eventDate"))[:10])
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError, AttributeError, TypeError):
        return None
    return None
