import os, re, json, time
import csv
from datetime import datetime
from dataclasses import dataclass
from typing import List, Dict, Any
import requests
from ddgs import DDGS

# ----------------- Models -----------------
@dataclass
class Candidate:
    name: str
    url: str
    snippet: str = ""
    score: int = 0
    why: str = ""

# ----------------- Helpers -----------------
def clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())

def clean_ddg_title(title: str) -> str:
    """
    DDG sometimes returns concatenated titles like:
    'A - LinkedInB - LinkedInC - LinkedIn'
    We'll keep only the first chunk up to the first ' - LinkedIn'.
    """
    t = clean(title)
    m = re.search(r"(.*? - LinkedIn)", t)
    return m.group(1) if m else t

def require_env(name: str) -> str:
    v = os.getenv(name)
    if not v:
        raise RuntimeError(f"Missing {name}. Run: export {name}=\"...\"")
    return v

# ----------------- Search -----------------
def web_search(query: str, limit: int = 8) -> List[Candidate]:
    out: List[Candidate] = []
    with DDGS() as ddgs:
        for r in ddgs.text(query, max_results=limit):
            title = clean_ddg_title(r.get("title") or "")
            url = clean(r.get("href") or r.get("url") or "")
            snippet = clean(r.get("body") or r.get("snippet") or "")
            if url:
                out.append(Candidate(name=title or "Unknown", url=url, snippet=snippet))
    return out

# ----------------- OpenAI Ranking -----------------
def openai_rank(prompt: str, candidates: List[Candidate], top_n: int = 10) -> List[Candidate]:
    api_key = require_env("OPENAI_API_KEY")

    # Keep payload small (faster + less $)
    items = [{"url": c.url, "name": c.name, "snippet": c.snippet[:240]} for c in candidates]

    system = (
        "You are an expert technical recruiter. "
        "Score candidates 0-100 for fit. Return STRICT JSON array only. "
        "Each item: {url, score, why}. No extra text."
    )

    user = {
        "prompt": prompt,
        "candidates": items
    }

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": "gpt-4.1-mini",
        "input": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user)}
        ]
    }

    # Basic retry for 429s (rate limiting)
    last_text = ""
    for attempt in range(6):
        r = requests.post("https://api.openai.com/v1/responses", headers=headers, json=payload, timeout=60)
        if r.status_code == 429:
            wait = 2 ** attempt
            print(f"OpenAI 429 rate limit. Sleeping {wait}s...")
            time.sleep(wait)
            continue

        print("OpenAI status:", r.status_code)
        last_text = r.text
        r.raise_for_status()
        data = r.json()
        break
    else:
        raise RuntimeError(f"OpenAI kept returning 429s. Last response: {last_text[:500]}")

    # Extract output_text
    text_out = ""
    for item in data.get("output", []):
        for c in item.get("content", []):
            if c.get("type") == "output_text":
                text_out += c.get("text", "")

    ranked = json.loads(text_out)

    # Map back to candidates
    by_url = {c.url: c for c in candidates}
    final: List[Candidate] = []
    for it in ranked:
        url = it.get("url", "")
        if url in by_url:
            c = by_url[url]
            c.score = int(it.get("score", 0))
            c.why = clean(it.get("why", ""))
            final.append(c)

    final.sort(key=lambda x: x.score, reverse=True)
    return final[:top_n]
def expand_roles(roles):
   expansions = []

   variations = [
       "Senior {}",
       "{} Engineer",
       "Lead {}",
       "{} Specialist"
   ]

   replacements = {
       "Data Scientist": ["Machine Learning Engineer", "Applied Scientist", "AI Engineer"],
       "Machine Learning Engineer": ["ML Engineer", "AI Engineer", "Applied Scientist"],
       "AI Engineer": ["Machine Learning Engineer", "ML Engineer"]
   }

   for role in roles:
       expansions.append(role)

       for template in variations:
           expansions.append(template.format(role))

       if role in replacements:
           expansions.extend(replacements[role])

   return list(set(expansions))

# ----------------- Run -----------------
def run_search(
    job_title,
    primary_skills,
    secondary_skills,
    location,
    target_companies,
    exclude_companies,
    max_results=10
):
    primary = [s.strip() for s in primary_skills.split(",") if s.strip()]
    secondary = [s.strip() for s in secondary_skills.split(",") if s.strip()]
    companies = [c.strip() for c in target_companies.split(",") if c.strip()]
    exclude = [c.strip() for c in exclude_companies.split(",") if c.strip()]

    all_skills = primary + secondary

    title_block = f'"{job_title}"' if job_title else ""
    skills_block = " ".join([f'"{skill}"' for skill in all_skills])
    location_block = f'"{location}"' if location else ""
    company_block = " ".join([f'"{company}"' for company in companies])
    exclude_block = " ".join([f'-"{company}"' for company in exclude])

    queries = []
    queries.append(f'site:linkedin.com/in {title_block} {skills_block} {location_block} -jobs -hiring -careers')

    queries.append(f'site:github.com {skills_block} {location_block}')

    queries.append(f'site:stackoverflow.com/users {skills_block} {location_block}')

    results = []
    for q in queries:
        results.extend(web_search(q, limit=max_results))

    dedup = {}
    for c in results:
        if c.url not in dedup:
            dedup[c.url] = c

    results = list(dedup.values())

    prompt = f"Rank these candidates for {job_title} in {location}. Prefer skills: {', '.join(all_skills)}."
    ranked = openai_rank(prompt, results, top_n=max_results)

    return [
        {
            "Rank": i,
            "Score": c.score,
            "Name": c.name,
            "URL": c.url,
            "Why": c.why,
        }
        for i, c in enumerate(ranked, 1)
    ]

    ranked = openai_rank(prompt, results, top_n=10)

    print("\n=== TOP RANKED ===\n")
    for i, c in enumerate(ranked, 1):
        print(f"{i}. score={c.score}  {c.name}")
        print(f"   {c.url}")
        if c.why:
            print(f"   Why: {c.why}")
        print()  

    filename = f"candidates_{datetime.now().strftime('%Y_%m_%d_%H%M')}.csv"

    with open(filename, "w", newline="", encoding="utf-8") as f:
       writer = csv.writer(f)
       writer.writerow(["Rank","Score","Name","URL","Why"])

       for i, c in enumerate(ranked, 1):
           writer.writerow([i, c.score, c.name, c.url, c.why])

       print(f"\nSaved results to {filename}")    

if __name__ == "__main__":
    run()

def run_search(
    job_title,
    primary_skills,
    secondary_skills,
    location,
    target_companies,
    exclude_companies,
    max_results=10
):
    primary = [s.strip() for s in primary_skills.split(",") if s.strip()]
    secondary = [s.strip() for s in secondary_skills.split(",") if s.strip()]
    companies = [c.strip() for c in target_companies.split(",") if c.strip()]
    exclude = [c.strip() for c in exclude_companies.split(",") if c.strip()]

    all_skills = primary + secondary

    query_parts = []

    if job_title:
        query_parts.append(f'"{job_title}"')

    for skill in all_skills:
        query_parts.append(f'"{skill}"')

    if location:
        query_parts.append(f'"{location}"')

    for company in companies:
        query_parts.append(f'"{company}"')

    for company in exclude:
        query_parts.append(f'-"{company}"')

    query = f'(site:linkedin.com/in OR site:github.com OR site:stackoverflow.com/users) {" ".join(query_parts)} -jobs -hiring -careers -salary -courses'

    results = web_search(query, limit=max_results)

    prompt = f"Rank these candidates for {job_title} in {location}. Prefer skills: {', '.join(all_skills)}."
    ranked = openai_rank(prompt, results, top_n=max_results)

    return [
        {
            "Rank": i,
            "Score": c.score,
            "Name": c.name,
            "URL": c.url,
            "Why": c.why,
        }
        for i, c in enumerate(ranked, 1)
    ]
