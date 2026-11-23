# Pass-on: Interest Profile Builder and Deal Matcher

Context for Claude Code. It tells you what to build, why, and in what order.

Repo: `henrisoho/anna`, branch `claude/hopeful-thompson-r5l5kk`. Builds on `data/uhnw_outreach.csv` (14,725 people) and the existing tooling in `research/` and `scripts/`.

## Rules for this repo
* Do not push commits. Henri handles all pushes himself.
* Never use em dashes in anything you write for Henri (docs, drafts, hooks).
* Keep status updates short. Checklists over prose.

## 1. Why this exists
Henri sees a steady flow of off-market private deals: cannabis, data centers, consumer brands, games, assorted companies raising capital. He is building a members-only deal syndicate around that flow.
* Members pay a monthly or yearly subscription to see the deals.
* Henri makes the introduction when a member is interested.
* He takes nothing from the investor side.
* He is the "forward deployed investor": in the field, meeting people, not running a podcast.

The UHNW list is how he opens those relationships. The edge is the research.

The core insight. Everyone else pitches by mandate: "you invest in energy, here is an energy deal." These people get a hundred of those a day. Investors regularly take detours into things they personally care about. If someone talks about tennis in every interview, a tennis-linked brand raising $10M is a better opener than anything in their stated mandate.

So the product is a profile of what each person actually cares about, backed by their own words, matched against live deals.

Do not filter by industry first. Filtering by mandate before profiling throws away the tennis person before we learn they are the tennis person. Profile wide, then match.

## 2. What to build
1. Interest Profile Builder. A deep, evidence-backed profile of each person's real personal interests, from everything they have said on the record and everything said about them by people close to them. Not mandate, not industry. Sports, games, causes, collections, places, obsessions, side bets.
2. Deal Matcher. Every new deal gets checked against the profiles and returns a ranked shortlist, each with a specific sourced hook and a draft opening note.

This must be a real deep search. Obvious podcasts and YouTube are the floor, not the ceiling. The system has to find what a person shows up in, fetch it, transcribe it, and scrub the transcript.

## 3. Design principles
* Depth over speed.
* Every interest carries a quote, a source link, a date, and a timestamp where one exists. No unsourced claims.
* Repetition is the signal. An interest mentioned across several independent sources ranks far above a single mention.
* Identity first. A wrong-person match is worse than no match.
* Resumable and cached per person, with hard budget caps per run.
* Cheap models for grunt work, Claude only where judgement matters. The account hit its weekly Claude limit on the last research run.

## 4. Pipeline
### Stage 0: Identity anchor
* Build a disambiguation card per person from existing columns: name, name variants, `name_chinese`, company, role, city, age, education, Wikidata ID.
* Add known associates: co-founders, business partners, spouse or partner, family members who are public figures, family office staff, foundation heads, biographers.
* Every later source is checked against this card before it is used.

### Stage 1: Source discovery
Search wide, per person, across all of these:
* Podcasts: guest appearances, found through podcast indexes and RSS feeds, not just search results
* Video: YouTube, Vimeo, conference channels, university channels, panel recordings, fireside chats
* Talks: keynotes, commencement speeches, award acceptance speeches, alumni events
* Written interviews: magazines, newspapers, trade press, alumni magazines, local press from their home city
* News coverage: profiles, features, lifestyle pieces
* Their own writing: books, op-eds, blogs, newsletters, shareholder letters, foundation letters
* Social: verified X and LinkedIn posts, plus what they like, repost, and comment on
* Earnings calls and investor days (useful for offhand personal remarks)
* Philanthropy: foundation filings, grant lists, board seats, named gifts, museum and team affiliations
* Ownership signals in public reporting: sports teams, vineyards, studios, clubs, collections
* Second-degree sources: talks, interviews, and posts by business partners, co-founders, spouse or partner, family members, and close friends, where they talk about the person or about things they do together
* Non-English sources in the person's home language

Output: a source manifest per person with URL, type, date, language, length, and an identity confidence score. Also a `media_footprint` score.

### Stage 2: Fetch and transcribe
* Text: fetch and clean to plain text. Keep the original URL and an archived copy.
* Video and audio: pull existing captions first. Fall back to audio download plus Whisper.
* Podcasts: download from the RSS enclosure, then transcribe.
* Run speaker diarization so quotes go to the right speaker. This matters most on panels and second-degree sources.
* Store transcripts with timestamps. Cache by content hash so nothing is fetched or transcribed twice.

### Stage 3: Scrub and extract
* Chunk each transcript and run extraction on cheap open-weight models (Featherless backends).
* Per chunk, extract candidate interests with: exact quote, speaker, timestamp, source URL, date, category tag.
* Categories: sports, games, music, art and collecting, food and drink, travel and places, causes, science and technology curiosities, hobbies, teams and fandoms, books and thinkers, personal investing themes outside their main business, origin story and formative experiences.
* Label each statement as first-person or second-degree.
* Drop business boilerplate. Mandate talk is not the target.

### Stage 4: Profile synthesis
* Merge candidates into a ranked interest list per person.
* Score each interest on: number of independent sources, number of mentions, recency, intensity of language, and whether money or time followed it (a purchase, a board seat, a gift).
* Write a short profile: top five interests, best quote for each, three example hooks.
* Flag conflicts and identity doubts instead of guessing.

### Stage 5: Deal matching
* Input: a short deal card in `data/deals/{deal_id}.md` (what it is, sector, raise size, stage, names attached, themes).
* Match on interest tags and on embeddings of the evidence quotes, so indirect fits surface too.
* Output: ranked shortlist with the person, the matched interest, the exact quote and source, a draft opening note, and the best contact channel.

### Stage 6: Contact channel
* Start from the existing `public_contact` column.
* Add a direct email where one can be found from a self-published source or a licensed enrichment provider. Store the source and a confidence score, and run a deliverability check.
* Rank channels per person: direct email, family office, verified LinkedIn or X, then press and IR last.
* Out of scope: breach or leak data, home addresses, personal phone numbers.

## 5. The opening note
The matcher drafts one note per shortlisted person. Format:
* One line that references a specific thing they said, with where they said it.
* One line on the matched deal and why it connects.
* A plain statement that Henri wants nothing from them and takes nothing from either side on this intro. This must be true for every first-touch note.
* An offer to put them in touch. No ask beyond that.
* Short. Casual. No pitch deck language. No em dashes.

Example shape (not copy to reuse):
> Saw your interview on [show] where you talked about [interest]. A team I know is raising for [deal], which sits right in that world. I am not taking anything on either side. Happy to put you in touch if it is of interest.

Hook rules. The profile can hold a lot. The hook in a first note comes only from the safe set, so it reads as connected and not invasive:
* Use: passions, hobbies, fandoms, causes they champion, things they have bragged about, public side investments.
* Tag as do-not-use for outreach: health of the person or their family, children, home and location details, religion, politics, legal or marital trouble.
* Second-degree material supports the profile. The quoted hook should come from the person's own words where possible.
* Never frame a note as "here is what I found on you."

Also skip anyone whose `research_notes` flag sanctions, death, or identity doubt.

## 6. Data model
* `data/sources/{person_id}.jsonl`: source manifest
* `data/transcripts/{hash}.json`: text with timestamps and speakers
* `data/interest_evidence.jsonl`: one row per extracted quote
* `data/interest_profiles.jsonl`: one synthesized profile per person
* `data/uhnw_outreach.csv`: add `top_interests`, `interest_score`, `interest_source_count`, `profile_depth`, `media_footprint`, `best_channel`
* `data/deals/{deal_id}.md` and `data/matches/{deal_id}.csv`
* `data/drafts/{deal_id}/{person_id}.md`: draft opening notes

## 7. Cost controls
* Stage 1 runs on everyone and is cheap. Its `media_footprint` score sets the order for the heavy stages, so people with the most material go first.
* Per-person caps on sources fetched and audio hours transcribed, with a config override for priority people.
* Open-weight models for discovery ranking and extraction. Claude only for synthesis and hook drafting.
* Full run logs with cost per person.

## 8. Build order
1. Identity card and associate graph
2. Source discovery and manifest
3. Fetch, caption pull, Whisper fallback, diarization, cache
4. Extraction on open-weight models
5. Synthesis and scoring
6. Deal card format and matcher
7. Contact channel ranking
8. Note drafter with hook rules
9. Pilot on 50 people with a large media footprint, then stop for Henri to review by hand before scaling

Reuse what exists: `research/INSTRUCTIONS.md` and `research/lanes/` for the agent pattern, `scripts/collect_research.sh` for merging, `scripts/build_outreach.py` for rebuilding the CSV.

## 9. Pilot acceptance test
* At least 80% of pilot profiles contain one interest backed by two or more independent sources.
* Zero wrong-person sources in a manual check of 100 random evidence rows.
* For three real deals from Henri's pipeline, the matcher returns at least ten people each with a hook Henri would actually send.

## 10. First steps for this session
1. Read `data/README.md`, `research/HANDOFF.md`, and `research/INSTRUCTIONS.md`.
2. Propose the module layout and config file in a short checklist. Wait for Henri's OK.
3. Build Stage 0 and Stage 1, run them on 50 people, and show the source manifests.
4. Ask Henri for three deal cards to use in the pilot.
