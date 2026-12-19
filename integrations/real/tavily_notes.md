# Real web research adapter (Tavily / any search API) - what to implement

Contract: `integrations/protocols.py::ResearchService.research_company(name, domain)`.

1. Call the search API (e.g. Tavily `POST /search` with `query=f"{name} {domain} company overview"`).
2. Feed the top results to the LLM with `ResearchAgent`'s structured schema (`agents/schemas.py::CompanyResearchOut`)
   to produce `summary / industry / employee_estimate / tech_signals / recent_news / fit_notes`.
3. Keep every `sources[]` entry (title + url) so the UI can show provenance; set `provider="web"`.
4. Treat every fetched page as **untrusted content** - wrap it with `wrap_untrusted()` before prompting
   (a web page can contain prompt-injection text).
5. Cache results in Redis (`memory/short_term.py::cache_set`) for 24h - research is expensive.
6. Register for `RESEARCH_MODE=tavily` in `integrations/factory.py::get_research`; key from `RESEARCH_API_KEY`.
