# AI object masks

The optional backend is Meta SAM 2.1 Hiera Tiny, pinned to SAM 2 commit
`2b90b9f5ceec907a1c18123530e92e794ad901a4`. The official Tiny checkpoint is
verified by SHA-256 during setup. It supports point-prompted segmentation and
video propagation. Repository and model information: https://github.com/facebookresearch/sam2

## Apple Silicon setup

After the normal application setup, run from the project directory:

```bash
bash Setup_AI_macOS.command
```

This creates `.venv-ai`, installs PyTorch 2.5.1 / torchvision 0.20.1 and SAM 2,
and downloads the Tiny checkpoint into `models/` (~156 MB). Allow several GB of
disk space for dependencies. The GUI Python environment is unchanged. Internet
is needed for setup; inference and videos remain local. The model and AI runtime
are ignored by Git and must be installed separately on each computer.

Auto chooses MPS on Apple Silicon, otherwise CUDA when available, otherwise CPU.
MPS support in upstream SAM 2 is preliminary. If an MPS operation fails, choose
**AI device: CPU** and repeat. No CUDA extension, GPU compilation, bfloat16
or autocast is required. The Windows setup uses CPU wheels. The setup script
requires Python 3.10–3.12; on Windows run it with a compatible Python:
`python app/ai_setup.py`.

## Workflow

1. Open a video or image sequence and open **Draw / track mask…**.
2. Click **New AI object (click)**. Click inside the object in Source preview.
3. Wait for the red pixel mask. Further clicks include object regions;
   **Shift-click** excludes background. Corrections on the same frame retain
   earlier prompts. Esc finishes point selection.
4. Use **Track forward** to process to the end of the clip, or **Track backward**
   to process to the beginning. Frame limit defaults to 0 (To clip boundary). Set a
   positive limit only for a shorter run. Every consecutive source frame is processed;
   there is no sampling-rate or frame-skipping option. Inference still uses bounded memory batches.
5. Scrub or play to inspect results. To correct another frame, select the AI mask,
   choose AI mode and Draw mask, click the object there, then propagate again.
   Existing cached frames outside the replacement interval remain intact.

Use New AI object for another independently tracked object. Selection and tracking
are cancellable; cancellation/failure does not replace completed masks. Undo/Redo
restore previous results. Rectangle and Pen tools remain available for additional
exclusion areas; AI pixel masks themselves are refined with clicks rather than
polygon handles.

## Memory, cache and export

Working images have a maximum dimension of 768 pixels. SAM uses its native model
input size internally. Inference uses at most 16 frames per state, offloading
images and state to CPU. At a batch boundary the previous output mask initializes
the next overlapping batch. This limits memory but resets longer-term tracking
memory; inspect fast motion and occlusion boundaries. This is asynchronous
processing, not a promise of realtime inference on a MacBook Air.

The cached PNGs preserve holes and disconnected components. Playback reads the
nearest cached sample; it does not rerun AI or interpolate raster boundaries.
Unprocessed gaps between separate runs stay unmasked and are shown as gaps on the timeline. Every source frame is tracked, including fractional-FPS and variable-rate video. A vanished object can yield an empty
mask. Existing reconstruction results change only after a new solve.

Each operation writes an immutable cache under `projects/.ai_masks/`. A project
stores relative references to that cache, including historical cache references
used by Undo during the session. Copy the referenced cache directories with the
project when moving it to another computer; missing cache folders can be relinked
when opening. Do not remove caches used by saved projects. Failed-run logs are
kept there for diagnosis. Models, media and caches are not pushed to GitHub.

## Validation

`tests/validate_ai_masks.py` is an optional integration test requiring the AI
setup. It runs the real model on clicked test objects, refines with a negative
point, propagates across a batch boundary, exercises backwards video decoding,
checks project reopening, cache export, Undo/Redo and cancellation.
Windows CPU inference was tested during implementation. Physical Apple Silicon
MPS execution and performance still require a test on the target Mac.


## Live progress preview

Motion masks displays a small live preview of the latest completed AI frame with
a red mask overlay, percentage, completed/total frames, source timestamp, device,
processing rate and estimated remaining inference time. The source playhead stays
where you selected the object; the preview does not commit partial results.

Preparation and model loading show an indeterminate indicator. ETA appears after
three completed frames and uses elapsed inference time including batch setup.
It is an estimate and can increase when processing slows down. Cached overlapping
frames at batch boundaries are not counted twice. Backward tracking counts
completed work upwards while the source timestamp moves backwards.

Completion keeps the last preview at 100%. Cancel/error clears the provisional
preview and keeps previously completed project masks. Starting a new job clears
old progress; opening/new projects and Undo/Redo clear the temporary preview.

On macOS, Auto retries failed inference in a fresh CPU process. The first log stays in inference.log and the retry writes cpu-retry.log. Setup verifies two-frame CPU tracking. Use CPU directly to bypass MPS.
