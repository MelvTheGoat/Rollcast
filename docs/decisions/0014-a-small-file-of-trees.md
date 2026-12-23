# 14. Ship the models as a small file of trees

Date: 23 December 2026

## Decision

The models are decision trees. They are saved in a small JSON file of our own, and each engine reads it with about 100 lines of code. We do not use ONNX.

## Why

- The browser needs a program of about 14 MB to run ONNX files. Our whole site is far smaller than that, and it must also work on a phone and without a network.
- The plan was ONNX because it is common. But only our two engines read these files, so a common format gains little.
- The privacy rules of the page forbid code that is built while the page runs. A plain reader has no trouble with that.
- Both engines read the same file, and a check compares them on random loan files.

## What it costs us

- Other tools cannot open the file directly. The format is described in [`trees.py`](../../src/rollcast/trees.py).
- A model of another kind, such as a neural network, would need its own reader.
