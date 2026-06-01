# chirp_to_radio.py — CHIRP → Radtel RT-1000-Pro CPS CSV Converter

Converts a CHIRP-exported CSV file into the channel list CSV format accepted by the Radtel RT-1000-Pro CPS (Customer Programming Software).

---

## Requirements

- Python 3.7 or later
- No third-party packages required (standard library only)

---

## Step 1 — Export the channel list from CHIRP

> Verified procedure per [CHIRP CSV HowTo](https://chirpmyradio.com/projects/chirp/wiki/CSV_HowTo).

### Option A — From a connected radio (recommended)

1. Connect the radio to the PC with the correct programming cable and driver installed.
2. Open CHIRP.
3. **Radio → Download From Radio** — select the correct port, vendor, and model. Click **OK**.
4. CHIRP downloads the image into a new tab.
5. **File → Export** — choose a filename ending in `.csv`. Click **Save**.

### Option B — From an existing CHIRP image file (`.img` / `.chirp`)

1. Open CHIRP.
2. **File → Open** — select your existing image file.
3. **File → Export** — save as `.csv`.

### Option C — Starting from scratch (no radio attached)

1. Open CHIRP.
2. **File → New** — creates an empty generic CSV tab.
3. Enter at least one channel (e.g. frequency `146.520`) to populate the header row.
4. **File → Export** — save as `.csv`.
5. Edit the CSV in a spreadsheet editor; ensure comma separation (not semicolon) and keep all column headers intact.
6. Re-open in CHIRP (**File → Open**) to validate before converting.

> **Important:** The `Location` column must always be the first column. All field values must follow CHIRP's accepted formats. Frequencies are in MHz. The `Duplex` field accepts only: blank, `+`, `-`, or `split`. Do not alter the header row.

---

## Step 2 — Run the converter

```
python chirp_to_radio.py <chirp_input.csv> <output.csv>
```

**Example:**

```
python chirp_to_radio.py my_channels_chirp.csv rt1000pro_channels.csv
```

The script reads up to **1024 channel locations** (CHIRP `Location` field, 1–1024). Locations outside that range are skipped with a warning. Unused locations produce empty rows in the output — this matches the RT-1000-Pro CPS channel table structure.

Progress and any warnings are printed to `stderr`. On success:

```
Done. 142 channels converted → rt1000pro_channels.csv
```

---

## Step 3 — Import the output CSV into the RT-1000-Pro CPS

> **Note:** Radtel does not publish a CPS user manual for the RT-1000-Pro. The import procedure below reflects the standard pattern used across other Radtel CPS versions (RT-880, RT-4D, RT-860). Verify against your installed CPS version. The exact menu label may differ.

1. Open the RT-1000-Pro CPS software.
2. Read the current codeplug from the radio first (**Radio → Read**), or open an existing codeplug file. This ensures all non-channel settings (zones, contacts, etc.) are preserved.
3. Navigate to the **Channel** (or **Channels**) tab.
4. Locate the **Import** button, typically at the lower-right of the channel list panel.
5. Select the `output.csv` file produced by this script.
6. Verify the channel list in the CPS.
7. Write to the radio: **Radio → Write**.

> **Tip:** Always export/read the current codeplug before importing. Writing a CSV-only codeplug will overwrite DMR contacts, zone assignments, and scan lists unless they were already set in the CPS session.

---

## What the converter does

| CHIRP field | RT-1000-Pro CPS field | Notes |
|---|---|---|
| `Location` | `CH` | 1–1024 |
| `Frequency` | `RX Freq` | MHz, 5 decimal places |
| `Duplex` + `Offset` | `TX Freq` | Simplex, +/−offset, or split TX |
| `Name` | `CH Alias` | |
| `Mode` | `Demodulation` + `Bandwidth` | NFM→FM/Narrow, FM→FM/Wide, AM→AM/Wide |
| `Tone` / CTCSS / DCS fields | `RX CTC DCS` + `TX CTC DCS` | Full CHIRP ToneMode spec supported |
| *(all channels)* | `CH Mode` | Fixed: `Analog` |
| *(all channels)* | `TX Power` | Fixed: `Low` — **change after import if required** |
| *(all channels)* | `TOT` | Fixed: `120` (seconds) |
| *(all channels)* | `Scan Add` | Fixed: `Add` |

### Tone mode mapping

The script implements the full CHIRP [DevelopersToneModes](https://chirpmyradio.com/projects/chirp/wiki/DevelopersToneModes) specification:

| CHIRP Tone | TX CTC DCS | RX CTC DCS |
|---|---|---|
| *(none)* | None | None |
| Tone | CTCSS value | None |
| TSQL | CTCSS value | CTCSS value (same) |
| DTCS | DCS code (TX polarity) | DCS code (RX polarity) |
| TSQL-R | None | CTCSS value |
| DTCS-R | None | DCS code |
| Cross | Per `CrossMode` field | Per `CrossMode` field |

DCS codes are formatted as `D`+3-digit code+polarity character, e.g. `D023N`, `D754R`.

---

## Known limitations

- **TX Power is always set to `Low`** — the script has no CHIRP equivalent to map from. Change manually in the CPS after import if higher power is needed.
- **All channels are set to `Analog` / `CH Mode`** — the source data is assumed to be entirely analog. DMR channels cannot be created from CHIRP data.
- **`has_rx_dtcs` assumed `False`** — for Cross modes involving RX DTCS, `DtcsCode` is used for both TX and RX (conservative assumption for maximum compatibility).
- **Maximum 1024 channels** — matches the RT-1000-Pro channel capacity. CHIRP locations above 1024 are discarded with a warning.
- **Non-standard modes** (`USB`, `LSB`, `CW`) — passed through to `Demodulation` as-is with `Bandwidth = Wide`. Verify CPS acceptance.

---

## Warnings

Warnings printed to `stderr` during conversion are non-fatal. Each affected channel row is still written (either cleared or with a fallback value). Review all warnings before importing into the CPS.

| Warning | Cause | Effect |
|---|---|---|
| `Bad frequency at Location N` | Non-numeric `Frequency` or `Offset` | Row written as empty |
| `Location N outside 1-1024` | CHIRP location out of range | Row skipped entirely |
| `Unknown Tone mode '...'` | Unrecognised `Tone` field value | Tones set to `None` |
| `Unrecognised CrossMode '...'` | `CrossMode` field missing `->` | Tones set to `None` |
| `Unknown CHIRP mode '...'` | Unrecognised `Mode` field value | Defaults to FM/Wide |

---


