# Running the hosted copy

The hosted copy has accounts. People sign in with GitHub, their projects are private to them, and those with a GitHub Copilot plan can have their own Copilot answer in **Ask AI** and explain edits in **AI Impact**. The sample projects are open to everyone without signing in.

It needs four things: a GitHub App, a database, private storage and a few settings. Until all are there, visitors can open the samples but not add projects.

## 1. Make a GitHub App

```bash
make github-app SITE=https://your-site.vercel.app
```

This opens a page that sends you to GitHub with everything filled in. Press **Create GitHub App** there. The ID, the secret and a new session secret then go into `.env.hosting` in the project folder, which Git ignores. Nothing of it is printed.

Or do it by hand. Open **GitHub → Settings → Developer settings → GitHub Apps → New GitHub App**.

| Field | Value |
| --- | --- |
| Homepage URL | `https://your-site.vercel.app` |
| Callback URL, also called Redirect URI | `https://your-site.vercel.app/api/auth/callback` |
| Expire user authorization tokens | On |
| Request user authorization during installation | Off |
| Webhook → Active | Off |
| Permissions | None |
| Where can this app be installed | Any account |

Then press **Generate a new client secret**. Keep the client ID and the secret for step 3. No private key is needed.

GitHub accepts only the callback addresses that are listed. Add another one for each other address of the site, such as a preview.

## 2. Add a database and storage

In the Vercel project, open **Storage** and connect:

- a **Postgres** database, for example Neon. It holds accounts, roles and the list of projects. Vercel sets `DATABASE_URL` by itself: type `DATABASE` as the prefix if it asks for one. Connect it to Production only, and leave the provider's own sign-in off. The tables are made on first use.
- a **private Blob** store for the maps. The earlier hosted copy already has one.

## 3. Set the variables

Under **Settings → Environment Variables**, press **Import .env** and choose `.env.hosting`. Mark them as sensitive, and delete the file afterwards. By hand, these are:

| Variable | Value |
| --- | --- |
| `GITHUB_CLIENT_ID` | From step 1 |
| `GITHUB_CLIENT_SECRET` | From step 1 |
| `CODEATLAS_SESSION_SECRET` | At least 32 random characters: `openssl rand -hex 32` |
| `GITHUB_APP_NAME` | Only for importing private repositories, see below |

Never set a GitHub token there: everybody's questions would then use up one account.

**A model for those who do not sign in** is optional. Set `CODEATLAS_MODEL`, such as `groq/openai/gpt-oss-20b`, and the key of its provider, such as `GROQ_API_KEY`. Their questions, and the code they are about, then go to that provider and count towards your key. The page says which model answers. Whoever turned on their own Copilot is answered by that instead. Without `CODEATLAS_MODEL`, rules answer until somebody signs in.

## 4. Allow source code through the firewall

Open **Firewall** in the Vercel project. A rule that denies `/api/source` stops the editor and **AI Impact** on imported projects, because that address hands out the text of a file. The server checks for each request whether the visitor may read the project.

## 5. Deploy and try it

1. Press **Sign in**, then **Sign in and use my Copilot**. GitHub asks which account to use, and the first time whether CodeAtlas may. It asks for a password or a two-factor code only when it wants to: a site cannot demand them.
2. Open a sample and ask a question. The badge above the answer should say **GitHub Copilot**.
3. If it says that Copilot did not answer, look for `GitHub Copilot did not answer` in the logs of the function. The reason is behind it.

## How a visitor's Copilot is used

- **Only by choice.** Signing in without Copilot is the second button. It can be turned off in the account menu at any time.
- **On their plan.** Each answer counts towards the plan of the visitor who asked.
- **The token is not stored here.** It is in the visitor's own cookie, encrypted with a key made from `CODEATLAS_SESSION_SECRET`. Signing out or turning Copilot off has GitHub cancel it. It also ends by itself after eight hours, and one click renews it.
- **Copilot cannot do anything else.** It gets read-only lookups in the open project, and no files, commands or settings of the server. Each question runs apart from all others, and its files are deleted afterwards.
- **A new server is slow once.** The program that Copilot runs on is about 200 MB and is fetched with the first question. Only the two files of it that are needed are kept. A server at Vercel may write 500 MB in all, and the packages of CodeAtlas may take a part of that. If less than 300 MB are free, the large file is kept in memory. Vercel starts new servers after a quiet time.

Changing `CODEATLAS_SESSION_SECRET` signs everybody out.

## Private repositories

The server can import a private repository that its owner picks at GitHub. This needs `GITHUB_APP_NAME` (the name in the address of the app), the permission **Contents: read-only**, and `https://your-site.vercel.app/api/auth/installed` as **Setup URL**. There is no button for it yet.

## What has been tried

Signing in, both uses of Copilot, turning it off and signing out were tried in a browser on 28 December 2026, with stand-ins for GitHub, the storage and Copilot. With a real Copilot, and the token of a real GitHub account in place of a visitor's, one question took 9 seconds and the explanation of an edit 7 seconds on a Mac. A repository added from GitHub and one added as a ZIP were tried the same way, see [TESTING.md](TESTING.md). A real GitHub sign-in and Copilot on Vercel have not been tried yet.
