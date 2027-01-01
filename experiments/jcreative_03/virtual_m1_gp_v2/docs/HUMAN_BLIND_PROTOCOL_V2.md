# Human Blind Evaluation Protocol — V2

1. **Zero Secret Disclosure**: All files in `HUMAN_BLIND/` (`wildcard_reader.html`, `round1_reader.html`, `grand_final_reader.html`) contain ONLY neutral opaque IDs (`WC_1..3`, `F9_01..09`, `GF_1..3`) and neutrally formatted `A:`/`B:` dialogue text.
2. **Forbidden Tokens**: Strategy names (`S0..S3`), engines (`E1..E4`), cohort (`V1_VETERAN`/`V2_ROOKIE`), stage names, wildcard slot origin (`AI枠`/`独自性枠`), and AI scores/rankings are strictly prohibited and mechanically checked via `validate_blind_zero_leak`.
3. **Human Lock Before AI Reveal**: AI evaluation results are never displayed before the corresponding human ballot lock JSON (`wildcard_ballot_lock.json`, `final9_human_ballot_lock.json`, `grand_final_ballot_lock.json`) is sealed.
4. **Secondary Ratings (0–4)**: Every human ballot collects `humor`, `duo_identity`, `deja_vu` (`"NOT_APPLICABLE"` on first-read wildcard works), `naturalness`, and `want_more`, plus a post-reveal recognition survey filled only after sealing the final ballot.
