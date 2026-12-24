"""Travel agent: api -> services -> ai/agents -> ai/rag -> vector_store -> llm"""
import re

from sqlalchemy.orm import Session

from ai.rag.rag_service import get_rag
from app.repositories.destination_repository import DestinationRepository
from app.schemas.package import WizardIn
from app.services.package_service import PackageService

PACKAGE_WORDS = ("package", "trip", "tour", "honeymoon", "holiday", "vacation", "budget", "days", "recommend", "suggest")
HUMAN_WORDS = ("human", "agent", "person", "call me", "callback", "talk to")
THEMES = ["beach", "hills", "culture", "adventure", "spiritual", "wildlife", "luxury", "shopping"]


class TravelAgent:
    def __init__(self, db: Session):
        self.db = db

    def _parse(self, text: str) -> WizardIn:
        t = text.lower()
        w = WizardIn()
        for d in DestinationRepository(self.db).get_all():
            if d.name.lower() in t or (d.country and d.country.lower() in t):
                w.destination = d.name
                break
        for num, unit in re.findall(r"(\d+)\s*(k|thousand|lakh|l)?\b", t.replace(",", "")):
            n = int(num)
            if unit in ("k", "thousand"):
                w.budget_per_person = n * 1000
            elif unit in ("lakh", "l"):
                w.budget_per_person = n * 100000
            elif n >= 10000:
                w.budget_per_person = n
        d = re.search(r"(\d+)\s*(?:days|day|nights)", t)
        if d:
            w.days = int(d.group(1))
        if "honeymoon" in t:
            w.traveller_type = "couple"
        w.experiences = [x for x in THEMES if x in t]
        if "international" in t:
            w.kind = "international"
        elif "domestic" in t or "india" in t:
            w.kind = "domestic"
        return w

    def chat(self, message: str) -> dict:
        t = message.lower()
        if any(w in t for w in HUMAN_WORDS):
            return {"reply": "Of course! I will connect you with a travel planner. Please share your name and mobile number.",
                    "packages": [], "handoff": True, "suggestions": ["Request callback"]}
        if any(w in t for w in PACKAGE_WORDS):
            wizard = self._parse(message)
            recs = PackageService(self.db).recommend(wizard)
            if recs:
                return {"reply": "Here are the best matches from our packages. Prices are per person, starting from.",
                        "packages": recs, "handoff": False, "suggestions": ["Compare these", "Talk to an expert"]}
            return {"reply": "Tell me your destination, budget per person and number of days and I will find matching packages.",
                    "packages": [], "handoff": False, "suggestions": ["Beach holiday", "Honeymoon under 80k", "Europe 7 days"]}
        faq = get_rag().answer(message)
        if faq["answer"]:
            return {"reply": faq["answer"], "packages": [], "handoff": False, "sources": faq["sources"], "suggestions": []}
        return {"reply": "I am not fully sure about that. Would you like me to connect you with a travel planner?",
                "packages": [], "handoff": True, "suggestions": ["Talk to an expert"]}
