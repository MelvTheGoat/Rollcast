# 15. Train with XGBoost

Date: 23 December 2026

## Decision

The move model is trained with XGBoost, in the package for normal processors (`xgboost-cpu`). The plan was LightGBM.

## Why

- LightGBM 4.7.0 has a [published security problem](https://osv.dev/vulnerability/GHSA-fhjh-xqqj-cjf5), and on this date there is no version without it. A model file made by an attacker can write to memory it should not touch. We only read our own model files, so the risk for us is small. But our checks stop on any known problem, and we do not want exceptions in them.
- XGBoost can do all that the design needs: empty values, weights, and groups of facts that must not work together.
- On this date it has no known security problem.

## What it costs us

- Its scores have 32 bits, so the two parts of the model add up to about six digits. That is more than enough for a forecast.
- Users do not see any of this. The trained models are saved in [our own small file](0014-a-small-file-of-trees.md), so XGBoost is only needed for training.
