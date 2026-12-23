# 16. The local API and MCP server use no extra packages

Date: 23 December 2026

## Decision

The local web API and the MCP server are written with what comes with Python. We do not run a public demo of the API.

## Why no packages

- Both do little. The API takes one file and gives one answer. The MCP server needs four kinds of message, one JSON text on each line.
- Each package is one more thing that a company must check before it lets Rollcast near its loans.
- The usual packages for these two jobs bring more than twenty others with them.

## Why no public demo

The plan was a small demo with sample data, if a free host with no payment card exists. On this date we found none that is clear about it. Hugging Face [now asks for a paid plan](https://huggingface.co/docs/hub/en/spaces-overview) to run a container. Render says it needs no card, but [users report](https://community.render.com/t/credit-card-info-required-for-docker-web-instance/16666) that it asks for one. The website already shows the tool with sample data, and it costs nothing.

## What it costs us

- The web server in Python is simple. It is fine for a company network, but it must not face the internet by itself. It does not encrypt.
- If the MCP standard changes, we change our code by hand. We tested it with the official Python client on this date.
