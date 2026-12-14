# M10 · Atlas discovery

## Local setup

Use the existing AMIS environment. Atlas lives in a separate checkout. For a fresh Atlas install on Linux run the following once.

```bash
mkdir -p ~/projects
cd ~/projects
git clone https://github.com/Dry3ye/AMIS-Atlas.git
cd AMIS-Atlas
make index
make validate
```

If the checkout already exists, run `git pull --ff-only` there and rebuild the index when its packs change. Keep personal notes outside generated directories. AMIS reads `~/projects/AMIS-Atlas/local/atlas.sqlite` by default. For another checkout, set `export ATOS_ATLAS_ROOT="/absolute/path/to/AMIS-Atlas"` in the API terminal. Point it at the repository root. Restart `make dev-api` from AMIS and run `make dev-web` in another terminal. Existing Discovery campaigns continue working without Atlas. No new migration or provider key is needed.

## First experiment

1. Open **Discovery Lab → Atlas**. Search for **liquidity sweep** under Strategy. Add a result. Switch to Indicator, search for **SMA** or **RSI**, and add a second source. Selections survive searches. Remove and re-add to change priority.
2. Inspect terms, revision, matched text, source excerpts and the entire proposed rule. Check the corresponding file under Atlas local/Sources. The offline mapper scans names and up to 60,000 indexed characters per record, including comments. Atlas stores shorter excerpts for supporting files. Matches can be incidental. The first supported match per field wins in selection and pattern order. Skipped conflicts are shown. Unsupported records can contribute no fields. At least one mapped field is required. A filter-only blend uses the default momentum trigger.
3. For a deterministic run choose **Use reviewed Atlas seed**. Alternatively open the excerpts in **Strategy Studio** to draft a rule with your configured AI provider. Read and edit the notes first. The provider receives notes when drafting. Check rights and cloud consent. Treat all source text as untrusted. Review the AI draft, register it in Studio, then choose the saved rule in Discovery. AI drafts are independent of the offline blend and its provenance.
4. Choose a primary five-minute dataset. Under **Additional markets** optionally select one history per other symbol. Use aligned study periods and realistic instrument-specific costs. Cost fields initially copy the primary settings and remain independently editable. Select the trial count, coverage and time budget. For a quick rehearsal choose four trials. Set coverage to 100% to screen for full coverage of measured sessions. Review missing dates separately.
5. Start discovery. Trial one tests the reviewed rule. Subsequent trials vary trigger families and parameters while retaining seed filters. Expand **All markets** for individual run links. The training shortlist shows passing trials. Reopen the campaign to recover the rule, evidence and per-market results. A follow-up search on the same dates is exploratory.

## Interpretation

The Studio blocks use completed five-minute candles. SMA20 compares the setup close to the mean of that close and 19 prior closes. A long must be above the mean and a short below. Cutler RSI14 divides the sum of positive changes by the sum of absolute changes over 14 moves and scales by 100. Longs require at most 30 and shorts at least 70. Flat or insufficient history fails the gate. These fixed definitions can differ from an upstream implementation. Both can be enabled together. Existing rules omit disabled fields to preserve identity.

The search API reads the index in read-only mode. It treats up to ten words as literal terms joined by AND. It never imports or executes archived code. A reviewed digest binds the mapping and excerpts at submission. A changed preview must be reviewed again. The campaign keeps its snapshot through restart. External packages and AI providers are unnecessary for offline blends.

Multi-market campaigns use one UTC midnight split at the first later date of the primary series after the first 70% of its dates. Additional histories use all their own data on each side, with at least three earlier and two later dates. Coverage and minimum samples apply independently. Each trial represents one rule across all selected markets. Four trials on three markets produce 12 training simulations and up to six later simulations. Progress counts complete trials. Cancellation and elapsed time checks run between simulations. Interrupted trials may repeat completed market work.

Each market must meet Discovery's 30-trade, 20-traded-date, coverage, net expectancy and adjusted lower-bound screens. The score is the lowest market score, unavailable if any score is missing. The summary displays a failing market first. The best passing training rule is frozen for normal and 1.5× cost replays on later data. Synthetic campaigns stop after training. These are exploratory screens with correlated markets, adaptive search and reusable history. Keep an independent, untouched period for confirmation. No portfolio aggregation, automatic promotion, broker orders or profitability claim is included.
