# Setup wizard spec

For people who can run an AI model but do not write code. One HTML file, opened by double-click, that works with networking off. It makes no network calls and stores nothing outside the browser tab. The same questions ship as `wizard/WIZARD.md` so a person can paste them into any AI assistant and be interviewed instead.

## Outputs

| File | When | Contents |
|---|---|---|
| `fraudwatch.config.yaml` | always | pack, geography, model endpoint, weekly cap |
| `SETUP.md` | always | step-by-step guide matched to their answers and skill level |
| `PACK_BUILD_PROMPT.md` | no existing pack fits | a prompt they give their own AI to draft a new pack |

The wizard shows each file with a Download button and a Copy button.

## Question tree

One question per screen, plain words, with a short "why we ask" line under each.

### Part 1: what and where

**Q1. What do you want to look into?**
- Money paid out by government programs → pack `federal-programs` → Q1a
- Housing and mobile home parks → pack `park-records` → Q1b
- Scientific and medical research → no pack yet → Part 3
- Something else → Part 3

**Q1a. Which programs?** (pick any) Loans and grants to businesses / healthcare program payments / contracts / nonprofits and charities.

**Q1b. What worries you most?** (pick any) Rent or fee increases after a sale / who really owns the property / tax and assessment records / code and licensing records.

**Q2. Where?** Whole country / one state (choose) / specific counties (list).
*Why we ask: smaller areas run faster and are easier to check by hand. Start with one county.*

**Q3. What is your connection to this field?** I work in it / I am affected by it / I am a journalist or researcher / I am learning.
*Used to adjust the guide. People who work in the field are asked in Part 3 what they have seen firsthand.*

### Part 2: your setup

**Q4. Where will the AI model run?**
- On my own computer → Q4a
- A hosted API → asks for provider URL and model name; key goes in `.env`, never in the config
- I do not know yet → Q4a

**Q4a. What hardware do you have?** Memory (RAM) and graphics card memory, as two dropdowns, with a "not sure" choice that tells them `fw doctor` will detect it. The guide then names a model size class that fits and how to serve it with an OpenAI-compatible server.

**Q4b. Do you have other computers that run AI models?** No / Yes (how many). Each becomes an endpoint in the config. The guide tells them to run `fw tune` so the engine measures each machine and sets its own speed.

**Q5. How comfortable are you with a terminal?** Never used one / can follow instructions / developer.
*Controls how much each `SETUP.md` step explains.*

**Q6. How many hours a week can you spend reading results?**
*Sets `weekly_cap` at two packets per hour. The engine will not produce more than you can read.*

**Q7. What will you do with a strong lead?** Report it to the proper authority / use it for reporting or research / learn only.
*Adds the matching section of `reporting.md` to the guide. All three paths include the review checklist.*

### Part 3: no pack fits (builds PACK_BUILD_PROMPT.md)

**Q8. In one or two sentences, who pays whom for what?**

**Q9. What public records exist about it?** Free text, with examples: government spending data, licenses, registries, court dockets, published papers, inspection reports.

**Q10. Describe three things a cheater does that an honest operator would not.**
*Each becomes a candidate screen.*

**Q11. For each one, what is the honest reason someone might look the same?**
*Becomes the `innocent` line of each screen. Required. See PACK_SPEC.*

**Q12. Who is supposed to police this?** Regulator, licensing board, inspector general, journal, institution.

The generated prompt asks the user's AI to produce a pack folder that follows `docs/PACK_SPEC.md`, with synthetic fixtures first and real sources second, and to stop and ask when it cannot find a source's terms of use.

### Final screen: the agreement

Before the download buttons appear, the user ticks:

- [ ] I understand this finds leads, not proof.
- [ ] I will review every packet myself before sharing it with anyone.
- [ ] I will not automate filing or send bulk tips.
- [ ] I will keep names of flagged organizations private.

## Build notes

- `wizard/questions.yaml` is the single source for the HTML form and `WIZARD.md`. Changing a question means changing one file.
- No frameworks, no CDN links, no fonts from the network. One file under 200 KB.
- Works on a phone screen.
- Readable by a screen reader: real form labels, visible focus, no information carried by color alone.
