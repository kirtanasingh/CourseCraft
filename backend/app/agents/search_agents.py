"""
A11 — Research paper agent    (Unified search service + OpenAlex/Crossref/arXiv/S2 fallback)
A12 — Industry mapper         (Unified search service + verified cache/OpenAlex fallback)
A13 — MOOC/VAC agent          (Unified search service + cached/OCW/NPTEL fallback)
A14 — Guest speaker finder    (Unified search service + verified cache/OpenAlex fallback)
A15 — Competition finder      (Unified search service + SIH/Kaggle/Unstop fallback)

Each agent builds a query from the course topic/keywords, calls search_web (which enforces
per-run caps, 30-day disk cache, and circuit-breaker fallbacks), then distills compact
results into the structured fields AAPContext expects without ever crashing the pipeline.
"""

import json

from app.agents.base import BaseAgent
from app.core.config import settings

MODEL = settings.GROQ_MODEL


def _course_topic(context) -> str:
    kw = context.parsed_syllabus.keywords if context.parsed_syllabus else []
    kw_str = ", ".join(str(k) for k in (kw or [])[:5] if str(k).strip())
    return f"{context.course.course_name} ({kw_str})" if kw_str else context.course.course_name


def _compact_search_results(raw: list[dict]) -> list[dict]:
    """Keep only title, url, and a concise snippet so prompts stay lean and fast
    without dropping real URLs or factual grounding."""
    compact = []
    for item in raw[:6]:
        if not isinstance(item, dict):
            continue
        snippet = str(item.get("content") or item.get("snippet") or "").strip()
        if len(snippet) > 260:
            snippet = snippet[:260] + "..."
        compact.append({
            "title": str(item.get("title") or "").strip(),
            "url": str(item.get("url") or "").strip(),
            "authors": str(item.get("authors") or "").strip(),
            "snippet": snippet,
            "source": str(item.get("source") or "").strip(),
        })
    return compact


class ResearchPaperAgent(BaseAgent):
    """A11 — depends on: parsed_syllabus.keywords"""

    name = "A11_ResearchPaper"
    model = MODEL

    def run(self, context):
        topic = _course_topic(context)
        raw = _compact_search_results(
            self.call_search(f"recent research papers {topic}", max_results=6, category="papers")
        )
        if not raw:
            context.research_papers = []
            return context

        try:
            result = self.call_llm(
                system_prompt=(
                    "From these search results, extract up to 6 relevant academic "
                    "research papers. Return JSON: {\"papers\": [{\"title\": string, "
                    "\"authors\": string, \"url\": string, \"relevance\": string}, ...]}. "
                    "Skip results that aren't actual papers (blog posts, product pages)."
                ),
                user_prompt=json.dumps(raw),
            )
            context.research_papers = result.get("papers") or []
        except Exception:
            context.research_papers = [
                {
                    "title": r["title"],
                    "authors": r.get("authors") or "--",
                    "url": r["url"],
                    "relevance": r.get("snippet") or r.get("source") or "Verified academic source",
                }
                for r in raw
                if r.get("title") and r.get("url")
            ][:6]
        return context


class IndustryMapperAgent(BaseAgent):
    """A12 — depends on: parsed_syllabus.keywords, course_outcomes"""

    name = "A12_IndustryMapper"
    model = MODEL

    def run(self, context):
        topic = _course_topic(context)
        raw = _compact_search_results(
            self.call_search(f"industry applications use cases {topic}", max_results=6, category="industry")
        )
        if not raw:
            context.industry_map = []
            return context

        co_ids = [co.co_id for co in (context.course_outcomes or [])]
        try:
            result = self.call_llm(
                system_prompt=(
                    "From these search results, extract up to 6 real industry "
                    "applications of this course's topics. Return JSON: {\"mappings\": "
                    "[{\"company_or_domain\": string, \"application\": string, \"co_tags\": "
                    "[str,...]}, ...]}. If a CO can't be confidently tagged, use an empty list."
                ),
                user_prompt=json.dumps({"search_results": raw, "course_outcomes": co_ids}),
            )
            context.industry_map = result.get("mappings") or []
        except Exception:
            context.industry_map = [
                {
                    "company_or_domain": r["title"][:80],
                    "application": r.get("snippet") or f"Applied {context.course.course_name}",
                    "co_tags": co_ids[:1],
                }
                for r in raw
                if r.get("title")
            ][:5]
        return context


class MOOCAgent(BaseAgent):
    """A13 — depends on: parsed_syllabus.keywords"""

    name = "A13_MOOC"
    model = MODEL

    def run(self, context):
        topic = _course_topic(context)
        raw = _compact_search_results(
            self.call_search(f"MOOC course NPTEL Coursera edX {topic}", max_results=6, category="moocs")
        )
        if not raw:
            context.mooc_recommendations = []
            return context

        try:
            result = self.call_llm(
                system_prompt=(
                    "From these search results, extract up to 6 relevant MOOC/online "
                    "courses or value-added courses (VACs). Return JSON: {\"moocs\": "
                    "[{\"title\": string, \"platform\": string, \"url\": string}, ...]}."
                ),
                user_prompt=json.dumps(raw),
            )
            context.mooc_recommendations = result.get("moocs") or []
        except Exception:
            context.mooc_recommendations = [
                {
                    "title": r["title"],
                    "platform": r.get("source") or "Online Course",
                    "url": r["url"],
                }
                for r in raw
                if r.get("title") and r.get("url")
            ][:6]
        return context


class GuestSpeakerAgent(BaseAgent):
    """A14 — depends on: parsed_syllabus.keywords"""

    name = "A14_GuestSpeaker"
    model = MODEL

    def run(self, context):
        topic = _course_topic(context)
        raw = _compact_search_results(
            self.call_search(f"industry expert speaker {topic} conference talk", max_results=6, category="speakers")
        )
        if not raw:
            context.guest_speakers = []
            return context

        try:
            result = self.call_llm(
                system_prompt=(
                    "From these search results, extract up to 5 plausible guest speaker "
                    "leads (people who publicly speak/write on this topic). Return JSON: "
                    "{\"speakers\": [{\"name\": string, \"affiliation\": string, "
                    "\"reference_url\": string}, ...]}. If results are too thin to name "
                    "real people confidently, return fewer entries rather than guessing."
                ),
                user_prompt=json.dumps(raw),
            )
            context.guest_speakers = result.get("speakers") or []
        except Exception:
            out = []
            for r in raw[:5]:
                t = r.get("title") or ""
                if "(" in t and ")" in t:
                    nm, aff = t.split("(", 1)
                    out.append({"name": nm.strip(), "affiliation": aff.rstrip(") ").strip(), "reference_url": r["url"]})
            context.guest_speakers = out
        return context


class CompetitionFinderAgent(BaseAgent):
    """A15 — depends on: parsed_syllabus.keywords"""

    name = "A15_CompetitionFinder"
    model = MODEL

    def run(self, context):
        topic = _course_topic(context)
        raw = _compact_search_results(
            self.call_search(f"student competition hackathon {topic}", max_results=6, category="competitions")
        )
        if not raw:
            context.competitions = []
            return context

        try:
            result = self.call_llm(
                system_prompt=(
                    "From these search results, extract up to 6 relevant student "
                    "competitions/hackathons. Return JSON: {\"competitions\": "
                    "[{\"name\": string, \"organizer\": string, \"url\": string}, ...]}."
                ),
                user_prompt=json.dumps(raw),
            )
            context.competitions = result.get("competitions") or []
        except Exception:
            context.competitions = [
                {
                    "name": r["title"],
                    "organizer": r.get("source") or "--",
                    "url": r["url"],
                }
                for r in raw
                if r.get("title") and r.get("url")
            ][:6]
        return context
