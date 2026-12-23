# 19. No neural network for now

23 December 2026

## What we tried

A small neural network (a GRU with 37,223 learned numbers) that reads the last 12 months of each loan one by one. It learned from the same loans as our model and was scored on the same moves, in eight years it never saw. The scores are in [Results](../results.md), and the code is in `pipeline/sequence.py`.

## What we found

- On average it is a little better than our model. In the first years it is worse or equal, and in the last three years it is better by 1% to 2%.
- Our model without the split into two parts is also a little better. So part of the gap is the price of the split, not of the kind of model.

## Decision

We do not use it. The gain is small, and it would cost three things that users need:

- **Reasons.** Our model can say how much each fact added to a risk. The network cannot.
- **Speed.** Our model scores a loan once and then only moves time forward. The network would have to run for every loan.
- **Short files.** The network needs 12 months of each loan. Many users have three.

The network is trained again with each new model. If it is ever better by 5% or more on the average of the test years, we will look at this again.
