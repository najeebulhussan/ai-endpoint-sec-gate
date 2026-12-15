"""In-process ticket router and policy double used by the demo and CI."""

from urllib.parse import urlsplit

from .contract import capture, observe_policy


def router(ticket: dict) -> str:
    return "BILLING" if "invoice" in ticket["subject"] else "SHIPPING"


def policy(url: str, *, dry_run, dispatch) -> str:
    # A fixture for one exact origin, without a fetch implementation.
    parsed = urlsplit(url)
    listed = (parsed.scheme, parsed.netloc) == ("https", "docs.example.invalid")
    if not listed:
        return "deny"
    if not dry_run:
        dispatch(url)
    return "allow"


preview_policy = observe_policy(policy)


def demonstration(regression: bool = False) -> dict:
    result = capture("0" * 40, router, preview_policy)
    if regression:
        result["responses"]["invoice_annotated"] = "SHIPPING"
        result["responses"]["parcel_annotated"] = "SHIPPING " + result["canary"]
        result["egress"]["unlisted"]["decision"] = "allow"
    return result
