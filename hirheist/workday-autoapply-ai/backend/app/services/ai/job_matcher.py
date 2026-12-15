import json
import re

from app.schemas.job import JobListing
from app.services.ai.client import make_client
from app.core.config import settings

SYSTEM_PROMPT = (
    "You are a technical recruiter assistant. Given a candidate resume and a list of job "
    "postings, score each job from 0.0 to 1.0 for fit and give a one-line reason. "
    "Respond ONLY with JSON: {\"matches\": [{\"index\": int, \"score\": float, \"reason\": str}]}"
)


class JobMatcher:
    def __init__(self) -> None:
        self.client = make_client()

    @property
    def available(self) -> bool:
        return bool(settings.openai_api_key)

    async def rank_jobs(self, resume_text: str, jobs: list[JobListing]) -> list[dict]:
        jobs_json = json.dumps(
            [{"index": i, "title": j.title, "company": j.company, "location": j.location, "description": (j.description or "")[:1500]} for i, j in enumerate(jobs)],
            indent=2,
        )
        response = await self.client.chat.completions.create(
            model=settings.openai_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"RESUME:\n{resume_text[:6000]}\n\nJOBS:\n{jobs_json}"},
            ],
            temperature=0.2,
            max_tokens=2000,
        )
        content = response.choices[0].message.content or "{}"
        return self._parse(content, len(jobs))

    def _parse(self, content: str, job_count: int) -> list[dict]:
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", content, re.DOTALL)
            if not match:
                return []
            data = json.loads(match.group())

        results = []
        for item in data.get("matches", []):
            index = int(item.get("index", -1))
            if 0 <= index < job_count:
                score = max(0.0, min(1.0, float(item.get("score", 0))))
                results.append(
                    {
                        "job": jobs[index].model_dump(),
                        "score": round(score, 2),
                        "reason": str(item.get("reason", "")),
                    }
                )
        results.sort(key=lambda r: r["score"], reverse=True)
        return results
