# Example Map — Play one drive

Story: #2
DoR version: 1

Exception accepted (2026-12-27): R2 and R5 keep four examples each, over the limit of three.

## Rules and examples

### R1 — The start page has a start button and the version
- E1.1 Nothing has been started → a start button and the version
- Where the version sits is decided during implementation, looking at the screen
- The game plan and the playbook are not shown; the play caller has them elsewhere

### R2 — Before every play, the situation is shown
- E2.1 A new drive → "1st and 20 to midfield, ball on your own 5"
- E2.2 After crossing midfield → "1st and goal, ball on their 18"
- E2.3 From the own 5, a gain of exactly 20 lands on midfield → it counts as crossing: "1st and goal, ball on midfield"
- E2.4 A gain lands exactly on the goal line → touchdown
- Every drive starts on the own 5, first down

### R3 — A call shows the play, the result, then the next situation
- E3.1 Play 1 is completed for 8 yards on the first play → "1 Stick", "Complete, 8 yards", "2nd and 12 to midfield, ball on your own 13"
- E3.2 Play 9 is called → "No such play", and the caller picks again (countdown story: becomes delay of game)
- E3.3 1st and goal, ball on their 23, play 1 loses 5 yards → "1 Stick", "Loss of 5 yards", "2nd and goal, ball on your own 22"
- The playbook is hard-coded: 1 Stick, 2 Smash, 3 Divide, 4 Flood (no run plays for now)

### R4 — Result wording (whole yards only)
- E4.1 No catch → "Incomplete pass"
- E4.2 Catch with no gain → "Complete, 0 yards"
- E4.3 Catch behind the line, 3 yards lost → "Loss of 3 yards"

### R5 — Every ending shows the result and a finish button back to the start page
- E5.1 Turnover → "1 Stick", "Turnover" and the button
- E5.2 Ball on your own 3, play 1 rolls a loss of 5 → "1 Stick", "Loss of 3 yards", "Safety" and the button
- E5.3 Ball on their 3, play 1 rolls a gain of 20 → "1 Stick", "Complete, 3 yards", "Touchdown" and the button (the drive ends here until the conversion story)
- E5.4 4th and 12 to midfield, ball on your own 13, play 1 gains 8 → "1 Stick", "Complete, 8 yards", "Turnover on downs" and the button

### R6 — If the backend stops answering mid-drive, the drive is lost
- E6.1 The backend stops answering during a drive → back to the start page
- Resuming can wait until plays are saved in the database

## Questions
- Q1 (resolved) Touchdown before the conversion exists? → It ends the drive like the other endings (R5).
- Q2 (resolved) Wrong play number before delay of game exists? → Rejected with "No such play" (E3.2).
- Q3 (resolved) Wording of endings? → Same as other results: play, result, then the ending (R5).

## Mandatory question types
- Empty/zero case: asked (E4.2)
- Boundaries: asked (E2.3, E2.4)
- Special cases: asked (E3.2, E5.1, E5.2, E5.3)
- Interactions: asked (E1.1, E6.1, the version story)
