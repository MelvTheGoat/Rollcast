# Security

Rollcast has no server that receives loan files. Your browser opens your file, and it is not sent anywhere. [Is my file safe?](https://rollcast.pages.dev/safety) says how this works, how to check it and what it does not cover.

## Report a problem

[Open an issue](https://github.com/MelvTheGoat/Rollcast/issues/new/choose). Say what happened, and which browser you use.

**Never send a real loan file, names or account numbers.** Use one of the samples, or made-up loans, to show the problem.

If the problem could put someone's file at risk, do not write the details in the issue, because everyone can read it. Write only that you found a security problem, and we will agree on a private way to talk.

One person looks after this project, so an answer may take some days.

## Which version is safe to use

Only the newest one: the live site, or the newest commit on `main`. Older versions get no fixes.

## What is checked before each new version goes online

- [No request holds loan data](web/tests/page.spec.ts), and the browser blocks requests to other sites.
- The tool works with the internet switched off, and saves nothing about the loans in the browser.
- A name that looks like a formula [cannot run in a spreadsheet](web/src/export/files.test.ts).
- [No password or key is in any commit](.github/workflows/checks.yml), and the packages have no known security problems.

No outside security company has checked this project.
