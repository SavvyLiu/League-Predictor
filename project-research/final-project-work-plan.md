# Group 27 final project work plan

**CS/SE 4AL3 · Due December 10, 2026**

## Motivation and objective

**Which ten-minute gold leads hold up, and can the rest of the scoreboard tell us which ones to trust?** Two teams can have the same gold lead while experience, kills, and objectives tell different stories. We want to learn whether those other stats help us recognize a fragile lead or make a reliable call that a gold-only rule would pass over.

Savvy's goal is to do something novel and exciting with the Kaggle data we chose. The project should earn that interest by showing where game context changes a decision and checking whether those changes hold up on unseen matches. A new model or feature earns its place if it answers that question or helps explain a pattern in the errors.

The fixed logistic model gives us an interpretable way to separate which games we call from whom we pick. The required four-family comparison asks whether the same scoreboard features support better calls with a different model, and whether calibrating its probabilities changes how it behaves at a fixed calling threshold.

## What a stronger study would do

1. **Separate deciding when to call from deciding whom to pick.** An analyst would start with the strongest obvious explanation for our pilot: the learner might simply call a different set of games. Exchange the ranking and winner rules between gold and the model so we can see how much each decision contributes. Also ask whether gold leads of similar size hold up at different rates when gold and XP favor opposite teams.
2. **Start with the original match rows.** Use the [Kaggle CSV](../progress-report/data/high_diamond_ranked_10min.csv), [publisher description](https://www.kaggle.com/datasets/bobbyscience/league-of-legends-diamond-ranked-games-10-min), and [saved split assignments](../progress-report/results/split_assignments.csv). Start from the per-side totals and `blueWins`. Recompute leads and check them against the supplied differences. Use `gameId` to join records and break ranking ties reproducibly. Timestamped match events and official match results would be closer to the underlying play. Our copy has one aggregate snapshot and the final winner per match. It can tell us whether the ten-minute leader won. It cannot tell us when a comeback occurred or how the result would change across patches.
3. **Lock and run the comparison.** Use Git to record the models, feature columns, split, coverage points, and comparison rules before test access. Use Python, pandas and NumPy to reconstruct inputs and compare match-level predictions, scikit-learn for the baselines and tree models, PyTorch for the neural network, and Matplotlib to plot error against coverage. Use paired resampling for uncertainty and direct logistic coefficient contributions to explain examples.
4. **Make the result independently checkable.** The recorded winners on the reserved matches determine which calls were right. Include a match-level result file, a separate check that reconstructs the main counts and metrics, and pinned dependencies so a teammate can rerun the results from the exact data. A new independently collected match sample would test transfer beyond this dataset. The test split here can only support conclusions about the historical data represented in the CSV.

Fresh Riot API collection stays outside this final report. The new work is a controlled test of which games are readable and why, using published selective classification methods on the approved dataset.

## What we already have

- A checked dataset, fixed stratified split of 6,915 training, 1,482 validation, and 1,482 reserved test matches, and scripts for the [progress experiments](../progress-report/README.md).
- Majority and constant-probability baselines, five logistic feature configurations from gold-only to the full feature set, and two forests. Core plus objectives logistic regression led the validation table at **72.27%**. Gold-only logistic regression reached **71.05%**. The forests did not show a clear gain over matched logistic models.
- An exploratory audit of the saved validation predictions. Rank the gold baseline by absolute gold lead and call the leader. Rank the logistic model by the probability it assigns to its predicted winner. Both make the same number of calls at each row.

| Validation games called | Gold lead rule | Core plus objectives logistic regression |
| --- | ---: | ---: |
| 371 of 1,482 (about 25%) | 324/371 (87.3%) | 337/371 (90.8%) |
| 741 of 1,482 (50%) | 624/741 (84.2%) | 622/741 (83.9%) |
| 1,482 of 1,482 (100%) | 1,053/1,482 (71.1%) | 1,071/1,482 (72.3%) |

The extra 13 correct calls at roughly 25% coverage justify the experiment. The comparison changes at 50% coverage. This pilot is from validation, and the final test set remains reserved.

## Task to execute

1. **Reproduce the existing models from the original CSV.** Check its hash, split isolation, and the input columns. Use the saved split of 6,915 training, 1,482 validation, and 1,482 test matches. Keep the progress report's fixed core-plus-objectives logistic regression with training-only standardization as the model for the primary decision-swap comparison. Use raw absolute gold lead for the main comparison, gold-only logistic regression as a learned gold control, and the majority class at full coverage.

   **Train all four model families.** Compare L2 logistic regression, a random forest, histogram gradient boosting, and a small regularized PyTorch MLP. Use the same nine core-plus-objectives features, split, and stratified training folds for all four families. Tune a small, recorded grid for each family using training CV log loss. Tune regularization for logistic regression, depth and leaf size for the forest, depth and learning rate for boosting, and a small set of regularization settings for the MLP. If the MLP uses early stopping, use an internal split from its fitting rows. Keep the fixed logistic model as a separate reference.

   **Calibrate all four tuned models.** For each training fold, tune with an inner CV on the other folds, fit the base model on those same rows, then score the held-out fold. Fit a post-hoc map for each family using these out-of-fold scores and labels. Use positive temperature scaling for logistic regression and the MLP, and sigmoid calibration for the forest and boosting. Refit each base model on the full training split with the training-selected settings and apply its map to the raw probabilities or logits. Compare raw and calibrated versions of each fitted model on validation, then freeze the models, calibration maps, and reporting rules before test evaluation.
2. **Compare four ways to call a game.** Rank by either absolute gold lead or model confidence `max(p_blue, 1 - p_blue)`. Predict either the gold leader (red on a gold tie) or the logistic winner (blue at `p_blue >= 0.5`). Evaluate all four combinations on the same pool. Within each ranking, break score ties by ascending `gameId` and call exactly `ceil(coverage * n)` matches. Give the rest the output **too close to call**. This makes it possible to compare the winner rules on identical games and the ranking rules with the winner rule held fixed.

   | Games selected by | Winner picked by | Question |
   | --- | --- | --- |
   | Gold lead size | Gold leader | How good is the obvious rule? |
   | Model confidence | Gold leader | Does the model choose games where the gold lead is more dependable? |
   | Gold lead size | Model | Does the model improve the picks even on the games gold selects? |
   | Model confidence | Model | How well does the complete model do? |

3. **Freeze the main comparison and measure it on the held-out matches.** The primary result is the difference in correct-call rate between the complete model and the raw gold rule at about **25% coverage**, chosen because the validation pilot showed a gap there. Record the protocol and settings in Git before scoring the test. Evaluate the locked setup on the 1,482 reserved matches in one run. Report the 50% and 100% points and the full error-versus-coverage curve.

   Show the four model families together in one table and a shared risk-versus-coverage figure. Compare full-coverage accuracy, log loss, and Brier score for the raw and calibrated versions, with reliability diagrams to show where probability estimates change. Set one numeric confidence threshold to give about 25% coverage for the fixed logistic model on validation. Apply it unchanged to each raw and calibrated model on test. Report realized coverage and error together, since two models using the same threshold may call different numbers of games. At equal coverage we compare models that make the same number of calls. At a fixed threshold we compare them under the same confidence requirement for each game. Positive temperature scaling preserves binary picks and confidence ordering, while sigmoid calibration with an intercept can change them. Measure both effects where they apply.
4. **Show how much evidence there is for the advantage.** Report counts, percentage-point differences, and a 95% paired bootstrap interval for the primary difference. Resample entire test rows jointly and recompute both rankings and selected sets on each resample. This keeps the two rules tied to the same sampled matches even when they select different games. The interval is conditional on the fitted models and treats match rows as independent. We cannot check repeated-player dependence with this CSV. An interval that includes zero leaves the advantage inconclusive. A gold win or an inconclusive result is a valid outcome to report.
5. **Explain where context matters.** Use training-set quartiles of absolute gold lead to set bands. Within each band, compare the gold leader's actual win rate when XP agrees, when it favors the other team, and when XP is tied. Count gold ties separately, since neither side leads. Show counts and treat small groups as descriptive. On the calls, report how many matches each ranking selected in common and how many only one selected. Where the winner picks differ on the same rows, show which rule got them right. Among the model's top-quarter calls, inspect its highest-confidence correct pick that changed the gold rule's pick and its highest-confidence mistake. Record an empty category if either has no example. Show each example's raw scoreboard and which standardized feature contributions moved the logistic prediction. Describe those as explanations of the model's score.
6. **Deliver a study someone else can check.** Save match IDs, recorded labels, gold leads, raw and calibrated model scores and picks, and the selection flags for each named coverage point and the fixed threshold. Generate the result tables and plots from these files. Include a separate script that checks the dataset hash, split IDs, gold recomputation, selection counts, and headline metrics, and can regenerate the key counts from the CSV and predictions. Provide a clean-run command with pinned dependencies. Use the primary test comparison, decision swaps, and error analysis as the core of the final report. Describe the four families and calibration under the shared protocol and discuss the differences that change a decision.

The later-course connections are **interpretability** and the **regularized feed-forward network**. A feature experiment with combined or relative gold and XP is optional. Sequence models, map-based CNNs, and reinforcement learning would need a different input or task to be a natural fit here.

## Sources and submission

- [Geifman and El-Yaniv (2017)](https://proceedings.neurips.cc/paper/2017/hash/4a8423d5e91fda00bb7e46540e2b0cf1-Abstract.html) motivates abstention and the error-versus-coverage evaluation.
- [Kim, Lee, and Chung (2020)](https://hanyang.scholarworks.kr/item/ee1c86ea-75bd-4ca9-89d3-6ea068b0aaba) motivates evaluating probability confidence in League specifically. [Guo et al. (2017)](https://proceedings.mlr.press/v70/guo17a.html) supports checking calibration separately from call ranking.
- The [progress bibliography](../progress-report/report/custom.bib) already has six published studies: Kim et al., Guo et al., Niculescu-Mizil and Caruana, Breiman, Silva et al., and Do et al. Adding Geifman and El-Yaniv gives seven published studies if all are cited and integrated. Retain the dataset citation. Explain how each source informs a choice, comparison, or limitation.
- The [final instructions](https://avenue.cllmcmaster.ca/d2l/le/content/789638/viewContent/5865562/View) ask for at least seven references including five published studies, at least six pages of content excluding graphs and tables, and one archive with the PDF, code, and data. Use the progress-report template, add a **Progress** section explaining the shift in scope, and make **Error Analysis** a substantive section. It is worth 20%.
- Address the progress-report feedback directly. Explain why we used the real matches without augmentation, and document what Peter and Krish actually reviewed or checked. Update the contribution and AI-use disclosures for the work that ends up in the final.
