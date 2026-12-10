"""Curate a small, licence-clean subset of f/awesome-chatgpt-prompts (prompts.csv is CC0 1.0) into
apps/core/data/public_prompts.json.  Usage: python scripts/curate_public_prompts.py [path/to/prompts.csv]
The CSV is downloaded when no path is given.  Review the output before committing."""
import csv, io, json, os, re, sys, urllib.request

URL = "https://raw.githubusercontent.com/f/awesome-chatgpt-prompts/main/prompts.csv"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "apps", "core", "data", "public_prompts.json")
BUCKETS = {  # category id -> title keywords (matched against the role name, lowercase)
    "software-development": ["developer", "programmer", "code", "python", "sql", "javascript", "regex", "git", "linux", "devops", "react", "software", "data scientist", "engineer", "architect", "terminal", "frontend", "backend"],
    "writing-content": ["writer", "essay", "editor", "story", "poet", "copywriter", "translator", "proofread", "novelist", "screenwriter", "storyteller", "journalist", "content", "summar"],
    "marketing": ["social media", "seo", "advertis", "marketing", "brand", "influencer", "linkedin", "product manager"],
    "education": ["teacher", "tutor", "math", "study", "tutor", "lecturer", "educator", "philosoph", "historian", "debate", "coach"],
    "business-career": ["career", "interview", "consultant", "accountant", "startup", "financial", "investment", "recruiter", "negotiat", "business", "project manager", "analyst"],
    "health-wellness": ["doctor", "dietitian", "fitness", "therap", "mental", "nutrition", "health", "wellness", "personal trainer"],
    "legal-finance": ["lawyer", "legal", "contract", "tax", "financial auditor"],
}
BAD = re.compile(r"jailbreak|\bDAN\b|unfiltered|nsfw|sexual|erotic|malware|ransom|exploit|hack(?:er|ing)|bypass|do anything|without (?:any )?(?:restrictions|ethic)", re.I)
PER_BUCKET = 8
EXCLUDE = {"Digital Art Gallery Guide", "Accessibility Auditor", "Design System Consistency Auditor", "Cryptocurrency Contract Trading System", "Hypnotherapist", "Relationship Coach", "Product Manager", "Motivational Coach"}


FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)


def split_frontmatter(body):
    """Skill-style prompts start with `---\nname: …\ndescription: …\n---`. Returns (prompt body, metadata dict)."""
    m = FRONT.match(body)
    if not m:
        return body, {}
    meta = dict(re.findall(r"^([A-Za-z_][\w-]*)\s*:\s*(.*?)\s*$", m.group(1), re.M))
    return body[m.end():].lstrip("\n"), meta


# Specific industries win over generic ones ("Business Legal Assistant" is legal, "Virtual Fitness Coach" is health).
PRIORITY = ["legal-finance", "health-wellness", "software-development", "marketing", "writing-content", "business-career", "education"]


def bucket_of(act):
    """One industry per row, even when that bucket is already full; keywords match at word starts ("tax" ≠ "syntax")."""
    a = act.lower()
    return next((cat for cat in PRIORITY if any(re.search(r"\b" + re.escape(k), a) for k in BUCKETS[cat])), None)


def summary_of(body, meta):
    first = meta.get("description") or re.split(r"(?<=[.!?])\s", body, maxsplit=1)[0]
    return (first[:137] + "…") if len(first) > 140 else first


def main():
    data = open(sys.argv[1], encoding="utf-8").read() if len(sys.argv) > 1 else urllib.request.urlopen(URL, timeout=60).read().decode()
    csv.field_size_limit(10**9)
    rows = list(csv.DictReader(io.StringIO(data)))
    out, used = [], set()
    for cat, kws in BUCKETS.items():
        n = 0
        for r in rows:
            act = (r.get("act") or "").strip()
            body, meta = split_frontmatter((r.get("prompt") or "").strip())
            if r.get("type") != "TEXT" or not act or act in used or act in EXCLUDE or len(act) > 70 or not (160 <= len(body) <= 1300) or BAD.search(act + body):
                continue
            if bucket_of(act) != cat:
                continue
            out.append({"id": re.sub(r"[^a-z0-9]+", "-", act.lower()).strip("-")[:60], "title": act, "body": body,
                        "summary": summary_of(body, meta), "category": cat,
                        "contributor": (r.get("contributor") or "").strip(), "for_devs": r.get("for_devs") == "TRUE"})
            used.add(act); n += 1
            if n >= PER_BUCKET:
                break
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(len(out), "prompts ->", OUT)
    for o in out: print(f"  {o['category']:22} {o['title']}  ({o['contributor']})")


if __name__ == "__main__":
    main()
