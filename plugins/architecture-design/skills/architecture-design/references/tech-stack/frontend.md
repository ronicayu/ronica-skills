# Tech stack: the frontend

Read `../tech-stack.md` first. Checked: 2026-12-26. A line marked *(judgement)* has no published source.

Ask in this order:

1. Is it content to read, or an application to work in?
2. Must search engines index it, or must the first page appear fast for strangers?
3. Must it work offline, sit in an app store, or use the device?
4. Is there already a backend in another language, with its own interface?

## Start here *(judgement)*

| Situation | Default | Leave it when |
| --- | --- | --- |
| Content; search matters; little interaction | A static or content site (Astro), or pages rendered by the server | Most pages hold state for a signed-in user |
| Forms, lists and administration on an existing backend; each action may load a new piece of page | Pages rendered by the server, with htmx | Many parts of one screen depend on each other, or it must work offline |
| An application behind sign-in, where one action changes many parts of the screen; the backend has its own interface | A single-page application: React with Vite | Public pages must be indexed |
| Public pages and a rich application in one TypeScript codebase | A full-stack framework | Nearly all of it runs in the browser |
| App store, background work, device features | Native, React Native or Flutter | A home-screen icon and push messages are enough: an installable web app |

## Pages rendered by the server, with htmx

- **Fits when:** the screens are mostly text and forms, and the backend exists. One codebase, and no state in the browser to keep in step.
- **Costs:** attributes and template names are strings that no compiler checks, unless the template language is typed. Test the endpoints, and the pages in a browser.
- **Goes wrong when:** the interaction grows into [many parts that depend on each other](https://htmx.org/essays/when-to-use-hypermedia/), or the page must work offline.
- **Outdated code:** version 4 (2026-08-28) changed how attributes are inherited and [shows error answers in the page](https://four.htmx.org/docs/whats-new-in-htmx-4). Pin the version: a plain `npm install htmx.org` still gave version 2.
- **Case:** Contexte went from React to htmx: 21,500 lines became 7,200, and the build took 5 seconds in place of 40 ([published by htmx](https://htmx.org/essays/a-real-world-react-to-htmx-port/)).

## Static or content site (Astro)

- **Fits when:** the pages are the product, and each needs only small islands of script.
- **Costs:** frequent major versions: 6 and 7 came three months apart in 2026.
- **Goes wrong when:** it becomes the frame of an application, and the islands share state through side channels *(judgement)*.
- **Checks:** `tsc` [ignores `.astro` files](https://docs.astro.build/en/guides/typescript/). Run `astro check` as well.

## Single-page application (React with Vite)

- **Fits when:** it is a tool behind sign-in, and the backend has a contract to generate the client from. The line between browser and server is plain, which suits an agent *(judgement)*.
- **Costs:** public pages are indexed late or not at all: [not every crawler runs JavaScript](https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics).
- **Goes wrong when:** data from the server is copied into browser state, or types drift from the interface. Generate the client.
- **Outdated code:** Create React App is [deprecated](https://react.dev/blog/2025/02/14/sunsetting-create-react-app).

## Full-stack framework (Next.js, React Router, TanStack Start, SvelteKit, Nuxt)

- **Fits when:** one TypeScript codebase needs both fast public pages and rich screens.
- **Costs:** hidden behaviour: which code runs where, caches nobody asked for, meaning in file names. When a backend already exists in another language, the framework's server is a second backend.
- **Goes wrong when:** the framework is made for server pages and the product is nearly all browser code. Railway [replaced Next.js](https://blog.railway.com/p/moving-railways-frontend-off-nextjs) (its older Pages Router) with TanStack Start for such a dashboard. Builds went from over 10 minutes, six of them Next.js, to under two.
- **Security is part of the cost:** a flaw in React Server Components in December 2025 let anyone run code on the server. Applications whose React code uses no server [were not affected](https://react.dev/blog/2025/12/03/critical-security-vulnerability-in-react-server-components).
- **Outdated code:** Next.js 15 and 16, React Router 8 and SvelteKit 3 each changed how code is written. Next.js 16.2 and later carry [documentation for the installed version](https://nextjs.org/docs/app/guides/ai-agents) inside the package.

## Phone applications

- **Native (Swift and Kotlin) fits when:** platform features and speed matter. It means two implementations to keep equal. Shopify announced in September 2026 that it is [going back to native](https://shopify.engineering/back-to-native), because agents cut the cost of building twice. That is one company, with one application shipped so far.
- **React Native or Flutter fits when:** one codebase matters more than the newest platform features. Both release often: React Native about every two months, Flutter every quarter.
- **For all three:** keep the rules of a screen in code that runs without a device. Shopify's agents then check a screen's rules in milliseconds in a terminal, where the device takes minutes.
- **An installable web app** is enough for an icon and push messages. Safari [deletes a site's stored data after seven days without use](https://webkit.org/tracking-prevention/), except for apps on the home screen, so never keep the only copy there.

## What is known about agents and frameworks

- One test in October 2026 built the same small application five times in each of 12 stacks with one model ([Lawson](https://nolanlawson.com/2026/10/28/the-ai-cost-of-javascript-frameworks/)). Median cost: Hono with htmx $2.67, Astro $2.76, Nuxt $2.82, Next.js $3.14, React Router $3.81, SvelteKit $4.28, Angular $4.97, with two failed Angular runs of five. Most neighbouring ranges overlap, but SvelteKit and Angular were clearly dearer. Nothing was maintained or upgraded, and React with Vite was not in it.
- Its author's likely reason for SvelteKit's cost is a major version four weeks old. He ties Angular's to the amount of code. **A framework with a very recent major version is a risk of its own** *(judgement from that test)*.
- "React is safest because models know it best" rests on tests such as [Web-Bench](https://arxiv.org/html/2505.07473v1) from 2025. The later test above does not show it.

## Checks

| Row | Tool |
| --- | --- |
| Types | TypeScript strict. Version 7 is [about 8 to 12 times faster](https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/) on full builds. Version 7.0 could not check Vue, Svelte or Astro files; [7.1](https://devblogs.microsoft.com/typescript/announcing-typescript-7-1/) added the means. Find out first whether your framework's checker uses it |
| Lint | ESLint, Biome or Oxlint, with the rule against promises nobody waits for |
| **Architecture rules** | dependency-cruiser, or eslint-plugin-boundaries |
| Accessibility | axe-core in the browser tests. It finds [on average 57 %](https://github.com/dequelabs/axe-core) of the problems, so a person still looks |
| Components and flows | Vitest, Playwright |
| Appearance | Playwright's `toHaveScreenshot`, with the reference pictures made in one container |
| Download size | size-limit |
| Speed | Lighthouse CI: largest paint within 2.5 s, reaction within 200 ms, layout shift under 0.1 |

- **Make accessibility a check that blocks.** Generated pages passed the automated checks [12 % of the time without an instruction, and 86 % with a skill and a review](https://microsoft.github.io/a11y-llm-eval-report/index.html).
- **Name the standards in the brief:** WCAG 2.2, and the ARIA Authoring Practices Guide for dialogs, tabs and menus.

## Components

- **Copied into the repository** (shadcn/ui) fits when the design is your own. Fixes do not arrive with a version change.
- **A typed package** fits when several applications must stay equal.
- No independent test shows that agents do better with one of them. In both, strict property types and a lint rule against raw elements do most of the work *(judgement)*.
