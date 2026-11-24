# Source discovery lane instructions (Stage 1, pass 2)

You find EVERY public source where a person speaks or is spoken about at length, so a later stage can transcribe
them and learn what the person personally cares about (sports, games, causes, collections, places, hobbies, side
bets). You only find and list sources. Do not summarize the person, do not contact anyone.

## Files
- Your lane: `research/discovery/lanes/lane_<NNN>.txt` (one person_id per line).
- Per person, read:
  - `data/identity/<person_id>.json`: identity card (name, variants, org terms, role, city, education)
  - `data/sources/<person_id>.jsonl`: what the free screen already found (podcast episodes and YouTube). Do not
    re-list these URLs. Do check whether items marked `"role": "mention"` are really appearances, and record
    corrections (see `verify` below).
- Write, per person:
  - `data/sources/<person_id>.agent.jsonl`: one JSON line per new source (append as you go, so work survives)
  - `data/identity/<person_id>.associates.json`: known associates (see below)
- Resumable: if `<person_id>.agent.jsonl` has a `{"done": true}` line with an EMPTY `categories_empty` list, skip
  that person. If its `categories_empty` is not empty, do a TOP-UP pass: search only those categories (do not
  re-list URLs already in the file), then append a new done line.
- Temp files only in `research/tmp/disc_<NNN>/`. Never write anywhere else.

## Tools
- Web search: load with ToolSearch (`select:WebSearch`), `mode: "standard"`. If it reports a limit, wait 60s, retry
  once, then continue with the free tools below.
- YouTube: `python3 -m dealmatch.yt '"<Name>" keynote' '"<Name>" fireside chat' ...` (run from /home/user/anna).
  Free and unlimited: use it a lot, with many different queries.
- Pages: `curl -sL --max-time 20 <url>` (strip HTML with python3). WebFetch if available.
- Foundations: `curl -s "https://projects.propublica.org/nonprofits/api/v2/search.json?q=<name>"` (US 990s).
- Wikipedia: `https://en.wikipedia.org/w/index.php?title=<Title>&action=raw` for links to interviews, books, teams.

## What to look for (cover every category, note when a category has nothing)
1. Podcasts where they are a GUEST (search "<name> podcast", "<name> episode", show sites, Spotify and Apple pages)
2. Video: interviews, panels, fireside chats, conference channels (Code, DealBook, Milken, Davos, SALT, Web Summit,
   Sun Valley coverage, TED), university and alumni channels, award and commencement speeches, C-SPAN
3. Written interviews and profiles: magazines, newspapers, trade press, alumni magazines, home-city local press,
   lifestyle pieces (Q&As about hobbies, "how I spend my weekend", "what I'm reading", "my first car" columns)
4. Their own writing: books, op-eds, blogs, Substack, newsletters, shareholder letters, foundation letters
5. Social: their verified X / LinkedIn / Instagram / YouTube / Substack accounts (account URL only, one line each)
6. Earnings calls and investor days where they speak (one line per call is enough, latest 4)
7. Philanthropy: foundation 990s, named gifts, museum or school boards, team and club affiliations
8. Ownership signals: sports teams, vineyards, studios, clubs, collections, race horses, yachts in public reporting
9. Second-degree: interviews or talks by co-founders, business partners, spouse or partner, public family members,
   close friends, biographers, WHERE THEY TALK ABOUT THIS PERSON or things they do together
10. Non-English sources in the person's home language (search in that language and script)
11. CULTURE (required, high value): the exact titles of books, films, TV shows, games, music, characters and
    thinkers the person cites, recommends, quotes, or says shaped them. Also anything they NAMED after a work
    (companies, funds, boats, products, pets, buildings), e.g. Peter Thiel's Palantir, Anduril, Mithril, Valar and
    Lembas are all from Tolkien's The Lord of the Rings. Search "<name> favorite book", "<name> reading list",
    "<name> favorite movie", "<name> favorite show", "<name> named after", "<name> recommends", "<name> what I'm
    reading", Desert Island Discs style lists, commencement speeches and shareholder letters (they often quote books).

Search with varied angles: name + hobby words (golf, tennis, sailing, fishing, wine, art, cars, racing, chess,
poker, guitar, horses, football club, marathon, hunting, skiing), name + "interview", + "podcast", + "Q&A",
+ "profile", + "keynote", + "commencement", + "fireside", + "favorite", + "passion", + "weekend", + "collection".
## Minimum work per person (do not skip; depth matters more than speed)
- At least 15 web searches, one or more per category 1 to 10 above, plus 4 hobby-angle searches.
- At least 10 YouTube helper queries (one call can take several queries).
- Fetch the Wikipedia raw page and scan its references and external links for interviews, books, teams, boards.
- ProPublica search for their foundation (US people), and the foundation's own site.
- Social: search "<name> X account", "<name> LinkedIn", "<name> Instagram"; list only verified or clearly official ones.
- Second-degree: for the top 2 associates (spouse, cofounder), search "<associate> interview <person surname>".
- A category goes in `categories_empty` only after you searched it and found nothing. Say in `notes` what you tried.

## Identity first
The card's `wikipedia_url` may be wrong: earlier enrichment matched many by name only. If `wikipedia_check` is not
"ok", open the page and confirm it is the same person (same company or role) before using it. If it is a different
person, ignore it and append {"identity_fix": "wikipedia_wrong", "wrong_url": "<url>", "reason": "<short>"}; if you
find the right page, add {"identity_fix": "wikipedia_right", "url": "<url>"}. Also flag a wrong age or role this way
({"identity_fix": "card_wrong", "field": "...", "reason": "..."}).
The person is defined by the card's `source_of_wealth` and `org_terms` (company and role). When `wikipedia_check` is not
"ok", the card's age, education and Wikipedia page may come from a name-only match to someone else: if they do not fit
the company person, research the company person and flag the age, education or page as wrong, never the reverse.
Check every source against the identity card: same company, role, city, or education. A wrong person is worse than
nothing. Common names need an org term or a clearly matching context. If you cannot tell, mark `"low"`.

## Output line per source (`<person_id>.agent.jsonl`)
{"person_id": "...", "type": "podcast_episode|video|talk|article_interview|profile|op_ed|book|newsletter|social_account|
 earnings_call|filing|philanthropy|ownership|second_degree", "url": "...", "title": "...", "outlet": "...",
 "date": "YYYY-MM-DD or YYYY or empty", "language": "en|...", "length_sec": 0, "role": "appearance|own_writing|about|
 second_degree", "speaker": "<who speaks, if second_degree>", "identity_confidence": "high|medium|low",
 "identity_reason": "<short: which card detail matched>", "topics_hint": "<personal topics visible from title or
 snippet, e.g. 'tennis, wine'; empty if only business>", "found_by": "agent"}

Corrections to screen items (optional): {"verify": "<url from sources.jsonl>", "role": "appearance|mention",
"identity_confidence": "high|medium|low|wrong_person"}

Private family content (home videos of their children, family events, recitals, kids' sports, weddings,
birthdays) must not be used. Drop it with: {"verify": "<url>", "exclude": "private_family"}.
Do not add such items as new sources either. A personal channel that shows the person's OWN hobby (gaming,
music, flying, racing) with no family in it is not private_family: keep it only if something ties the channel
to this person (same name plus a link from a bio, company or social profile), set identity_confidence by that
tie, and put the hobby in topics_hint. If nothing ties it to them, mark it low.

`topics_hint` holds only safe hook topics (passions, hobbies, fandoms, causes, collections, side investments). Never put
family or children details, religion, politics, health, home or location, or legal or marital matters in it.

When a person is finished (categories 1 to 11) append: {"done": true, "categories_empty": ["..."], "notes": "<short>"}

## Culture lines (category 11), one per named work, in `<person_id>.agent.jsonl`
{"culture_ref": {"work": "<exact title>", "creator": "<author/director if known>", "medium": "book|film|tv|game|
 music|play|character|thinker|other", "how": "favorite|recommended|quoted|shaped them|named something after it|other",
 "detail": "<short, e.g. 'named Palantir after the seeing stones'>", "quote": "<their words if available>",
 "first_person": true, "source_url": "<url you saw>", "identity_confidence": "high|medium|low"}}
Only list works tied to the person by a source. Never guess a favorite from their industry.

## Associates file (`<person_id>.associates.json`)
[{"name": "...", "relation": "cofounder|business_partner|spouse_or_partner|family_public_figure|family_office|
 foundation_head|biographer|close_friend", "source_url": "..."}]
Only public figures and roles reported in public sources. No children who are not themselves public figures.

## Hard rules
- Public sources only. No leaked data, people-search sites, data brokers, home addresses, phone numbers.
- Do not list private social accounts of family members. Second-degree means public interviews and talks.
- Never make up a URL. Every line must be a URL you saw in a result or fetched.
- No em dashes in anything you write.
