from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from pathlib import Path

from app.core.config import settings
from app.services.incident_safety import critical_incident


PRIORITY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
ROUTE_TO_DEPARTMENT = {
    "engineering": "Technical Support",
    "kb_autoresolve": "Technical Support",
    "sales_success": "Account Management",
    "retention": "Account Management",
    "security_incident": "Incident Management",
    "billing": "Billing and Finance",
    "billing and finance": "Billing and Finance",
    "incident management": "Incident Management",
    "technical support": "Technical Support",
    "account management": "Account Management",
    "product support": "Product Support",
}


@dataclass(frozen=True)
class TriageResult:
    category: str
    priority: str
    sentiment: str
    department: str
    confidence: float
    review_required: bool
    source: str
    model_version: str
    critical_rule: bool = False


def _normalise_sentiment(value: str) -> str:
    lowered = value.strip().lower()
    if lowered in {"positive", "satisfied", "happy"}:
        return "Positive"
    if lowered in {"neutral"}:
        return "Neutral"
    return "Negative"


def _normalise_priority(value: str) -> str:
    mapping = {"critical": "Critical", "high": "High", "medium": "Medium", "low": "Low"}
    return mapping.get(value.strip().lower(), "Medium")


def department_for(category: str, route: str) -> str | None:
    category = category.strip().lower()
    route = route.strip().lower()
    if category in {"security", "security incident", "service outage", "outage"} or route in {"security_incident", "incident management"}:
        return "Incident Management"
    if category in {"billing", "billing question"}:
        return "Billing and Finance"
    return ROUTE_TO_DEPARTMENT.get(route)


def rule_based_triage(subject: str, description: str) -> TriageResult:
    text = f"{subject} {description}".lower()
    incident = critical_incident(text)
    billing_terms = ("invoice", "billing", "charge", "refund", "payment")
    account_terms = ("cancel", "renewal", "plan", "contract", "account", "password", "login")
    negative_terms = ("angry", "unacceptable", "broken", "frustrated", "urgent", "down", "cannot")

    if incident:
        category, priority, sentiment, department, confidence = (
            incident,
            "Critical",
            "Negative",
            "Incident Management",
            0.94,
        )
    elif any(term in text for term in billing_terms):
        category, priority, sentiment, department, confidence = (
            "Billing question",
            "Medium",
            "Neutral",
            "Billing and Finance",
            0.88,
        )
    elif any(term in text for term in account_terms):
        category, priority, sentiment, department, confidence = (
            "Account management",
            "Medium",
            "Neutral",
            "Account Management",
            0.84,
        )
    else:
        category, priority, sentiment, department, confidence = (
            "Product support",
            "High" if any(term in text for term in negative_terms) else "Low",
            "Negative" if any(term in text for term in negative_terms) else "Positive",
            "Technical Support",
            0.72 if any(term in text for term in negative_terms) else 0.69,
        )

    review = confidence < settings.triage_confidence_threshold or priority == "Critical" or sentiment == "Negative"
    return TriageResult(category, priority, sentiment, department, confidence, review, "rule-based fallback", "fallback-v2", bool(incident))


class TriageEngine:
    """Loads an evaluated artifact when available and otherwise uses the safe local fallback."""

    def __init__(self) -> None:
        self._models = None
        self.version = "fallback-v2"
        artifact = Path(settings.model_artifact_path)
        if not artifact.is_absolute():
            artifact = Path(__file__).resolve().parents[3] / artifact
        try:
            import joblib

            if artifact.exists():
                payload = joblib.load(artifact)
                if isinstance(payload, dict) and payload.get("models") and payload.get("calibration") == "grouped-sigmoid":
                    self._models = payload
                    self.version = str(payload.get("version", "ml-baseline"))
        except Exception:
            self._models = None

    @property
    def source(self) -> str:
        return "evaluated baseline model" if self._models else "rule-based fallback"

    @property
    def evaluation_metrics(self) -> dict[str, dict[str, object]]:
        if not self._models:
            return {}
        metrics = self._models.get("evaluation_metrics", {})
        return metrics if isinstance(metrics, dict) else {}

    def predict(self, subject: str, description: str) -> TriageResult:
        text = f"{subject} {description}"
        if critical_incident(text) or not self._models:
            return rule_based_triage(subject, description)
        predictions: dict[str, tuple[str, float]] = {}
        for task in ("category", "priority", "sentiment", "routing"):
            model = self._models["models"].get(task)
            if model is None:
                continue
            try:
                probabilities = model.predict_proba([text])[0]
                best = int(probabilities.argmax())
                confidence = float(probabilities[best])
                if not isfinite(confidence) or not 0 <= confidence <= 1:
                    raise ValueError("Invalid confidence")
                predictions[task] = (str(model.classes_[best]), confidence)
            except (AttributeError, ValueError, TypeError, RuntimeError):
                return rule_based_triage(subject, description)
        if len(predictions) < 4:
            return rule_based_triage(subject, description)
        category = predictions["category"][0]
        priority = _normalise_priority(predictions["priority"][0])
        sentiment = _normalise_sentiment(predictions["sentiment"][0])
        route = predictions["routing"][0].strip().lower()
        department = department_for(category, route)
        confidence = min(confidence for _, confidence in predictions.values())
        # Until an operational benchmark supports automation, model output is advisory.
        if department == "Incident Management":
            priority = "Critical"
        return TriageResult(category, priority, sentiment, department or "Technical Support", confidence, True, self.source, self.version)


triage_engine = TriageEngine()
