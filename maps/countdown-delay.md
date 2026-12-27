# Example Map — Countdown and delay of game

Story: #3
DoR version: 1

## Rules and examples

### R1 — Each situation has a 20-second countdown
- E1.1 The situation appears on screen → the countdown starts at 20 seconds
- E1.2 The page is reloaded with 12 seconds left → back to the start page, and the drive is lost

### R2 — Running out of time is a delay of game, and the down is replayed
- E2.1 2nd and 12 to midfield, ball on your own 13, no call in time → "Delay of game, loss of 5 yards", "2nd and 17 to midfield, ball on your own 8"
- E2.2 1st and goal, ball on their 23, no call in time → "Delay of game, loss of 5 yards", "1st and goal, ball on your own 22"

### R3 — A wrong play number is an immediate delay of game
- E3.1 Play 9 is called → delay of game, same yardage and message as running out of time
- E3.2 Play 5 is called → the same
- Replaces the earlier rule (reject and keep the clock running). Simpler for the MVP.

### R4 — Penalty yardage is whole yards and never causes a safety
- 5 yards, or half the distance to the own goal line inside the own 10
- E4.1 1st and 20 to midfield, ball on your own 5, no call in time → "Delay of game, loss of 3 yards", "1st and 23 to midfield, ball on your own 2"
- E4.2 Ball on the own 1 → ball stays on the own 1, "Delay of game"

## Questions
None open.

## Mandatory question types
- Empty/zero case: asked (E4.2)
- Boundaries: asked (E4.1, E4.2)
- Special cases: asked (E3.1)
- Interactions: asked (E1.2, E2.2, and E6.1 of the one-drive story)
