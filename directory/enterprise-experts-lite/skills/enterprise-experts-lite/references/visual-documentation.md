# Diagrams, Screenshots and Visual Regression

<!-- Generated from the full skill by the Lite build tool. Edit the source there, then rebuild. -->

Two different things, never mixed:

- **Evidence**: diagrams derived from the code, and screenshots captured from the running application.
- **Illustration**: target designs, annotated explanations, optional 3D or stylised presentation graphics.

An illustration is labelled Proposed or Illustration and is never presented as proof that a feature works. A mockup is not a screenshot.

## Diagrams

Draw the module dependency graph from the import statements and the database diagram from the schema or model files (both Observed), in Mermaid, and the rest from what you inspected. Label each diagram:

| Label | Meaning |
|---|---|
| Verified | Confirmed by something that ran (for example a trace or a request log) |
| Observed | Derived from code or configuration you read |
| Inferred | Reasoned; say from what |
| Proposed | A target or recommended design, not the current system |

Useful diagrams, only where the project has the thing: system context and containers (C4), API and service interactions for the critical journeys (sequence), data flow with trust boundaries (for the threat model), deployment and infrastructure, state machines for key entities. Keep them readable: one idea per diagram, at most about fifteen nodes, real names from the code. After verified code changes, update the affected diagrams.

Charts of measurements (benchmarks, scores over time) use only numbers that exist in the evidence.

## Real screenshots

Only when the capability matrix says `visual documentation: yes` and the interface can actually be run (intake `ui_run`, an allowed environment). No interface, or it cannot be run here: no screenshots, and UI checks that needed them are Not assessed.

1. Start the app locally or use the staging address the user allowed. Use a test account with no real personal data.
2. Capture with a browser tool, and record the command, its exit code and the image path in the evidence log (a capture that failed is not evidence of how the page looks):
   Save each image under `screenshots/raw/` in the review folder, named as in step 4.
   - Use only a browser tool that is already set up for the project or on this machine. If there is none, the check is Not assessed; for setting one up, point the user to that tool's own instructions.
   - Desktop: a 1440 by 900 viewport. Tablet: 768 by 1024.
   - Phone: emulate a real device profile, for example a Pixel 7. A narrow viewport alone does not behave like a phone browser and will hide problems such as a missing viewport meta tag. iPhone profiles need WebKit to be present already.
   - Take both a viewport capture (what the user sees first) and, where the page is long, a capture of the full page. If the full-page image is wider than the viewport, the page overflows: that is a finding.
   - Dark mode: capture again with the dark colour scheme. Arabic and other right-to-left pages: capture them as their own pages.
   - A screenshot shows how a page looks in one state. It cannot show that a journey works. To verify a journey (type, click, check the result), write a small Playwright script in `probes/` in the review folder, run it and record the command, its exit code and its output in the evidence log, and have it save state captures as it goes. Measurements such as contrast ratios and touch-target sizes can be computed in the same script from the page's computed styles when no accessibility scanner is present.
3. Before saving anything that will be shared, make sure no personal data, tokens or keys are visible. Use seeded test data rather than editing the image.
4. Name captures `PAGE-SIZE`, where size is desktop, tablet, mobile or a device name, followed by `-dark` and `-STATE` when they apply, lowercase with dashes, for example `checkout-pixel7-after-submit`. A right-to-left page is its own page name (`home-ar-mobile`).
5. Never edit, crop to mislead, or redraw a capture. Annotated copies (numbered callouts) are saved as separate files and described as annotated.

Mobile apps: use the platform's own tools (simulator or device screenshots) when available; otherwise Not assessed.

## Visual regression

This edition cannot compare images pixel by pixel. Keep the captures the user approved in
`enterprise-review/visual-baselines/`, beside the dated review folders. To compare, open the approved capture
and the new one, describe every difference you can see, and label the result Observed. Only the user decides
that a look is right: show a first capture to them and record who approved it and when.

A difference is not automatically a defect: if it was intended and the user approves, the new capture becomes
the baseline; otherwise it is a finding for UI/UX (13). After an approved UI fix, capture again, compare, and
refresh the screenshots used in documentation. Record the commit each capture was taken from.
