"""Structured research report with a claim ledger.

Invariant: an *included* claim must cite at least one recorded source URL.
Unsupported statistics / invented references fail validation instead of
being silently carried into a script.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from youtube_factory.common.errors import ValidationIssue
from youtube_factory.common.util import utcnow_iso


class SourceRecord(BaseModel):
    url: str
    title: str = ""
    accessed_at: str = Field(default_factory=utcnow_iso)
    kind: str = "web"  # official|primary|secondary|web


class Claim(BaseModel):
    id: str
    text: str
    source_urls: list[str] = Field(default_factory=list)
    confidence: float = 0.5
    verification_notes: str = ""
    include: bool = True


class ResearchReport(BaseModel):
    topic_slug: str
    title: str
    sources: list[SourceRecord] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    disagreements: list[str] = Field(default_factory=list)
    uncertain_claims: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=utcnow_iso)

    def included_claim_ids(self) -> set[str]:
        return {c.id for c in self.claims if c.include}

    def validate(self) -> list[str]:
        issues: list[str] = []
        source_urls = {s.url for s in self.sources}
        seen: set[str] = set()
        for claim in self.claims:
            if claim.id in seen:
                issues.append(f"duplicate claim id: {claim.id}")
            seen.add(claim.id)
            if not 0.0 <= claim.confidence <= 1.0:
                issues.append(f"{claim.id}: confidence out of range")
            if claim.include:
                if not claim.source_urls:
                    issues.append(f"{claim.id}: included claim has no supporting source")
                for url in claim.source_urls:
                    if url not in source_urls:
                        issues.append(f"{claim.id}: cited source not in ledger: {url}")
        return issues


def build_research_report(report: ResearchReport) -> ResearchReport:
    issues = report.validate()
    if issues:
        raise ValidationIssue("research report invalid: " + "; ".join(issues))
    return report
