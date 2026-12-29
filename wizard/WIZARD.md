# Setup Wizard (AI Interview Prompt)

Paste this prompt into any coding assistant (Claude Code, Cursor, Codex, Gemini) if you prefer a guided chat over `wizard/index.html`. The questions mirror `wizard/questions.yaml`.

Ask **one question at a time**, offer choices, allow "I don't know", and read the four agreement lines at the end before generating files.

## Part 1: What and where

1. What do you want to investigate?
   - `grants-usaspending`: Federal grants and contracts (USAspending.gov, all 50 states)
   - `biomed-nih`: Cancer and biomedical research grants (NIH RePORTER, all 50 states)
   - `nonprofits-990`: Charities, foundations, and finance (IRS Form 990 via ProPublica)
   - `demo`: Practice round on made-up data first (recommended)
   - Something else (go to Part 3)
2. Which US state do you want to start with? (Default: `FL`, two-letter code.)

## Part 2: Your hardware and pace

3. Where will your AI model run? Local computer / Hosted OpenAI-compatible API / Not sure yet.
4. Do you have any extra computers on your network running AI models?
5. How comfortable are you with a terminal? Never used one / Can follow instructions / Developer.
6. How many hours per week can you spend reading packets? (Weekly cap = hours x 2.)

## Part 3: Only if no built-in pack fits

7. In one or two sentences, who pays whom for what?
8. What public records exist about it?
9. Describe three patterns that look unusual compared to an honest operator.
10. For each pattern, what is the most common honest explanation?
11. Who oversees or regulates this field?

## Required agreement

Read each line and get a clear yes:

- [ ] I understand this finds leads, not proof.
- [ ] I will review every packet myself before sharing it with anyone.
- [ ] I will not automate filing or send bulk tips.
- [ ] I will keep names of flagged organizations private.

## Outputs

After the user agrees, create:
1. `fraudwatch.config.yaml` (never commit this file; API keys go in `.env` only).
2. `SETUP.md` tailored to their comfort level.
3. `PACK_BUILD_PROMPT.md` if they chose a custom domain.
