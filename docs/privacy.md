# Privacy

Your loan file stays on your computer. This page says how that works and how you can check it.

## What happens to your file

1. You choose a file. The browser opens it inside the page. It is not uploaded.
2. All the work runs in the page, in a [web worker](https://developer.mozilla.org/en-US/docs/Web/API/Web_Workers_API), which is a second thread of the browser.
3. The files you download are made in the page too.
4. When you close or reload the page, the loans are gone. Nothing is kept in the browser.

There is no account, no cookie, no tracking and no script from another site.

## What the browser enforces

The page carries a [content security policy](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CSP), a list of rules that the browser follows. It lets the page talk only to the site it came from. The worker that reads your loans follows the same rules.

The site only hands out files. It has no program that could receive a loan file.

The rules are in [`web/tools/site.ts`](../web/tools/site.ts).

## Check it yourself

**The simple way:** open the site, wait until it says that you can switch off your internet, and switch it off. Then use the tool. It works, because it needs nothing from outside.

**The exact way:** open the developer tools of your browser (F12), go to the Network tab, and use the tool. After the page has loaded, you will see no request with your data.

**In the code:** a browser test opens the built site, reads a file with made-up secret names, makes a forecast and downloads the results. It fails if any request is not a plain request for one of the site's own files. Another test sends data to a second site on purpose and checks that the browser stops it, both from the page and from the worker. Both are in [`web/tests/page.spec.ts`](../web/tests/page.spec.ts) and run on every push.

## What we cannot promise

- The company that hosts the site can see that your browser asked for the page, as with any website. It sees no loan data.
- A browser extension can read any page you open. Use a browser profile without extensions if that worries you.
- The files you download hold loan data. Keep them as safe as the loan file.
- If your rules do not allow a website at all, run Rollcast on your own machine. The README shows how.

## Leave out what is not needed

Rollcast does not need names, addresses, phone numbers, email, age or sex. Leave them out of the file. If it sees such a column, it does not use it and tells you.
