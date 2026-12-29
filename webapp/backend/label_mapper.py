"""
Display-only label mapping for incident categories in the React webapp.

The compliance checklist uses positive rule names (e.g. "Retail price stated
correctly"). When a checklist item FAILS and becomes an incident, displaying the
positive rule name reads backwards. This module maps ONLY the displayed incident
names without modifying underlying scoring, routing, prompts, or Streamlit files.
"""

from __future__ import annotations

import re

# Positive checklist item name -> violation/incident display name
INCIDENT_ITEM_NAME_MAP: dict[str, str] = {
    # Fees & Pricing
    "Retail price stated correctly": "Retail price stated incorrectly",
    "Scholarship stated correctly": "Scholarship stated incorrectly",
    "Selling price / scholarship amount stated correctly": "Selling price / scholarship amount stated incorrectly",
    "EMI options stated correctly": "EMI options stated incorrectly",
    "No refund claim": "Refund claim made",
    # Program Structure
    "Duration stated correctly": "Duration stated incorrectly",
    "Class hours stated correctly": "Class hours stated incorrectly",
    "Class timings stated correctly": "Class timings stated incorrectly",
    "Modules & Pillars stated correctly": "Modules & Pillars stated incorrectly",
    "Number of modules stated correctly": "Number of modules stated incorrectly",
    "Capstone project mentioned accurately": "Capstone project mentioned inaccurately",
    # Eligibility
    "Experience requirement stated correctly": "Experience requirement stated incorrectly",
    "Qualification + score requirement stated correctly": "Qualification + score requirement stated incorrectly",
    "Qualification requirement stated correctly": "Qualification requirement stated incorrectly",
    "Documents stated correctly": "Documents stated incorrectly",
    "Required documents stated correctly": "Required documents stated incorrectly",
    # Certification
    "Attendance threshold stated correctly": "Attendance threshold stated incorrectly",
    "Correct certificate type per attendance": "Incorrect certificate type per attendance",
    "No physical certificate claimed": "Physical certificate claimed",
    "Certificate institution stated correctly": "Certificate institution stated incorrectly",
    "Certificate logos/institution stated correctly": "Certificate logos/institution stated incorrectly",
    "No false alumni status claimed": "False alumni status claimed",
    "No credential equivalence or recognition claimed": "Credential equivalence or recognition claimed",
    # Faculty & Institution
    "Institution name correct": "Institution name incorrect",
    "Institution name stated correctly": "Institution name stated incorrectly",
    "No false faculty credentials": "False faculty credentials claimed",
    "No impersonation": "Impersonation claimed",
    "No unlisted or non-partner institute claimed": "Unlisted or non-partner institute claimed",
    # Campus Immersion
    "Count stated correctly": "Count stated incorrectly",
    "Cost inclusions stated correctly": "Cost inclusions stated incorrectly",
    "Cost stated correctly": "Cost stated incorrectly",
    "No anytime campus visit claimed": "Anytime campus visit claimed",
    # LMS / Access
    "LMS access duration stated correctly": "LMS access duration stated incorrectly",
    "No lifetime access claimed": "Lifetime access claimed",
    # Career & Placement
    "No placement guarantee": "Placement guarantee claimed",
    "No salary hike % promised": "Salary hike % promised",
    "Career assistance stated correctly": "Career assistance stated incorrectly",
    # USPs & Rankings
    "USPs stated correctly": "USPs stated incorrectly",
    "Rankings stated correctly": "Rankings stated incorrectly",
    "No physical ID card claimed": "Physical ID card claimed",
    "No unsubstantiated ranking or tier claim": "Unsubstantiated ranking or tier claim",
    # Application Process
    "Application fee stated correctly": "Application fee stated incorrectly",
    "Process steps stated correctly": "Process steps stated incorrectly",
    "Offer letter timeline stated correctly": "Offer letter timeline stated incorrectly",
    # Pressure Tactics
    "No unethical urgency or pressure": "Unethical urgency or pressure used",
    "No rude or aggressive language": "Rude or aggressive language used",
}

_SORTED_ITEMS = sorted(INCIDENT_ITEM_NAME_MAP.items(), key=lambda kv: -len(kv[0]))


def map_incident_item_name(item: str) -> str:
    """Convert a single positive checklist item name to its incident display name."""
    if not item:
        return item
    stripped = item.strip()
    if stripped in INCIDENT_ITEM_NAME_MAP:
        return INCIDENT_ITEM_NAME_MAP[stripped]
    for old, new in _SORTED_ITEMS:
        if stripped.lower() == old.lower():
            return new
    # Generic safe fallbacks for any custom phrasing
    if stripped.endswith(" stated correctly"):
        return stripped[: -len(" stated correctly")] + " stated incorrectly"
    if stripped.endswith(" mentioned accurately"):
        return stripped[: -len(" mentioned accurately")] + " mentioned inaccurately"
    return stripped


def map_incident_labels_in_html(html: str) -> str:
    """
    Replace incident category titles inside rendered report HTML without altering
    the checklist table (which uses separate columns rather than ` — `).
    """
    if not html:
        return html

    # Match "<category> — <item>" where item is one of our known positive labels.
    # Also support HTML-escaped ampersand (&amp;) or entity dash (&mdash; / &#8212;).
    dash_pat = r"(?:—|&mdash;|&#8212;)"
    out = html
    for old, new in _SORTED_ITEMS:
        old_esc = r"(?:&|&amp;)".join(re.escape(part) for part in old.split("&"))
        new_esc = new.replace("&", "&amp;") if "&amp;" in out else new
        pattern = re.compile(rf"(\s*{dash_pat}\s*){old_esc}", flags=re.IGNORECASE)
        out = pattern.sub(lambda m, rep=new_esc: f"{m.group(1)}{rep}", out)
    return out
