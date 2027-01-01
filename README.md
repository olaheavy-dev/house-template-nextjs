# house-template-nextjs

The Next.js layer of my Copier project templates. It adds a Next.js frontend under `frontend/` to a project generated from [house-template-base](https://github.com/olaheavy-dev/house-template-base), plugs the frontend's checks into the base `make check` and CI, and talks to any backend with an OpenAPI schema: the [FastAPI layer](https://github.com/olaheavy-dev/house-template-fastapi), an ASP.NET Core API or an external one.

## Use it

```sh
copier copy --trust gh:olaheavy-dev/house-template-base my-app      # choose the nextjs stack
cd my-app && git init -b main && git add -A && git commit -m "chore: start from house-template-base"
copier copy --trust -a .copier-answers.nextjs.yml gh:olaheavy-dev/house-template-nextjs .
make install && make check      # needs Node 26 and pnpm 12
make dev-frontend
```

The layer reads the project's stacks from `.copier-answers.base.yml` and refuses to apply without the `nextjs` stack. Its one question is the backend: FastAPI (the default when the project has that stack), another API with an OpenAPI schema, or none. The project owns `frontend/pnpm-lock.yaml`, so after an update that changes dependencies, run `make lock-frontend` and commit the lockfile.

The code goes in `frontend/`, or in the `frontend_dir` of the base answers (needs a base version that asks for it), for example `apps/web` in a project with several apps. Choose it before this layer is applied. To move it later, set the folder in the base answers (`copier update --trust -a .copier-answers.base.yml`), then update this layer: it stops before changing anything and prints the `git mv` command. Run that, and update again. Files you edited, and a few others, then get conflict markers: keep your side of `pnpm-lock.yaml`, run `make lock-frontend`, and settle the rest by hand.

## Update a project

```sh
copier update --trust --defaults -a .copier-answers.nextjs.yml
```

**From v0.3.0 or older, use `recopy` once.** `copier update` stops there with "Apply house-template-base first": it replays the old version, which cannot do that without the base's answers file ([#35](https://github.com/olaheavy-dev/house-template-nextjs/issues/35)). `copier recopy` keeps your answers but **overwrites your changes to every file the template has, your own pages included, committed or not**. It does not touch your screenshots or lockfile where they exist.

1. Start from a clean tree. This must print nothing; if it prints anything, commit it or set it aside with `git stash -u`, because `recopy` overwrites uncommitted edits without asking:

   ```sh
   git status --porcelain
   ```

2. Recopy:

   ```sh
   copier recopy --trust --defaults --overwrite -a .copier-answers.nextjs.yml
   ```

3. Look at what changed, new (untracked) files included: `git status && git diff`.
4. Put your own changes back and keep the template's: `git restore -p` for text files. It cannot handle images, so use `git restore <path>` for those.
5. Delete again any file you had removed before: it comes back as an untracked file.
6. If you set `container_images` to false in the base since you last applied this layer, delete `.github/workflows/publish-web.yml`: `recopy` leaves it behind.
7. If the base no longer lists the `fastapi` stack and your backend was `fastapi`, add `-d backend=fastapi` to step 2 to make it stop with a message; without it, this one `recopy` switches to `none` without saying so (the proxy files stay, unused).

After that, `copier update` works again. The layer records what it takes from the base answers in its own answers file (`base_stacks`, `base_container_images`) so that an update can replay an old version; they follow the base's answers on the next update.

If the base answers no longer list the `fastapi` stack and your backend is `fastapi`, the update stops with "The fastapi backend needs the fastapi stack". To drop the backend on purpose, run it with `-d backend=none` (or `openapi`); `none` deletes the proxy, the API clients and `src/lib/auth.ts`, your changes to them included.

An update never replaces a screenshot in `frontend/e2e/screenshots/`: after one that changes how pages look, run `make screenshots-frontend` and check the images. A screenshot you deleted comes back as an untracked file, so delete it again.

## What it adds

| Path | What |
|---|---|
| `frontend/` | Next.js 16 App Router under `src/`, React 19, standalone output, Cache Components on; strict TypeScript 5.9; ESLint (`core-web-vitals`, `typescript`) and Prettier; Vitest with Testing Library |
| `frontend/src/styles/tokens.css` | Neutral design tokens (light and dark) with semantic names, mapped into Tailwind v4; every text colour is tested for WCAG AA contrast on every background |
| `frontend/AGENTS.md`, `frontend/CLAUDE.md` | Next.js's managed block pointing coding agents at the version-matched docs in `node_modules/next/dist/docs/`, committed so `next dev` never dirties the tree (CI runs it as Claude Code to check); `CLAUDE.md` imports it, since Claude Code reads that file. Agent feedback (`experimental.agentFeedback`) is off |
| `frontend/package.json`, `.npmrc`, `pnpm-workspace.yaml` | pnpm 12 on Node 26, exact versions, install scripts allowed one by one |
| `frontend/src/proxy.ts`, `src/lib/csp.ts`, `next.config.ts` | Security headers on every response (nosniff, frame-deny, no-referrer, COOP, Permissions-Policy, HSTS in production) and a Content Security Policy per request: prerendered pages allow only this origin's scripts (inline ones included, since they're built before any request), and paths listed in `NONCE_PATHS` get a per-request nonce with `'strict-dynamic'` |
| `frontend/src/app/{not-found,error,global-error}.tsx` | Error pages that never show an error's message, only the digest the server logged it under |
| `frontend/e2e/`, `playwright.config.ts` | Playwright 1.64 against the standalone production build, in light, dark and a phone's width: every page passes axe (WCAG 2.2 AA) with no CSP violations or page errors and matches its screenshot, and the headers arrive. Part of `make check`. A run starts its own server, and reuses a running one only with `PW_REUSE_SERVER=1` (never in CI) |
| `frontend/scripts/e2e-docker.sh`, `frontend/e2e/screenshots/` | The same tests against Chromium in Playwright's Linux image (`mcr.microsoft.com/playwright`, the version of the installed `@playwright/test`), the only place screenshots are compared, so they match on every machine. CI runs this way, which also skips installing Chromium's system libraries; locally `E2E_DOCKER=1`, and `make screenshots-frontend` remakes the ones that changed |
| `frontend/src/app/api/[...path]/route.ts`, `src/lib/api/` | The backend connection: a same-origin `/api/*` proxy to `API_BASE_URL` (read per request, so one build runs anywhere; streams bodies, passes only a short list of headers, never the browser's cookies or Authorization), and typed `openapi-fetch` clients for the browser (`api`, through the proxy) and the server (`serverApi()`, direct). Types come from the backend's OpenAPI schema with `make api-types`; with FastAPI, `make check` fails while they are behind |
| `frontend/src/lib/auth.ts` | `backendCredentials`, the sign-in hook a project replaces with its provider: it turns the frontend's session into the headers the backend checks. It fails closed; `DEV_USER` stands in for a user in development through the FastAPI layer's `X-Dev-User` |
| `frontend/src/instrumentation.ts`, `src/lib/telemetry.ts` | OpenTelemetry through `@vercel/otel`, set up only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set, with the backend's settings: traces over OTLP HTTP/protobuf, health checks left out, and the W3C trace context sent to the backend (and nowhere else), so a request is one trace across both |
| `frontend/Dockerfile`, `.dockerignore`, `compose.yaml` | The web image: the standalone server on `node:26-trixie-slim` (pinned by digest), as a non-root user, with every setting read at request time. `/health/live` is its liveness check and names the commit the image was built from (base 0.4.0 or later passes it to the build). The Compose service is included by the root `compose.yaml` (house-template-base 0.3.0 or later), and with the FastAPI layer it starts the API and calls it inside Compose's network |
| `.github/workflows/publish-web.yml` | With `container_images`, every push to main that touches `frontend/` publishes `ghcr.io/<owner>/<project>-web` through base's `publish-image.yml` (provenance and SBOM attested) |
| `mk/nextjs.mk` | `install-nextjs`, `check-nextjs`, `check-fast-nextjs`, `test-fast-nextjs`, `lock-frontend`, `dev-frontend`, `test-frontend`, `build-frontend`, `e2e-frontend`, `screenshots-frontend`, `image-frontend`, `up-frontend` and `api-types`, joined to the base targets |
| `tools/website_changed.py` | `make check-quick` runs the frontend's lint, format and type checks. `make check-fast` adds the unit tests, and the build and end-to-end tests unless this script finds that nothing they read changed since `origin/main` (`FAST_E2E=1` or `0` forces them). This needs a house-template-base with `check-quick`; an older one runs the lint, format and type checks only |
| `.claude/rules/nextjs.md` | Frontend rules for coding agents, loaded only when they touch `frontend/` |
| `.node-version` | The frontend's Node (26) |

With no backend, the proxy, clients and sign-in hook are left out.

## Develop the template

`template/` has a link to `template/frontend` whose name is a Jinja expression: it writes the same files to a chosen folder. Edit `template/frontend` only. On Windows, clone with Git's symlink support on (`core.symlinks`), or a chosen folder comes out as a one-line file.

`uv run pytest` renders the layer and checks it, including the tokens' contrast. CI also generates real projects and runs their `make check` on Node 26: base plus this layer with no backend and with an OpenAPI one, and base plus the FastAPI layer plus this layer, where it also calls the backend through the frontend's proxy in production and development. After a new FastAPI layer release, regenerate the starter API types from it (`make api-types` in a generated project, then copy `frontend/src/lib/api/schema.d.ts` to the fastapi-named file in `template/frontend/src/lib/api/`). After changing `template/frontend/package.json`, regenerate the lockfile with pnpm 12 on Node 26 (`pnpm --dir template/frontend install --lockfile-only`).

`main` is protected by [`.github/rulesets/main.json`](.github/rulesets/main.json): squash merges through pull requests, with the tests, workflow lint (actionlint and zizmor), the PR title check and CodeQL required, and CodeQL and zizmor findings blocking a merge. A test checks that the required checks and the jobs the workflows run on pull requests are the same set.

## Releases

release-please turns Conventional Commit titles into a release PR and, on merge, a `vX.Y.Z` tag. Projects update from those tags.
