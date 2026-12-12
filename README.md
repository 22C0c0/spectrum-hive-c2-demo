# Spectrum Hive — C2 Command Console (Demo)

Interactive single-page prototype for a **Spectrum Hive** Command & Control (C2) dashboard focused on AI-native multi-modal drone sensing and radio spectrum analytics (0–6 GHz).

## Highlights

- Tactical dark-mode C2 layout (command bar, airspace/radar panel, RF spectrum analyzer, threat feed, resilience/ops panels)
- Animated RF spectrum view (0–6 GHz) with band markers and signal classification overlays
- Live waterfall display and clickable signal inspector
- Tri-modal fusion indicators (RF / Acoustic / Video-EO)
- **Run Live Scan Simulation** button to trigger a staged detection scenario

## Run locally

This is a self-contained static demo (no build step).

```bash
# from this folder
python3 -m http.server 8765
```

Then open: <http://localhost:8765/index.html>

You can also open `index.html` directly in a browser.

> Note: The demo loads React, Tailwind CSS, Babel, and fonts from CDNs, so an internet connection is required.
