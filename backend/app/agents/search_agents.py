"""
A11 — Research paper agent    (Tavily search)
A12 — Industry mapper         (Tavily search)
A13 — MOOC/VAC agent          (Tavily search)
A14 — Guest speaker finder    (Tavily search)
A15 — Competition finder      (Tavily search)

Each agent builds a query from the course topic/keywords, calls Tavily, then
asks a small LLM pass to distill compact search results into the structured
fields AAPContext expects.
"""

import json

from app.agents.base import BaseAgent
from app.core.config import settings

MODEL = settings.GROQ_MODEL


def _course_topic(context) -> str:
    kw = context.parsed_syllabus.keywords if context.parsed_syllabus else []
    return f"{context.course.course_name} ({', '.join(kw[:5])})"


def _compact_search_results(raw: list[dict]) -> list[dict]:
    """Keep only title, url, and a concise snippet so prompts stay lean and fast
    without dropping real URLs or factual grounding."""
    compact = []
    for item in raw[:6]:
        if not isinstance(item, dict):
            continue
        snippet = str(item.get("content") or "").strip()
        if len(snippet) > 260:
            snippet = snippet[:260] + "..."
        compact.append({
            "title": str(item.get("title") or "").strip(),
            "url": str(item.get("url") or "").strip(),
            "snippet": snippet,
        })
    return compact


class ResearchPaperAgent(BaseAgent):
    """A11 — depends on: parsed_syllabus.keywords"""

    name = "A11_ResearchPaper"
    model = MODEL

    def run(self, context):
        topic = _course_topic(context)
        raw = _compact_search_results(self.call_search(f"recent research papers {topic}", max_results=6))

        result = self.call_llm(
            system_prompt=(
                "From these search results, extract up to 6 relevant academic "
                "research papers. Return JSON: {\"papers\": [{\"title\": string, "
                "\"authors\": string, \"url\": string, \"relevance\": string}, ...]}. "
                "Skip results that aren't actual papers (blog posts, product pages)."
            ),
            user_prompt=json.dumps(raw),
        )
        context.research_papers = result["papers"]
        return context


class IndustryMapperAgent(BaseAgent):
    """A12 — depends on: parsed_syllabus.keywords, course_outcomes"""

    name = "A12_IndustryMapper"
    model = MODEL

    def run(self, context):
        topic = _course_topic(context)
        raw = _compact_search_results(self.call_search(f"industry applications use cases {topic}", max_results=6))

        result = self.call_llm(
            system_prompt=(
                "From these search results, extract up to 6 real industry "
                "applications of this course's topics. Return JSON: {\"mappings\": "
                "[{\"company_or_domain\": string, \"application\": string, \"co_tags\": "
                "[str,...]}, ...]}. If a CO can't be confidently tagged, use an empty list."
            ),
            user_prompt=json.dumps(
                {"search_results": raw, "course_outcomes": [co.co_id for co in context.course_outcomes]}
            ),
        )
        context.industry_map = result["mappings"]
        return context


class MOOCAgent(BaseAgent):
    """A13 — depends on: parsed_syllabus.keywords"""

    name = "A13_MOOC"
    model = MODEL

    def run(self, context):
        topic = _course_topic(context)
        raw = _compact_search_results(self.call_search(f"MOOC course NPTEL Coursera edX {topic}", max_results=6))

        result = self.call_llm(
            system_prompt=(
                "From these search results, extract up to 6 relevant MOOC/online "
                "courses or value-added courses (VACs). Return JSON: {\"moocs\": "
                "[{\"title\": string, \"platform\": string, \"url\": string}, ...]}."
            ),
            user_prompt=json.dumps(raw),
        )
        context.mooc_recommendations = result["moocs"]
        return context


class GuestSpeakerAgent(BaseAgent):
    """A14 — depends on: parsed_syllabus.keywords"""

    name = "A14_GuestSpeaker"
    model = MODEL

    def run(self, context):
        topic = _course_topic(context)
        raw = _compact_search_results(self.call_search(f"industry expert speaker {topic} conference talk", max_results=6))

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
        context.guest_speakers = result["speakers"]
        return context


class CompetitionFinderAgent(BaseAgent):
    """A15 — depends on: parsed_syllabus.keywords"""

    name = "A15_CompetitionFinder"
    model = MODEL

    def run(self, context):
        topic = _course_topic(context)
        raw = _compact_search_results(self.call_search(f"student competition hackathon {topic}", max_results=6))

        result = self.call_llm(
            system_prompt=(
                "From these search results, extract up to 6 relevant student "
                "competitions/hackathons. Return JSON: {\"competitions\": "
                "[{\"name\": string, \"organizer\": string, \"url\": string}, ...]}."
            ),
            user_prompt=json.dumps(raw),
        )
        context.competitions = result["competitions"]
        return context
