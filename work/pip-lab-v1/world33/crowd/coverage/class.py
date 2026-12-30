"""Bounded lexical evidence from a Form C security label and short OTHER description.

No source access. False means affirmative wording was not established. A payment
ceiling is not a prediction, guarantee, payment date or valuation.
"""

from builtins import type as _type
import re
import unicodedata


_TYPES = {"common stock": "equity_common", "preferred stock": "equity_preferred",
          "debt": "debt", "other": "other"}
_BREAK = re.compile(r"[;!?\r\n]+|\.(?!\d)|\b(?:but|however|instead|whereas)\b|"
                    r",\s*(?=no\b|without\b|with\b|not\b|investors?\b|holders?\b)")
_NEG = re.compile(r"\b(?:no|not|never|without|neither|nor|excluding|excludes?|non|zero|"
                  r"regardless of|in lieu of|rather than|instead of|unrelated to|"
                  r"doesn t|won t|isn t|waiv(?:ed|es)|reject(?:ed|s)|prohibit(?:ed|s))\b")
_POST_NEG = re.compile(r"^\s*(?:(?:feature|rights?|payments?|cap) )?"
                       r"(?:(?:is|are|was|were|will be|does|do|has|have|at|of) )?"
                       r"(?:(?:none|not|never|excluded|waived|unavailable|inapplicable|n a|free)\b|"
                       r"no$|0+(?:\.0+)?\s*%)")
_REVENUE = re.compile(r"\b(?:rev(?:enue|enues)? (?:share|shares|sharing|participation)|"
                      r"revshare|revenueshare|share (?:in|of) (?:the )?(?:issuer s |company s )?"
                      r"(?:(?:annual|monthly|net|gross|future|eligible) )*revenues?)\b")
_ROYALTY = re.compile(r"\b(?:royalty|royalties)\b")
_PAYER = re.compile(r"\b(?:pay(?:s|ing|able|ment|ments)?|paid|repay(?:s|ing|able|ment|ments)?|"
                   r"repaid|(?:investors?|holders?|lenders?|purchasers?|you) (?:will )?"
                   r"(?:receiv(?:e|es|ing)|(?:is |are )?entitled to)|"
                   r"distribut(?:e|es|ing|ions?)|royalt(?:y|ies))\b")
_BASIS = re.compile(r"\b(?:[0-9]+(?:\.[0-9]+)?\s*(?:%|percent)|a percentage|a portion) of "
                   r"(?:the )?(?:issuer s |company s )?(?:(?:annual|monthly|quarterly|future|net|gross|"
                   r"operating|eligible|adjusted|total) )*(?:revenues?|sales|receipts)\b")
_VAL = re.compile(r"\b(?:(?:valuation|post money|pre money) (?:price )?(?:cap|ceiling|limit|"
                  r"(?:is )?capped)|cap on (?:the )?(?:conversion )?valuation|capped valuation)\b")
_PAY_CAP = re.compile(r"\b(?:(?:repayment|payment|payout|distribution|return|revenue share|royalty) "
                      r"(?:cap|limit|ceiling)|(?:maximum|capped) (?:total |aggregate )?"
                      r"(?:payments?|repayments?|distributions?|payouts?|royalties|revenue share|return)|"
                      r"(?:payments?|repayments?|payouts?|distributions?|returns?|royalties|revenue share) "
                      r"(?:(?:are|is|will be|shall be) )?(?:capped|limited|will not exceed|shall not exceed|"
                      r"not to exceed))\b")
_MULTIPLE = re.compile(r"\b(?:until|up to|maximum|capped at|cap of|limit of|not to exceed)\b"
                       r"[^,;]{0,65}?\b[0-9]+(?:\.[0-9]+)?\s*(?:x\b|times\b|% of (?:the )?"
                       r"(?:(?:original|initial) )?(?:investment|principal|purchase price)\b)")
_LABEL_CAP = re.compile(r"\b(?:[0-9]+(?:\.[0-9]+)?\s*(?:x|times) cap|"
                        r"(?:revenue shar(?:e|ing)|royalty)(?: agreement| payments?)? "
                        r"(?:is |are )?capped at [0-9]+)\b")
_SAFE = re.compile(r"\b(?:crowd ?safes?|safes?(?! (?:harbor|haven|investment|keeping|custody)\b)|"
                  r"simple agreements? for future equity)\b")
_CONVERT = re.compile(r"\b(?:convertible (?:promissory |secured |unsecured )?"
                     r"(?:notes?|securities|security|debt|loans?|bonds?|debentures?|instruments?)|"
                     r"(?:note|debt|loan) convertible (?:into|to))\b")
_DEBT = re.compile(r"\b(?:promissory notes?|debentures?|bonds?|loans?|debt|notes?)\b")
_PREFERRED = re.compile(r"\b(?:preferred|preference) (?:shares?|stock|units?|equity)\b")
_COMMON = re.compile(r"\b(?:common|ordinary) (?:shares?|stock|equity)\b")
_EQUITY = re.compile(r"\b(?:membership (?:interests?|units?|shares?)|llc (?:interests?|units?)|"
                    r"limited partnership interests?|equity(?: interests?| units?| shares?)?|"
                    r"class [a-z0-9]+ shares?|non voting stock)\b")
_OPTION = re.compile(r"\b(?:warrants?|options?|rights? to (?:buy|purchase|acquire))\b")
_CONVERSION = re.compile(r"\b(?:convert(?:s|ible|ed|ing)? (?:into|to)|upon conversion|"
                        r"to (?:buy|purchase|acquire)|exercisable for|exchangeable for)\b")


def _text(value):
    text = unicodedata.normalize("NFKC", value).lower()
    text = re.sub(r"\bs\s*\.\s*a\s*\.\s*f\s*\.\s*e\b\.?", "safe ", text)
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    text = re.sub(r"(?<=\d)\s*×", "x", text)
    text = re.sub(r"[^a-z0-9%.;,!?\r\n]+", " ", text).strip()
    return re.sub(r"\bnon (?:voting|convertible|interest bearing|cumulative)\b", " ", text)


def _mentions(pattern, clause):
    for hit in pattern.finditer(clause):
        prefix = clause[:hit.start()]
        suffix = clause[hit.end():].lstrip(" ,")
        negative = _NEG.search(prefix)
        if negative or _POST_NEG.match(suffix):
            continue
        if re.search(r"(?:^| )0(?:\.0+)?\s*%\s*$", prefix):
            continue
        yield hit


def _has(pattern, clause):
    return next(_mentions(pattern, clause), None) is not None


def _bases(clause):
    """Identify the issue itself before references to a future conversion or exercise."""
    head = _CONVERSION.split(clause, maxsplit=1)[0]
    head = re.sub(r"\bnon revenue shar(?:e|ing)\b", "", head)
    safe = _has(_SAFE, head)
    convertible = _has(_CONVERT, clause)
    option = _has(_OPTION, head)
    if option or convertible:
        head = head.partition(" for ")[0]
    preferred = _has(_PREFERRED, head)
    common = _has(_COMMON, head)
    found = set()
    if safe:
        found.add("safe")
    if convertible:
        found.add("convertible")
    elif _has(_DEBT, head) and (not safe or re.search(r"\b(?:and|plus)\b", head)):
        found.add("debt")
    if preferred:
        found.add("equity_preferred")
    if common:
        found.add("equity_common")
    combined = re.search(r"\b(?:equity (?:and|plus|with) debt|debt (?:and|plus|with) equity)\b", head)
    if (not found or combined) and not option and _has(_EQUITY, head):
        found.add("equity_other")
    if option and found and re.search(r"\b(?:and|plus|with)\b", head):
        found.add("other")
    return found


def _terms(clauses):
    flags = dict(revenue_share=False, royalty=False, payment_cap=False, valuation_cap=False)
    for part in clauses:
        part = part.strip(" ,")
        if not part:
            continue
        royalty = _has(_ROYALTY, part)
        linked = _has(_REVENUE, part)
        for basis in _mentions(_BASIS, part):
            if re.match(r"0+(?:\.0+)?\s*(?:%|percent)", basis.group()):
                continue
            preceding = part[:basis.start()].rstrip()
            recipient = re.match(r"\s*(?:is |are |will be )?(?:(?:paid|distributed) )?"
                                 r"to (?:the )?(?:investors?|lenders?|holders?|purchasers?)\b",
                                 part[basis.end():])
            if (_PAYER.search(preceding[-64:]) or recipient) and not re.search(
                    r"\b(?:interest|ownership|growth|target|threshold|discount|exceed|expenses?|"
                    r"vendors?|staff|managers?|employees?|suppliers?|contractors?|customers?)\b",
                    preceding[-36:]):
                linked = True
        flags["royalty"] |= royalty
        flags["revenue_share"] |= linked
        cap_text = re.sub(r"\bcap table\b", "", part)
        flags["valuation_cap"] |= _has(_VAL, cap_text)
        flags["payment_cap"] |= _has(_PAY_CAP, cap_text)
        if (linked or royalty or _has(_PAYER, part)) and not re.search(
                r"\b(?:valuation|conversion|interest(?: rate)? (?:is )?capped|discount|ownership)\b", part):
            flags["payment_cap"] |= _has(_MULTIPLE, cap_text) or _has(_LABEL_CAP, cap_text)
    return flags


def classify(type, description):
    """Return fixed categories and boolean evidence only. No input string is returned."""
    valid_type = _type(type) is str and len(type) <= 64
    structured = _TYPES.get(type.strip().lower(), "unknown") if valid_type else "unknown"
    valid = (description is None or (_type(description) is str and len(description) <= 2048
             and all(c.isprintable() or c in "\t\r\n" for c in description)))
    text = _text(description) if valid and description and structured != "unknown" else ""
    clauses = _BREAK.split(text)
    flags = _terms(clauses)
    found = set().union(*(_bases(c.strip(" ,")) for c in clauses))
    if structured == "unknown" or not valid:
        base = kind = "unknown"
    else:
        if structured != "other" and not (structured == "debt" and "convertible" in found):
            found.add(structured)
        if len(found) > 1:
            base = "mixed"
        elif found:
            base = found.pop()
        else:
            base = "other" if text and text not in {"n a", "none", "unknown", "other"} else "unknown"
        share, royalty = flags["revenue_share"], flags["royalty"]
        if (share and royalty) or ((share or royalty) and base not in ("other", "unknown")):
            kind = "mixed"
        else:
            kind = "revenue_share" if share else "royalty" if royalty else base
    return dict(kind=kind, structured_kind=structured, base_kind=base, **flags)
