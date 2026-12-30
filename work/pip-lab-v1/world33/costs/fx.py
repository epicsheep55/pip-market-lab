"""Offline reference valuations. Numbers are Fraction objects in major units.

The caller must prove price units, identity, chronology and fee applicability.
No dates are filled and no result certifies a sale or an actual cost.
"""
from datetime import date
from fractions import Fraction
import re
from xml.etree import ElementTree as ET

_GES = "{http://www.gesmes.org/xml/2002-08-01}"
_CUBE = "{http://www.ecb.int/vocabulary/2002-08-01/eurofxref}Cube"
_DEC = re.compile(r"(?:0|[1-9][0-9]{0,29})(?:\.[0-9]{1,30})?")
_FEES = ("fixed_local", "pct_local", "fixed_usd", "pct_fx")


def _require(test, detail):
    if not test:
        raise ValueError(detail)


def _amount(raw, *, positive=True):
    _require(type(raw) is str and _DEC.fullmatch(raw), "plain decimal string required")
    value = Fraction(raw)
    _require(not positive or value > 0, "positive amount required")
    return value


def _day(raw):
    _require(type(raw) is str and len(raw) == 10 and date.fromisoformat(raw).isoformat() == raw,
             "canonical date required")
    return raw


def _fields(obj, allowed):
    _require(type(obj) is dict and set(obj) <= set(allowed), "unexpected fields")


def parse_ecb(blob):
    """Read one bounded ECB reference document. No network activity or cache."""
    _require(type(blob) is bytes and 0 < len(blob) <= 262144, "bounded XML bytes required")
    _require(blob.isascii() and b"<!" not in blob and b"\x00" not in blob, "invalid XML subset")
    try:
        root = ET.fromstring(blob.decode("ascii"))
    except (ET.ParseError, LookupError, UnicodeError) as exc:
        raise ValueError("bad ECB XML") from exc
    _require(root.tag == _GES + "Envelope" and not root.attrib and len(root) == 3, "envelope")
    subject, sender, base = root
    _require(subject.tag == _GES + "subject" and subject.text == "Reference rates" and
             not subject.attrib and not len(subject), "reference label")
    _require(sender.tag == _GES + "Sender" and not sender.attrib and len(sender) == 1 and
             sender[0].tag == _GES + "name" and sender[0].text == "European Central Bank" and
             not sender[0].attrib and not len(sender[0]), "sender")
    _require(base.tag == _CUBE and not base.attrib and len(base), "series")
    for node in root.iter():
        if node is not subject and node is not sender[0]:
            _require(not (node.text or "").strip(), "unexpected XML text")
        _require(not (node.tail or "").strip(), "unexpected XML tail")
    dated = {}
    for group in base:
        _require(group.tag == _CUBE and set(group.attrib) == {"time"}, "date group")
        day = _day(group.attrib["time"])
        _require(day not in dated, "repeated day")
        quotes = {}
        for item in group:
            _require(item.tag == _CUBE and not len(item) and
                     set(item.attrib) == {"currency", "rate"}, "rate fields")
            code = item.attrib["currency"]
            _require(re.fullmatch("[A-Z]{3}", code) and code != "EUR" and code not in quotes,
                     "bad or duplicate currency")
            _amount(item.attrib["rate"])
            quotes[code] = item.attrib["rate"]
        dated[day] = dict(date=day, ils_per_eur=quotes.get("ILS"), usd_per_eur=quotes.get("USD"))
    return [dated[day] for day in sorted(dated)]


def _crosses(rows):
    _require(type(rows) is list, "rate list")
    rates = {}
    for record in rows:
        _fields(record, ("date", "ils_per_eur", "usd_per_eur"))
        day = _day(record.get("date"))
        _require(day not in rates, "duplicate date")
        ils, usd = [None if record.get(k) is None else _amount(record[k])
                    for k in ("ils_per_eur", "usd_per_eur")]
        rates[day] = None if ils is None or usd is None else usd / ils
    return rates


def _charges(terms, dollar, label, missing):
    terms = {} if terms is None else terms
    _fields(terms, _FEES)
    parsed = {}
    for key in _FEES:
        if terms.get(key) is None:
            missing.append(label + "." + key)
            continue
        val = _amount(terms[key], positive=False)
        if key.startswith("pct"):
            _require(val < 100, "percentage must be below 100")
            val /= 100
        _require(not dollar or key not in ("fixed_usd", "pct_fx") or val == 0,
                 "no FX costs on dollar comparison")
        parsed[key] = val
    return parsed


def _less(a, b):
    return None if a is None or b is None else a - b


def compare(rates, entry, exit, shares, unit, buy_fees=None, sell_fees=None):
    """Compare two dates of a single price series, with no authority or defaults.

    entry/exit = {date: 'YYYY-MM-DD', price: '700'} in one shared explicit
    unit (agorot, ILS or USD). rates = parse_ecb(bytes), or [] for USD.
    All fees are decimal strings. Each is charged once per leg.
    {fixed_local: '0.07', pct_local: '1', fixed_usd: '0', pct_fx: '0'}.
    A 1% local fee on notional is entered as '1'. Fixed local is always in
    major units. FX charges apply to the converted post-local-fee subtotal.
    Unknowns hold net results. Malformed values raise ValueError.
    """
    _require(type(shares) is int and shares > 0, "whole positive share count")
    _require(type(unit) is str and unit in ("agorot", "ILS", "USD"), "unit")
    dollar = unit == "USD"
    crosses = _crosses(rates)
    missing = []
    result = dict(status="hold", currency="USD" if dollar else "ILS", missing=missing,
                  actual_costs=None, actual_profit=None, executed=False)
    for key in ("gross_delta_local", "gross_delta_usd", "price_effect_usd", "fx_effect_usd",
                "costs_usd", "local_fees_usd", "fx_fees_usd", "net_local", "net_usd",
                "net_return_usd", "gross_return_usd", "gross_return_local"):
        result[key] = None
    for label, leg, terms, direction, cash_key in (
        ("entry", entry, buy_fees, 1, "debit"), ("exit", exit, sell_fees, -1, "recovery")
    ):
        _fields(leg, ("date", "price"))
        day = None if leg.get("date") is None else _day(leg["date"])
        px = None if leg.get("price") is None else _amount(leg["price"])
        if day is None:
            missing.append(label + ".date")
        if px is None:
            missing.append(label + ".price")
        rate = Fraction(1) if dollar else crosses.get(day)
        if rate is None:
            missing.append(label + ".fx")
        fee = _charges(terms, dollar, label, missing)
        gross = None if day is None or px is None else px * shares / (100 if unit == "agorot" else 1)
        local_charge = local_cash = local_fee_usd = gross_usd = fx_charge = cash = None
        if gross is not None:
            if rate is not None:
                gross_usd = gross * rate
            if "fixed_local" in fee and "pct_local" in fee:
                local_charge = gross * fee["pct_local"] + fee["fixed_local"]
                local_cash = gross + direction * local_charge
                if local_cash < 0:
                    missing.append(label + ".unmodeled_shortfall")
                elif rate is not None:
                    local_fee_usd = local_charge * rate
                    if "fixed_usd" in fee and "pct_fx" in fee:
                        converted = local_cash * rate
                        fx_charge = converted * fee["pct_fx"] + fee["fixed_usd"]
                        cash = converted + direction * fx_charge
        result[label + "_date"] = day
        result[label + "_usd_per_local"] = rate
        result[label + "_gross_local"] = gross
        result[label + "_gross_usd"] = gross_usd
        result[label + "_local_fee"] = local_charge
        result[label + "_local_fee_usd"] = local_fee_usd
        result[label + "_fx_fee_usd"] = fx_charge
        result[cash_key + "_local"] = local_cash
        result[cash_key + "_usd"] = cash
    a, b = result["entry_date"], result["exit_date"]
    _require(a is None or b is None or a < b, "strictly later exit required")
    for currency in ("local", "usd"):
        first, last = result["entry_gross_" + currency], result["exit_gross_" + currency]
        delta = _less(last, first)
        result["gross_delta_" + currency] = delta
        if delta is not None:
            result["gross_return_" + currency] = delta / first
        result["net_" + currency] = _less(result["recovery_" + currency], result["debit_" + currency])
    if result["gross_delta_usd"] is not None:
        result["price_effect_usd"] = result["gross_delta_local"] * result["entry_usd_per_local"]
        result["fx_effect_usd"] = result["exit_gross_local"] * (
            result["exit_usd_per_local"] - result["entry_usd_per_local"])
    if not missing:
        local_fees = result["entry_local_fee_usd"] + result["exit_local_fee_usd"]
        fx_fees = result["entry_fx_fee_usd"] + result["exit_fx_fee_usd"]
        result.update(status="modeled", local_fees_usd=local_fees, fx_fees_usd=fx_fees,
                      costs_usd=local_fees + fx_fees,
                      net_return_usd=result["net_usd"] / result["debit_usd"])
    return result
