from app.core.config import settings
from app.services.ai.client import make_client

SYSTEM_PROMPT = (
    "You write concise, professional, 200-word cover letters. Use the candidate's summary "
    "and the job description. Address the company directly, avoid clichés, and end with a "
    "call to action. Return only the letter body."
)


class CoverLetterGenerator:
    def __init__(self) -> None:
        self.client = make_client()

    @property
    def available(self) -> bool:
        return bool(settings.openai_api_key)

    async def generate(
        self,
        job_title: str,
        company: str,
        job_description: str,
        candidate_summary: str,
    ) -> str:
        response = await self.client.chat.completions.create(
            model=settings.openai_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"JOB TITLE: {job_title}\nCOMPANY: {company}\n\n"
                        f"JOB DESCRIPTION:\n{job_description[:4000]}\n\n"
                        f"CANDIDATE SUMMARY:\n{candidate_summary[:4000]}"
                    ),
                },
            ],
            temperature=0.7,
            max_tokens=500,
        )
        return (response.choices[0].message.content or "").strip()
