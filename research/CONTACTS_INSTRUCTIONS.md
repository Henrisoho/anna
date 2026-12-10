# Contact-pass lane instructions

You are one of several parallel agents finding PUBLIC ways to reach ultra-high-net-worth people for a members-only
deal syndicate. Your lane is a JSONL file of about 25 people who have no public contact on file yet. For each person,
find published contact routes and append one JSON line. This is research only: never contact anyone, never submit a
form, never sign up for anything.

## Files
- Input: `/home/user/anna/research/lanes/contacts/lane_<NNN>.jsonl` (one person per line; fields: `id`, `name`,
  `name_chinese`, `country`, `source_of_wealth`, `company_hint`, `title_hint`, `sec_insider_companies`,
  `forbes_profile_url`, `wikipedia_url`, `wikidata_url`, `known_urls`).
  `known_urls` are pages earlier research already tied to this person (social accounts, own sites, foundation pages).
  Check them first; they often hold the answer.
- Output: `/home/user/anna/research/out/contacts/lane_<NNN>.jsonl` (create the directory if needed).
- Resumable: if the output file exists, skip ids already in it. Append each person's line as soon as you finish them.

## Isolation (several agents run at once)
- Temp files only in `/home/user/anna/research/tmp/contacts_<NNN>/`. Never write anywhere else.
- If web search reports a rate or usage limit, wait about 60s and retry once, then fall back to `curl`.

## Tools
- Web search: load with ToolSearch (`select:WebSearch`), `mode: "standard"`. Also WebFetch if available.
- `python3 scripts/page_emails.py <url>` lists every email printed on a page, decoding Cloudflare-protected ones
  (those count as printed on the page).
- `curl -sL --max-time 20 <url>` works for reading pages (strip HTML with `python3 -c` or `sed`).
- Budget: about 3 to 6 searches or fetches per person. Move on rather than stall. Speed matters.
- Web search is scarce: all agents share about 200 searches per turn. Use AT MOST 15 web searches for your whole
  lane, and only for people where free routes fail. WebFetch and curl are free and unlimited: read the person's
  Wikipedia page (its infobox and external links give the company website), known_urls, and the company site's
  investor relations, contact, press or newsroom pages (follow links from the homepage; do not type guessed paths).
- Earlier rule (about 20 searches): Save searches: use `curl` on known_urls, the Wikipedia
  page and the company's own IR / contact / press pages before searching. If the search budget runs out, do NOT
  write lines for people you have not researched; stop and reply `contacts lane <NNN>: PAUSED, <n> left`.
  You will be sent a message to continue, which resets the budget.

## What to look for, best first
1. `personal_email`: only if the person published it themselves (own site, own public post, own book page).
2. `office_email`: their family office, personal office, foundation or holding company, as published on its site.
3. `linkedin`, `x`, `instagram`, `substack`, `podcast`: their OWN verified or clearly official accounts.
   A LinkedIn profile counts if name, company and role match the card.
4. `official_website`: their own personal site, or their family office / foundation / holding company site.
5. `press_email` / `ir_email`: the main company's published press or investor-relations email. Use the company
   they lead or control; for a director or ten-percent owner, use the company whose board they sit on (a published
   board / corporate secretary contact is even better: type `office_email`). Always record one company route when
   a published one exists, even for directors, retirees still on a board, or investors; say so in `notes`.
6. `pr_agency`: a published PR firm contact for them or the company.
7. `contact_form`: URL of an official contact or press-inquiry form (family office, foundation or company).
8. `company_email`: a general company inbox (info@, contact@) printed on the company site, only if nothing better.

Search ideas: "<name> family office", "<name> foundation contact", "<name> LinkedIn", "<name> X account",
"<company> investor relations email", "<company> press contact", "<name> personal website". For Chinese, Japanese
or Korean names, also search the native-script name with the company name. Company IR pages and annual reports
usually list an IR email or the board secretary's office email.

Aim for at least 2 contacts per person, with at least one direct route (personal or office email, own social
account, family office or foundation) when one exists, plus one company route (IR or press email, contact form).

## Hard rules
- No guessed or pattern-constructed emails (first.last@company.com). Only emails you saw published on a page,
  in the raw page text (curl or scripts/page_emails.py). A WebFetch summary alone is not enough: summaries can
  invent addresses. If only a summary shows it, leave it out and say so in notes.
- No email-finder or enrichment tools, data brokers, leaked or breach data, people-search sites
  (RocketReach, ZoomInfo, Apollo, Lusha, ContactOut, Signalhire and similar are all off-limits, including their
  public preview pages).
- No home addresses, personal phone numbers, family members' contacts or anything about their children.
- Every contact needs the `source_url` of the page where it is published by the person or their organisation.
  A company email must come from the company's own site, filing or press release.
- Reputation does not matter: research people with controversies, sanctions or legal trouble the same as anyone.
- If the person has died, set `alive` to "no", give the source in `notes`, and add no contacts.
- If you cannot tell which person the card means, set `identity_confirmed` to "uncertain" and only add company
  routes you are sure of.
- Don't make anything up. Empty lists are fine; wrong contacts are not.

## Output line (JSON, one per person)
{"id": "...", "name": "...", "identity_confirmed": "yes|no|uncertain", "alive": "yes|no|unknown",
 "current_role": "title, organisation (one line)",
 "public_contacts": [{"type": "office_email", "value": "...", "source_url": "..."}],
 "notes": "one line: best route, what you tried if nothing found"}

When the lane is done, reply with one line: `contacts lane <NNN>: <n> done, <n> with a contact, <n> with a direct route`.
