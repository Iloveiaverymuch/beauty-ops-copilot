"""Turn neutral engine events into what the chat UI renders. Pure functions: unit-tested, engine-agnostic.

Design rule: PRODUCT CARDS, prices, stock and dates are rendered from TOOL RESULTS, never parsed from the
model's prose. The model writes the sentence around them; it cannot put a wrong price on screen.
"""
from __future__ import annotations

TOOL_LABELS = {  # progress line shown while a tool runs ("Recherche dans le catalogue...")
    "search_products": "Recherche dans le catalogue", "compare_products": "Comparaison des produits",
    "estimate_quantity": "Calcul des quantités", "search_knowledge": "Recherche dans nos guides",
    "check_availability": "Vérification du stock en magasin", "delivery_options": "Calcul des options de livraison",
    "get_product_fulfillment": "Vérification BFF (produit + stock + livraison)",
    "list_appointment_slots": "Consultation des créneaux conseiller en magasin",
    "book_advisor_appointment": "Réservation de rendez-vous en magasin",
    "request_human_advisor": "Transfert vers un conseiller",
    "open_return_claim": "Ouverture du dossier de retour", "get_claim_status": "Recherche du dossier",
    # Internal Operations Copilot tools (Google Workspace)
    "search_mail": "Recherche dans les emails (Gmail)",
    "list_events": "Consultation de l'agenda (Google Calendar)",
    "search_files": "Recherche documentaire (Google Drive)",
    "create_draft": "Préparation du brouillon (Gmail Draft)",
    "catalog_lookup": "Consultation du catalogue officiel",
    "list_pending_claims": "Récupération des réclamations en attente",
    "review_claim": "Arbitrage et validation de la réclamation",
}


def ui_event_for_tool_result(name: str, resp: dict) -> dict | None:
    status = resp.get("status")
    # Governance block event
    if status == "blocked":
        return {"event": "governance_blocked", "data": resp}
    if name == "search_products" and status == "ok" and resp.get("products"):
        return {"event": "cards", "data": {"products": resp["products"]}}
    if name == "compare_products" and status == "ok":
        return {"event": "comparison", "data": {"products": resp["products"], "differences": resp["differences"]}}
    if name == "estimate_quantity" and status == "ok":
        return {"event": "estimate", "data": resp}
    if name in ("check_availability", "delivery_options"):
        return {"event": "availability" if name == "check_availability" else "delivery", "data": resp}
    if name == "search_knowledge":
        return None  # RAG grounding is conveyed through model prose; omitted from UI widgets
    if name in ("open_return_claim", "get_claim_status") and resp.get("claim_id"):
        return {"event": "claim", "data": resp}
    if name == "list_appointment_slots" and status == "ok":
        return {"event": "appointment_slots", "data": resp}
    if name == "book_advisor_appointment" and status == "confirmed":
        return {"event": "appointment_confirmed", "data": resp}
    if name == "request_human_advisor" and status == "ok":
        return {"event": "handoff", "data": {"ticket_id": resp["ticket_id"], "message": resp["message"]}}
    if name == "create_draft" and status == "ok":
        return {"event": "draft_created", "data": resp}
    if name == "list_pending_claims" and status == "ok":
        return {"event": "pending_claims", "data": resp}
    if name == "review_claim":
        return {"event": "claim_reviewed", "data": resp}
    return None


def suggestions(tool_results: list[tuple[str, dict]], first_turn: bool, reply_text: str = "") -> list[str]:
    """Next-best-action chips, decided by the backend from what just happened (deterministic, testable)."""
    last = tool_results[-1] if tool_results else (None, {})
    name, resp = last
    if name == "search_products" and resp.get("products"):
        return ["Comparer les deux premiers", "Disponible à Lyon Part-Dieu ?", "Livraison à Nanterre (92000) ?"]
    if name == "compare_products":
        return ["Pour 3 mois avec le premier, combien ?", "Disponible à Paris Rivoli ?"]
    if name == "estimate_quantity":
        return ["Livraison à Nanterre (92000) ?", "Je peux l'utiliser avec mon rétinol ?"]
    if name == "search_knowledge" and resp.get("status") == "no_answer":
        return ["Parler à un conseiller"]
    if name in ("check_availability", "delivery_options") and resp.get("status") == "unavailable":
        return ["Réessayer", "Parler à un conseiller"]
    if not tool_results and first_turn and "type de peau" in reply_text.lower():
        # skin-type chips only when the assistant is actually asking for the skin type (not on a refund request)
        return ["Peau grasse", "Peau sèche", "Peau sensible"]
    return []
