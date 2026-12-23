#!/usr/bin/env python3
"""Cloud-ready daily job discovery, >=50% skill matcher, and digest notifier."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from email.message import EmailMessage
import html
import json
import os
from pathlib import Path
import re
import smtplib
import sys
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

BASE_DIR = Path(__file__).resolve().parent
USER_AGENT = "CloudJobWatcher/1.0 (+https://github.com/)"

# Industry skill dictionary used to compute a realistic denominator for % match.
# Keys that overlap with profile.json["candidate_skills"] count as matched skills.
TECH_SKILL_PATTERNS: dict[str, list[str]] = {
    "react": ["react", "react.js", "reactjs", "react 18"],
    "nextjs": ["next.js", "nextjs", "next js"],
    "javascript": ["javascript", "es6", "es6+"],
    "typescript": ["typescript"],
    "redux_toolkit": ["redux toolkit", "rtk", "redux"],
    "context_api": ["context api", "react context"],
    "html5": ["html", "html5"],
    "css3": ["css", "css3"],
    "tailwind": ["tailwind", "tailwind css", "tailwindcss"],
    "mui": ["material ui", "material-ui", "mui"],
    "bootstrap": ["bootstrap"],
    "jquery": ["jquery"],
    "framer_motion": ["framer motion", "framer-motion"],
    "rest_api": ["rest api", "rest apis", "restful", "restful api"],
    "axios": ["axios"],
    "fetch": ["fetch api"],
    "ajax": ["ajax"],
    "nodejs": ["node.js", "nodejs", "node js"],
    "supabase": ["supabase"],
    "postgresql": ["postgresql", "postgres"],
    "sql": ["sql"],
    "sqlite": ["sqlite"],
    "python": ["python"],
    "fastapi": ["fastapi"],
    "git": ["git", "github", "gitlab"],
    "vite": ["vite"],
    "vercel": ["vercel"],
    "jwt": ["jwt", "json web token"],
    "google_maps_api": ["google maps api", "google maps"],
    # Common skills outside Rushikesh's resume (for honest denominator & gap display)
    "express": ["express", "express.js", "expressjs"],
    "mongodb": ["mongodb", "mongo"],
    "mysql": ["mysql"],
    "redis": ["redis"],
    "graphql": ["graphql", "apollo"],
    "angular": ["angular", "angularjs"],
    "vue": ["vue", "vue.js", "vuejs", "nuxt"],
    "svelte": ["svelte", "sveltekit"],
    "react_native": ["react native"],
    "docker": ["docker"],
    "kubernetes": ["kubernetes", "k8s"],
    "aws": ["aws", "amazon web services"],
    "gcp": ["gcp", "google cloud"],
    "azure": ["azure"],
    "java": ["java"],
    "spring_boot": ["spring boot", "spring"],
    "golang": ["golang"],
    "ruby": ["ruby", "ruby on rails"],
    "php": ["php", "laravel"],
    "dotnet": [".net", "c#", "asp.net"],
    "django": ["django"],
    "flask": ["flask"],
    "jest": ["jest"],
    "cypress": ["cypress"],
    "playwright": ["playwright"],
    "webpack": ["webpack"],
    "sass": ["sass", "scss"],
    "prisma": ["prisma"],
    "firebase": ["firebase"],
    "terraform": ["terraform"],
    "kafka": ["kafka"],
    "ci_cd": ["ci/cd", "github actions", "jenkins"],
    "c_cpp": ["c/c++", "c++"],
    "linux": ["linux", "unix"],
    "rust": ["rust"],
    "kotlin": ["kotlin"],
    "swift": ["swift"],
    "flutter": ["flutter"],
}


def load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def strip_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def http_get_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _compile_alias_pattern(alias: str) -> re.Pattern[str]:
    escaped = re.escape(alias.lower())
    return re.compile(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])")


COMPILED_TECH_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    skill: [_compile_alias_pattern(alias) for alias in aliases]
    for skill, aliases in TECH_SKILL_PATTERNS.items()
}


def extract_skills(text: str) -> set[str]:
    """Extract canonical tech skills from job title and description."""
    lowered = text.lower()
    found: set[str] = set()
    for skill, patterns in COMPILED_TECH_PATTERNS.items():
        if any(pat.search(lowered) for pat in patterns):
            found.add(skill)
    return found


def compute_skill_match(job_text: str, candidate_skills: set[str]) -> tuple[int, list[str], list[str]]:
    """Return (match_pct, matched_skills, missing_skills)."""
    job_skills = extract_skills(job_text)
    if len(job_skills) < 2:
        return 0, [], []
    matched = sorted(job_skills & candidate_skills)
    missing = sorted(job_skills - candidate_skills)
    pct = round((len(matched) / len(job_skills)) * 100)
    return pct, matched, missing


def _parse_number(val: str) -> float:
    return float(val.replace(",", "").strip())


def parse_salary_lpa(text: str, salary_min: float | None = None, salary_max: float | None = None, currency: str = "") -> tuple[float | None, str]:
    """Return (estimated_max_lpa_or_None, human_label)."""
    if salary_max and salary_max > 0:
        cur = (currency or "").upper()
        if cur in ("INR", "₹", ""):
            if salary_max >= 100_000:
                max_lpa = round(salary_max / 100_000, 1)
                min_lpa = round((salary_min or salary_max) / 100_000, 1)
                return max_lpa, f"INR {min_lpa}-{max_lpa} LPA" if salary_min else f"INR {max_lpa} LPA"
        if cur in ("USD", "$"):
            # Rough conservative INR conversion (~84 INR/USD => $15k ~ 12.6 LPA)
            approx_lpa = round((salary_max * 84) / 100_000, 1)
            return approx_lpa, f"${int(salary_min or salary_max):,}-${int(salary_max):,}/yr (~{approx_lpa} LPA)"

    cleaned = text or ""
    # Match patterns like "12 LPA", "12 - 18 LPA", "12-18L"
    lpa_matches = re.findall(
        r"(?:₹|rs\.?|inr)?\s*(\d{1,2}(?:\.\d+)?)\s*(?:[-–to]+\s*(\d{1,2}(?:\.\d+)?))?\s*(?:lpa|lakhs?\s*(?:per\s*annum|p\.?a\.?)?|l\.?p\.?a\.?)",
        cleaned,
        flags=re.IGNORECASE,
    )
    if lpa_matches:
        vals: list[float] = []
        for low, high in lpa_matches:
            vals.append(float(high or low))
        max_lpa = max(vals)
        return max_lpa, f"Up to {max_lpa:g} LPA"

    # Match INR annual figures like "12,00,000" or "1,500,000"
    inr_matches = re.findall(r"(?:₹|inr|rs\.?)\s*(\d[\d,]{5,9})", cleaned, flags=re.IGNORECASE)
    if inr_matches:
        amounts = [_parse_number(m) for m in inr_matches]
        max_amt = max(amounts)
        if max_amt >= 100_000:
            max_lpa = round(max_amt / 100_000, 1)
            return max_lpa, f"Up to INR {max_lpa:g} LPA"

    # Match USD/EUR annual salaries like "$80,000 - $120,000" or "$80k"
    usd_matches = re.findall(r"\$\s*(\d{2,3}(?:,\d{3})+|\d{2,3}\s*k)\b", cleaned, flags=re.IGNORECASE)
    if usd_matches:
        parsed_usd: list[float] = []
        for token in usd_matches:
            t = token.lower().replace(",", "").strip()
            if t.endswith("k"):
                parsed_usd.append(float(t[:-1]) * 1000)
            else:
                parsed_usd.append(float(t))
        if parsed_usd:
            max_usd = max(parsed_usd)
            if max_usd >= 5000:  # Ignore hourly/monthly small figures if unclear
                approx_lpa = round((max_usd * 84) / 100_000, 1)
                return approx_lpa, f"Up to ${int(max_usd):,}/yr (~{approx_lpa} LPA)"

    return None, "Salary Undisclosed (Verify)"


def classify_location_tier(location: str, p1_keywords: list[str]) -> int:
    loc = (location or "").lower()
    if any(kw in loc for kw in p1_keywords):
        return 1
    return 2


def matches_target_role(title: str, profile: dict[str, Any]) -> bool:
    t = (title or "").lower()
    if any(bad in t for bad in profile.get("excluded_title_keywords", [])):
        return False
    return any(role in t for role in profile.get("target_roles", []))


def fetch_remotive() -> list[dict[str, Any]]:
    data = http_get_json("https://remotive.com/api/remote-jobs?category=software-dev&limit=100")
    jobs = []
    for item in data.get("jobs", []):
        jobs.append({
            "id": f"remotive:{item.get('id')}",
            "title": item.get("title", ""),
            "company": item.get("company_name", ""),
            "location": item.get("candidate_required_location") or "Remote",
            "url": item.get("url", ""),
            "salary_text": item.get("salary", ""),
            "description": strip_html(item.get("description", "")),
            "source": "Remotive",
        })
    return jobs


def fetch_arbeitnow() -> list[dict[str, Any]]:
    data = http_get_json("https://www.arbeitnow.com/api/job-board-api")
    jobs = []
    for item in data.get("data", []):
        loc = item.get("location", "")
        if item.get("remote") and "remote" not in loc.lower():
            loc = f"{loc} (Remote)".strip()
        jobs.append({
            "id": f"arbeitnow:{item.get('slug')}",
            "title": item.get("title", ""),
            "company": item.get("company_name", ""),
            "location": loc or "Unspecified",
            "url": item.get("url", ""),
            "salary_text": "",
            "description": strip_html(item.get("description", "")),
            "source": "Arbeitnow",
        })
    return jobs


def fetch_remoteok() -> list[dict[str, Any]]:
    data = http_get_json("https://remoteok.com/api")
    jobs = []
    for item in data:
        if not isinstance(item, dict) or not item.get("position"):
            continue
        tags = " ".join(item.get("tags") or [])
        jobs.append({
            "id": f"remoteok:{item.get('id')}",
            "title": item.get("position", ""),
            "company": item.get("company", ""),
            "location": item.get("location") or "Remote",
            "url": item.get("url", ""),
            "salary_min": item.get("salary_min"),
            "salary_max": item.get("salary_max"),
            "currency": "USD",
            "salary_text": "",
            "description": f"{tags} {strip_html(item.get('description', ''))}",
            "source": "RemoteOK",
        })
    return jobs


def fetch_himalayas() -> list[dict[str, Any]]:
    data = http_get_json("https://himalayas.app/jobs/api?limit=50")
    jobs = []
    for item in data.get("jobs", []):
        locs = item.get("locationRestrictions") or []
        loc_str = ", ".join(locs) if locs else "Remote (Worldwide)"
        if "remote" not in loc_str.lower():
            loc_str = f"Remote ({loc_str})"
        jobs.append({
            "id": f"himalayas:{item.get('guid') or item.get('applicationLink')}",
            "title": item.get("title", ""),
            "company": item.get("companyName", ""),
            "location": loc_str,
            "url": item.get("applicationLink") or item.get("guid", ""),
            "salary_min": item.get("minSalary"),
            "salary_max": item.get("maxSalary"),
            "currency": item.get("currency") or "USD",
            "salary_text": "",
            "description": strip_html(item.get("description", "")),
            "source": "Himalayas",
        })
    return jobs


def fetch_greenhouse_board(slug: str) -> list[dict[str, Any]]:
    data = http_get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    jobs = []
    for item in data.get("jobs", []):
        loc = (item.get("location") or {}).get("name", "")
        jobs.append({
            "id": f"greenhouse:{slug}:{item.get('id')}",
            "title": item.get("title", ""),
            "company": slug.capitalize(),
            "location": loc,
            "url": item.get("absolute_url", ""),
            "salary_text": "",
            "description": strip_html(item.get("content", "")),
            "source": f"Greenhouse ({slug})",
        })
    return jobs


def fetch_lever_board(slug: str) -> list[dict[str, Any]]:
    data = http_get_json(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    jobs = []
    for item in data:
        cats = item.get("categories") or {}
        loc = cats.get("location") or ""
        if item.get("workplaceType") == "remote" and "remote" not in loc.lower():
            loc = f"{loc} (Remote)".strip()
        jobs.append({
            "id": f"lever:{slug}:{item.get('id')}",
            "title": item.get("text", ""),
            "company": slug.capitalize(),
            "location": loc,
            "url": item.get("hostedUrl", ""),
            "salary_text": "",
            "description": strip_html(item.get("descriptionPlain") or item.get("description", "")),
            "source": f"Lever ({slug})",
        })
    return jobs


def fetch_ashby_board(slug: str) -> list[dict[str, Any]]:
    data = http_get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    jobs = []
    for item in data.get("jobs", []):
        loc = item.get("location") or ""
        if item.get("isRemote") and "remote" not in loc.lower():
            loc = f"{loc} (Remote)".strip()
        jobs.append({
            "id": f"ashby:{slug}:{item.get('id')}",
            "title": item.get("title", ""),
            "company": slug.capitalize(),
            "location": loc,
            "url": item.get("jobUrl", ""),
            "salary_text": "",
            "description": strip_html(item.get("descriptionPlain") or item.get("descriptionHtml", "")),
            "source": f"Ashby ({slug})",
        })
    return jobs


def fetch_adzuna(country: str, app_id: str, app_key: str) -> list[dict[str, Any]]:
    queries = ["react developer", "frontend developer", "fullstack developer", "mern developer"]
    jobs: list[dict[str, Any]] = []
    for q in queries:
        params = urllib.parse.urlencode({
            "app_id": app_id,
            "app_key": app_key,
            "results_per_page": 25,
            "what": q,
            "sort_by": "date",
        })
        url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/1?{params}"
        data = http_get_json(url)
        for item in data.get("results", []):
            jobs.append({
                "id": f"adzuna:{item.get('id')}",
                "title": item.get("title", ""),
                "company": (item.get("company") or {}).get("display_name", ""),
                "location": (item.get("location") or {}).get("display_name", ""),
                "url": item.get("redirect_url", ""),
                "salary_min": item.get("salary_min"),
                "salary_max": item.get("salary_max"),
                "currency": "INR" if country == "in" else "",
                "salary_text": "",
                "description": strip_html(item.get("description", "")),
                "source": "Adzuna",
            })
    return jobs


def collect_all_jobs(sources: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    collected: list[dict[str, Any]] = []
    errors: list[str] = []
    feeds = sources.get("public_feeds", {})

    fetchers: list[tuple[str, Any]] = []
    if feeds.get("remotive"):
        fetchers.append(("Remotive", fetch_remotive))
    if feeds.get("arbeitnow"):
        fetchers.append(("Arbeitnow", fetch_arbeitnow))
    if feeds.get("remoteok"):
        fetchers.append(("RemoteOK", fetch_remoteok))
    if feeds.get("himalayas"):
        fetchers.append(("Himalayas", fetch_himalayas))
    for slug in sources.get("greenhouse_boards", []):
        fetchers.append((f"Greenhouse:{slug}", lambda s=slug: fetch_greenhouse_board(s)))
    for slug in sources.get("lever_boards", []):
        fetchers.append((f"Lever:{slug}", lambda s=slug: fetch_lever_board(s)))
    for slug in sources.get("ashby_boards", []):
        fetchers.append((f"Ashby:{slug}", lambda s=slug: fetch_ashby_board(s)))

    adz_id = os.environ.get("ADZUNA_APP_ID", "").strip()
    adz_key = os.environ.get("ADZUNA_APP_KEY", "").strip()
    if adz_id and adz_key:
        country = sources.get("adzuna_country", "in")
        fetchers.append(("Adzuna", lambda: fetch_adzuna(country, adz_id, adz_key)))

    for name, fn in fetchers:
        try:
            collected.extend(fn())
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            errors.append(f"{name}: {exc}")

    return collected, errors


def evaluate_jobs(
    raw_jobs: list[dict[str, Any]],
    profile: dict[str, Any],
    seen_ids: set[str],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    candidate_skills = set(profile.get("candidate_skills", {}).keys())
    min_lpa = float(profile.get("min_salary_lpa", 12))
    min_match = int(profile.get("min_skill_match_pct", 50))
    p1_locs = [s.lower() for s in profile.get("priority_1_locations", [])]

    stats = {
        "total_fetched": len(raw_jobs),
        "skipped_seen": 0,
        "skipped_role": 0,
        "skipped_salary": 0,
        "skipped_skill_match": 0,
    }
    shortlisted: list[dict[str, Any]] = []
    batch_seen = set(seen_ids)

    for job in raw_jobs:
        jid = str(job.get("id") or job.get("url"))
        if not jid or jid in batch_seen:
            stats["skipped_seen"] += 1
            continue
        batch_seen.add(jid)

        title = job.get("title", "")
        if not matches_target_role(title, profile):
            stats["skipped_role"] += 1
            continue

        combined_text = f"{title} {job.get('salary_text', '')} {job.get('description', '')}"
        max_lpa, salary_label = parse_salary_lpa(
            combined_text,
            salary_min=job.get("salary_min"),
            salary_max=job.get("salary_max"),
            currency=job.get("currency", ""),
        )
        if max_lpa is not None and max_lpa < min_lpa:
            stats["skipped_salary"] += 1
            continue

        pct, matched, missing = compute_skill_match(combined_text, candidate_skills)
        if pct < min_match:
            stats["skipped_skill_match"] += 1
            continue

        tier = classify_location_tier(job.get("location", ""), p1_locs)
        shortlisted.append({
            "id": jid,
            "title": title,
            "company": job.get("company", ""),
            "location": job.get("location", "") or "Unspecified",
            "tier": tier,
            "salary_label": salary_label,
            "match_pct": pct,
            "matched_skills": matched,
            "missing_skills": missing,
            "url": job.get("url", ""),
            "source": job.get("source", ""),
        })

    shortlisted.sort(key=lambda x: (x["tier"], -x["match_pct"], x["company"].lower()))
    return shortlisted, stats


def build_markdown_report(shortlisted: list[dict[str, Any]], stats: dict[str, int], errors: list[str], date_str: str) -> str:
    t1 = [j for j in shortlisted if j["tier"] == 1]
    t2 = [j for j in shortlisted if j["tier"] == 2]
    lines = [
        f"# Daily Cloud Job Shortlist — {date_str}",
        "",
        "## Summary",
        f"- **Fetched:** {stats['total_fetched']}",
        f"- **Shortlisted (≥ 50% skill match, ≥ 12 LPA or undisclosed):** {len(shortlisted)} (Tier 1 Pune/Remote: {len(t1)} | Tier 2 Other: {len(t2)})",
        f"- **Filtered out:** Duplicates={stats['skipped_seen']}, Role={stats['skipped_role']}, Salary={stats['skipped_salary']}, Skill<50%={stats['skipped_skill_match']}",
        "",
    ]

    def append_section(heading: str, items: list[dict[str, Any]]) -> None:
        lines.append(f"## {heading}")
        if not items:
            lines.append("_No new matching roles in this tier today._")
            lines.append("")
            return
        for idx, job in enumerate(items, 1):
            matched_str = ", ".join(job["matched_skills"])
            missing_str = ", ".join(job["missing_skills"]) or "None"
            lines.extend([
                f"### {idx}. {job['title']} — {job['company']}",
                f"- **Location:** {job['location']} ({job['source']})",
                f"- **Salary:** {job['salary_label']}",
                f"- **Skill Match:** {job['match_pct']}% (Matched: {matched_str} | Gaps: {missing_str})",
                f"- **Apply Link:** {job['url']}",
                "",
            ])

    append_section("Priority 1 — Pune & Remote", t1)
    append_section("Priority 2 — Other Locations", t2)

    if errors:
        lines.append("## Source Notes")
        for err in errors:
            lines.append(f"- {err}")
        lines.append("")

    return "\n".join(lines)


def send_telegram(shortlisted: list[dict[str, Any]], date_str: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False

    top = shortlisted[:15]
    lines = [f"Daily Job Digest ({date_str}) — {len(shortlisted)} matched roles (showing top {len(top)}):"]
    for i, job in enumerate(top, 1):
        tier_tag = "P1" if job["tier"] == 1 else "P2"
        lines.append(
            f"{i}. [{tier_tag} | {job['match_pct']}%] {job['title']} @ {job['company']} ({job['location']}, {job['salary_label']})\n{job['url']}"
        )
    text = "\n\n".join(lines)[:4000]
    payload = urllib.parse.urlencode({"chat_id": chat_id, "text": text, "disable_web_page_preview": "true"}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=payload, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.status == 200


def send_email(markdown_report: str, count: int, date_str: str) -> bool:
    host = os.environ.get("SMTP_HOST", "").strip()
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASS", "").strip()
    recipient = os.environ.get("NOTIFY_EMAIL", "").strip()
    port = int(os.environ.get("SMTP_PORT", "587") or "587")
    if not (host and user and password and recipient):
        return False

    msg = EmailMessage()
    msg["Subject"] = f"Daily Job Digest ({date_str}): {count} Matched Roles (12+ LPA / >=50% Match)"
    msg["From"] = user
    msg["To"] = recipient
    msg.set_content(markdown_report)

    with smtplib.SMTP(host, port, timeout=25) as server:
        server.starttls()
        server.login(user, password)
        server.send_message(msg)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Run daily cloud job discovery and matching.")
    parser.add_argument("--dry-run", action="store_true", help="Run without modifying seen-jobs.json or sending alerts.")
    parser.add_argument("--max-report-jobs", type=int, default=40, help="Max jobs to include in daily markdown file.")
    args = parser.parse_args()

    profile = load_json(BASE_DIR / "profile.json")
    sources = load_json(BASE_DIR / "sources.json")
    seen_path = BASE_DIR / "seen-jobs.json"
    seen_data = load_json(seen_path, {"seen_ids": [], "last_run_utc": None})
    seen_ids = set(seen_data.get("seen_ids", []))

    raw_jobs, errors = collect_all_jobs(sources)
    shortlisted, stats = evaluate_jobs(raw_jobs, profile, seen_ids)

    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    report = build_markdown_report(shortlisted[: args.max_report_jobs], stats, errors, date_str)

    if args.dry_run:
        print(report)
        return 0

    out_path = BASE_DIR / "daily-shortlists" / f"{date_str}.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")

    # Persist all evaluated new IDs (shortlisted or filtered) so tomorrow doesn't repeat today's batch
    updated_seen = list(seen_ids | {str(j.get("id") or j.get("url")) for j in raw_jobs if j.get("id") or j.get("url")})
    save_json(seen_path, {
        "seen_ids": updated_seen[-10000:],
        "last_run_utc": datetime.now(timezone.utc).isoformat(),
    })

    if shortlisted:
        tg_sent = send_telegram(shortlisted, date_str)
        mail_sent = send_email(report, len(shortlisted), date_str)
        print(f"Shortlisted {len(shortlisted)} jobs. Telegram={tg_sent}, Email={mail_sent}")
    else:
        print("No new matching jobs found today.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
