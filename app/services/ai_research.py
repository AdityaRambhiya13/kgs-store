"""Verified Academic Research & Data-Backed Growth Consultant Engine.

Sources (both free, public, no API key required):
- OpenAlex API (peer-reviewed papers, DOIs, citations, open-access links, abstracts)
- arXiv Atom API (recent preprints, abstracts, IDs)

Zero-hallucination rule: Every paper returned includes its REAL verified title, authors,
year, URL/DOI, and abstract directly from the scholarly API.
"""
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import requests

from database import get_all_customers, get_all_orders, get_all_products, get_analytics_summary
from db_ai_agent import create_growth_experiment, list_growth_experiments

IST = timezone(timedelta(hours=5, minutes=30))
HTTP_TIMEOUT = 12


def reconstruct_openalex_abstract(inverted_index: Optional[dict]) -> str:
    """Reconstruct readable plain-text abstract from OpenAlex `abstract_inverted_index`."""
    if not isinstance(inverted_index, dict) or not inverted_index:
        return ""
    pos_map: Dict[int, str] = {}
    for word, positions in inverted_index.items():
        if isinstance(positions, list):
            for pos in positions:
                if isinstance(pos, int):
                    pos_map[pos] = str(word)
    if not pos_map:
        return ""
    ordered = [pos_map[i] for i in sorted(pos_map.keys())]
    return " ".join(ordered)[:1800]


def search_research_papers(query: str, max_results: int = 5, source: str = "openalex") -> dict:
    """Search verified scholarly papers via OpenAlex (default) or arXiv."""
    q = str(query or "").strip()
    if not q:
        return {"error": "Provide a research topic query."}
    limit = max(1, min(int(max_results or 5), 10))
    src = str(source or "openalex").strip().lower()

    if src == "arxiv":
        return _search_arxiv(q, limit)
    return _search_openalex(q, limit)


def _search_openalex(query: str, limit: int) -> dict:
    try:
        resp = requests.get(
            "https://api.openalex.org/works",
            params={
                "search": query,
                "per-page": limit,
                "sort": "cited_by_count:desc",
                "mailto": "research@ketanstores.in",
            },
            timeout=HTTP_TIMEOUT,
        )
        if not resp.ok:
            return {"error": f"OpenAlex HTTP {resp.status_code}"}
        data = resp.json()
        papers = []
        for w in data.get("results") or []:
            authors = [
                (a.get("author") or {}).get("display_name", "")
                for a in (w.get("authorships") or [])[:4]
                if (a.get("author") or {}).get("display_name")
            ]
            oa = w.get("open_access") or {}
            venue = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
            papers.append({
                "source": "openalex",
                "id": str(w.get("id") or "").rsplit("/", 1)[-1],
                "title": w.get("title") or "Untitled",
                "authors": authors,
                "year": w.get("publication_year"),
                "cited_by_count": int(w.get("cited_by_count") or 0),
                "venue": venue,
                "doi": w.get("doi") or "",
                "open_access_url": oa.get("oa_url") or "",
                "is_open_access": bool(oa.get("is_oa")),
                "abstract": reconstruct_openalex_abstract(w.get("abstract_inverted_index")),
            })
        return {"source": "openalex", "query": query, "count": len(papers), "papers": papers}
    except Exception as exc:
        return {"error": f"OpenAlex search failed: {exc}"}


def parse_arxiv_atom(xml_text: str) -> List[dict]:
    """Parse arXiv Atom XML response into clean paper dicts."""
    ns = {"a": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(xml_text)
    papers = []
    for entry in root.findall("a:entry", ns):
        raw_id = (entry.findtext("a:id", default="", namespaces=ns) or "").strip()
        title = " ".join((entry.findtext("a:title", default="", namespaces=ns) or "").split())
        summary = " ".join((entry.findtext("a:summary", default="", namespaces=ns) or "").split())[:1800]
        published = (entry.findtext("a:published", default="", namespaces=ns) or "")[:10]
        authors = [
            (a.findtext("a:name", default="", namespaces=ns) or "").strip()
            for a in entry.findall("a:author", ns)[:4]
        ]
        papers.append({
            "source": "arxiv",
            "id": raw_id.rsplit("/", 1)[-1] if raw_id else "",
            "title": title,
            "authors": [a for a in authors if a],
            "year": int(published[:4]) if published[:4].isdigit() else None,
            "published": published,
            "url": raw_id,
            "abstract": summary,
        })
    return papers


def _search_arxiv(query: str, limit: int) -> dict:
    try:
        resp = requests.get(
            "https://export.arxiv.org/api/query",
            params={
                "search_query": f"all:{query}",
                "start": 0,
                "max_results": limit,
                "sortBy": "relevance",
            },
            timeout=HTTP_TIMEOUT,
        )
        if not resp.ok:
            return {"error": f"arXiv HTTP {resp.status_code}"}
        papers = parse_arxiv_atom(resp.text)
        return {"source": "arxiv", "query": query, "count": len(papers), "papers": papers}
    except Exception as exc:
        return {"error": f"arXiv search failed: {exc}"}


def fetch_paper_details(identifier: str, source: str = "openalex") -> dict:
    """Fetch full verified metadata & abstract for a single OpenAlex ID/DOI or arXiv ID."""
    ident = str(identifier or "").strip()
    if not ident:
        return {"error": "Provide an OpenAlex ID (e.g. W2741809807), DOI URL, or arXiv ID."}
    src = str(source or "openalex").strip().lower()
    try:
        if src == "arxiv" or (ident[0:2].isdigit() and "." in ident):
            resp = requests.get(
                "https://export.arxiv.org/api/query",
                params={"id_list": ident},
                timeout=HTTP_TIMEOUT,
            )
            if not resp.ok:
                return {"error": f"arXiv HTTP {resp.status_code}"}
            items = parse_arxiv_atom(resp.text)
            return items[0] if items else {"error": f"arXiv paper {ident} not found."}

        if not re.fullmatch(r"(W\d+|https?://doi\.org/\S+)", ident, re.IGNORECASE):
            return {"error": "Invalid OpenAlex ID or DOI URL format."}
        url = f"https://api.openalex.org/works/{ident}"
        resp = requests.get(url, params={"mailto": "research@ketanstores.in"}, timeout=HTTP_TIMEOUT)
        if not resp.ok:
            return {"error": f"OpenAlex HTTP {resp.status_code}"}
        w = resp.json()
        return {
            "source": "openalex",
            "id": str(w.get("id") or "").rsplit("/", 1)[-1],
            "title": w.get("title") or "Untitled",
            "year": w.get("publication_year"),
            "cited_by_count": int(w.get("cited_by_count") or 0),
            "doi": w.get("doi") or "",
            "open_access_url": (w.get("open_access") or {}).get("oa_url") or "",
            "abstract": reconstruct_openalex_abstract(w.get("abstract_inverted_index")),
            "concepts": [c.get("display_name") for c in (w.get("concepts") or [])[:8] if c.get("display_name")],
            "referenced_works_count": len(w.get("referenced_works") or []),
        }
    except Exception as exc:
        return {"error": f"Paper lookup failed: {exc}"}


def get_growth_diagnostics(days: int = 30) -> dict:
    """Compute actionable store traffic/conversion/retention diagnostics from Postgres."""
    safe_days = max(7, min(int(days or 30), 365))
    summary = get_analytics_summary(days=safe_days)
    orders = get_all_orders()
    products = get_all_products()
    customers = get_all_customers()

    hour_counts: Counter = Counter()
    ordered_categories: Counter = Counter()
    cat_by_prod = {int(p["id"]): (p.get("category") or "Other") for p in products}
    cutoff = datetime.now(IST) - timedelta(days=safe_days)

    for o in orders:
        if str(o.get("status") or "").lower() == "cancelled":
            continue
        raw_ts = str(o.get("timestamp") or "")
        try:
            dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=IST)
            dt_ist = dt.astimezone(IST)
            if dt_ist < cutoff:
                continue
            hour_counts[dt_ist.hour] += 1
        except Exception:
            continue
        raw_items = o.get("items")
        if raw_items is None:
            raw_items = o.get("items_json") or []
        if isinstance(raw_items, str):
            try:
                items = json.loads(raw_items)
            except Exception:
                items = []
        elif isinstance(raw_items, list):
            items = raw_items
        else:
            items = []
        for item in items:
            if not isinstance(item, dict):
                continue
            pid = item.get("product_id") or item.get("id")
            if pid is None:
                continue
            try:
                pid_int = int(pid)
            except (TypeError, ValueError):
                continue
            if pid_int in cat_by_prod:
                try:
                    qty = max(1, int(float(item.get("quantity") or 1)))
                except (TypeError, ValueError):
                    qty = 1
                ordered_categories[cat_by_prod[pid_int]] += qty

    all_cats = sorted({p.get("category") or "Other" for p in products if p.get("is_visible", True)})
    zero_order_cats = [c for c in all_cats if ordered_categories.get(c, 0) == 0]
    oos_items = [p.get("name") for p in products if not p.get("in_stock", True) and p.get("is_visible", True)]

    total_cust = len(customers)
    verified_phones = sum(1 for c in customers if c.get("phone_verified"))
    wa_opt_in = sum(1 for c in customers if c.get("whatsapp_opt_in", True) and not str(c.get("phone") or "").startswith("email_"))

    unique_c = summary.get("customers", {}).get("unique", 0) or 0
    repeat_c = summary.get("customers", {}).get("repeat", 0) or 0
    repeat_rate_pct = round((repeat_c / unique_c) * 100, 1) if unique_c else 0.0

    peak_hours = [f"{h:02d}:00 ({cnt} orders)" for h, cnt in hour_counts.most_common(3)]

    return {
        "period_days": safe_days,
        "revenue_rs": summary.get("total_revenue", 0),
        "valid_orders": summary.get("valid_orders", 0),
        "aov_rs": summary.get("aov", 0),
        "repeat_rate_pct": repeat_rate_pct,
        "peak_order_hours_ist": peak_hours,
        "customer_funnel": {
            "total_registered": total_cust,
            "verified_phones": verified_phones,
            "whatsapp_reachable": wa_opt_in,
        },
        "out_of_stock_visible_count": len(oos_items),
        "out_of_stock_sample": oos_items[:10],
        "zero_order_categories": zero_order_cats[:10],
        "existing_experiments": list_growth_experiments(limit=10),
    }


def log_growth_experiment(
    title: str,
    hypothesis: str,
    metric_name: str,
    baseline_value: str = "",
    target_value: str = "",
    source_citation: str = "",
) -> dict:
    """Save a data-backed growth experiment (optionally citing a verified DOI/paper)."""
    if not title or not hypothesis or not metric_name:
        return {"error": "title, hypothesis, and metric_name are required."}
    exp = create_growth_experiment(
        title=title,
        hypothesis=hypothesis,
        metric_name=metric_name,
        baseline_value=baseline_value,
        target_value=target_value,
        source_citation=source_citation,
    )
    return {"saved": True, "experiment": exp}
