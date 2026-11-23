# Clash AI offline experiments

## Train from scripted decisions

Run from the repository root with Python and NumPy installed.

```powershell
python train_factor_imitation.py --example decision-example.json
```

The simulator runs Hog 2.6 versus X-Bow 3.0 and records the scripted policy's decisions. The trainer learns play versus wait on all eligible decisions, a legal card on play decisions, and a placement among positions for the recorded card. A separate set of matches selects the play threshold by F1. Fresh scripted matches measure each decision, and the final checkpoint plays both decks against the script on the same 16 seeds used for the first neural run.

The JSON result contains split seeds, decision counts, game outcomes, and model weights. The placement audit supplies the teacher's card to isolate placement errors. Candidate coverage counts exact recorded placements present in the legal set.

## Decision records for computer vision

[decision-example.json](decision-example.json) is a labeled simulator decision in the `clash-decision-v1` format. Use it to check the field layout before annotating footage.

- `tick` is elapsed match time at 20 ticks per second. Record the visible state immediately **before** the action.
- `state` uses the simulator's public observation shape. It includes the observing seat, elapsed time, own elixir, visible board units and towers, crowns, hand, and next card. Collect wait examples on the same decision cadence as play examples. The simulator policy chooses every 10 ticks.
- `target` is `null` for wait or `[card_key, x, y]` for a play. Coordinates use the simulator's arena frame with blue at the bottom and tile units. Keep raw detection uncertainty in the source annotations. The trainer expects resolved labels and visible state.
- `legal_plays` lists candidate card and position combinations. The simulator currently generates these. A video adapter needs to derive them from the observed hand, elixir, and arena state before exporting a training record.
- Keep match IDs and balance versions with video records. Split by match before training so neighboring frames from the same game stay together. The example uses `match_seed` as its simulator match ID.

Use resolved training records as JSON Lines.

```powershell
python train_factor_imitation.py --train-jsonl pro-training.jsonl --output pro-imitation-results.json
```

That command still calibrates and evaluates against the simulator's scripted teacher. A separate held-out pro dataset is needed to measure agreement with pros.

## Controlled replay validation

For a real-game comparison, capture a friendly Hog 2.6 versus X-Bow 3.0 match with standard Princess Towers and base cards at known levels. Record both deck lists, starting tower HP, placement positions and times, final tower HP, and crowns. Export the actions in the shape used by `replay-validation.json` and run `python validate_replays.py --input supported-replays.json`. The bundled engine's partial replay checks do not establish real-game parity.
