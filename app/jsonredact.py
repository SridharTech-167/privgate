"""Redact and restore JSON documents.

Only string *values* are processed; keys, numbers, booleans and nulls are left alone. When a key says what the
value is (email, phone, name, ...) the whole value is tokenised, which catches names the NLP model would miss.
Other strings go through the normal free-text pipeline.
"""
import re

MAX_DEPTH, MAX_STRINGS, MAX_BYTES = 32, 500, 1_000_000
_NOT_A_PERSON = ("company", "org", "product", "file", "host", "domain", "class", "type", "path",
                 "table", "column", "schema", "brand", "city", "state", "country", "site", "branch")


class Limits(Exception):
    pass


def hint_label(key) -> str | None:
    k = re.sub(r"[^a-z0-9]", "", str(key).lower())
    if not k:
        return None
    if "email" in k:
        return "EMAIL"
    if any(x in k for x in ("phone", "mobile", "msisdn")):
        return "PHONE"
    if "aadhaar" in k or "aadhar" in k:
        return "AADHAAR"
    if k in {"pan", "pannumber", "pancard", "panno"}:
        return "PAN"
    if k in {"employeeid", "empid", "staffid", "employeeno", "empno", "staffno"}:
        return "EMPLOYEE_ID"
    if k.endswith("name") and not k.startswith(_NOT_A_PERSON):
        return "PERSON"
    return None


def redact_json(data, pipe, st, mode):
    items, count = [], [0]

    def walk(v, key, depth):
        if depth > MAX_DEPTH:
            raise Limits(f"JSON is nested too deeply (limit {MAX_DEPTH} levels)")
        if isinstance(v, dict):
            return {k: walk(x, k, depth + 1) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x, key, depth + 1) for x in v]
        if isinstance(v, str):
            if len(v.strip()) < 2:
                return v
            count[0] += 1
            if count[0] > MAX_STRINGS:
                raise Limits(f"Too many text values (limit {MAX_STRINGS})")
            label = hint_label(key) if key is not None else None
            out, its = pipe.field(v, st, label) if label else pipe.analyze(v, st, mode)
            items.extend(its)
            return out
        return v

    return walk(data, None, 0), items


def restore_json(data, pipe, st):
    def walk(v, depth=0):
        if depth > MAX_DEPTH:
            raise Limits(f"JSON is nested too deeply (limit {MAX_DEPTH} levels)")
        if isinstance(v, dict):
            return {k: walk(x, depth + 1) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x, depth + 1) for x in v]
        return pipe.restore(v, st) if isinstance(v, str) else v

    return walk(data)
