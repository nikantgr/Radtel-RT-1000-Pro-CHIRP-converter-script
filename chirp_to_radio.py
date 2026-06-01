#!/usr/bin/env python3
"""
chirp_to_radio.py
Convert CHIRP CSV to target radio programming software CSV format.

Tone Mode semantics per CHIRP developer documentation
(https://chirpmyradio.com/projects/chirp/wiki/DevelopersToneModes):

  (None)  → TX=None,              RX=None
  Tone    → TX=rtone,             RX=None          (carrier squelch)
  TSQL    → TX=ctone, RX=ctone    (same value both sides; has_ctone assumed)
  DTCS    → TX=dtcs,  RX=dtcs     (same code both sides; polarity from DtcsPolarity)
  TSQL-R  → TX=None,  RX=ctone    (squelch when tone IS present — "anti" squelch)
  DTCS-R  → TX=None,  RX=dtcs     (squelch when DCS IS present)

  Cross — uses CrossMode field:
    Tone->Tone  : TX=rtone,  RX=ctone
    ->Tone      : TX=None,   RX=ctone
    Tone->      : TX=rtone,  RX=None
    DTCS->Tone  : TX=dtcs,   RX=ctone
    Tone->DTCS  : TX=rtone,  RX=rx_dtcs (or dtcs if no has_rx_dtcs)
    DTCS->      : TX=dtcs,   RX=None
    ->DTCS      : TX=None,   RX=rx_dtcs (or dtcs)
    DTCS->DTCS  : TX=dtcs,   RX=rx_dtcs

DtcsPolarity: 2-char string. [0]=TX polarity, [1]=RX polarity. N=Normal, R=Inverted.
DCS output format: D023N, D754R, etc.

Assumptions:
- has_ctone=True  (most modern radios; ctone/cToneFreq is the operative TSQL value)
- has_rx_dtcs=False (conservative; dtcs/DtcsCode used for both TX and RX in DTCS mode)
- AM mode → Demodulation=AM, Bandwidth=Wide
- NFM     → Demodulation=FM,  Bandwidth=Narrow
- FM      → Demodulation=FM,  Bandwidth=Wide
- CH Mode = Analog for all (source data is entirely analog)

Duplex field:
  ""/"off" → TX = RX freq
  "+"      → TX = RX + Offset
  "-"      → TX = RX − Offset
  "split"  → TX = Offset field value (literal TX frequency)

Output CH = CHIRP Location. 1024 rows total; unused locations → empty row.
"""

import csv
import sys

OUTPUT_COLS = [
    "CH", "RX Freq", "TX Freq", "CH Mode", "RXTXLimit", "TX Power", "TOT",
    "Scan Add", "CH Alias", "ID Type", "CH ID", "Dual Slot", "Time Slot",
    "Color Code", "Promiscuous", "TX Politely", "TX Contacts", "RX TG List",
    "DMR Encryption", "RX CTC DCS", "TX CTC DCS", "CTC DCS Type",
    "Mute Code", "Busy Lock", "Demodulation", "Tail Tone", "Scrambler",
    "Bandwidth", ""          # trailing empty column to match target CSV
]

FIXED = {
    "RXTXLimit":      "RX+TX",
    "TX Power":       "Low",
    "TOT":            "120",
    "Scan Add":       "Add",
    "ID Type":        "Radio ID",
    "CH ID":          "1",
    "Dual Slot":      "Off",
    "Time Slot":      "1",
    "Color Code":     "1",
    "Promiscuous":    "Off",
    "TX Politely":    "Allow TX",
    "TX Contacts":    "All Call",
    "RX TG List":     "None",
    "DMR Encryption": "None",
    "CTC DCS Type":   "Normal",
    "Mute Code":      "0",
    "Busy Lock":      "Allow TX",
    "Tail Tone":      "55Hz No Shift",
    "Scrambler":      "Off",
    "":               "",
}

MAX_CH = 1024


# ── frequency helpers ─────────────────────────────────────────────────────────

def fmt_freq(f: float) -> str:
    return f"{f:.5f}"

def calc_tx(rx: float, duplex: str, offset: float) -> float:
    d = duplex.strip().lower()
    if d == "+":     return rx + offset
    if d == "-":     return rx - offset
    if d == "split": return offset   # Offset field contains literal TX freq
    return rx                         # "" or "off" → simplex


# ── tone helpers ──────────────────────────────────────────────────────────────

def fmt_ctcss(s: str) -> str:
    try:
        return f"{float(s):.1f}"
    except (ValueError, TypeError):
        return "None"

def fmt_dcs(code: str, pol: str) -> str:
    try:
        return f"D{int(code):03d}{pol.upper()}"
    except (ValueError, TypeError):
        return "None"

def get_tones(row: dict) -> tuple:
    """
    Return (rx_ctc_dcs, tx_ctc_dcs).
    Follows CHIRP DevelopersToneModes spec with has_ctone=True, has_rx_dtcs=False.
    """
    tone    = row.get("Tone",         "").strip()
    rtone   = row.get("rToneFreq",    "").strip()   # TX CTCSS tone
    ctone   = row.get("cToneFreq",    "").strip()   # RX/TSQL CTCSS tone
    dtcs    = row.get("DtcsCode",     "").strip()
    rx_dtcs = row.get("RxDtcsCode",   "").strip()
    pol     = row.get("DtcsPolarity", "NN").strip()
    cross   = row.get("CrossMode",    "").strip()

    tx_pol = pol[0] if len(pol) >= 1 else "N"
    rx_pol = pol[1] if len(pol) >= 2 else "N"

    # ── standard modes ────────────────────────────────────────────────────────

    if tone == "":
        return "None", "None"

    if tone == "Tone":
        # TX encodes rtone; receiver is carrier squelch
        return "None", fmt_ctcss(rtone)

    if tone == "TSQL":
        # has_ctone=True → operative value is ctone; TX=ctone, RX=ctone (same)
        val = fmt_ctcss(ctone)
        return val, val

    if tone == "DTCS":
        # has_rx_dtcs=False → operative value is dtcs; same code for TX and RX
        tx_val = fmt_dcs(dtcs, tx_pol)
        rx_val = fmt_dcs(dtcs, rx_pol)
        return rx_val, tx_val

    if tone == "TSQL-R":
        # Squelch when tone IS present (reverse); TX=None, RX=ctone
        return fmt_ctcss(ctone), "None"

    if tone == "DTCS-R":
        # Squelch when DCS IS present (reverse); TX=None, RX=dtcs
        return fmt_dcs(dtcs, rx_pol), "None"

    # ── cross mode ────────────────────────────────────────────────────────────

    if tone == "Cross":
        if "->" not in cross:
            print(f"  WARNING: Unrecognised CrossMode '{cross}', treating as no tone.",
                  file=sys.stderr)
            return "None", "None"

        tx_part, rx_part = cross.split("->", 1)
        tx_part = tx_part.strip()
        rx_part = rx_part.strip()

        # TX side
        if tx_part == "Tone":
            tx_val = fmt_ctcss(rtone)
        elif "DTCS" in tx_part:
            tx_val = fmt_dcs(dtcs, tx_pol)
        else:
            tx_val = "None"

        # RX side (has_rx_dtcs=False → use dtcs for DTCS modes)
        if rx_part == "Tone":
            rx_val = fmt_ctcss(ctone)
        elif rx_part == "DTCS":
            # has_rx_dtcs=False → use dtcs
            rx_val = fmt_dcs(dtcs, rx_pol)
        else:
            rx_val = "None"

        return rx_val, tx_val

    print(f"  WARNING: Unknown Tone mode '{tone}', treating as no tone.", file=sys.stderr)
    return "None", "None"


# ── mode helper ───────────────────────────────────────────────────────────────

def map_mode(chirp_mode: str) -> tuple:
    """Return (CH Mode, Demodulation, Bandwidth)."""
    m = chirp_mode.strip().upper()
    if m == "NFM": return "Analog", "FM", "Narrow"
    if m == "FM":  return "Analog", "FM", "Wide"
    if m == "AM":  return "Analog", "AM", "Wide"
    if m in ("USB", "LSB", "CW"): return "Analog", m, "Wide"
    print(f"  WARNING: Unknown CHIRP mode '{chirp_mode}', defaulting to FM/Wide.", file=sys.stderr)
    return "Analog", "FM", "Wide"


# ── main ──────────────────────────────────────────────────────────────────────

def convert(in_path: str, out_path: str):
    chirp = {}

    with open(in_path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            raw = row.get("Location", "").strip()
            if not raw.isdigit():
                continue
            loc = int(raw)
            if 1 <= loc <= MAX_CH:
                chirp[loc] = row
            else:
                print(f"  WARNING: Location {loc} outside 1-{MAX_CH}, skipped.", file=sys.stderr)

    out_rows = []
    for ch in range(1, MAX_CH + 1):
        base = {col: "" for col in OUTPUT_COLS}
        base["CH"] = str(ch)

        if ch not in chirp:
            out_rows.append(base)
            continue

        c = chirp[ch]
        base.update(FIXED)
        base["CH"] = str(ch)
        base["CH Alias"] = c.get("Name", "").strip()

        try:
            rx  = float(c["Frequency"])
            off = float(c["Offset"])
        except (ValueError, KeyError) as e:
            print(f"  WARNING: Bad frequency at Location {ch} ({e}), row cleared.", file=sys.stderr)
            out_rows.append({col: "" for col in OUTPUT_COLS} | {"CH": str(ch)})
            continue

        tx = calc_tx(rx, c.get("Duplex", ""), off)
        base["RX Freq"] = fmt_freq(rx)
        base["TX Freq"] = fmt_freq(tx)

        ch_mode, demod, bw = map_mode(c.get("Mode", "FM"))
        base["CH Mode"]      = ch_mode
        base["Demodulation"] = demod
        base["Bandwidth"]    = bw

        rx_ctc, tx_ctc = get_tones(c)
        base["RX CTC DCS"] = rx_ctc
        base["TX CTC DCS"] = tx_ctc

        out_rows.append(base)

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_COLS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(out_rows)

    print(f"Done. {len(chirp)} channels converted → {out_path}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(f"Usage: python {sys.argv[0]} <chirp_input.csv> <output.csv>")
        sys.exit(1)
    convert(sys.argv[1], sys.argv[2])
