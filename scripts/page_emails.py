"""Print every email printed on a page, including Cloudflare-protected ones (data-cfemail / email-protection#).
Usage: python3 scripts/page_emails.py <url>
"""
import re
import subprocess
import sys

url = sys.argv[1]
body = subprocess.run(["curl", "-sL", "--max-time", "20", "-A", "Mozilla/5.0", url], capture_output=True).stdout.decode("utf-8", "ignore")


def dec(h):
    k = int(h[:2], 16)
    return "".join(chr(int(h[i:i + 2], 16) ^ k) for i in range(2, len(h), 2))


found = set(re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", body))
for h in re.findall(r'data-cfemail="([0-9a-f]+)"', body) + re.findall(r"email-protection#([0-9a-f]+)", body):
    found.add(dec(h) + "  (decoded from Cloudflare protection)")
print("\n".join(sorted(found)) or "no emails on page (page may be blocked or JS-rendered)")
