# ROADGUARD AI — Camera-independent road safety prototype

**Tagline:** Prevent. Protect. Rescue.

A smartphone-first Progressive Web App (PWA) prototype for the IIT Madras Road Safety Hackathon. It demonstrates a unified approach across:
1. Safer speeds and rural/highway road risk.
2. Two-wheeler rider and pedestrian protection.
3. Post-crash incident verification and emergency coordination.

## Features in this prototype

- Responsive desktop/mobile interface.
- Installable PWA with a service worker for basic offline app-shell use.
- Optional browser geolocation and GPS speed estimate.
- Optional device-motion anomaly prompt (permission and hardware dependent).
- Community reports: potholes, poor visibility, obstruction, unsafe crossing, near-miss and speeding concern.
- Explainable illustrative Road Risk DNA score.
- Schematic report map (not a geographic map).
- Simulated accident workflow with verification/cancel states.
- Local browser persistence and JSON export.
- Guided demo data for presentations.

## Run locally

The service worker requires localhost or HTTPS. From this folder:

### Python
```bash
python -m http.server 8000
```
Open `http://localhost:8000`.

### Node.js (if installed)
```bash
npx serve .
```

To test on a phone over the same Wi-Fi, run a local server bound to `0.0.0.0` and open the computer's LAN IP from the phone. Browser geolocation and motion permissions may require HTTPS on non-localhost origins. For a public demo, host on an HTTPS static host.

## Suggested demo script (2 minutes)

1. Open Overview and explain the three protection layers.
2. Click **Run guided demo**. Explain the sample speed-risk, near-miss and pothole signals.
3. Open **Risk map** and show the schematic hazard pins.
4. Open **Report hazard**, submit a sample report, and show risk index updates.
5. Open **Emergency response**, simulate a suspected accident, then choose false alarm or demo confirmation.
6. Export the JSON report.
7. Explain that GPS and motion sensor monitoring are optional and permission-based.

## Architecture

- Frontend: vanilla HTML, CSS and JavaScript.
- Data: browser localStorage (device-local; not cloud synchronized).
- Location: browser Geolocation API, only after user action/permission.
- Motion: DeviceMotion API, where supported and permitted.
- Offline: service worker caches the app shell.
- No paid APIs, accounts, camera feed, server, or external AI inference are required.

## Important limitations / safety disclaimer

This is a hackathon demonstration prototype, not a certified road-safety product or emergency service.

- It does not contact 112, ambulance services, hospitals, police or emergency contacts.
- The accident workflow is simulated and requires human verification.
- A motion anomaly is not proof of a crash. False positives and missed events are possible.
- GPS speed and location may be inaccurate.
- The map is schematic, not a real road map or surveyed hazard map.
- Risk index is an illustrative heuristic, not a statistically validated probability.
- No real pedestrian/vehicle detection is performed without cameras or cooperative external devices.
- Data remains in the current browser profile unless exported; browser data may be cleared.
- Do not use this app to decide whether to seek emergency assistance. In India, call 112 directly for a real emergency.

## Before any real-world pilot

A production system would need secure backend services, consent and privacy review, authenticated user identities, abuse prevention, report moderation, corroboration, calibrated sensor models, false-alarm handling, reliable notification delivery, responder/hospital partnerships, field validation, security testing, accessibility testing and legal/regulatory review. Never automatically dispatch emergency services based solely on an unverified phone sensor event.

## Suggested next engineering phases

1. Add authenticated backend and consented cloud synchronization.
2. Add real geographic map tiles and geospatial clustering.
3. Calibrate near-miss and crash-event models using ethically sourced, labelled datasets.
4. Add opt-in trusted contacts and verified notification delivery.
5. Integrate with emergency response only through formal authorized partnerships.
6. Conduct controlled field trials and independent safety evaluation.
