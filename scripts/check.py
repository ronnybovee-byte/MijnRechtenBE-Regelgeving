import json
import hashlib
import re
import urllib.request
import datetime
import pathlib
import difflib

from html.parser import HTMLParser

ROOT = pathlib.Path(__file__).resolve().parents[1] / "public"
STATUS = ROOT / "source_status.json"

IGNORE_TAGS = {
    "script", "style", "nav", "footer", "header",
    "aside", "noscript", "svg", "form", "template"
}

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr",
    "img", "input", "link", "meta", "param",
    "source", "track", "wbr"
}

BLOCK_TAGS = {
    "p", "div", "section", "article", "main",
    "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"
}


def now():
    return datetime.datetime.now(
        datetime.timezone.utc
    ).isoformat()


class Visible(HTMLParser):

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.parts = []
        self.main_parts = []

    def add(self, text):
        if any(x[1] for x in self.stack):
            return

        self.parts.append(text)

        if any(x[2] for x in self.stack):
            self.main_parts.append(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)

        marker = (
            attrs.get("id", "") + " " +
            attrs.get("class", "")
        ).lower()

        ignored = (
            tag in IGNORE_TAGS
            or attrs.get("aria-hidden") == "true"
            or "hidden" in attrs
            or bool(re.search(
                r"cookie|breadcrumb|navigation|social-share",
                marker
            ))
        )

        main = (
            tag == "main"
            or attrs.get("role") == "main"
        )

        if tag in BLOCK_TAGS or tag == "br":
            self.add("\n")

        if tag not in VOID_TAGS:
            self.stack.append((tag, ignored, main))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

        if tag in BLOCK_TAGS:
            self.add("\n")

    def handle_data(self, data):
        self.add(data)

    def content(self):
        main = self.normalize(self.main_parts)
        if len(main) >= 100:
            return main
        return self.normalize(self.parts)

    @staticmethod
    def normalize(parts):
        text = "".join(parts)
        lines = []

        for line in text.splitlines():
            line = " ".join(line.split())
            if line:
                lines.append(line)

        return "\n".join(lines)


def digest(text):
    return hashlib.sha256(
        text.encode("utf-8")
    ).hexdigest()


def fetch(url):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "MijnRechtenBE source monitor/1.0",
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "nl-BE,nl;q=0.9"
        }
    )

    with urllib.request.urlopen(
        request, timeout=25
    ) as response:

        raw = response.read(4000001)

        if len(raw) > 4000000:
            raise ValueError("Response too large")

        charset = (
            response.headers.get_content_charset()
            or "utf-8"
        )

        parser = Visible()
        parser.feed(
            raw.decode(charset, errors="replace")
        )
        parser.close()

        content = parser.content()

        if len(content) < 100:
            raise ValueError("Insufficient content")

        return content


def differences(before, after):
    a = before.splitlines()
    b = after.splitlines()

    matcher = difflib.SequenceMatcher(
        None, a, b, autojunk=False
    )

    changes = []

    for op, i1, i2, j1, j2 in matcher.get_opcodes():

        if op == "equal":
            continue

        changes.append({
            "type": op,
            "before": "\n".join(a[i1:i2]),
            "after": "\n".join(b[j1:j2])
        })

    return changes


def main():
    old = (
        json.loads(STATUS.read_text(encoding="utf-8"))
        if STATUS.exists() else {}
    )

    previous = {
        x["url"]: x
        for x in old.get("sources", [])
    }

    db = json.loads(
        (ROOT / "rights_register.json").read_text(
            encoding="utf-8"
        )
    )

    urls = sorted({
        r[k]
        for t in db["topics"]
        for r in t["rights"]
        for k in ("source", "additionalSource")
        if r.get(k, "").startswith("https://")
    })

    results = []

    for url in urls:
        prior = previous.get(url, {})
        item = dict(prior)

        item["url"] = url
        item["lastAttempt"] = now()
        item["pending"] = prior.get("pending", False)

        try:
            content = fetch(url)
            current_hash = digest(content)

            baseline_text = prior.get("baselineText")
            previous_text = prior.get("content")

            item.pop("error", None)

            item["lastSuccess"] = now()
            item["hash"] = current_hash
            item["content"] = content

            if baseline_text is None:
                # Eerste controle met de nieuwe methode.
                # Oude openstaande meldingen behouden.
                item["baselineText"] = content
                item["baseline"] = current_hash
                item["changes"] = []
                item["comparisonReady"] = True

                if item["pending"]:
                    item["legacyPending"] = True
                    item["status"] = "changed"
                else:
                    item["status"] = "baseline"

            else:
                changes = differences(
                    baseline_text, content
                )

                item["changes"] = changes

                item["latestChanges"] = differences(
                    previous_text or baseline_text,
                    content
                )

                if changes:
                    if not item["pending"]:
                        item["firstDetectedAt"] = now()

                    item["pending"] = True

                item["status"] = (
                    "changed"
                    if item["pending"]
                    else "unchanged"
                )

            print(
                item["status"].upper(),
                url,
                flush=True
            )

        except Exception as exc:
            # Laatste succesvolle gegevens behouden.
            item["status"] = "error"
            item["error"] = str(exc)[:300]

            print(
                "ERROR", url, item["error"],
                flush=True
            )

        results.append(item)

    output = {
        "schema": 1,
        "monitorVersion": "1.0",
        "checkedAt": now(),
        "sources": results
    }

    temporary = STATUS.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(
            output,
            ensure_ascii=False,
            indent=2
        ) + "\n",
        encoding="utf-8"
    )

    temporary.replace(STATUS)


if __name__ == "__main__":
    main()
