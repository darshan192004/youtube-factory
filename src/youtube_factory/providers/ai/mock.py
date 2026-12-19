"""Deterministic offline provider for CI/tests and synthetic pipeline runs.

This proves schema/routing only — it is NOT a translator and must never be
used for publishable scripts. Each language uses its own template phrasing
rather than sentence-by-sentence translation of the English text.
"""

from __future__ import annotations

from youtube_factory.providers.ai.base import CompletionResult
from youtube_factory.research.reports import ResearchReport
from youtube_factory.scripting.scripts import Scene, Script

_TEMPLATES: dict[str, dict[str, str]] = {
    "en": {
        "hook": "Have you ever wondered about {title}? Here is what the evidence actually says.",
        "intro": "In the next minute, we look at {title} using verified sources only.",
        "scene": "First, the key point: {claim}",
        "ending": "That is the verified picture — no myths, just evidence.",
        "cta": "Follow for more short documentaries.",
    },
    "hi": {
        "hook": "क्या आपने कभी {title} के बारे में सोचा है? आइए, प्रमाणों के आधार पर समझते हैं।",
        "intro": "अगले एक मिनट में हम {title} को केवल विश्वसनीय स्रोतों के आधार पर देखेंगे।",
        "scene": "सबसे पहले, मुख्य बात यह है: {claim}",
        "ending": "यही प्रमाणित जानकारी है — कोई कल्पना नहीं, केवल तथ्य।",
        "cta": "ऐसे ही छोटे वृत्तचित्रों के लिए जुड़ें।",
    },
    "gu": {
        "hook": "શું તમે ક્યારેય {title} વિશે વિચાર્યું છે? ચાલો, પુરાવાના આધારે સમજીએ.",
        "intro": "આગામી એક મિનિટમાં આપણે {title}ને ફક્ત વિશ્વસનીય સ્ત્રોતોના આધારે જોઈશું.",
        "scene": "સૌથી પહેલાં, મુખ્ય વાત આ છે: {claim}",
        "ending": "આ જ ચકાસાયેલી માહિતી છે — કોઈ કલ્પના નહીં, માત્ર હકીકતો.",
        "cta": "આવા જ ટૂંકા દસ્તાવેજીઓ માટે જોડાઓ.",
    },
}


class MockAIProvider:
    name = "mock"

    def complete_json(self, prompt: str) -> CompletionResult:
        return CompletionResult(data={"echo": prompt[:200]}, model="mock", usage={})

    def build_script(self, report: ResearchReport, language: str, fmt: str) -> Script:
        if language not in _TEMPLATES:
            raise ValueError(f"unsupported language: {language}")
        t = _TEMPLATES[language]
        included = [c for c in report.claims if c.include]
        scenes = [
            Scene(id=f"s{i + 1}", narration=t["scene"].format(claim=c.text),
                  visual_direction="simple animated title card", claim_refs=[c.id])
            for i, c in enumerate(included)
        ]
        script = Script(
            topic_slug=report.topic_slug, language=language, fmt=fmt,
            title=report.title, hook=t["hook"].format(title=report.title),
            intro=t["intro"].format(title=report.title), scenes=scenes,
            ending=t["ending"], cta=t["cta"],
            sources=[s.url for s in report.sources], provider="mock",
        )
        script.estimated_duration_seconds = script.estimate_duration()
        return script
