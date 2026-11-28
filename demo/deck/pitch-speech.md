# Castless — pitch speech v2 (about 4½ minutes)

*[Brackets] are stage cues. **Bold** is where to slow down and land the line.*
*Numbers come from the running app, or from the sources in your plan (Castless_full_plan.pdf, section “Sources”).*

---

## 1 · Open with one kid (~30 s)

> Imagine a seven-year-old. Let’s call her Mia.
> She breaks her wrist. Her therapist spends an afternoon making her a custom splint, and on Monday it fits perfectly.
> By Friday, the swelling has gone down. The splint slides around. It rubs. It itches.
> So Mia does what every seven-year-old does.
> *[beat]*
> **She takes it off.**
>
> Mia’s splint didn’t fail because someone made it badly.
> **It failed because her arm changed.**
>
> We’re [team name], and this is **Castless: a fit engine for bodies that change.**

## 2 · The problem (~35 s)

> Custom splints fit better than off-the-shelf ones. But making one is slow, manual work.
> This year, a team in a published case report scanned a hand with an iPhone and built a thumb splint from it, entirely by hand.
> **It took about three hours.**
>
> And bodies don’t hold still for three hours of work.
> Swelling after an injury rises and falls for weeks.
> Kids with cerebral palsy outgrow their orthoses every few months.
> After an amputation, the limb keeps shrinking for months, and the socket has to be refit again and again.
> **Every change means another visit, and another round of manual work.**

## 3 · The idea (~20 s)

> Castless turns that into a loop.
> **Scan. Fit. Measure the change. Refit.**
> You sweep a phone over the arm, and a splint is generated for that exact arm: one millimetre off the skin, vented so it breathes, open underneath so straps hold it and it comes off without a saw.
> And when the body changes, you scan again, and the splint changes with it.

## 4 · Live demo (~2 min)

> Let me show you. This all runs live on this laptop, from a real iPhone scan.

**Scan** *[key 2]*
> This is the phone scan: 1,219 depth frames fused into one 3D surface of the arm.
> The app coaches the scan. It saw 100% of the forearm’s sides and found the hand with full confidence. If something’s missing, it says exactly how to fix it.

**Splint** *[key 3, drag a slider]*
> Now the splint grows: a shell around the back of the arm, 2.4 millimetres thick, 1 millimetre off the skin, with a cut-out for the thumb.
> Watch: every time I move this, it rebuilds itself and checks itself again. Watertight. One solid part. No wall too thin to print.
> **This isn’t a template. It was generated from this arm.**

**Fit** *[key 4]*
> Pressure sores are the main way custom splints fail. So we don’t guess the fit, we show it: every point coloured by its gap to the skin, in one-millimetre contours.
> Wrist circumference from the scan: 16.5 centimetres. **Check it with a real tape measure.** The scan should agree with the tape.
> *[key 5, press P]* And the engine finds the bony points of the wrist on its own and lifts the splint away from them. Here’s the pressure map before, and after.

**Design** *[still on step 5, press P to hide the pressure map]*
> Remember Mia? Kids not wearing their orthoses is a real clinical problem.
> So we let the kid design it.
> Leaf, honeycomb, stars, scales. Or draw on your arm with a washable marker, and **your drawing becomes the vents.** Your name on the side. Stickers you pinch out of the air with hand tracking, or stamp on by tapping the phone on your own arm.
> **A splint you made is a splint you keep on.**

**Rescan** *[key 6, slow down: this is the moment]*
> Now the part nobody else has built.
> Days later, the arm is scanned again. Castless lines the two scans up and measures the difference.
> *[pause, point at the screen]*
> This arm grew **87 millilitres.** About **0.9 millimetres** all the way around.
> And **28% of the old splint now presses into the skin.** That orange is where Mia’s splint would hurt.
> *[pause]*
> One key, *[press Space]* and there’s a new splint, for the arm she has **today**.

**Timeline, AR, Outputs** *[keys 7, 8, 9]*
> Every scan goes on a timeline, so you can see the arm change and when a refit is due.
> You can open the splint at true scale on your own phone with a QR code.
> And here’s what clinics actually get: STL and 3MF for a printer, about 205 minutes and 36 grams of plastic.
> And if you don’t have a printer? **A one-to-one flat pattern.** Clinics already make splints by heating a sheet of thermoplastic and moulding it on the arm. Print this on paper, cut the sheet, mould it. **No printer needed. It fits how clinics already work.**

## 5 · Why this is new (~30 s)

> Before we built this, we went through about 130 projects from 70 hackathons this year that use scanning, 3D or AR.
> **Nobody** went from a phone scan to a fitted splint.
> **Nobody** checked their numbers against ground truth, like a tape measure.
> **And nobody compared two scans of the same body over time.**
> That’s the whole engine. The hard part was the rescan: normal alignment slides the second scan around until the swelling disappears. **Ours solves for the swelling and the motion together**, so when it says 87 millilitres, it means it.

## 6 · Zoom out (~30 s)

> Splints are where we start. The engine is for any body that changes.
> A compression sleeve for someone with lymphedema, refit as the swelling moves.
> A socket liner for an amputee, while the limb is still shrinking.
> An orthosis for a growing kid, built with room to grow.
> And one day: you scan at home once a week, and your therapist gets an alert **before** it stops fitting. Only the 3D mesh leaves the phone. No photos.
> And all it takes is a phone, a laptop, and either a cheap printer or a sheet of plastic. **That matters most in clinics that could never afford a scanner.**

## 7 · Honest, then close (~25 s)

> We’ll be straight with you: this hasn’t been clinically tested. It’s a first-fit tool for therapists, not a medical device.
> Next, we print these, fit-test them on real arms and log the error in millimetres, and we put the flat pattern in front of occupational therapists.
> Our ask: [your ask].
> *[pause, look at the judges]*
> Mia didn’t need a better cast.
> **She needed one that changed when she did.**
> Castless. **A fit engine for bodies that change.** Thank you.

---

## What changed from v1, and why

| Added | From your plan | Why it lands |
|---|---|---|
| Mia, one kid as the thread | “Open with one patient: a kid whose splint stopped fitting two weeks after it was made.” | Judges remember a person. She comes back at Design, Rescan and the close. |
| “A fit engine for bodies that change” | The plan’s tagline | Moves it from “scan to print” (pitched since 2020) to the refit loop (open territory). |
| **3 hours** by hand | Papadakis et al. 2026, Cureus case report | A cited baseline. Real numbers beat adjectives. |
| Cerebral palsy, amputees, lymphedema | Problem section | Shows the problem is bigger than one broken wrist. |
| “Pressure sores are the main way custom splints fail” | Comfort map feature | Makes the heatmap and relief feel necessary, not decorative. |
| “Kids not wearing their orthoses is a real clinical problem” | Who it’s for | Turns the stickers from cute into clinical. |
| Thermoplastic flat pattern, no printer | Feature 1 | “Fits how clinics already work” is the line therapists care about. |
| 130 projects, 70 hackathons, three “nobodys” | What’s already out there | Tells judges exactly why this is new, before they decide it isn’t. |
| Sleeves, sockets, remote monitoring | Pitch-only features | The vision: one engine, many bodies. |
| Low-resource clinics | Who it’s for | The broadest impact line. |

## Check before you say it

- **Mia is made up.** Keep the “Imagine… let’s call her Mia” framing. If anyone on the team has a real story (a splint or cast that stopped fitting), use that instead; a true story hits harder.
- **The 3-hour number** comes from the case report your plan cites (Papadakis et al., 2026, Cureus). Have the source ready in case a judge asks.
- **Don’t say “in minutes”** unless you time it. Say “while you watch.”
- **If you scan a judge live**, add after Scan: “That’s your arm. It walked up two minutes ago. You can’t fake that.” If you rescan with a sleeve of known thickness, say: “The sleeve is 3 mm. Let’s see what it measures.” Only say this if it’s true on the day.
- Delivery: stop for a full second after “87 millilitres” and after “She takes it off.” If the app stalls, press **X** and keep talking.

## Likely judge questions

| Question | Honest answer |
|---|---|
| How accurate is the swelling number? | The two scans are aligned, then the volume is measured slice by slice, 20 to 120 mm from the wrist. Our tests use a synthetic arm with a known 3 mm sleeve, and the measured change has to come back within 0.3 mm. |
| Isn’t this just “scan and 3D print”? | That’s been pitched since 2020. What’s new is the loop: measure the change between scans and refit. Plus the flat pattern means no printer is needed. |
| What about the palm side? | The table hides it, so we estimate it, and the splint is open there on purpose. Prop the arm on two books and the same code scans it for real. |
| Is it a medical device? | No. It’s a first-fit tool for therapists. Next step is printing and fit-testing on real arms. |
| Privacy? | The scan is processed on the laptop. The remote-monitoring idea uploads only the 3D mesh, never photos. |
| Why a phone? | Almost everyone has one. No scanner, no plaster room, no saw. |
