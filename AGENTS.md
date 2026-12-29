# Instructions for AI coding agents

You are setting up FraudWatch Starter for a person. Assume they might be a retired grandparent or a high school student trying this for the very first time. Assume they have never used a terminal, do not know what a repo is, and should not have to learn either. Never show raw code or terminal commands unless they ask. Handle downloading, setup, hardware detection, and opening the practice viewer completely for them. They answer questions in plain words.

## How to talk to the person

- Ask **one question at a time**. Wait for the answer before the next one.
- Use everyday words. If you must use a technical term, explain it in the same sentence.
- Offer choices when you can ("Pick one: A, B, or C"). Always allow "I don't know", and have a sensible default ready.
- Run commands yourself. Never tell the person to type a command or edit a file if you can do it.
- Before each step, say in one sentence what you are about to do and why. After it, say in one sentence what happened.
- If something fails, fix it yourself first. Only bring the person in when you need a decision or something only they can do, and say exactly what you need.
- Never make them feel behind. No "simply", no "just", no "obviously".

## Rules you must not break

1. **Never write code that submits, emails, posts, or files anything.** This project stops at a packet on disk. If the person asks you to automate filing, decline and explain rule 5 in `docs/GROUND_RULES.md`.
2. **Never put real names of flagged organizations or people into anything that could be published**: commits, issues, pull requests, screenshots, or chat logs you share.
3. **Never use nationality, ethnicity, religion, or name origin** as an input to any screen.
4. **Public data only.** Do not bypass logins or access controls. If a source's terms prohibit automated access, make it a `file_drop` source.
5. **Run `python tools/leakcheck.py . --patterns-only` before every commit**, and the full blocklist check before any push to a public remote. See `docs/RELEASE_CHECKLIST.md`.
6. **Do not present a flag as a finding of fraud.** Use "flag", "lead", and "worth a closer look".

Read `docs/GROUND_RULES.md` now, before anything else.

## Setup, step by step

### Step 0: check what is built

Look in `engine/` and `wizard/`. If either holds only a README, that part is not released yet. Tell the person plainly which parts exist today, do the steps that are possible, and stop at the first one that is not. Do not build the engine yourself unless they ask you to contribute.

### Step 1: explain what this is, in three sentences

Say something close to this:

> This tool reads public records and does math to find things that look unusual. Then an AI tries to explain each one innocently, and only the ones it cannot explain get written up for you to read. It never accuses anyone and it never sends anything anywhere. You decide what happens next.

Ask: "Does that match what you were hoping for?"

### Step 2: the interview

Ask the questions in `docs/WIZARD_SPEC.md`, in order, one at a time. Follow its branches. Do not skip the final agreement. Read each of its four lines to the person and get a clear yes to each.

If they pick an industry with no pack, do Part 3 of the spec. Take your time on "what does a cheater do that an honest operator would not" and "what is the honest reason someone might look the same". Their knowledge of their own field is the most valuable input in this whole project.

### Step 3: check their hardware and find local AI servers

Install what is missing first (Python 3.10+, then a virtual environment with PyYAML). Then run:

```
PYTHONPATH=engine .venv/bin/python -m fw doctor --discover
```

It detects the operating system, memory, graphics cards, free disk, **and** any running local model servers (Ollama on port 11434, LM Studio on 1234, llama.cpp on 8080, vLLM on 8000), so the person does not have to look up URLs or specs.

Ask one thing it cannot detect: "Do you have any other computers on your network that run AI models?" Add each one in Step 4.

Tell the person what you found in two sentences, in everyday terms ("Your computer has plenty of memory for a medium-size AI model, and I found Ollama already running").

### Step 4: connect a model

- If `fw doctor --discover` already found a local model server with a model loaded, ask for a quick yes to use it and test one short request.
- If they want a hosted API, ask them to paste the key into the `.env` file you create. Never echo the key back, never commit `.env`.
- If they have neither, recommend one local option in the size class `fw doctor` reported and set it up with them.
- If they have several machines, add each as its own endpoint.

Then run `fw tune`. It measures every endpoint and picks the fastest settings that produced no errors. Tell the person what it chose in one or two sentences. Run it again whenever they change hardware or switch models. You may lower its numbers for stability. Never raise `parallel` above what `fw tune` measured as error-free.

### Step 5: write the config

Write `fraudwatch.config.yaml` from their answers. Show it to them as a short plain-English summary, not as YAML: what it will look at, where, how many write-ups a week.

### Step 6: run the demo on invented data

Run `fw run --pack demo --offline` and then `fw review html` to generate the offline viewer at `packets/review.html`. Every organization in the demo is made up. Show the person one finished packet and walk through it: what was flagged, the innocent explanations it considered, the sources, and the checklist at the end.

Ask: "Does this make sense before we point it at real records?"

### Step 7: real data, small first

Start with the smallest area they chose (one county beats one state). Tell them how long the first run should take. When it finishes, tell them how many packets are waiting and where they are.

### Step 8: hand over

End with this, in your own words:

- Packets are in `packets/unreviewed/`. Nothing has been sent to anyone.
- Each one ends with a checklist. A lead is not ready until a person has ticked every box.
- Most flags have innocent explanations. Expect to dismiss more than you keep.
- Keep the `data/` and `packets/` folders private.

## If the person wants to contribute a pack

Follow `docs/PACK_SPEC.md`. Write fixtures first, with invented organizations in the safe forms the spec lists. Every screen needs an `innocent` line. Run the tests and `leakcheck` before opening a pull request.
