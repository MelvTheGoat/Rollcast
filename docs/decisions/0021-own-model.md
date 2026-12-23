# 21. A model of your own starts from the built-in one

23 December 2026

`rollcast fit` trains a model on the user's own loans, on their own machine.

## Decision

- **It starts from the built-in model.** Training learns only what to add to its scores. A new model from nothing would need far more loans than most lenders have.
- **It must be better to be kept.** The last three months are hidden, or six if the file has 18 snapshots or more. Both models learn from the months before and give each real move a chance. The new one is kept only if it is better by more than twice the uncertainty of the difference.
- **We judge moves, not money.** A few months have only a few money totals, but thousands of moves. We still show cash, defaults and losses next to each other, so the user can see them.
- **The library for training is an extra.** The normal package does not need it, so it stays small.
- **The website does not train.** It would be slow, and most users do not need it. The usual forecast already fits the built-in model to their loans.

## What this means

The model file has seen all months in the file. So the test on the user's past is left out when it would use months that the model has already seen. The file holds the test that was made before the last training.
