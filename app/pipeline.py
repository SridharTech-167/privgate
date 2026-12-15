"""Redaction pipeline: detect -> generalise -> pseudonymise, and restore."""
import os, re, secrets
from dataclasses import dataclass, field
from . import detectors, generalise
from .vault import Vault

_TOKEN_RX = re.compile(r"\[([A-Z_]+_\d+)(?::[^\]]*)?\]")


@dataclass
class State:
    sid: str
    data: dict[str, str]
    new: dict[str, str] = field(default_factory=dict)

    def counter(self, label: str) -> int:
        n = sum(1 for k in {**self.data, **self.new} if k.startswith(f"[{label}_"))
        return n + 1

    def find(self, label: str, original: str) -> str | None:
        for k, v in {**self.data, **self.new}.items():
            if k.startswith(f"[{label}_") and v.lower() == original.lower():
                return k
        return None


class Pipeline:
    def __init__(self, vault: Vault, date_mode: str | None = None):
        self.vault = vault
        self.date_mode = date_mode or os.getenv("DATE_MODE", "shift")  # shift | month

    def open(self, sid: str | None) -> State:
        if not self.vault.alive(sid):
            sid = self.vault.new_session()
        data = self.vault.load(sid)
        if "__offset__" not in data:
            off = secrets.choice([-1, 1]) * (3 + secrets.randbelow(28))
            self.vault.put(sid, "__offset__", str(off))
            data["__offset__"] = str(off)
        return State(sid, data)

    @staticmethod
    def _resolve(spans):
        keep = []
        for s in sorted(spans, key=lambda s: (-(s[1] - s[0]), s[2] != "PERSON", s[0])):
            if all(s[1] <= k[0] or s[0] >= k[1] for k in keep):
                keep.append(s)
        return sorted(keep)

    DIRECT = set(detectors.LABELS.values())
    # Exposure index (heuristic): direct identifier = 3, raw role/site/date = 1.
    # After redaction: tokenised direct = 0, generalised role/site = 0.25, month-level date = 0.25, shifted date = 0.75.

    def analyze(self, text: str, st: State, date_mode: str | None = None):
        """Redact one text. Returns (redacted_text, items); items carry offsets into the original text."""
        mode = date_mode or self.date_mode
        spans = (detectors.detect(text) + generalise.find_roles(text)
                 + generalise.find_sites(text) + generalise.find_dates(text))
        items = []
        for start, end, label in self._resolve(spans):
            original = text[start:end]
            direct = label in self.DIRECT
            if label == "DATE" and mode == "shift":
                shifted = generalise.shift_date_text(original, int(st.data["__offset__"]))
                if not shifted:
                    continue
                st.new["DATE::" + shifted] = original
                repl, after = shifted, 0.75
            else:
                key = st.find(label, original)
                if not key:
                    key = f"[{label}_{st.counter(label)}]"
                    st.new[key] = original
                hint = generalise.hint_for(label, original)
                repl = key[:-1] + (f":{hint}]" if hint else "]")
                after = 0.0 if direct else 0.25
            items.append({"start": start, "end": end, "type": label, "kind": "direct" if direct else "indirect",
                          "original": original, "sent": repl, "before_w": 3.0 if direct else 1.0, "after_w": after})
        out, cur = [], 0
        for it in items:
            out += [text[cur:it["start"]], it["sent"]]
            cur = it["end"]
        out.append(text[cur:])
        return "".join(out), items

    def field(self, text: str, st: State, label: str):
        """Tokenise a whole value whose field name says what it is (e.g. JSON key "email")."""
        if len(text.strip()) < 2:
            return text, []
        key = st.find(label, text)
        if not key:
            key = f"[{label}_{st.counter(label)}]"
            st.new[key] = text
        return key, [{"start": 0, "end": len(text), "type": label, "kind": "direct", "original": text,
                      "sent": key, "before_w": 3.0, "after_w": 0.0, "via": "field"}]

    def redact(self, text: str, st: State, report: list, date_mode: str | None = None) -> str:
        out, items = self.analyze(text, st, date_mode)
        report += [{"type": i["type"], "sent": i["sent"]} for i in items]
        return out

    def commit(self, st: State) -> None:
        for k, v in st.new.items():
            self.vault.put(st.sid, k, v)
        st.data.update(st.new)
        st.new = {}

    def restore(self, text: str, st: State) -> str:
        data = {**st.data, **st.new}
        dates = {k[6:]: v for k, v in data.items() if k.startswith("DATE::")}
        if dates:  # single pass so restored values are never re-matched
            rx = re.compile("|".join(re.escape(k) for k in sorted(dates, key=len, reverse=True)))
            text = rx.sub(lambda m: dates[m.group(0)], text)
        return _TOKEN_RX.sub(lambda m: data.get(f"[{m.group(1)}]", m.group(0)), text)

    @staticmethod
    def scan_response(text: str) -> list[str]:
        """Flag direct identifiers the model produced on its own (leaks/hallucinations)."""
        return sorted({label for _, _, label in detectors.detect(text)})
