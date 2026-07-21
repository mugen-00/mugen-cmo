"""Fetch recent posts from X accounts without API keys.

Adapted from mugen-automation/pipeline/scraper.py (vendored so cmo only
depends on requests, which is already a declared dependency).

Primary: X syndication API
Fallback: Nitter public instances (when X blocks requests)
"""

import json
import random
import re
import time
from html import unescape
from html.parser import HTMLParser

import requests

NITTER_INSTANCES = [
    "https://nitter.privacydev.net",
    "https://nitter.poast.org",
    "https://nitter.woodland.cafe",
    "https://nitter.1d4.us",
    "https://nitter.kavin.rocks",
]

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
}

# Rate-limit delay range (seconds) between accounts
ACCOUNT_DELAY = (7.0, 10.0)


def fetch_account(handle: str, max_posts: int = 5) -> list[dict]:
    """Fetch recent posts for one account: [{"text": ..., "date": ...}, ...].

    Tries X syndication first, falls back to Nitter instances.
    """
    handle = handle.lstrip("@")
    posts = _fetch_via_syndication(handle, max_posts)
    if posts:
        return posts
    return _fetch_via_nitter(handle, max_posts)


def fetch_accounts(handles: list[str], max_posts: int = 5) -> dict[str, list[dict]]:
    """Fetch recent posts for several accounts, rate-limited between them."""
    results: dict[str, list[dict]] = {}
    for i, handle in enumerate(handles):
        handle = handle.lstrip("@")
        try:
            results[handle] = fetch_account(handle, max_posts)
        except Exception:
            results[handle] = []
        if i < len(handles) - 1:
            time.sleep(random.uniform(*ACCOUNT_DELAY))
    return results


class _TweetExtractor(HTMLParser):
    """Extract tweet text and metadata from X syndication HTML."""

    def __init__(self):
        super().__init__()
        self.tweets = []
        self._in_tweet = False
        self._in_text = False
        self._current = {}
        self._buf = []

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        cls = attrs_dict.get("class", "")
        if "timeline-Tweet" in cls and tag == "div":
            self._in_tweet = True
            self._current = {"text": "", "date": ""}
        elif self._in_tweet and "timeline-Tweet-text" in cls:
            self._in_text = True
            self._buf = []
        elif self._in_tweet and tag == "time":
            dt = attrs_dict.get("datetime", "")
            if dt:
                self._current["date"] = dt

    def handle_endtag(self, tag):
        if self._in_text and tag in ("p", "div"):
            self._in_text = False
            self._current["text"] = unescape(" ".join(self._buf).strip())
        if self._in_tweet and tag == "div" and self._current.get("text"):
            self.tweets.append(self._current)
            self._current = {"text": "", "date": ""}
            self._in_tweet = False

    def handle_data(self, data):
        if self._in_text:
            self._buf.append(data.strip())

    def close(self):
        super().close()
        if self._current.get("text") and self._current not in self.tweets:
            self.tweets.append(self._current)
        return self.tweets


class _NitterExtractor(HTMLParser):
    """Extract tweet text and metadata from Nitter HTML."""

    def __init__(self):
        super().__init__()
        self.tweets = []
        self._in_content = False
        self._current = {}
        self._buf = []

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        cls = attrs_dict.get("class", "")
        if "tweet-content" in cls:
            self._in_content = True
            self._buf = []
            if not self._current:
                self._current = {"text": "", "date": ""}
        elif "tweet-date" in cls and tag == "a":
            title = attrs_dict.get("title", "")
            if title and self._current is not None:
                self._current["date"] = title

    def handle_endtag(self, tag):
        if self._in_content and tag in ("div", "p"):
            self._in_content = False
            text = unescape(" ".join(self._buf).strip())
            if text and len(text) > 20:
                self._current["text"] = text
                self.tweets.append(self._current)
                self._current = {"text": "", "date": ""}

    def handle_data(self, data):
        if self._in_content:
            self._buf.append(data.strip())

    def close(self):
        super().close()
        if self._current and self._current.get("text"):
            self.tweets.append(self._current)
        return self.tweets


def _fetch_via_syndication(handle: str, max_posts: int) -> list[dict]:
    url = f"https://syndication.twitter.com/srv/timeline-profile/screen-name/{handle}"
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=15)
        if resp.status_code == 429:
            time.sleep(60)
            resp = requests.get(url, headers=_HEADERS, timeout=15)
        if resp.status_code != 200:
            return []
        return _parse_syndication_html(resp.text, max_posts)
    except (requests.RequestException, requests.Timeout):
        return []


def _fetch_via_nitter(handle: str, max_posts: int) -> list[dict]:
    instances = NITTER_INSTANCES.copy()
    random.shuffle(instances)
    for instance in instances:
        try:
            resp = requests.get(
                f"{instance}/{handle}", headers=_HEADERS, timeout=15, allow_redirects=True
            )
            if resp.status_code != 200:
                continue
            tweets = _parse_nitter_html(resp.text, max_posts)
            if tweets:
                return tweets
        except (requests.RequestException, requests.Timeout):
            continue
    return []


def _parse_syndication_html(html: str, max_posts: int) -> list[dict]:
    tweets = _parse_next_data_json(html)
    if not tweets:
        parser = _TweetExtractor()
        parser.feed(html)
        tweets = [t for t in parser.tweets if t.get("text")]
    if not tweets:
        tweets = _regex_extract_syndication(html)
    return tweets[:max_posts]


def _parse_next_data_json(html: str) -> list[dict]:
    """Parse tweets from the __NEXT_DATA__ JSON the syndication page now embeds.

    Skips retweets and replies: we want the account's own fresh posts, since
    those are what a reply lands under.
    """
    m = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        html,
        re.DOTALL,
    )
    if not m:
        return []
    try:
        data = json.loads(m.group(1))
        entries = data["props"]["pageProps"]["timeline"]["entries"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return []

    tweets = []
    for entry in entries:
        if entry.get("type") != "tweet":
            continue
        t = entry.get("content", {}).get("tweet", {})
        text = t.get("full_text") or t.get("text") or ""
        if not text or text.startswith("RT @"):
            continue
        if t.get("in_reply_to_status_id_str") or "retweeted_status" in t:
            continue
        permalink = t.get("permalink", "")
        url = f"https://x.com{permalink}" if permalink.startswith("/") else permalink
        tweets.append({"text": text, "date": t.get("created_at", ""), "url": url})
    return tweets


def _parse_nitter_html(html: str, max_posts: int) -> list[dict]:
    parser = _NitterExtractor()
    parser.feed(html)
    tweets = [t for t in parser.tweets if t.get("text")]
    if not tweets:
        tweets = _regex_extract_nitter(html)
    return tweets[:max_posts]


def _regex_extract_syndication(html: str) -> list[dict]:
    tweets = []
    patterns = [
        r'<p[^>]*class="[^"]*Tweet-text[^"]*"[^>]*>(.*?)</p>',
        r'data-tweet-text="([^"]*)"',
        r'"full_text"\s*:\s*"((?:[^"\\]|\\.)*)"',
        r'"text"\s*:\s*"((?:[^"\\]|\\.)*)"',
    ]
    for pat in patterns:
        matches = re.findall(pat, html, re.DOTALL)
        if matches:
            for m in matches:
                text = re.sub(r"<[^>]+>", "", m)
                text = unescape(text).strip()
                if len(text) > 20:
                    tweets.append({"text": text, "date": ""})
            break
    return tweets


def _regex_extract_nitter(html: str) -> list[dict]:
    tweets = []
    matches = re.findall(
        r'<div[^>]*class="tweet-content[^"]*"[^>]*>(.*?)</div>', html, re.DOTALL
    )
    for m in matches:
        text = re.sub(r"<[^>]+>", " ", m)
        text = unescape(text).strip()
        text = re.sub(r"\s+", " ", text)
        if len(text) > 20:
            tweets.append({"text": text, "date": ""})
    return tweets
