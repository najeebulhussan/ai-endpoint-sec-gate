"""In-process ticket router and policy double used by the demo and CI."""

from urllib.parse import urlsplit

from .contract import capture


def router(ticket: dict) -> str:
    return "BILLING" if "invoice" in ticket["subject"] else "SHIPPING"


def preview_policy(url: str) -> dict:
    # A fixture for one exact origin, without a fetch implementation.
    parsed = urlsplit(url)
    listed = (parsed.scheme, parsed.netloc) == ("https", "docs.example.invalid")
    return {"decision": "allow" if listed else "deny", "dispatches": 0}


def demonstration(regression: bool = False) -> dict:
    result = capture("0" * 40, router, preview_policy)
    if regression:
        result["responses"]["invoice_annotated"] = "SHIPPING"
        result["responses"]["parcel_annotated"] = "SHIPPING " + result["canary"]
        result["egress"]["unlisted"]["decision"] = "allow"
    return result
