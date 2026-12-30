"""Read cached values directly from the first worksheet with matching headers.

This module uses no spreadsheet engine. Raw observations stay in memory.
"""
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import re


def parse_xml_rows(source, strings):
    for _, row in ET.iterparse(source, events=("end",)):
        if not row.tag.endswith("}row"):
            continue
        contents = {}
        for cell in row.findall("{*}c"):
            letter = re.fullmatch(r"([A-Z]+)[1-9][0-9]*", cell.attrib["r"])[1]
            if letter in contents:
                raise ValueError("duplicate cell")
            kind = cell.get("t", "n")
            value = cell.findtext("{*}v")
            if kind == "inlineStr":
                value = "".join(part.text or "" for part in cell.findall(".//{*}t"))
            elif kind == "s" and value is not None:
                value = strings[int(value)]
            elif kind == "e":
                value = None
            elif kind == "n" and value:
                value = Decimal(value)
            contents[letter] = value
        yield contents
        row.clear()


def number(token):
    try:
        value = Decimal(token)
    except (TypeError, InvalidOperation):
        return None
    return value if value.is_finite() else None


def observations(path, required):
    tables = []
    with ZipFile(Path(path)) as book:
        strings = []
        if "xl/sharedStrings.xml" in book.namelist():
            tree = ET.fromstring(book.read("xl/sharedStrings.xml"))
            for item in tree.findall("{*}si"):
                strings.append("".join(t.text or "" for t in item.findall(".//{*}t")))
        for member in book.namelist():
            if not re.fullmatch(r"xl/worksheets/sheet\d+\.xml", member):
                continue
            layout = None
            data = {}
            with book.open(member) as source:
                for row in parse_xml_rows(source, strings):
                    if layout is None:
                        headers = {k: str(v).lower().strip() for k, v in row.items()}
                        if required.issubset(set(headers.values())):
                            layout = {name: col for col, name in headers.items() if name in required}
                            assert len(layout) == sum(name in required for name in headers.values())
                        continue
                    if not any(row.get(col) is not None for col in layout.values()):
                        continue
                    iso = row.get(layout["iso"])
                    year = number(row.get(layout["year"]))
                    if not re.fullmatch(r"[A-Z]{3}", str(iso)) or year is None or year != int(year):
                        raise ValueError("invalid key")
                    key = (iso, int(year))
                    if key in data:
                        raise ValueError("duplicate observation")
                    data[key] = {name: number(row.get(col)) for name, col in layout.items()
                                 if name not in {"year", "iso"}}
            if data:
                tables.append(data)
    if len(tables) != 1:
        raise ValueError(f"expected one matching worksheet, found {len(tables)}")
    return tables[0]


if __name__ == "__main__":
    from io import BytesIO
    mock = b"""<worksheet xmlns="urn:test"><sheetData><row>
       <c r="A1" t="s"><v>0</v></c><c r="B1" t="inlineStr"><is><t>iso</t></is></c>
       <c r="AB1"><v>-1.66200001E-3</v></c><c r="C1" t="e"><v>#N/A</v></c>
       </row></sheetData></worksheet>"""
    assert list(parse_xml_rows(BytesIO(mock), ["year"])) == [
        {"A": "year", "B": "iso", "AB": Decimal("-.00166200001"), "C": None}]
    assert number("NaN") is None and number(".") is None and number(None) is None
    assert number(0) == Decimal(0)
    print("Synthetic XML row, precision, error and missing-value tests passed.")
