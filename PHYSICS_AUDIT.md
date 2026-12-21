# Offline physics audit

Run `python physics_audit.py` from this directory. The script writes `physics-audit.json`.
Baseline is the bundled Python clashsim at commit 40c3a8f. This does not test RoyaleSim or a separate simulator checkout.

## Early endings and replay coverage

The early endings are **still present in normal gameplay**. They arise when simulated tower losses give one side a crown lead before the recording ends. The simulator correctly ends an uneven game at regulation or on the first overtime lead. The earlier validator dropped all subsequent commands, which prevented a full timeline comparison.

| Row | Recorded endpoint | Original simulated end | New natural end | New diagnostic endpoint | Commands in diagnostic |
|---|---:|---:|---:|---:|---:|
| 15 | 251.55 s | 198.95 s | 180 s | 251.55 s | 92/92 |
| 33 | 211.05 s | 180 s | 180 s | 211.05 s | 67/67 |

In commit 132d54b, row 15 ended when a Rocket destroyed the red Princess Tower after Goblin Barrel hits and Log chip damage. Some defensive Logs had already moved past the landing area. Row 33 lost a blue tower around 164.7 s after Giant Skeleton and Minion attacks. The defending Princess could never fire because the legacy export supplied zero damage. Firecracker had the same defect. The [legacy data](https://github.com/RoyaleAPI/cr-api-data/blob/master/docs/json/cards_stats.json) uses a decorative Princess projectile and a separate Firecracker explosion.

The update restores [Princess splash](https://liquipedia.net/clashroyale/Princess) and [Firecracker fragments](https://liquipedia.net/clashroyale/Firecracker), uses [Goblin Barrel deployment time](https://liquipedia.net/clashroyale/Goblin_Barrel), and applies the [June Log tower adjustment](https://supercell.com/en/games/clashroyale/blog/release-notes/june-balance-changes-2026/). The fragment fan and recoil are approximate. The old air-defense failure is resolved, but ranged troops can now remain uncontested for too long. In both updated games red loses a tower before regulation ends, at 159.50 and 140.85 s respectively. Row 15 is further from the recorded endpoint. The logs do not show the real positions, intermediate HP or exact defense timings needed to distinguish pathing, missed counters and variant effects.

### Two separate comparisons

- **Natural play** uses the original match rules. Compared with 132d54b, absolute HP error across 30 tower values fell from 30,439 to 25,456 (16.4%). Applied commands fell from 182 to 174 of 223. Exact crown scores rose from 0/5 to 1/5. The shorter timeline confounds that HP improvement.
- **Timeline diagnostic** keeps the first simulated verdict, then allows the evaluator to continue through a crown lead. It stops at king destruction, maximum match duration, or the recorded endpoint. Post-verdict actions are counterfactual and never count toward natural match accuracy. It applied 222/223 commands with zero discarded after early finishes. The remaining command was an unconfirmed hero ability. The diagnostic HP error was 29,807.

Run `python physics_audit.py` for both results. Use `python validate_replays.py --input replay-validation.json --allow-unsupported --follow-timeline` for a standalone diagnostic. Omit `--follow-timeline` for normal play. The JSON records the first verdict and all tower losses. Compare the current run with `git show 132d54b:physics-audit.json` for the preceding snapshot. Historical sections below refer to the earlier runs.

## Historical targeting, movement, timing and orientation

The previous score of 48,524 included a lane-label mismatch. The validator now maps simulated towers back to raw replay X when the recording marks inversion. The transform agrees with the raw and native X coordinates on all available placements. Row 15 supports the interpretation because the concentrated Rocket and Goblin Barrel casts hit the opposite native lane from the reported damaged tower. The replay data does not independently specify the final HP convention, so a one-lane recording would help confirm it.

Re-scoring the saved prior results without changing gameplay reduces total absolute HP error to 33,658. The updated engine scores 30,439, a further 9.6% reduction. Mean absolute HP error per tower fell from 1,121.9 to 1,014.6 on the corrected basis. Only three of five games improved. The exact crown scores deteriorated from 1/5 to 0/5. No game matched all tower HP values.

| Row | Old published error | Old error with corrected lanes | New error | Commands applied before → after |
|---|---:|---:|---:|---:|
| 15 | 16,221 | 1,355 | 1,850 | 84 → 66 |
| 25 | 3,408 | 3,408 | 4,953 | 44 → 44 |
| 33 | 8,738 | 8,738 | 7,382 | 67 → 53 |
| 1365 | 9,728 | 9,728 | 6,383 | 11 → 11 |
| 4254 | 10,429 | 10,429 | 9,871 | 8 → 8 |
| Total | 48,524 | 33,658 | 30,439 | 214 → 182 |

Rows 15 and 33 ended 52.6 and 31.05 seconds before their respective comparison times. This left 40 commands after the simulated finishes. One unsupported ability was skipped. Across the remaining three games with unchanged command coverage, error fell from 23,565 to 21,207 (10.0%). Those games include two recorded three-crown finishes that the engine still misses. Neither comparison is a held-out estimate.

- Targeting now drops invalid or out-of-range defender locks before scanning, retains valid locks and uses the current target to break equal-distance ties. The controlled check moves a live target beyond range while a replacement is nearby.
- Ground units choose bridges using approach and exit distances. They stay on the current bridge while crossing and steer around solid buildings. A Knight starting directly behind its own Princess Tower used to advance about 1.8 tiles in 10 seconds. It now advances about 9.1 tiles in the same test. Local obstacle avoidance can still fail in crowded layouts.
- The first attack uses hit interval minus preload with a minimum of one simulation tick. Cooldowns advance while idle. See [RoyaleAPI on first hits](https://royaleapi.com/blog/secret-stats?lang=en). Controlled first attacks take 0.50 s for Knight and 0.60 s for Hog Rider. The tests distinguish projectile launch from impact.
- In sequential runs, timing alone scored 30,101 on corrected lanes. The targeting change left that score unchanged. Routing raised it by 338 HP to 30,439 while resolving the stuck-unit test. The effects depend on update order. Retain the timing and routing caveats when using this simulator for training.

The current audit reads `physics-pre-movement.json` and writes `physics-audit.json`. Re-run with `python physics_audit.py`. Run `python simulator/clashsim/tests/test_engine.py` and `python -m unittest test_replay_variants` for 34 engine tests and five replay tests. The next useful comparison is a timestamped video of the first tower loss in rows 15 and 33. These command logs alone cannot verify intermediate movement, targeting or per-hit timestamps.

## Historical card coverage and damage update

The same five usable replays produced 22.3% less absolute tower HP error after adding card support. Mean error across all 30 final tower values fell from 2,080.6 to 1,617.5 HP. Four matches improved and one got worse. Both runs matched the exact crown scores once and all six tower HP values zero times.

| Row | Commands before | Commands now | HP error before | HP error now |
|---|---:|---:|---:|---:|
| 15 | 25/92 | 84/92 | 16,463 | 16,221 |
| 25 | 28/44 | 44/44 | 3,359 | 3,408 |
| 33 | 33/67 | 67/67 | 13,534 | 8,738 |
| 1365 | 8/11 | 11/11 | 16,458 | 9,728 |
| 4254 | 6/9 | 8/9 | 12,604 | 10,429 |
| Total | 100/223 | 214/223 | 62,418 | 48,524 |

The simulator ended before eight remaining commands in row 15. One ability activation in row 4254 lacked an authoritative source and was skipped. Unplayed cards and unsupported variant keys remain visible in the deck diagnostics. Row 4089 still lacks starting tower levels and stays excluded.

The replay driver now resolves a base action to one matching deck entry and keeps its recorded level. It labels all 59 variant plays. Of those, 52 use base behavior because the special effects are unimplemented. For Goblin Barrel and Skeletons, a known form overrides the two-cycle assumption. The logs have unknown forms, so five base plays and two evolved barrels were inferred. The evolved barrel mirrors a decoy group across the arena. Evolved Skeletons replicate on attack up to eight. No inferred evolved Skeletons occurred in these matches. Strict replay validation still rejects variant decks.

With cycle inference disabled the total error was 48,021, or 503 HP lower. This difference concerns only one match. Check actual evolution timing and decoy landing positions before relying on the inferred cycle. The main comparison keeps inference on. The results reflect combined changes to action coverage and mechanics. They do not isolate improvements in movement physics.

### Calibration and limitations

- The June 2026 [Supercell spell changes](https://supercell.com/en/games/clashroyale/blog/release-notes/june-balance-changes-2026/) anchor level 11 tower damage. The replay profile uses rounded 25% Fireball damage. It gives 172 at level 11 and 275 at level 16, matching the total King HP loss in row 1365. This row informed calibration and cannot independently verify it. [September changes](https://supercell.com/en/games/clashroyale/blog/release-notes/september-balance-changes-2027/) further reduced Fireball tower damage. The selected profile applies to all games in this checkout.
- A Balloon drops one bomb at its death position. Controlled tests verify the three-second delay, radius, friendly exclusion, and 240/384 damage at levels 11/16. No eligible match used Balloon. See [Balloon attributes](https://liquipedia.net/clashroyale/Template%3AAttributes/Balloon).
- New base cards include Rocket, Lightning, Earthquake, Freeze, Goblin Barrel and Berserker. Projectile travel, strike timing, hitboxes, deployment geometry, status effects and some per-level scaling are approximations. Freeze only had a play in the excluded match. Sources include [RoyaleAPI data](https://github.com/RoyaleAPI/cr-api-data/blob/master/docs/json/cards_stats.json), [Berserker](https://liquipedia.net/clashroyale/Berserker), [Lightning](https://liquipedia.net/clashroyale/Lightning), [Earthquake](https://liquipedia.net/clashroyale/Earthquake), [Goblin Barrel evolution](https://liquipedia.net/clashroyale/Goblin_Barrel_Evolution) and [Skeletons evolution](https://liquipedia.net/clashroyale/Skeletons_Evolution).
- Run `python simulator/clashsim/tests/test_engine.py` and `python -m unittest test_replay_variants`. The saved comparison input is `physics-pre-cards.json`. Repeating the audit also runs the no-inference comparison.

## Historical results after the three earlier fixes

The absolute final HP error summed over six towers in five partial matches fell from 63,048 to 62,418. Mean absolute error per tower fell from 2,101.6 to 2,080.6 (1.0%). Both runs matched crowns in 1/5 games and all six tower values in 0/5 games. The same commands were applied in both runs.

All 630 HP of improvement came from row 33. Its opponent right Princess Tower ended at 3,388 instead of 4,018 against a recorded 0. Disabling the fuse delay alone restored 4,018. The match included four Giant Skeleton plays. This is a small sample with missing actions, so it cannot establish general accuracy. The replay logs contain no independent fuse timestamps.

| Controlled check | Before | After |
|---|---:|---:|
| Giant Skeleton and Bomb Tower first damage | 1 tick | 60 ticks |
| Skeleton Barrel container first damage | 1 tick | 12 ticks |
| Displacement from a defeated Knight | 0.30 tiles | 0 tiles |
| Unresolved victims in two entity orders | 1 and 0 | 0 and 0 |

Run `python simulator/clashsim/tests/test_engine.py` to check the fixes. All 23 tests passed, including three new regression tests that failed on the original engine. The final-tick test checks that a death blast scores before overtime. Compare the saved `physics-baseline.json` with `physics-pre-cards.json` for the earlier comparison.

## Original replay coverage

The two bundled inputs contain six distinct matches. Row 4089 has level 0 for both towers and is excluded because the engine would silently use the lowest HP table entry. The remaining five have level 16 towers. The validator uses recorded commands at 20 Hz and bypasses hand and elixir validation.

| Row | Applied / recorded | Skipped | After simulated end | First skipped (s) | Recorded crowns, team vs opponent | Simulated |
|---|---:|---:|---:|---:|---|---|
| 15 | 25 / 92 | 33 | 34 | 9.90 | 0–1 | 0–1 |
| 25 | 28 / 44 | 16 | 0 | 18.90 | 1–0 | 0–0 |
| 33 | 33 / 67 | 20 | 14 | 15.55 | 1–0 | 0–1 |
| 1365 | 8 / 11 | 3 | 0 | 9.75 | 3–0 | 0–0 |
| 4254 | 6 / 9 | 3 | 0 | 28.30 | 0–3 | 0–0 |

No match reproduced all final tower HP. Only 100/223 commands ran. The validator skipped 75, and two simulated matches ended before 48 further commands. These counts measure replay coverage. They cannot establish a physics error rate. Some skips come from base action names paired with evolution or hero deck entries. Verify card form before substituting a base card. Check left/right orientation against a known single-lane hit before interpreting lane errors.

### Original Fireball calibration candidate

Row 1365 contains a level 16 opponent Fireball at 16.20 s aimed at (10.5, 0.5). Assuming the engine's 7,728 starting King HP, the recorded 7,453 final HP implies 275 total damage. Replaying only that spell deals 1,101 × 0.30 = 330.3. This exceeds the entire recorded loss by 55.3. The replay lacks per-hit measurements. Verify starting HP, balance version, and the tower damage multiplier in a controlled single-cast recording before changing stats.

## Pre-fix engine behavior

These probes check internal consistency independently of replay accuracy.

- Giant Skeleton and Bomb Tower bombs damage a frozen Knight one tick after spawning (0.05 s). The data specifies 60 ticks (3 s) for deployment. Skeleton Barrel's container also hits on tick 1 with 12 ticks configured. These zero-HP entities bypass the deployment countdown in `Game.step` and enter `_resolve_deaths` immediately. Verify the intended fuse times on video. Balloon lists a bomb with spawn count zero and produced no explosion in 4 s. Check the data importer's spawn-count handling.
- A zero-HP Knight pushes a frozen live Knight 0.30 tiles before cleanup. The collision pass runs before death resolution and includes both units. Exclude defeated units from collision pairs and check knockback separately.
- An Ice Golem's death blast kills a 1-HP Knight. If the Knight was inserted first, it stays in the entity list at zero HP until the next pass. Reversing the order removes it immediately. Resolve chained deaths to completion and check crown timing on the final regulation tick.

## Next measurements

Record a level-matched single Fireball and an isolated death bomb beside a stationary target. Capture starting HP, first damage frame, death frame, frame rate and game version. For pathing, record a single undefended Hog Rider from a known tile, tracking bridge entry, first tower contact and each hit. The bundled command logs have no frame-by-frame positions. Keep these measurements separate from policy training.
